"""Backend stop-bleed regressions (v422): collision AABBs, WS thread safety, env SSOT."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from threading import RLock

import pytest

from amr_sched.unified_runtime.custom_map_registry import CustomMapRegistry
from amr_sched.unified_runtime.models import DataSourceMode
from tools.wheelset_scene import assets as wheelset_assets
from tools.wheelset_scene.light_material_network import transform
from tools.wheelset_scene.workshop_v2_layout import (
    build_improved_scene,
    build_v2_nav_graph,
    static_collision_aabbs,
)
from web import server

REPO_ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def _scene():
    return build_improved_scene()


@lru_cache(maxsize=1)
def _aabbs():
    return static_collision_aabbs(_scene())


@lru_cache(maxsize=1)
def _default_nav():
    return build_v2_nav_graph(_scene())


def _live_aabb_entries(scene, name, z_range=(0.05, 1.20)):
    """Recompute scene obstacle entries for one asset from its live Gazebo mesh bounds."""
    lo, hi = wheelset_assets.make_assets()[name].bounds()
    center = [(u + v) / 2 for u, v in zip(lo, hi)]
    size = [v - u for u, v in zip(lo, hi)]
    entries = []
    for inst in scene["instances"]:
        if inst["asset"] != name:
            continue
        pts = [
            transform((center[0] + i * size[0] / 2, center[1] + j * size[1] / 2,
                       center[2] + k * size[2] / 2), inst["pose"])
            for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)
        ]
        xs, ys, zs = zip(*pts)
        if min(zs) <= z_range[1] and max(zs) >= z_range[0]:
            entries.append((inst["id"], name,
                            [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]))
    return entries


def test_static_collision_aabbs_match_live_mesh_bounds_on_all_fallback_assets():
    scene = _scene()
    boxes = _aabbs()
    assert len(boxes) == 632
    live_assets = wheelset_assets.make_assets()
    for name, expected in wheelset_assets._FALLBACK_ASSET_BOUNDS.items():
        assert wheelset_assets.collision_boxes(name) is None, name
        lo, hi = wheelset_assets.asset_bounds(name)
        assert lo == tuple(expected[0]) and hi == tuple(expected[1]), name
        live_lo, live_hi = live_assets[name].bounds()
        assert list(lo) == list(live_lo) and list(hi) == list(live_hi), name
    for name in ('wheelset', 'overhead_robot', 'operator_console', 'storage_stacker'):
        actual = [entry for entry in boxes if entry[1] == name]
        assert actual == _live_aabb_entries(scene, name), name
    used_fallback = {
        inst["asset"] for inst in scene["instances"]
        if inst["asset"] not in ("inspection_track", "track_segment")
        and wheelset_assets.collision_boxes(inst["asset"]) is None
    }
    assert used_fallback <= set(wheelset_assets._FALLBACK_ASSET_BOUNDS)


def test_cold_static_collision_aabbs_latency_and_no_mesh_rebuild(monkeypatch):
    monkeypatch.setattr(wheelset_assets, '_FALLBACK_ASSETS', None)
    started = time.perf_counter()
    scene = build_improved_scene()
    boxes = static_collision_aabbs(scene)
    elapsed = time.perf_counter() - started
    assert len(boxes) == 632
    assert wheelset_assets._FALLBACK_ASSETS is None, "unexpected make_assets() mesh rebuild"
    assert elapsed < 0.5, f"cold static_collision_aabbs took {elapsed:.3f}s"


def test_build_v2_nav_graph_accepts_precomputed_collision_boxes():
    scene = _scene()
    boxes = _aabbs()
    precomputed = build_v2_nav_graph(scene, collision_boxes=boxes)
    assert precomputed == _default_nav()
    assert precomputed["lanes"] and precomputed["nodes"]


def test_concurrent_publish_prune_and_ws_message_is_thread_safe():
    h = object.__new__(server.UnifiedRun)
    h.run_id = 'stress'
    h.state = 'running'
    h.speed = 20.0
    h.summary = {}
    h.ws_lock = RLock()
    h.ws_messages = {}
    h.frames = [{'frame_seq': 0, 'sim_time_s': 0.0,
                 'data_source': DataSourceMode.SIMULATION_LIVE.value, 'state': {}}]
    h.tape = []
    assert server._ws_lock_of(h) is h.ws_lock

    def wire(seq):
        return {'frame_seq': seq, 'sim_time_s': float(seq),
                'data_source': DataSourceMode.SIMULATION_LIVE.value, 'state': {}}

    def publisher():
        for seq in range(1, 201):
            frame = wire(seq)
            with h.ws_lock:
                server._retain_frame(h, frame, {'t': frame['sim_time_s']})
            server._ws_message(h, frame)

    def reader():
        for seq in range(1, 201):
            server._ws_message(h, wire(seq), 'snapshot')
            server._ws_message(h, wire(seq), 'frame')
            with h.ws_lock:
                assert h.now_frame()['frame_seq'] >= 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(publisher), pool.submit(reader)]
        for future in futures:
            future.result()

    assert len(h.frames) == min(201, server.FRAME_RETENTION)
    assert h.frames[-1]['frame_seq'] == 200


@pytest.mark.parametrize('plural, singular, expected', [
    ('primary', 'legacy', 'primary'),
    (None, 'legacy', 'legacy'),
    ('', 'legacy', 'legacy'),
    ('primary', None, 'primary'),
])
def test_custom_map_registry_env_ssot(tmp_path, monkeypatch, plural, singular, expected):
    primary, legacy = tmp_path / 'primary', tmp_path / 'legacy'
    values = {'primary': str(primary), 'legacy': str(legacy)}
    if plural is None:
        monkeypatch.delenv('AMR_CUSTOM_MAPS_DIR', raising=False)
    else:
        monkeypatch.setenv('AMR_CUSTOM_MAPS_DIR', values.get(plural, plural))
    if singular is None:
        monkeypatch.delenv('AMR_CUSTOM_MAP_DIR', raising=False)
    else:
        monkeypatch.setenv('AMR_CUSTOM_MAP_DIR', values.get(singular, singular))
    registry = CustomMapRegistry()
    target = primary if expected == 'primary' else legacy
    assert registry.directory == target.resolve()


def test_agents_md_is_concise_and_host_path_free():
    text = (REPO_ROOT / 'AGENTS.md').read_text(encoding='utf-8')
    lines = text.splitlines()
    assert lines and len(lines) <= 40, f"AGENTS.md has {len(lines)} lines"
    assert 'C:\\' not in text and 'E:\\' not in text
    assert 'UnifiedSession' in text and 'scenes/benchmarks/v1' in text
    assert 'actuation_enabled' in text
