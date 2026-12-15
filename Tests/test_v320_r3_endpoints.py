# -*- coding: utf-8 -*-
"""v3.2 R3 只读 HTTP 投影与 MES/WMS 集成网关的验收测试。

覆盖四件事：

* ``GET /api/r3`` 默认关闭、显式打开后给出四块投影，且始终带修订号信封。
* ``POST /api/r3/dispatch`` 确定性、有环拒绝、非法模式返回 400。
* ``GET /api/integration/sources`` 只列只读源。
* ``GET /api/integration/snapshot`` 未知源 404、正常源返回摘要与深拷贝负载。

所有断言都只依赖逻辑时钟，不读取墙钟、不依赖随机数。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from web import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    """进程内 ASGI 客户端，运行目录隔离到临时路径。"""
    monkeypatch.setattr(server, 'RUNS', {})
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    monkeypatch.setitem(
        server.app.state._state, 'custom_map_registry',
        server.CustomMapRegistry(tmp_path / 'maps'),
    )
    with TestClient(server.app) as api:
        yield api


def launch(client, **options):
    """启动一个有界、确定性的统一运行时。"""
    body = {'layout': 'MAP01_v2', 'n_tasks': 1, 'max_steps': 4800, **options}
    response = client.post('/api/run', json=body)
    assert response.status_code == 200, response.text
    return response.json()


def advance(run, seconds):
    """按逻辑时钟推进一拍，并发布线格式帧。"""
    handle = server.RUNS[run['session_id']]
    server._advance_unified(handle, seconds)
    return server._publish(handle)


def test_r3_projection_is_off_by_default(client):
    """未显式打开时投影只报告 ``enabled=False``，不暴露逐车细节。"""
    run = launch(client)
    response = client.get('/api/r3', params={'session_id': run['session_id']})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['kind'] == 'r3'
    assert body['session_id'] == run['session_id']
    assert isinstance(body['state_revision'], int)
    assert body['data']['enabled'] is False
    assert body['data']['config']['enabled'] is False
    assert set(body['data']) == {'enabled', 'config'}


def test_r3_projection_reports_four_capabilities_when_enabled(client):
    """显式打开后四块投影齐备，且电池账本已登记车队。"""
    run = launch(client, enable_r3_runtime=True)
    advance(run, 120)
    body = client.get('/api/r3', params={'session_id': run['session_id']}).json()
    data = body['data']
    assert data['enabled'] is True
    assert data['config']['enabled'] is True
    assert set(data) == {'enabled', 'revision', 'config', 'fleet', 'battery', 'occupancy',
                         'dispatch'}
    assert data['fleet']['enabled'] is True
    assert data['battery']['enabled'] is True
    assert len(data['battery']['vehicles']) >= 1
    assert data['occupancy']['enabled'] is True
    assert data['dispatch']['mode'] == data['config']['tpg_mode']


def test_r3_projection_rejects_unknown_session(client):
    """未知会话按既有口径返回 404。"""
    launch(client)
    assert client.get('/api/r3', params={'session_id': 'nope'}).status_code == 404


DISPATCH_TASKS = [
    {'task_id': 'inspect', 'duration_s': 30, 'priority': 2},
    {'task_id': 'reassemble', 'duration_s': 60, 'priority': 1},
    {'task_id': 'test_run', 'duration_s': 20, 'priority': 3},
]
DISPATCH_EDGES = [
    {'before': 'inspect', 'after': 'reassemble'},
    {'before': 'reassemble', 'after': 'test_run'},
]


def test_r3_dispatch_without_session_is_deterministic(client):
    """无会话时返回裸结果，两次调用的顺序与摘要完全一致。"""
    payload = {'tasks': DISPATCH_TASKS, 'edges': DISPATCH_EDGES}
    first = client.post('/api/r3/dispatch', json=payload)
    second = client.post('/api/r3/dispatch', json=payload)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    left, right = first.json(), second.json()
    assert left == right
    assert left['ok'] is True
    assert [row['task_id'] for row in left['order']] == ['inspect', 'reassemble', 'test_run']
    assert len(left['digest']) == 64


def test_r3_dispatch_with_session_uses_revision_envelope(client):
    """带会话时结果放进与其它投影一致的修订号信封。"""
    run = launch(client)
    response = client.post('/api/r3/dispatch', params={'session_id': run['session_id']},
                           json={'tasks': DISPATCH_TASKS, 'edges': DISPATCH_EDGES})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['kind'] == 'r3_dispatch'
    assert body['session_id'] == run['session_id']
    assert body['data']['ok'] is True


def test_r3_dispatch_reports_cycle_without_raising(client):
    """成环是显式失败而不是 500。"""
    payload = {
        'tasks': [{'task_id': 'a'}, {'task_id': 'b'}],
        'edges': [{'before': 'a', 'after': 'b'}, {'before': 'b', 'after': 'a'}],
    }
    response = client.post('/api/r3/dispatch', json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['ok'] is False
    assert body['error'] == 'CycleDetected'


@pytest.mark.parametrize('mode', ['bogus', 'ENABLED '])
def test_r3_dispatch_rejects_invalid_mode(client, mode):
    """未知先序模式在入口就被 400 拒绝。"""
    response = client.post('/api/r3/dispatch', json={
        'tasks': [{'task_id': 'a'}], 'tpg_mode': mode,
    })
    assert response.status_code == 400, response.text


def test_integration_sources_are_read_only(client):
    """集成源清单固定为只读，并给出可用性。"""
    run = launch(client)
    body = client.get('/api/integration/sources',
                      params={'session_id': run['session_id']}).json()
    assert body['session_id'] == run['session_id']
    names = [row['name'] for row in body['sources']]
    assert names == ['mes_workorders', 'wms_inventory']
    assert all(row['mode'] == 'read_only' for row in body['sources'])
    assert all(isinstance(row['available'], bool) for row in body['sources'])


def test_integration_snapshot_is_digest_addressed(client):
    """快照带摘要与深拷贝负载，重复取数摘要稳定。"""
    run = launch(client)
    params = {'name': 'wms_inventory', 'session_id': run['session_id']}
    first = client.get('/api/integration/snapshot', params=params)
    second = client.get('/api/integration/snapshot', params=params)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    left, right = first.json(), second.json()
    assert left['kind'] == 'integration'
    assert left['data']['name'] == 'wms_inventory'
    assert len(left['data']['digest']) == 64
    assert 'payload' in left['data']
    assert left['data']['digest'] == right['data']['digest']
    assert left['data']['payload'] == right['data']['payload']


def test_integration_snapshot_unknown_source_is_404(client):
    """未知源名返回 404，不泄漏内部注册表。"""
    run = launch(client)
    response = client.get('/api/integration/snapshot',
                          params={'name': 'erp_orders', 'session_id': run['session_id']})
    assert response.status_code == 404
