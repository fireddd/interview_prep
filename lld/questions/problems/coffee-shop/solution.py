"""
Coffee Shop Ordering — decorated drinks, an order state machine, and a barista work queue.

Central abstraction: `Beverage`, a recursive interface where every customisation is a `Condiment`
wrapping another beverage. Price, description, preparation time and the itemised receipt all fall
out of the same chain, and add-on prices read the cup size *through* the wrapper, so an oat milk
venti costs more than an oat milk tall without any of the classes knowing about each other.

Patterns: Decorator (condiments), Builder (fluent drink assembly), Flyweight (shared recipes),
State machine (order lifecycle), Strategy (queue policy), Producer/consumer (baristas).
Money is integer minor units; a cent is the atom and no price is ever a float.
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Callable, Iterable, Mapping

# Errors
# -----------------------------------------------------------------------------


class ShopError(Exception):
    """Base for every failure raised by this module."""


class CurrencyMismatchError(ShopError):
    """Arithmetic across two different currencies."""


class OrderStateError(ShopError):
    """An illegal order transition: collecting a drink nobody has made yet."""


class EmptyOrderError(ShopError):
    """An order placed with no items on it."""


class UnknownRecipeError(ShopError):
    """A drink the menu does not sell."""


class SizeUnavailableError(ShopError):
    """A recipe that is not offered in the requested cup size."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """Exact amount. `minor` is cents; 475 USD-minor is $4.75."""

    minor: int
    currency: str = "USD"

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise TypeError("Money.minor must be an int in minor units, never a float")

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor - other.minor, self.currency)

    def __mul__(self, count: int) -> Money:
        if not isinstance(count, int) or isinstance(count, bool):
            raise TypeError("multiply Money by an int quantity; use apply_rate for percentages")
        return Money(self.minor * count, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.minor < other.minor

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


ZERO = Money(0)


def apply_rate(amount: Money, rate: Decimal) -> Money:
    """The single place a Decimal rate becomes whole cents. Sales tax is the only user here."""
    cents = (Decimal(amount.minor) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Money(int(cents), amount.currency)


def sum_money(amounts: Iterable[Money]) -> Money:
    total = ZERO
    for amount in amounts:
        total = total + amount
    return total


# Cups and recipes
# -----------------------------------------------------------------------------


class Size(Enum):
    """Cup sizes, ordered, because add-on pricing scales with volume."""

    SHORT = 8
    TALL = 12
    GRANDE = 16
    VENTI = 20

    @property
    def ounces(self) -> int:
        return self.value

    def __str__(self) -> str:
        return self.name.lower()


@dataclass(frozen=True, slots=True)
class Recipe:
    """The immutable, shared definition of a base drink. One instance serves every order.

    A flyweight: thousands of drinks a day reference the same four recipe objects, and the only
    per-drink state is the cup size and the condiment chain wrapped around it.
    """

    name: str
    prices: Mapping[Size, Money]
    base_prep_seconds: int
    default_syrup_pumps: Mapping[Size, int] = field(default_factory=dict)

    def price_for(self, size: Size) -> Money:
        try:
            return self.prices[size]
        except KeyError:
            raise SizeUnavailableError(f"{self.name} is not sold as a {size}") from None


# The Beverage interface and its decorators
# -----------------------------------------------------------------------------


class Beverage(ABC):
    """A drink, priced and described. Condiments are beverages that wrap beverages.

    Every method is recursive down the chain, which is the whole point: a caller holding the
    outermost object gets the full price, the full description and the full prep time without
    knowing how many customisations are underneath.
    """

    @property
    @abstractmethod
    def size(self) -> Size:
        """Readable through the wrappers, so a condiment can price itself by cup size."""

    @abstractmethod
    def description(self) -> str: ...

    @abstractmethod
    def cost(self) -> Money: ...

    @abstractmethod
    def prep_seconds(self) -> int: ...

    @abstractmethod
    def resized(self, size: Size) -> Beverage:
        """Rebuild this drink at another size. Immutable, so it returns a new chain."""

    @abstractmethod
    def components(self) -> list[tuple[str, Money]]:
        """The itemised receipt: base first, then each add-on with its own surcharge."""


@dataclass(frozen=True)
class BaseDrink(Beverage):
    """A recipe poured into a cup. The innermost object in every chain."""

    recipe: Recipe
    cup: Size

    @property
    def size(self) -> Size:
        return self.cup

    def description(self) -> str:
        return f"{self.cup} {self.recipe.name}"

    def cost(self) -> Money:
        return self.recipe.price_for(self.cup)

    def prep_seconds(self) -> int:
        return self.recipe.base_prep_seconds

    def resized(self, size: Size) -> Beverage:
        return replace(self, cup=size)

    def components(self) -> list[tuple[str, Money]]:
        return [(self.description(), self.cost())]


@dataclass(frozen=True)
class Condiment(Beverage, ABC):
    """The decorator. Wraps a beverage, delegates size, adds a surcharge and a label.

    Subclasses implement two small methods; everything else — recursion, receipts, resizing — is
    inherited. That is the test of whether a decorator hierarchy is factored properly.
    """

    beverage: Beverage

    @property
    def size(self) -> Size:
        return self.beverage.size

    @abstractmethod
    def label(self) -> str: ...

    @abstractmethod
    def surcharge(self) -> Money: ...

    def extra_seconds(self) -> int:
        return 0

    def description(self) -> str:
        return f"{self.beverage.description()} + {self.label()}"

    def cost(self) -> Money:
        return self.beverage.cost() + self.surcharge()

    def prep_seconds(self) -> int:
        return self.beverage.prep_seconds() + self.extra_seconds()

    def resized(self, size: Size) -> Beverage:
        return replace(self, beverage=self.beverage.resized(size))

    def components(self) -> list[tuple[str, Money]]:
        return [*self.beverage.components(), (self.label(), self.surcharge())]


class MilkKind(Enum):
    """Dairy is included; alternatives are priced, and the upcharge scales with the cup."""

    WHOLE = ("whole milk", 0)
    SKIM = ("skim milk", 0)
    OAT = ("oat milk", 5)
    ALMOND = ("almond milk", 4)
    SOY = ("soy milk", 4)

    def __init__(self, label: str, cents_per_ounce: int) -> None:
        self.label_text = label
        self.cents_per_ounce = cents_per_ounce


@dataclass(frozen=True)
class MilkChoice(Condiment):
    """A milk substitution. Priced per ounce of cup, which is why size must be visible here."""

    kind: MilkKind = MilkKind.WHOLE

    def label(self) -> str:
        return self.kind.label_text

    def surcharge(self) -> Money:
        return Money(self.kind.cents_per_ounce * self.size.ounces)

    def extra_seconds(self) -> int:
        return 5 if self.kind is not MilkKind.WHOLE else 0


@dataclass(frozen=True)
class ExtraShot(Condiment):
    """Espresso shots. Flat price per shot, and real time on the machine."""

    shots: int = 1
    price_each: Money = Money(90)

    def __post_init__(self) -> None:
        if self.shots <= 0:
            raise ShopError("extra shots must be a positive count")

    def label(self) -> str:
        return f"{self.shots}x extra shot"

    def surcharge(self) -> Money:
        return self.price_each * self.shots

    def extra_seconds(self) -> int:
        return 12 * self.shots


@dataclass(frozen=True)
class Syrup(Condiment):
    """Flavoured syrup, charged per pump above the size's included pumps.

    This is the add-on that proves the decorator needs the size: a venti includes four pumps, a
    tall includes three, so the same "five pumps of vanilla" costs differently in each cup.
    """

    flavour: str = "vanilla"
    pumps: int = 0  # 0 means "however many this size includes"
    price_per_extra_pump: Money = Money(40)
    included_price: Money = Money(60)

    def _included(self) -> int:
        base = self.beverage
        while isinstance(base, Condiment):
            base = base.beverage
        assert isinstance(base, BaseDrink)
        return base.recipe.default_syrup_pumps.get(self.size, 3)

    def _pumps(self) -> int:
        return self.pumps if self.pumps > 0 else self._included()

    def label(self) -> str:
        return f"{self._pumps()} pump {self.flavour}"

    def surcharge(self) -> Money:
        extra = max(0, self._pumps() - self._included())
        return self.included_price + self.price_per_extra_pump * extra


@dataclass(frozen=True)
class WhippedCream(Condiment):
    """Flat-priced topping. The simplest possible decorator, kept to show the floor."""

    price: Money = Money(60)

    def label(self) -> str:
        return "whipped cream"

    def surcharge(self) -> Money:
        return self.price


@dataclass(frozen=True)
class Decaf(Condiment):
    """A free modifier that still changes the ticket. Not every customisation has a price."""

    def label(self) -> str:
        return "decaf"

    def surcharge(self) -> Money:
        return ZERO


# Menu and builder
# -----------------------------------------------------------------------------


class Menu:
    """The recipe catalogue and the entry point to the builder."""

    def __init__(self, recipes: Iterable[Recipe]) -> None:
        self._recipes = {recipe.name: recipe for recipe in recipes}

    def recipe(self, name: str) -> Recipe:
        try:
            return self._recipes[name]
        except KeyError:
            raise UnknownRecipeError(f"{name!r} is not on the menu") from None

    def order(self, name: str, size: Size = Size.TALL) -> DrinkBuilder:
        return DrinkBuilder(BaseDrink(self.recipe(name), size))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._recipes))

    @staticmethod
    def standard() -> Menu:
        pumps = {Size.SHORT: 2, Size.TALL: 3, Size.GRANDE: 4, Size.VENTI: 5}
        return Menu([
            Recipe("Espresso", {Size.SHORT: Money(2_25), Size.TALL: Money(2_75)}, 45, pumps),
            Recipe("Latte", {Size.TALL: Money(3_95), Size.GRANDE: Money(4_45),
                             Size.VENTI: Money(4_95)}, 75, pumps),
            Recipe("Drip Coffee", {Size.TALL: Money(2_45), Size.GRANDE: Money(2_75),
                                   Size.VENTI: Money(3_05)}, 20, pumps),
            Recipe("Cold Brew", {Size.GRANDE: Money(4_25), Size.VENTI: Money(4_75)}, 30, pumps),
        ])


class DrinkBuilder:
    """Fluent assembly of a condiment chain.

    A builder rather than a constructor argument list because the chain is open-ended: adding a
    new condiment is a new class and one method here, and callers never nest constructors by hand.
    """

    def __init__(self, drink: Beverage) -> None:
        self._drink = drink

    def with_milk(self, kind: MilkKind) -> DrinkBuilder:
        self._drink = MilkChoice(self._drink, kind)
        return self

    def with_shots(self, shots: int = 1) -> DrinkBuilder:
        self._drink = ExtraShot(self._drink, shots)
        return self

    def with_syrup(self, flavour: str, pumps: int = 0) -> DrinkBuilder:
        self._drink = Syrup(self._drink, flavour, pumps)
        return self

    def with_whipped_cream(self) -> DrinkBuilder:
        self._drink = WhippedCream(self._drink)
        return self

    def decaf(self) -> DrinkBuilder:
        self._drink = Decaf(self._drink)
        return self

    def build(self) -> Beverage:
        return self._drink


# Orders — the state machine
# -----------------------------------------------------------------------------


class Channel(Enum):
    IN_STORE = "in-store"
    MOBILE = "mobile"


class OrderState(Enum):
    DRAFT = "draft"
    PLACED = "placed"
    IN_PROGRESS = "in progress"
    READY = "ready"
    COLLECTED = "collected"
    CANCELLED = "cancelled"


_LEGAL: Mapping[OrderState, frozenset[OrderState]] = {
    OrderState.DRAFT: frozenset({OrderState.PLACED, OrderState.CANCELLED}),
    OrderState.PLACED: frozenset({OrderState.IN_PROGRESS, OrderState.CANCELLED}),
    # A drink already on the bar can still be abandoned, but the shop has paid for the milk.
    OrderState.IN_PROGRESS: frozenset({OrderState.READY, OrderState.CANCELLED}),
    OrderState.READY: frozenset({OrderState.COLLECTED}),
    OrderState.COLLECTED: frozenset(),
    OrderState.CANCELLED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class OrderItem:
    beverage: Beverage
    quantity: int = 1

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ShopError("quantity must be positive")

    @property
    def line_total(self) -> Money:
        return self.beverage.cost() * self.quantity


class Order:
    """One customer's order and its lifecycle.

    The state machine is a table, not a pile of booleans, so the illegal transitions are the ones
    the table does not list rather than the ones somebody remembered to guard. Each order carries
    its own lock: baristas finish drinks on worker threads while the till reads totals, and the
    outstanding-drink counter is the shared mutable state that decides when the order is READY.
    """

    def __init__(self, order_id: str, customer: str, channel: Channel = Channel.IN_STORE) -> None:
        self.id = order_id
        self.customer = customer
        self.channel = channel
        self._items: list[OrderItem] = []
        self._state = OrderState.DRAFT
        self._outstanding = 0
        self._history: list[tuple[OrderState, float]] = []
        self._lock = threading.RLock()

    # --- assembly ---------------------------------------------------------
    def add(self, beverage: Beverage, quantity: int = 1) -> Order:
        with self._lock:
            if self._state is not OrderState.DRAFT:
                raise OrderStateError(f"{self.id}: cannot add to an order that is {self._state.value}")
            self._items.append(OrderItem(beverage, quantity))
            return self

    @property
    def items(self) -> tuple[OrderItem, ...]:
        with self._lock:
            return tuple(self._items)

    @property
    def drink_count(self) -> int:
        return sum(item.quantity for item in self.items)

    # --- money ------------------------------------------------------------
    @property
    def subtotal(self) -> Money:
        return sum_money(item.line_total for item in self.items)

    def tax(self, rate: Decimal) -> Money:
        return apply_rate(self.subtotal, rate)

    def total(self, rate: Decimal) -> Money:
        return self.subtotal + self.tax(rate)

    # --- state ------------------------------------------------------------
    @property
    def state(self) -> OrderState:
        with self._lock:
            return self._state

    @property
    def history(self) -> tuple[tuple[OrderState, float], ...]:
        with self._lock:
            return tuple(self._history)

    def transition_to(self, new: OrderState, at: float) -> OrderState:
        with self._lock:
            if new not in _LEGAL[self._state]:
                raise OrderStateError(f"{self.id}: {self._state.value} -> {new.value} is not legal")
            self._state = new
            self._history.append((new, at))
            return new

    def place(self, at: float) -> Order:
        with self._lock:
            if not self._items:
                raise EmptyOrderError(f"{self.id} has no drinks on it")
            self.transition_to(OrderState.PLACED, at)
            self._outstanding = self.drink_count
            return self

    def begin_preparation(self, at: float) -> None:
        """Idempotent: the first barista to pick up any drink moves the whole order."""
        with self._lock:
            if self._state is OrderState.PLACED:
                self.transition_to(OrderState.IN_PROGRESS, at)

    def complete_one(self, at: float) -> bool:
        """Record one finished drink. Returns True when that was the last one.

        The decrement and the READY transition are one critical section. Two baristas finishing
        the last two drinks of an order at the same instant is exactly the race this prevents.
        """
        with self._lock:
            if self._state is OrderState.CANCELLED:
                return False
            self._outstanding -= 1
            if self._outstanding == 0:
                self.transition_to(OrderState.READY, at)
                return True
            return False

    def cancel(self, at: float) -> Order:
        with self._lock:
            self.transition_to(OrderState.CANCELLED, at)
            return self

    def collect(self, at: float) -> Order:
        with self._lock:
            self.transition_to(OrderState.COLLECTED, at)
            return self

    def __str__(self) -> str:
        return f"{self.id} ({self.customer}, {self.channel.value}) {self.state.value}"


# The work queue — the barista side
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ticket:
    """One drink for one barista to make. Orders are split so two baristas can share an order."""

    sequence: int
    order: Order
    beverage: Beverage

    @property
    def channel(self) -> Channel:
        return self.order.channel


class QueuePolicy(ABC):
    """How the next drink is chosen. The seam between a fair queue and a fast one."""

    @abstractmethod
    def key(self, ticket: Ticket) -> tuple[int, ...]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class FifoPolicy(QueuePolicy):
    """Strict arrival order. The fair default, and what customers watching the bar expect."""

    def key(self, ticket: Ticket) -> tuple[int, ...]:
        return (ticket.sequence,)


class MobileFirstPolicy(QueuePolicy):
    """Mobile pre-orders jump the queue, FIFO within each class.

    Defensible because the mobile customer already paid and is walking over; indefensible if it
    starves the person standing in front of you, which is the trade-off to name out loud.
    """

    def key(self, ticket: Ticket) -> tuple[int, ...]:
        return (0 if ticket.channel is Channel.MOBILE else 1, ticket.sequence)


class ShortestDrinkFirstPolicy(QueuePolicy):
    """Shortest job first: maximises throughput, starves the elaborate drink at the back."""

    def key(self, ticket: Ticket) -> tuple[int, ...]:
        return (ticket.beverage.prep_seconds(), ticket.sequence)


class WorkQueue:
    """A blocking priority queue of tickets, ordered by an injected policy.

    Classic producer/consumer: the till pushes, baristas pop, and a `Condition` handles the wait.
    The heap key comes from the policy, with the sequence number as a tie-break so ordering is
    total and two tickets are never compared by object identity.
    """

    def __init__(self, policy: QueuePolicy | None = None) -> None:
        self._policy = policy or FifoPolicy()
        self._heap: list[tuple[tuple[int, ...], int, Ticket]] = []
        self._condition = threading.Condition()
        self._closed = False

    def put(self, ticket: Ticket) -> None:
        with self._condition:
            if self._closed:
                raise ShopError("queue is closed")
            heapq.heappush(self._heap, (self._policy.key(ticket), ticket.sequence, ticket))
            self._condition.notify()

    def take(self) -> Ticket | None:
        """Block until a ticket is available; return None once the queue is closed and drained."""
        with self._condition:
            while not self._heap and not self._closed:
                self._condition.wait()
            if not self._heap:
                return None
            return heapq.heappop(self._heap)[2]

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    def __len__(self) -> int:
        with self._condition:
            return len(self._heap)


@dataclass
class BaristaStats:
    made: int = 0
    discarded: int = 0
    seconds_worked: int = 0


class Barista(threading.Thread):
    """A consumer. Pulls tickets, moves the order through its states, records the work.

    Preparation time is accumulated rather than slept: the simulation is deterministic and the
    whole demo runs in milliseconds, while the numbers a real shop would care about — drinks made
    per barista, seconds of machine time — are still exact.
    """

    def __init__(
        self, name: str, queue: WorkQueue, clock: Callable[[], float], pace: float = 0.0
    ) -> None:
        super().__init__(name=name, daemon=True)
        self._queue = queue
        self._clock = clock
        self._pace = pace  # real seconds slept per drink, only so the demo interleaves
        self.stats = BaristaStats()

    def run(self) -> None:
        while True:
            ticket = self._queue.take()
            if ticket is None:
                return
            self._make(ticket)

    def _make(self, ticket: Ticket) -> None:
        order = ticket.order
        if order.state is OrderState.CANCELLED:
            # Cancellation cannot reach into the heap, so the check happens here instead.
            self.stats.discarded += 1
            return
        order.begin_preparation(self._clock())
        if self._pace:
            time.sleep(self._pace)
        self.stats.made += 1
        self.stats.seconds_worked += ticket.beverage.prep_seconds()
        order.complete_one(self._clock())


class CoffeeShop:
    """The facade: menu, tax rate, the queue, and the baristas working it."""

    def __init__(
        self,
        menu: Menu,
        tax_rate: Decimal = Decimal("0.0875"),
        policy: QueuePolicy | None = None,
        baristas: int = 2,
        clock: Callable[[], float] = lambda: 0.0,
        pace: float = 0.0,
    ) -> None:
        self.menu = menu
        self.tax_rate = tax_rate
        self.queue = WorkQueue(policy)
        self._clock = clock
        self._orders: dict[str, Order] = {}
        self._sequence = itertools.count(1)
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.baristas = [
            Barista(f"barista-{i + 1}", self.queue, clock, pace) for i in range(baristas)
        ]

    def open(self) -> CoffeeShop:
        for barista in self.baristas:
            barista.start()
        return self

    def new_order(self, customer: str, channel: Channel = Channel.IN_STORE) -> Order:
        with self._lock:
            order = Order(f"ORD-{next(self._ids):03d}", customer, channel)
            self._orders[order.id] = order
            return order

    def place(self, order: Order) -> Order:
        """Place the order and fan it out into one ticket per drink."""
        order.place(self._clock())
        for item in order.items:
            for _ in range(item.quantity):
                with self._lock:
                    sequence = next(self._sequence)
                self.queue.put(Ticket(sequence, order, item.beverage))
        return order

    def receipt(self, order: Order) -> str:
        lines = [f"{order.id}  {order.customer}  ({order.channel.value})"]
        for item in order.items:
            lines.append(f"  {item.quantity} x {item.beverage.description()}")
            for label, amount in item.beverage.components():
                lines.append(f"      {label:<34} {amount:>7}")
            lines.append(f"      {'line total':<34} {item.line_total:>7}")
        lines.append(f"  {'subtotal':<38} {order.subtotal:>7}")
        lines.append(f"  {'tax':<38} {order.tax(self.tax_rate):>7}")
        lines.append(f"  {'total':<38} {order.total(self.tax_rate):>7}")
        return "\n".join(lines)

    def close(self) -> None:
        self.queue.close()
        for barista in self.baristas:
            barista.join(timeout=5.0)

    @property
    def orders(self) -> tuple[Order, ...]:
        with self._lock:
            return tuple(self._orders.values())


# Demo
# -----------------------------------------------------------------------------


def demo() -> None:
    menu = Menu.standard()
    print(f"menu: {', '.join(menu.names)}")

    # --- 1. a decorated drink prices itself component by component -------------
    latte = (
        menu.order("Latte", Size.GRANDE)
        .with_milk(MilkKind.OAT)
        .with_shots(2)
        .with_syrup("vanilla", pumps=6)
        .with_whipped_cream()
        .build()
    )
    print(f"\n{latte.description()} = {latte.cost()}")
    for label, amount in latte.components():
        print(f"    {label:<34} {amount:>7}")
    expected = sum_money(amount for _label, amount in latte.components())
    assert latte.cost() == expected, (latte.cost(), expected)
    assert latte.cost() == Money(4_45) + Money(80) + Money(1_80) + Money(1_40) + Money(60)
    assert latte.prep_seconds() == 75 + 5 + 24, latte.prep_seconds()

    # --- 2. add-ons price by cup size, through the wrappers --------------------
    venti = latte.resized(Size.VENTI)
    tall_milk = MilkChoice(BaseDrink(menu.recipe("Latte"), Size.TALL), MilkKind.OAT).surcharge()
    venti_milk = MilkChoice(BaseDrink(menu.recipe("Latte"), Size.VENTI), MilkKind.OAT).surcharge()
    assert latte.cost() < venti.cost() and tall_milk < venti_milk
    print(f"resized to venti: {venti.cost()} (oat milk alone goes {tall_milk} -> {venti_milk})")

    # --- 3. decorator order does not change the price --------------------------
    reordered = (
        menu.order("Latte", Size.GRANDE)
        .with_whipped_cream()
        .with_syrup("vanilla", pumps=6)
        .with_shots(2)
        .with_milk(MilkKind.OAT)
        .build()
    )
    assert reordered.cost() == latte.cost(), "surcharges must be commutative"
    print(f"same customisations applied in reverse order: {reordered.cost()} (identical)")

    # --- 4. a free modifier still shows on the ticket --------------------------
    decaf = menu.order("Drip Coffee", Size.TALL).decaf().build()
    assert decaf.cost() == menu.recipe("Drip Coffee").price_for(Size.TALL)
    print(f"{decaf.description()} = {decaf.cost()} (a modifier with no surcharge)")

    # --- 5. a size the recipe does not offer -----------------------------------
    try:
        menu.order("Cold Brew", Size.SHORT).build().cost()
        raise AssertionError("cold brew is not sold short")
    except SizeUnavailableError as exc:
        print(f"refused: {exc}")

    # --- 6. an order, its receipt and its lifecycle -----------------------------
    shop = CoffeeShop(menu, policy=MobileFirstPolicy(), baristas=2)
    order = shop.new_order("Priya", Channel.MOBILE)
    order.add(latte).add(menu.order("Espresso", Size.SHORT).with_shots(1).build(), quantity=2)
    print()
    print(shop.receipt(order))
    assert order.total(shop.tax_rate) == order.subtotal + order.tax(shop.tax_rate)

    shop.open()
    shop.place(order)
    assert order.state in {OrderState.PLACED, OrderState.IN_PROGRESS, OrderState.READY}

    # --- 7. illegal transitions are refused ------------------------------------
    try:
        order.add(decaf)
        raise AssertionError("a placed order is not editable")
    except OrderStateError as exc:
        print(f"\nstate machine: {exc}")
    empty = shop.new_order("Nobody")
    try:
        empty.place(0.0)
        raise AssertionError("an empty order cannot be placed")
    except EmptyOrderError as exc:
        print(f"state machine: {exc}")

    # --- 8. the queue is drained and the order becomes READY -------------------
    shop.close()
    assert order.state is OrderState.READY, order.state
    order.collect(0.0)
    assert order.state is OrderState.COLLECTED
    try:
        order.cancel(0.0)
        raise AssertionError("a collected order cannot be cancelled")
    except OrderStateError as exc:
        print(f"state machine: {exc}")
    print(f"lifecycle: {' -> '.join(state.value for state, _at in order.history)}")

    # --- 9. queue policies, drained single-threaded so the order is exact ------
    def tickets_for(policy: QueuePolicy) -> list[str]:
        queue = WorkQueue(policy)
        bench = CoffeeShop(menu, baristas=0)
        walk_in = bench.new_order("Sam", Channel.IN_STORE)
        walk_in.add(menu.order("Latte", Size.VENTI).with_shots(2).build())
        mobile = bench.new_order("Ada", Channel.MOBILE)
        mobile.add(menu.order("Drip Coffee", Size.TALL).build())
        walk_in.place(0.0)
        mobile.place(0.0)
        queue.put(Ticket(1, walk_in, walk_in.items[0].beverage))
        queue.put(Ticket(2, mobile, mobile.items[0].beverage))
        drained: list[str] = []
        queue.close()
        while (ticket := queue.take()) is not None:
            drained.append(f"{ticket.order.customer}")
        return drained

    assert tickets_for(FifoPolicy()) == ["Sam", "Ada"]
    assert tickets_for(MobileFirstPolicy()) == ["Ada", "Sam"]
    assert tickets_for(ShortestDrinkFirstPolicy()) == ["Ada", "Sam"]
    print(f"\nqueue policy: fifo -> {tickets_for(FifoPolicy())}, "
          f"mobile-first -> {tickets_for(MobileFirstPolicy())}")

    # --- 10. a morning rush across three baristas ------------------------------
    # Orders are queued before the baristas start, so the cancelled order is provably still on
    # the queue when it is cancelled — otherwise the demo would race its own assertion.
    rush = CoffeeShop(menu, policy=FifoPolicy(), baristas=3, pace=0.001)
    orders = []
    for index in range(12):
        channel = Channel.MOBILE if index % 3 == 0 else Channel.IN_STORE
        placed = rush.new_order(f"cust-{index:02d}", channel)
        placed.add(menu.order("Latte", Size.GRANDE).with_milk(MilkKind.OAT).build(), quantity=2)
        placed.add(menu.order("Drip Coffee", Size.VENTI).build())
        orders.append(rush.place(placed))
    cancelled = rush.new_order("cust-99", Channel.MOBILE)
    cancelled.add(menu.order("Espresso", Size.TALL).build(), quantity=4)
    rush.place(cancelled)
    cancelled.cancel(0.0)
    assert len(rush.queue) == 40, len(rush.queue)
    rush.open()
    rush.close()

    made = sum(b.stats.made for b in rush.baristas)
    discarded = sum(b.stats.discarded for b in rush.baristas)
    expected_drinks = sum(o.drink_count for o in orders)
    assert all(o.state is OrderState.READY for o in orders), [str(o) for o in orders]
    assert made == expected_drinks, (made, expected_drinks)
    assert discarded == cancelled.drink_count, (discarded, cancelled.drink_count)
    assert len(rush.queue) == 0, "the queue must drain completely"
    print(f"rush: {len(orders)} orders / {expected_drinks} drinks across "
          f"{len(rush.baristas)} baristas, all READY; {discarded} tickets for the "
          f"cancelled order were discarded unmade")
    for barista in rush.baristas:
        print(f"    {barista.name}: {barista.stats.made} drinks, "
              f"{barista.stats.seconds_worked}s of bar time, "
              f"{barista.stats.discarded} discarded")
    assert sum(b.stats.seconds_worked for b in rush.baristas) == sum(
        item.beverage.prep_seconds() * item.quantity for o in orders for item in o.items
    ), "accumulated bar time must equal the sum of the recipes"

    print("all coffee shop invariants hold")


if __name__ == "__main__":
    demo()
