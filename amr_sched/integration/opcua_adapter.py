# -*- coding: utf-8 -*-
"""Read-only OPC UA interlock adapter for the safety-PLC boundary (W5).

The adapter turns one OPC UA read into an immutable :class:`OpcUaInterlockState`
that the scheduling kernel may consume. Three properties are structural rather
than runtime conventions:

* **No second direction.** The adapter exposes ``available`` / ``fetch`` /
  ``read_interlock`` only; it has no ``write_value``, no ``call_method`` and no
  session service that mutates the PLC. The module never imports the OPC UA
  client for writing.
* **Fail closed on every uncertainty.** A missing observation timestamp, a
  timestamp in the future, a heartbeat older than ``max_age_s``, an unreadable
  or wrongly typed node, a missing required binding, or a backend exception all
  yield ``safety_plc_estop=True`` together with a ``PLC_*`` interlock code. The
  downstream dispatcher therefore cannot mistake "unknown" for "safe".
* **Deterministic loopback first.** A plain zero-argument callable may be
  injected as the read backend, so the whole adapter can be audited in-process
  without an OPC UA server. The optional ``asyncua`` client path is imported
  lazily; ``asyncua`` is never a hard dependency of this module.

``PROTOCOL_VALIDATION_TIER`` states the honesty boundary: the read protocol and
the fail-closed state machine are verified against a deterministic loopback
backend, while the physical site PLC program, its watchdog timing and the
production network path remain unverified pending site commissioning.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from importlib.util import find_spec
from math import isfinite
from typing import Any

from .mes_wms_gateway import (
    GatewayNotConfigured,
    GatewaySnapshot,
    ReadOnlyGateway,
    snapshot_digest,
)

#: Honesty boundary: protocol verified in loopback, site PLC still unverified.
PROTOCOL_VALIDATION_TIER = 'PROTOCOL_VERIFIED_PENDING_SITE_PLC'

#: Interlock codes. Every non-OK code implies ``safety_plc_estop=True``.
INTERLOCK_OK = 'PLC_OK'
INTERLOCK_STALE = 'PLC_STALE_INTERLOCK'
INTERLOCK_ESTOP = 'PLC_ESTOP_ACTIVE'
INTERLOCK_READ_FAULT = 'PLC_READ_FAULT'
INTERLOCK_CODES = (
    INTERLOCK_OK,
    INTERLOCK_STALE,
    INTERLOCK_ESTOP,
    INTERLOCK_READ_FAULT,
)

#: Canonical alias of the fail-closed E-stop node.
ESTOP_ALIAS = 'safety_plc_estop'
#: Accepted spellings of that node, so a site naming drift cannot open the gate.
ESTOP_ALIASES = (ESTOP_ALIAS, 'estop', 'e_stop', 'plc_estop')

#: Reading keys that carry metadata instead of node values.
_RESERVED_KEYS = ('obs_s', 'timestamp_s', 'captured_s', 'values', 'error')
_OBS_KEYS = ('obs_s', 'timestamp_s', 'captured_s')

VALUE_TYPES = ('bool', 'int', 'float', 'string')


class _ReadFault(ValueError):
    """A reading that cannot be trusted (shape, timestamp or value type)."""


def _check_ident(value: object, label: str, *, limit: int = 256) -> str:
    """Return a trimmed identifier or raise ``ValueError`` for unsafe text."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be a non-empty string')
    if len(value) > limit:
        raise ValueError(f'{label} must be at most {limit} characters')
    if any(char.isspace() or not char.isprintable() for char in value):
        raise ValueError(f'{label} must not contain whitespace or control characters')
    return value


@dataclass(frozen=True)
class OpcUaNodeBinding:
    """One read-only OPC UA node mapped to a stable scheduling alias."""

    node_id: str
    alias: str
    value_type: str = 'bool'
    required: bool = True

    def __post_init__(self) -> None:
        _check_ident(self.node_id, 'node_id')
        _check_ident(self.alias, 'alias', limit=128)
        if self.value_type not in VALUE_TYPES:
            raise ValueError(
                f'value_type must be one of {VALUE_TYPES}, got {self.value_type!r}'
            )
        if not isinstance(self.required, bool):
            raise ValueError('required must be a boolean')


@dataclass(frozen=True)
class OpcUaInterlockState:
    """Immutable outcome of one interlock read.

    ``captured_s`` is the observation timestamp reported by the backend, or
    ``-1`` when the backend never produced one. ``age_s`` is ``now_s -
    captured_s`` (or ``-1`` without a timestamp) and is therefore negative when
    the backend reported a timestamp in the future, which is itself a stale
    condition. ``values`` holds the coerced node values; ``adapter_error`` is
    added to that mapping whenever the state was reached through a fault.
    """

    safety_plc_estop: bool
    stale: bool
    interlock_code: str
    captured_s: int
    age_s: int
    values: dict[str, Any]
    validation_tier: str = PROTOCOL_VALIDATION_TIER

    def __post_init__(self) -> None:
        for name in ('safety_plc_estop', 'stale'):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f'{name} must be a boolean')
        if self.interlock_code not in INTERLOCK_CODES:
            raise ValueError(
                f'interlock_code must be one of {INTERLOCK_CODES}, '
                f'got {self.interlock_code!r}'
            )
        for name in ('captured_s', 'age_s'):
            if type(getattr(self, name)) is not int:
                raise ValueError(f'{name} must be an integer second')
        if not isinstance(self.values, Mapping):
            raise ValueError('values must be a mapping')
        object.__setattr__(self, 'values', deepcopy(dict(self.values)))
        if not isinstance(self.validation_tier, str) or not self.validation_tier:
            raise ValueError('validation_tier must be a non-empty string')
        if self.interlock_code == INTERLOCK_OK and (self.safety_plc_estop or self.stale):
            raise ValueError('PLC_OK cannot be reported together with estop or stale')

    @property
    def actuation_blocked(self) -> bool:
        """True whenever the interlock does not positively prove safety."""
        return self.safety_plc_estop or self.stale or self.interlock_code != INTERLOCK_OK

    def as_record(self) -> dict[str, Any]:
        """Return a JSON-safe record detached from this state."""
        return {
            'safety_plc_estop': self.safety_plc_estop,
            'stale': self.stale,
            'interlock_code': self.interlock_code,
            'captured_s': self.captured_s,
            'age_s': self.age_s,
            'values': deepcopy(self.values),
            'validation_tier': self.validation_tier,
        }


@dataclass(frozen=True)
class OpcUaClientConfig:
    """Endpoint settings for the optional, lazily imported ``asyncua`` client.

    The adapter never connects on import and never installs ``asyncua``; when
    the package is missing the gateway simply reports itself unavailable and
    every read fails closed. ``password`` is excluded from ``repr``.
    """

    endpoint_url: str
    security_string: str | None = None
    session_timeout_s: int = 10
    username: str | None = None
    password: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        url = self.endpoint_url
        if not isinstance(url, str) or not url.strip():
            raise ValueError('endpoint_url must be a non-empty string')
        if any(char.isspace() or not char.isprintable() for char in url):
            raise ValueError('endpoint_url must not contain whitespace or control characters')
        allowed = ('opc.tcp://', 'opc.https://', 'opc.wss://', 'https://')
        if not url.startswith(allowed) or len(url.split('://', 1)[1]) < 3:
            raise ValueError(
                f'endpoint_url must use one of {allowed} with a concrete host, got {url!r}'
            )
        if type(self.session_timeout_s) is not int or self.session_timeout_s <= 0:
            raise ValueError('session_timeout_s must be a positive integer')
        if self.security_string is not None:
            _check_ident(self.security_string, 'security_string', limit=1024)


#: Zero-argument read backend: returns a mapping of metadata and node values.
ReadBackend = Callable[[], Mapping[str, Any]]

#: Default fail-closed binding set used when no explicit binding is supplied.
DEFAULT_BINDINGS: tuple[OpcUaNodeBinding, ...] = (
    OpcUaNodeBinding(node_id='ns=2;s=SafetyPLC.EStop', alias=ESTOP_ALIAS),
)


def _lookup(values: Mapping[str, Any], binding: OpcUaNodeBinding) -> tuple[bool, Any]:
    """Resolve one binding by alias, by node id, or by accepted E-stop spelling."""
    if binding.alias in values:
        return True, values[binding.alias]
    if binding.node_id in values:
        return True, values[binding.node_id]
    if binding.alias in ESTOP_ALIASES:
        for alias in ESTOP_ALIASES:
            if alias in values:
                return True, values[alias]
    return False, None


def _coerce(value: Any, value_type: str) -> Any:
    """Coerce one node value to its declared type, or raise :class:`_ReadFault`."""
    if value_type == 'bool':
        if isinstance(value, bool):
            return value
        if type(value) is int and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ('true', 'false'):
            return value.strip().lower() == 'true'
        raise _ReadFault(f'value {value!r} cannot be read as a boolean')
    if value_type == 'int':
        if type(value) is int:
            return value
        raise _ReadFault(f'value {value!r} cannot be read as an integer')
    if value_type == 'float':
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            raise _ReadFault(f'value {value!r} cannot be read as a finite float')
        return float(value)
    if value_type == 'string':
        if isinstance(value, str):
            return value
        raise _ReadFault(f'value {value!r} cannot be read as a string')
    raise _ReadFault(f'unknown value_type {value_type!r}')


def _normalize_reading(raw: Any) -> tuple[int | None, dict[str, Any]]:
    """Split a backend reading into ``(observation timestamp, node values)``."""
    if not isinstance(raw, Mapping):
        raise _ReadFault(
            f'read backend must return a mapping, got {type(raw).__name__}'
        )
    data = dict(raw)
    error = data.get('error')
    if error is not None:
        raise _ReadFault(f'read backend reported an error: {error!r}')
    obs_s: int | None = None
    for key in _OBS_KEYS:
        if key in data:
            value = data[key]
            if type(value) is not int:
                raise _ReadFault(
                    f'{key} must be an integer second, got {type(value).__name__}'
                )
            obs_s = value
            break
    nested = data.get('values')
    if nested is None:
        return obs_s, {str(key): value for key, value in data.items()
                       if key not in _RESERVED_KEYS}
    if not isinstance(nested, Mapping):
        raise _ReadFault('values must be a mapping of alias or node id to value')
    values = {str(key): value for key, value in nested.items()}
    for key, value in data.items():
        if key not in _RESERVED_KEYS:
            values[str(key)] = value
    return obs_s, values


def _freshness_error(obs_s: int | None, now_s: int, max_age_s: int) -> str | None:
    """Describe why a timestamp is not trustworthy, or return ``None``."""
    if obs_s is None:
        return 'observation timestamp missing: heartbeat freshness cannot be proven'
    if obs_s > now_s:
        return (
            f'observation timestamp {obs_s}s lies in the future relative to '
            f'now_s={now_s}s'
        )
    age = now_s - obs_s
    if age > max_age_s:
        return f'heartbeat is stale: age {age}s exceeds max_age_s={max_age_s}'
    return None


class AsyncUaClientBackend:
    """Synchronous facade over the optional ``asyncua`` client.

    ``asyncua`` is imported only inside :meth:`__call__`, so this module and the
    package ``__init__`` stay importable on machines without the dependency.
    The observation timestamp is captured *before* the network round trip, so a
    stalled session surfaces as a stale heartbeat instead of a fresh one.
    """

    def __init__(self, config: OpcUaClientConfig,
                 bindings: Sequence[OpcUaNodeBinding]) -> None:
        self._config = config
        self._bindings = tuple(bindings)

    def available(self) -> bool:
        """True only when the optional client package is importable."""
        return find_spec('asyncua') is not None

    def __call__(self) -> Mapping[str, Any]:
        if not self.available():
            raise GatewayNotConfigured(
                'asyncua is not installed; inject a loopback read_backend or '
                'install asyncua for the live OPC UA client path'
            )
        from time import time

        started_s = int(time())
        values = _run_blocking(self._read_values())
        return {'obs_s': started_s, 'values': values}

    async def _read_values(self) -> dict[str, Any]:
        from asyncua import Client  # imported lazily on purpose

        client = Client(url=self._config.endpoint_url,
                        timeout=self._config.session_timeout_s)
        try:
            if self._config.username is not None:
                client.set_user(self._config.username)
                client.set_password(self._config.password or '')
            async with client:
                values: dict[str, Any] = {}
                for binding in self._bindings:
                    node = client.get_node(binding.node_id)
                    values[binding.alias] = await node.read_value()
                return values
        finally:
            await _close_quietly(client)


async def _close_quietly(client: Any) -> None:
    """Best-effort session teardown that never masks a read fault."""
    closer = getattr(client, 'disconnect', None)
    if closer is None:
        return
    try:
        result = closer()
        if hasattr(result, '__await__'):
            await result
    except Exception:  # a teardown failure must not turn a fault into a success
        return


def _run_blocking(coroutine: Any) -> Any:
    """Run a coroutine to completion on a private event loop."""
    from asyncio import new_event_loop, set_event_loop

    loop = new_event_loop()
    try:
        set_event_loop(loop)
        return loop.run_until_complete(coroutine)
    finally:
        try:
            loop.close()
        finally:
            set_event_loop(None)


class OpcUaReadOnlyAdapter:
    """Read-only OPC UA gateway that fails closed on every interlock uncertainty.

    ``read_backend`` is a zero-argument callable returning a mapping with an
    optional observation timestamp (``obs_s``) and node values keyed by alias or
    node id. ``client_config`` switches to the lazily imported ``asyncua`` path.
    Supplying both, or neither, is rejected/resolved up front so the adapter has
    exactly one data path.
    """

    def __init__(self, name: str = 'opcua-safety-plc', *,
                 bindings: Sequence[OpcUaNodeBinding] = DEFAULT_BINDINGS,
                 read_backend: ReadBackend | None = None,
                 client_config: OpcUaClientConfig | None = None,
                 max_age_s: int = 5) -> None:
        self._name = _check_ident(name, 'name', limit=128)
        bound = tuple(bindings) or DEFAULT_BINDINGS
        for binding in bound:
            if not isinstance(binding, OpcUaNodeBinding):
                raise ValueError(
                    f'bindings must be OpcUaNodeBinding instances, got {type(binding).__name__}'
                )
        aliases = [binding.alias for binding in bound]
        if len(set(aliases)) != len(aliases):
            raise ValueError('binding aliases must be unique')
        if type(max_age_s) is not int or max_age_s < 0:
            raise ValueError('max_age_s must be a non-negative integer second')
        if read_backend is not None and client_config is not None:
            raise ValueError('supply either read_backend or client_config, not both')
        if read_backend is not None and not callable(read_backend):
            raise ValueError(
                f'read_backend must be a zero-argument callable, got {type(read_backend).__name__}'
            )
        if client_config is not None and not isinstance(client_config, OpcUaClientConfig):
            raise ValueError('client_config must be an OpcUaClientConfig instance')
        self._bindings = bound
        self._max_age_s = max_age_s
        self._client_config = client_config
        self._client_backend = (
            AsyncUaClientBackend(client_config, bound) if client_config is not None else None
        )
        self._read_backend = (self._client_backend if self._client_backend is not None
                              else read_backend)

    @property
    def name(self) -> str:
        """Gateway name, unique inside a :class:`GatewayRegistry`."""
        return self._name

    @property
    def bindings(self) -> tuple[OpcUaNodeBinding, ...]:
        """Configured read-only node bindings."""
        return self._bindings

    @property
    def max_age_s(self) -> int:
        """Maximum accepted heartbeat age in seconds."""
        return self._max_age_s

    def available(self) -> bool:
        """True when a data path exists and needs no missing optional package."""
        if self._read_backend is None:
            return False
        if self._client_backend is not None:
            return self._client_backend.available()
        return True

    def _state(self, *, estop: bool, stale: bool, code: str, obs_s: int | None,
               now_s: int, values: Mapping[str, Any],
               error: str | None = None) -> OpcUaInterlockState:
        payload = {str(key): deepcopy(value) for key, value in dict(values).items()}
        if error is not None:
            payload['adapter_error'] = error
        return OpcUaInterlockState(
            safety_plc_estop=estop,
            stale=stale,
            interlock_code=code,
            captured_s=obs_s if obs_s is not None else -1,
            age_s=(now_s - obs_s) if obs_s is not None else -1,
            values=payload,
        )

    def read_interlock(self, *, now_s: int) -> OpcUaInterlockState:
        """Read the interlock once and return a fail-closed immutable state."""
        if type(now_s) is not int:
            raise ValueError('now_s must be an integer second')
        obs_s: int | None = None
        values: dict[str, Any] = {}
        read_error: str | None = None
        if self._read_backend is None:
            read_error = (
                f'gateway {self._name!r} has no read backend; inject read_backend '
                'or a reachable client_config'
            )
        else:
            try:
                obs_s, values = _normalize_reading(self._read_backend())
            except _ReadFault as exc:
                read_error = str(exc)
            except Exception as exc:  # any backend failure is an interlock fault
                read_error = f'read backend raised {type(exc).__name__}: {exc}'
        if read_error is not None:
            return self._state(estop=True, stale=True, code=INTERLOCK_READ_FAULT,
                               obs_s=obs_s, now_s=now_s, values=values, error=read_error)
        freshness = _freshness_error(obs_s, now_s, self._max_age_s)
        if freshness is not None:
            return self._state(estop=True, stale=True, code=INTERLOCK_STALE,
                               obs_s=obs_s, now_s=now_s, values=values, error=freshness)
        coerced: dict[str, Any] = {}
        estop: bool | None = None
        for binding in self._bindings:
            found, value = _lookup(values, binding)
            if not found:
                if not binding.required:
                    continue
                return self._state(
                    estop=True, stale=False, code=INTERLOCK_READ_FAULT,
                    obs_s=obs_s, now_s=now_s, values=coerced,
                    error=(f'missing required node {binding.alias!r} ({binding.node_id}); '
                           'interlock cannot be proven'),
                )
            try:
                coerced_value = _coerce(value, binding.value_type)
            except _ReadFault as exc:
                return self._state(
                    estop=True, stale=False, code=INTERLOCK_READ_FAULT,
                    obs_s=obs_s, now_s=now_s, values=coerced,
                    error=f'node {binding.alias!r} ({binding.node_id}): {exc}',
                )
            coerced[binding.alias] = coerced_value
            if binding.alias in ESTOP_ALIASES and binding.value_type == 'bool':
                estop = coerced_value
        if estop is None:
            # A reading may carry the E-stop under an accepted spelling even
            # when no binding names it; use that signal instead of losing it.
            for alias in ESTOP_ALIASES:
                if alias not in values:
                    continue
                try:
                    estop = _coerce(values[alias], 'bool')
                except _ReadFault as exc:
                    return self._state(
                        estop=True, stale=False, code=INTERLOCK_READ_FAULT,
                        obs_s=obs_s, now_s=now_s, values=coerced,
                        error=f'node {alias!r}: {exc}',
                    )
                coerced.setdefault(alias, estop)
                break
        if estop is None:
            return self._state(
                estop=True, stale=False, code=INTERLOCK_READ_FAULT,
                obs_s=obs_s, now_s=now_s, values=coerced,
                error=('no readable boolean safety_plc_estop binding; '
                       'the E-stop state cannot be proven'),
            )
        if estop:
            return self._state(estop=True, stale=False, code=INTERLOCK_ESTOP,
                               obs_s=obs_s, now_s=now_s, values=coerced)
        return self._state(estop=False, stale=False, code=INTERLOCK_OK,
                           obs_s=obs_s, now_s=now_s, values=coerced)

    def fetch(self, *, now_s: int) -> GatewaySnapshot:
        """Snapshot the interlock state as a frozen, digest-stamped record."""
        if not self.available():
            raise GatewayNotConfigured(
                f'gateway {self._name!r} has no usable OPC UA data path '
                '(missing asyncua or missing read_backend)'
            )
        state = self.read_interlock(now_s=now_s)
        payload = {
            'gateway': self._name,
            'read_only': True,
            'safety_plc_estop': state.safety_plc_estop,
            'stale': state.stale,
            'interlock_code': state.interlock_code,
            'captured_s': state.captured_s,
            'age_s': state.age_s,
            'max_age_s': self._max_age_s,
            'values': deepcopy(state.values),
            'validation_tier': state.validation_tier,
        }
        return GatewaySnapshot(source=self._name, captured_s=now_s, payload=payload,
                               digest=snapshot_digest(payload))


def read_only_surface(adapter: OpcUaReadOnlyAdapter) -> tuple[str, ...]:
    """Public method names of an adapter, used by audits and regression tests."""
    return tuple(sorted(
        name for name in dir(type(adapter))
        if not name.startswith('_') and callable(getattr(type(adapter), name, None))
    ))


__all__ = (
    'DEFAULT_BINDINGS',
    'ESTOP_ALIAS',
    'ESTOP_ALIASES',
    'INTERLOCK_CODES',
    'INTERLOCK_ESTOP',
    'INTERLOCK_OK',
    'INTERLOCK_READ_FAULT',
    'INTERLOCK_STALE',
    'PROTOCOL_VALIDATION_TIER',
    'VALUE_TYPES',
    'AsyncUaClientBackend',
    'OpcUaClientConfig',
    'OpcUaInterlockState',
    'OpcUaNodeBinding',
    'OpcUaReadOnlyAdapter',
    'ReadBackend',
    'ReadOnlyGateway',
    'read_only_surface',
)
