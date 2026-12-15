"""Wave 2B runtime & wheelset hardening regressions (-O safety, custody, battery, R3/V400)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.battery_charging import BatteryLedger, DEFAULT_BATTERY_SPEC
from amr_sched.unified_runtime.custody import CustodyError, CustodyStore
from amr_sched.unified_runtime.models import (
    AssignedUnit,
    CarrierId,
    CustodyChange,
    HolderId,
    JobId,
    KittingMode,
    LineId,
    ObservationEnvelope,
    Receipt,
    ReceiptId,
    ReceiptStage,
    StageId,
    UnitId,
    WorkpieceId,
)
from tools.wheelset_scene.finishing_flow import FiniteStorage
from tools.wheelset_scene.material_supply import MaterialSupply

ROOT = Path(__file__).resolve().parents[1]


def test_python_optimize_preserves_whole_line_device_mutations():
    """P0-5: python -O must never elide tag_read / storage.reserve / storage.committed."""
    script = (
        "from amr_sched.unified_runtime.whole_line_adapter import WholeLineAdapter\n"
        "from tools.wheelset_scene.finishing_flow import STORAGE\n"
        "from tools.wheelset_scene.whole_line_runtime import ORIGIN, WholeLineRuntime\n"
        "if __debug__: raise SystemExit('expected -O')\n"
        "rt = WholeLineRuntime('opt-run', storage_capacity=2)\n"
        "adapter = WholeLineAdapter(runtime=rt)\n"
        "obs0 = {'entity': 'W1', 'xyz': list(ORIGIN), 'velocity': [0.0, 0.0, 0.0], "
        "'omega': 0.0, 'probe': 0.0, 'probe_velocity': 0.0, 'time_s': 0.0}\n"
        "if not rt.admit('W1', 0.0, observation=obs0): raise SystemExit('admit failed')\n"
        "worker = rt.workers['W1']\n"
        "worker.station = 'identification'\n"
        "c1 = worker.issue(0, 'device', 0.5)\n"
        "adapter._simulate_device(worker, c1, 1.0, obs0)\n"
        "if worker.tag != 'DEMO-W1': raise SystemExit(f'tag missing: {worker.tag!r}')\n"
        "before_free = worker.storage.free_slots()\n"
        "worker.commands['c2'] = {'station': 'storage_wait'}\n"
        "adapter._simulate_device(worker, 'c2', 2.0, obs0)\n"
        "if worker.storage.free_slots() != before_free - 1: raise SystemExit('reserve dropped under -O')\n"
        "obs_store = {'entity': 'W1', 'xyz': list(STORAGE), 'velocity': [0.0, 0.0, 0.0], "
        "'omega': 0.0, 'probe': 0.0, 'probe_velocity': 0.0, 'time_s': 3.0}\n"
        "worker.commands['c3'] = {'station': 'storage'}\n"
        "adapter._simulate_device(worker, 'c3', 3.0, obs_store)\n"
        "if worker.storage.reserved_token_for('W1') is not None: raise SystemExit('commit dropped under -O')\n"
        "if not any(s['occupant'] == 'W1' for s in worker.storage.slots): raise SystemExit('occupant missing')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-O", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"


def test_can_depart_at_rejects_bad_resource_parity_with_plan():
    """P1-2: can_depart_at must agree with plan() when footprint exceeds lane max_units."""
    from amr_sched.unified_runtime.rf_mars_engine import Step

    session = UnifiedSession.from_preset(
        "parity-bad-res",
        "railway03_slp",
        preset="M2-Ext",
        workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
        config=RunConfig(fleet_size=8, horizon_s=1200),
        tick_s=600,
    )
    cal = session._engine.calendar
    assert cal.follow_meta, "expected follow lanes on railway03_slp"
    lane_res = next(iter(sorted(cal.follow_meta)))
    max_units = cal.follow_meta[lane_res].get("max_units", 3)
    steps = (Step(lane_res, 5),)
    _, bad_res, claims = cal.plan(steps, 0, "probe-owner", latest_departure=0, footprint=max_units + 5)
    assert bad_res == lane_res
    assert claims is None
    assert cal.can_depart_at(steps, 0, footprint=max_units + 5) is False


def test_custody_releases_source_reservation_and_tracks_archived_observations():
    """P1-4: transfer clears source reservation, archive keeps observation dedup, set_capacity bumps version."""
    store = CustodyStore()
    v0 = store.checkpoint().version
    store.set_capacity("BAY_A", 1)
    store.set_capacity("BAY_B", 1)
    assert store.checkpoint().version == v0 + 2

    wp1 = WorkpieceId("wp1")
    wp2 = WorkpieceId("wp2")
    job1 = JobId("j1")
    line1 = LineId("line-1")
    carrier1 = CarrierId("C1")
    store.register_workpiece(
        wp1,
        kitting_mode=KittingMode.INTERCHANGEABLE_POOL,
        current_holder="BAY_A",
        eligible_family="wheelset",
        eligible_lot="lot-1",
    )
    store.reserve("BAY_A", wp1)

    parent = None
    for idx, stage in enumerate((
        ReceiptStage.TASK_RELEASE,
        ReceiptStage.ROUTE_REQUEST,
        ReceiptStage.CLAIM,
        ReceiptStage.MOTION_GRANT,
    ), start=1):
        parent = store.record_receipt(Receipt(
            id=ReceiptId(f"r{idx}"),
            stage=stage,
            parent_id=parent.id if parent else None,
            job_id=job1,
            line_id=line1,
            workpiece_id=wp1,
            carrier_id=carrier1 if parent else None,
            attempt=1,
            time_s=float(idx),
        ))

    unit = AssignedUnit(UnitId("u1"), "WS-001", "wheelset", "lot-1")
    obs = ObservationEnvelope(
        source_id="sim-reader",
        seq=1,
        sim_time_s=5.0,
        state_revision=1,
        job_id=job1,
        stage_id=StageId("transfer"),
        line_id=line1,
        carrier_id=carrier1,
        workpiece_id=wp1,
        attempt=1,
        unit_id=unit.unit_id,
        serial_no=unit.serial_no,
        family_id=unit.family_id,
        lot_id=unit.lot_id,
    )
    motion_receipt = Receipt(
        id=ReceiptId("r5"),
        stage=ReceiptStage.MOTION_RECEIPT,
        parent_id=parent.id,
        job_id=job1,
        line_id=line1,
        workpiece_id=wp1,
        carrier_id=carrier1,
        attempt=1,
        time_s=5.0,
        custody_change=CustodyChange(HolderId("BAY_A"), HolderId("BAY_B"), unit),
    )
    r5 = store.record_receipt(motion_receipt, observation=obs, to_holder="BAY_B")
    # BAY_A is now empty and unreserved, so wp2 can be registered there immediately.
    store.register_workpiece(wp2, kitting_mode=KittingMode.INTERCHANGEABLE_POOL, current_holder="BAY_A")
    assert store.get_workpiece(wp2).current_holder == HolderId("BAY_A")

    # Advance lineage so r5 is eligible for archiving, then verify obs cannot be re-committed.
    r6 = store.record_receipt(Receipt(
        id=ReceiptId("r6"),
        stage=ReceiptStage.ROUTE_RECEIPT,
        parent_id=r5.id,
        job_id=job1,
        line_id=line1,
        workpiece_id=wp1,
        carrier_id=carrier1,
        attempt=1,
        time_s=6.0,
    ))
    store.record_receipt(Receipt(
        id=ReceiptId("r7"),
        stage=ReceiptStage.DELIVERY_RECEIPT,
        parent_id=r6.id,
        job_id=job1,
        line_id=line1,
        workpiece_id=wp1,
        carrier_id=carrier1,
        attempt=1,
        time_s=7.0,
    ))
    archived = store.archive_completed_receipts(retain_latest=0)
    assert any(r.id == ReceiptId("r5") for r in archived)
    dup = Receipt(
        id=ReceiptId("r_dup"),
        stage=ReceiptStage.TASK_RELEASE,
        parent_id=None,
        job_id=JobId("j2"),
        line_id=line1,
        workpiece_id=wp2,
        carrier_id=None,
        attempt=1,
        time_s=8.0,
    )
    with pytest.raises(CustodyError, match="already committed and archived"):
        store.record_receipt(dup, observation=obs)


def test_battery_ledger_rejects_nonfinite_and_recharges_debt():
    """P1-5: NaN/inf inputs raise ValueError; strict JSON holds; charging repays negative energy debt."""
    ledger = BatteryLedger()
    ledger.register(1, DEFAULT_BATTERY_SPEC, initial_soc=0.5)
    with pytest.raises(ValueError):
        ledger.consume(1, distance_m=10.0, dt_s=float("nan"))
    with pytest.raises(ValueError):
        ledger.consume(1, distance_m=float("inf"), dt_s=1.0)
    with pytest.raises(ValueError):
        ledger.charge(1, dt_s=float("nan"))
    assert json.dumps(ledger.snapshot(), allow_nan=False)

    # Drive below zero raw energy, then charge partially into the debt.
    ledger.consume(1, distance_m=1e6, dt_s=100.0)
    raw_before = ledger.energy_kwh(1)
    assert raw_before < 0.0
    ledger.charge(1, dt_s=10.0)
    assert ledger.energy_kwh(1) > raw_before
    assert ledger.energy_kwh(1) < 0.0  # debt not erased by clamping base to 0.0


def test_v400_r3_deferral_callback_wired_and_3_or_4_args_compatible():
    """P1-6: M2-Ext-V4 installs real deferral callback accepting both 3-arg R3 and 4-arg calls."""
    session = UnifiedSession.from_preset(
        "v400-deferral-wire",
        "railway03_slp",
        preset="M2-Ext-V4",
        workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
        config=RunConfig(fleet_size=8, horizon_s=1200),
        tick_s=600,
    )
    cb = session._r3_runtime.config.deferral_signal
    assert cb is not None
    assert cb.__self__ is session._engine
    assert isinstance(cb(0, 0.4, 0.2), bool)
    assert isinstance(cb(0, 0.4, 0.2, 0.3), bool)
    proj = session._r3_runtime.battery_projection()
    assert "charger_booking_failures" in proj


def test_wheelset_multislot_storage_setter_and_supply_capacity_guards():
    """P2: FiniteStorage(capacity>1) refuses single-slot setter; MaterialSupply validates capacity."""
    storage = FiniteStorage("cap2", capacity=2)
    with pytest.raises(ValueError, match="capacity > 1"):
        storage.occupant = "W1"
    with pytest.raises(ValueError, match="capacity > 1"):
        storage.reserved = {"job": "W1", "command_id": "c1"}
    with pytest.raises(ValueError, match="capacity > 1"):
        storage.release_token = "tok"

    with pytest.raises(ValueError, match="positive int"):
        MaterialSupply("run", capacity=0)
    with pytest.raises(ValueError, match="positive int"):
        MaterialSupply("run", capacity=-1)
