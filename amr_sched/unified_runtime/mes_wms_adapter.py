"""In-memory MES work orders and ASRS inventory for a runtime session."""

from collections.abc import Mapping
from copy import deepcopy
from functools import wraps
from dataclasses import dataclass
from math import isfinite
from threading import RLock
from typing import Any

from .subline_tracker import SUBLINES

SUPPORTED_TX_TYPES = ("PICK", "CONSUME", "EMPTY_FIXTURE_RETURN", "PUTAWAY", "REPLENISH")
_STOCK_OUT_TYPES = {"PICK", "CONSUME"}
_CONSUMABLES = ("bearing", "seal", "brake_shoe")
_FIXTURES = (
    "bogie_cradle",
    "wheelset_saddle",
    "coupler_dual_cradle",
    "brake_valve_tray",
    "consumable_pallet",
    "valve_pallet",
)
_DEFAULT_SKUS = (
    *_CONSUMABLES,
    *_FIXTURES,
    "bogie",
    "bogie_residual_core",
    "bogie_serviced_core",
    "coupler_draft_gear",
    "wagon_as_received",
    "wagon_assembled",
    "wagon_body",
    "wagon_identified",
    "wagon_overhauled",
    "wheelset",
    "worn_bearing",
    "worn_brake_shoe",
    "worn_seal",
)


def _field(row: Any, name: str, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        return row.get(name, default)
    return getattr(row, name, default)


def _value_text(value: Any) -> str:
    return str(getattr(value, "value", value))


def _opening_qty(sku: str) -> int:
    if sku in _CONSUMABLES:
        return 64
    if sku in _FIXTURES:
        return 12
    if sku.startswith(("worn_", "wagon_")):
        return 0
    return 8


def _default_safety_stock(sku: str) -> int:
    if sku in _CONSUMABLES:
        return 16
    if sku in _FIXTURES:
        return 4
    return 0


def _default_reorder_qty(sku: str) -> int:
    if sku in _CONSUMABLES:
        return 48
    if sku in _FIXTURES:
        return 12
    return 8


def idempotent_message(method):
    """Remember successful outcomes with a payload binding, under the store lock."""
    from inspect import signature
    bind = signature(method).bind

    @wraps(method)
    def apply(self, *args, **kwargs):
        mid = kwargs.get('message_id')
        if mid is None:
            return method(self, *args, **kwargs)
        if not isinstance(mid, str) or not mid.strip() or len(mid) > 200:
            raise ValueError('message_id must be a nonempty string of at most 200 characters')
        key = method.__name__, mid
        params = bind(self, *args, **kwargs)
        params.apply_defaults()
        payload = {k: v for k, v in params.arguments.items() if k not in {'self', 'time_s', 'message_id'}}
        with self._lock:
            if key in self._message_acks:
                prior, outcome = self._message_acks[key]
                if payload != prior:
                    raise ValueError('message_id reused with a different payload')
                if isinstance(outcome, dict):
                    return dict(deepcopy(outcome), idempotent_replay=True)
                # Internal replenishment returns newly released holds, not old work to reapply.
                return []
            result = method(self, *args, **kwargs)
            if isinstance(result, dict):
                result = dict(result, message_id=mid, idempotent_replay=False)
            self._message_acks[key] = deepcopy((payload, result))
            return result
    return apply


@dataclass(frozen=True)
class MesWmsSnapshot:
    """Detached checkpoint of work orders, inventory, and transaction history."""

    workorders: dict[str, dict[str, Any]]
    inventory: dict[str, int | float]
    transactions: list[dict[str, Any]]
    kitting_mode: str
    subline_summary: Any
    opening_inventory: dict[str, int | float] | None = None
    stockout_holds: dict[str, dict[str, Any]] | None = None
    replenishment_requests: list[dict[str, Any]] | None = None
    inflight_replenishments: dict[str, str] | None = None
    replenishment_completed_count: int = 0
    message_acks: dict | None = None


class MesWmsStore:
    """Track session work orders and apply stock movements to ASRS balances."""

    SUPPORTED_TX_TYPES = SUPPORTED_TX_TYPES

    def __init__(
        self,
        scenario=None,
        *,
        runtime_bundle=None,
        initial_inventory: Mapping[str, int | float] | None = None,
        safety_stock: Mapping[str, int | float] | None = None,
        reorder_qty: Mapping[str, int | float] | None = None,
    ) -> None:
        if runtime_bundle is None:
            runtime_bundle = _field(scenario, "runtime_bundle", scenario)
        items = _field(_field(runtime_bundle, "G5"), "items")
        skus = (
            row if isinstance(row, str) else _field(row, "sku") or _field(row, "id")
            for row in items or ()
        )
        catalog = {sku for sku in skus if isinstance(sku, str) and sku}
        self._inventory = {sku: _opening_qty(sku) for sku in sorted(catalog or _DEFAULT_SKUS)}
        for sku, qty in (initial_inventory or {}).items():
            self._inventory[str(sku)] = max(0, int(qty))
        self._opening_inventory = dict(self._inventory)
        self._safety_stock = {sku: _default_safety_stock(sku) for sku in self._inventory}
        for sku, qty in (safety_stock or {}).items():
            self._safety_stock[str(sku)] = max(0, int(qty))
        self._reorder_qty = {sku: _default_reorder_qty(sku) for sku in self._inventory}
        for sku, qty in (reorder_qty or {}).items():
            self._reorder_qty[str(sku)] = max(1, int(qty))
        self._workorders: dict[str, dict[str, Any]] = {}
        self._transactions: list[dict[str, Any]] = []
        self._stockout_holds: dict[str, dict[str, Any]] = {}
        self._replenishment_requests: list[dict[str, Any]] = []
        self._inflight_replenishments: dict[str, str] = {}
        self._replenishment_completed_count = 0
        self._kitting_mode = _value_text(_field(scenario, "kitting_mode") or "SERIAL_MATCHED")
        self._subline_summary: Any = None
        self._lock = RLock()
        self._message_acks = {}

    def snapshot(self) -> MesWmsSnapshot:
        with self._lock:
            return deepcopy(MesWmsSnapshot(
                self._workorders, self._inventory, self._transactions,
                self._kitting_mode, self._subline_summary,
                self._opening_inventory, self._stockout_holds,
                self._replenishment_requests, self._inflight_replenishments,
                self._replenishment_completed_count, self._message_acks,
            ))

    def restore(self, snap: MesWmsSnapshot) -> None:
        checkpoint = deepcopy(snap)
        with self._lock:
            self._workorders = checkpoint.workorders
            self._inventory = checkpoint.inventory
            self._transactions = checkpoint.transactions
            self._kitting_mode = checkpoint.kitting_mode
            self._subline_summary = checkpoint.subline_summary
            if checkpoint.opening_inventory is not None:
                self._opening_inventory = checkpoint.opening_inventory
            if checkpoint.stockout_holds is not None:
                self._stockout_holds = checkpoint.stockout_holds
            if checkpoint.replenishment_requests is not None:
                self._replenishment_requests = checkpoint.replenishment_requests
            if checkpoint.inflight_replenishments is not None:
                self._inflight_replenishments = checkpoint.inflight_replenishments
            self._replenishment_completed_count = checkpoint.replenishment_completed_count
            self._message_acks = checkpoint.message_acks or {}

    def has_message(self, operation: str, message_id: str) -> bool:
        with self._lock:
            return (operation, message_id) in self._message_acks

    def list_workorders(self) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy(list(self._workorders.values()))

    def mark_workorder_completed(self, wagon_id: str, time_s: float) -> None:
        """Mark all workorders matching wagon_id completed in O(1)/without deepcopy."""
        now = float(time_s)
        wkey = str(wagon_id)
        with self._lock:
            candidate = None
            if wkey.isdigit():
                wo_id = f"WO-{int(wkey):04d}"
                row = self._workorders.get(wo_id)
                if row is not None and row.get("wagon_id") == wkey:
                    row["status"] = "completed"
                    row["completed_time_s"] = now
                    row["updated_time_s"] = now
                    return
            for row in self._workorders.values():
                if row.get("wagon_id") == wkey:
                    row["status"] = "completed"
                    row["completed_time_s"] = now
                    row["updated_time_s"] = now
                    candidate = row
            return None if candidate is None else None

    @idempotent_message
    def create_or_expedite_workorder(
        self,
        workorder_id=None,
        *,
        wagon_id=None,
        job_id=None,
        priority="expedited",
        kitting_mode=None,
        sublines=None,
        time_s=0.0,
        notes="",
        expedite=True,
        message_id: str | None = None,
    ) -> dict[str, Any]:
        workorder_id = str(workorder_id) if workorder_id is not None else None
        wagon_id = str(wagon_id) if wagon_id is not None else None
        job_id = str(job_id) if job_id is not None else None
        now = float(time_s)
        with self._lock:
            if workorder_id is None:
                workorder_id = self._find_workorder(wagon_id, job_id)
            if workorder_id is None:
                index = len(self._workorders) + 1
                workorder_id = f"WO-{index:04d}"
                while workorder_id in self._workorders:
                    index += 1
                    workorder_id = f"WO-{index:04d}"

            current = self._workorders.get(workorder_id)
            workorder = dict(current or {})
            workorder.setdefault("created_time_s", now)
            workorder.setdefault("status", "queued")
            workorder.setdefault("sublines", list(SUBLINES))
            workorder.setdefault("kitting_mode", self._kitting_mode)
            workorder.setdefault("notes", "")
            workorder.update(
                workorder_id=workorder_id,
                wagon_id=wagon_id if wagon_id is not None else workorder.get("wagon_id"),
                job_id=job_id if job_id is not None else workorder.get("job_id"),
                updated_time_s=now,
                expedited=bool(expedite or workorder.get("expedited")),
            )
            if current is None or expedite:
                workorder["priority"] = priority
            if kitting_mode is not None:
                workorder["kitting_mode"] = _value_text(kitting_mode)
            if sublines is not None:
                workorder["sublines"] = [sublines] if isinstance(sublines, str) else list(sublines)
            if notes:
                workorder["notes"] = notes
            self._workorders[workorder_id] = deepcopy(workorder)
            return workorder

    def _find_workorder(self, wagon_id: str | None, job_id: str | None) -> str | None:
        wagon_match = None
        for workorder_id, workorder in self._workorders.items():
            current_job = workorder["job_id"]
            if job_id is not None and job_id == current_job:
                return workorder_id
            if wagon_match is None and wagon_id is not None and wagon_id == workorder["wagon_id"]:
                if job_id is None or current_job is None:
                    wagon_match = workorder_id
        return wagon_match

    def sync_from_session(
        self,
        wagons_or_jobs,
        *,
        time_s=0.0,
        kitting_mode="SERIAL_MATCHED",
        subline_summary=None,
    ) -> None:
        """Upsert session rows and retain existing work-order priorities."""
        if isinstance(wagons_or_jobs, Mapping) and not (
            {"workorder_id", "wagon_id", "job_id", "id"} & wagons_or_jobs.keys()
        ):
            rows = wagons_or_jobs.items()
        else:
            if isinstance(wagons_or_jobs, (Mapping, str)):
                wagons_or_jobs = (wagons_or_jobs,)
            rows = ((None, row) for row in wagons_or_jobs or ())

        now = float(time_s)
        mode = _value_text(kitting_mode)
        summary = deepcopy(subline_summary)
        with self._lock:
            self._kitting_mode = mode
            for key, row in rows:
                workorder_id = _field(row, "workorder_id")
                wagon_id = _field(row, "wagon_id")
                job_id = _field(row, "job_id")
                source_id = row if isinstance(row, str) else _field(row, "id", key)
                if wagon_id is None and job_id is None:
                    wagon_id = source_id
                elif job_id is None and source_id != wagon_id:
                    job_id = source_id
                if workorder_id is None and wagon_id is None and job_id is None:
                    continue

                workorder = self.create_or_expedite_workorder(
                    workorder_id,
                    wagon_id=wagon_id,
                    job_id=job_id,
                    priority=_field(row, "priority") or "normal",
                    kitting_mode=_field(row, "kitting_mode"),
                    sublines=_field(row, "sublines"),
                    time_s=now,
                    expedite=False,
                )
                status = _field(row, "status") or _field(row, "state")
                if status is not None:
                    self._workorders[workorder["workorder_id"]]["status"] = _value_text(status)
            if summary is not None:
                self._subline_summary = summary

    def list_inventory(self) -> list[dict[str, Any]]:
        """Return on-hand ASRS balances in SKU order, including empty balances."""
        with self._lock:
            return [{"sku": sku, "qty": qty, "location": "ASRS"}
                    for sku, qty in sorted(self._inventory.items())]

    def list_transactions(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return the last `limit` movements in recording order."""
        with self._lock:
            if limit is None:
                return deepcopy(self._transactions)
            return deepcopy(self._transactions[-limit:]) if limit > 0 else []

    @idempotent_message
    def record_transaction(
        self,
        tx_type: str,
        sku: str,
        qty: int | float = 1,
        *,
        subline: str = "asrs_warehouse",
        workorder_id: str | None = None,
        location: str = "ASRS",
        time_s: float = 0.0,
        note: str = "",
        strict: bool = True,
        message_id: str | None = None,
    ) -> dict[str, Any]:
        """Apply a stock movement. Non-strict stock issues use the available quantity."""
        tx_type = tx_type.strip().upper()
        if tx_type not in self.SUPPORTED_TX_TYPES:
            raise ValueError(f"Unsupported transaction type: {tx_type!r}")
        sku = sku.strip()
        if not sku:
            raise ValueError("SKU must be nonempty")
        if isinstance(qty, bool) or not isinstance(qty, (int, float)) or qty <= 0:
            raise ValueError("Transaction quantity must be positive and finite")
        if isinstance(qty, float) and not isfinite(qty):
            raise ValueError("Transaction quantity must be positive and finite")
        now = float(time_s)
        with self._lock:
            if strict and sku not in self._inventory:
                raise ValueError(f"Unknown SKU: {sku!r}")
            before = self._inventory.get(sku, 0)
            if tx_type in _STOCK_OUT_TYPES:
                if strict and qty > before:
                    raise ValueError(f"Insufficient stock for {sku!r}: requested {qty}, available {before}")
                actual = min(qty, before)
                after = before - actual
            else:
                actual = qty
                after = before + actual
            if isinstance(after, float) and not isfinite(after):
                raise ValueError(f"Stock balance for {sku!r} must be finite")

            transaction = dict(
                tx_id=f"TX-{len(self._transactions) + 1:06d}",
                tx_type=tx_type,
                sku=sku,
                qty=qty,
                qty_requested=qty,
                qty_actual=actual,
                qty_before=before,
                qty_after=after,
                subline=subline,
                workorder_id=workorder_id,
                location=location,
                time_s=now,
                note=note,
            )
            self._transactions.append(transaction)
            self._inventory[sku] = after
            return transaction.copy()

    def reserve_or_hold(
        self,
        sku: str,
        qty: int | float = 1,
        *,
        subline: str,
        workorder_id: str | None = None,
        hold_key: str,
        time_s: float = 0.0,
        note: str = "",
    ) -> tuple[bool, dict[str, Any] | None]:
        """Consume stock strictly; on stockout record a causal hold and request replenishment."""
        with self._lock:
            before = self._inventory.get(sku, 0)
            req: dict[str, Any] | None = None
            if before >= qty:
                self.record_transaction(
                    "PICK", sku, qty, subline=subline, workorder_id=workorder_id,
                    time_s=time_s, note=note or f"Causal pick for {hold_key}", strict=True,
                )
                after = self._inventory.get(sku, 0)
                if after <= self._safety_stock.get(sku, 0) and sku not in self._inflight_replenishments:
                    req = self._queue_replenishment(sku, subline, time_s, reason="low_safety_stock")
                return True, req

            if hold_key not in self._stockout_holds:
                self._stockout_holds[hold_key] = {
                    "hold_key": hold_key,
                    "sku": sku,
                    "qty": qty,
                    "subline": subline,
                    "workorder_id": workorder_id,
                    "created_s": float(time_s),
                    "released_s": None,
                }
            if sku not in self._inflight_replenishments:
                req = self._queue_replenishment(sku, subline, time_s, reason="stockout")
            return False, req

    def _queue_replenishment(self, sku: str, subline: str, time_s: float, *, reason: str) -> dict[str, Any]:
        rep_id = f"REP-{len(self._replenishment_requests) + 1:04d}"
        req = {
            "replenish_id": rep_id,
            "sku": sku,
            "qty": self._reorder_qty.get(sku, _default_reorder_qty(sku)),
            "subline": subline,
            "requested_s": float(time_s),
            "completed_s": None,
            "reason": reason,
        }
        self._replenishment_requests.append(req)
        self._inflight_replenishments[sku] = rep_id
        return dict(req)

    @idempotent_message
    def complete_replenishment(
        self,
        replenish_id: str,
        sku: str,
        qty: int | float,
        *,
        time_s: float,
        subline: str = "asrs_warehouse",
        note: str = "ASRS auto-replenishment",
        message_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Apply REPLENISH stock-in and release eligible FIFO stockout holds strictly."""
        with self._lock:
            self.record_transaction(
                "REPLENISH", sku, qty, subline=subline, time_s=time_s, note=note, strict=True,
            )
            self._inflight_replenishments.pop(sku, None)
            self._replenishment_completed_count += 1
            for req in self._replenishment_requests:
                if req["replenish_id"] == replenish_id:
                    req["completed_s"] = float(time_s)
                    break

            released: list[dict[str, Any]] = []
            for hold in sorted(self._stockout_holds.values(), key=lambda h: (h["created_s"], h["hold_key"])):
                if hold["sku"] != sku or hold["released_s"] is not None:
                    continue
                if self._inventory.get(sku, 0) >= hold["qty"]:
                    self.record_transaction(
                        "PICK", sku, hold["qty"], subline=hold["subline"],
                        workorder_id=hold["workorder_id"], time_s=time_s,
                        note=f"Release hold {hold['hold_key']}", strict=True,
                    )
                    hold["released_s"] = float(time_s)
                    released.append(dict(hold))
            return released

    def inventory_conservation_audit(self) -> dict[str, Any]:
        """Verify strict per-SKU balance conservation and absence of fake zero-deduction issues."""
        with self._lock:
            in_actual: dict[str, float] = {sku: 0 for sku in self._inventory}
            out_actual: dict[str, float] = {sku: 0 for sku in self._inventory}
            shortfalls: list[dict[str, Any]] = []
            for tx in self._transactions:
                sku = tx["sku"]
                req = float(tx.get("qty_requested", tx["qty"]))
                act = float(tx.get("qty_actual", tx["qty"]))
                if tx["tx_type"] in _STOCK_OUT_TYPES:
                    out_actual[sku] = out_actual.get(sku, 0) + act
                    if abs(act - req) > 1e-9:
                        shortfalls.append({"tx_id": tx["tx_id"], "sku": sku, "requested": req, "actual": act})
                else:
                    in_actual[sku] = in_actual.get(sku, 0) + act
            violations: list[dict[str, Any]] = []
            for sku, bal in self._inventory.items():
                expected = self._opening_inventory.get(sku, 0) + in_actual.get(sku, 0) - out_actual.get(sku, 0)
                if bal < 0 or abs(bal - expected) > 1e-9:
                    violations.append({"sku": sku, "balance": bal, "expected": expected})
            return {
                "ok": (not violations and not shortfalls),
                "sku_checked": len(self._inventory),
                "balance_violations": violations,
                "unfulfilled_stockout_txs": shortfalls,
            }

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            workorders = self.list_workorders()
            inventory = self.list_inventory()
            transactions = self.list_transactions()
            conservation = self.inventory_conservation_audit()
            active_holds = sum(1 for h in self._stockout_holds.values() if h["released_s"] is None)
            return {
                "workorders": workorders,
                "inventory": inventory,
                "transactions": transactions,
                "summary": {
                    "workorder_count": len(workorders),
                    "expedited_workorder_count": sum(row["expedited"] for row in workorders),
                    "sku_count": len(inventory),
                    "transaction_count": len(transactions),
                    "stockout_hold_count": len(self._stockout_holds),
                    "active_stockout_holds": active_holds,
                    "replenishment_triggered_count": len(self._replenishment_requests),
                    "replenishment_completed_count": self._replenishment_completed_count,
                    "conservation_ok": conservation["ok"],
                    "inventory_conservation": conservation,
                    "subline_summary": deepcopy(self._subline_summary),
                },
            }
