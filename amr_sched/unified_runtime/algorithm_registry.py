"""Resolve versioned L2–L5 providers once for a unified session."""

from dataclasses import dataclass
from functools import lru_cache

from amr_sched.algorithms import adaptive_servo_dock, bottleneck_capex, ca_sg_ladp, deta, headway_cbf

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


@dataclass(frozen=True, slots=True)
class ResolvedProvider:
    """The callable policy and its immutable execution provenance."""

    spec: ProviderSpec
    implementation: object
    provenance: AlgorithmProvenance


_HEADWAY = ProviderSpec('L2', 'Headway-CBF', 'python-temporal-v1', frozenset({'headway', 'motion_gate'}),
                        headway_cbf.HeadwayCBF, headway_cbf.probe_native,
                        'RF-MARS and WholeLine expose temporal leases. The native metric shield requires a planar plant state.')
_DOCK = ProviderSpec('L2', 'AdaptiveServo_Dock', 'python-measured-v1', frozenset({'docking', 'measured_evidence'}),
                     adaptive_servo_dock.AdaptiveServoDock, adaptive_servo_dock.probe_native,
                     'The native docking ABI owns a synthetic episode. WholeLine consumes correlated external measurements.')
_DETA = ProviderSpec('L3', 'DETA', 'python-aging-v1', frozenset({'dispatch', 'bounded_waiting', 'route_request'}),
                     deta.DETA, deta.probe_native, 'The native DETA ABI accepts seeded experiment tapes.')
_ROLLING = tuple(ProviderSpec('L4', name, 'python-cvcr-rho-v1', frozenset({'rolling_horizon', 'commitment_preserving'}),
                             ca_sg_ladp.RollingHorizon, ca_sg_ladp.probe_native,
                             'The workshop ABI requires its own feature tape. Live replanning uses canonical tour leases.',
                             ca_sg_ladp.FEATURE_SCHEMA) for name in ('CA-SG-LADP', 'SG-LADP', 'Plan_RHO'))
_CAPEX = ProviderSpec('L5', 'Bottleneck-CAPEX', 'python-analytical-v1', frozenset({'sizing', 'read_only'}),
                      lambda: bottleneck_capex.compare, bottleneck_capex.probe_native,
                      'The Track D ABI simulates generated workloads. CAPEX is evaluated on committed evidence.')
_METRIC = ProviderSpec('L2', 'Headway-CBF', 'adaptive-traffic-c-abi-v1', frozenset({'metric_shield'}),
                       headway_cbf.MetricShield, headway_cbf.probe_native, '')
_SPECS = (_HEADWAY, _DOCK, _DETA, *_ROLLING, _CAPEX, _METRIC)
_DEFAULTS = (_HEADWAY, _DOCK, _DETA, _ROLLING[0], _CAPEX)


@lru_cache(maxsize=1)
def default_algorithm_registry():
    """Reuse default selection and native probe results across sibling sessions."""
    return AlgorithmRegistry()


def sizing_for_recorded_provider(provenance):
    """Return the exact analytical callable identified by a frame, without probing."""
    if (provenance is not None and provenance.layer == _CAPEX.layer and provenance.provider_id == _CAPEX.provider_id
            and provenance.version == _CAPEX.version and provenance.backend == 'python_fallback'):
        return _CAPEX.factory()
    return None


class AlgorithmRegistry:
    """Select implementations by layer, ID, version, and required capabilities."""

    def __init__(self, *, force_fallback=False, probe_experiments=False):
        """Set probe policy. Forced fallback performs no native loading or compilation."""
        self.force_fallback = force_fallback
        self.probe_experiments = probe_experiments

    def describe(self):
        """List available providers and their declared capabilities without running native probes."""
        return [dict(layer=spec.layer, provider_id=spec.provider_id, version=spec.version,
                     capabilities=sorted(spec.capabilities)) for spec in _SPECS]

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
                return ResolvedProvider(spec, spec.factory(), AlgorithmProvenance(
                    layer, spec.provider_id, spec.version, 'native', native_probe=probe, seed=seed))
            probe = 'disabled by forced fallback' if self.force_fallback else spec.probe(self.probe_experiments)
            fallback = 'forced by configuration' if self.force_fallback else spec.fallback_reason
            if not self.force_fallback and any(reason in probe for reason in (
                    'unavailable', 'OSError', 'AttributeError', 'CalledProcessError', 'TimeoutExpired', 'check failed')):
                fallback = f'{fallback} Native probe reported {probe}'
            digest = ca_sg_ladp.weight_digest() if spec is _ROLLING[0] else None
            implementation = spec.factory(spec.provider_id) if layer == 'L4' else spec.factory()
            return ResolvedProvider(spec, implementation, AlgorithmProvenance(
                layer, spec.provider_id, spec.version, 'python_fallback', fallback, weight_digest=digest,
                native_probe=probe, feature_schema=spec.feature_schema, seed=seed))
        raise ValueError(f'Incompatible selection {layer}/{provider_id} version={version!r} capabilities={sorted(required)}')

    def resolve_session(self, *, mode, seed, planner=None, selections=None):
        """Resolve all roles, including the legacy planner alias for L3 DETA.

        Selectors are keyed by layer, or L2.docking for the independent docking role.
        Each value is a provider ID or keyword arguments to resolve_provider.
        """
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
