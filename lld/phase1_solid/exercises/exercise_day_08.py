"""
Module 1.2: Open/Closed Principle (OCP)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does OCP state?
# A) Classes should be open for modification, closed for extension
# B) Classes should be open for extension, closed for modification
# C) Classes should always be abstract
# D) Classes should never change

# Q2: Which approach violates OCP?
# A) Adding a new notification channel by creating a new class
# B) Modifying existing if/elif chain every time a new type is added
# C) Using a plugin system with __init_subclass__
# D) Using a strategy dict for dynamic behavior

# Q3: In Python, which feature makes OCP easier than in Java?
# A) Static typing
# B) Duck typing and first-class functions
# C) Multiple inheritance only
# D) Global variables

# Q4: Which design pattern is most closely associated with OCP?
# A) Singleton
# B) Strategy
# C) Memento
# D) Prototype

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Open for extension, closed for modification
# Q2: B — Modifying existing code for each new type breaks OCP
# Q3: B — Duck typing and first-class functions allow easy extension
# Q4: B — Strategy pattern allows extending behavior without modifying code


# ============================================================================
# EXERCISE 1: Fix OCP Violation — Notification System
# ============================================================================
# Task: The code below violates OCP because adding a new channel
#   requires modifying the send_notification method.
#   Refactor it to be OCP-compliant.

class NotificationManagerBad:
    def send_notification(self, channel, message):
        if channel == "email":
            print(f"Sending email: {message}")
        elif channel == "sms":
            print(f"Sending SMS: {message}")
        elif channel == "push":
            print(f"Sending push notification: {message}")
        # Every new channel = modify this method (OCP violation!)


# --- YOUR REFACTORED CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class NotificationChannel(ABC):
    @abstractmethod
    def send(self, message):
        pass


class EmailChannel(NotificationChannel):
    def send(self, message):
        print(f"Sending email: {message}")


class SMSChannel(NotificationChannel):
    def send(self, message):
        print(f"Sending SMS: {message}")


class PushChannel(NotificationChannel):
    def send(self, message):
        print(f"Sending push notification: {message}")


class SlackChannel(NotificationChannel):
    def send(self, message):
        print(f"Sending Slack message: {message}")


class NotificationManager:
    def __init__(self):
        self._channels = []

    def register_channel(self, channel):
        self._channels.append(channel)

    def notify_all(self, message):
        for channel in self._channels:
            channel.send(message)


# ============================================================================
# EXERCISE 2: OCP with Functions (Pythonic approach)
# ============================================================================
# Task: Build a text formatter that can be extended without modification.
#   - Support: uppercase, lowercase, title_case, reverse
#   - New formatters can be added by registering a function
#   - No if/elif chains!

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class TextFormatter:
    def __init__(self):
        self._formatters = {}

    def register(self, name, func):
        self._formatters[name] = func

    def format(self, name, text):
        formatter = self._formatters.get(name)
        if not formatter:
            raise ValueError(f"Unknown formatter: {name}")
        return formatter(text)

    def available(self):
        return list(self._formatters.keys())


# ============================================================================
# EXERCISE 3: OCP with Decorator Registration
# ============================================================================
# Task: Create a ShapeAreaCalculator that can handle new shapes
#   without modification. Use a class-based registry pattern.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class ShapeArea:
    _calculators = {}

    @classmethod
    def register(cls, shape_type):
        def decorator(func):
            cls._calculators[shape_type] = func
            return func
        return decorator

    @classmethod
    def calculate(cls, shape_type, **kwargs):
        calculator = cls._calculators.get(shape_type)
        if not calculator:
            raise ValueError(f"Unknown shape: {shape_type}")
        return calculator(**kwargs)


import math


@ShapeArea.register("circle")
def _circle_area(radius):
    return math.pi * radius ** 2


@ShapeArea.register("rectangle")
def _rectangle_area(width, height):
    return width * height


@ShapeArea.register("triangle")
def _triangle_area(base, height):
    return 0.5 * base * height


def _verify():
    import io
    import contextlib
    import math as _math
    # Exercise 1: new channels extend behaviour without touching NotificationManager
    mgr = NotificationManager()
    mgr.register_channel(EmailChannel())
    mgr.register_channel(SMSChannel())
    mgr.register_channel(SlackChannel())
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mgr.notify_all("hi")
    out = buf.getvalue()
    assert out.count("hi") == 3                       # dispatched to every registered channel
    assert "email" in out and "SMS" in out and "Slack" in out
    # A brand-new channel class works with no manager change (OCP)
    class WebhookChannel(NotificationChannel):
        def send(self, message):
            print(f"Webhook: {message}")
    mgr.register_channel(WebhookChannel())
    with contextlib.redirect_stdout(io.StringIO()):
        mgr.notify_all("x")
    # Exercise 2: registry-based formatter, extendable, unknown -> ValueError
    fmt = TextFormatter()
    fmt.register("upper", str.upper)
    fmt.register("reverse", lambda s: s[::-1])
    assert fmt.format("upper", "abc") == "ABC"
    assert fmt.format("reverse", "abc") == "cba"
    assert set(fmt.available()) == {"upper", "reverse"}
    try:
        fmt.format("missing", "abc")
        raise AssertionError("unknown formatter must raise ValueError")
    except ValueError:
        pass
    # Exercise 3: decorator-registered shape areas; new shapes need no edits
    assert _math.isclose(ShapeArea.calculate("circle", radius=5), _math.pi * 25)
    assert ShapeArea.calculate("rectangle", width=4, height=6) == 24
    assert ShapeArea.calculate("triangle", base=3, height=8) == 12.0
    try:
        ShapeArea.calculate("hexagon")
        raise AssertionError("unknown shape must raise ValueError")
    except ValueError:
        pass

    @ShapeArea.register("square")
    def _square_area(side):
        return side * side
    assert ShapeArea.calculate("square", side=4) == 16


if __name__ == "__main__":
    print("=== Exercise 1: Notification System (OCP) ===")
    manager = NotificationManager()
    manager.register_channel(EmailChannel())
    manager.register_channel(SMSChannel())
    manager.register_channel(PushChannel())
    manager.register_channel(SlackChannel())
    manager.notify_all("Order confirmed!")

    print("\n=== Exercise 2: Text Formatter (Pythonic OCP) ===")
    fmt = TextFormatter()
    fmt.register("upper", str.upper)
    fmt.register("lower", str.lower)
    fmt.register("title", str.title)
    fmt.register("reverse", lambda s: s[::-1])
    fmt.register("leetspeak", lambda s: s.replace("e", "3").replace("a", "4").replace("o", "0"))

    text = "Hello World"
    for name in fmt.available():
        print(f"  {name}: {fmt.format(name, text)}")

    print("\n=== Exercise 3: Shape Area Calculator ===")
    print(f"Circle(r=5): {ShapeArea.calculate('circle', radius=5):.2f}")
    print(f"Rectangle(4x6): {ShapeArea.calculate('rectangle', width=4, height=6):.2f}")
    print(f"Triangle(b=3,h=8): {ShapeArea.calculate('triangle', base=3, height=8):.2f}")

    _verify()
    print("[OK] exercise_day_08.py verification passed")
