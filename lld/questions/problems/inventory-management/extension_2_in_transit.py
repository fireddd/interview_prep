"""Extension 2 (Senior) — inter-warehouse transfers, with stock in transit owned by neither site.

What it adds
------------
`TransferDesk`, a coordinator layered over `StockLedger` that moves units from a source
warehouse to a destination warehouse in two steps:

    dispatch(sku, src, dst, qty)  -> units leave src's on_hand and enter an in-transit lot
    arrive(transfer_id)           -> units leave the lot and enter dst's on_hand

Between those two calls the units exist and are owned by the company, but they are not
sellable from either site. The desk models that gap explicitly as a `Transfer` in state
`IN_TRANSIT` rather than pretending the stock is still at the source (which would oversell) or
already at the destination (which would promise a ship date that cannot be met).

The hard part is that a transfer competes with reservations for the same units. `dispatch`
therefore consumes `level.available`, never `level.on_hand`: a unit already promised to a
customer order may not be trucked away. And the desk owns the reverse invariant too — a lot
in transit can be *diverted* to a third warehouse or written off as lost, and neither may
resurrect stock at the source.

Contract delta
--------------
Additive, and it does not touch `StockLedger` at all. Two new client obligations appear:

1. `ledger.available(sku)` — the network-wide sum — now *excludes* in-transit units, because
   the ledger never sees them. Anyone quoting a company-wide sellable number must ask
   `TransferDesk.network_position(sku)`, which reports `available`, `in_transit` and `total`
   as three separate numbers rather than one misleading total.
2. In-transit stock is reconstructible from the existing audit trail: dispatch and arrival are
   recorded as ordinary `ADJUSTMENT` movements with `TRANSFER-OUT/`TRANSFER-IN` references, so
   `AuditTrail.replay_on_hand` continues to agree with the ledger at every point. The desk adds
   no second source of truth.

Existing calls keep their exact meaning; a client that never dispatches sees no change.
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field
from enum import Enum

from solution import (
    WAREHOUSES,
    FakeClock,
    InsufficientStockError,
    InventoryError,
    NearestFirstPolicy,
    ReorderMonitor,
    StockLedger,
)


class TransferState(Enum):
    IN_TRANSIT = "in_transit"
    ARRIVED = "arrived"
    LOST = "lost"


class TransferStateError(InventoryError):
    """Raised on an illegal transfer transition, e.g. receiving an already-lost lot."""


@dataclass(slots=True)
class Transfer:
    """A lot on a truck. Owned by the company, sellable from nowhere."""

    transfer_id: str
    sku: str
    source: str
    destination: str
    quantity: int
    state: TransferState = TransferState.IN_TRANSIT
    dispatched_at: float = 0.0
    history: list[str] = field(default_factory=list)


class TransferDesk:
    """Composes over the ledger; never reaches inside a StockLevel.

    Lock discipline: the desk takes its own lock for transfer bookkeeping and calls the ledger
    afterwards. The ledger's RLock is always acquired *after* the desk's, never before, so the
    two locks are totally ordered and cannot deadlock. The desk mutates its own state only once
    the ledger call has succeeded, so a rejected adjustment leaves no phantom lot.
    """

    def __init__(self, ledger: StockLedger) -> None:
        self._ledger = ledger
        self._transfers: dict[str, Transfer] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    # -- lifecycle ---------------------------------------------------------
    def dispatch(self, sku: str, source: str, destination: str, quantity: int) -> Transfer:
        """Take units off the source shelf. Consumes `available`, so reservations win ties."""
        if quantity <= 0:
            raise InventoryError("transfer quantity must be positive")
        if source == destination:
            raise InventoryError("a transfer must cross warehouses")
        with self._lock:
            level = self._ledger.level(sku, source)
            if level.available < quantity:
                raise InsufficientStockError(
                    f"{sku}@{source}: cannot dispatch {quantity}, only {level.available} available "
                    f"({level.reserved} of {level.on_hand} is reserved for customers)"
                )
            self._ledger.stock_item(sku, destination)  # destination must exist to receive later
            transfer_id = f"TRF-{next(self._ids):04d}"
            self._ledger.adjust(sku, source, -quantity, reference=f"TRANSFER-OUT/{transfer_id}")
            transfer = Transfer(
                transfer_id, sku, source, destination, quantity, dispatched_at=self._ledger.audit.events(sku)[-1].at
            )
            transfer.history.append(f"dispatched {quantity} {source}->{destination}")
            self._transfers[transfer_id] = transfer
            return transfer

    def arrive(self, transfer_id: str) -> Transfer:
        """Put the units on the destination shelf. Only now are they sellable again."""
        with self._lock:
            transfer = self._require(transfer_id, TransferState.IN_TRANSIT, "receive")
            self._ledger.receive(
                transfer.sku, transfer.destination, transfer.quantity, reference=f"TRANSFER-IN/{transfer_id}"
            )
            transfer.state = TransferState.ARRIVED
            transfer.history.append(f"arrived at {transfer.destination}")
            return transfer

    def divert(self, transfer_id: str, new_destination: str) -> Transfer:
        """Re-route a truck mid-journey. The stock stays in transit; only the endpoint changes."""
        with self._lock:
            transfer = self._require(transfer_id, TransferState.IN_TRANSIT, "divert")
            if new_destination == transfer.source:
                raise InventoryError("divert back to source is a return, not a divert")
            self._ledger.stock_item(transfer.sku, new_destination)
            transfer.history.append(f"diverted {transfer.destination}->{new_destination}")
            transfer.destination = new_destination
            return transfer

    def write_off(self, transfer_id: str, reason: str) -> Transfer:
        """The truck was robbed. The units are gone; they must not reappear at the source."""
        with self._lock:
            transfer = self._require(transfer_id, TransferState.IN_TRANSIT, "write off")
            transfer.state = TransferState.LOST
            transfer.history.append(f"written off: {reason}")
            return transfer

    # -- queries -----------------------------------------------------------
    def in_transit(self, sku: str) -> int:
        with self._lock:
            return sum(
                t.quantity
                for t in self._transfers.values()
                if t.sku == sku and t.state is TransferState.IN_TRANSIT
            )

    def inbound(self, sku: str, warehouse: str) -> int:
        """What is on its way here. Useful for reorder decisions; not sellable."""
        with self._lock:
            return sum(
                t.quantity
                for t in self._transfers.values()
                if t.sku == sku and t.destination == warehouse and t.state is TransferState.IN_TRANSIT
            )

    def network_position(self, sku: str) -> NetworkPosition:
        available = self._ledger.available(sku)
        return NetworkPosition(sku=sku, available=available, in_transit=self.in_transit(sku))

    def transfer(self, transfer_id: str) -> Transfer:
        with self._lock:
            return self._transfers[transfer_id]

    # -- internals ---------------------------------------------------------
    def _require(self, transfer_id: str, expected: TransferState, action: str) -> Transfer:
        transfer = self._transfers.get(transfer_id)
        if transfer is None:
            raise TransferStateError(f"no transfer {transfer_id!r}")
        if transfer.state is not expected:
            raise TransferStateError(
                f"cannot {action} {transfer_id}: state is {transfer.state.value}, expected {expected.value}"
            )
        return transfer


@dataclass(frozen=True, slots=True)
class NetworkPosition:
    """Three numbers, never one. Collapsing these is how a company promises stock it cannot ship."""

    sku: str
    available: int
    in_transit: int

    @property
    def total_owned(self) -> int:
        return self.available + self.in_transit


def _setup() -> tuple[StockLedger, TransferDesk, ReorderMonitor]:
    ledger = StockLedger(WAREHOUSES, policy=NearestFirstPolicy(), clock=FakeClock())
    monitor = ReorderMonitor()
    ledger.audit.subscribe(monitor)
    for code, qty in (("BLR", 5), ("DEL", 20), ("MUM", 8)):
        ledger.stock_item("KEYBOARD", code, reorder_point=3, reorder_quantity=50)
        ledger.receive("KEYBOARD", code, qty, reference=f"PO-{code}")
    return ledger, TransferDesk(ledger), monitor


def main() -> None:
    ledger, desk, monitor = _setup()
    assert ledger.available("KEYBOARD") == 33, ledger.available("KEYBOARD")

    # --- dispatch: the units leave DEL and belong to no warehouse ----------
    trf = desk.dispatch("KEYBOARD", "DEL", "BLR", 12)
    assert ledger.on_hand("KEYBOARD", "DEL") == 8, ledger.on_hand("KEYBOARD", "DEL")
    assert ledger.on_hand("KEYBOARD", "BLR") == 5, ledger.on_hand("KEYBOARD", "BLR")
    assert desk.in_transit("KEYBOARD") == 12, desk.in_transit("KEYBOARD")
    pos = desk.network_position("KEYBOARD")
    assert (pos.available, pos.in_transit, pos.total_owned) == (21, 12, 33), pos
    print(f"{trf.transfer_id}: 12 units DEL->BLR; sellable {pos.available}, in transit {pos.in_transit}")

    # --- the ledger's own total honestly excludes the truck ----------------
    assert ledger.available("KEYBOARD") == 21, "ledger must not count stock it cannot ship"
    assert desk.inbound("KEYBOARD", "BLR") == 12, desk.inbound("KEYBOARD", "BLR")
    assert desk.inbound("KEYBOARD", "MUM") == 0, desk.inbound("KEYBOARD", "MUM")

    # --- a customer order cannot be filled from a truck --------------------
    try:
        ledger.reserve("KEYBOARD", 25, reference="ORDER-2001")
        raise AssertionError("in-transit stock must not be sellable")
    except InsufficientStockError as exc:
        assert "only 21 available" in str(exc), exc
        print(f"in-transit is not sellable: {exc}")

    # --- arrival makes it sellable, at the destination only ----------------
    desk.arrive(trf.transfer_id)
    assert ledger.on_hand("KEYBOARD", "BLR") == 17, ledger.on_hand("KEYBOARD", "BLR")
    assert desk.in_transit("KEYBOARD") == 0, desk.in_transit("KEYBOARD")
    assert ledger.available("KEYBOARD") == 33, ledger.available("KEYBOARD")
    assert desk.transfer(trf.transfer_id).state is TransferState.ARRIVED
    print(f"arrived: BLR on_hand 5 -> {ledger.on_hand('KEYBOARD', 'BLR')}, network sellable back to 33")

    # --- reservations beat transfers for the same units --------------------
    res = ledger.reserve("KEYBOARD", 16, reference="ORDER-2002")
    assert [(a.warehouse, a.quantity) for a in res.allocations] == [("BLR", 16)], res.allocations
    assert ledger.on_hand("KEYBOARD", "BLR") == 17 and ledger.available("KEYBOARD", "BLR") == 1
    try:
        desk.dispatch("KEYBOARD", "BLR", "MUM", 5)
        raise AssertionError("a promised unit may not be trucked away")
    except InsufficientStockError as exc:
        assert "only 1 available" in str(exc), exc
        print(f"reservation outranks transfer: {exc}")
    assert desk.in_transit("KEYBOARD") == 0, "a rejected dispatch must leave no phantom lot"

    # --- releasing the hold frees the units for the truck ------------------
    ledger.release(res.reservation_id, reference="CANCEL-2002")
    trf2 = desk.dispatch("KEYBOARD", "BLR", "MUM", 5)
    assert ledger.on_hand("KEYBOARD", "BLR") == 12, ledger.on_hand("KEYBOARD", "BLR")
    assert desk.inbound("KEYBOARD", "MUM") == 5, desk.inbound("KEYBOARD", "MUM")

    # --- divert mid-journey: stock stays in transit, endpoint moves --------
    desk.divert(trf2.transfer_id, "DEL")
    assert desk.inbound("KEYBOARD", "MUM") == 0, desk.inbound("KEYBOARD", "MUM")
    assert desk.inbound("KEYBOARD", "DEL") == 5, desk.inbound("KEYBOARD", "DEL")
    assert desk.in_transit("KEYBOARD") == 5, "diverting must not land or lose the stock"
    desk.arrive(trf2.transfer_id)
    assert ledger.on_hand("KEYBOARD", "DEL") == 13, ledger.on_hand("KEYBOARD", "DEL")
    print(f"diverted MUM->DEL in flight; DEL on_hand now {ledger.on_hand('KEYBOARD', 'DEL')}")

    # --- a lost truck destroys the stock; it never returns to the source ---
    trf3 = desk.dispatch("KEYBOARD", "DEL", "MUM", 4)
    before_src = ledger.on_hand("KEYBOARD", "DEL")
    desk.write_off(trf3.transfer_id, reason="hijacked on NH48")
    assert ledger.on_hand("KEYBOARD", "DEL") == before_src == 9, (before_src, ledger.on_hand("KEYBOARD", "DEL"))
    assert desk.in_transit("KEYBOARD") == 0, desk.in_transit("KEYBOARD")
    assert desk.network_position("KEYBOARD").total_owned == 29, desk.network_position("KEYBOARD")
    print(f"wrote off 4 lost units; network owns {desk.network_position('KEYBOARD').total_owned} (was 33)")

    # --- an arrived lot cannot arrive twice --------------------------------
    try:
        desk.arrive(trf2.transfer_id)
        raise AssertionError("double arrival would invent stock")
    except TransferStateError as exc:
        assert "expected in_transit" in str(exc), exc
        print(f"illegal transfer transition blocked: {exc}")

    # --- the audit trail still reconstructs every warehouse ----------------
    for code, expected in (("BLR", 12), ("DEL", 9), ("MUM", 8)):
        replayed = ledger.audit.replay_on_hand("KEYBOARD", code)
        assert replayed == ledger.on_hand("KEYBOARD", code) == expected, (code, replayed)
    print("audit replay still matches every warehouse: BLR=12 DEL=9 MUM=8")

    # --- the reorder observer saw the dispatch as the drop it really is ----
    assert any(a.warehouse == "BLR" for a in monitor.alerts), monitor.alerts
    print(f"reorder monitor fired on {len(monitor.alerts)} site(s) without knowing transfers exist")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
