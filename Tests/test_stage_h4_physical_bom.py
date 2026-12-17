"""H4 acceptance tests for serialized physical BOM and independent demand."""

from dataclasses import FrozenInstanceError

from amr_sched.rf_mars.hetero_fleet import HEAVY, LIGHT, MEDIUM
from amr_sched.unified_runtime.physical_bom import (
    EVIDENCE_TIER_9PART,
    OWNER_STATES,
    PART_FAMILY_COUNTS,
    BatchingContract,
    ExpectedDemandLedger,
    PartInstance,
    expected_legs_for_wagon,
    generate_wagon_bom_9part,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def expect_raises(action, message: str) -> None:
    try:
        action()
    except ValueError:
        return
    raise AssertionError(message)


def require_clean(ledger: ExpectedDemandLedger, total: int) -> None:
    conservation = ledger.ownership.verify_conservation()
    require(conservation["total_instances"] == total, "wrong conserved instance count")
    for field in ("ownership_violations", "genealogy_violations", "unmatched_parts"):
        require(not conservation[field], f"conservation failure in {field}: {conservation[field]}")


class Replay:
    """Deterministic event driver; demand recording remains independent of custody."""

    def __init__(self, contract: BatchingContract, wagon_count: int = 1) -> None:
        self.ledger = ExpectedDemandLedger()
        self.contract = contract
        self.clock = 0.0
        self.legs = {}
        for wagon_id in range(wagon_count):
            specs = self.ledger.induct_wagon(wagon_id, self.tick(), contract)
            self.legs[wagon_id] = specs
            require_clean(self.ledger, 9 * (wagon_id + 1))

    def tick(self) -> float:
        self.clock += 1.0
        return self.clock

    @staticmethod
    def one(specs, kind: str, phase_suffix: str, part_id: str | None = None):
        matches = [
            spec
            for spec in specs
            if spec.kind == kind
            and spec.phase.endswith(phase_suffix)
            and (part_id is None or spec.part_ids == (part_id,))
        ]
        require(len(matches) == 1, f"expected one {kind}/{phase_suffix} leg, got {matches}")
        return matches[0]

    def release(self, spec) -> None:
        self.ledger.record_job_released(spec.leg_key, f"job:{spec.leg_key}", self.tick())

    def delivery(self, spec, carrier: str) -> None:
        self.ledger.record_verified_delivery(
            spec.leg_key,
            f"job:{spec.leg_key}",
            carrier,
            f"receipt:{spec.leg_key}",
            self.tick(),
            vehicle_class=HEAVY,
        )
        require_clean(self.ledger, 9 * len(self.legs))

    def outbound(self, spec, *, service: bool = True) -> None:
        require(spec.phase.endswith("outbound"), "not an outbound leg")
        self.release(spec)
        self.ledger.ownership.disassemble(spec.part_ids, self.tick())
        carrier = f"carrier:{spec.leg_key}"
        self.ledger.ownership.dispatch(spec.part_ids, carrier, spec.leg_key, self.tick())
        self.ledger.ownership.deliver(spec.part_ids, self.tick())
        self.delivery(spec, carrier)
        if service:
            self.ledger.ownership.service(spec.part_ids, self.tick())
        require_clean(self.ledger, 9 * len(self.legs))

    def returned(self, spec) -> None:
        require(spec.phase.endswith("return"), "not a return leg")
        self.release(spec)
        if spec.kind == "bogie" and self.contract.process_topology_mode == "nested_blocks":
            self.ledger.ownership.reassemble_bogie(spec.wagon_id, spec.part_ids[0], self.tick())
        carrier = f"carrier:{spec.leg_key}"
        self.ledger.ownership.dispatch(spec.part_ids, carrier, spec.leg_key, self.tick())
        self.ledger.ownership.deliver(spec.part_ids, self.tick())
        self.delivery(spec, carrier)
        require_clean(self.ledger, 9 * len(self.legs))

    def process_bogie(self, wagon_id: int, bogie_ordinal: int) -> None:
        specs = self.legs[wagon_id]
        bogie_id = f"W{wagon_id:05d}/B{bogie_ordinal}"
        outbound = self.one(specs, "bogie", "outbound", bogie_id)
        self.outbound(outbound, service=False)
        wheelset_out = [
            spec
            for spec in specs
            if spec.kind == "wheelset"
            and spec.phase == "nested_outbound"
            and spec.parent_id == bogie_id
        ]
        for spec in wheelset_out:
            self.outbound(spec)
        self.ledger.ownership.service((bogie_id,), self.tick())
        wheelset_back = [
            spec
            for spec in specs
            if spec.kind == "wheelset"
            and spec.phase == "nested_return"
            and spec.parent_id == bogie_id
        ]
        for spec in wheelset_back:
            self.returned(spec)
        self.returned(self.one(specs, "bogie", "return", bogie_id))

    def process_direct(self, wagon_id: int, kind: str) -> None:
        specs = self.legs[wagon_id]
        outbound = [spec for spec in specs if spec.kind == kind and spec.phase == "outbound"]
        for spec in outbound:
            self.outbound(spec)
        returned = [spec for spec in specs if spec.kind == kind and spec.phase == "return"]
        for spec in returned:
            self.returned(spec)

    def finish(self, wagon_id: int) -> None:
        require(self.ledger.ownership.can_reassemble_wagon(wagon_id), "wagon should be joinable")
        self.ledger.ownership.reassemble_wagon(wagon_id, self.tick())
        require_clean(self.ledger, 9 * len(self.legs))


def test_genealogy_and_static_leg_count_formula() -> None:
    expected_ids = (
        "W00000/B1",
        "W00000/B2",
        "W00000/B1/WS1",
        "W00000/B1/WS2",
        "W00000/B2/WS1",
        "W00000/B2/WS2",
        "W00000/C1",
        "W00000/C2",
        "W00000/V1",
    )
    parts = generate_wagon_bom_9part(0)
    require(tuple(part.instance_id for part in parts) == expected_ids, "incorrect nine-part BOM")
    require(PART_FAMILY_COUNTS == {"bogie": 2, "wheelset": 4, "coupler": 2, "brake_valve": 1}, "counts")
    require(len({part.serial_no for part in parts}) == 9, "serial numbers must be unique")
    require(parts[0].serial_no == "SN-W00000-B1", "bad bogie serial")
    require(parts[2].serial_no == "SN-W00000-B1-WS1", "bad wheelset serial")
    require(parts[2].parent_id == "W00000/B1", "bad wheelset genealogy")
    for part in parts:
        try:
            part.parent_id = "forged"
        except FrozenInstanceError:
            pass
        else:
            raise AssertionError("frozen PartInstance accepted mutation")
    single = BatchingContract.single_part()
    batched = BatchingContract.legal_carrier_batched()
    custom = BatchingContract(
        "custom", {"bogie": 2, "wheelset": 2, "coupler": 2, "brake_valve": 1}
    )
    for contract, count in ((single, 18), (batched, 12), (custom, 10)):
        legs = expected_legs_for_wagon(0, contract)
        formula = 2 * sum(
            (PART_FAMILY_COUNTS[kind] + contract.max_batch_by_kind[kind] - 1)
            // contract.max_batch_by_kind[kind]
            for kind in PART_FAMILY_COUNTS
        )
        require(len(legs) == count == formula, "leg count does not match static formula")
        require(len({leg.leg_key for leg in legs}) == count, "leg keys must be unique")
        require(
            {part_id for leg in legs if leg.phase.endswith("outbound") for part_id in leg.part_ids}
            == set(expected_ids),
            "outbound demand does not cover every part exactly",
        )
    nested_ws = [leg for leg in expected_legs_for_wagon(0, batched) if leg.kind == "wheelset"]
    require(
        all(leg.origin_stage == "bogie" for leg in nested_ws if leg.phase == "nested_outbound"),
        "nested wheelset origin",
    )
    require(all(leg.dest_stage == "bogie" for leg in nested_ws if leg.phase == "nested_return"), "join")
    flat = expected_legs_for_wagon(0, BatchingContract.single_part("flat_4branch"))
    require(all(leg.origin_stage == "disassembly" for leg in flat if leg.phase == "outbound"), "flat")
    require(all(leg.phase in {"outbound", "return"} for leg in flat), "flat phases")


def test_batching_contract_rejects_illegal_batches_and_payload_overflow() -> None:
    parts = generate_wagon_bom_9part(0)
    by_id = {part.instance_id: part for part in parts}
    batched = BatchingContract.legal_carrier_batched()
    single = BatchingContract.single_part()
    batched.validate_batch((by_id["W00000/B1/WS1"], by_id["W00000/B1/WS2"]), HEAVY)
    batched.validate_batch((by_id["W00000/C1"], by_id["W00000/C2"]), HEAVY)
    single.validate_batch((by_id["W00000/B1"],), HEAVY)
    single.validate_batch((by_id["W00000/B1/WS1"],), MEDIUM)
    single.validate_batch((by_id["W00000/C1"],), MEDIUM)
    single.validate_batch((by_id["W00000/V1"],), LIGHT)
    cases = (
        lambda: batched.validate_batch((), HEAVY),
        lambda: batched.validate_batch((parts[0], parts[2]), HEAVY),
        lambda: batched.validate_batch((parts[0], generate_wagon_bom_9part(1)[0]), HEAVY),
        lambda: batched.validate_batch(
            (by_id["W00000/B1/WS1"], by_id["W00000/B2/WS1"]), HEAVY
        ),
        lambda: batched.validate_batch((parts[0], parts[0]), HEAVY),
        lambda: batched.validate_batch(
            (by_id["W00000/B1/WS1"], by_id["W00000/B1/WS2"]), MEDIUM
        ),
        lambda: batched.validate_batch((by_id["W00000/C1"], by_id["W00000/C2"]), MEDIUM),
        lambda: single.validate_batch((by_id["W00000/B1"],), MEDIUM),
        lambda: single.validate_batch((by_id["W00000/B1/WS1"],), LIGHT),
        lambda: single.validate_batch((by_id["W00000/C1"], by_id["W00000/C2"]), HEAVY),
    )
    for index, action in enumerate(cases):
        expect_raises(action, f"illegal batch case {index} was accepted")
    forged = PartInstance("bad", 0, "unknown", 1, "W00000", "bad")
    expect_raises(lambda: single.validate_batch((forged,), HEAVY), "unknown kind accepted")


def test_two_wagon_nested_lifecycle_batched_and_single_part() -> None:
    for contract, legs_per_wagon in (
        (BatchingContract.legal_carrier_batched(), 12),
        (BatchingContract.single_part(), 18),
    ):
        replay = Replay(contract, wagon_count=2)
        for wagon_id in (0, 1):
            replay.process_bogie(wagon_id, 1)
            replay.process_bogie(wagon_id, 2)
            replay.process_direct(wagon_id, "coupler")
            replay.process_direct(wagon_id, "brake_valve")
            for bogie_ordinal in (1, 2):
                bogie_id = f"W{wagon_id:05d}/B{bogie_ordinal}"
                require(
                    replay.ledger.ownership.state_of(bogie_id) == "AT_JOIN",
                    "reassembled bogie must return to assembly",
                )
                children = [
                    part
                    for part in generate_wagon_bom_9part(wagon_id)
                    if part.parent_id == bogie_id
                ]
                require(
                    all(
                        replay.ledger.ownership.state_of(child.instance_id) == "REASSEMBLED"
                        and replay.ledger.ownership.holder_of(child.instance_id) == bogie_id
                        for child in children
                    ),
                    "child wheelsets did not rejoin their exact parent",
                )
            replay.finish(wagon_id)
            states = [
                replay.ledger.ownership.state_of(part.instance_id)
                for part in generate_wagon_bom_9part(wagon_id)
            ]
            require(states == ["REASSEMBLED"] * 9, "final wagon is not nine-part assembled")
        report = replay.ledger.reconcile()
        require(report["expected_legs_count"] == 2 * legs_per_wagon, "wrong demand denominator")
        require(report["released_legs_count"] == 2 * legs_per_wagon, "not all jobs released")
        require(report["verified_agv_legs_count"] == 2 * legs_per_wagon, "not all verified")
        require(report["agv_required_coverage_pct"] == 100.0, "coverage must be 100%")
        require(not report["missing_unreleased_legs"], "unexpected unreleased demand")
        require(not report["outstanding_legs"], "unexpected outstanding demand")
        require(report["completed_wagons"] == 2, "both wagons must complete")
        require(report["wms_expected_consumables"] == {"bearing": 8, "seal": 8, "brake_shoe": 8}, "WMS")
        require(report["evidence_tier"] == EVIDENCE_TIER_9PART, "wrong evidence tier")
        require(not report["conservation"]["in_transit_parts"], "parts left in transit")
        require(OWNER_STATES[-1] == "REASSEMBLED", "state ordering")


def test_missing_wheelset_return_blocks_parent_and_wagon() -> None:
    replay = Replay(BatchingContract.single_part())
    specs = replay.legs[0]
    bogie_id = "W00000/B1"
    replay.outbound(replay.one(specs, "bogie", "outbound", bogie_id), service=False)
    for ordinal in (1, 2):
        wheelset_id = f"{bogie_id}/WS{ordinal}"
        replay.outbound(replay.one(specs, "wheelset", "outbound", wheelset_id))
    replay.ledger.ownership.service((bogie_id,), replay.tick())
    replay.returned(replay.one(specs, "wheelset", "return", f"{bogie_id}/WS1"))
    before = replay.ledger.snapshot()
    require(not replay.ledger.ownership.can_reassemble_bogie(0, bogie_id), "missing WS2 accepted")
    expect_raises(
        lambda: replay.ledger.ownership.reassemble_bogie(0, bogie_id, replay.tick()),
        "bogie reassembled with missing wheelset",
    )
    replay.process_bogie(0, 2)
    replay.process_direct(0, "coupler")
    replay.process_direct(0, "brake_valve")
    require(not replay.ledger.ownership.can_reassemble_wagon(0), "wagon assembled without WS2")
    expect_raises(
        lambda: replay.ledger.ownership.reassemble_wagon(0, replay.tick()),
        "wagon reassembly accepted outstanding wheelset",
    )
    require(replay.ledger.ownership.state_of(f"{bogie_id}/WS2") == "SERVICED", "WS2 state changed")
    require(replay.ledger.ownership.state_of(bogie_id) == "AT_SUBLINE", "bogie escaped subline")
    require_clean(replay.ledger, 9)
    require(before != replay.ledger.snapshot(), "later valid replay events were not recorded")


def test_parent_swaps_double_dispatch_and_return_before_outbound_are_atomic_failures() -> None:
    replay = Replay(BatchingContract.single_part(), wagon_count=2)
    specs = replay.legs[0]
    bogie_id = "W00000/B1"
    wheelset_id = f"{bogie_id}/WS1"
    replay.outbound(replay.one(specs, "bogie", "outbound", bogie_id), service=False)
    outbound_ws = replay.one(specs, "wheelset", "outbound", wheelset_id)
    replay.release(outbound_ws)
    replay.ledger.ownership.disassemble((wheelset_id,), replay.tick())
    replay.ledger.ownership.dispatch((wheelset_id,), "agv-out", outbound_ws.leg_key, replay.tick())
    before_double = replay.ledger.snapshot()
    expect_raises(
        lambda: replay.ledger.ownership.dispatch(
            (wheelset_id,), "agv-second", outbound_ws.leg_key, replay.tick()
        ),
        "in-transit part was assigned to a second carrier",
    )
    require(replay.ledger.snapshot() == before_double, "double dispatch mutated ledger")
    replay.ledger.ownership.deliver((wheelset_id,), replay.tick())
    replay.delivery(outbound_ws, "agv-out")
    replay.ledger.ownership.service((wheelset_id,), replay.tick())
    replay.outbound(replay.one(specs, "wheelset", "outbound", f"{bogie_id}/WS2"))
    replay.ledger.ownership.service((bogie_id,), replay.tick())
    returned = replay.one(specs, "wheelset", "return", wheelset_id)
    replay.release(returned)
    replay.ledger.ownership.dispatch((wheelset_id,), "agv-back", returned.leg_key, replay.tick())
    for wrong_parent in ("W00000/B2", "W00001/B1"):
        before_swap = replay.ledger.snapshot()
        expect_raises(
            lambda wrong_parent=wrong_parent: replay.ledger.ownership.deliver(
                (wheelset_id,), replay.tick(), holder_id=wrong_parent
            ),
            f"wheelset swapped into {wrong_parent}",
        )
        require(replay.ledger.snapshot() == before_swap, "rejected parent swap mutated state")
    replay.ledger.ownership.deliver((wheelset_id,), replay.tick())
    replay.delivery(returned, "agv-back")
    replay.returned(replay.one(specs, "wheelset", "return", f"{bogie_id}/WS2"))
    require(replay.ledger.ownership.can_reassemble_bogie(0, bogie_id), "exact children should join")
    fresh = ExpectedDemandLedger()
    fresh_specs = fresh.induct_wagon(0, 0.0, BatchingContract.single_part())
    return_spec = next(spec for spec in fresh_specs if spec.phase == "return")
    fresh.record_job_released(return_spec.leg_key, "early-return", 1.0)
    before_early = fresh.snapshot()
    expect_raises(
        lambda: fresh.ownership.dispatch(
            return_spec.part_ids, "early-agv", return_spec.leg_key, 2.0
        ),
        "return before outbound was accepted",
    )
    require(fresh.snapshot() == before_early, "early return mutated ownership")


def test_demand_reconciliation_rejections_and_missing_job_denominator() -> None:
    ledger = ExpectedDemandLedger()
    specs = ledger.induct_wagon(0, 0.0, BatchingContract.legal_carrier_batched())
    omitted = specs[-1]
    for spec in specs[:-1]:
        ledger.record_job_released(spec.leg_key, f"job:{spec.leg_key}", 1.0)
    report = ledger.reconcile()
    require(omitted.leg_key in report["missing_unreleased_legs"], "omitted job vanished")
    require(report["expected_legs_count"] == 12, "denominator derived from jobs")
    require(report["released_legs_count"] == 11, "released count")
    require(report["agv_required_coverage_pct"] < 100.0, "missing job still claims full coverage")
    first = specs[0]
    expect_raises(
        lambda: ledger.record_job_released("unknown", "bad", 2.0), "unknown leg release accepted"
    )
    expect_raises(
        lambda: ledger.record_job_released(first.leg_key, "duplicate", 2.0),
        "duplicate release accepted",
    )
    expect_raises(
        lambda: ledger.record_verified_delivery(
            first.leg_key, "wrong-job", "agv", "r0", 2.0, vehicle_class=HEAVY
        ),
        "mismatched job accepted",
    )
    incompatible = next(spec for spec in specs if len(spec.part_ids) > 1)
    expect_raises(
        lambda: ledger.record_verified_delivery(
            incompatible.leg_key,
            f"job:{incompatible.leg_key}",
            "agv",
            "r1",
            2.0,
            vehicle_class=MEDIUM,
        ),
        "incompatible vehicle accepted",
    )
    ledger.record_verified_delivery(
        first.leg_key, f"job:{first.leg_key}", "agv", "receipt-unique", 2.0, vehicle_class=HEAVY
    )
    second = specs[1]
    before = ledger.snapshot()
    expect_raises(
        lambda: ledger.record_verified_delivery(
            second.leg_key,
            f"job:{second.leg_key}",
            "agv",
            "receipt-unique",
            2.0,
            vehicle_class=HEAVY,
        ),
        "duplicate receipt accepted",
    )
    require(ledger.snapshot() == before, "failed delivery mutated demand ledger")
    horizon = ledger.reconcile(horizon_s=0.5)
    require(horizon["expected_legs_count"] == 12, "horizon changed static denominator")
    require(horizon["released_legs_count"] == 0, "future releases leaked into horizon")


def test_snapshot_restore_has_exact_parity() -> None:
    replay = Replay(BatchingContract.legal_carrier_batched(), wagon_count=2)
    replay.process_bogie(0, 1)
    replay.process_direct(0, "coupler")
    saved = replay.ledger.snapshot()
    report = replay.ledger.reconcile()
    receipts = replay.ledger.ownership.receipts
    replay.process_bogie(0, 2)
    replay.process_direct(1, "coupler")
    require(replay.ledger.snapshot() != saved, "snapshot did not detach later state")
    replay.ledger.restore(saved)
    require(replay.ledger.snapshot() == saved, "snapshot/restore is not bit-identical")
    require(replay.ledger.reconcile() == report, "reconciliation changed after restore")
    require(replay.ledger.ownership.receipts == receipts, "receipt history changed after restore")
    restored = ExpectedDemandLedger()
    restored.restore(saved)
    require(restored.snapshot() == saved, "restore into a fresh ledger differs")
    require(restored.reconcile() == report, "fresh restored ledger reconciliation differs")
    expect_raises(lambda: replay.ledger.restore(object()), "invalid snapshot accepted")
