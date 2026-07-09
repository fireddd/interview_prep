"""
=============================================================================
MODULE 4.2: Observer Pattern
=============================================================================

INTENT: Define a one-to-many dependency between objects so that when one
        object (subject) changes state, all its dependents (observers) are
        notified and updated automatically.

ANALOGY: Newsletter subscription — you subscribe, the publisher notifies
         you when there's a new edition. You can unsubscribe anytime.

WHEN TO USE:
  - One object's state change should trigger updates in others
  - Number and type of observers can change at runtime
  - Decoupling: subject doesn't know the concrete observer types

=============================================================================
1. CLASSIC OBSERVER (GoF)
=============================================================================

WHY DO WE NEED THIS?
The naive UserService.create_user() reaches out and calls everyone itself:

    email_service.send_welcome(user)
    logger.log("user_created", user)
    analytics.track(user)

Creating a user is now coupled to three unrelated subsystems. UserService
imports all of them, so you cannot unit-test user creation without standing up
an email stub. Every new reaction — a Slack ping, a CRM sync — edits
create_user(), a method that has nothing to do with Slack. And the set of
reactions is frozen at import time; you cannot turn one off for a test or add
one for a single tenant.

Observer inverts who knows whom. UserService below announces a fact —
`self.notify("user_created", user)` — and knows nothing about who listens.
EmailObserver and LogObserver register themselves against the event name, at
runtime, and can unregister. The dependency arrow now points from the
reactions to the event, which is why you can add the fifth one without opening
this file.

What you give up, and it is not small: control flow becomes invisible. Reading
create_user() no longer tells you what happens when a user is created — you
have to find the subscribers. notify() below iterates a plain list, so
observers run in registration order (an ordering nobody declared and everyone
will eventually depend on), and there is no try/except, so ONE observer
raising kills the loop and starves every observer after it. That is fine for a
teaching example and wrong for production, where the fix is to isolate
failures per observer, or to hand the event to a queue and let subscribers
fail on their own time.
"""

from abc import ABC, abstractmethod
from typing import Any


class Observer(ABC):
    @abstractmethod
    def update(self, event: str, data: Any) -> None:
        pass


class Subject:
    """Observable — manages observers and notifies them."""
    def __init__(self):
        self._observers: dict[str, list[Observer]] = {}

    def subscribe(self, event: str, observer: Observer):
        self._observers.setdefault(event, []).append(observer)

    def unsubscribe(self, event: str, observer: Observer):
        self._observers.get(event, []).remove(observer)

    def notify(self, event: str, data: Any = None):
        for observer in self._observers.get(event, []):
            observer.update(event, data)


class UserService(Subject):
    def create_user(self, name: str, email: str):
        user = {"name": name, "email": email}
        print(f"  Created user: {name}")
        self.notify("user_created", user)
        return user

    def delete_user(self, name: str):
        print(f"  Deleted user: {name}")
        self.notify("user_deleted", {"name": name})


class EmailObserver(Observer):
    def update(self, event, data):
        if event == "user_created":
            print(f"  📧 Welcome email to {data['email']}")


class LogObserver(Observer):
    def update(self, event, data):
        print(f"  📝 Log: {event} → {data}")


class AnalyticsObserver(Observer):
    def update(self, event, data):
        print(f"  📊 Analytics: tracked {event}")


# --- How to call (Observer pattern demo) ---
# 1. Create the subject (the thing that emits events) and the observers (listeners).
# 2. Subscribe observers to events: subject.subscribe("event_name", observer).
# 3. When the subject does something (e.g. create_user), it calls notify() and all
#    subscribed observers get their update() called.
#
#   user_svc = UserService()
#   user_svc.subscribe("user_created", EmailObserver())
#   user_svc.subscribe("user_created", LogObserver())
#   user_svc.create_user("Alice", "alice@example.com")  # → observers notified


"""
=============================================================================
2. PYTHONIC OBSERVER — Callback Functions
=============================================================================

No need for Observer classes when functions suffice:
"""


class EventEmitter:
    """Pythonic observer using callback functions."""
    def __init__(self):
        self._listeners: dict[str, list] = {}

    def on(self, event: str, callback):
        self._listeners.setdefault(event, []).append(callback)
        return self   # for chaining

    def off(self, event: str, callback):
        self._listeners.get(event, []).remove(callback)

    def emit(self, event: str, *args, **kwargs):
        for callback in self._listeners.get(event, []):
            callback(*args, **kwargs)

    def once(self, event: str, callback):
        def wrapper(*args, **kwargs):
            callback(*args, **kwargs)
            self.off(event, wrapper)
        self.on(event, wrapper)


"""
Usage:
  emitter = EventEmitter()
  emitter.on("data", lambda d: print(f"Got: {d}"))
  emitter.on("error", lambda e: print(f"Error: {e}"))
  emitter.emit("data", "hello")  → "Got: hello"


=============================================================================
3. PROPERTY-BASED OBSERVER
=============================================================================

Trigger notifications when an attribute changes:
"""


class ObservableProperty:
    """Descriptor that notifies on value change."""
    def __init__(self, name):
        self._name = name

    def __set_name__(self, owner, name):
        self._name = name
        self._private = f"_{name}"

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return getattr(obj, self._private, None)

    def __set__(self, obj, value):
        old = getattr(obj, self._private, None)
        setattr(obj, self._private, value)
        if old != value and hasattr(obj, "_notify_change"):
            obj._notify_change(self._name, old, value)


class Settings:
    theme = ObservableProperty("theme")
    language = ObservableProperty("language")

    def __init__(self):
        self._change_listeners = []
        self.theme = "light"
        self.language = "en"

    def on_change(self, callback):
        self._change_listeners.append(callback)

    def _notify_change(self, prop, old, new):
        for cb in self._change_listeners:
            cb(prop, old, new)


"""
=============================================================================
4. REAL-WORLD: Stock Price Monitor
=============================================================================
"""


class StockMarket(EventEmitter):
    def __init__(self):
        super().__init__()
        self._prices: dict[str, float] = {}

    def update_price(self, symbol: str, price: float):
        old = self._prices.get(symbol)
        self._prices[symbol] = price
        self.emit("price_update", symbol=symbol, price=price, old_price=old)

        if old and price > old * 1.05:
            self.emit("surge", symbol=symbol, increase=((price - old) / old) * 100)
        elif old and price < old * 0.95:
            self.emit("drop", symbol=symbol, decrease=((old - price) / old) * 100)


"""
=============================================================================
5. OBSERVER vs PUB/SUB
=============================================================================

Observer (GoF):
  - Subject knows its observers (direct reference)
  - Tight coupling between subject and observer

Pub/Sub:
  - Publisher and subscriber don't know each other
  - Message broker/event bus in between
  - Looser coupling, better for distributed systems

The EventEmitter above is closer to Pub/Sub than classic Observer.


=============================================================================
6. PYTHON BUILT-IN OBSERVER-LIKE FEATURES
=============================================================================

  - property setters can trigger notifications
  - __setattr__ can intercept all attribute changes
  - signals in Django (django.dispatch)
  - asyncio events and queues
  - dataclass __post_init__ for validation


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Observer = one-to-many notification when state changes
2. Classic GoF: Subject + Observer abstract classes
3. Pythonic: EventEmitter with callback functions
4. Property descriptors enable attribute-change observation
5. Use for: UI updates, logging, analytics, event-driven systems
6. Watch out for: memory leaks (observers not unsubscribed), ordering issues
"""

if __name__ == "__main__":
    print("=== Classic Observer ===")
    svc = UserService()
    email = EmailObserver()
    log = LogObserver()
    analytics = AnalyticsObserver()

    svc.subscribe("user_created", email)
    svc.subscribe("user_created", log)
    svc.subscribe("user_created", analytics)
    svc.subscribe("user_deleted", log)

    svc.create_user("Alice", "alice@example.com")
    print()
    svc.delete_user("Alice")

    print("\n=== EventEmitter ===")
    market = StockMarket()
    market.on("price_update", lambda **kw: print(f"  💰 {kw['symbol']}: ${kw['price']:.2f}"))
    market.on("surge", lambda **kw: print(f"  🚀 SURGE: {kw['symbol']} +{kw['increase']:.1f}%"))
    market.on("drop", lambda **kw: print(f"  📉 DROP: {kw['symbol']} -{kw['decrease']:.1f}%"))

    market.update_price("AAPL", 150.0)
    market.update_price("AAPL", 160.0)
    market.update_price("AAPL", 140.0)

    print("\n=== Observable Property ===")
    settings = Settings()
    settings.on_change(lambda p, o, n: print(f"  ⚙️ {p}: {o} → {n}"))
    settings.theme = "dark"
    settings.language = "fr"


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Observer: subject/observer subscription and
#   push notification of state changes
#   https://refactoring.guru/design-patterns/observer
# - SourceMaking -- Observer: structure and pull-vs-push updates
#   https://sourcemaking.com/design_patterns/observer
# - GoF, "Design Patterns" -- Observer chapter (no stable URL)
# =============================================================================
