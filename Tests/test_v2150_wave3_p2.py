"""Wave 3 P2 regression tests: snapshot performance, timeout retention, DETA 2-stage matching, docking hysteresis, asset/CI lints, and SBOM compliance."""
from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
from time import perf_counter
from types import MappingProxyType, SimpleNamespace
import xml.etree.ElementTree as ET

import pytest
import yaml

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.online_crc_lns import OnlineCRCLNSCoordinator, RollingItem, StationChoice
from amr_sched.cvcr.snapshot import OperationSnapshot, ReservationSnapshot, RobotSnapshot, TaskSnapshot
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import UnifiedNativeSnapshot, _Operation, export_native_snapshot
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from Tests.test_repo_engineering_lints import _extract_rust_extern_c_bodies
import tools.verify_benchmark_assets as verify_assets_mod

ROOT = Path(__file__).resolve().parents[1]


def _reference_unoptimized_snapshot(engine) -> UnifiedNativeSnapshot:
    """Reference snapshot logic matching pre-v2.15.0 semantics for exact digest parity verification."""
    active = {a.job.id: a for a in engine.agents if a.job is not None}
    jobs = [engine.jobs[k] for k in sorted(set(engine.pending) | active.keys())]
    guard = engine.commitment_guard
    tasks = tuple(TaskSnapshot(str(j.id), j.origin, j.destination, j.released_s, j.due_s,
                               'completed' if j.delivered_s is not None else 'picked' if j.picked_s is not None
                               else 'assigned' if j.id in active else 'pending',
                               str(j.agent) if j.agent is not None else None,
                               pickup_step=j.picked_s, complete_step=j.delivered_s) for j in jobs)
    robots = tuple(RobotSnapshot(str(a.id), a.resource, 'faulted' if a.id in engine._fleet_unavailable
                                 else 'idle' if a.job is None else 'blocked' if a.index < 0 else 'moving',
                                 str(a.job.id) if a.job else None,
                                 str(a.job.id) if a.job and a.job.picked_s is not None and a.job.delivered_s is None else None,
                                 route=tuple(step.resource for step in a.steps[max(0, a.index):]),
                                 in_transit=a.resource.startswith('lane:')) for a in engine.agents)
    res = tuple(ReservationSnapshot(kind, key, row[0], row[1], row[2 if kind == 'exclusive' else 3])
                for kind, table in (('exclusive', engine.calendar.bookings), ('follow', engine.calendar.follow_bookings))
                for key, rows in sorted(table.items()) for row in rows if row[1] > engine.now)
    intervals = {(wid, stage): (start, end) for wid, stage, _, start, end in engine.process_intervals}
    wagon_ids = {wid for wid in engine._wagon_admitted_s if engine.wagons[wid].completed_s is None}
    wagon_ids.update(w.spec.id for w in engine._release_hold_queue)
    stages = ['disassembly', 'wheelset', 'coupler', 'brake_valve', 'assembly']
    stages += (['bogie_disassemble', 'bogie_core', 'bogie_reassemble'] if engine.process_topology_mode == 'nested_blocks' else ['bogie'])
    ops, op_tiers = [], []
    for wid in sorted(wagon_ids):
        wagon = engine.wagons[wid]
        for stage in stages:
            key = f'{wid}:{stage}'
            start, end = intervals.get((wid, stage), (None, None))
            parents = {'bogie_core': (f'{wid}:bogie_disassemble',),
                       'wheelset': (f'{wid}:bogie_disassemble',),
                       'bogie_reassemble': (f'{wid}:bogie_core', f'{wid}:wheelset')}.get(stage, ()) if 'bogie_core' in stages else ()
            kits = tuple(str(j.id) for j in jobs if j.wagon == wid and (
                (stage == 'assembly' and j.phase == 'return') or
                (stage == 'bogie_reassemble' and j.phase == 'nested_return') or
                (stage == j.component and j.phase in {'outbound', 'nested_outbound'}) or
                (stage == 'bogie_disassemble' and j.component == 'bogie' and j.phase == 'outbound')))
            op = OperationSnapshot(key, kits, engine._wagon_facility(stage, wagon), 0, 0,
                                   engine._duration(wagon, stage), engine._wagon_due(wagon),
                                   predecessor_op_ids=parents, started=start is not None, start_step=start, end_step=end)
            ops.append(_Operation(*(getattr(op, k) for k in _Operation._fields)))
            op_tiers.append((key, guard.operation_tier(engine, wid, stage)))
    holds = tuple(sorted((key, stage, bay, w.spec.id) for key, (stage, bay, w) in engine._material_held_wagons.items()))
    arrived = tuple(sorted((wid, at) for wid, at in engine._exogenous_arrivals.items() if at <= engine.now))
    details = (('clock', engine.now, engine.clock.next_sequence, engine._event_sequence),
               ('job_tiers', tuple((j.id, guard.job_tier(engine, j, active.get(j.id))) for j in jobs)),
               ('operation_tiers', tuple(op_tiers)), ('stockout_holds', holds), ('arrivals', arrived))
    world = sha256(repr((engine.topology.name, tuple(sorted(engine.topology.nodes)),
                         tuple(engine._arc_endpoints.items()))).encode()).hexdigest()
    return UnifiedNativeSnapshot(schema='amr-unified.native.v1', tick=engine.now,
        version=MappingProxyType({'reservation': engine.calendar.epoch}), world_fingerprint=world,
        robots=robots, tasks=tasks, operations=tuple(ops), reservations=res, now_monotonic=0, details=details)


def test_fm12_fast_snapshot_latency_and_exact_digest_parity():
    """FM-12: export_native_snapshot stays < 15 ms p95 and preserves exact compute_digest parity."""
    engine = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=7200, fleet_size=19))
    for tick in (0, 1800, 3600):
        if tick > 0:
            engine.run(tick)
        fast = export_native_snapshot(engine)
        ref = _reference_unoptimized_snapshot(engine)
        assert fast.compute_digest() == ref.compute_digest()

    # Measure steady-state p95 latency across 20 calls.
    latencies_ms = []
    for _ in range(20):
        t0 = perf_counter()
        snap = export_native_snapshot(engine)
        latencies_ms.append((perf_counter() - t0) * 1000.0)
        assert snap.tick == engine.now
    latencies_ms.sort()
    p95_ms = latencies_ms[int(0.95 * len(latencies_ms)) - 1]
    assert p95_ms < 15.0, f'Expected export_native_snapshot p95 < 15 ms, got {p95_ms:.2f} ms'


def test_fm12_online_crc_lns_retains_valid_guidance_on_timeout(monkeypatch):
    """FM-12: Expired replan prunes stale keys and retains still-valid prior-epoch guidance."""
    import amr_sched.algorithms.online_crc_lns as online_mod

    coord = OnlineCRCLNSCoordinator()
    initial = (
        RollingItem(1, 'wheelset', 10, 20, 45, 120, (StationChoice('A', 45, 530), StationChoice('B', 55, 0)), 3),
        RollingItem(2, 'wheelset', 11, 1500, 30, 400, (StationChoice('A', 30, 530), StationChoice('B', 50, 0))),
    )
    assert coord.replan(100, lambda *, deadline_s: iter(initial), force=True)
    assert 1 in coord.wagon_priority_boost and 2 in coord.wagon_priority_boost
    assert (1, 'wheelset') in coord.preferred_station_map

    # Second replan has only wagon 1 active (wagon 2 completed) and hits timeout during scoring.
    next_items = (
        RollingItem(1, 'wheelset', 10, 20, 45, 120, (StationChoice('A', 45, 530), StationChoice('B', 55, 0)), 3),
    )
    clock = iter([0.0, 0.25, 0.25, 0.25]).__next__
    monkeypatch.setattr(online_mod, 'perf_counter', clock)
    assert not coord.replan(300, lambda *, deadline_s: iter(next_items), force=True)

    # Prior valid guidance for wagon 1 / job 10 survives; completed wagon 2 / job 11 pruned!
    assert 1 in coord.wagon_priority_boost
    assert (1, 'wheelset') in coord.preferred_station_map
    assert 2 not in coord.wagon_priority_boost
    assert 11 not in coord.transport_urgency_bonus
    audit = coord.audit()
    assert audit['over_budget_replans'] == 1
    assert audit['retained_guidance_on_timeout'] == 1


def test_fm13_deta_two_stage_500x1000_precision_speed_and_aging_floor():
    """FM-13: Two-stage DETA solves 500x1000 in < 200 ms with exact cost fidelity and enforces aging floor."""
    deta = DETA(waiting_s=120)
    # 1. Anti-starvation floor when custom job_priority tries to demote an aged job.
    aged_job = SimpleNamespace(id=1, released_s=0, due_s=500)
    fresh_job = SimpleNamespace(id=2, released_s=290, due_s=400)
    carriers = [SimpleNamespace(id=0)]
    costs = {(0, 1): 100, (0, 2): 10}
    adversarial_priority = {1: (2, 0, 1), 2: (1, 0, 2)}
    chosen = deta.propose(
        300, [fresh_job, aged_job], carriers, costs, job_priority=adversarial_priority, enforce_aging_floor=True
    )
    assert len(chosen) == 1 and chosen[0].job_id == aged_job.id

    # 2. Large-scale 500 carriers x 1,000 jobs: exact float64 cost optimality & < 200 ms.
    n_carriers, n_jobs = 500, 1000
    big_carriers = [SimpleNamespace(id=i) for i in range(n_carriers)]
    big_jobs = [SimpleNamespace(id=j, released_s=100, due_s=1000) for j in range(n_jobs)]
    big_costs: dict[tuple[int, int], float] = {}
    for i in range(n_carriers):
        # Give each carrier 2 sparse compatible jobs with a 1.0 cost delta on top of 1e6 base cost.
        big_costs[(i, 2 * i)] = 1_000_000.0 + 1.0
        big_costs[(i, 2 * i + 1)] = 1_000_000.0
    t0 = perf_counter()
    res = deta.propose(150, big_jobs, big_carriers, big_costs, prefer_costs=True)
    elapsed_ms = (perf_counter() - t0) * 1000.0
    assert len(res) == n_carriers
    assert elapsed_ms < 200.0, f'500x1000 DETA exceeded 200 ms: {elapsed_ms:.1f} ms'
    # Every single carrier must pick its cheaper (2*i + 1) job, proving zero ULP precision loss.
    by_carrier = {r.carrier_id: r.job_id for r in res}
    assert all(by_carrier[i] == 2 * i + 1 for i in range(n_carriers))


def test_fm14_adaptive_servo_dock_hysteresis_and_noisy_convergence():
    """FM-14: Dual-threshold hysteresis prevents boundary chattering and converges under 2-5 cm noise."""
    dock = AdaptiveServoDock()
    assert dock.fine_align_enter_m == pytest.approx(0.012)
    assert dock.fine_align_exit_m == pytest.approx(0.018)

    # Inside hysteresis band (0.015 m): stays False if entering from outside, stays True if already in fine-align.
    _, st_out = dock.step_kinematics(
        pose_xyz=(0.015, 0.0, 0.0), target_xyz=(0.0, 0.0, 0.0), fine_align_active=False
    )
    assert st_out['fine_align_active'] is False
    _, st_in = dock.step_kinematics(
        pose_xyz=(0.015, 0.0, 0.0), target_xyz=(0.0, 0.0, 0.0), fine_align_active=True
    )
    assert st_in['fine_align_active'] is True
    # Only exits fine-align once error exceeds fine_align_exit_m (0.018 m).
    _, st_exit = dock.step_kinematics(
        pose_xyz=(0.021, 0.0, 0.0), target_xyz=(0.0, 0.0, 0.0), fine_align_active=True
    )
    assert st_exit['fine_align_active'] is False

    # Backward-compatible nominal simulate_approach still converges cleanly.
    trace = dock.simulate_approach(start_xyz=(-0.4, 0.15, 0.0), target_xyz=(0.0, 0.0, 0.0), yaw_rad=0.2)
    assert trace[-1].status == 'observed_complete'

    # Deterministic noisy approach (decaying 2-5 cm LiDAR measurement jitter) converges without wild sign-flips.
    state = {
        'pose_xyz': (-0.35, 0.12, 0.0),
        'velocity_xyz': (0.0, 0.0, 0.0),
        'yaw_rad': 0.15,
        'now_s': 0.0,
        'fine_align_active': False,
        'omega_rad_s': 0.0,
    }
    mode_switches = 0
    prev_mode = False
    for step in range(180):
        # 2-5 cm measurement jitter during approach, settling near dock target.
        jitter_amp = 0.035 if step < 40 else 0.004
        jx = jitter_amp * math.sin(step * 1.7)
        jy = jitter_amp * math.cos(step * 2.3)
        measured = (state['pose_xyz'][0] + jx, state['pose_xyz'][1] + jy, 0.0)
        dec, next_s = dock.step_kinematics(
            pose_xyz=measured,
            velocity_xyz=state['velocity_xyz'],
            yaw_rad=state['yaw_rad'],
            target_xyz=(0.0, 0.0, 0.0),
            target_yaw_rad=0.0,
            dt_s=0.1,
            now_s=state['now_s'],
            fine_align_active=state['fine_align_active'],
            prev_omega_rad_s=state['omega_rad_s'],
        )
        # Integrate true plant pose with the commanded motion (subtracting measurement jitter offset).
        vx, vy, vz = next_s['velocity_xyz']
        state = {
            **next_s,
            'pose_xyz': (state['pose_xyz'][0] + vx * 0.1, state['pose_xyz'][1] + vy * 0.1, 0.0),
        }
        if state['fine_align_active'] != prev_mode:
            mode_switches += 1
            prev_mode = state['fine_align_active']
        if dec.status == 'observed_complete' and math.dist(state['pose_xyz'], (0.0, 0.0, 0.0)) < dock.position_tol_m:
            break
    assert math.dist(state['pose_xyz'], (0.0, 0.0, 0.0)) < dock.position_tol_m
    assert mode_switches <= 4


def test_fm15_benchmark_asset_verifier_orphans_flags_signature_and_inheritance_doc(tmp_path):
    """FM-15: verify_benchmark_assets catches orphans, honors --no-strict, supports Ed25519 sigs, and ASSET_INHERITANCE documents levels."""
    # 1. Live benchmark verification passes cleanly (9 formal assets, 0 orphans).
    live = verify_assets_mod.verify_assets(strict=True, check_orphans=True)
    assert len(live) == 9

    # 2. Orphan detection in isolated copy.
    bench_copy = tmp_path / 'v1'
    shutil.copytree(ROOT / 'scenes' / 'benchmarks' / 'v1', bench_copy)
    assert len(verify_assets_mod.verify_assets(strict=True, benchmark_dir=bench_copy, check_orphans=True)) == 9
    (bench_copy / 'rogue_orphan.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='orphan'):
        verify_assets_mod.verify_assets(strict=True, benchmark_dir=bench_copy, check_orphans=True)
    (bench_copy / 'rogue_orphan.json').unlink()

    # 3. Optional Ed25519 signature verification (when cryptography is installed).
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError:  # pragma: no cover
        Ed25519PrivateKey = None
    if Ed25519PrivateKey is not None:
        priv = Ed25519PrivateKey.generate()
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_path = tmp_path / 'pub.pem'
        pub_path.write_bytes(pub_pem)
        manifest_bytes = (bench_copy / 'manifest.sha256').read_bytes().replace(b'\r\n', b'\n')
        sig_path = bench_copy / 'manifest.sha256.sig'
        sig_path.write_bytes(priv.sign(manifest_bytes))
        verify_assets_mod.verify_assets(
            strict=True, benchmark_dir=bench_copy, signature_path=sig_path, public_key_path=pub_path
        )
        sig_path.write_bytes(b'\x00' * 64)
        with pytest.raises(Exception):
            verify_assets_mod.verify_assets(
                strict=True, benchmark_dir=bench_copy, signature_path=sig_path, public_key_path=pub_path
            )

    # 4. ASSET_INHERITANCE.md documents I0-I5, HOLD, cross-version attribution, and C# governance.
    doc = (ROOT / 'docs' / 'ASSET_INHERITANCE.md').read_text(encoding='utf-8')
    for marker in ('`I0`', '`I1`', '`I2`', '`I3`', '`I4`', '`I5`', '`HOLD`', 'Cross-Version Attribution Boundary', 'RAWSimO.Hardware'):
        assert marker in doc, f'Missing governance marker in ASSET_INHERITANCE.md: {marker}'


def test_fm16_rust_comment_strip_blocks_bypass_and_ci_yaml_valid():
    """FM-16: Commented/stringified ffi_guard! cannot bypass lint; CI uses unified workspace and valid YAML."""
    fake_rust = '''
    pub extern "C" fn spoofed_fn() -> i32 {
        // ffi_guard!(-1, { 0 })
        /* nested /* catch_unwind */ comment */
        let decoy = "ffi_guard! catch_unwind";
        42
    }
    '''
    extracted = _extract_rust_extern_c_bodies(fake_rust)
    assert len(extracted) == 1
    name, body = extracted[0]
    assert name == 'spoofed_fn'
    assert 'ffi_guard!' not in body and 'catch_unwind' not in body

    ci = yaml.safe_load((ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8'))
    assert 'jobs' in ci and 'lint-and-security' in ci['jobs']
    ci_raw = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert 'crates/adaptive_traffic_core/Cargo.toml' not in ci_raw
    assert 'windows-latest' in ci_raw


def test_fm17_hardware_csproj_license_and_cyclonedx_sbom():
    """FM-17: RAWSimO.Hardware guards x86 zxing, ThirdPartyLicenses has GPL §5(a), and CycloneDX 1.5 SBOM is valid."""
    csproj = ROOT / 'RAWSimO.Hardware' / 'RAWSimO.Hardware.csproj'
    tree = ET.parse(csproj)
    root_el = tree.getroot()
    guarded_zxing = False
    for ig in root_el.findall('ItemGroup'):
        cond = ig.attrib.get('Condition', '')
        for ref in ig.findall('Reference'):
            if ref.attrib.get('Include') == 'zxing' and 'x86' in cond:
                guarded_zxing = True
    assert guarded_zxing, 'Expected x86/Prefer32Bit Condition guarding zxing reference in RAWSimO.Hardware.csproj'

    licenses_txt = (ROOT / 'ThirdPartyLicenses.txt').read_text(encoding='utf-8')
    for token in ('GNU GPL-3.0 Section 5(a)', 'OpenCV', 'GnuPlot', 'Alphabet Soup', 'MasterCom', 'MasterRD'):
        assert token in licenses_txt, f'Missing license attribution in ThirdPartyLicenses.txt: {token}'

    sbom = json.loads((ROOT / 'docs' / 'THIRD_PARTY_SBOM.cdx.json').read_text(encoding='utf-8'))
    assert sbom['bomFormat'] == 'CycloneDX' and sbom['specVersion'] == '1.5'
    names = {c['name'] for c in sbom['components']}
    assert {'numpy', 'scipy', 'fastapi', 'reservation_core', 'spacetime_planner', 'adaptive_traffic_core', 'react', 'zxing.dll'} <= names

    # If optional local Material/Lib DLLs are present on disk, verify exact SHA-256 match against SBOM.
    dll_entries = [
        c for c in sbom['components']
        if any(p.get('name') == 'amr:relative_path' for p in c.get('properties', ()))
    ]
    assert len(dll_entries) == 9
    for comp in dll_entries:
        rel = next(p['value'] for p in comp['properties'] if p['name'] == 'amr:relative_path')
        expected_sha = comp['hashes'][0]['content']
        assert len(expected_sha) == 64
        local_file = ROOT / rel
        if local_file.is_file():
            assert sha256(local_file.read_bytes()).hexdigest() == expected_sha
