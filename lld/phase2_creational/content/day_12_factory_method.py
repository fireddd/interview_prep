"""
=============================================================================
MODULE 2.1: Factory Method Pattern
=============================================================================

INTENT: Define an interface for creating an object, but let subclasses
        decide which class to instantiate. Factory Method lets a class
        defer instantiation to subclasses.

WHEN TO USE:
  - You don't know ahead of time which concrete class to create
  - Subclasses should decide which objects to create
  - You want to encapsulate object creation logic

=============================================================================
1. THE PROBLEM
=============================================================================

Direct instantiation couples code to specific classes:
"""


# ❌ Client code is coupled to EVERY concrete class
def create_notification_bad(channel, message):
    if channel == "email":
        return {"type": "email", "body": message}
    elif channel == "sms":
        return {"type": "sms", "body": message}
    elif channel == "push":
        return {"type": "push", "body": message}
    # Adding a new channel = modify this function ← OCP violation


"""
=============================================================================
2. CLASSIC FACTORY METHOD (GoF Style)
=============================================================================

Structure:
  Creator (abstract)  → defines factory_method()
  ConcreteCreator    → overrides factory_method() to return specific Product
  Product (abstract) → interface for created objects
  ConcreteProduct    → actual objects
"""

from abc import ABC, abstractmethod


class Notification(ABC):
    @abstractmethod
    def send(self, message: str) -> str:
        pass


class EmailNotification(Notification):
    def send(self, message):
        return f"📧 Email: {message}"


class SMSNotification(Notification):
    def send(self, message):
        return f"📱 SMS: {message}"


class PushNotification(Notification):
    def send(self, message):
        return f"🔔 Push: {message}"


class NotificationFactory(ABC):
    """Creator — defines the factory method."""
    @abstractmethod
    def create_notification(self) -> Notification:
        pass

    def notify(self, message: str) -> str:
        """Uses the factory method — doesn't know which concrete class."""
        notification = self.create_notification()
        return notification.send(message)


class EmailFactory(NotificationFactory):
    def create_notification(self):
        return EmailNotification()


class SMSFactory(NotificationFactory):
    def create_notification(self):
        return SMSNotification()


class PushFactory(NotificationFactory):
    def create_notification(self):
        return PushNotification()


"""
=============================================================================
3. PYTHONIC FACTORY METHOD — Simpler Approaches
=============================================================================

APPROACH 1: Factory with registry dict
"""


class NotificationRegistry:
    _registry: dict[str, type[Notification]] = {}

    @classmethod
    def register(cls, name: str, notification_cls: type[Notification]):
        cls._registry[name] = notification_cls

    @classmethod
    def create(cls, name: str) -> Notification:
        if name not in cls._registry:
            raise ValueError(f"Unknown notification: {name}")
        return cls._registry[name]()


NotificationRegistry.register("email", EmailNotification)
NotificationRegistry.register("sms", SMSNotification)
NotificationRegistry.register("push", PushNotification)


"""
APPROACH 2: Factory via __init_subclass__ (auto-registration)
"""


class Transport(ABC):
    _registry: dict[str, type] = {}

    def __init_subclass__(cls, transport_type=None, **kwargs):
        super().__init_subclass__(**kwargs)
        if transport_type:
            Transport._registry[transport_type] = cls

    @classmethod
    def create(cls, transport_type: str) -> "Transport":
        klass = cls._registry.get(transport_type)
        if not klass:
            raise ValueError(f"Unknown: {transport_type}")
        return klass()

    @abstractmethod
    def deliver(self, package: str) -> str:
        pass


class Truck(Transport, transport_type="ground"):
    def deliver(self, package):
        return f"🚚 Ground: {package}"


class Ship(Transport, transport_type="sea"):
    def deliver(self, package):
        return f"🚢 Sea: {package}"


class Drone(Transport, transport_type="air"):
    def deliver(self, package):
        return f"🛩️ Air: {package}"


"""
APPROACH 3: Simple factory function (most Pythonic for simple cases)
"""

_NOTIFICATION_MAP = {
    "email": EmailNotification,
    "sms": SMSNotification,
    "push": PushNotification,
}


def create_notification(channel: str) -> Notification:
    cls = _NOTIFICATION_MAP.get(channel)
    if not cls:
        raise ValueError(f"Unknown channel: {channel}")
    return cls()


"""
APPROACH 4: Enum-based factory — type-safe dispatch to different classes
"""

from enum import Enum


class NotificationType(Enum):
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


# Map enum → class (one place; add new enum + class when you add a type)
_NOTIFICATION_CLASS: dict[NotificationType, type[Notification]] = {
    NotificationType.EMAIL: EmailNotification,
    NotificationType.SMS: SMSNotification,
    NotificationType.PUSH: PushNotification,
}


def create_notification_by_type(nt: NotificationType) -> Notification:
    """Create the right Notification instance based on enum. Type-safe, no string typos."""
    cls = _NOTIFICATION_CLASS.get(nt)
    if not cls:
        raise ValueError(f"Unknown notification type: {nt}")
    return cls()


"""
=============================================================================
4. FACTORY METHOD vs SIMPLE FACTORY
=============================================================================

Simple Factory:
  - One function/method that creates objects
  - Decision is in one place
  - Good for simple cases

Factory Method (GoF):
  - Subclasses decide what to create
  - Each subclass is a separate factory
  - Good when creation logic is complex or varies significantly
  - Good when subclasses need to customize the product

RULE OF THUMB:
  Start with a simple factory (dict + function).
  Upgrade to Factory Method when:
    - Creation requires complex initialization
    - Different factories configure products differently
    - You need the Open/Closed principle for factories themselves


WHEN CLASSIC SUBCLASS FACTORY METHOD ACTUALLY BEATS A DICT REGISTRY

Be honest: for a plain name→class lookup, the dict registry (Approach 1/3 above)
wins every time — it's less code and there's no subclassing ceremony. So why does
the GoF subclass version exist at all? Two situations where the dict genuinely
falls short:

  1. CREATION IS COMPLEX / STATEFUL PER TYPE.
     A dict stores `name -> Class` and calls `Class()` with nothing. That only
     works when construction is a bare constructor call. The moment each product
     needs a different multi-step build — wire up a connection pool, read config,
     inject collaborators, validate, assemble sub-parts — that logic has to live
     SOMEWHERE. `create_notification()` (the factory METHOD) is that home. Compare
     `EmailFactory.create_notification()` here: today it's one line, but it's the
     natural place to grow "load SMTP creds, open a session, retry on failure"
     without touching any caller. A dict value can't hold that; you'd end up
     storing factory FUNCTIONS in the dict — at which point you've reinvented a
     clumsier version of the subclass factory.

  2. A FRAMEWORK/TEMPLATE CALLS A SUBCLASS CREATION HOOK.
     This is the real reason the pattern is named "method." Look at `notify()` on
     NotificationFactory: it's a template that calls `self.create_notification()`
     WITHOUT knowing the concrete type. The base class defines the ALGORITHM and
     DEFERS the "which object" decision to whatever subclass it's running on. That
     inversion — base code calling down into a subclass-supplied creation step —
     is something a dict registry cannot express, because there's no subclass to
     override and no `self` to dispatch on. Frameworks use exactly this: they ship
     a base class with a `create_*` hook and YOU subclass to plug in your type.

DECISION RULE:
  • Simple name→class mapping, bare `Class()` construction  → DICT REGISTRY.
  • Per-type construction is complex/stateful, OR a base-class template must call
    a creation step you override in a subclass  → CLASSIC FACTORY METHOD.


=============================================================================
5. WHEN TO USE FACTORY METHOD
=============================================================================

USE when:
  ✅ Object creation depends on configuration or environment
  ✅ You need to decouple creation from usage
  ✅ New types are added frequently
  ✅ Creation involves setup, validation, or multi-step init

DON'T USE when:
  ❌ You always know which class to create (just use constructor)
  ❌ Only 2-3 types that won't grow
  ❌ No complex creation logic


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Factory Method decouples "what to create" from "how to use it"
2. Classic GoF: subclass-based with abstract Creator + Product
3. Pythonic: dict registry + simple function (covers 90% of cases)
4. __init_subclass__ provides auto-registration for free
5. Start simple, upgrade to full pattern when complexity demands it
"""

if __name__ == "__main__":
    print("=== Classic Factory Method ===")
    for factory in [EmailFactory(), SMSFactory(), PushFactory()]:
        print(f"  {factory.notify('Hello!')}")

    print("\n=== Registry Factory ===")
    for name in ["email", "sms", "push"]:
        n = NotificationRegistry.create(name)
        print(f"  {n.send('Hey!')}")

    print("\n=== Auto-registered Factory ===")
    for t_type in ["ground", "sea", "air"]:
        t = Transport.create(t_type)
        print(f"  {t.deliver('Package #123')}")

    print("\n=== Simple Factory Function ===")
    for ch in ["email", "sms", "push"]:
        print(f"  {create_notification(ch).send('Hi!')}")

    print("\n=== Enum-based Factory ===")
    for nt in NotificationType:
        n = create_notification_by_type(nt)
        print(f"  {nt.name}: {n.send('Hello!')}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Factory Method: intent, structure, and when a
#   subclass should decide the concrete product
#   https://refactoring.guru/design-patterns/factory-method
# - Refactoring.Guru -- Factory Method in Python: a worked example
#   https://refactoring.guru/design-patterns/factory-method/python/example
# - GoF, "Design Patterns" -- Factory Method (Creational): defer
#   instantiation to subclasses
# =============================================================================
