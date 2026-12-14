"""Exercise Gate G4 against the measured eighteen-stage runtime."""

from dataclasses import replace

from amr_sched.unified_runtime.custody import CustodyStore
from amr_sched.unified_runtime.models import AssignedUnit, ObservationEnvelope, ReceiptStage
from amr_sched.unified_runtime.whole_line_adapter import (
    InMemoryObservationTransport, ReplayObservationTransport, WholeLineAdapter,
)
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, STORAGE_UNLOAD, WholeLineRuntime


def sample(entity, target, now):
    """Return a stopped measured pose for an identified entity."""
    return dict(entity=entity, xyz=target, velocity=(0, 0, 0), omega=0,
                probe=0, probe_velocity=0, time_s=now)


def envelope(command, target, now, seq, *, evidence=None):
    """Tag measured evidence with the command's original identities and revision."""
    return ObservationEnvelope(
        source_id="pose", seq=seq, sim_time_s=now, state_revision=command["state_revision"],
        job_id=command["job_id"], stage_id=command["stage_id"], line_id=command["line_id"],
        workpiece_id=command["workpiece_id"], carrier_id=command["carrier_id"],
        bay_id=command["bay_id"], attempt=command["attempt"], command_id=command["id"],
        evidence=sample(command["job_id"], target, now) if evidence is None else evidence,
    )


def admit(adapter, *jobs):
    """Load identified jobs into the measured infeed with known units."""
    for job in jobs:
        assert adapter.admit(job, 0.0, observation=sample(job, adapter.runtime.places[0].target, 0.0),
                             workpiece_id=f"piece-{job}", assigned_unit=AssignedUnit(f"unit-{job}"))


def test_concurrent_jobs_complete_all_full_stages():
    """Move both original job IDs through every stage with two bays and carriers."""
    runtime = WholeLineRuntime("gate-g4", capacity=2, carrier_ids=("amr-a", "amr-b"))
    transport = InMemoryObservationTransport()
    custody = CustodyStore()
    adapter = WholeLineAdapter(runtime, transport=transport, custody=custody)
    jobs = ("order-019", "order-042")
    admit(adapter, *jobs)
    stages = tuple(stage["id"] for stage in FULL_STAGES)
    targets = {place.id: place.target for place in runtime.places}
    device_stages = {job: [] for job in jobs}
    unloaded = set()
    seq = 0

    for tick in range(200):
        now = tick / 20
        commands = adapter.dispatch(now)
        if tick == 0:
            assert adapter.carrier_occupants == dict(zip(("amr-a", "amr-b"), jobs))
            assert set(adapter.bay_reservations.values()) == set(jobs)
            assert len(adapter.bay_reservations) == 2
        unload = adapter.begin_unload(now)
        if unload is not None:
            commands.append(unload)
        for command in reversed(commands):
            job, kind, stage = command["job_id"], command["kind"], command["stage_id"]
            assert job == command["job"]
            target = STORAGE_UNLOAD if kind == "unload" else targets[stage]
            seq += 1
            transport.publish(envelope(command, target, now, seq))
            assert adapter.poll(now=now) == [True], command
            if kind == "device":
                device_stages[job].append(stage)
            if kind == "unload" and job in jobs:
                unloaded.add(job)
        runtime.check()
        if unloaded == set(jobs):
            break

    assert len(stages) == 18
    assert device_stages == {job: list(stages) for job in jobs}
    assert unloaded == set(jobs)
    assert adapter.bay_occupants == adapter.bay_reservations == adapter.carrier_occupants == {}
    for job in jobs:
        piece = custody.workpieces[f"piece-{job}"]
        assert piece.current_holder == adapter.outfeed_holder
        assert len(piece.holder_history) == len(stages) + 2
        assert custody.checkpoint().reservations == {}
        assert [receipt.job_id for receipt in custody.receipts
                if receipt.job_id == job and receipt.stage is ReceiptStage.DELIVERY_RECEIPT] == [job]


def test_rejects_stale_duplicate_and_wrong_identity_without_releasing_resources():
    """Reject stale and cross-job evidence while either arrival can still complete."""
    runtime = WholeLineRuntime("identity", capacity=2)
    custody = CustodyStore()
    adapter = WholeLineAdapter(runtime, custody=custody)
    admit(adapter, "job-a", "job-b")
    first, second = adapter.dispatch(0.0)
    target = runtime.places[1].target
    arrival_a = envelope(first, target, 0.05, 10)
    arrival_b = envelope(second, target, 0.05, 11)
    rejected = [
        replace(arrival_a, state_revision=0),
        replace(arrival_a, job_id=second["job_id"]),
        replace(arrival_a, stage_id=FULL_STAGES[1]["id"]),
        replace(arrival_a, carrier_id=second["carrier_id"]),
        replace(arrival_a, bay_id=second["bay_id"]),
        replace(arrival_a, evidence={**arrival_a.evidence, "entity": "job-b"}),
    ]
    adapter.transport = ReplayObservationTransport(rejected)
    bays = adapter.bay_occupants
    reservations = adapter.bay_reservations
    carriers = adapter.carrier_occupants
    before = custody.checkpoint()
    assert adapter.poll() == [False] * len(rejected)
    assert adapter.bay_occupants == bays
    assert adapter.bay_reservations == reservations
    assert adapter.carrier_occupants == carriers
    assert custody.checkpoint() == before

    # A reused stream cursor cannot complete even a different, correctly tagged command.
    adapter.transport = ReplayObservationTransport([arrival_b, arrival_b, replace(arrival_a, seq=11)])
    assert adapter.poll() == [True, False, False]
    assert adapter.bay_occupants == {first["source_bay_id"]: "job-a", second["bay_id"]: "job-b"}
    assert adapter.bay_reservations == {first["bay_id"]: "job-a"}
    assert adapter.carrier_occupants == {first["carrier_id"]: "job-a"}
    assert custody.workpieces["piece-job-a"].current_holder == first["source_bay_id"]
    assert custody.workpieces["piece-job-b"].current_holder == second["bay_id"]
    assert adapter.observe(arrival_a)
    assert not adapter.observe(arrival_a)
    assert adapter.bay_occupants == {first["bay_id"]: "job-a", second["bay_id"]: "job-b"}
    runtime.check()


def test_checkpoint_restores_commands_custody_and_processed_observations():
    """Restore active reservations and preserve the deduplication boundary."""
    runtime = WholeLineRuntime("checkpoint", capacity=2)
    custody = CustodyStore()
    adapter = WholeLineAdapter(runtime, custody=custody)
    admit(adapter, "a", "b")
    first, second = adapter.dispatch(0.0)
    target = runtime.places[1].target
    arrival_a = envelope(first, target, 0.05, 1)
    arrival_b = envelope(second, target, 0.05, 2)
    assert adapter.observe(arrival_a)
    checkpoint = adapter.checkpoint()
    assert adapter.observe(arrival_b)
    for _ in range(2):
        adapter.restore(checkpoint)
        assert adapter.state_revision == second["state_revision"]
        assert adapter.bay_reservations == {second["bay_id"]: "b"}
        assert adapter.carrier_occupants == {second["carrier_id"]: "b"}
        assert custody.checkpoint() == checkpoint.custody
        assert not adapter.observe(replace(arrival_b, seq=arrival_a.seq))
        assert adapter.observe(arrival_b)
        assert custody.workpieces["piece-b"].current_holder == second["bay_id"]
        runtime.check()


def test_legacy_capacity_one_uses_one_bay_and_one_carrier():
    """Keep the default one-job transfer path and original string identity."""
    runtime = WholeLineRuntime("legacy", capacity=1)
    adapter = WholeLineAdapter(runtime)
    origin = runtime.places[0].target
    assert adapter.admit("first", 0.0, observation=sample("first", origin, 0.0))
    assert not adapter.admit("second", 0.0, observation=sample("second", origin, 0.0))
    (command,) = adapter.dispatch(0.0)
    assert command["job_id"] == command["job"] == "first"
    assert command["carrier_id"] == "carrier-1"
    assert adapter.observe(envelope(command, runtime.places[1].target, 0.05, 1))
    assert adapter.bay_occupants == {command["bay_id"]: "first"}
    assert adapter.carrier_occupants == adapter.bay_reservations == {}
    assert adapter.admit("second", 0.05, observation=sample("second", origin, 0.05))
    runtime.check()
