"""In-memory MES work orders and ASRS inventory for a runtime session."""

from collections.abc import Mapping
from copy import deepcopy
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


@dataclass(frozen=True)
class MesWmsSnapshot:
    """Detached checkpoint of work orders, inventory, and transaction history."""

    workorders: dict[str, dict[str, Any]]
    inventory: dict[str, int | float]
    transactions: list[dict[str, Any]]
    kitting_mode: str
    subline_summary: Any


class MesWmsStore:
    """Track session work orders and apply stock movements to ASRS balances."""

    SUPPORTED_TX_TYPES = SUPPORTED_TX_TYPES

    def __init__(self, scenario=None, *, runtime_bundle=None) -> None:
        if runtime_bundle is None:
            runtime_bundle = _field(scenario, "runtime_bundle", scenario)
        items = _field(_field(runtime_bundle, "G5"), "items")
        skus = (
            row if isinstance(row, str) else _field(row, "sku") or _field(row, "id")
            for row in items or ()
        )
        catalog = {sku for sku in skus if isinstance(sku, str) and sku}
        self._inventory = {sku: _opening_qty(sku) for sku in sorted(catalog or _DEFAULT_SKUS)}
        self._workorders: dict[str, dict[str, Any]] = {}
        self._transactions: list[dict[str, Any]] = []
        self._kitting_mode = _value_text(_field(scenario, "kitting_mode") or "SERIAL_MATCHED")
        self._subline_summary: Any = None
        self._lock = RLock()

    def snapshot(self) -> MesWmsSnapshot:
        with self._lock:
            return deepcopy(MesWmsSnapshot(
                self._workorders, self._inventory, self._transactions,
                self._kitting_mode, self._subline_summary,
            ))

    def restore(self, snap: MesWmsSnapshot) -> None:
        checkpoint = deepcopy(snap)
        with self._lock:
            self._workorders = checkpoint.workorders
            self._inventory = checkpoint.inventory
            self._transactions = checkpoint.transactions
            self._kitting_mode = checkpoint.kitting_mode
            self._subline_summary = checkpoint.subline_summary

    def list_workorders(self) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy(list(self._workorders.values()))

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
                after = before - min(qty, before)
            else:
                after = before + qty
            if isinstance(after, float) and not isfinite(after):
                raise ValueError(f"Stock balance for {sku!r} must be finite")

            transaction = dict(
                tx_id=f"TX-{len(self._transactions) + 1:06d}",
                tx_type=tx_type,
                sku=sku,
                qty=qty,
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

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            workorders = self.list_workorders()
            inventory = self.list_inventory()
            transactions = self.list_transactions()
            return {
                "workorders": workorders,
                "inventory": inventory,
                "transactions": transactions,
                "summary": {
                    "workorder_count": len(workorders),
                    "expedited_workorder_count": sum(row["expedited"] for row in workorders),
                    "sku_count": len(inventory),
                    "transaction_count": len(transactions),
                    "subline_summary": deepcopy(self._subline_summary),
                },
            }
