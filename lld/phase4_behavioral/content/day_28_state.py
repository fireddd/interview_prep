"""
=============================================================================
MODULE 4.5: State Pattern
=============================================================================

INTENT: Allow an object to alter its behavior when its internal state
        changes. The object will appear to change its class.

ANALOGY: A traffic light — it behaves differently based on its current
         state (Red → Green → Yellow → Red), but it's the same light.

WHEN TO USE:
  - Object behavior depends on its state and changes at runtime
  - Methods have complex conditional logic based on state
  - You have a clear state machine (vending machine, order, connection)

=============================================================================
1. THE PROBLEM — State-Based Conditionals
=============================================================================
"""


# ❌ Every method checks state with if/elif
class DocumentBad:
    def __init__(self):
        self.state = "draft"

    def publish(self):
        if self.state == "draft":
            self.state = "review"
        elif self.state == "review":
            self.state = "published"
        elif self.state == "published":
            print("Already published")
        # Adding a new state? Modify EVERY method!

    def reject(self):
        if self.state == "draft":
            print("Can't reject draft")
        elif self.state == "review":
            self.state = "draft"
        elif self.state == "published":
            print("Can't reject published")


"""
=============================================================================
2. STATE PATTERN — Encapsulate State as Objects
=============================================================================
"""

from abc import ABC, abstractmethod


class DocumentState(ABC):
    @abstractmethod
    def publish(self, doc: "Document") -> str: pass

    @abstractmethod
    def reject(self, doc: "Document") -> str: pass

    @abstractmethod
    def name(self) -> str: pass


class DraftState(DocumentState):
    def publish(self, doc):
        doc.set_state(ReviewState())
        return "Draft → Review"

    def reject(self, doc):
        return "Cannot reject a draft"

    def name(self):
        return "Draft"


class ReviewState(DocumentState):
    def publish(self, doc):
        doc.set_state(PublishedState())
        return "Review → Published"

    def reject(self, doc):
        doc.set_state(DraftState())
        return "Review → Draft (rejected)"

    def name(self):
        return "Review"


class PublishedState(DocumentState):
    def publish(self, doc):
        return "Already published"

    def reject(self, doc):
        return "Cannot reject published document"

    def name(self):
        return "Published"


class Document:
    """Context: delegates behavior to current state."""
    def __init__(self):
        self._state: DocumentState = DraftState()

    def set_state(self, state: DocumentState):
        self._state = state

    @property
    def state_name(self):
        return self._state.name()

    def publish(self):
        return self._state.publish(self)

    def reject(self):
        return self._state.reject(self)


"""
Adding a new state (e.g., "Archived"):
  1. Create ArchivedState class
  2. Define its publish() and reject() behavior
  3. Add transitions TO it from other states
  No changes to Document or existing states!


=============================================================================
2b. TWO DESIGN QUESTIONS EVERY STATE MACHINE MUST ANSWER
=============================================================================

Once you write more than one State pattern you hit two forks in the road.
Neither has a universally "right" answer — but you must pick deliberately,
because the wrong pick shows up as either scattered logic or corrupted state.

-----------------------------------------------------------------------------
QUESTION 1 — WHO OWNS THE TRANSITIONS: the state or the context?
-----------------------------------------------------------------------------

WHY IT MATTERS — a transition is "given event E in state A, go to state B."
Someone has to encode that graph, and where you put it decides what's easy to
change later.

  (a) STATE-OWNED (what we do above): the current state decides the next one
      and installs it — `DraftState.publish()` calls `doc.set_state(ReviewState())`.
      The transition graph lives DISTRIBUTED across the state classes.
      + Adding a state changes only that state's neighbours (OCP-friendly);
        the context stays dumb — it just forwards `self._state.publish(self)`.
      − The full graph is nowhere in one place; each state hard-codes the NAMES
        of its successors, so states are coupled to their siblings (this is the
        very sibling-awareness that separates State from Strategy — see day_24).

  (b) CONTEXT-OWNED (the SimpleStateMachine dict in section 4): the state
      objects/labels are dumb data; a central table in the CONTEXT maps
      (state, event) → next_state and the context performs the swap.
      + The whole graph is readable in ONE place; states don't know each other.
      − The context grows a big transition table and re-centralises the logic
        the pattern was meant to distribute; per-state BEHAVIOUR still has to
        live somewhere.

Rule of thumb: rich per-state behaviour → state-owned classes; a mostly-
mechanical graph with little behaviour → a context-owned table (or a library).

-----------------------------------------------------------------------------
QUESTION 2 — SHARED SINGLETON STATES, or a FRESH state object per context?
-----------------------------------------------------------------------------

Notice that above we write `doc.set_state(ReviewState())` — a NEW ReviewState
every transition. Is that wasteful? Could we share ONE ReviewState instance
across every document? The answer hinges entirely on whether a state holds data.

  - STATELESS states (like DraftState/ReviewState here — they store NOTHING;
    every method takes `doc` and reads/writes state THROUGH it) can safely be
    SHARED SINGLETONS. One `_REVIEW = ReviewState()` reused by a million
    documents is fine: there is no per-document data on the state to collide,
    so the objects are pure behaviour, interchangeable like flyweights. This
    saves allocations in hot state machines.

  - STATEFUL states — a state that stores per-context data on ITSELF (e.g. a
    `HasMoneyState` that kept the coin balance as `self._balance` instead of on
    the machine) MUST be per-instance. Share one such object across two
    machines and their balances stomp each other — a classic aliasing bug.

THE TRADE-OFF, stated plainly: singletons cost less memory but FORBID storing
any per-context data on the state (all mutable data must live on the context
and be passed in). Per-instance states are always correct but allocate on every
transition. The clean discipline — and why the states above take `doc`/`machine`
as a parameter — is to keep state objects STATELESS and hang all mutable data on
the context; then sharing is a free optimisation you can add whenever you want.


=============================================================================
3. REAL-WORLD: Vending Machine
=============================================================================
"""


class VendingState(ABC):
    @abstractmethod
    def insert_coin(self, machine: "VendingMachine") -> str: pass
    @abstractmethod
    def select_product(self, machine: "VendingMachine", product: str) -> str: pass
    @abstractmethod
    def dispense(self, machine: "VendingMachine") -> str: pass


class IdleState(VendingState):
    def insert_coin(self, machine):
        machine._balance += 1.00
        machine.set_state(HasMoneyState())
        return f"Coin inserted. Balance: ${machine._balance:.2f}"

    def select_product(self, machine, product):
        return "Please insert a coin first"

    def dispense(self, machine):
        return "Please insert a coin first"


class HasMoneyState(VendingState):
    def insert_coin(self, machine):
        machine._balance += 1.00
        return f"Another coin. Balance: ${machine._balance:.2f}"

    def select_product(self, machine, product):
        price = machine._products.get(product, 0)
        if price == 0:
            return f"Unknown product: {product}"
        if machine._balance < price:
            return f"Not enough money. Need ${price:.2f}, have ${machine._balance:.2f}"
        machine._selected = product
        machine.set_state(DispensingState())
        return f"Selected: {product} (${price:.2f})"

    def dispense(self, machine):
        return "Please select a product first"


class DispensingState(VendingState):
    def insert_coin(self, machine):
        return "Please wait, dispensing..."

    def select_product(self, machine, product):
        return "Please wait, dispensing..."

    def dispense(self, machine):
        product = machine._selected
        price = machine._products[product]
        machine._balance -= price
        change = machine._balance
        machine._balance = 0
        machine._selected = None
        machine.set_state(IdleState())
        result = f"🎁 Dispensed: {product}"
        if change > 0:
            result += f" (change: ${change:.2f})"
        return result


class VendingMachine:
    def __init__(self):
        self._state: VendingState = IdleState()
        self._balance = 0.0
        self._selected = None
        self._products = {"Cola": 1.50, "Chips": 1.00, "Water": 0.75}

    def set_state(self, state: VendingState):
        self._state = state

    def insert_coin(self):
        return self._state.insert_coin(self)

    def select_product(self, product: str):
        return self._state.select_product(self, product)

    def dispense(self):
        return self._state.dispense(self)


"""
=============================================================================
4. PYTHONIC STATE — Dict of Functions
=============================================================================

For simple state machines, a dict mapping states to behavior works:
"""


class SimpleStateMachine:
    def __init__(self):
        self._state = "idle"
        self._transitions = {
            "idle": {"start": "running", "stop": None},
            "running": {"pause": "paused", "stop": "idle"},
            "paused": {"resume": "running", "stop": "idle"},
        }

    def trigger(self, event: str) -> str:
        transitions = self._transitions.get(self._state, {})
        next_state = transitions.get(event)
        if next_state is None:
            return f"Cannot '{event}' from state '{self._state}'"
        old = self._state
        self._state = next_state
        return f"{old} → {next_state}"

    @property
    def state(self):
        return self._state


"""
=============================================================================
5. STATE vs STRATEGY
=============================================================================

| Aspect     | State                          | Strategy              |
|------------|-------------------------------|-----------------------|
| Intent     | Behavior changes with state   | Swap algorithms       |
| Who decides| State objects decide transitions| Client sets strategy |
| Awareness  | States know about each other  | Strategies are independent|
| Changes    | Automatic (state transitions) | Manual (client swaps) |

State: "I change my own behavior based on internal state"
Strategy: "The client tells me which algorithm to use"


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. State pattern eliminates complex state-based conditionals
2. Each state is a separate class with its own behavior
3. States handle transitions themselves (or the context does)
4. Adding new states doesn't change existing code (OCP)
5. Pythonic: dict-based state machines for simple cases
6. Use for: vending machines, document workflows, network connections, games
"""

if __name__ == "__main__":
    print("=== Document State Machine ===")
    doc = Document()
    print(f"  State: {doc.state_name}")
    print(f"  {doc.publish()}")
    print(f"  State: {doc.state_name}")
    print(f"  {doc.reject()}")
    print(f"  State: {doc.state_name}")
    print(f"  {doc.publish()}")
    print(f"  {doc.publish()}")
    print(f"  State: {doc.state_name}")

    print("\n=== Vending Machine ===")
    vm = VendingMachine()
    print(f"  {vm.select_product('Cola')}")
    print(f"  {vm.insert_coin()}")
    print(f"  {vm.insert_coin()}")
    print(f"  {vm.select_product('Cola')}")
    print(f"  {vm.dispense()}")

    print("\n=== Simple State Machine ===")
    sm = SimpleStateMachine()
    for event in ["start", "pause", "resume", "stop", "stop"]:
        result = sm.trigger(event)
        print(f"  {event}: {result}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- State: an object alters behavior when its
#   internal state changes, as if it changed class
#   https://refactoring.guru/design-patterns/state
# - SourceMaking -- State: state objects vs a giant switch statement
#   https://sourcemaking.com/design_patterns/state
# - GoF, "Design Patterns" -- State chapter (no stable URL)
# =============================================================================
