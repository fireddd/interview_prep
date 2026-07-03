"""
=============================================================================
PHASE 8 CAPSTONE: QUICK-COMMERCE CHECKOUT
=============================================================================
A self-contained, 90-minute-style machine-coding build that composes every
seam from this phase into ONE runnable system -- the kind of end-to-end
integration Zepto / Swiggy Instamart / Meesho / Blinkit ask for, followed
by live extensions.

The problem (as an interviewer would state it)
----------------------------------------------
  "Design the checkout for a quick-commerce app. A user builds a cart from
   an in-memory catalog with limited stock, applies the best available
   offer, pays from their wallet, and places an order. The order moves
   through a lifecycle and every state change notifies the user across
   channels. Make it extensible -- I will ask you to add things."

REQUIREMENTS
------------
Functional:
  - Catalog + Inventory: reserve stock atomically when a cart is placed;
    reject when out of stock; release stock if payment fails.
  - Cart: line items (sku, qty), computes subtotal in integer paise.
  - Coupon/Offer engine: pluggable offers (flat / percent-capped /
    free-delivery); pick the BEST one for the cart; enforce eligibility
    (minimum order value).
  - Wallet + payment: atomic debit, idempotent by request id (a replayed
    request must not double-charge).
  - Order lifecycle: CREATED -> CONFIRMED -> PACKED -> OUT_FOR_DELIVERY ->
    DELIVERED, with CANCELLED as an alternate terminal state. Illegal
    transitions are rejected.
  - Notifications: on every state change, fan out to subscribed channels
    (SMS, Push, Email).

Non-functional:
  - In-memory, stdlib only, deterministic, no input(), single-threaded.
  - Money in integer paise (no float rounding bugs).

PATTERNS USED (one seam per real extension axis)
------------------------------------------------
  Strategy  -> Offer engine (FlatOffer / PercentOffer / FreeDeliveryOffer).
  State     -> Order lifecycle transition table.
  Observer  -> Notification fan-out to channels on order events.
  Facade    -> CheckoutService orchestrates inventory + offers + payment +
               order + notifications behind one place_order() call.
  Enum      -> DeliveryChannel, OrderStatus (no magic strings).

LIVE EXTENSIONS THIS DESIGN ABSORBS WITHOUT EDITING EXISTING CLASSES
--------------------------------------------------------------------
  - New offer type (e.g. buy-one-get-one)  -> subclass Offer.
  - New payment source (card, UPI, credit) -> subclass PaymentMethod.
  - New notification channel (WhatsApp)    -> subclass Channel + subscribe.
  - New order state / transition           -> extend the transition table.
  - Coupon stacking, surge pricing, refunds -> new strategies, same facade.

Usage:
    python3 capstone_quick_commerce_checkout.py

Dependencies: Python stdlib only.
=============================================================================
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto


# ===========================================================================
# ENUMS
# ===========================================================================

class OrderStatus(Enum):
    CREATED = auto()
    CONFIRMED = auto()
    PACKED = auto()
    OUT_FOR_DELIVERY = auto()
    DELIVERED = auto()
    CANCELLED = auto()


class DeliveryChannel(Enum):
    SMS = auto()
    PUSH = auto()
    EMAIL = auto()


# ===========================================================================
# INVENTORY  (reserve / release stock atomically)
# ===========================================================================

class OutOfStock(Exception):
    pass


@dataclass
class Product:
    sku: str
    name: str
    price_paise: int


class Inventory:
    """In-memory catalog + stock ledger. reserve() is all-or-nothing:
    either every line has enough stock (and all are decremented) or nothing
    changes and OutOfStock is raised. release() puts stock back on failure."""

    def __init__(self) -> None:
        self._products: dict[str, Product] = {}
        self._stock: dict[str, int] = {}

    def add_product(self, product: Product, qty: int) -> None:
        self._products[product.sku] = product
        self._stock[product.sku] = self._stock.get(product.sku, 0) + qty

    def get_product(self, sku: str) -> Product:
        if sku not in self._products:
            raise KeyError(f"unknown sku: {sku}")
        return self._products[sku]

    def available(self, sku: str) -> int:
        return self._stock.get(sku, 0)

    def reserve(self, lines: dict[str, int]) -> None:
        for sku, qty in lines.items():
            if self.available(sku) < qty:
                raise OutOfStock(
                    f"{sku}: need {qty}, have {self.available(sku)}"
                )
        for sku, qty in lines.items():          # only after all checks pass
            self._stock[sku] -= qty

    def release(self, lines: dict[str, int]) -> None:
        for sku, qty in lines.items():
            self._stock[sku] = self._stock.get(sku, 0) + qty


# ===========================================================================
# CART
# ===========================================================================

@dataclass
class Cart:
    _inventory: Inventory
    _lines: dict[str, int] = field(default_factory=dict)

    def add(self, sku: str, qty: int) -> "Cart":
        self._inventory.get_product(sku)        # validate sku exists
        self._lines[sku] = self._lines.get(sku, 0) + qty
        return self                              # fluent for a readable demo

    @property
    def lines(self) -> dict[str, int]:
        return dict(self._lines)

    @property
    def is_empty(self) -> bool:
        return not self._lines

    def subtotal_paise(self) -> int:
        return sum(
            self._inventory.get_product(sku).price_paise * qty
            for sku, qty in self._lines.items()
        )


# ===========================================================================
# OFFER ENGINE  (Strategy)
# ===========================================================================

class Offer(ABC):
    """Strategy interface for the coupon/offer engine. A new offer type
    subclasses this; the engine and existing offers never change (OCP)."""

    def __init__(self, code: str, min_order_paise: int = 0):
        self.code = code
        self.min_order_paise = min_order_paise

    def is_eligible(self, subtotal_paise: int) -> bool:
        return subtotal_paise >= self.min_order_paise

    @abstractmethod
    def discount_paise(self, subtotal_paise: int) -> int:
        raise NotImplementedError


class FlatOffer(Offer):
    def __init__(self, code: str, amount_paise: int, min_order_paise: int = 0):
        super().__init__(code, min_order_paise)
        self._amount_paise = amount_paise

    def discount_paise(self, subtotal_paise: int) -> int:
        return min(self._amount_paise, subtotal_paise)


class PercentOffer(Offer):
    def __init__(self, code: str, percent: int, max_discount_paise: int,
                 min_order_paise: int = 0):
        super().__init__(code, min_order_paise)
        self._percent = percent
        self._max_discount_paise = max_discount_paise

    def discount_paise(self, subtotal_paise: int) -> int:
        raw = subtotal_paise * self._percent // 100
        return min(raw, self._max_discount_paise)


class FreeDeliveryOffer(Offer):
    def __init__(self, code: str, delivery_fee_paise: int, min_order_paise: int = 0):
        super().__init__(code, min_order_paise)
        self._delivery_fee_paise = delivery_fee_paise

    def discount_paise(self, subtotal_paise: int) -> int:
        return self._delivery_fee_paise


class OfferEngine:
    """Picks the best ELIGIBLE offer for a cart. Ineligible offers (below
    minimum order value) are filtered out first."""

    def best_offer(self, subtotal_paise: int, offers: list[Offer]) -> Offer | None:
        eligible = [o for o in offers if o.is_eligible(subtotal_paise)]
        if not eligible:
            return None
        return max(eligible, key=lambda o: o.discount_paise(subtotal_paise))


# ===========================================================================
# PAYMENT  (Wallet as one PaymentMethod; atomic + idempotent)
# ===========================================================================

class PaymentError(Exception):
    pass


class PaymentMethod(ABC):
    @abstractmethod
    def charge(self, amount_paise: int, request_id: str) -> None:
        raise NotImplementedError


class Wallet(PaymentMethod):
    """Idempotent by request_id: replaying a charge is a no-op. This is the
    single most-probed edge case at payment firms (PhonePe, Razorpay, CRED)."""

    def __init__(self, balance_paise: int):
        self._balance_paise = balance_paise
        self._charged: dict[str, int] = {}      # request_id -> amount

    @property
    def balance_paise(self) -> int:
        return self._balance_paise

    def charge(self, amount_paise: int, request_id: str) -> None:
        if request_id in self._charged:         # idempotency guard
            return
        if amount_paise > self._balance_paise:
            raise PaymentError(
                f"insufficient balance: need {amount_paise}, "
                f"have {self._balance_paise}"
            )
        self._balance_paise -= amount_paise
        self._charged[request_id] = amount_paise


# ===========================================================================
# NOTIFICATIONS  (Observer)
# ===========================================================================

class Channel(ABC):
    """Observer. A new channel (WhatsApp) subclasses this and subscribes;
    nothing else changes."""

    @abstractmethod
    def notify(self, user: str, message: str) -> None:
        raise NotImplementedError


class SmsChannel(Channel):
    def __init__(self) -> None:
        self.sent: list[str] = []

    def notify(self, user: str, message: str) -> None:
        line = f"[SMS -> {user}] {message}"
        self.sent.append(line)
        print("    " + line)


class PushChannel(Channel):
    def __init__(self) -> None:
        self.sent: list[str] = []

    def notify(self, user: str, message: str) -> None:
        line = f"[PUSH -> {user}] {message}"
        self.sent.append(line)
        print("    " + line)


class EmailChannel(Channel):
    def __init__(self) -> None:
        self.sent: list[str] = []

    def notify(self, user: str, message: str) -> None:
        line = f"[EMAIL -> {user}] {message}"
        self.sent.append(line)
        print("    " + line)


class NotificationService:
    """Subject in the Observer pattern. Fan-out to all subscribed channels."""

    def __init__(self) -> None:
        self._channels: dict[DeliveryChannel, Channel] = {}

    def subscribe(self, kind: DeliveryChannel, channel: Channel) -> None:
        self._channels[kind] = channel

    def broadcast(self, user: str, message: str) -> None:
        for channel in self._channels.values():
            channel.notify(user, message)


# ===========================================================================
# ORDER LIFECYCLE  (State via transition table)
# ===========================================================================

class IllegalTransition(Exception):
    pass


# Allowed transitions. Extending the lifecycle = editing this table only.
_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.CREATED: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PACKED, OrderStatus.CANCELLED},
    OrderStatus.PACKED: {OrderStatus.OUT_FOR_DELIVERY, OrderStatus.CANCELLED},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),                # terminal
    OrderStatus.CANCELLED: set(),                # terminal
}


class Order:
    """Owns its lifecycle. Every legal transition emits an event via the
    injected NotificationService (Observer)."""

    def __init__(self, order_id: str, user: str, lines: dict[str, int],
                 amount_paise: int, notifier: NotificationService):
        self.order_id = order_id
        self.user = user
        self.lines = lines
        self.amount_paise = amount_paise
        self.status = OrderStatus.CREATED
        self.history: list[OrderStatus] = [OrderStatus.CREATED]
        self._notifier = notifier

    def transition_to(self, target: OrderStatus) -> None:
        if target not in _ALLOWED_TRANSITIONS[self.status]:
            raise IllegalTransition(
                f"{self.order_id}: cannot go {self.status.name} -> {target.name}"
            )
        self.status = target
        self.history.append(target)
        self._notifier.broadcast(
            self.user, f"Order {self.order_id} is now {target.name}"
        )


# ===========================================================================
# CHECKOUT SERVICE  (Facade -- orchestrates the whole flow)
# ===========================================================================

@dataclass
class CheckoutResult:
    order: Order
    offer_code: str
    discount_paise: int
    charged_paise: int


class CouponIneligible(Exception):
    pass


class CheckoutService:
    """Facade. place_order() is the single entry point that composes
    inventory reservation, the offer engine, payment, order creation and
    notifications -- with rollback (stock release) if payment fails."""

    def __init__(self, inventory: Inventory, offer_engine: OfferEngine,
                 notifier: NotificationService):
        self._inventory = inventory
        self._offers = offer_engine
        self._notifier = notifier
        self._seq = 0

    def _next_order_id(self) -> str:
        self._seq += 1
        return f"ORD-{self._seq:04d}"

    def place_order(self, user: str, cart: Cart, payment: PaymentMethod,
                    offers: list[Offer], request_id: str,
                    required_code: str | None = None) -> CheckoutResult:
        if cart.is_empty:
            raise ValueError("cannot checkout an empty cart")

        subtotal = cart.subtotal_paise()
        best = self._offers.best_offer(subtotal, offers)

        # If the customer demanded a specific code, enforce its eligibility.
        if required_code is not None:
            match = next((o for o in offers if o.code == required_code), None)
            if match is None or not match.is_eligible(subtotal):
                raise CouponIneligible(
                    f"coupon {required_code} not eligible for this cart"
                )
            best = match

        discount = best.discount_paise(subtotal) if best else 0
        payable = subtotal - discount

        # Reserve stock BEFORE charging; release it if the charge fails so
        # we never sell stock we couldn't collect payment for.
        self._inventory.reserve(cart.lines)
        try:
            payment.charge(payable, request_id)
        except PaymentError:
            self._inventory.release(cart.lines)
            raise

        order = Order(self._next_order_id(), user, cart.lines, payable, self._notifier)
        # Advance through the fulfilment happy path.
        order.transition_to(OrderStatus.CONFIRMED)

        return CheckoutResult(
            order=order,
            offer_code=best.code if best else "NONE",
            discount_paise=discount,
            charged_paise=payable,
        )


# ===========================================================================
# DEMO DRIVER
# ===========================================================================

def _rupees(paise: int) -> str:
    return f"Rs {paise / 100:.2f}"


def _build_world() -> tuple[Inventory, OfferEngine, NotificationService,
                            SmsChannel, PushChannel, EmailChannel]:
    inventory = Inventory()
    inventory.add_product(Product("MILK", "Amul Milk 1L", 6_000), qty=5)
    inventory.add_product(Product("BREAD", "Brown Bread", 4_500), qty=2)
    inventory.add_product(Product("EGGS", "Eggs (12)", 9_000), qty=10)

    offer_engine = OfferEngine()

    notifier = NotificationService()
    sms, push, email = SmsChannel(), PushChannel(), EmailChannel()
    notifier.subscribe(DeliveryChannel.SMS, sms)
    notifier.subscribe(DeliveryChannel.PUSH, push)
    notifier.subscribe(DeliveryChannel.EMAIL, email)

    return inventory, offer_engine, notifier, sms, push, email


def main() -> None:
    print("=" * 70)
    print("  PHASE 8 CAPSTONE: QUICK-COMMERCE CHECKOUT")
    print("=" * 70)

    inventory, offer_engine, notifier, sms, push, email = _build_world()
    service = CheckoutService(inventory, offer_engine, notifier)

    offers = [
        FlatOffer("FLAT100", amount_paise=10_000, min_order_paise=50_000),
        PercentOffer("SAVE20", percent=20, max_discount_paise=8_000,
                     min_order_paise=30_000),
        FreeDeliveryOffer("FREEDEL", delivery_fee_paise=3_000),
    ]

    # -----------------------------------------------------------------------
    # SCENARIO 1: happy path -- build cart, auto-pick best offer, pay, notify.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 1] End-to-end happy path")
    print("-" * 70)
    wallet = Wallet(balance_paise=100_000)          # Rs 1000
    cart = Cart(inventory).add("MILK", 2).add("EGGS", 3).add("BREAD", 1)
    subtotal = cart.subtotal_paise()                # 2*60 + 3*90 + 45 = 435.00
    print(f"  cart subtotal   : {_rupees(subtotal)}")

    result = service.place_order(
        user="asha", cart=cart, payment=wallet, offers=offers,
        request_id="req-1",
    )
    print(f"  best offer      : {result.offer_code} "
          f"(-{_rupees(result.discount_paise)})")
    print(f"  charged         : {_rupees(result.charged_paise)}")
    print(f"  wallet balance  : {_rupees(wallet.balance_paise)}")
    print(f"  order status    : {result.order.status.name}")

    assert subtotal == 43_500
    # Eligible offers at 43_500: FLAT100 (min 50000 -> INELIGIBLE),
    # SAVE20 (20% = 8700, capped 8000), FREEDEL (3000). Best = SAVE20 (8000).
    assert result.offer_code == "SAVE20"
    assert result.discount_paise == 8_000
    assert result.charged_paise == 35_500
    assert wallet.balance_paise == 64_500
    assert result.order.status is OrderStatus.CONFIRMED
    assert inventory.available("MILK") == 3          # 5 - 2 reserved

    # Drive the rest of the fulfilment lifecycle -> more notifications.
    print("  advancing lifecycle:")
    for target in (OrderStatus.PACKED, OrderStatus.OUT_FOR_DELIVERY,
                   OrderStatus.DELIVERED):
        result.order.transition_to(target)
    assert result.order.status is OrderStatus.DELIVERED
    assert result.order.history == [
        OrderStatus.CREATED, OrderStatus.CONFIRMED, OrderStatus.PACKED,
        OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED,
    ]
    # Observer fan-out: 4 transitions x 3 channels = 12 SMS/push/email each.
    assert len(sms.sent) == 4 and len(push.sent) == 4 and len(email.sent) == 4

    # Idempotency: replaying req-1 must NOT re-debit the wallet.
    wallet.charge(result.charged_paise, "req-1")
    assert wallet.balance_paise == 64_500
    print(f"  replay req-1    : wallet still {_rupees(wallet.balance_paise)} (idempotent)")

    # -----------------------------------------------------------------------
    # SCENARIO 2a: out-of-stock rejection -- BREAD has only 2 left.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 2a] Out-of-stock rejection")
    print("-" * 70)
    wallet2 = Wallet(balance_paise=100_000)
    bulk_cart = Cart(inventory).add("BREAD", 5)      # only 2 in stock
    rejected = False
    try:
        service.place_order(
            user="ravi", cart=bulk_cart, payment=wallet2, offers=offers,
            request_id="req-2",
        )
    except OutOfStock as exc:
        rejected = True
        print(f"  rejected        : {exc}")
    assert rejected
    assert wallet2.balance_paise == 100_000          # never charged
    assert inventory.available("BREAD") == 1         # untouched (1 left after S1)

    # -----------------------------------------------------------------------
    # SCENARIO 2b: coupon-ineligibility path -- demand FLAT100 on a small cart.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 2b] Coupon-ineligibility path")
    print("-" * 70)
    wallet3 = Wallet(balance_paise=100_000)
    small_cart = Cart(inventory).add("MILK", 1)      # Rs 60 < FLAT100 min Rs 500
    ineligible = False
    try:
        service.place_order(
            user="meena", cart=small_cart, payment=wallet3, offers=offers,
            request_id="req-3", required_code="FLAT100",
        )
    except CouponIneligible as exc:
        ineligible = True
        print(f"  rejected        : {exc}")
    assert ineligible
    assert wallet3.balance_paise == 100_000          # never charged
    assert inventory.available("MILK") == 3          # stock unchanged from S1

    # -----------------------------------------------------------------------
    # SCENARIO 2c: payment failure rolls back the stock reservation.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 2c] Payment failure -> stock rolled back")
    print("-" * 70)
    broke_wallet = Wallet(balance_paise=1_000)       # Rs 10, far too little
    eggs_cart = Cart(inventory).add("EGGS", 2)       # Rs 180
    before = inventory.available("EGGS")
    failed = False
    try:
        service.place_order(
            user="dev", cart=eggs_cart, payment=broke_wallet, offers=offers,
            request_id="req-4",
        )
    except PaymentError as exc:
        failed = True
        print(f"  rejected        : {exc}")
    assert failed
    assert inventory.available("EGGS") == before     # reservation released

    print("\n" + "=" * 70)
    print("  All capstone scenarios passed. Checkout composes: inventory +")
    print("  offer engine (Strategy) + wallet (idempotent) + order (State) +")
    print("  notifications (Observer), behind one CheckoutService facade.")
    print("=" * 70)


if __name__ == "__main__":
    main()
