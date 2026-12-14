# -*- coding: utf-8 -*-
"""R3 P2 —— 只读 MES/WMS 网关适配器（``mes_wms_gateway``）回归测试。

覆盖点：未配置抛错、取数失败包装并保留 cause、只读形状（没有任何变更入口、
模块源码中不出现变更通道名）、深拷贝隔离、摘要稳定、注册表部分失败不影响其它。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from amr_sched.integration.mes_wms_gateway import (
    CallableGatewayAdapter,
    GatewayNotConfigured,
    GatewayReadOnlyError,
    GatewayRegistry,
    GatewaySnapshot,
    ReadOnlyGateway,
    snapshot_digest,
)

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'amr_sched' / 'integration' / 'mes_wms_gateway.py'
#: 变更通道名：只读网关模块里一个都不允许出现。
MUTATING_NAMES = ('write', 'commit', 'push', 'publish', 'post')


def test_unconfigured_gateway_raises_not_configured():
    adapter = CallableGatewayAdapter('mes-main')
    assert adapter.available() is False
    assert adapter.name == 'mes-main'
    with pytest.raises(GatewayNotConfigured) as info:
        adapter.fetch(now_s=10)
    assert 'mes-main' in str(info.value)
    assert issubclass(GatewayNotConfigured, RuntimeError)


def test_source_failure_is_wrapped_and_keeps_the_cause():
    def broken() -> dict:
        raise LookupError('plc offline')

    adapter = CallableGatewayAdapter('wms-3', broken)
    with pytest.raises(GatewayNotConfigured) as info:
        adapter.fetch(now_s=1)
    assert isinstance(info.value.__cause__, LookupError)


def test_adapter_exposes_only_read_entry_points():
    adapter = CallableGatewayAdapter('mes-main', lambda: {'orders': 1})
    assert {name for name in dir(adapter) if not name.startswith('_')} == {
        'available', 'fetch', 'name',
    }
    for name in MUTATING_NAMES:
        assert hasattr(adapter, name) is False
    assert getattr(ReadOnlyGateway, '_is_protocol', False) is True


def test_gateway_module_declares_no_mutating_operation_names():
    text = MODULE.read_text(encoding='utf-8')
    for token in MUTATING_NAMES:
        assert token not in text, f'read-only gateway module mentions {token!r}'


def test_snapshot_is_a_deep_copy_of_the_source():
    source = {'orders': [{'id': 1, 'qty': 5}], 'meta': {'shift': 'A'}}
    adapter = CallableGatewayAdapter('mes-main', lambda: source)
    snapshot = adapter.fetch(now_s=7)
    assert snapshot.source == 'mes-main'
    assert snapshot.captured_s == 7
    snapshot.payload['orders'][0]['qty'] = 99
    snapshot.payload['extra'] = True
    snapshot.payload['meta']['shift'] = 'B'
    assert source == {'orders': [{'id': 1, 'qty': 5}], 'meta': {'shift': 'A'}}
    again = adapter.fetch(now_s=8)
    assert again.payload == {'orders': [{'id': 1, 'qty': 5}], 'meta': {'shift': 'A'}}
    assert again.digest == snapshot.digest
    # 快照记录的载荷也是深拷贝，改记录同样不影响快照本体。
    record = again.as_record()
    record['payload']['orders'][0]['qty'] = -1
    assert again.payload['orders'][0]['qty'] == 5


def test_digest_is_stable_and_order_independent():
    assert snapshot_digest({'a': 1, 'b': [2, 3]}) == snapshot_digest({'b': [2, 3], 'a': 1})
    assert snapshot_digest({'a': 1}) != snapshot_digest({'a': 2})
    assert snapshot_digest({}) == snapshot_digest({})
    assert len(snapshot_digest({})) == 64
    adapter = CallableGatewayAdapter('mes-main', lambda: {'a': 1, 'b': [2, 3]})
    assert adapter.fetch(now_s=5).digest == snapshot_digest({'b': [2, 3], 'a': 1})
    assert adapter.fetch(now_s=9).digest == adapter.fetch(now_s=5).digest


def test_non_mapping_and_non_callable_sources_are_rejected():
    adapter = CallableGatewayAdapter('mes-main', lambda: ['not', 'a', 'mapping'])
    with pytest.raises(ValueError):
        adapter.fetch(now_s=0)
    with pytest.raises(GatewayReadOnlyError):
        CallableGatewayAdapter('mes-main', {'orders': 1})  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CallableGatewayAdapter('', lambda: {})
    with pytest.raises(ValueError):
        CallableGatewayAdapter('mes-main', lambda: {}).fetch(now_s=1.5)  # type: ignore[arg-type]


def test_registry_collects_sorted_and_tolerates_partial_failure():
    def broken() -> dict:
        raise LookupError('erp down')

    registry = GatewayRegistry()
    registry.register(CallableGatewayAdapter('wms-main', lambda: {'bins': 3}))
    registry.register(CallableGatewayAdapter('mes-main'))
    registry.register(CallableGatewayAdapter('erp-main', broken))
    assert registry.names() == ('erp-main', 'mes-main', 'wms-main')
    rows = registry.snapshot_all(now_s=42)
    assert [row['name'] for row in rows] == ['erp-main', 'mes-main', 'wms-main']
    assert set(rows[0]) == {'name', 'error'}
    assert set(rows[1]) == {'name', 'error'}
    assert 'erp down' in rows[0]['error']
    assert 'mes-main' in rows[1]['error']
    assert set(rows[2]) == {'name', 'source', 'captured_s', 'digest', 'payload'}
    assert rows[2]['source'] == 'wms-main'
    assert rows[2]['captured_s'] == 42
    assert rows[2]['payload'] == {'bins': 3}
    assert rows[2]['digest'] == snapshot_digest({'bins': 3})
    json.dumps(list(rows))


def test_registry_rejects_bad_or_duplicate_gateways():
    registry = GatewayRegistry()
    adapter = CallableGatewayAdapter('mes-main', lambda: {})
    registry.register(adapter)
    with pytest.raises(ValueError):
        registry.register(CallableGatewayAdapter('mes-main', lambda: {}))
    with pytest.raises(ValueError):
        registry.register(object())  # type: ignore[arg-type]

    class OnlyName:
        name = 'half'

    with pytest.raises(ValueError):
        registry.register(OnlyName())  # type: ignore[arg-type]
    assert registry.names() == ('mes-main',)
    assert registry.get('mes-main') is adapter
    with pytest.raises(KeyError):
        registry.get('nope')
    assert registry.snapshot_all(now_s=0) == (
        {'name': 'mes-main', 'source': 'mes-main', 'captured_s': 0,
         'digest': snapshot_digest({}), 'payload': {}},
    )


def test_snapshot_record_is_json_safe():
    snapshot = GatewaySnapshot(source='wms-main', captured_s=3, payload={'bins': [1, 2]},
                              digest=snapshot_digest({'bins': [1, 2]}))
    record = json.loads(json.dumps(snapshot.as_record()))
    assert record == {
        'source': 'wms-main',
        'captured_s': 3,
        'digest': snapshot_digest({'bins': [1, 2]}),
        'payload': {'bins': [1, 2]},
    }
