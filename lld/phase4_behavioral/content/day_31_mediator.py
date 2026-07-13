"""
=============================================================================
MODULE 4.8: Mediator Pattern
=============================================================================

INTENT: Define an object that encapsulates how a set of objects interact.
        Mediator promotes loose coupling by keeping objects from referring
        to each other explicitly.

ANALOGY: Air traffic control tower — planes don't communicate with each
         other directly. They all talk to the tower, and the tower
         coordinates between them.

WHEN TO USE:
  - Many objects communicate in complex ways (many-to-many)
  - You want to centralize control logic
  - Components should be reusable independently

=============================================================================
1. THE PROBLEM — Tight Coupling Between Components
=============================================================================
"""


# ❌ Every component knows about every other component
class TextFieldBad:
    def __init__(self, button, label):
        self._button = button   # knows about button
        self._label = label     # knows about label

    def on_change(self, text):
        self._button.set_enabled(len(text) > 0)
        self._label.set_text(f"Chars: {len(text)}")
        # Adding a new component? Modify TextFieldBad!


"""
=============================================================================
2. MEDIATOR SOLUTION — Centralize Communication
=============================================================================
"""

from abc import ABC, abstractmethod


class Mediator(ABC):
    @abstractmethod
    def notify(self, sender: "Component", event: str, data=None): pass


class Component:
    """Base for all UI components — knows ONLY the mediator."""
    def __init__(self, name: str):
        self.name = name
        self._mediator: Mediator = None

    def set_mediator(self, mediator: Mediator):
        self._mediator = mediator

    def send(self, event: str, data=None):
        if self._mediator:
            self._mediator.notify(self, event, data)


class TextField(Component):
    def __init__(self, name):
        super().__init__(name)
        self.text = ""

    def set_text(self, text):
        self.text = text
        self.send("text_changed", text)

    def __repr__(self):
        return f"TextField({self.name}: '{self.text}')"


class Button(Component):
    def __init__(self, name):
        super().__init__(name)
        self.enabled = False

    def set_enabled(self, enabled):
        self.enabled = enabled

    def click(self):
        if self.enabled:
            self.send("clicked")

    def __repr__(self):
        return f"Button({self.name}: {'enabled' if self.enabled else 'disabled'})"


class Label(Component):
    def __init__(self, name):
        super().__init__(name)
        self.text = ""

    def set_text(self, text):
        self.text = text

    def __repr__(self):
        return f"Label({self.name}: '{self.text}')"


class LoginFormMediator(Mediator):
    """Coordinates all form components."""
    def __init__(self, username: TextField, password: TextField,
                 submit_btn: Button, status: Label):
        self._username = username
        self._password = password
        self._submit = submit_btn
        self._status = status

        for comp in [username, password, submit_btn, status]:
            comp.set_mediator(self)

    def notify(self, sender, event, data=None):
        if event == "text_changed":
            has_user = len(self._username.text) > 0
            has_pass = len(self._password.text) > 0
            self._submit.set_enabled(has_user and has_pass)
            self._status.set_text("Ready" if has_user and has_pass else "Fill all fields")

        elif event == "clicked" and sender == self._submit:
            self._status.set_text(f"Logging in as {self._username.text}...")


"""
=============================================================================
3. PYTHONIC MEDIATOR — Event Bus
=============================================================================

A central event bus that components publish/subscribe through:
"""


class EventBus:
    """Pythonic mediator using events."""
    def __init__(self):
        self._handlers: dict[str, list] = {}

    def on(self, event: str, handler):
        self._handlers.setdefault(event, []).append(handler)

    def emit(self, event: str, **data):
        for handler in self._handlers.get(event, []):
            handler(**data)


"""
=============================================================================
4. REAL-WORLD: Chat Room
=============================================================================
"""


class ChatRoom:
    """Mediator for chat participants."""
    def __init__(self, name: str):
        self.name = name
        self._users: dict[str, "ChatUser"] = {}

    def join(self, user: "ChatUser"):
        self._users[user.name] = user
        user.room = self
        self.broadcast(f"{user.name} joined", exclude=user.name)

    def leave(self, user: "ChatUser"):
        self.broadcast(f"{user.name} left", exclude=user.name)
        del self._users[user.name]
        user.room = None

    def send_message(self, sender: str, message: str, to: str = None):
        if to:
            user = self._users.get(to)
            if user:
                user.receive(sender, message, private=True)
        else:
            self.broadcast(f"{sender}: {message}", exclude=sender)

    def broadcast(self, message: str, exclude: str = None):
        for name, user in self._users.items():
            if name != exclude:
                user.receive("System", message)


class ChatUser:
    def __init__(self, name: str):
        self.name = name
        self.room: ChatRoom = None
        self.messages: list[str] = []

    def send(self, message: str, to: str = None):
        if self.room:
            self.room.send_message(self.name, message, to)

    def receive(self, sender: str, message: str, private: bool = False):
        prefix = "[DM] " if private else ""
        self.messages.append(f"{prefix}{sender}: {message}")
        print(f"  [{self.name}] {prefix}{sender}: {message}")


"""
=============================================================================
5. MEDIATOR vs OBSERVER vs FACADE
=============================================================================

| Pattern  | Communication     | Direction           |
|----------|-------------------|---------------------|
| Mediator | Many-to-many      | Bidirectional       |
| Observer | One-to-many       | Unidirectional      |
| Facade   | Client-to-system  | One-way simplified  |

Mediator: Components talk TO the mediator, mediator coordinates between them
Observer: Subject notifies observers (observers don't talk to each other)
Facade: Simplifies access to a subsystem

-----------------------------------------------------------------------------
WHY MEDIATOR AND OBSERVER GET CONFUSED (and where the line really is)
-----------------------------------------------------------------------------
They overlap because Mediator is often BUILT ON Observer: our EventBus above
is literally publish/subscribe — the Observer mechanism. The distinction isn't
the wiring, it's the INTENT and the topology of knowledge:

  - Observer answers "who wants to know when X happens?" — a subject fans a
    notification OUT to observers that registered interest. The subject doesn't
    care who they are or coordinate them; it's a one-to-many broadcast.
  - Mediator answers "how should these peers INTERACT?" — the peers are mutually
    dependent and the mediator owns the COORDINATION rules between them (enable
    the button WHEN both fields are filled). It's the hub of a many-to-many mesh.

So: Observer removes the subject's knowledge of its listeners. Mediator removes
the peers' knowledge of EACH OTHER by absorbing the interaction policy. You can
implement the second with the first — the label "Mediator" is earned by holding
inter-component RULES, not by the broadcast plumbing.


=============================================================================
5b. THE GOD-OBJECT RISK — KEEP THE MEDIATOR A ROUTER, NOT A COMPUTER
=============================================================================

WHY THIS MATTERS —
The mediator's whole value is that it's the ONE place components meet. That same
gravity is its failure mode: because every interaction already flows through it,
it's the path of least resistance to also dump business logic there. Do that a
few times and `notify()` becomes a swelling if/elif ladder that knows every
component's internals — a GOD OBJECT. You've traded N tightly-coupled components
for one omniscient class that is now the real coupling, just hidden in one file.

Watch LoginFormMediator drift: today it decides "enabled when both non-empty."
Add "and password ≥ 8 chars," "and username is a valid email," "and call the
auth service, hash the token, persist the session…" — now the mediator VALIDATES,
AUTHENTICATES, and PERSISTS. None of that is coordination; it's business logic
that belongs to a validator, an auth service, a session store.

THE RULE — a mediator ROUTES; it does not COMPUTE. Keep it to three jobs:
  1. RECEIVE an event from a component ("text_changed", "clicked").
  2. DECIDE which components that event concerns (the wiring/topology).
  3. FORWARD by calling their OWN methods with data they need.
Anything that is a DECISION ABOUT DOMAIN RULES (is this password valid? is this
transfer allowed?) should be DELEGATED to a component or a service the mediator
merely calls — not inlined into notify().

QUICK SMELL TEST: if you can't describe `notify()` as "when A happens, tell B
and C," and instead find yourself computing values, enforcing domain rules, or
reaching into another object's fields, the logic has leaked INTO the mediator
and should be pushed back OUT to the piece that owns it.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Mediator centralizes complex communication between objects
2. Components only know the mediator, not each other
3. Simplifies many-to-many → many-to-one-to-many
4. Pythonic: EventBus or signal system
5. Common uses: UI forms, chat rooms, game event systems, air traffic
6. Risk: mediator can become a "God Object" if too much logic added
"""

if __name__ == "__main__":
    print("=== Login Form Mediator ===")
    username = TextField("username")
    password = TextField("password")
    submit = Button("submit")
    status = Label("status")

    mediator = LoginFormMediator(username, password, submit, status)

    username.set_text("alice")
    print(f"  {submit}, {status}")

    password.set_text("secret")
    print(f"  {submit}, {status}")

    submit.click()
    print(f"  {status}")

    print("\n=== Chat Room ===")
    room = ChatRoom("Python Developers")
    alice = ChatUser("Alice")
    bob = ChatUser("Bob")
    charlie = ChatUser("Charlie")

    room.join(alice)
    room.join(bob)
    room.join(charlie)

    alice.send("Hello everyone!")
    bob.send("Hey Alice!", to="Alice")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Mediator: centralize many-to-many talk so
#   components stop referencing each other directly
#   https://refactoring.guru/design-patterns/mediator
# - SourceMaking -- Mediator: reducing coupling into a hub
#   https://sourcemaking.com/design_patterns/mediator
# - GoF, "Design Patterns" -- Mediator chapter (no stable URL)
# =============================================================================
