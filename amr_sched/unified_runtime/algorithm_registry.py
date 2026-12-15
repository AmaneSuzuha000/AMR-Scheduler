"""Resolve versioned provider slots with honest equivalence tiers and theorem scope.

``ProviderSpec.layer`` is a legacy resolver selection slot kept for API and
checkpoint compatibility; the canonical v4.1 five-layer taxonomy is exposed as
``ProviderSpec.canonical_layer`` and in ``describe()``.
"""

from dataclasses import dataclass
from functools import lru_cache

from amr_sched.algorithms import (
    adaptive_servo_dock,
    bmf_fj,
    bottleneck_capex,
    ca_sg_ladp,
    deta,
    headway_cbf,
)

from .layer_taxonomy import V4_LAYER_TAXONOMY, canonical_layer_name
from .models import AlgorithmProvenance, DataSourceMode


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """A provider's implementation, capability contract, and native probe."""

    layer: str
    provider_id: str
    version: str
    capabilities: frozenset[str]
    factory: object
    probe: object
    fallback_reason: str
    feature_schema: tuple[str, ...] = ()
    equivalence_tier: str = 'RUNTIME_PROXY'
    theorem_applicable: bool = False
    theorem_scope_note: str = ''
    canonical_layer: str = ''

    def __post_init__(self):
        if self.canonical_layer not in V4_LAYER_TAXONOMY:
            raise ValueError(f'Missing canonical v4.1 layer for provider {self.provider_id!r}')


@dataclass(frozen=True, slots=True)
class ResolvedProvider:
    """The callable policy and its immutable execution provenance."""

    spec: ProviderSpec
    implementation: object
    provenance: AlgorithmProvenance


_HEADWAY = ProviderSpec(
    'L2', 'Headway-CBF', 'python-temporal-v1', frozenset({'headway', 'motion_gate'}),
    headway_cbf.HeadwayCBF, headway_cbf.probe_native,
    'RF-MARS and WholeLine expose temporal leases. Live MetricShield runs on corridor geometry when native DLL is present.',
    equivalence_tier='FAITHFUL_ADAPTED_POLICY',
    theorem_applicable=False,
    theorem_scope_note='Continuous-time CBF theorem requires planar dynamics; discrete graph runtime adds live Rust atc_shield_filter check over active corridor geometries.',
    canonical_layer='L5',
)
_DOCK = ProviderSpec(
    'L2', 'AdaptiveServo_Dock', 'python-measured-v1', frozenset({'docking', 'measured_evidence'}),
    adaptive_servo_dock.AdaptiveServoDock, adaptive_servo_dock.probe_native,
    'Closed-loop kinematic servo + strict freshness/tolerance gate active; C++ episodic plant runs in offline harness.',
    equivalence_tier='FAITHFUL_ADAPTED_POLICY',
    theorem_applicable=False,
    theorem_scope_note='Stationary hold and kinematic convergence verified under noise-free planar servo; real F3 disturbance rejection requires physical validation.',
    canonical_layer='L5',
)
_DETA = ProviderSpec(
    'L3', 'DETA', 'python-aging-v1', frozenset({'dispatch', 'bounded_waiting', 'route_request'}),
    deta.DETA, deta.probe_native,
    'Live runtime executes aging promotion, bounded head deferral (<=3), and online wait-bound/censoring audits; live_v9 C++ runs ring ABI.',
    equivalence_tier='FAITHFUL_ADAPTED_POLICY',
    theorem_applicable=False,
    theorem_scope_note='Exact worst-case ring delay bound (D-bound) holds strictly under live_v9 single-ring capacity conditions; general topologies log online assumption_breaches.',
    canonical_layer='L3',
)
_ROLLING = (
    ProviderSpec(
        'L4', 'CA-SG-LADP', 'python-cvcr-rho-v1', frozenset({'rolling_horizon', 'commitment_preserving'}),
        ca_sg_ladp.RollingHorizon, ca_sg_ladp.probe_native,
        'Live runtime scores certified tours using calibrated 21-feature DEV ensemble weights (SHA-256 verified) and corridor congestion tolls.',
        ca_sg_ladp.FEATURE_SCHEMA,
        equivalence_tier='FAITHFUL_ADAPTED_POLICY',
        theorem_applicable=False,
        theorem_scope_note='Weights transferred from frozen MAP-01 DEV ensemble (21 features); transfer optimality beyond calibrated topology requires empirical validation.',
        canonical_layer='L4',
    ),
    ProviderSpec(
        'L4', 'SG-LADP', 'python-cvcr-rho-v1', frozenset({'rolling_horizon', 'commitment_preserving'}),
        ca_sg_ladp.RollingHorizon, ca_sg_ladp.probe_native,
        'Live runtime runs schedule-guided rolling selection without corridor congestion pricing.',
        ca_sg_ladp.FEATURE_SCHEMA,
        equivalence_tier='FAITHFUL_ADAPTED_POLICY',
        theorem_applicable=False,
        theorem_scope_note='Schedule-guided heuristic without meso congestion toll; ablation baseline vs CA-SG-LADP.',
        canonical_layer='L4',
    ),
    ProviderSpec(
        'L4', 'Plan_RHO', 'python-cvcr-rho-v1', frozenset({'rolling_horizon', 'commitment_preserving'}),
        ca_sg_ladp.RollingHorizon, ca_sg_ladp.probe_native,
        'Live runtime runs bounded 300s rolling-horizon lookahead minimizing arrival ETA plus projected corridor contention.',
        ca_sg_ladp.FEATURE_SCHEMA,
        equivalence_tier='FAITHFUL_ADAPTED_POLICY',
        theorem_applicable=False,
        theorem_scope_note='Finite-window lookahead baseline (300 s); not global optimal outside horizon.',
        canonical_layer='L4',
    ),
)
_BMF_FJ = ProviderSpec(
    'L4', 'BMF-FJ', 'python-non-nested-v1',
    frozenset({'rolling_horizon', 'commitment_preserving', 'non_nested_hall'}),
    bmf_fj.BMFFJDispatcher, bmf_fj.probe_native,
    'RF-MARS executes the adapted BMF-FJ policy in Python over the live five-class fleet model.',
    equivalence_tier='FAITHFUL_ADAPTED_POLICY',
    theorem_scope_note='Enumerates all 15 branch subsets exactly for projected demand and supply. '
                       'Fork-join credit uses estimated returns within the RF-MARS reservation model.',
    canonical_layer='L3',
)
_CAPEX = ProviderSpec(
    'L5', 'Bottleneck-CAPEX', 'python-analytical-v1', frozenset({'sizing', 'read_only'}),
    lambda: bottleneck_capex.compare, bottleneck_capex.probe_native,
    'Analytical Little-law and bottleneck expansion lower bound over committed frame telemetry.',
    equivalence_tier='FAITHFUL_ADAPTED_POLICY',
    theorem_applicable=True,
    theorem_scope_note='Exact deterministic bottleneck capacity bound conditioned strictly on observed bay/fleet work in the pinned revision.',
    canonical_layer='L1',
)
_METRIC = ProviderSpec(
    'L2', 'Headway-CBF', 'adaptive-traffic-c-abi-v1', frozenset({'metric_shield'}),
    headway_cbf.MetricShield, headway_cbf.probe_native, '',
    equivalence_tier='NATIVE_RESEARCH_KERNEL',
    theorem_applicable=True,
    theorem_scope_note='Direct native Rust MetricShield (atc_shield_filter) executing continuous-time CBF safety filter.',
    canonical_layer='L5',
)
_SPECS = (_HEADWAY, _DOCK, _DETA, *_ROLLING, _BMF_FJ, _CAPEX, _METRIC)
_DEFAULTS = (_HEADWAY, _DOCK, _DETA, _ROLLING[0], _CAPEX)


@lru_cache(maxsize=1)
def default_algorithm_registry():
    """Reuse default selection and native probe results across sibling sessions."""
    return AlgorithmRegistry()


def sizing_for_recorded_provider(provenance):
    """Return the exact analytical callable identified by a frame, without probing."""
    if (provenance is not None and provenance.layer == _CAPEX.layer and provenance.provider_id == _CAPEX.provider_id
            and provenance.version == _CAPEX.version and provenance.backend in {'python_fallback', 'analytical'}):
        return _CAPEX.factory()
    return None


class AlgorithmRegistry:
    """Select implementations by layer, ID, version, and required capabilities."""

    def __init__(self, *, force_fallback=False, probe_experiments=False):
        """Set probe policy. Forced fallback performs no native loading or compilation."""
        self.force_fallback = force_fallback
        self.probe_experiments = probe_experiments

    def describe(self):
        """List available providers and capabilities without running native probes."""
        return [
            dict(
                layer=spec.layer,
                canonical_layer=spec.canonical_layer,
                canonical_layer_name=canonical_layer_name(spec.canonical_layer),
                provider_id=spec.provider_id,
                version=spec.version,
                capabilities=sorted(spec.capabilities),
                equivalence_tier=spec.equivalence_tier,
                theorem_applicable=spec.theorem_applicable,
                theorem_scope_note=spec.theorem_scope_note,
            )
            for spec in _SPECS
        ]

    def resolve_provider(self, layer, provider_id, *, version=None, capabilities=(), seed=None):
        """Resolve a compatible provider or report the unsatisfied contract."""
        required = frozenset({capabilities} if isinstance(capabilities, str) else capabilities)
        for spec in _SPECS:
            if (spec.layer != layer or spec.provider_id.casefold() != provider_id.casefold()
                    or (version is not None and version != spec.version) or not required <= spec.capabilities):
                continue
            if spec is _METRIC:
                if self.force_fallback:
                    raise ValueError('Incompatible selection: the metric shield requires native execution')
                probe = spec.probe(self.probe_experiments)
                if 'atc_shield_filter smoke check passed' not in probe:
                    raise ValueError(f'Native metric shield unavailable ({probe})')
                return ResolvedProvider(
                    spec, spec.factory(),
                    AlgorithmProvenance(
                        layer, spec.provider_id, spec.version, 'native',
                        native_probe=probe, seed=seed,
                        equivalence_tier=spec.equivalence_tier,
                        theorem_applicable=spec.theorem_applicable,
                        theorem_scope_note=spec.theorem_scope_note,
                    ),
                )
            probe = 'disabled by forced fallback' if self.force_fallback else spec.probe(self.probe_experiments)
            fallback = 'forced by configuration' if self.force_fallback else spec.fallback_reason
            if not self.force_fallback and any(reason in probe for reason in (
                    'unavailable', 'OSError', 'AttributeError', 'CalledProcessError', 'TimeoutExpired', 'check failed')):
                fallback = f'{fallback} Native probe reported {probe}'

            if spec is _HEADWAY:
                shield = None
                backend = 'python_fallback'
                tier = 'RUNTIME_PROXY' if self.force_fallback else spec.equivalence_tier
                if not self.force_fallback and 'atc_shield_filter smoke check passed' in probe:
                    try:
                        shield = headway_cbf.MetricShield()
                        backend = 'hybrid_native_metric'
                        tier = 'FAITHFUL_ADAPTED_POLICY'
                    except Exception:
                        shield = None
                        tier = 'RUNTIME_PROXY'
                elif 'atc_shield_filter smoke check passed' not in probe:
                    tier = 'RUNTIME_PROXY'
                implementation = headway_cbf.HeadwayCBF(metric_shield=shield)
                return ResolvedProvider(
                    spec, implementation,
                    AlgorithmProvenance(
                        layer, spec.provider_id, spec.version, backend, fallback,
                        native_probe=probe, feature_schema=spec.feature_schema, seed=seed,
                        equivalence_tier=tier,
                        theorem_applicable=spec.theorem_applicable,
                        theorem_scope_note=spec.theorem_scope_note,
                    ),
                )

            digest = ca_sg_ladp.weight_digest() if spec is _ROLLING[0] else None
            tier = 'RUNTIME_PROXY' if (spec is _ROLLING[0] and digest is None) else spec.equivalence_tier
            implementation = spec.factory(spec.provider_id) if layer == 'L4' else spec.factory()
            return ResolvedProvider(
                spec, implementation,
                AlgorithmProvenance(
                    layer, spec.provider_id, spec.version, 'python_fallback', fallback, weight_digest=digest,
                    native_probe=probe, feature_schema=spec.feature_schema, seed=seed,
                    equivalence_tier=tier,
                    theorem_applicable=spec.theorem_applicable,
                    theorem_scope_note=spec.theorem_scope_note,
                ),
            )
        raise ValueError(f'Incompatible selection {layer}/{provider_id} version={version!r} capabilities={sorted(required)}')

    def resolve_session(self, *, mode, seed, planner=None, selections=None):
        """Resolve all roles, including the legacy planner alias for L3 DETA."""
        if DataSourceMode(mode) is not DataSourceMode.SIMULATION_LIVE:
            if planner is not None or selections:
                raise ValueError('Incompatible selection: algorithm overrides require live simulation')
            return ()
        keys = ('L2', 'L2.docking', 'L3', 'L4', 'L5')
        selections = dict(selections or {})
        unknown = selections.keys() - set(keys)
        if unknown:
            raise ValueError(f'Incompatible selection roles: {sorted(unknown)}')
        if planner is not None:
            if not isinstance(planner, str) or planner.casefold() != 'deta':
                raise ValueError(f'Incompatible legacy planner {planner!r}')
            selections.setdefault('L3', 'DETA')
        resolved = []
        for key, default in zip(keys, _DEFAULTS):
            select = selections.get(key, default.provider_id)
            options = {'provider_id': select} if isinstance(select, str) else dict(select)
            if options.keys() - {'provider_id', 'version', 'capabilities'}:
                raise ValueError(f'Incompatible selection options for {key}')
            required = options.pop('capabilities', ())
            required = (required,) if isinstance(required, str) else required
            options.setdefault('provider_id', default.provider_id)
            resolved.append(self.resolve_provider(default.layer, **options, seed=seed,
                                                  capabilities=default.capabilities | frozenset(required)))
        return tuple(resolved)

    def resolve(self, *, scenario=None, mode=DataSourceMode.SIMULATION_LIVE, seed=None, planner=None, selections=None):
        """Return metadata through the existing runtime resolver hook."""
        return tuple(item.provenance for item in self.resolve_session(mode=mode, seed=seed, planner=planner,
                                                                       selections=selections))
