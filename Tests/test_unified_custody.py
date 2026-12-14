"""Verify Gate G5 / Module M5 custody contracts and scenario discovery."""

from dataclasses import replace
from pathlib import Path

import pytest

from amr_sched.unified_runtime import (
    AssignedUnit,
    CarrierId,
    CustodyChange,
    CustodyError,
    CustodyStore,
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
    list_scenarios,
    load_scenario,
    scenario_loader,
)

_WORKPIECE = WorkpieceId("wheelset-1")
_JOB = JobId("job-1")
_LINE = LineId("line-1")
_CARRIER = CarrierId("amr-1")
_PICKUP_BAY = HolderId("pickup-bay")
_DELIVERY_BAY = HolderId("assembly-bay")
_EXPECTED_REVISION = 7
_LINEAGE = (
    ReceiptStage.TASK_RELEASE,
    ReceiptStage.ROUTE_REQUEST,
    ReceiptStage.CLAIM,
    ReceiptStage.MOTION_GRANT,
    ReceiptStage.MOTION_RECEIPT,
    ReceiptStage.ROUTE_RECEIPT,
    ReceiptStage.DELIVERY_RECEIPT,
)


def test_workshop_scenario_has_62_nodes():
    """Load the original workshop with its full navigation graph."""
    scenario = load_scenario("workshop")

    assert scenario.scenario_id == scenario.asset_id == "workshop"
    assert not scenario.metadata_only
    assert scenario.node_count == len(scenario.nodes) == 62
    assert scenario.edges


@pytest.mark.parametrize("scenario_id", ["MAP-02 v2", "wheelset_workshop_v2"])
def test_wheelset_scenario_has_expected_dimensions(scenario_id):
    """Load the 258 by 72 metre wheelset layout under either registered ID."""
    scenario = load_scenario(scenario_id)

    assert scenario.scenario_id == scenario.asset_id == scenario_id
    assert not scenario.metadata_only
    assert scenario.bounds_m == (258.0, 72.0)
    assert scenario.node_count == len(scenario.nodes) > 0
    assert scenario.edges
    assert scenario.lines


@pytest.mark.parametrize("scenario_id", ["MAP01_v2", "Workshop-F"])
def test_rf_mars_scenario_loads_facilities(scenario_id):
    """Load the RF-MARS navigation graph and its service facilities."""
    scenario = load_scenario(scenario_id)

    assert scenario.scenario_id == scenario.asset_id == scenario_id
    assert not scenario.metadata_only
    assert all(extent > 0 for extent in scenario.bounds_m)
    assert scenario.node_count == len(scenario.nodes) > 0
    assert scenario.edges
    assert scenario.stations
    assert scenario.bays


@pytest.mark.parametrize(
    ("scenario_id", "export_directory"),
    [("railway01", "railway01"), ("railway02", "railway02"), ("railway03_slp", "railway03")],
)
def test_railway_scenario_reflects_export_availability(scenario_id, export_directory):
    """Load each formal B7 railway graph with SHA-256 verification and six-graph bundle."""
    root = Path(__file__).resolve().parents[1]
    directory = Path("scenes/benchmarks/v1") / export_directory
    export_paths = {
        (directory / name).as_posix()
        for name in ("rf_mars_runtime_bundle.json", "web_console_map.json")
        if (root / directory / name).is_file()
    }

    scenario = load_scenario(scenario_id)

    assert scenario.scenario_id == scenario.asset_id == scenario_id
    assert scenario.asset_origin == "FORMAL_B7_PACK"
    assert scenario.asset_sha256 and len(scenario.asset_sha256) == 64
    assert set(scenario.source_paths) == export_paths
    assert not scenario.metadata_only
    assert all(extent > 0 for extent in scenario.bounds_m)
    assert scenario.node_count == len(scenario.nodes) > 0
    assert scenario.edges
    assert {"G1", "G2", "G3", "G4", "G5", "G6"} <= set(scenario.runtime_bundle.keys())


def test_scenario_registry_includes_gate_g5_assets():
    """Discover every requested layout by its exact scenario ID."""
    assert {
        "workshop",
        "MAP-02 v2",
        "wheelset_workshop_v2",
        "MAP01_v2",
        "Workshop-F",
        "ring",
        "grid",
        "hub",
        "railway01",
        "railway02",
        "railway03_slp",
    } <= set(list_scenarios())


@pytest.mark.parametrize("scenario_id", ["ring", "grid", "hub"])
def test_benchmark_scenario_exposes_graph_and_presets(scenario_id):
    """Load synthetic layouts with usable graph and shift metadata."""
    scenario = load_scenario(scenario_id)

    assert scenario.scenario_id == scenario.asset_id == scenario_id
    assert not scenario.metadata_only
    assert all(extent > 0 for extent in scenario.bounds_m)
    assert scenario.node_count == len(scenario.nodes) > 0
    assert scenario.edges is scenario.lanes
    assert scenario.edges
    assert scenario.shift_presets == ("8h", "16h", "20h", "24h")
    assert scenario.source_paths == ()


@pytest.mark.parametrize("scenario_id", ["railway01", "railway02", "railway03_slp"])
def test_railway_scenario_falls_back_with_no_exports(scenario_id, monkeypatch, tmp_path):
    """Forbid silent fallback by default and mark explicit fallback/metadata origins."""
    monkeypatch.setattr(scenario_loader, "_ROOT", tmp_path)
    with pytest.raises(FileNotFoundError, match="Formal B7"):
        load_scenario(scenario_id)

    fallback = load_scenario(scenario_id, allow_synthetic_fallback=True)
    assert fallback.asset_origin == "SYNTHETIC_FALLBACK"
    assert fallback.node_count == 12

    scenario = load_scenario(scenario_id, strict_assets=False)
    assert scenario.scenario_id == scenario.asset_id == scenario_id
    assert scenario.metadata_only is True
    assert scenario.asset_origin == "METADATA_ONLY"
    assert scenario.bounds_m == (0.0, 0.0)
    assert scenario.node_count == 0
    assert scenario.nodes == scenario.edges == scenario.source_paths == ()


def _receipt(stage: ReceiptStage, parent: Receipt | None = None) -> Receipt:
    """Build the contract for one stage of the same job and workpiece."""
    return Receipt(
        id=ReceiptId(stage.value),
        stage=stage,
        parent_id=parent.id if parent is not None else None,
        job_id=_JOB,
        line_id=_LINE,
        workpiece_id=_WORKPIECE,
        carrier_id=_CARRIER if parent is not None else None,
        attempt=1,
        time_s=0.0,
    )


def _commit_lineage(store: CustodyStore, stages: tuple[ReceiptStage, ...]) -> tuple[Receipt, ...]:
    """Commit the given stages in order, starting at the task release."""
    receipts = []
    parent = None
    for stage in stages:
        parent = store.record_receipt(_receipt(stage, parent))
        receipts.append(parent)
    return tuple(receipts)


def _motion_receipt(store: CustodyStore) -> Receipt:
    """Commit through the motion grant and prepare the observed motion receipt."""
    grant = _commit_lineage(store, _LINEAGE[:4])[-1]
    return _receipt(ReceiptStage.MOTION_RECEIPT, grant)


def _observation(unit: AssignedUnit) -> ObservationEnvelope:
    """Report the physical unit observed for the current command."""
    return ObservationEnvelope(
        source_id="bay-reader",
        seq=12,
        sim_time_s=10.0,
        state_revision=_EXPECTED_REVISION,
        job_id=_JOB,
        stage_id=StageId("transfer"),
        line_id=_LINE,
        carrier_id=_CARRIER,
        workpiece_id=_WORKPIECE,
        attempt=1,
        unit_id=unit.unit_id,
        serial_no=unit.serial_no,
        family_id=unit.family_id,
        lot_id=unit.lot_id,
    )


@pytest.fixture
def pool_transfer() -> tuple[CustodyStore, Receipt, ObservationEnvelope]:
    """Prepare a pool transfer with an eligible observed unit and a reserved bay."""
    store = CustodyStore()
    store.register_workpiece(
        _WORKPIECE,
        kitting_mode=KittingMode.INTERCHANGEABLE_POOL,
        current_holder=_PICKUP_BAY,
        eligible_family="wheelset",
        eligible_lot="lot-42",
    )
    store.set_capacity(_DELIVERY_BAY, 1)
    store.reserve(_DELIVERY_BAY, _WORKPIECE)
    unit = AssignedUnit(UnitId("pool-unit-9"), "WS-009", "wheelset", "lot-42")
    return store, _motion_receipt(store), _observation(unit)


def test_custody_commits_all_seven_linked_contract_stages():
    """Follow committed parent IDs from delivery back to the task release."""
    store = CustodyStore()
    store.register_workpiece(
        _WORKPIECE,
        kitting_mode=KittingMode.INTERCHANGEABLE_POOL,
        current_holder=_PICKUP_BAY,
    )
    through_motion = _commit_lineage(store, _LINEAGE[:5])
    with pytest.raises(CustodyError, match="preceding stage"):
        store.record_receipt(_receipt(ReceiptStage.ROUTE_RECEIPT, through_motion[-2]))
    route = store.record_receipt(_receipt(ReceiptStage.ROUTE_RECEIPT, through_motion[-1]))
    delivery = store.record_receipt(_receipt(ReceiptStage.DELIVERY_RECEIPT, route))

    committed = store.receipts
    assert committed == (*through_motion, route, delivery)
    assert tuple(receipt.stage for receipt in committed) == _LINEAGE
    assert committed[0].parent_id is None
    for parent, child in zip(committed, committed[1:]):
        assert child.parent_id == parent.id
        assert store.get_receipt(child.parent_id) == parent


def test_serial_matched_rejects_mismatch_atomically():
    """Keep the prior holder, assigned unit, and receipts on a serial mismatch."""
    store = CustodyStore()
    original_unit = AssignedUnit(UnitId("matched-unit"), "WS-001")
    original = store.register_workpiece(
        _WORKPIECE,
        kitting_mode=KittingMode.SERIAL_MATCHED,
        current_holder=_PICKUP_BAY,
        expected_serial="WS-001",
        assigned_unit=original_unit,
    )
    receipt = _motion_receipt(store)
    previous_receipts = store.receipts
    wrong_unit = AssignedUnit(UnitId("other-unit"), "WS-002")

    with pytest.raises(CustodyError, match="serial does not match"):
        store.record_receipt(
            receipt,
            observation=_observation(wrong_unit),
            to_holder=_DELIVERY_BAY,
            expected_revision=_EXPECTED_REVISION,
        )

    assert store.workpieces[_WORKPIECE] == original
    assert store.receipts == previous_receipts


def test_interchangeable_pool_records_actual_unit_and_serial(pool_transfer):
    """Commit the eligible observed unit and record the holder transfer."""
    store, receipt, observation = pool_transfer
    assert store.workpieces[_WORKPIECE].assigned_unit is None

    accepted = store.record_receipt(
        receipt, observation=observation, to_holder=_DELIVERY_BAY, expected_revision=_EXPECTED_REVISION,
    )

    unit = AssignedUnit(UnitId("pool-unit-9"), "WS-009", "wheelset", "lot-42")
    workpiece = store.workpieces[_WORKPIECE]
    assert workpiece.assigned_unit == unit
    assert workpiece.current_holder == _DELIVERY_BAY
    assert workpiece.holder_history == (_PICKUP_BAY, _DELIVERY_BAY)
    assert accepted.custody_change == CustodyChange(_PICKUP_BAY, _DELIVERY_BAY, unit)
    assert store.get_receipt(accepted.id) is accepted


def test_duplicate_observation_returns_original_receipt_without_mutation(pool_transfer):
    """Replay the same source and sequence with a different receipt ID."""
    store, receipt, observation = pool_transfer
    accepted = store.record_receipt(
        receipt, observation=observation, to_holder=_DELIVERY_BAY, expected_revision=_EXPECTED_REVISION,
    )
    committed = store.checkpoint()
    duplicate = replace(observation, sim_time_s=observation.sim_time_s + 1)

    replayed = store.record_receipt(
        replace(receipt, id=ReceiptId("duplicate-motion-receipt")),
        observation=duplicate,
        to_holder=_DELIVERY_BAY,
        expected_revision=_EXPECTED_REVISION,
    )

    assert accepted.observation_id == (observation.source_id, observation.seq)
    assert replayed is accepted
    assert store.checkpoint() == committed


def test_stale_observation_revision_leaves_custody_unchanged(pool_transfer):
    """Reject a matching observation from before the command revision."""
    store, receipt, observation = pool_transfer
    committed = store.checkpoint()
    stale = replace(observation, state_revision=_EXPECTED_REVISION - 1)

    with pytest.raises(CustodyError, match="state revision"):
        store.record_receipt(
            receipt, observation=stale, to_holder=_DELIVERY_BAY, expected_revision=_EXPECTED_REVISION,
        )

    assert store.checkpoint() == committed


def test_custody_checkpoint_restore_preserves_state_and_indexes(pool_transfer):
    """Restore committed custody, reservations, and observation and lineage lookups."""
    store, receipt, observation = pool_transfer
    motion = store.record_receipt(
        receipt, observation=observation, to_holder=_DELIVERY_BAY, expected_revision=_EXPECTED_REVISION,
    )
    store.set_capacity(_PICKUP_BAY, 1)
    store.reserve(_PICKUP_BAY, _WORKPIECE)
    checkpoint = store.checkpoint()
    route = _receipt(ReceiptStage.ROUTE_RECEIPT, motion)
    accepted_route = store.record_receipt(route)

    restored = CustodyStore()
    restored.restore(checkpoint)

    assert restored.checkpoint() == checkpoint
    assert restored.get_receipt(motion.id) == motion
    assert restored.record_receipt(receipt, observation=observation) is motion
    assert restored.checkpoint() == checkpoint
    assert restored.record_receipt(route) == accepted_route
    assert restored.checkpoint() == store.checkpoint()
