"""
Module 4.8: Mediator Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Mediator pattern do?
# A) Creates objects
# B) Reduces direct dependencies between components by routing through a mediator
# C) Wraps objects
# D) Iterates over collections

# Q2: What's the benefit over direct component communication?
# A) Faster execution
# B) Components are decoupled; changes to one don't affect others directly
# C) Less code always
# D) Better performance

# Q3: What's a real-world analogy for Mediator?
# A) A factory
# B) An air traffic controller coordinating planes
# C) A decorator
# D) A singleton

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Mediator centralizes communication between components
# Q2: B — Components are decoupled through the mediator
# Q3: B — Air traffic controller is a classic mediator analogy


# ============================================================================
# EXERCISE 1: Chat Room Mediator
# ============================================================================
# Task: Build a chatroom where:
#   - Users communicate through a ChatRoom mediator
#   - Users don't reference each other directly
#   - ChatRoom handles: send_message, send_private, broadcast
#   - Users have: send(msg), send_private(to, msg), receive(msg)

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
from datetime import datetime


class ChatMediator(ABC):
    @abstractmethod
    def send_message(self, message, sender):
        pass

    @abstractmethod
    def send_private(self, message, sender, receiver_name):
        pass

    @abstractmethod
    def add_user(self, user):
        pass


class ChatUser:
    def __init__(self, name, mediator=None):
        self._name = name
        self._mediator = mediator
        self._messages = []

    @property
    def name(self):
        return self._name

    def set_mediator(self, mediator):
        self._mediator = mediator

    def send(self, message):
        print(f"  [{self._name}] sends: {message}")
        self._mediator.send_message(message, self)

    def send_private(self, to_name, message):
        print(f"  [{self._name}] whispers to {to_name}: {message}")
        self._mediator.send_private(message, self, to_name)

    def receive(self, message, sender_name):
        formatted = f"[{sender_name}]: {message}"
        self._messages.append(formatted)
        print(f"  [{self._name}] received {formatted}")

    @property
    def message_history(self):
        return self._messages


class ChatRoom(ChatMediator):
    def __init__(self, name):
        self._name = name
        self._users = {}

    def add_user(self, user):
        user.set_mediator(self)
        self._users[user.name] = user
        self.send_message(f"{user.name} joined the room", user)

    def remove_user(self, user_name):
        if user_name in self._users:
            del self._users[user_name]

    def send_message(self, message, sender):
        for name, user in self._users.items():
            if name != sender.name:
                user.receive(message, sender.name)

    def send_private(self, message, sender, receiver_name):
        receiver = self._users.get(receiver_name)
        if receiver:
            receiver.receive(f"(private) {message}", sender.name)
        else:
            sender.receive(f"User '{receiver_name}' not found", "System")


# ============================================================================
# EXERCISE 2: UI Dialog Mediator
# ============================================================================
# Task: Build a dialog mediator where:
#   - Checkbox controls whether a text input is enabled
#   - Dropdown selection updates a label
#   - Components notify mediator of changes, mediator coordinates

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class UIComponent:
    def __init__(self, name):
        self._name = name
        self._mediator = None

    @property
    def name(self):
        return self._name

    def set_mediator(self, mediator):
        self._mediator = mediator

    def changed(self):
        if self._mediator:
            self._mediator.notify(self)


class Checkbox(UIComponent):
    def __init__(self, name, checked=False):
        super().__init__(name)
        self.checked = checked

    def toggle(self):
        self.checked = not self.checked
        print(f"  [{self._name}] {'checked' if self.checked else 'unchecked'}")
        self.changed()


class TextInput(UIComponent):
    def __init__(self, name, enabled=True):
        super().__init__(name)
        self.enabled = enabled
        self.text = ""

    def set_text(self, text):
        if self.enabled:
            self.text = text
            print(f"  [{self._name}] text = '{text}'")
            self.changed()
        else:
            print(f"  [{self._name}] disabled, cannot set text")


class Label(UIComponent):
    def __init__(self, name, text=""):
        super().__init__(name)
        self.text = text

    def set_text(self, text):
        self.text = text
        print(f"  [{self._name}] label = '{text}'")


class Dropdown(UIComponent):
    def __init__(self, name, options):
        super().__init__(name)
        self.options = options
        self.selected = options[0] if options else None

    def select(self, value):
        if value in self.options:
            self.selected = value
            print(f"  [{self._name}] selected = '{value}'")
            self.changed()


class DialogMediator:
    def __init__(self, checkbox, text_input, dropdown, label):
        self._checkbox = checkbox
        self._text_input = text_input
        self._dropdown = dropdown
        self._label = label

        checkbox.set_mediator(self)
        text_input.set_mediator(self)
        dropdown.set_mediator(self)
        label.set_mediator(self)

    def notify(self, sender):
        if sender == self._checkbox:
            self._text_input.enabled = self._checkbox.checked
            status = "enabled" if self._checkbox.checked else "disabled"
            print(f"  [Mediator] Text input {status}")

        elif sender == self._dropdown:
            self._label.set_text(f"Selected: {self._dropdown.selected}")


def _verify():
    # Mediator routes messages; users never reference each other directly
    room = ChatRoom("R")
    alice = ChatUser("Alice")
    bob = ChatUser("Bob")
    room.add_user(alice)   # only member -> nobody notified
    room.add_user(bob)     # broadcasts join to existing members (alice)
    assert alice.message_history == ["[Bob]: Bob joined the room"]
    assert bob.message_history == []

    alice.send("hi")       # broadcast reaches others, not the sender
    assert bob.message_history[-1] == "[Alice]: hi"
    assert all("hi" not in m for m in alice.message_history)

    bob.send_private("Alice", "secret")   # direct routing to one recipient
    assert alice.message_history[-1] == "[Bob]: (private) secret"
    assert all("secret" not in m for m in bob.message_history)

    # private to an unknown user notifies the sender via System
    alice.send_private("Nobody", "hello?")
    assert alice.message_history[-1] == "[System]: User 'Nobody' not found"

    # UI mediator coordinates dependent components
    cb = Checkbox("cb")
    ti = TextInput("ti", enabled=False)
    dd = Dropdown("dd", ["Bug", "Feature"])
    lbl = Label("lbl")
    DialogMediator(cb, ti, dd, lbl)
    cb.toggle()                       # checkbox on -> enables text input
    assert ti.enabled is True
    dd.select("Feature")              # dropdown -> updates label
    assert lbl.text == "Selected: Feature"
    cb.toggle()                       # checkbox off -> disables text input
    assert ti.enabled is False
    ti.set_text("nope")               # disabled input ignores writes
    assert ti.text == ""


if __name__ == "__main__":
    print("=== Exercise 1: Chat Room ===")
    room = ChatRoom("General")

    alice = ChatUser("Alice")
    bob = ChatUser("Bob")
    charlie = ChatUser("Charlie")

    room.add_user(alice)
    room.add_user(bob)
    room.add_user(charlie)

    print()
    alice.send("Hello everyone!")
    print()
    bob.send_private("Alice", "Hey, secret message!")
    print()
    charlie.send("Hi all!")

    print("\n=== Exercise 2: UI Dialog Mediator ===")
    cb = Checkbox("Enable Details")
    ti = TextInput("Details", enabled=False)
    dd = Dropdown("Category", ["Bug", "Feature", "Task"])
    lbl = Label("Status")

    dialog = DialogMediator(cb, ti, dd, lbl)

    print("\nToggle checkbox ON:")
    cb.toggle()
    ti.set_text("Some details")

    print("\nSelect dropdown:")
    dd.select("Feature")

    print("\nToggle checkbox OFF:")
    cb.toggle()
    ti.set_text("Should fail")

    _verify()
    print("[OK] exercise_day_31.py verification passed")
