"""Vending Machine — the canonical State pattern, with coin handling and real change-making.

Central abstraction: `MachineState`, an interface with one method per thing a customer can do.
`VendingMachine` holds no `if state == ...` anywhere; it delegates every request to the current
state object, and each state returns the state that should come next.

Patterns: State (Idle / MoneyInserted / Dispensing / OutOfStock as classes, not an enum),
Strategy (ChangeStrategy: greedy vs exact), Observer (Display and TransitionLog), Singleton-ish
stateless state instances, and a small Repository over the coin float.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import IntEnum
from typing import Iterable, Mapping

# ---------------------------------------------------------------------------
# Errors — one per thing the machine can refuse to do
# ---------------------------------------------------------------------------


class VendingError(Exception):
    """Base class for everything this machine refuses."""


class IllegalOperationError(VendingError):
    """The current state does not support this operation at all."""

    def __init__(self, state: str, operation: str) -> None:
        super().__init__(f"cannot {operation} while machine is {state}")
        self.state = state
        self.operation = operation


class UnknownSlotError(VendingError):
    """No such slot code on this machine."""


class SoldOutError(VendingError):
    """The selected slot is empty."""


class InsufficientFundsError(VendingError):
    """Balance does not cover the price."""

    def __init__(self, price: int, balance: int) -> None:
        super().__init__(f"need {price}c, only {balance}c inserted")
        self.price = price
        self.balance = balance
        self.shortfall = price - balance


class ExactChangeError(VendingError):
    """The purchase is affordable but the coin float cannot pay the change back."""


class InventoryError(VendingError):
    """Restocking beyond slot capacity, or configuring a nonsensical slot."""


# ---------------------------------------------------------------------------
# Money
# ---------------------------------------------------------------------------


class Coin(IntEnum):
    """Denominations in cents. IntEnum because arithmetic on money is the whole job here, and
    because sorting coins by value then falls out for free."""

    NICKEL = 5
    DIME = 10
    QUARTER = 25
    DOLLAR = 100

    @property
    def label(self) -> str:
        return self.name.lower()


CoinCount = dict[Coin, int]


def total_of(coins: Mapping[Coin, int]) -> int:
    return sum(int(coin) * count for coin, count in coins.items())


class CoinBank:
    """The float: how many of each coin the machine holds, and what it can pay out.

    Deliberately separate from `VendingMachine`. The machine decides *whether* to sell; the bank
    decides *whether the change is payable*, which is a different question with a real algorithm
    behind it — and the machine should not know which algorithm.
    """

    def __init__(self, strategy: "ChangeStrategy", initial: Mapping[Coin, int] | None = None) -> None:
        self._counts: CoinCount = {coin: 0 for coin in Coin}
        self._counts.update(dict(initial or {}))
        self._strategy = strategy

    @property
    def balance(self) -> int:
        return total_of(self._counts)

    def counts(self) -> CoinCount:
        return dict(self._counts)

    def deposit(self, coins: Mapping[Coin, int]) -> None:
        for coin, count in coins.items():
            self._counts[coin] += count

    def withdraw(self, coins: Mapping[Coin, int]) -> None:
        for coin, count in coins.items():
            if self._counts[coin] < count:
                raise ExactChangeError(f"float has {self._counts[coin]} {coin.label}, needs {count}")
            self._counts[coin] -= count

    def plan_change(self, amount: int) -> CoinCount | None:
        """Can this amount be paid from the float right now? Returns the coins, or None."""
        if amount == 0:
            return {}
        return self._strategy.make_change(amount, self.counts())

    def swap_strategy(self, strategy: "ChangeStrategy") -> None:
        """Change-making policy is a field, not a subclass, so an operator could flip it live."""
        self._strategy = strategy


# ---------------------------------------------------------------------------
# Change-making — the Strategy seam, and the one place with an actual algorithm
# ---------------------------------------------------------------------------


class ChangeStrategy(ABC):
    """Given an amount and the coins on hand, produce a payout or admit defeat."""

    @abstractmethod
    def make_change(self, amount: int, available: Mapping[Coin, int]) -> CoinCount | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class GreedyChangeStrategy(ChangeStrategy):
    """Largest coin first. Fast, obvious, and provably wrong for some floats — which is exactly
    why it is worth shipping alongside the correct one: it is the version most candidates write."""

    def make_change(self, amount: int, available: Mapping[Coin, int]) -> CoinCount | None:
        payout: CoinCount = {}
        remaining = amount
        for coin in sorted(Coin, reverse=True):
            take = min(remaining // int(coin), available.get(coin, 0))
            if take:
                payout[coin] = take
                remaining -= take * int(coin)
        return payout if remaining == 0 else None


class ExactChangeStrategy(ChangeStrategy):
    """Bounded coin-change by dynamic programming: minimises the number of coins paid out, and
    finds a solution whenever one exists.

    Cost is O(amount x sum(counts)) with a small constant. For a machine holding a few hundred
    coins and change under a dollar that is a few thousand operations — cheaper than the mechanical
    act of dropping a coin, so the greedy shortcut buys nothing real.
    """

    def make_change(self, amount: int, available: Mapping[Coin, int]) -> CoinCount | None:
        # plan[v] is the cheapest payout summing to v, or None if v is unreachable. Carrying the
        # whole payout rather than a back-pointer costs four dict entries per cell and removes an
        # entire class of bug: a back-pointer table can reconstruct a path that spends a coin the
        # float does not have, because the pointer was written before a later pass improved a
        # sub-solution. The plan is feasible by construction.
        plan: list[CoinCount | None] = [None] * (amount + 1)
        plan[0] = {}
        for coin in sorted(Coin, reverse=True):
            face = int(coin)
            # One 0/1 pass per physical coin, descending, so a single coin is never spent twice.
            for _ in range(available.get(coin, 0)):
                for value in range(amount, face - 1, -1):
                    prev = plan[value - face]
                    if prev is None:
                        continue
                    current = plan[value]
                    if current is None or sum(prev.values()) + 1 < sum(current.values()):
                        merged = dict(prev)
                        merged[coin] = merged.get(coin, 0) + 1
                        plan[value] = merged
        return plan[amount]


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Product:
    sku: str
    name: str
    price: int  # cents

    def __post_init__(self) -> None:
        if self.price <= 0 or self.price % 5 != 0:
            raise InventoryError(f"{self.name}: price must be a positive multiple of 5c")


@dataclass(slots=True)
class Slot:
    """A physical column. Capacity is real: you cannot restock a slot past what it holds."""

    code: str
    product: Product
    quantity: int = 0
    capacity: int = 10

    @property
    def empty(self) -> bool:
        return self.quantity == 0


class Inventory:
    """Slot codes to slots, plus the aggregate question the machine's state depends on."""

    def __init__(self, slots: Iterable[Slot] = ()) -> None:
        self._slots: dict[str, Slot] = {}
        for slot in slots:
            self.add_slot(slot)

    def add_slot(self, slot: Slot) -> None:
        if slot.code in self._slots:
            raise InventoryError(f"duplicate slot code {slot.code!r}")
        if slot.quantity > slot.capacity:
            raise InventoryError(f"slot {slot.code} over capacity")
        self._slots[slot.code] = slot

    def slot(self, code: str) -> Slot:
        try:
            return self._slots[code]
        except KeyError:
            raise UnknownSlotError(f"no slot {code!r}") from None

    def restock(self, code: str, count: int) -> int:
        slot = self.slot(code)
        if slot.quantity + count > slot.capacity:
            raise InventoryError(
                f"slot {code} holds {slot.capacity}; has {slot.quantity}, cannot add {count}"
            )
        slot.quantity += count
        return slot.quantity

    def take(self, code: str) -> Product:
        slot = self.slot(code)
        if slot.empty:
            raise SoldOutError(f"slot {code} ({slot.product.name}) is empty")
        slot.quantity -= 1
        return slot.product

    @property
    def is_empty(self) -> bool:
        return all(slot.empty for slot in self._slots.values())

    def available(self) -> list[Slot]:
        return [s for s in self._slots.values() if not s.empty]

    def __iter__(self):
        return iter(self._slots.values())


# ---------------------------------------------------------------------------
# Observers — the display and the audit log
# ---------------------------------------------------------------------------


class MachineListener(ABC):
    """Anything that wants to watch without being able to influence."""

    def on_transition(self, before: str, after: str, reason: str) -> None: ...

    def on_message(self, text: str) -> None: ...


class Display(MachineListener):
    """The LED strip. Keeps only the last line, like the real thing."""

    def __init__(self) -> None:
        self.text = "INSERT COIN"

    def on_transition(self, before: str, after: str, reason: str) -> None:
        self.text = {
            "Idle": "INSERT COIN",
            "MoneyInserted": "MAKE SELECTION",
            "Dispensing": "DISPENSING...",
            "OutOfStock": "OUT OF SERVICE",
        }.get(after, after.upper())

    def on_message(self, text: str) -> None:
        self.text = text


class TransitionLog(MachineListener):
    """The audit trail: every state change with the event that caused it."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str]] = []

    def on_transition(self, before: str, after: str, reason: str) -> None:
        self.entries.append((before, after, reason))

    def path(self) -> str:
        if not self.entries:
            return ""
        return " -> ".join([self.entries[0][0]] + [after for _, after, _ in self.entries])


# ---------------------------------------------------------------------------
# The State interface — one method per customer action, default = refuse
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Purchase:
    """What falls into the tray: the product, plus the coins returned with it."""

    product: Product
    change: CoinCount

    @property
    def change_value(self) -> int:
        return total_of(self.change)


class MachineState(ABC):
    """One class per state; one method per thing a customer can do.

    Every method defaults to refusing. A concrete state therefore overrides exactly the
    operations that are legal in it, and the set of overrides *is* the transition table — there is
    no separate table to keep in sync, and no way to silently permit an operation by forgetting a
    branch of an if-else. This is the entire reason to use classes here rather than an enum plus a
    dispatch dict: the compiler-visible surface of a state is its legal API.

    States are immutable and stateless, so one instance per state is shared by every machine. All
    mutable data — balance, selection, inventory — lives on the `VendingMachine` passed in.
    """

    #: Human-readable name, used by the transition log and the display.
    name: str = "State"

    # -- customer actions ---------------------------------------------------
    def insert_coin(self, machine: "VendingMachine", coin: Coin) -> "MachineState":
        raise IllegalOperationError(self.name, "insert a coin")

    def select(self, machine: "VendingMachine", code: str) -> "MachineState":
        raise IllegalOperationError(self.name, f"select {code}")

    def refund(self, machine: "VendingMachine") -> "MachineState":
        raise IllegalOperationError(self.name, "refund")

    # -- machine-internal actions ------------------------------------------
    def dispense(self, machine: "VendingMachine") -> "MachineState":
        raise IllegalOperationError(self.name, "dispense")

    def restocked(self, machine: "VendingMachine") -> "MachineState":
        """Called after inventory is added. Most states do not care."""
        return self

    # -- lifecycle hooks ----------------------------------------------------
    def on_enter(self, machine: "VendingMachine") -> None:
        """Runs inside the machine's lock, immediately after the transition is recorded."""

    def __repr__(self) -> str:
        return f"<{self.name}>"


# ---------------------------------------------------------------------------
# The four concrete states
# ---------------------------------------------------------------------------


class IdleState(MachineState):
    """Waiting for money. Selection is refused deliberately: this machine is coin-first, so there
    is no half-selected limbo state to reason about."""

    name = "Idle"

    def insert_coin(self, machine: "VendingMachine", coin: Coin) -> MachineState:
        machine._credit(coin)
        return MONEY_INSERTED

    def refund(self, machine: "VendingMachine") -> MachineState:
        # Pressing coin-return with nothing inserted is a no-op, not an error. Refusing it would
        # be technically defensible and would annoy every customer who ever pressed it twice.
        machine._notify_message("INSERT COIN")
        return self

    def restocked(self, machine: "VendingMachine") -> MachineState:
        return self


class MoneyInsertedState(MachineState):
    """Credit is on the machine. More coins accumulate; a selection is validated here.

    Validation order matters and is the interesting part: unknown slot, then sold out, then
    insufficient funds, then payable change. Each check is a different refusal with a different
    customer remedy, and collapsing them into one "cannot vend" is how you get a machine that eats
    money.
    """

    name = "MoneyInserted"

    def insert_coin(self, machine: "VendingMachine", coin: Coin) -> MachineState:
        machine._credit(coin)
        return self

    def select(self, machine: "VendingMachine", code: str) -> MachineState:
        slot = machine.inventory.slot(code)          # raises UnknownSlotError
        if slot.empty:
            raise SoldOutError(f"slot {code} ({slot.product.name}) is empty")
        if machine.balance < slot.product.price:
            raise InsufficientFundsError(slot.product.price, machine.balance)
        change_due = machine.balance - slot.product.price
        # Ask the bank *before* committing. The float already contains this customer's coins, so
        # the coins they just inserted are legitimately available to be handed back.
        if machine.bank.plan_change(change_due) is None:
            raise ExactChangeError(
                f"cannot pay {change_due}c change from the float; exact change required"
            )
        machine._select(code)
        return DISPENSING

    def refund(self, machine: "VendingMachine") -> MachineState:
        machine._return_credit()
        return IDLE


class DispensingState(MachineState):
    """A short-lived working state. It exists so that the window between 'sale committed' and
    'product in the tray' is a first-class thing the machine can be found in after a crash, rather
    than an invisible gap inside one method.

    Every customer action is refused here: pressing coin-return mid-drop must not produce both a
    refund and a product.
    """

    name = "Dispensing"

    def dispense(self, machine: "VendingMachine") -> MachineState:
        code = machine.selection
        assert code is not None, "Dispensing without a selection is a bug in the transition"
        slot = machine.inventory.slot(code)
        change_due = machine.balance - slot.product.price
        payout = machine.bank.plan_change(change_due)
        if payout is None:  # float moved under us; abort cleanly rather than half-vend
            machine._return_credit()
            return IDLE
        product = machine.inventory.take(code)
        machine.bank.withdraw(payout)
        machine._complete_sale(Purchase(product, payout))
        return OUT_OF_STOCK if machine.inventory.is_empty else IDLE


class OutOfStockState(MachineState):
    """Every slot is empty. Coins are rejected at the slot rather than swallowed, which is why
    `insert_coin` refuses instead of crediting: money you cannot spend is money the machine stole.
    """

    name = "OutOfStock"

    def refund(self, machine: "VendingMachine") -> MachineState:
        machine._return_credit()
        return self

    def restocked(self, machine: "VendingMachine") -> MachineState:
        return IDLE if not machine.inventory.is_empty else self


# Stateless, so one shared instance each. This is the Flyweight half of the State pattern and it
# is what keeps `machine._state = SOME_STATE` a pointer assignment rather than an allocation.
IDLE = IdleState()
MONEY_INSERTED = MoneyInsertedState()
DISPENSING = DispensingState()
OUT_OF_STOCK = OutOfStockState()


# ---------------------------------------------------------------------------
# The context
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class SaleRecord:
    sku: str
    price: int
    change: int


class VendingMachine:
    """The context object. Notice what is NOT here: any conditional on the current state.

    Every public method takes the lock, asks the current state to handle the request, and installs
    whatever state comes back. The lock is genuinely needed — a service technician restocking while
    a customer is mid-purchase mutates the same inventory — and it is an RLock because
    `_transition` runs `on_enter`, which may itself drive another transition.
    """

    def __init__(
        self,
        inventory: Inventory,
        bank: CoinBank,
        listeners: Iterable[MachineListener] = (),
    ) -> None:
        self.inventory = inventory
        self.bank = bank
        self._listeners = list(listeners)
        self._lock = threading.RLock()
        self._balance = 0
        self._inserted: CoinCount = {}
        self._selection: str | None = None
        self._tray: list[Purchase] = []
        self._returned: list[CoinCount] = []
        self.sales: list[SaleRecord] = []
        self._state: MachineState = OUT_OF_STOCK if inventory.is_empty else IDLE

    # -- read-only views ---------------------------------------------------
    @property
    def state_name(self) -> str:
        return self._state.name

    @property
    def balance(self) -> int:
        return self._balance

    @property
    def selection(self) -> str | None:
        return self._selection

    @property
    def tray(self) -> list[Purchase]:
        return list(self._tray)

    @property
    def coin_return(self) -> list[CoinCount]:
        return list(self._returned)

    # -- customer API ------------------------------------------------------
    def insert_coin(self, coin: Coin) -> None:
        with self._lock:
            self._transition(self._state.insert_coin(self, coin), f"insert {coin.label}")

    def insert(self, *coins: Coin) -> None:
        for coin in coins:
            self.insert_coin(coin)

    def select(self, code: str) -> Purchase:
        """Select, then immediately dispense. Two transitions, one call, because a customer
        experiences it as one action — but the intermediate state really exists and the demo
        inspects it via a listener."""
        with self._lock:
            self._transition(self._state.select(self, code), f"select {code}")
            self._transition(self._state.dispense(self), "dispense")
            return self._tray[-1]

    def refund(self) -> CoinCount:
        with self._lock:
            before = dict(self._inserted)
            self._transition(self._state.refund(self), "refund")
            return before if self._returned and self._returned[-1] == before else {}

    # -- operator API ------------------------------------------------------
    def restock(self, code: str, count: int) -> None:
        with self._lock:
            self.inventory.restock(code, count)
            self._transition(self._state.restocked(self), f"restock {code} x{count}")

    def load_float(self, coins: Mapping[Coin, int]) -> None:
        with self._lock:
            self.bank.deposit(coins)

    def collect_cash(self) -> int:
        """Operator empties the till. Leaves nothing behind, which is precisely how a machine ends
        up unable to make change — the demo shows that failure."""
        with self._lock:
            taken = self.bank.counts()
            self.bank.withdraw(taken)
            return total_of(taken)

    # -- internals the states call ----------------------------------------
    def _credit(self, coin: Coin) -> None:
        self._balance += int(coin)
        self._inserted[coin] = self._inserted.get(coin, 0) + 1
        self.bank.deposit({coin: 1})

    def _return_credit(self) -> None:
        """Give back exactly the coins that were inserted. Not 'an equivalent amount' — returning
        the same physical coins is both what the hardware does and what avoids draining the float
        for a customer who changed their mind."""
        if not self._inserted:
            return
        coins = dict(self._inserted)
        self.bank.withdraw(coins)
        self._returned.append(coins)
        self._balance = 0
        self._inserted = {}
        self._selection = None

    def _select(self, code: str) -> None:
        self._selection = code

    def _complete_sale(self, purchase: Purchase) -> None:
        self._tray.append(purchase)
        if purchase.change:
            self._returned.append(dict(purchase.change))
        self.sales.append(
            SaleRecord(purchase.product.sku, purchase.product.price, purchase.change_value)
        )
        self._balance = 0
        self._inserted = {}
        self._selection = None

    def _transition(self, nxt: MachineState, reason: str) -> None:
        before = self._state.name
        if nxt is not self._state:
            self._state = nxt
            for listener in self._listeners:
                listener.on_transition(before, nxt.name, reason)
            nxt.on_enter(self)

    def _notify_message(self, text: str) -> None:
        for listener in self._listeners:
            listener.on_message(text)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _build_machine(strategy: ChangeStrategy | None = None) -> tuple[VendingMachine, Display, TransitionLog]:
    inventory = Inventory([
        Slot("A1", Product("CH-01", "Chips", 70), quantity=2),
        Slot("A2", Product("CO-01", "Cola", 125), quantity=1),
        Slot("B1", Product("GM-01", "Gum", 35), quantity=1),
    ])
    bank = CoinBank(strategy or ExactChangeStrategy(),
                    {Coin.NICKEL: 4, Coin.DIME: 4, Coin.QUARTER: 4, Coin.DOLLAR: 1})
    display, log = Display(), TransitionLog()
    return VendingMachine(inventory, bank, [display, log]), display, log


def demo() -> None:
    machine, display, log = _build_machine()

    # --- 1. happy path: coin, coin, select, change -------------------------
    assert machine.state_name == "Idle" and display.text == "INSERT COIN"
    machine.insert(Coin.QUARTER, Coin.QUARTER, Coin.QUARTER)
    assert machine.state_name == "MoneyInserted" and machine.balance == 75
    print(f"inserted 3 quarters -> state={machine.state_name}, balance={machine.balance}c, "
          f"display={display.text!r}")

    purchase = machine.select("A1")
    assert purchase.product.name == "Chips"
    assert purchase.change_value == 5, purchase.change
    assert machine.balance == 0 and machine.state_name == "Idle"
    print(f"selected A1 -> {purchase.product.name} (70c), change {purchase.change_value}c as "
          f"{ {c.label: n for c, n in purchase.change.items()} }")
    print(f"  state path: {log.path()}")

    # --- 2. illegal operations are refused by the state, not by an if ------
    try:
        machine.select("A1")
        raise AssertionError("selecting with no money must be refused")
    except IllegalOperationError as exc:
        print(f"Idle refuses selection: {exc}")

    # --- 3. insufficient funds keeps the money and the state ---------------
    machine.insert(Coin.QUARTER)
    try:
        machine.select("A2")  # cola is 125c
        raise AssertionError("underfunded selection must be refused")
    except InsufficientFundsError as exc:
        assert exc.shortfall == 100
        print(f"underfunded: {exc} (shortfall {exc.shortfall}c) — credit retained, still "
              f"{machine.state_name}")
    assert machine.balance == 25 and machine.state_name == "MoneyInserted"

    # --- 4. refund returns the same coins that went in ---------------------
    returned = machine.refund()
    assert returned == {Coin.QUARTER: 1}, returned
    assert machine.balance == 0 and machine.state_name == "Idle"
    print(f"coin return: got back {[c.label for c in returned]}, state={machine.state_name}")

    # --- 5. sold out slot ---------------------------------------------------
    machine.insert(Coin.QUARTER, Coin.DIME)
    machine.select("B1")                      # last piece of gum
    assert machine.inventory.slot("B1").empty
    machine.insert(Coin.QUARTER, Coin.DIME)
    try:
        machine.select("B1")
        raise AssertionError("empty slot must be refused")
    except SoldOutError as exc:
        print(f"sold out: {exc} — money still on the machine ({machine.balance}c)")
    machine.refund()

    # --- 6. exact-change failure: affordable, but unpayable ----------------
    drained = machine.collect_cash()
    machine.load_float({Coin.DOLLAR: 2})      # only dollars left in the float
    machine.insert(Coin.DOLLAR)
    try:
        machine.select("A1")                  # 70c from a dollar needs 30c change
        raise AssertionError("unpayable change must block the sale")
    except ExactChangeError as exc:
        print(f"operator emptied {drained}c from the till; now: {exc}")
    assert machine.balance == 100, "the customer's dollar is untouched"
    refunded = machine.refund()
    assert refunded == {Coin.DOLLAR: 1}
    print(f"  refunded the dollar intact -> balance {machine.balance}c, state {machine.state_name}")

    # --- 7. greedy vs exact change: same float, different answer -----------
    float_on_hand = {Coin.QUARTER: 1, Coin.DIME: 3, Coin.NICKEL: 0, Coin.DOLLAR: 0}
    greedy, exact = GreedyChangeStrategy(), ExactChangeStrategy()
    assert greedy.make_change(30, float_on_hand) is None, "greedy takes the quarter and gets stuck"
    exact_plan = exact.make_change(30, float_on_hand)
    assert exact_plan == {Coin.DIME: 3}, exact_plan
    print(f"change-making: for 30c from {[(c.label, n) for c, n in float_on_hand.items() if n]}, "
          f"{greedy.name} fails, {exact.name} pays {[(c.label, n) for c, n in exact_plan.items()]}")

    # --- 8. that difference is a real lost sale ----------------------------
    greedy_machine, _, _ = _build_machine(GreedyChangeStrategy())
    greedy_machine.collect_cash()
    greedy_machine.load_float({Coin.QUARTER: 1, Coin.DIME: 3})
    greedy_machine.insert(Coin.DOLLAR)        # a dollar adds no small coins to the float
    try:
        greedy_machine.select("A1")           # 70c chips, 30c change owed
        raise AssertionError("greedy should have failed to pay 30c here")
    except ExactChangeError:
        print("greedy machine refuses a sale it could have made: 30c change, float = 1 quarter + 3 dimes")
    greedy_machine.bank.swap_strategy(ExactChangeStrategy())
    recovered = greedy_machine.select("A1")
    assert recovered.change == {Coin.DIME: 3}, recovered.change
    print(f"  swapping the strategy live rescues it: paid {recovered.change_value}c as "
          f"{[(c.label, n) for c, n in recovered.change.items()]}")

    # --- 9. draining the machine drives it to OutOfStock -------------------
    machine.load_float({Coin.NICKEL: 10, Coin.DIME: 10, Coin.QUARTER: 10})
    machine.insert(Coin.QUARTER, Coin.QUARTER, Coin.QUARTER)
    machine.select("A1")                      # last chips
    machine.insert(Coin.DOLLAR, Coin.QUARTER)
    machine.select("A2")                      # last cola
    assert machine.inventory.is_empty
    assert machine.state_name == "OutOfStock", machine.state_name
    assert display.text == "OUT OF SERVICE"
    print(f"last item vended -> state={machine.state_name}, display={display.text!r}")

    # --- 10. OutOfStock refuses coins rather than swallowing them ----------
    try:
        machine.insert_coin(Coin.QUARTER)
        raise AssertionError("an out-of-service machine must not take money")
    except IllegalOperationError as exc:
        print(f"out of service: {exc}")
    assert machine.balance == 0

    # --- 11. restocking is the way back -------------------------------------
    machine.restock("A1", 5)
    assert machine.state_name == "Idle" and display.text == "INSERT COIN"
    print(f"technician restocked A1 x5 -> state={machine.state_name}, display={display.text!r}")

    try:
        machine.restock("A1", 99)
        raise AssertionError("over-capacity restock must be refused")
    except InventoryError as exc:
        print(f"capacity enforced: {exc}")

    # --- 12. money in == money out, always ----------------------------------
    takings = sum(rec.price for rec in machine.sales)
    change_paid = sum(rec.change for rec in machine.sales)
    print(f"audit: {len(machine.sales)} sales worth {takings}c, {change_paid}c paid back as change")
    assert machine.balance == 0 and machine.selection is None
    print(f"transitions recorded: {len(log.entries)}")
    print("all vending machine invariants hold")


if __name__ == "__main__":
    demo()
