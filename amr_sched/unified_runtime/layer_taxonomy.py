"""Canonical v4.1 five-layer decision taxonomy and legacy slot mapping.

This module is the single source of truth for layer labels used in papers,
experiment reports, and diagnostics.  ``algorithm_registry.ProviderSpec.layer``
is retained only as a backward-compatible resolver selection slot; its value is
not a canonical layer for every provider.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

V4_LAYER_TAXONOMY: MappingProxyType[str, MappingProxyType[str, str]] = MappingProxyType({
    'L1': MappingProxyType({
        'id': 'production_decision_control',
        'label_en': 'Production decision and bottleneck control',
        'label_zh': '工业生产决策与瓶颈控制',
    }),
    'L2': MappingProxyType({
        'id': 'production_logistics_joint_optimization',
        'label_en': 'Production-logistics joint optimization',
        'label_zh': '生产物流联合优化',
    }),
    'L3': MappingProxyType({
        'id': 'heterogeneous_fleet_resource_management',
        'label_en': 'Heterogeneous fleet resource management',
        'label_zh': '异构车队资源管理',
    }),
    'L4': MappingProxyType({
        'id': 'multi_vehicle_spatiotemporal_coordination',
        'label_en': 'Multi-vehicle spatiotemporal coordination',
        'label_zh': '多车时空协同',
    }),
    'L5': MappingProxyType({
        'id': 'physical_execution_safety',
        'label_en': 'Physical execution safety',
        'label_zh': '物理执行安全',
    }),
})

# Closed-loop V400 flags mapped to the layer whose decision they primarily alter.
# Cross-layer flags still emit feedback into other layers through the shared state.
V4_FEATURE_LAYERS: MappingProxyType[str, str] = MappingProxyType({
    'shadow_prices': 'L1',
    'causal_conwip': 'L1',
    'causal_deta': 'L3',
    'causal_charge_deferral': 'L3',
    'coop_lns2_pbs': 'L4',
    'active_wink_tpg': 'L4',
    'corridor_evacuation': 'L4',
    'learned_repair_selector': 'L2',
})

# Primary canonical layer for algorithm modules/controllers.  Boundary-spanning
# components carry a documented primary layer only; their notes remain in the
# Stage-A inventory.
ALGORITHM_LAYERS: MappingProxyType[str, str] = MappingProxyType({
    'v400_control': 'L1',
    'bottleneck_predictor': 'L1',
    'bottleneck_capex': 'L1',
    'exact_fixed_layout_cpsat': 'L2',
    'core_sched_joint': 'L2',
    'online_crc_lns': 'L2',
    'incremental_shop_eval': 'L2',
    'fixed_layout_dispatch': 'L2',
    'learned_repair_selector': 'L2',
    'deta': 'L3',
    'bmf_fj': 'L3',
    'hj_coopt': 'L3',
    'ca_sg_ladp': 'L4',
    'coop_lns2_pbs': 'L4',
    'wink_tpg': 'L4',
    'headway_cbf': 'L5',
    'adaptive_servo_dock': 'L5',
})


def canonical_layer_name(layer: str) -> str:
    """Return the stable English name of a canonical v4.1 layer."""
    try:
        return V4_LAYER_TAXONOMY[layer]['label_en']
    except KeyError as exc:
        raise ValueError(f'Unknown canonical v4.1 layer {layer!r}') from exc


def layer_record(layer: str) -> dict[str, Any]:
    """Return a detached JSON-serializable record for a canonical layer."""
    try:
        row = V4_LAYER_TAXONOMY[layer]
    except KeyError as exc:
        raise ValueError(f'Unknown canonical v4.1 layer {layer!r}') from exc
    return {'layer': layer, **dict(row)}
