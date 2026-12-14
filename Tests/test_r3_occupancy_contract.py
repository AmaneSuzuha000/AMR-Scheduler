# -*- coding: utf-8 -*-
"""R3 P1.3 —— 统一时间-占用契约（``occupancy_contract``）回归测试。

覆盖点：归一化幂等、同 owner 相接/重叠合并、半开区间边界（相邻不算冲突）、
同 owner 豁免、跨进程摘要稳定性、异常路径与契约记录的 JSON 安全性。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from amr_sched.unified_runtime.occupancy_contract import (
    ContractConflict,
    OccupancyClaim,
    OccupancyContractError,
    StaleContract,
    TimeOccupancyContract,
    claims_overlap,
    conflicting_pairs,
    normalize_claims,
    occupancy_digest,
)

ROOT = Path(__file__).resolve().parents[1]

PROBE = (
    'from amr_sched.unified_runtime.occupancy_contract import occupancy_digest\n'
    "print(occupancy_digest([('lane:b', 30, 40, 'agv-7'), ('lane:a', 10, 20, 'agv-3')]))\n"
)


def _run_probe(hash_seed: str) -> str:
    """在不同哈希种子下用独立解释器运行摘要探针。

    Windows 上 pytest 的输出捕获会关闭部分句柄，``Popen`` 再做 ``DuplicateHandle``
    可能抛 ``WinError 50``（与 ``test_demo_b_channel`` 记录的现象同源）。这里按同样
    的规避方式：``close_fds=False`` 并把标准输出重定向到临时文件，而不是走管道。
    """
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONHASHSEED=hash_seed)
    with tempfile.TemporaryFile() as log:
        subprocess.run(
            [sys.executable, '-c', PROBE],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            close_fds=False,
            check=True,
        )
        log.seek(0)
        return log.read().decode('utf-8').strip()


def test_normalize_is_idempotent():
    claims = [
        ('lane:a', 30, 40, 'agv-2'),
        ('lane:a', 10, 20, 'agv-1'),
        ('node:x', 5, 5, 'agv-1'),
    ]
    once = normalize_claims(claims)
    assert normalize_claims(once) == once
    assert once == (
        OccupancyClaim('lane:a', 10, 20, 'agv-1'),
        OccupancyClaim('lane:a', 30, 40, 'agv-2'),
        OccupancyClaim('node:x', 5, 5, 'agv-1'),
    )
    assert normalize_claims([]) == ()


def test_merges_touching_and_overlapping_intervals_of_one_owner():
    merged = normalize_claims([
        ('lane:a', 0, 10, 'agv-1'),
        ('lane:a', 10, 20, 'agv-1'),
        ('lane:a', 15, 25, 'agv-1'),
        ('lane:a', 40, 50, 'agv-1'),
    ])
    assert merged == (
        OccupancyClaim('lane:a', 0, 25, 'agv-1'),
        OccupancyClaim('lane:a', 40, 50, 'agv-1'),
    )


def test_does_not_merge_across_owners_or_resources():
    merged = normalize_claims([('lane:a', 0, 10, 'agv-1'), ('lane:a', 10, 20, 'agv-2'),
                               ('lane:b', 10, 20, 'agv-1')])
    assert len(merged) == 3
    assert [claim.owner for claim in merged] == ['agv-1', 'agv-2', 'agv-1']


def test_adjacent_half_open_intervals_are_not_conflicting():
    first = OccupancyClaim('lane:a', 0, 10, 'agv-1')
    second = OccupancyClaim('lane:a', 10, 20, 'agv-2')
    assert claims_overlap(first, second) is False
    assert conflicting_pairs([first, second]) == ()


def test_claims_overlap_uses_half_open_semantics():
    window = OccupancyClaim('lane:a', 0, 10, 'agv-1')
    assert claims_overlap(window, OccupancyClaim('lane:a', 9, 30, 'agv-2')) is True
    assert claims_overlap(window, OccupancyClaim('lane:a', 0, 10, 'agv-2')) is True
    assert claims_overlap(window, OccupancyClaim('lane:a', 10, 10, 'agv-2')) is False
    assert claims_overlap(window, OccupancyClaim('lane:a', 12, 18, 'agv-2')) is False
    # 纯时间维度判定：资源维度的互斥由 conflicting_pairs 负责。
    assert claims_overlap(window, OccupancyClaim('lane:z', 5, 6, 'agv-2')) is True


def test_same_owner_overlap_is_exempt_by_default():
    claims = [('lane:a', 0, 10, 'agv-1'), ('lane:a', 5, 15, 'agv-1')]
    assert conflicting_pairs(claims) == ()
    strict = conflicting_pairs(claims, same_owner_ok=False)
    assert len(strict) == 1
    assert strict[0][0].owner == strict[0][1].owner == 'agv-1'
    # 归一化负责把同 owner 的重叠段折叠成一体。
    assert normalize_claims(claims) == (OccupancyClaim('lane:a', 0, 15, 'agv-1'),)


def test_conflicting_pairs_are_deterministic_and_complete():
    claims = [
        ('lane:a', 0, 10, 'agv-1'),
        ('lane:a', 5, 15, 'agv-2'),
        ('lane:b', 0, 4, 'agv-3'),
        ('lane:b', 3, 9, 'agv-4'),
        ('lane:b', 20, 30, 'agv-5'),
        ('lane:c', 0, 1, 'agv-6'),
    ]
    pairs = conflicting_pairs(claims)
    assert [(first.resource, second.resource) for first, second in pairs] == [
        ('lane:a', 'lane:a'),
        ('lane:b', 'lane:b'),
    ]
    assert conflicting_pairs(list(reversed(claims))) == pairs
    assert conflicting_pairs(claims) == conflicting_pairs(normalize_claims(claims))


def test_normalize_accepts_tuples_duck_rows_and_mappings():
    class Row:
        resource = 'lane:a'
        start = 1
        end = 5
        owner = 'agv-1'

    sources = [
        ('lane:a', 1, 5, 'agv-1'),
        ('lane:a', 1, 5),
        {'resource': 'lane:a', 'start_s': 1, 'end_s': 5, 'owner': 'agv-1'},
        {'resource': 'lane:a', 'start': 1, 'end': 5},
        Row(),
        OccupancyClaim('lane:a', 1, 5, 'agv-1'),
    ]
    for source in sources:
        rows = normalize_claims([source])
        assert len(rows) == 1
        assert rows[0].slot() == ('lane:a', 1, 5)
    assert normalize_claims([('lane:a', 1, 5)])[0].owner == ''


def test_digest_is_stable_across_processes():
    claims = [('lane:b', 30, 40, 'agv-7'), ('lane:a', 10, 20, 'agv-3')]
    local = occupancy_digest(claims)
    assert local == occupancy_digest(list(reversed(claims)))
    assert len(local) == 64
    assert all(char in '0123456789abcdef' for char in local)
    assert _run_probe('0') == local
    assert _run_probe('12345') == local


def test_digest_distinguishes_owner_and_bounds_but_not_segmentation():
    base = [('lane:a', 0, 10, 'agv-1')]
    assert occupancy_digest(base) != occupancy_digest([('lane:a', 0, 10, 'agv-2')])
    assert occupancy_digest(base) != occupancy_digest([('lane:a', 0, 11, 'agv-1')])
    assert occupancy_digest(base) != occupancy_digest([('lane:b', 0, 10, 'agv-1')])
    segmented = [('lane:a', 0, 5, 'agv-1'), ('lane:a', 5, 10, 'agv-1')]
    assert occupancy_digest(base) == occupancy_digest(segmented)


@pytest.mark.parametrize('fields', [
    {'resource': '', 'start_s': 0, 'end_s': 1, 'owner': 'agv-1'},
    {'resource': 'lane:a', 'start_s': 5, 'end_s': 4, 'owner': 'agv-1'},
    {'resource': 'lane:a', 'start_s': 0, 'end_s': -1, 'owner': 'agv-1'},
    {'resource': 'lane:a', 'start_s': 0.0, 'end_s': 1, 'owner': 'agv-1'},
    {'resource': 'lane:a', 'start_s': True, 'end_s': 1, 'owner': 'agv-1'},
    {'resource': 'lane:a', 'start_s': 0, 'end_s': 1, 'owner': 7},
])
def test_claim_validation_rejects_bad_fields(fields):
    with pytest.raises(ValueError):
        OccupancyClaim(**fields)


def test_normalize_rejects_malformed_rows():
    with pytest.raises(ValueError):
        normalize_claims([('lane:a', 1)])
    with pytest.raises(ValueError):
        normalize_claims([('lane:a', 1, 2, 'agv-1', 'extra')])
    with pytest.raises(ValueError):
        normalize_claims([('lane:a', 1.5, 3)])
    with pytest.raises(ValueError):
        normalize_claims([object()])


def test_contract_extends_merges_and_keeps_digest_consistent():
    base = TimeOccupancyContract.from_claims([('lane:a', 0, 10, 'agv-1')], epoch=7)
    wider = base.extends([('lane:b', 10, 20, 'agv-2')])
    assert wider.epoch == 7
    assert [claim.slot() for claim in wider.claims] == [('lane:a', 0, 10), ('lane:b', 10, 20)]
    assert wider.digest == occupancy_digest(wider.claims)
    assert base.conflicts_with(wider) is False
    wider.assert_compatible_with(base)
    advanced = base.extends([('lane:b', 10, 20, 'agv-2')], epoch=8)
    assert advanced.epoch == 8
    assert base.conflicts_with(advanced) is True


def test_extends_rejects_conflicting_extension_and_leaves_state_unchanged():
    base = TimeOccupancyContract.from_claims([('lane:a', 0, 10, 'agv-1')])
    before = base.as_record()
    with pytest.raises(ContractConflict):
        base.extends([('lane:a', 5, 15, 'agv-2')])
    assert base.as_record() == before
    # 同 owner 的追加不算冲突。
    assert base.extends([('lane:a', 10, 20, 'agv-1')]).claims == (OccupancyClaim('lane:a', 0, 20, 'agv-1'),)


def test_assert_compatible_with_reports_stale_and_conflict():
    first = TimeOccupancyContract.from_claims([('lane:a', 0, 10, 'agv-1')], epoch=1)
    second = TimeOccupancyContract.from_claims([('lane:b', 0, 10, 'agv-2')], epoch=1)
    first.assert_compatible_with(second)
    assert first.conflicts_with(second) is False
    with pytest.raises(StaleContract):
        first.assert_compatible_with(TimeOccupancyContract.from_claims([], epoch=2))
    with pytest.raises(ContractConflict):
        first.assert_compatible_with(
            TimeOccupancyContract.from_claims([('lane:a', 9, 12, 'agv-2')], epoch=1))
    assert issubclass(StaleContract, OccupancyContractError)
    assert issubclass(ContractConflict, OccupancyContractError)
    assert issubclass(OccupancyContractError, RuntimeError)


def test_contract_constructor_rejects_unverified_digest_or_order():
    claims = normalize_claims([('lane:a', 0, 10, 'agv-1')])
    with pytest.raises(ValueError):
        TimeOccupancyContract(epoch=0, claims=claims, digest='0' * 64)
    with pytest.raises(ValueError):
        TimeOccupancyContract(
            epoch=0,
            claims=(OccupancyClaim('lane:b', 0, 1, 'agv-1'),
                    OccupancyClaim('lane:a', 0, 1, 'agv-1')),
            digest=occupancy_digest([('lane:a', 0, 1, 'agv-1'), ('lane:b', 0, 1, 'agv-1')]),
        )
    with pytest.raises(ValueError):
        TimeOccupancyContract.from_claims([], epoch=True)


def test_contract_record_is_json_safe():
    contract = TimeOccupancyContract.from_claims([('lane:a', 0, 10, 'agv-1')], epoch=3)
    record = json.loads(json.dumps(contract.as_record()))
    assert record['epoch'] == 3
    assert record['digest'] == contract.digest
    assert record['claims'] == [
        {'resource': 'lane:a', 'start_s': 0, 'end_s': 10, 'owner': 'agv-1'},
    ]
    assert json.loads(json.dumps(OccupancyClaim('lane:a', 0, 1, 'agv-1').as_record()))
