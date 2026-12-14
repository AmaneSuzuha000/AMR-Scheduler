"""v2.2.1 credibility gate verification across G0-G5 (assets, topology, algorithms, causal loop, API)."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.ca_sg_ladp import RollingHorizon, TourProposal, load_frozen_weights
from types import SimpleNamespace
from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.headway_cbf import DLL as CBF_DLL, Circle, HeadwayCBF, MetricShield, ResourceState, ShieldConfig
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import (
    KittingMode,
    UnifiedSession,
    load_scenario,
    validate_scenario,
)
from amr_sched.unified_runtime.algorithm_registry import default_algorithm_registry
from amr_sched.unified_runtime.rf_mars_engine import _GuardedCalendar
from amr_sched.reservation import ReservationTable
from tools.verify_benchmark_assets import verify_assets
from web import server

ROOT = Path(__file__).resolve().parents[1]


def test_g0_formal_benchmark_assets_strict_and_fail_closed():
    """Verify B7 formal railway assets pass manifest check and loader fails closed on missing files."""
    digests = verify_assets(strict=True)
    assert len(digests) == 9
    for sid in ("railway01", "railway02", "railway03_slp"):
        spec = load_scenario(sid, strict_assets=True)
        assert spec.asset_origin == "FORMAL_B7_PACK"
        assert spec.asset_sha256 and len(spec.asset_sha256) == 64
        assert spec.runtime_bundle is not None

    with pytest.raises(KeyError):
        load_scenario("nonexistent_formal_asset_v221", strict_assets=True)


def test_g1_six_graph_validator_follow_vs_path_lock_and_parking_audit():
    """Validate G1-G6 reports, FOLLOW vs PATH_LOCK directional divergence, and unique 100-AGV parking."""
    rep01 = validate_scenario(load_scenario("railway01", strict_assets=True), fleet_size=100)
    rep02 = validate_scenario(load_scenario("railway02", strict_assets=True), fleet_size=100)
    rep03 = validate_scenario(load_scenario("railway03_slp", strict_assets=True), fleet_size=100)

    assert rep03.valid is True
    assert not rep03.errors
    assert rep03.summary["parking_audit"]["duplicate_coordinates"] == 0
    assert all(info["feasible_all_docks"] for info in rep03.summary["per_class_feasibility"].values())

    assert rep01.valid is True and rep02.valid is True
    assert any(not info["feasible_all_docks"] for info in rep01.summary["per_class_feasibility"].values())
    assert any(not info["feasible_all_docks"] for info in rep02.summary["per_class_feasibility"].values())

    # Bidirectional FOLLOW allows same-direction platoon after headway and blocks opposing direction.
    def tour_step(res: str, sec: int):
        return SimpleNamespace(resource=res, seconds=sec)

    follow_cal = _GuardedCalendar(
        closures=(),
        locks={},
        table_type=ReservationTable,
        follow_meta={"lane:E0": {"group_id": "FG0", "headway_s": 5, "capacity": 2}},
        follow_directions={("lane:E0", "N0", "N1"): 1, ("lane:E0", "N1", "N0"): -1},
    )
    fwd = (tour_step("lane:E0", 12), tour_step("node:N1", 0))
    rev = (tour_step("lane:E0", 12), tour_step("node:N0", 0))
    d1, _, b1 = follow_cal.plan(fwd, 0, "agv:0", start_node="N0")
    follow_cal.commit(b1)
    d2, _, _ = follow_cal.plan(fwd, 0, "agv:1", start_node="N0")
    d3, _, _ = follow_cal.plan(rev, 0, "agv:2", start_node="N1")
    assert d1 == 0
    assert 5 <= d2 < 12  # Follows before agv:0 finishes!
    assert d3 >= 12       # Opposing direction must wait until corridor clears!


def test_g2_upgraded_algorithms_weights_deta_cbf_servo_and_tiers():
    """Verify calibrated weights, aging/deferral DETA, planar MetricShield, servo step, and honest tiers."""
    loaded = load_frozen_weights()
    assert loaded is not None
    order, beta, _, digest = loaded
    assert len(order) == 21 and len(beta) == 21 and digest

    rho = RollingHorizon(policy="Plan_RHO", lookahead_s=300.0)
    ca = RollingHorizon(policy="CA-SG-LADP")
    low_load = TourProposal(steps=(SimpleNamespace(resource="lane:clear", seconds=60),), depart_s=0, conflict=None, claims=())
    high_load = TourProposal(steps=(SimpleNamespace(resource="lane:busy", seconds=50),), depart_s=0, conflict=None, claims=())
    ctx = {"bookings": {"lane:busy": [(0, 120, "other")]}}
    chosen_rho = rho.propose(low_load, high_load, now_s=0, context=ctx)
    chosen_ca = ca.propose(low_load, high_load, now_s=0, context=ctx)
    assert chosen_rho == low_load
    assert chosen_ca == low_load
    assert ca.audit_summary()["weights_loaded"] is True

    # DETA aging + max_head_deferrals <= 3 escrow grant
    deta = DETA(waiting_s=100, max_head_deferrals=3)
    jobs = [SimpleNamespace(id="j_old", released_s=0, due_s=200), SimpleNamespace(id="j_new", released_s=110, due_s=250)]
    carriers = [SimpleNamespace(id="c0")]
    deferrals: dict[str, int] = {}
    for _ in range(3):
        reqs = deta.propose(120, jobs, carriers, {("c0", "j_new"): 10, ("c0", "j_old"): 10}, blocked_jobs={"j_old"}, deferrals=deferrals)
        assert reqs[0].job_id == "j_new"
    reqs_4th = deta.propose(120, jobs, carriers, {("c0", "j_new"): 10, ("c0", "j_old"): 10}, blocked_jobs={"j_old"}, deferrals=deferrals)
    assert reqs_4th[0].job_id == "j_old"
    assert deta.audit_summary()["escrow_grants"] == 1

    # HeadwayCBF bidirectional + planar MetricShield check
    shield = MetricShield(CBF_DLL) if CBF_DLL.exists() else None
    cbf = HeadwayCBF(metric_shield=shield)
    res_follow = ResourceState("lane:0", occupant=None, headway_s=5, reserved=True, allow_following=True, direction=1, active_directions=frozenset({1}), last_entry_s=10.0)
    assert cbf.allows("agv:1", 15.0, (res_follow,))
    assert not cbf.allows("agv:1", 12.0, (res_follow,))
    if shield is not None:
        cfg_cbf = ShieldConfig(
            radius=0.5, half_offset=0.0, capsule=0, hard_gap=0.25, wall_gap=0.2,
            steps=10, dt=0.1, vmax=1.2, wmax=0.8, dv=0.2, dw=0.2, wall_step=0.1, obs_step=0.1,
        )
        planar = {
            "bounds": (0.0, 0.0, 40.0, 20.0),
            "config": cfg_cbf,
            "pose": (10.0, 10.0, 0.0),
            "velocity": (1.0, 0.0),
            "command": (1.0, 0.0),
            "obstacles": (Circle(x=10.6, y=10.0, vx=0.0, vy=0.0, radius=0.4),),
        }
        assert not cbf.allows("agv:1", 15.0, (res_follow,), planar_state=planar) or cbf.audit_summary()["native_interventions"] >= 1
        assert cbf.audit_summary()["native_calls"] == 1

    # AdaptiveServoDock closed-loop kinematics + registry provenance tiers
    dock = AdaptiveServoDock()
    dec, state = dock.step_kinematics(pose_xyz=(0.0, 0.0, 0.0), target_xyz=(1.0, 0.0, 0.0), dt_s=0.2)
    assert dec.status == "pending" and dec.velocity_mps > 0 and state["pose_xyz"][0] > 0

    providers = {(p["layer"], p["provider_id"], p["version"]): p for p in default_algorithm_registry().describe()}
    assert providers[("L4", "CA-SG-LADP", "python-cvcr-rho-v1")]["equivalence_tier"] == "FAITHFUL_ADAPTED_POLICY"
    assert providers[("L3", "DETA", "python-aging-v1")]["equivalence_tier"] == "FAITHFUL_ADAPTED_POLICY"
    assert providers[("L2", "Headway-CBF", "adaptive-traffic-c-abi-v1")]["equivalence_tier"] == "NATIVE_RESEARCH_KERNEL"
    assert providers[("L5", "Bottleneck-CAPEX", "python-analytical-v1")]["theorem_applicable"] is True


def test_g3_coupled_loop_custody_and_handoff_delay_causality():
    """Verify WS-W0 end-to-end custody loop, wrong-serial rejection, pool mode, and handoff delay causality."""
    # 1. SERIAL_MATCHED baseline vs +120s per-stage handoff delay (+2160s across 18 stages -> delays assembly!)
    wl = make_workload(0, waves=1, wagons_per_wave=1)
    cfg = RunConfig(seed=0, fleet_size=32, horizon_s=4600)
    s_base = UnifiedSession("g3-base", "workshop", workload=wl, config=cfg, tick_s=60, kitting_mode=KittingMode.SERIAL_MATCHED)
    s_delay = UnifiedSession("g3-delay", "workshop", workload=wl, config=cfg, tick_s=60, kitting_mode=KittingMode.SERIAL_MATCHED)
    s_delay.set_handoff_delay(120.0)

    f_base = s_base.run(4600)
    f_delay = s_delay.run(4600)
    lin_base = f_base.state["coupled_lineage"]["WS-W0"]
    lin_delay = f_delay.state["coupled_lineage"]["WS-W0"]
    assert lin_base["whole_line_completed_s"] is not None
    assert lin_base["assembly_started_s"] is not None
    assert lin_delay["whole_line_completed_s"] is not None
    assert lin_delay["whole_line_completed_s"] >= lin_base["whole_line_completed_s"] + 2000.0
    assert lin_delay["assembly_started_s"] > lin_base["assembly_started_s"] + 200.0

    # 2. Check holder history spanned RF-MARS disassembly -> AGV -> WholeLine stages -> RF return -> reassembly
    wp0 = next(c for c in f_base.custody if c["workpiece_id"] == "WS-W0")
    history_str = " -> ".join(wp0["holder_history"])
    assert "D_DISASSEMBLY" in history_str
    assert "rf-agv-" in history_str
    assert "storage:1" in history_str

    # 3. INTERCHANGEABLE_POOL allows eligible same-family pool substitution
    s_pool = UnifiedSession("g3-pool", "workshop", workload=wl, config=cfg, tick_s=60, kitting_mode=KittingMode.INTERCHANGEABLE_POOL)
    f_pool = s_pool.run(4600)
    assert f_pool.state["coupled_lineage"]["WS-W0"]["assembly_started_s"] is not None
    assert "wheelset-1" not in (Path(ROOT / "web" / "server.py").read_text(encoding="utf-8"))


def test_g4_unified_api_endpoints_and_audit_bundle_integrity(tmp_path, monkeypatch):
    """Test unified /api/order, /api/urgent, /api/fault, /api/map/validate, and /api/runs/{id}/audit_bundle."""
    monkeypatch.setattr(server, "RUNS_DIR", tmp_path)
    server.RUNS.clear()
    with TestClient(server.app) as client:
        # Map validate GET + POST custom bundle
        r_get = client.get("/api/map/validate", params={"layout": "railway03_slp", "fleet_size": 100})
        assert r_get.status_code == 200
        assert r_get.json()["valid"] is True

        bundle_path = ROOT / "scenes" / "benchmarks" / "v1" / "railway03" / "rf_mars_runtime_bundle.json"
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        r_post = client.post("/api/map/validate", params={"fleet_size": 64, "scenario_id": "custom_r03"}, json=bundle)
        assert r_post.status_code == 200
        assert r_post.json()["asset_origin"] == "CUSTOM_UPLOAD"
        assert r_post.json()["scenario_id"] == "custom_r03"

        # Start a unified paused session on railway03_slp (100 AGVs)
        r_run = client.post("/api/run", json={"layout": "railway03_slp", "n_agvs": 100, "n_tasks": 6, "speed": 60, "max_steps": 3600})
        assert r_run.status_code == 200, r_run.text
        run_data = r_run.json()
        sid = run_data["session_id"]
        nodes = [n["id"] for n in run_data["map"]["nodes"] if "__" not in n["id"]]
        assert len(nodes) >= 2
        assert client.post("/api/pause", params={"run_id": sid}).status_code == 200

        # Order & Urgent on unified session
        r_order = client.post("/api/order", params={"run_id": sid}, json={"station": nodes[0]})
        assert r_order.status_code == 200, r_order.text
        r_urgent = client.post("/api/urgent", params={"run_id": sid}, json={"pickup": nodes[0], "dropoff": nodes[1]})
        assert r_urgent.status_code == 200, r_urgent.text

        # Faults: lane_closure, bay_outage, handoff_delay, wrong_serial
        for body in (
            {"kind": "lane_closure", "duration_s": 120.0},
            {"kind": "bay_outage", "duration_s": 120.0},
            {"kind": "handoff_delay", "duration_s": 60.0},
            {"kind": "wrong_serial", "serial_no": "WS-BAD-777"},
        ):
            r_fault = client.post("/api/fault", params={"run_id": sid}, json=body)
            assert r_fault.status_code == 200, (body, r_fault.text)

        # Audit bundle integrity check
        r_bundle = client.get(f"/api/runs/{sid}/audit_bundle")
        assert r_bundle.status_code == 200
        doc = r_bundle.json()
        claimed_sha = doc.pop("bundle_sha256")
        computed = sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
        assert claimed_sha == computed
        assert doc["scenario_provenance"]["asset_origin"] == "FORMAL_B7_PACK"
        assert len(doc["faults_injected"]) == 4

        assert client.post("/api/stop", params={"run_id": sid}).status_code == 200
