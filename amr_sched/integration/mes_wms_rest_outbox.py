# -*- coding: utf-8 -*-
"""Durable, idempotent MES/WMS REST outbox with a loopback-only actuation guard.

The outbox is the write side of the MES/WMS boundary, so it is built to survive
everything that happens between "the scheduler decided" and "the site system
acknowledged":

* **WAL durability.** The store runs SQLite in ``journal_mode=WAL`` with
  ``synchronous=FULL``, so a committed status transition survives a process
  kill. Closing and reopening the outbox reconciles from the file alone; there is
  no in-memory cursor that could replay delivered rows.
* **Idempotency by content.** ``(idempotency_key, payload_sha256)`` identifies a
  message. Re-enqueueing the same pair is an idempotent replay that returns the
  stored record untouched; reusing the key with a different body is rejected
  instead of silently overwriting, and a second ``message_id`` for a new key is
  rejected by the ``UNIQUE`` constraint.
* **Fail-closed transport policy.** ``actuation_enabled`` defaults to ``False``
  and non-loopback production endpoints are rejected unless an in-process mock
  transport was injected at construction time. Retries use exponential backoff
  ``base_backoff_s * 2 ** (attempts - 1)`` and never lose the attempt counter.

``PROTOCOL_VALIDATION_TIER`` states the honesty boundary: the outbox semantics
are verified against an in-process transport, while the site MES/WMS endpoint,
its TLS material and its acknowledgement contract remain unverified pending site
commissioning.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from ipaddress import ip_address
import hashlib
import json
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Any
from urllib.parse import urlsplit

#: Honesty boundary: protocol verified in loopback, site endpoint still unverified.
PROTOCOL_VALIDATION_TIER = 'PROTOCOL_VERIFIED_PENDING_SITE_PLC'

STATUS_PENDING = 'PENDING'
STATUS_RETRY = 'RETRY'
STATUS_DELIVERED = 'DELIVERED'
STATUSES = (STATUS_PENDING, STATUS_RETRY, STATUS_DELIVERED)
OUTSTANDING_STATUSES = (STATUS_PENDING, STATUS_RETRY)
ALLOWED_METHODS = frozenset({'POST', 'PUT', 'PATCH'})
ALLOWED_SCHEMES = frozenset({'http', 'https'})
LOOPBACK_HOSTNAMES = frozenset({'localhost', 'localhost.localdomain', 'ip6-localhost'})

#: Durable table. Column order is part of the audit contract; do not reorder.
OUTBOX_COLUMNS = (
    'idempotency_key',
    'message_id',
    'endpoint',
    'method',
    'payload_json',
    'payload_sha256',
    'status',
    'attempts',
    'next_retry_s',
    'last_error',
    'created_s',
    'updated_s',
)
_CREATE_TABLE = '''
CREATE TABLE IF NOT EXISTS outbox (
    idempotency_key TEXT PRIMARY KEY,
    message_id TEXT UNIQUE,
    endpoint TEXT,
    method TEXT,
    payload_json TEXT,
    payload_sha256 TEXT,
    status TEXT,
    attempts INT,
    next_retry_s INT,
    last_error TEXT,
    created_s INT,
    updated_s INT
)'''
_CREATE_DUE_INDEX = (
    'CREATE INDEX IF NOT EXISTS outbox_due ON outbox(status, next_retry_s)'
)


class EndpointPolicyError(ValueError):
    """Raised when an endpoint violates the loopback-only actuation guard."""


class PayloadConflict(ValueError):
    """Raised when an idempotency key is reused with a different payload."""


class MessageIdConflict(ValueError):
    """Raised when a message id is reused by a different idempotency key."""


def canonical_json(value: Any) -> str:
    """Canonical JSON text: sorted keys, no whitespace, no NaN/Infinity."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':'))


def payload_digest(payload: Mapping[str, Any]) -> str:
    """Stable sha256 of a REST body, independent of dict insertion order."""
    return hashlib.sha256(canonical_json(dict(payload)).encode('utf-8')).hexdigest()


def is_loopback_host(host: str) -> bool:
    """True for ``localhost`` and any loopback IP literal."""
    candidate = host.strip().strip('[]').lower()
    if not candidate:
        return False
    if candidate in LOOPBACK_HOSTNAMES or candidate.endswith('.localhost'):
        return True
    try:
        return ip_address(candidate).is_loopback
    except ValueError:
        return False


def is_loopback_url(endpoint: str) -> bool:
    """True when ``endpoint`` is an http(s) URL whose host is loopback."""
    if not isinstance(endpoint, str) or not endpoint:
        return False
    try:
        parts = urlsplit(endpoint)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ALLOWED_SCHEMES or not host:
        return False
    if port is not None and port <= 0:
        return False
    return is_loopback_host(host)


def _check_now(now_s: Any) -> int:
    if type(now_s) is not int:
        raise ValueError('now_s must be an integer second')
    if now_s < 0:
        raise ValueError('now_s must be a non-negative integer second')
    return now_s


def _check_key(value: Any, label: str, *, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be a non-empty string')
    if len(value) > limit:
        raise ValueError(f'{label} must be at most {limit} characters')
    if any(char.isspace() or not char.isprintable() for char in value):
        raise ValueError(f'{label} must not contain whitespace or control characters')
    return value


@dataclass(frozen=True)
class OutboxRequest:
    """The in-process request handed to a flush transport callable."""

    idempotency_key: str
    message_id: str
    endpoint: str
    method: str
    payload: dict[str, Any]
    payload_sha256: str
    attempts: int

    def as_record(self) -> dict[str, Any]:
        """Return a JSON-safe view of the request (used in audit output)."""
        return {
            'idempotency_key': self.idempotency_key,
            'message_id': self.message_id,
            'endpoint': self.endpoint,
            'method': self.method,
            'payload': deepcopy(self.payload),
            'payload_sha256': self.payload_sha256,
            'attempts': self.attempts,
        }


@dataclass(frozen=True)
class OutboxResponse:
    """Explicit transport acknowledgement; mappings and status codes also work."""

    ok: bool
    status_code: int | None = None
    detail: str = ''


#: Transport contract: receives one :class:`OutboxRequest`, returns any of
#: ``None`` (acknowledged), ``True``/``False``, an HTTP status code, an
#: :class:`OutboxResponse`, or a mapping with ``ok``/``status``/``error``.
Transport = Callable[[OutboxRequest], Any]

_ACK_WORDS = frozenset({'ACK', 'ACKED', 'OK', 'DELIVERED', 'ACCEPTED', '2XX'})


def _classify_response(raw: Any) -> tuple[bool, int | None, str]:
    """Normalize a transport return value into ``(delivered, status, detail)``."""
    if raw is None:
        return True, 200, 'transport acknowledged with no explicit response'
    if isinstance(raw, OutboxResponse):
        return bool(raw.ok), raw.status_code, raw.detail
    if raw is True:
        return True, 200, 'transport returned True'
    if raw is False:
        return False, None, 'transport returned False'
    if type(raw) is int:
        return 200 <= raw < 300, raw, f'http status {raw}'
    if isinstance(raw, str):
        if raw.strip().upper() in _ACK_WORDS:
            return True, 200, f'transport returned {raw!r}'
        return False, None, f'transport returned {raw!r}'
    if isinstance(raw, Mapping):
        status = raw.get('status')
        if status is None:
            status = raw.get('status_code')
        if 'ok' in raw:
            delivered = bool(raw['ok'])
        elif type(status) is int:
            delivered = 200 <= status < 300
        elif isinstance(status, str):
            delivered = status.strip().upper() in _ACK_WORDS
        else:
            delivered = False
        detail = str(raw.get('error') or raw.get('detail') or raw.get('reason') or '')
        return delivered, status if type(status) is int else None, detail
    return False, None, f'unrecognized transport response {type(raw).__name__}'


def reconcile_counts(rows: Iterator[Mapping[str, Any]]) -> dict[str, int]:
    """Count outbox rows per status, keeping unknown statuses visible."""
    counts: dict[str, int] = {status: 0 for status in STATUSES}
    for row in rows:
        status = row['status']
        counts[status] = counts.get(status, 0) + 1
    return counts


class IdempotentRestOutbox:
    """SQLite WAL-backed durable outbox for MES/WMS REST deliveries."""

    def __init__(self, path: str | Path, *, actuation_enabled: bool = False,
                 in_process_transport: Transport | None = None,
                 base_backoff_s: int = 10) -> None:
        if not isinstance(path, (str, Path)):
            raise ValueError('path must be a filesystem path or ":memory:"')
        if not isinstance(actuation_enabled, bool):
            raise ValueError('actuation_enabled must be a boolean')
        if in_process_transport is not None and not callable(in_process_transport):
            raise ValueError(
                'in_process_transport must be a callable, got '
                f'{type(in_process_transport).__name__}'
            )
        if type(base_backoff_s) is not int or base_backoff_s <= 0:
            raise ValueError('base_backoff_s must be a positive integer second')
        text = str(path)
        self._path = text
        self._memory = text == ':memory:'
        if not self._memory:
            target = Path(text).expanduser()
            if target.parent and not target.parent.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
            self._path = str(target)
        self._actuation_enabled = actuation_enabled
        self._in_process_transport = in_process_transport
        self._base_backoff_s = base_backoff_s
        self._lock = RLock()
        self._closed = False
        self._db = self._connect()

    # -- lifecycle ---------------------------------------------------------

    def _require_open(self) -> None:
        """Raise when the durable handle has already been closed."""
        if self._closed:
            raise RuntimeError(f'outbox {self._path!r} is closed')

    def _connect(self) -> sqlite3.Connection:
        """Open the durable handle and prove WAL + FULL sync are in force."""
        db = sqlite3.connect(self._path, isolation_level=None, timeout=30.0,
                             check_same_thread=False)
        db.row_factory = sqlite3.Row
        try:
            mode = str(db.execute('PRAGMA journal_mode=WAL').fetchone()[0]).lower()
            if mode != 'wal' and not (self._memory and mode == 'memory'):
                raise RuntimeError(
                    f'outbox requires SQLite WAL mode, got {mode!r} for {self._path!r}'
                )
            db.execute('PRAGMA synchronous=FULL')
            db.execute('PRAGMA busy_timeout=30000')
            db.execute(_CREATE_TABLE)
            db.execute(_CREATE_DUE_INDEX)
        except BaseException:
            db.close()
            raise
        return db

    def close(self) -> None:
        """Close the SQLite handle; all durable state stays in the WAL file."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._db.close()

    def __enter__(self) -> 'IdempotentRestOutbox':
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def __len__(self) -> int:
        return self.count()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Run one immediate transaction on the shared durable handle."""
        self._require_open()
        with self._lock:
            try:
                self._db.execute('BEGIN IMMEDIATE')
                yield self._db
                self._db.execute('COMMIT')
            except BaseException:
                try:
                    self._db.execute('ROLLBACK')
                except sqlite3.Error:  # pragma: no cover - dead handle rollback
                    pass
                raise

    # -- properties --------------------------------------------------------

    @property
    def path(self) -> str:
        """Filesystem location of the durable outbox."""
        return self._path

    @property
    def actuation_enabled(self) -> bool:
        """Whether live (non-loopback) endpoints were explicitly granted."""
        return self._actuation_enabled

    @property
    def base_backoff_s(self) -> int:
        """Base delay of the exponential retry ladder, in seconds."""
        return self._base_backoff_s

    @property
    def journal_mode(self) -> str:
        """SQLite journal mode actually in force on this handle."""
        with self._lock:
            return str(self._db.execute('PRAGMA journal_mode').fetchone()[0]).lower()

    @property
    def synchronous_mode(self) -> int:
        """SQLite ``synchronous`` level actually in force (``2`` is FULL)."""
        with self._lock:
            return int(self._db.execute('PRAGMA synchronous').fetchone()[0])

    def backoff_s(self, attempts: int) -> int:
        """Retry delay after ``attempts`` failures: ``base * 2 ** (attempts - 1)``."""
        if type(attempts) is not int or attempts < 1:
            raise ValueError('attempts must be a positive integer')
        return self._base_backoff_s * 2 ** (attempts - 1)

    # -- endpoint policy ---------------------------------------------------

    def validate_endpoint(self, endpoint: str) -> str:
        """Validate the endpoint against the loopback-only actuation guard."""
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise EndpointPolicyError('endpoint must be a non-empty string')
        if endpoint != endpoint.strip():
            raise EndpointPolicyError('endpoint must not be padded with whitespace')
        if any(char.isspace() or not char.isprintable() for char in endpoint):
            raise EndpointPolicyError(
                'endpoint must not contain whitespace or control characters'
            )
        if '\\' in endpoint:
            raise EndpointPolicyError('endpoint must not contain backslashes')
        try:
            parts = urlsplit(endpoint)
            host = parts.hostname
            port = parts.port
        except ValueError as exc:
            raise EndpointPolicyError(f'endpoint is not a parsable URL: {exc}') from exc
        if parts.scheme not in ALLOWED_SCHEMES:
            raise EndpointPolicyError(
                f'endpoint scheme must be one of {sorted(ALLOWED_SCHEMES)}, '
                f'got {parts.scheme!r}'
            )
        if not host:
            raise EndpointPolicyError('endpoint must name a host')
        if port is not None and not 0 < port < 65536:
            raise EndpointPolicyError(f'endpoint port {port!r} is out of range')
        if '@' in parts.netloc:
            raise EndpointPolicyError('endpoint must not embed credentials')
        if (not is_loopback_host(host) and not self._actuation_enabled
                and self._in_process_transport is None):
            raise EndpointPolicyError(
                f'endpoint host {host!r} is not loopback; refusing to queue a '
                'remote production URL while actuation_enabled=False and no '
                'in-process transport was injected'
            )
        return endpoint

    # -- enqueue -----------------------------------------------------------

    def enqueue(self, idempotency_key: str, message_id: str, endpoint: str,
                payload: Mapping[str, Any], *, now_s: int,
                method: str = 'POST') -> dict[str, Any]:
        """Durably enqueue one REST message, or replay its recorded outcome."""
        key = _check_key(idempotency_key, 'idempotency_key')
        mid = _check_key(message_id, 'message_id')
        now = _check_now(now_s)
        if not isinstance(method, str) or method.upper() not in ALLOWED_METHODS:
            raise ValueError(
                f'method must be one of {sorted(ALLOWED_METHODS)}, got {method!r}'
            )
        verb = method.upper()
        target = self.validate_endpoint(endpoint)
        if not isinstance(payload, Mapping):
            raise ValueError(
                f'payload must be a JSON object (mapping), got {type(payload).__name__}'
            )
        try:
            body = canonical_json(dict(payload))
        except (TypeError, ValueError) as exc:
            raise ValueError(f'payload is not canonical JSON: {exc}') from exc
        digest = hashlib.sha256(body.encode('utf-8')).hexdigest()
        with self._transaction() as db:
            existing = db.execute(
                'SELECT * FROM outbox WHERE idempotency_key=?', (key,)
            ).fetchone()
            if existing is not None:
                if existing['payload_sha256'] != digest:
                    raise PayloadConflict(
                        f'idempotency_key {key!r} was already queued with payload '
                        f'sha256 {existing["payload_sha256"]}; a different body '
                        'under the same key is rejected instead of overwriting'
                    )
                return self._record_from_row(
                    existing, duplicate=True,
                    message_id_matches=existing['message_id'] == mid,
                    endpoint_matches=existing['endpoint'] == target,
                )
            clash = db.execute(
                'SELECT idempotency_key FROM outbox WHERE message_id=?', (mid,)
            ).fetchone()
            if clash is not None:
                raise MessageIdConflict(
                    f'message_id {mid!r} is already bound to idempotency_key '
                    f'{clash["idempotency_key"]!r}'
                )
            db.execute(
                'INSERT INTO outbox (idempotency_key, message_id, endpoint, method, '
                'payload_json, payload_sha256, status, attempts, next_retry_s, '
                'last_error, created_s, updated_s) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (key, mid, target, verb, body, digest, STATUS_PENDING, 0, now,
                 '', now, now),
            )
            stored = db.execute(
                'SELECT * FROM outbox WHERE idempotency_key=?', (key,)
            ).fetchone()
        return self._record_from_row(stored, duplicate=False,
                                     message_id_matches=True,
                                     endpoint_matches=True)

    # -- flush -------------------------------------------------------------

    def due_rows(self, *, now_s: int) -> tuple[dict[str, Any], ...]:
        """Rows that are outstanding and whose retry window has elapsed."""
        now = _check_now(now_s)
        self._require_open()
        with self._lock:
            rows = self._db.execute(
                'SELECT * FROM outbox WHERE status IN (?, ?) AND next_retry_s <= ? '
                'ORDER BY created_s, rowid',
                (*OUTSTANDING_STATUSES, now),
            ).fetchall()
        return tuple(self._record_from_row(row, duplicate=False,
                                           message_id_matches=True,
                                           endpoint_matches=True)
                     for row in rows)

    def flush(self, *, now_s: int,
              transport: Transport | None = None) -> dict[str, Any]:
        """Attempt every due row once, marking delivery or scheduling a retry."""
        now = _check_now(now_s)
        sender = transport if transport is not None else self._in_process_transport
        if sender is None:
            raise ValueError(
                'flush requires a transport callable (an in-process mock is the '
                'supported offline mode)'
            )
        if not callable(sender):
            raise ValueError(f'transport must be callable, got {type(sender).__name__}')
        results = [self._attempt(row, now_s=now, sender=sender)
                   for row in self.due_rows(now_s=now)]
        delivered = sum(1 for result in results if result['status'] == STATUS_DELIVERED)
        return {
            'now_s': now,
            'attempted': len(results),
            'delivered': delivered,
            'retried': len(results) - delivered,
            'results': tuple(results),
            'validation_tier': PROTOCOL_VALIDATION_TIER,
        }

    def _attempt(self, row: Mapping[str, Any], *, now_s: int,
                 sender: Transport) -> dict[str, Any]:
        """Deliver one row once and persist the resulting terminal/retry state."""
        endpoint = self.validate_endpoint(row['endpoint'])
        payload = json.loads(row['payload_json'])
        attempts = int(row['attempts']) + 1
        request = OutboxRequest(
            idempotency_key=row['idempotency_key'],
            message_id=row['message_id'],
            endpoint=endpoint,
            method=row['method'],
            payload=payload,
            payload_sha256=row['payload_sha256'],
            attempts=attempts,
        )
        try:
            delivered, status_code, detail = _classify_response(sender(request))
        except Exception as exc:  # a transport crash is a transient failure
            delivered, status_code, detail = False, None, f'{type(exc).__name__}: {exc}'
        next_retry_s = now_s if delivered else now_s + self.backoff_s(attempts)
        status = STATUS_DELIVERED if delivered else STATUS_RETRY
        with self._transaction() as db:
            db.execute(
                'UPDATE outbox SET status=?, attempts=?, next_retry_s=?, '
                'last_error=?, updated_s=? WHERE idempotency_key=? '
                'AND status IN (?, ?)',
                (status, attempts, next_retry_s, detail, now_s,
                 row['idempotency_key'], *OUTSTANDING_STATUSES),
            )
        return {
            'idempotency_key': row['idempotency_key'],
            'message_id': row['message_id'],
            'endpoint': row['endpoint'],
            'status': status,
            'attempts': attempts,
            'next_retry_s': next_retry_s,
            'status_code': status_code,
            'last_error': detail,
            'payload_sha256': row['payload_sha256'],
        }

    # -- reporting ---------------------------------------------------------

    @staticmethod
    def _record_from_row(row: Mapping[str, Any], *, duplicate: bool,
                         message_id_matches: bool,
                         endpoint_matches: bool) -> dict[str, Any]:
        """Materialize one durable row as a JSON-safe audit record."""
        return {
            'idempotency_key': row['idempotency_key'],
            'message_id': row['message_id'],
            'endpoint': row['endpoint'],
            'method': row['method'],
            'payload_json': row['payload_json'],
            'payload_sha256': row['payload_sha256'],
            'status': row['status'],
            'attempts': int(row['attempts']),
            'next_retry_s': int(row['next_retry_s']),
            'last_error': row['last_error'],
            'created_s': int(row['created_s']),
            'updated_s': int(row['updated_s']),
            'duplicate': duplicate,
            'inserted': not duplicate,
            'message_id_matches': message_id_matches,
            'endpoint_matches': endpoint_matches,
        }

    def records(self) -> tuple[dict[str, Any], ...]:
        """All outbox rows ordered by creation, for audit and reconciliation."""
        self._require_open()
        with self._lock:
            rows = self._db.execute(
                'SELECT * FROM outbox ORDER BY created_s, rowid'
            ).fetchall()
        return tuple(self._record_from_row(row, duplicate=False,
                                           message_id_matches=True,
                                           endpoint_matches=True)
                     for row in rows)

    def get(self, idempotency_key: str) -> dict[str, Any]:
        """Fetch one stored row by idempotency key."""
        key = _check_key(idempotency_key, 'idempotency_key')
        self._require_open()
        with self._lock:
            row = self._db.execute(
                'SELECT * FROM outbox WHERE idempotency_key=?', (key,)
            ).fetchone()
        if row is None:
            raise KeyError(key)
        return self._record_from_row(row, duplicate=False,
                                     message_id_matches=True,
                                     endpoint_matches=True)

    def count(self) -> int:
        """Total number of rows in the outbox."""
        self._require_open()
        with self._lock:
            return int(self._db.execute('SELECT COUNT(*) FROM outbox').fetchone()[0])

    def reconcile_summary(self) -> dict[str, Any]:
        """Crash-restart reconciliation view, computed from the durable table."""
        self._require_open()
        with self._lock:
            rows = self._db.execute(
                'SELECT * FROM outbox ORDER BY created_s, rowid'
            ).fetchall()
            journal_mode = str(
                self._db.execute('PRAGMA journal_mode').fetchone()[0]
            ).lower()
            synchronous = int(self._db.execute('PRAGMA synchronous').fetchone()[0])
        counts = reconcile_counts(iter(rows))
        outstanding = sum(counts.get(status, 0) for status in OUTSTANDING_STATUSES)
        delivered = counts.get(STATUS_DELIVERED, 0)
        oldest: int | None = None
        earliest_retry: int | None = None
        for row in rows:
            if row['status'] in OUTSTANDING_STATUSES:
                if oldest is None or row['created_s'] < oldest:
                    oldest = int(row['created_s'])
                if earliest_retry is None or row['next_retry_s'] < earliest_retry:
                    earliest_retry = int(row['next_retry_s'])
        max_attempts = max((int(row['attempts']) for row in rows), default=0)
        last_error = next((row['last_error'] for row in reversed(rows)
                           if row['last_error']), '')
        return {
            'path': self._path,
            'journal_mode': journal_mode,
            'synchronous': synchronous,
            'total': len(rows),
            'counts': counts,
            'outstanding': outstanding,
            'delivered': delivered,
            'delivered_fraction': (delivered / len(rows)) if rows else 0.0,
            'oldest_outstanding_s': oldest,
            'earliest_retry_due_s': earliest_retry,
            'max_attempts': max_attempts,
            'last_error': last_error,
            'base_backoff_s': self._base_backoff_s,
            'actuation_enabled': self._actuation_enabled,
            'endpoint_policy': ('any http(s) endpoint' if self._actuation_enabled
                                else 'loopback-only'),
            'validation_tier': PROTOCOL_VALIDATION_TIER,
        }


__all__ = (
    'ALLOWED_METHODS',
    'ALLOWED_SCHEMES',
    'LOOPBACK_HOSTNAMES',
    'OUTBOX_COLUMNS',
    'OUTSTANDING_STATUSES',
    'PROTOCOL_VALIDATION_TIER',
    'STATUSES',
    'STATUS_DELIVERED',
    'STATUS_PENDING',
    'STATUS_RETRY',
    'EndpointPolicyError',
    'IdempotentRestOutbox',
    'MessageIdConflict',
    'OutboxRequest',
    'OutboxResponse',
    'PayloadConflict',
    'Transport',
    'canonical_json',
    'is_loopback_host',
    'is_loopback_url',
    'payload_digest',
    'reconcile_counts',
)
