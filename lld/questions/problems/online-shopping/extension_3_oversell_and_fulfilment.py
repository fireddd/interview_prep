"""Extension 3 (Staff) — deliberate overselling: cart, reservation and shipment as three truths.

What this adds
--------------
The core treats stock as a fact you either have or do not: ``InventoryView.take`` is
all-or-nothing, and a successful ``CheckoutService.checkout`` means the goods exist and the
money moved. Every real storefront eventually sells something it does not have — pre-orders,
dropship, a warehouse count that is six hours stale, or a plain commercial decision to take
the order and source the unit tomorrow. Overselling is then a *business choice*, and a system
that can only model it as a bug will model it as a bug in production, badly.

This extension separates the three things the core conflates:

* the **cart / order** — what the customer agreed to buy, and for how much;
* the **reservation** — how many units are physically committed now, and how many are a
  promise the store has chosen to make;
* the **shipment** — what actually left the building, and therefore what may be charged.

Pieces: ``OversellPolicy`` (how far a promise may run ahead of stock), ``OversellInventory``
(a drop-in stand-in for ``InventoryView`` that reserves instead of refusing),
``AuthorizeCaptureGateway`` (a ``PaymentGateway`` wrapper that holds funds instead of taking
them), ``apportion`` (exact per-unit money allocation), and ``FulfilmentService``, which
binds an order to its reservation and settles money shipment by shipment.

Client-contract delta
---------------------
Three promises are renegotiated, all of them deliberately:

1. **``take`` no longer means "you have the goods."** ``OversellInventory`` satisfies the
   ``available``/``restock``/``take`` shape ``CheckoutService`` depends on, but its ``take``
   returns successfully while short. A caller can no longer infer physical stock from a
   completed checkout; it must ask the reservation. Physical stock never goes negative — the
   shortfall lives in the reservation, not as a negative count.
2. **``transaction_id`` on the ``Order`` is a hold, not a settlement.** With
   ``AuthorizeCaptureGateway``, checkout authorises the full total and captures nothing.
   Money is captured per shipment and voided per cancellation. Callers that read
   ``Order.total`` as "amount charged" are now reading "amount authorised".
3. **``Order.status`` becomes a projection, not a driver.** ``PLACED -> SHIPPED`` has no
   vocabulary for "two of the four mugs went out on Tuesday". Rather than widen the core's
   state machine, the ``Fulfilment`` owns the partial states and only pushes the order to
   ``SHIPPED`` once nothing is outstanding. An order can therefore have a real shipment
   against it and still, correctly, read ``PLACED``.

``Order``, ``PricingEngine``, ``CheckoutService`` and ``InventoryView`` are all imported
unchanged; nothing in the core is edited.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Sequence

from solution import (
    AlwaysApproveGateway,
    Cart,
    CartLine,
    Catalog,
    CheckoutService,
    FlatRateShipping,
    InventoryView,
    Money,
    Order,
    OrderStatus,
    OutOfStockError,
    PaymentGateway,
    PaymentResult,
    Product,
    ShopError,
    ZERO,
    build_service,
    sum_money,
)

# ---------------------------------------------------------------------------
# Exact per-unit apportionment
# ---------------------------------------------------------------------------
#
# The README's hard case: three campaigns stack past the goods' value and a silent clamp
# rewrites the total. After that clamp, the per-line discount is not recoverable — the
# itemisation the discounts appeared to give you is a fiction. So we stop trying to invert
# it. The order total is the only authoritative number; per-unit amounts are *apportioned*
# from it by largest remainder, and the parts are defined to sum to the whole exactly.


class Allocation:
    """The order total, split across individual units, summing to the total exactly."""

    def __init__(self, per_unit: dict[str, list[int]], total: Money) -> None:
        self._per_unit = {sku: list(amounts) for sku, amounts in per_unit.items()}
        self._total = total
        allocated = sum(sum(amounts) for amounts in self._per_unit.values())
        if allocated != total.minor:
            raise ShopError(f"apportionment lost money: {allocated} != {total.minor}")

    @property
    def total(self) -> Money:
        return self._total

    def unit_amounts(self, sku: str) -> list[int]:
        return list(self._per_unit.get(sku, []))

    def remaining(self, sku: str) -> int:
        return len(self._per_unit.get(sku, []))

    def draw(self, sku: str, units: int) -> Money:
        """Consume ``units`` unit-shares of ``sku``. Each unit's share is spent once, ever."""
        pool = self._per_unit.get(sku, [])
        if units > len(pool):
            raise ShopError(f"{sku}: cannot draw {units} unit shares, {len(pool)} left")
        drawn, self._per_unit[sku] = pool[:units], pool[units:]
        return Money(sum(drawn))


def apportion(lines: Sequence[CartLine], total: Money) -> Allocation:
    """Largest-remainder split of ``total`` across every unit, weighted by unit price.

    Shipping and tax ride along by value rather than by weight or by line. That is a choice,
    not a derivation: the only property that must hold is that the parts reconstruct the
    whole to the minor unit, and largest remainder guarantees it.
    """
    units: list[tuple[str, int]] = []
    for line in lines:
        for _ in range(line.quantity):
            units.append((line.sku, line.unit_price.minor))

    if not units:
        raise ShopError("cannot apportion across zero units")

    weight_total = sum(weight for _, weight in units)
    target = total.minor

    if weight_total == 0:  # everything free: split evenly, remainder to the earliest units
        base, extra = divmod(target, len(units))
        shares = [base + (1 if i < extra else 0) for i in range(len(units))]
    else:
        bases: list[int] = []
        remainders: list[tuple[int, int]] = []  # (remainder, index) for deterministic ranking
        for index, (_, weight) in enumerate(units):
            scaled = target * weight
            base = scaled // weight_total
            bases.append(base)
            remainders.append((scaled - base * weight_total, index))
        leftover = target - sum(bases)
        # Largest remainder first; ties broken by original position, so the split is stable.
        remainders.sort(key=lambda pair: (-pair[0], pair[1]))
        for _, index in remainders[:leftover]:
            bases[index] += 1
        shares = bases

    per_unit: dict[str, list[int]] = {}
    for (sku, _), share in zip(units, shares):
        per_unit.setdefault(sku, []).append(share)
    return Allocation(per_unit, total)


# ---------------------------------------------------------------------------
# Authorise now, capture per shipment
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Authorization:
    transaction_id: str
    customer_id: str
    authorised: Money
    captured: Money = ZERO
    voided: Money = ZERO

    @property
    def outstanding(self) -> Money:
        return self.authorised - self.captured - self.voided

    @property
    def settled(self) -> bool:
        return self.outstanding == ZERO


class AuthorizeCaptureGateway(PaymentGateway):
    """Wraps any ``PaymentGateway``: the inner gateway decides, this one holds the funds.

    ``charge`` places a hold for the full amount and moves no money. Capture happens against
    goods that shipped; the rest is voided. The inner gateway's decline logic is preserved,
    so a ``LimitGateway`` ceiling still blocks the order at checkout.
    """

    def __init__(self, inner: PaymentGateway) -> None:
        self._inner = inner
        self._holds: dict[str, Authorization] = {}
        self._lock = threading.Lock()

    def charge(self, customer_id: str, amount: Money) -> PaymentResult:
        result = self._inner.charge(customer_id, amount)
        if result.approved:
            with self._lock:
                self._holds[result.transaction_id] = Authorization(
                    result.transaction_id, customer_id, amount
                )
        return result

    def authorization(self, transaction_id: str) -> Authorization:
        with self._lock:
            return self._holds[transaction_id]

    def capture(self, transaction_id: str, amount: Money) -> Money:
        with self._lock:
            hold = self._holds[transaction_id]
            if amount > hold.outstanding:
                raise ShopError(f"capture {amount} exceeds outstanding hold {hold.outstanding}")
            hold.captured = hold.captured + amount
            return hold.captured

    def void(self, transaction_id: str, amount: Money) -> Money:
        with self._lock:
            hold = self._holds[transaction_id]
            if amount > hold.outstanding:
                raise ShopError(f"void {amount} exceeds outstanding hold {hold.outstanding}")
            hold.voided = hold.voided + amount
            return hold.voided


# ---------------------------------------------------------------------------
# How far a promise may run ahead of stock
# ---------------------------------------------------------------------------


class OversellPolicy(ABC):
    """How many units beyond what is on hand the store is willing to promise."""

    @abstractmethod
    def allowance(self, sku: str, on_hand: int, requested: int) -> int: ...


class NoOversell(OversellPolicy):
    """The core's behaviour, stated explicitly instead of assumed."""

    def allowance(self, sku: str, on_hand: int, requested: int) -> int:
        return 0


class AllowanceOversell(OversellPolicy):
    """A per-sku backorder budget. Absent skus fall back to ``default``."""

    def __init__(self, per_sku: dict[str, int] | None = None, default: int = 0) -> None:
        self.per_sku = dict(per_sku or {})
        self.default = default

    def allowance(self, sku: str, on_hand: int, requested: int) -> int:
        return self.per_sku.get(sku, self.default)


# ---------------------------------------------------------------------------
# Reservation: what is committed, and what is merely promised
# ---------------------------------------------------------------------------

_RESERVATION_IDS = itertools.count(1)


@dataclass(slots=True)
class Reservation:
    reservation_id: str
    committed: dict[str, int] = field(default_factory=dict)
    promised: dict[str, int] = field(default_factory=dict)

    @property
    def oversold(self) -> bool:
        return any(count > 0 for count in self.promised.values())

    def promise_count(self) -> int:
        return sum(self.promised.values())


class OversellInventory:
    """Stand-in for ``InventoryView`` that reserves what exists and records the rest.

    Liskov is broken here on purpose, and this is the seam where it is broken: the base
    class's ``take`` promises all-or-nothing, this one promises "as much as exists, plus a
    budgeted promise". ``CheckoutService`` is never told, because ``CheckoutService`` has no
    opinion worth preserving about the difference — the caller that does is the fulfilment
    service, and it reads the reservation rather than the return of ``take``.

    Precondition: every mutation of the wrapped ``InventoryView`` goes through this object,
    so the read-then-take under our own lock is not racy.
    """

    def __init__(self, inner: InventoryView, policy: OversellPolicy) -> None:
        self._inner = inner
        self._policy = policy
        self._lock = threading.RLock()
        self._pending: list[Reservation] = []

    # --- InventoryView shape ------------------------------------------------

    def available(self, sku: str) -> int:
        return self._inner.available(sku)

    def restock(self, sku: str, quantity: int) -> None:
        with self._lock:
            self._inner.restock(sku, quantity)

    def take(self, lines: Sequence[CartLine]) -> None:
        with self._lock:
            reservation = Reservation(f"RES-{next(_RESERVATION_IDS):05d}")
            plan: list[CartLine] = []
            for line in lines:
                on_hand = self._inner.available(line.sku)
                commit = min(line.quantity, on_hand)
                shortfall = line.quantity - commit
                if shortfall > self._policy.allowance(line.sku, on_hand, line.quantity):
                    raise OutOfStockError(
                        f"{line.sku}: wanted {line.quantity}, {on_hand} in stock and "
                        f"only {self._policy.allowance(line.sku, on_hand, line.quantity)} may be promised"
                    )
                reservation.committed[line.sku] = commit
                reservation.promised[line.sku] = shortfall
                if commit:
                    plan.append(
                        CartLine(line.sku, line.title, line.unit_price, commit, line.category)
                    )
            if plan:
                self._inner.take(plan)  # still all-or-nothing over what physically exists
            self._pending.append(reservation)

    # --- extra surface, for the caller that does care -----------------------

    def claim_reservation(self) -> Reservation:
        """Pop the reservation produced by the most recent ``take``."""
        with self._lock:
            if not self._pending:
                raise ShopError("no reservation to claim")
            return self._pending.pop()

    def commit_backorder(self, sku: str, units: int) -> int:
        """Move up to ``units`` from stock into a commitment. Returns units actually taken."""
        with self._lock:
            on_hand = self._inner.available(sku)
            take = min(units, on_hand)
            if take:
                self._inner.take([CartLine(sku, sku, ZERO, take, "")])
            return take


# ---------------------------------------------------------------------------
# Fulfilment: the physical truth, and the money that follows it
# ---------------------------------------------------------------------------

_SHIPMENT_IDS = itertools.count(1)


@dataclass(frozen=True, slots=True)
class Shipment:
    shipment_id: str
    units: tuple[tuple[str, int], ...]
    captured: Money


@dataclass(slots=True)
class Fulfilment:
    order: Order
    reservation: Reservation
    allocation: Allocation
    shipments: list[Shipment] = field(default_factory=list)
    cancelled: dict[str, int] = field(default_factory=dict)

    @property
    def captured(self) -> Money:
        return sum_money(s.captured for s in self.shipments)

    @property
    def shipped_units(self) -> dict[str, int]:
        totals: dict[str, int] = {}
        for shipment in self.shipments:
            for sku, count in shipment.units:
                totals[sku] = totals.get(sku, 0) + count
        return totals

    @property
    def outstanding_units(self) -> int:
        return sum(self.reservation.committed.values()) + self.reservation.promise_count()

    @property
    def complete(self) -> bool:
        """Nothing left to ship and nothing left promised."""
        return self.outstanding_units == 0


class FulfilmentService:
    """Binds order, reservation and allocation, and settles money against shipments."""

    def __init__(
        self,
        checkout: CheckoutService,
        inventory: OversellInventory,
        gateway: AuthorizeCaptureGateway,
    ) -> None:
        self._checkout = checkout
        self._inventory = inventory
        self._gateway = gateway
        self._open: list[Fulfilment] = []
        self._lock = threading.Lock()

    def place(self, cart: Cart, coupon: str | None = None) -> Fulfilment:
        with self._lock:
            order = self._checkout.checkout(cart, coupon=coupon)
            reservation = self._inventory.claim_reservation()
            fulfilment = Fulfilment(order, reservation, apportion(order.lines, order.total))
            self._open.append(fulfilment)
            return fulfilment

    def ship_ready(self, fulfilment: Fulfilment) -> Shipment | None:
        """Ship every committed unit, capture exactly their apportioned share."""
        with self._lock:
            units = {sku: n for sku, n in fulfilment.reservation.committed.items() if n > 0}
            if not units:
                return None
            captured = ZERO
            for sku, count in sorted(units.items()):
                captured = captured + fulfilment.allocation.draw(sku, count)
                fulfilment.reservation.committed[sku] = 0
            self._gateway.capture(fulfilment.order.transaction_id, captured)
            shipment = Shipment(
                f"SHP-{next(_SHIPMENT_IDS):05d}", tuple(sorted(units.items())), captured
            )
            fulfilment.shipments.append(shipment)
            self._settle(fulfilment)
            return shipment

    def receive(self, sku: str, quantity: int) -> int:
        """Stock arrives. Oldest promises are honoured first — FIFO is the fair rule here."""
        with self._lock:
            self._inventory.restock(sku, quantity)
            converted = 0
            for fulfilment in self._open:
                owed = fulfilment.reservation.promised.get(sku, 0)
                if owed <= 0:
                    continue
                taken = self._inventory.commit_backorder(sku, owed)
                if taken:
                    fulfilment.reservation.promised[sku] = owed - taken
                    fulfilment.reservation.committed[sku] = (
                        fulfilment.reservation.committed.get(sku, 0) + taken
                    )
                    converted += taken
            return converted

    def cancel_backorder(self, fulfilment: Fulfilment, sku: str) -> Money:
        """Give up on a promise: release the units and void their share of the hold."""
        with self._lock:
            owed = fulfilment.reservation.promised.get(sku, 0)
            if owed <= 0:
                return ZERO
            refunded = fulfilment.allocation.draw(sku, owed)
            self._gateway.void(fulfilment.order.transaction_id, refunded)
            fulfilment.reservation.promised[sku] = 0
            fulfilment.cancelled[sku] = fulfilment.cancelled.get(sku, 0) + owed
            self._settle(fulfilment)
            return refunded

    def _settle(self, fulfilment: Fulfilment) -> None:
        """Project the fulfilment onto the order's coarse state machine, once it is safe."""
        if fulfilment.complete and fulfilment.order.status is OrderStatus.PLACED:
            if fulfilment.shipments:
                fulfilment.order.transition_to(OrderStatus.SHIPPED)
            else:
                fulfilment.order.transition_to(OrderStatus.CANCELLED)
            if fulfilment in self._open:
                self._open.remove(fulfilment)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

PRODUCTS = [
    Product("TEE-01", "Cotton T-shirt", Money.of(799), "apparel"),
    Product("JNS-02", "Denim jeans", Money.of(2499), "apparel"),
    Product("MUG-03", "Ceramic mug", Money.of(299), "home"),
    Product("LMP-04", "Desk lamp", Money.of(1599), "home"),
]


def main() -> None:
    catalog = Catalog(PRODUCTS)
    stock = InventoryView({"TEE-01": 5, "JNS-02": 1, "MUG-03": 2, "LMP-04": 0})
    inventory = OversellInventory(
        stock, AllowanceOversell({"MUG-03": 5, "LMP-04": 3}, default=0)
    )
    gateway = AuthorizeCaptureGateway(AlwaysApproveGateway())
    checkout = build_service(
        gateway, FlatRateShipping(Money.of(99), free_above=Money.of(3000)), inventory
    )
    fulfilment_service = FulfilmentService(checkout, inventory, gateway)

    # --- an order for four mugs when two exist ------------------------------
    cart = Cart("cust-301")
    cart.add(catalog.get("MUG-03"), 4)
    cart.add(catalog.get("TEE-01"), 1)
    ful = fulfilment_service.place(cart)
    order = ful.order

    assert order.subtotal == Money(199500), order.subtotal
    assert [d.label for d in order.discounts] == [
        "10% off apparel",
        "buy 2 get 1 free on MUG-03",
    ], [d.label for d in order.discounts]
    assert order.total == Money(200600), order.total

    # Truth 1, the order: four mugs, priced and authorised in full.
    hold = gateway.authorization(order.transaction_id)
    assert hold.authorised == Money(200600), hold.authorised
    assert hold.captured == ZERO, "checkout holds funds, it does not take them"

    # Truth 2, the reservation: two mugs are real, two are a promise.
    assert ful.reservation.committed == {"MUG-03": 2, "TEE-01": 1}, ful.reservation.committed
    assert ful.reservation.promised == {"MUG-03": 2, "TEE-01": 0}, ful.reservation.promised
    assert ful.reservation.oversold is True
    # Physical stock hits zero and stops. The shortfall is a promise, not a negative count.
    assert inventory.available("MUG-03") == 0, inventory.available("MUG-03")
    print(
        f"{order.order_id}: authorised {hold.authorised}, "
        f"committed {ful.reservation.committed['MUG-03']} mugs, promised "
        f"{ful.reservation.promised['MUG-03']}, stock {inventory.available('MUG-03')}"
    )

    # --- apportionment is exact --------------------------------------------
    mug_shares = ful.allocation.unit_amounts("MUG-03")
    tee_shares = ful.allocation.unit_amounts("TEE-01")
    assert mug_shares == [30065, 30065, 30065, 30065], mug_shares
    assert tee_shares == [80340], tee_shares
    assert sum(mug_shares) + sum(tee_shares) == order.total.minor
    print(f"apportioned {order.total} across 5 units: mug {Money(30065)}, tee {Money(80340)}")

    # --- truth 3, the shipment: only what left the building is captured -----
    first = fulfilment_service.ship_ready(ful)
    assert first is not None
    assert first.units == (("MUG-03", 2), ("TEE-01", 1)), first.units
    assert first.captured == Money(140470), first.captured  # 2 x 300.65 + 803.40
    assert gateway.authorization(order.transaction_id).captured == Money(140470)
    # A shipment went out, and the order is still PLACED — because it is not done.
    assert ful.complete is False
    assert order.status is OrderStatus.PLACED, order.status
    print(
        f"{first.shipment_id}: shipped {dict(first.units)}, captured {first.captured}; "
        f"order still {order.status.value} with {ful.reservation.promise_count()} promised"
    )

    # --- stock arrives, the oldest promise is honoured first ----------------
    converted = fulfilment_service.receive("MUG-03", 1)
    assert converted == 1, converted
    assert ful.reservation.committed["MUG-03"] == 1
    assert ful.reservation.promised["MUG-03"] == 1
    assert inventory.available("MUG-03") == 0, "the arriving unit went straight to the backorder"

    second = fulfilment_service.ship_ready(ful)
    assert second is not None
    assert second.units == (("MUG-03", 1),), second.units
    assert second.captured == Money(30065), second.captured
    assert ful.captured == Money(170535), ful.captured
    assert order.status is OrderStatus.PLACED, "one mug is still owed"
    print(f"{second.shipment_id}: backorder unit shipped, captured {second.captured}")

    # --- the last promise is abandoned; the hold closes to the paise --------
    voided = fulfilment_service.cancel_backorder(ful, "MUG-03")
    assert voided == Money(30065), voided
    final_hold = gateway.authorization(order.transaction_id)
    assert final_hold.captured == Money(170535), final_hold.captured
    assert final_hold.voided == Money(30065), final_hold.voided
    assert final_hold.captured + final_hold.voided == order.total
    assert final_hold.settled is True, final_hold
    assert ful.allocation.remaining("MUG-03") == 0 and ful.allocation.remaining("TEE-01") == 0
    print(
        f"hold settled: captured {final_hold.captured} + voided {final_hold.voided} "
        f"= authorised {final_hold.authorised}"
    )

    # --- only now does the coarse order state advance -----------------------
    assert ful.complete is True
    assert order.status is OrderStatus.SHIPPED, order.status
    order.transition_to(OrderStatus.DELIVERED)
    assert order.status is OrderStatus.DELIVERED
    assert ful.shipped_units == {"MUG-03": 3, "TEE-01": 1}, ful.shipped_units
    assert ful.cancelled == {"MUG-03": 1}, ful.cancelled
    print(
        f"{order.order_id}: ordered 4 mugs, shipped {ful.shipped_units['MUG-03']}, "
        f"cancelled {ful.cancelled['MUG-03']}, charged {ful.captured} of {order.total}"
    )

    # --- the budget is a limit, not a licence -------------------------------
    greedy = Cart("cust-302")
    greedy.add(catalog.get("LMP-04"), 4)  # 0 on hand, allowance 3
    try:
        fulfilment_service.place(greedy)
        raise AssertionError("promising past the backorder budget must fail")
    except OutOfStockError as exc:
        print(f"budget enforced: {exc}")
    assert inventory.available("LMP-04") == 0

    # --- and a sku with no budget behaves exactly like the core --------------
    strict_stock = InventoryView({"JNS-02": 1})
    strict_inventory = OversellInventory(strict_stock, NoOversell())
    strict_gateway = AuthorizeCaptureGateway(AlwaysApproveGateway())
    strict = build_service(
        strict_gateway, FlatRateShipping(Money.of(99), free_above=Money.of(3000)), strict_inventory
    )
    strict_service = FulfilmentService(strict, strict_inventory, strict_gateway)
    too_many = Cart("cust-303")
    too_many.add(catalog.get("JNS-02"), 2)
    try:
        strict_service.place(too_many)
        raise AssertionError("NoOversell must reproduce the core's refusal")
    except OutOfStockError as exc:
        print(f"NoOversell matches core behaviour: {exc}")
    assert strict_inventory.available("JNS-02") == 1, "a refused order must not consume stock"

    # --- a fully in-stock order under the same machinery is unremarkable ----
    plain = Cart("cust-304")
    plain.add(catalog.get("JNS-02"), 1)
    plain_ful = strict_service.place(plain)
    assert plain_ful.reservation.promised == {"JNS-02": 0}
    assert plain_ful.reservation.oversold is False
    shipment = strict_service.ship_ready(plain_ful)
    assert shipment is not None
    assert shipment.captured == plain_ful.order.total, (shipment.captured, plain_ful.order.total)
    assert strict_gateway.authorization(plain_ful.order.transaction_id).settled is True
    assert plain_ful.order.status is OrderStatus.SHIPPED
    print(
        f"in-stock order {plain_ful.order.order_id}: single shipment captured "
        f"{shipment.captured}, hold fully settled"
    )

    # --- apportionment survives the clamped-promotion case ------------------
    # Three campaigns stacking past 50% trip the core's silent clamp, so per-line discounts
    # no longer decompose. Apportionment does not care: it splits the number that survived.
    clamped_lines = [
        CartLine("MUG-03", "Ceramic mug", Money(29900), 3, "home"),
        CartLine("TEE-01", "Cotton T-shirt", Money(79900), 1, "apparel"),
    ]
    clamped_total = Money(87301)  # deliberately awkward: prime-ish, does not divide cleanly
    clamped = apportion(clamped_lines, clamped_total)
    parts = clamped.unit_amounts("MUG-03") + clamped.unit_amounts("TEE-01")
    assert sum(parts) == clamped_total.minor, (parts, clamped_total)
    assert len(parts) == 4, parts
    assert max(parts) - min(parts) >= 0
    assert apportion(clamped_lines, clamped_total).unit_amounts("MUG-03") == clamped.unit_amounts(
        "MUG-03"
    ), "apportionment is deterministic"
    print(f"clamped total {clamped_total} apportioned across 4 units as {parts}, sum exact")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
