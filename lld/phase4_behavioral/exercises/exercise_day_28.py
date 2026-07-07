"""
Module 4.5: State Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the State pattern do?
# A) Saves object state to disk
# B) Allows an object to change behavior when its internal state changes
# C) Creates state machines
# D) Manages global state

# Q2: How does State differ from Strategy?
# A) They're identical
# B) State transitions happen internally; Strategy is selected externally
# C) Strategy manages state
# D) State encapsulates algorithms

# Q3: What triggers state transitions?
# A) External configuration only
# B) Actions on the context object that cause the state to change itself
# C) Random events
# D) Timers only

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — State changes object behavior based on internal state
# Q2: B — State transitions internally; Strategy is externally selected
# Q3: B — Actions on the context trigger state transitions


# ============================================================================
# EXERCISE 1: Document Workflow (Draft → Moderation → Published)
# ============================================================================
# Task: Build a document workflow:
#   - States: Draft, Moderation, Published
#   - Draft: can edit, can submit (→ Moderation)
#   - Moderation: can approve (→ Published), can reject (→ Draft)
#   - Published: can unpublish (→ Draft), cannot edit
#   - Each state handles the same methods differently

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class DocumentState(ABC):
    def __init__(self, document):
        self._document = document

    @abstractmethod
    def edit(self, content):
        pass

    @abstractmethod
    def submit(self):
        pass

    @abstractmethod
    def approve(self):
        pass

    @abstractmethod
    def reject(self):
        pass

    @abstractmethod
    def unpublish(self):
        pass


class DraftState(DocumentState):
    def edit(self, content):
        self._document.content = content
        return "Content updated"

    def submit(self):
        self._document.state = ModerationState(self._document)
        return "Submitted for moderation"

    def approve(self):
        return "Cannot approve a draft — submit first"

    def reject(self):
        return "Cannot reject a draft"

    def unpublish(self):
        return "Already in draft"

    def __str__(self):
        return "Draft"


class ModerationState(DocumentState):
    def edit(self, content):
        return "Cannot edit during moderation"

    def submit(self):
        return "Already submitted"

    def approve(self):
        self._document.state = PublishedState(self._document)
        return "Approved and published!"

    def reject(self):
        self._document.state = DraftState(self._document)
        return "Rejected — back to draft"

    def unpublish(self):
        return "Not published yet"

    def __str__(self):
        return "Moderation"


class PublishedState(DocumentState):
    def edit(self, content):
        return "Cannot edit published document"

    def submit(self):
        return "Already published"

    def approve(self):
        return "Already approved"

    def reject(self):
        return "Cannot reject published document"

    def unpublish(self):
        self._document.state = DraftState(self._document)
        return "Unpublished — back to draft"

    def __str__(self):
        return "Published"


class DocumentWorkflow:
    def __init__(self, title):
        self.title = title
        self.content = ""
        self.state = DraftState(self)

    def edit(self, content):
        return self.state.edit(content)

    def submit(self):
        return self.state.submit()

    def approve(self):
        return self.state.approve()

    def reject(self):
        return self.state.reject()

    def unpublish(self):
        return self.state.unpublish()

    def __str__(self):
        return f"Document('{self.title}', state={self.state})"


# ============================================================================
# EXERCISE 2: Vending Machine State
# ============================================================================
# Task: Build a vending machine with states:
#   - IdleState: waiting for money
#   - HasMoneyState: money inserted, waiting for selection
#   - DispensingState: dispensing item
#   Actions: insert_money, select_item, dispense

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class VendingState(ABC):
    def __init__(self, machine):
        self._machine = machine

    @abstractmethod
    def insert_money(self, amount):
        pass

    @abstractmethod
    def select_item(self, item):
        pass

    @abstractmethod
    def dispense(self):
        pass


class IdleState(VendingState):
    def insert_money(self, amount):
        self._machine.balance += amount
        self._machine.state = HasMoneyState(self._machine)
        return f"Inserted ${amount:.2f}. Balance: ${self._machine.balance:.2f}"

    def select_item(self, item):
        return "Please insert money first"

    def dispense(self):
        return "Please insert money and select an item"

    def __str__(self):
        return "Idle"


class HasMoneyState(VendingState):
    def insert_money(self, amount):
        self._machine.balance += amount
        return f"Added ${amount:.2f}. Balance: ${self._machine.balance:.2f}"

    def select_item(self, item):
        if item not in self._machine.inventory:
            return f"Item '{item}' not available"
        price = self._machine.inventory[item]["price"]
        if self._machine.balance < price:
            return f"Insufficient funds. Need ${price:.2f}, have ${self._machine.balance:.2f}"
        self._machine.selected_item = item
        self._machine.state = DispensingState(self._machine)
        return self._machine.state.dispense()

    def dispense(self):
        return "Please select an item first"

    def __str__(self):
        return "HasMoney"


class DispensingState(VendingState):
    def insert_money(self, amount):
        return "Please wait, dispensing..."

    def select_item(self, item):
        return "Please wait, dispensing..."

    def dispense(self):
        item = self._machine.selected_item
        price = self._machine.inventory[item]["price"]
        self._machine.balance -= price
        self._machine.inventory[item]["qty"] -= 1

        change = self._machine.balance
        self._machine.balance = 0
        self._machine.selected_item = None
        self._machine.state = IdleState(self._machine)

        result = f"Dispensed '{item}'!"
        if change > 0:
            result += f" Change: ${change:.2f}"
        return result

    def __str__(self):
        return "Dispensing"


class VendingMachine:
    def __init__(self):
        self.balance = 0.0
        self.selected_item = None
        self.inventory = {
            "Cola": {"price": 1.50, "qty": 5},
            "Chips": {"price": 1.00, "qty": 3},
            "Water": {"price": 1.00, "qty": 10},
        }
        self.state = IdleState(self)

    def insert_money(self, amount):
        return self.state.insert_money(amount)

    def select_item(self, item):
        return self.state.select_item(item)

    def __str__(self):
        return f"VendingMachine(state={self.state}, balance=${self.balance:.2f})"


def _verify():
    # State pattern: behavior + transitions depend on current state
    doc = DocumentWorkflow("T")
    assert str(doc.state) == "Draft"
    doc.edit("v1")
    assert doc.content == "v1"
    assert "Cannot approve" in doc.approve()   # invalid action, no transition
    assert str(doc.state) == "Draft"
    doc.submit()
    assert str(doc.state) == "Moderation"
    assert doc.edit("v2") == "Cannot edit during moderation"
    assert doc.content == "v1"                  # edit was rejected
    doc.reject()
    assert str(doc.state) == "Draft"
    doc.submit()
    doc.approve()
    assert str(doc.state) == "Published"
    assert "Cannot edit" in doc.edit("v3")
    doc.unpublish()
    assert str(doc.state) == "Draft"

    # Vending machine: state transitions + balance/inventory bookkeeping
    vm = VendingMachine()
    assert str(vm.state) == "Idle"
    assert vm.select_item("Cola") == "Please insert money first"
    assert str(vm.state) == "Idle"
    vm.insert_money(1.00)
    assert str(vm.state) == "HasMoney"
    assert "Insufficient" in vm.select_item("Cola")  # 1.00 < 1.50
    assert str(vm.state) == "HasMoney"
    vm.insert_money(1.00)  # balance 2.00
    start_qty = vm.inventory["Cola"]["qty"]
    result = vm.select_item("Cola")
    assert "Dispensed 'Cola'" in result
    assert "Change: $0.50" in result             # 2.00 - 1.50
    assert str(vm.state) == "Idle"
    assert vm.balance == 0.0
    assert vm.inventory["Cola"]["qty"] == start_qty - 1


if __name__ == "__main__":
    print("=== Exercise 1: Document Workflow ===")
    doc = DocumentWorkflow("My Article")
    actions = [
        ("edit", "First draft content"),
        ("approve",),
        ("submit",),
        ("edit", "Updated content"),
        ("reject",),
        ("edit", "Revised content"),
        ("submit",),
        ("approve",),
        ("edit", "Cannot edit"),
        ("unpublish",),
    ]
    for action in actions:
        method = getattr(doc, action[0])
        result = method(*action[1:]) if len(action) > 1 else method()
        print(f"  {action[0]}({', '.join(str(a) for a in action[1:])}): {result}  [{doc.state}]")

    print("\n=== Exercise 2: Vending Machine ===")
    vm = VendingMachine()
    operations = [
        ("select_item", "Cola"),
        ("insert_money", 1.00),
        ("select_item", "Cola"),
        ("insert_money", 1.00),
        ("select_item", "Cola"),
        ("insert_money", 2.00),
        ("select_item", "Cola"),
    ]
    for op, arg in operations:
        method = getattr(vm, op)
        result = method(arg)
        print(f"  {op}({arg}): {result}  [{vm}]")

    _verify()
    print("[OK] exercise_day_28.py verification passed")
