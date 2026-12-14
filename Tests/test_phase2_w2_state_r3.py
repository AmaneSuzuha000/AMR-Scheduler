import math

import pytest

from amr_sched.unified_runtime.fleet_taxonomy import FleetTaxonomy
from amr_sched.unified_runtime.occupancy_contract import (
    OccupancyClaim,
    TimeOccupancyContract,
    claims_overlap,
    conflicting_pairs,
    occupancy_digest,
)
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.whole_line_adapter import WholeLineAdapter


def test_live_r3_session_checkpoint_restore_replays_authoritative_state():
    session = UnifiedSession('railway03_slp', 'railway03_slp', enable_r3_runtime=True)
    engine = session._engine
    assert engine is not None and engine._r3 is not None
    projection = session.r3_projection()['fleet']
    assert 'unregistered' not in repr(projection).lower()
    checkpoint = session.checkpoint()
    before_calls = engine._r3._advance_calls
    before_soc = engine._r3.battery_projection()
    before_revision = session.latest_frame.state_revision
    before_pub_rev = session.publication_revision
    engine.calendar.closures['lane:test'].append((0, 9999))
    engine._carrier_obstructions[999] = {'carrier_id': 999}
    engine.run(600)
    session.restore(checkpoint)
    assert session.publication_revision > before_pub_rev
    assert engine._r3._advance_calls == before_calls
    assert engine._r3.battery_projection() == before_soc
    assert 'lane:test' not in engine.calendar.closures
    assert engine._carrier_obstructions == checkpoint.engine.carrier_obstructions
    engine.run(600)
    replay = engine.snapshot()
    session.restore(checkpoint, advance_revision=True)
    assert session.latest_frame.state_revision > before_revision
    engine.run(600)
    assert engine.snapshot() == replay


def test_fleet_taxonomy_describe_is_independent_of_input_order():
    taxonomy = FleetTaxonomy()
    vehicles = [
        {'vehicle_class': 'Light', 'id': 'a', 'footprint_units': 1, 'max_speed_mps': 1.0, 'can_reverse': True},
        {'vehicle_class': 'Heavy_Bogie_AGV', 'id': 'b', 'footprint_units': 3, 'max_speed_mps': 0.5, 'can_reverse': False},
    ]
    assert taxonomy.describe(vehicles) == taxonomy.describe(reversed(vehicles))


def test_occupancy_contract_empty_interval_digest_and_immutability():
    empty = OccupancyClaim('lane:a', 5, 5, 'agv-1')
    active = OccupancyClaim('lane:a', 0, 10, 'agv-2')
    assert not claims_overlap(empty, active)
    assert conflicting_pairs([empty, active]) == ()

    d1 = occupancy_digest([OccupancyClaim('lane:a\x1fb', 0, 10, 'c')])
    d2 = occupancy_digest([OccupancyClaim('lane:a', 0, 10, 'b\x1fc')])
    assert d1 != d2 and len(d1) == 64

    caller_list = [OccupancyClaim('lane:a', 0, 10, 'agv-1')]
    contract = TimeOccupancyContract(epoch=0, claims=caller_list, digest=occupancy_digest(caller_list))
    caller_list.append(OccupancyClaim('lane:b', 0, 5, 'agv-2'))
    assert len(contract.claims) == 1
    assert isinstance(contract.claims, tuple)


def test_r3_config_rejects_nan_float_bool_and_preserves_all_limits():
    with pytest.raises(ValueError):
        R3Config(initial_soc=math.nan)
    with pytest.raises((TypeError, ValueError)):
        R3Config(max_claims=1.5)  # type: ignore[arg-type]
    with pytest.raises((TypeError, ValueError)):
        R3Config(max_claims=True)  # type: ignore[arg-type]
    rec = R3Config(max_conflicts=17, max_charge_records=23).as_record()
    assert rec['max_conflicts'] == 17
    assert rec['max_charge_records'] == 23


def test_whole_line_checkpoint_preserves_shared_stock_bin_identity():
    session = UnifiedSession('railway03_slp', 'railway03_slp')
    adapter = getattr(session, '_whole_line', None)
    assert adapter is not None
    shared_bin = {'stock': 5}
    workers = list(getattr(adapter, '_workers', {}).values())
    if len(workers) >= 2:
        setattr(workers[0], '_test_shared_bin', shared_bin)
        setattr(workers[1], '_test_shared_bin', shared_bin)
        cp = adapter.checkpoint()
        shared_bin['stock'] = 999
        adapter.restore(cp)
        restored_workers = list(getattr(adapter, '_workers', {}).values())
        b0 = getattr(restored_workers[0], '_test_shared_bin')
        b1 = getattr(restored_workers[1], '_test_shared_bin')
        assert b0 is b1
        assert b0 is not shared_bin
        assert b0['stock'] == 5
    else:
        cp = adapter.checkpoint()
        adapter.restore(cp)
