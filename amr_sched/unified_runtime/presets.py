"""Canonical M2 operational model presets matching docs/MODEL_ABSTRACTION_SPEC.md."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .models import KittingMode

PRESET_ORDER: tuple[str, ...] = ('M2-Std', 'M2-Ext', 'M2-Lite')

MODEL_PRESETS: dict[str, dict[str, Any]] = {
    'M2-Lite': {
        'conflict_lock_mode': 'boundary',
        'bay_capacity_mode': 'g4_parallel_bays',
        'fleet_model': 'non_nested_5class',
        'algorithm_selections': {'L4': 'BMF-FJ'},
        'admission_control_mode': 'escrow_gated',
        'dispatch_chaining': True,
        'physical_feedback': True,
        'kitting_mode': KittingMode.HYBRID_KITTING,
        'whole_line_timing_mode': 'realistic_g4',
        'process_topology_mode': 'flat_4branch',
        'wms_inventory_mode': 'legacy_accounting',
        'asrs_physical_dispatch': False,
        'f2_disturbance_profile': 'nominal',
    },
    'M2-Std': {
        'conflict_lock_mode': 'boundary',
        'bay_capacity_mode': 'g4_parallel_bays',
        'fleet_model': 'non_nested_5class',
        'algorithm_selections': {'L4': 'BMF-FJ'},
        'admission_control_mode': 'escrow_gated',
        'dispatch_chaining': True,
        'physical_feedback': True,
        'kitting_mode': KittingMode.HYBRID_KITTING,
        'whole_line_timing_mode': 'realistic_g4',
        'process_topology_mode': 'flat_4branch',
        'wms_inventory_mode': 'strict_causal',
        'asrs_physical_dispatch': True,
        'f2_disturbance_profile': 'nominal',
    },
    'M2-Ext': {
        'conflict_lock_mode': 'boundary',
        'bay_capacity_mode': 'g4_parallel_bays',
        'fleet_model': 'non_nested_5class',
        'algorithm_selections': {'L4': 'BMF-FJ'},
        'admission_control_mode': 'escrow_gated',
        'dispatch_chaining': True,
        'physical_feedback': True,
        'kitting_mode': KittingMode.HYBRID_KITTING,
        'whole_line_timing_mode': 'realistic_g4',
        'process_topology_mode': 'nested_blocks',
        'wms_inventory_mode': 'strict_causal',
        'asrs_physical_dispatch': True,
        'f2_disturbance_profile': 'nominal',
    },
}

_PRESET_NOTES: dict[str, dict[str, str]] = {
    'M2-Std': {
        'label_en': 'M2-Std (Canonical Project Default)',
        'label_zh': 'M2-Std（正式默认验收基准）',
        'summary': 'flat_4branch + realistic_g4 + strict_causal WMS + physical ASRS + BMF-FJ',
    },
    'M2-Ext': {
        'label_en': 'M2-Ext (Nested Bogie-Wheelset Research)',
        'label_zh': 'M2-Ext（嵌套转向架-轮轴研究主模型）',
        'summary': 'nested_blocks + realistic_g4 + strict_causal WMS + physical ASRS + BMF-FJ',
    },
    'M2-Lite': {
        'label_en': 'M2-Lite (Lightweight Historical Regression)',
        'label_zh': 'M2-Lite（轻量历史回归对比）',
        'summary': 'flat_4branch + realistic_g4 + legacy_accounting WMS (no ASRS AGV dispatch)',
    },
}


# Keep the original public preset inventory for legacy API clients.
_PRESET_VARIANTS = {
    'M2-Ext-Matched': ('M2-Ext', {'work_budget_matched': True, 'repair_class_mix': 'standard'}),
    'M2-Ext-V4': ('M2-Ext', {
        'enable_v400': True,
        'v400_coupling': 'legacy_coupled',
        'traffic_planner_mode': 'T6_sgm_memir',
        'enable_core_sched_joint': True,
        'enable_corridor_evacuation': True,
        'enable_r3_runtime': True,
    }),
    'M2-Ext-Unified': ('M2-Ext', {
        'station_priority_mode': 'dual_critical_path',
        'supply_dispatch_mode': 'joint',
        'unified_coord_mode': 'm0_bnb',
        'enable_fast_cvcr_tx': True,
        'enable_dynamic_recovery': True,
        'enable_pdg_liveness': True,
        'causal_rework': True,
        'reservation_backend': 'native',
        'enable_r3_runtime': True,
        'v400_coupling': 'orthogonal',
    }),
}


def resolve_preset(name: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return canonical session keyword arguments for a named M2 preset plus explicit overrides."""
    base, variant = _PRESET_VARIANTS.get(name, (name, {}))
    if base not in MODEL_PRESETS:
        raise ValueError(f'Unknown model preset {name!r}; expected one of {(*PRESET_ORDER, *_PRESET_VARIANTS)}')
    cfg = deepcopy(MODEL_PRESETS[base])
    cfg.update(variant)
    if overrides:
        for key, value in overrides.items():
            cfg[key] = deepcopy(value) if isinstance(value, (dict, list)) else value
    return cfg


def describe_presets(include_variants: bool = False) -> list[dict[str, Any]]:
    """Return JSON-serializable metadata for API/UI preset discovery."""
    rows: list[dict[str, Any]] = []
    names = (*PRESET_ORDER, *_PRESET_VARIANTS) if include_variants else PRESET_ORDER
    for name in names:
        cfg = resolve_preset(name)
        cfg['kitting_mode'] = cfg['kitting_mode'].value if hasattr(cfg['kitting_mode'], 'value') else str(cfg['kitting_mode'])
        rows.append({
            'id': name,
            **_PRESET_NOTES.get(name, {
                'label_en': name, 'label_zh': name,
                'summary': (
                    'Stage G2 frozen minimal sufficient unified core (m0_bnb + fast_cvcr_tx + dual_critical_path + PDG/recovery)'
                    if name == 'M2-Ext-Unified'
                    else ('v400 closed-loop control' if name == 'M2-Ext-V4' else 'Matched work budget')
                ),
            }),
            'options': cfg,
        })
    return rows
