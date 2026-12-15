"""Explicit V400 configuration resolution: requested -> effective dependencies.

The pre-Stage-B+ wiring silently enabled CoRe-Sched joint scheduling, the T6
traffic planner, corridor evacuation, R3 battery runtime and physical feedback
whenever any ``V400Flags`` bit was set.  That coupling confounded single-mechanism
ablations.  ``resolve_v400_runtime`` keeps the historical coupled behaviour under
``legacy_coupled`` (used by the frozen ``M2-Ext-V4`` preset and historical pilot
replays) and provides an ``orthogonal`` mode in which only explicitly requested
optimization mechanisms and their minimal prerequisites are active.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

from amr_sched.algorithms.v400_control import V400Flags

COUPLING_LEGACY = 'legacy_coupled'
COUPLING_ORTHOGONAL = 'orthogonal'
COUPLING_MODES = (COUPLING_LEGACY, COUPLING_ORTHOGONAL)

# Flags that consume ControlState.saturated_bays / prices require the control
# tick's congestion externality prices / scarcity scores (shadow_prices). These are
# genuine prerequisite dependencies, not optional optimization couplings.
_FLAG_PREREQUISITES: dict[str, tuple[str, ...]] = {
    'causal_conwip': ('shadow_prices',),
    'causal_deta': ('shadow_prices',),
    'causal_charge_deferral': ('shadow_prices',),
}

_LEGACY_FORCED_MECHANISMS = (
    'enable_core_sched_joint',
    'core_sched_config:default_m4_rcpsp',
    'traffic_planner_mode:T6_sgm_memir',
    'enable_corridor_evacuation',
    'enable_r3_runtime',
    'physical_feedback',
)


@dataclass(frozen=True, slots=True)
class ResolvedV400Config:
    """JSON-safe requested, dependency-expanded and effective runtime configuration."""

    coupling_mode: str
    requested_config: dict[str, Any]
    effective_config: dict[str, Any]
    dependencies: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]
    dependency_expanded_config: dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        return {
            'coupling_mode': self.coupling_mode,
            'requested_config': dict(self.requested_config),
            'dependency_expanded_config': dict(self.dependency_expanded_config),
            'effective_config': dict(self.effective_config),
            'dependencies': [dict(row) for row in self.dependencies],
            'warnings': list(self.warnings),
        }


@dataclass(frozen=True, slots=True)
class ResolvedV400Runtime:
    """Resolved constructor options consumed by ``UnifiedSession``."""

    v400_enabled: bool
    flags: V400Flags | None
    enable_core_sched_joint: bool
    core_sched_config: Any | None
    traffic_planner_mode: str
    enable_corridor_evacuation: bool
    enable_r3_runtime: bool
    physical_feedback: bool
    config: ResolvedV400Config


def _flag_record(flags: V400Flags | None) -> dict[str, bool] | None:
    return None if flags is None else flags.as_record()


def _all_false(flags: V400Flags) -> bool:
    return not any(bool(getattr(flags, field.name)) for field in fields(V400Flags))


def _default_legacy_core_sched_config():
    from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig

    return CoReSchedJointConfig(
        enable_online_m4=True,
        m4_eval_mode='rcpsp',
        enable_m4_independent_deta_priority=True,
        enable_m4_binding_queue_priority=True,
        enable_m4_counterfactual_gate=True,
        enable_branch_dispatch_v2=False,
    )


def resolve_v400_runtime(
    *,
    coupling_mode: str = COUPLING_ORTHOGONAL,
    enable_v400: bool = False,
    v400_flags: V400Flags | None = None,
    enable_core_sched_joint: bool = False,
    core_sched_config: Any | None = None,
    traffic_planner_mode: str = 'T0_contiguous',
    enable_corridor_evacuation: bool = False,
    enable_r3_runtime: bool = False,
    physical_feedback: bool = False,
) -> ResolvedV400Runtime:
    """Resolve explicit V400 settings while preserving the legacy coupled path."""
    if coupling_mode not in COUPLING_MODES:
        raise ValueError(f'v400_coupling must be one of {COUPLING_MODES}')
    if v400_flags is not None and not isinstance(v400_flags, V400Flags):
        raise TypeError('v400_flags must be a V400Flags instance or None')

    requested = {
        'enable_v400': bool(enable_v400),
        'v400_flags': _flag_record(v400_flags),
        'enable_core_sched_joint': bool(enable_core_sched_joint),
        'core_sched_config_supplied': core_sched_config is not None,
        'traffic_planner_mode': traffic_planner_mode,
        'enable_corridor_evacuation': bool(enable_corridor_evacuation),
        'enable_r3_runtime': bool(enable_r3_runtime),
        'physical_feedback': bool(physical_feedback),
    }
    dependencies: list[dict[str, Any]] = []
    warnings: list[str] = []

    if coupling_mode == COUPLING_LEGACY:
        v400_enabled = bool(enable_v400 or (v400_flags is not None and v400_flags.any_enabled))
        flags = v400_flags
        if v400_enabled:
            flags = flags if flags is not None else V400Flags.full_closed_loop()
            enable_core_sched_joint = True
            if core_sched_config is None:
                core_sched_config = _default_legacy_core_sched_config()
            if traffic_planner_mode == 'T0_contiguous':
                traffic_planner_mode = 'T6_sgm_memir'
            enable_corridor_evacuation = True
            enable_r3_runtime = True
            physical_feedback = True
            for target in _LEGACY_FORCED_MECHANISMS:
                dependencies.append({
                    'source': 'legacy_coupled:v400_enabled_or_any_flag',
                    'target': target,
                    'kind': 'legacy_coupling',
                    'auto_enabled': True,
                    'note': 'Historical v4.1.0 implicit coupling retained only for legacy compatibility.',
                })
        effective = {
            'enable_v400': v400_enabled,
            'v400_flags': _flag_record(flags),
            'v400_runtime_enabled': bool(flags is not None and flags.any_enabled),
            'enable_core_sched_joint': bool(enable_core_sched_joint),
            'core_sched_config_supplied': core_sched_config is not None,
            'traffic_planner_mode': traffic_planner_mode,
            'enable_corridor_evacuation': bool(enable_corridor_evacuation),
            'enable_r3_runtime': bool(enable_r3_runtime),
            'physical_feedback': bool(physical_feedback),
        }
        record = ResolvedV400Config(coupling_mode, requested, effective, tuple(dependencies), tuple(warnings),
                                    dependency_expanded_config=dict(effective))
        return ResolvedV400Runtime(
            v400_enabled=v400_enabled, flags=flags,
            enable_core_sched_joint=enable_core_sched_joint, core_sched_config=core_sched_config,
            traffic_planner_mode=traffic_planner_mode,
            enable_corridor_evacuation=enable_corridor_evacuation,
            enable_r3_runtime=enable_r3_runtime, physical_feedback=physical_feedback,
            config=record,
        )

    # ---- orthogonal mode -------------------------------------------------
    requested_flags = v400_flags
    if requested_flags is None and enable_v400:
        requested_flags = V400Flags.full_closed_loop()
    if requested_flags is None:
        flags: V400Flags | None = None
        v400_enabled = False
    else:
        effective_flags = requested_flags.as_record()
        for flag, prerequisites in _FLAG_PREREQUISITES.items():
            if not effective_flags.get(flag, False):
                continue
            for prerequisite in prerequisites:
                auto = not effective_flags.get(prerequisite, False)
                effective_flags[prerequisite] = True
                dependencies.append({
                    'source': f'flag:{flag}',
                    'target': f'flag:{prerequisite}',
                    'kind': 'flag_prerequisite',
                    'auto_enabled': auto,
                    'note': f'{flag} consumes the ControlState/forecast maintained by {prerequisite}.',
                })
        if effective_flags.get('causal_charge_deferral', False):
            if not enable_r3_runtime:
                enable_r3_runtime = True
                auto = True
            else:
                auto = False
            dependencies.append({
                'source': 'flag:causal_charge_deferral',
                'target': 'enable_r3_runtime',
                'kind': 'infrastructure',
                'auto_enabled': auto,
                'note': 'Charge deferral is triggered by the R3 battery runtime callback; hard reserve is preserved.',
            })
        if effective_flags.get('corridor_evacuation', False) and not enable_corridor_evacuation:
            enable_corridor_evacuation = True
            auto = True
        else:
            auto = False
        if effective_flags.get('corridor_evacuation', False) or enable_corridor_evacuation:
            dependencies.append({
                'source': 'flag:corridor_evacuation',
                'target': 'enable_corridor_evacuation',
                'kind': 'mechanism_mapping',
                'auto_enabled': auto,
                'note': 'The corridor_evacuation flag is mapped to the engine evacuation switch.',
            })
        if enable_corridor_evacuation:
            effective_flags['corridor_evacuation'] = True
        flags = V400Flags(**effective_flags)
        v400_enabled = bool(flags.any_enabled)
        if not v400_enabled:
            flags = None
            if enable_v400:
                warnings.append('enable_v400=True with all flags false; V400 runtime is disabled in orthogonal mode.')
        dependency_expanded_flags = dict(effective_flags)
        if effective_flags.get('shadow_prices') and not any(
                effective_flags.get(name) for name in ('causal_deta', 'causal_conwip', 'causal_charge_deferral')):
            warnings.append(
                'shadow_prices has no decision effect without causal_deta, causal_conwip or causal_charge_deferral; '
                'it only updates observable price state.'
            )

    expanded_flags = locals().get('dependency_expanded_flags', _flag_record(flags))
    effective = {
        'enable_v400': v400_enabled,
        'v400_flags': _flag_record(flags),
        'v400_runtime_enabled': bool(flags is not None and flags.any_enabled),
        'enable_core_sched_joint': bool(enable_core_sched_joint),
        'core_sched_config_supplied': core_sched_config is not None,
        'traffic_planner_mode': traffic_planner_mode,
        'enable_corridor_evacuation': bool(enable_corridor_evacuation),
        'enable_r3_runtime': bool(enable_r3_runtime),
        'physical_feedback': bool(physical_feedback),
    }
    record = ResolvedV400Config(coupling_mode, requested, effective, tuple(dependencies), tuple(warnings),
                                dependency_expanded_config=dict(effective, v400_flags=expanded_flags))
    return ResolvedV400Runtime(
        v400_enabled=v400_enabled, flags=flags,
        enable_core_sched_joint=bool(enable_core_sched_joint), core_sched_config=core_sched_config,
        traffic_planner_mode=traffic_planner_mode,
        enable_corridor_evacuation=bool(enable_corridor_evacuation),
        enable_r3_runtime=bool(enable_r3_runtime), physical_feedback=bool(physical_feedback),
        config=record,
    )
