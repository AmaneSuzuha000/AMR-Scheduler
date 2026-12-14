# -*- coding: utf-8 -*-
"""Industrial integration adapters (Release 3 P2 + W5).

本包集中放置"与车间外部系统打交道"的窄接口，共同前提是**受控**：

* :mod:`amr_sched.integration.mes_wms_gateway` —— MES/WMS 只读快照网关；
* :mod:`amr_sched.integration.tooling_tolerance` —— 多工装对接公差判定模型；
* :mod:`amr_sched.integration.opcua_adapter` —— 只读 OPC UA 安全 PLC 联锁适配器
  （心跳过期/读取失败一律 fail-closed）；
* :mod:`amr_sched.integration.vda5050_mqtt_adapter` —— VDA 5050 v3.0.1 MQTT 主题/
  报文校验、dry-run 审计与执行使能闸门（默认 ``actuation_enabled=False``）；
* :mod:`amr_sched.integration.mes_wms_rest_outbox` —— SQLite WAL 幂等 REST outbox
  （指数退避重试、崩溃重启对账、仅回环地址闸门）。

导入本包**不会**引入任何可选第三方依赖：``asyncua`` 与 ``paho-mqtt`` 都只在
各自的真实传输路径上延迟导入。三个新模块默认只导出本文件列出的符号，
``amr_sched/__init__.py`` 保持原样不动，因此它们不参与任何既有导入路径，
属于"新增即默认关闭"的能力。
"""

from __future__ import annotations

from .mes_wms_gateway import (
    CallableGatewayAdapter,
    GatewayNotConfigured,
    GatewayReadOnlyError,
    GatewayRegistry,
    GatewaySnapshot,
    ReadOnlyGateway,
    ReadSource,
    snapshot_digest,
)
from .mes_wms_rest_outbox import (
    STATUS_DELIVERED,
    STATUS_PENDING,
    STATUS_RETRY,
    STATUSES,
    EndpointPolicyError,
    IdempotentRestOutbox,
    MessageIdConflict,
    OutboxRequest,
    OutboxResponse,
    PayloadConflict,
    Transport,
    canonical_json,
    is_loopback_url,
    payload_digest,
)
from .opcua_adapter import (
    ESTOP_ALIAS,
    INTERLOCK_CODES,
    INTERLOCK_ESTOP,
    INTERLOCK_OK,
    INTERLOCK_READ_FAULT,
    INTERLOCK_STALE,
    AsyncUaClientBackend,
    OpcUaClientConfig,
    OpcUaInterlockState,
    OpcUaNodeBinding,
    OpcUaReadOnlyAdapter,
    ReadBackend,
)
from .tooling_tolerance import (
    REASON_INVALID_POSE,
    REASON_LATERAL,
    REASON_OK,
    REASON_TOOL_MISMATCH,
    REASON_YAW,
    REASONS,
    DockingPose,
    DockingReport,
    DockingToleranceModel,
    ToolingInterface,
    select_best,
)
from .vda5050_mqtt_adapter import (
    VALIDATION_TIER,
    VDA5050_VERSION,
    ActuationDisabledError,
    LoopbackMqttTransport,
    MqttPublishTransport,
    Vda5050AuditRecord,
    Vda5050MqttAdapter,
    Vda5050ProtocolError,
    Vda5050Topic,
    Vda5050TransportError,
    validate_rfc3339_utc,
)

__all__ = (
    'ESTOP_ALIAS',
    'INTERLOCK_CODES',
    'INTERLOCK_ESTOP',
    'INTERLOCK_OK',
    'INTERLOCK_READ_FAULT',
    'INTERLOCK_STALE',
    'REASON_INVALID_POSE',
    'REASON_LATERAL',
    'REASON_OK',
    'REASON_TOOL_MISMATCH',
    'REASON_YAW',
    'REASONS',
    'STATUSES',
    'STATUS_DELIVERED',
    'STATUS_PENDING',
    'STATUS_RETRY',
    'VALIDATION_TIER',
    'VDA5050_VERSION',
    'ActuationDisabledError',
    'AsyncUaClientBackend',
    'CallableGatewayAdapter',
    'DockingPose',
    'DockingReport',
    'DockingToleranceModel',
    'EndpointPolicyError',
    'GatewayNotConfigured',
    'GatewayReadOnlyError',
    'GatewayRegistry',
    'GatewaySnapshot',
    'IdempotentRestOutbox',
    'LoopbackMqttTransport',
    'MessageIdConflict',
    'MqttPublishTransport',
    'OpcUaClientConfig',
    'OpcUaInterlockState',
    'OpcUaNodeBinding',
    'OpcUaReadOnlyAdapter',
    'OutboxRequest',
    'OutboxResponse',
    'PayloadConflict',
    'ReadBackend',
    'ReadOnlyGateway',
    'ReadSource',
    'ToolingInterface',
    'Transport',
    'Vda5050AuditRecord',
    'Vda5050MqttAdapter',
    'Vda5050ProtocolError',
    'Vda5050Topic',
    'Vda5050TransportError',
    'canonical_json',
    'is_loopback_url',
    'payload_digest',
    'select_best',
    'snapshot_digest',
    'validate_rfc3339_utc',
)
