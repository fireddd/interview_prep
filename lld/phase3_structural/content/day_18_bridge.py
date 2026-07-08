"""
=============================================================================
MODULE 3.2: Bridge Pattern
=============================================================================

INTENT: Decouple an abstraction from its implementation so that the two
        can vary independently.

ANALOGY: A TV remote (abstraction) works with any TV (implementation).
         You can change remotes without changing TVs, and vice versa.

WHEN TO USE:
  - You have M abstractions × N implementations → M×N class explosion
  - Abstraction and implementation change independently
  - You want to swap implementations at runtime

=============================================================================
1. THE PROBLEM — Class Explosion
=============================================================================

Without Bridge, combining 2 dimensions creates M × N classes:

  Shapes: Circle, Square
  Renderers: Vector, Raster

  Classes needed: VectorCircle, VectorSquare, RasterCircle, RasterSquare
  Add Triangle? → 6 classes
  Add 3D renderer? → 9 classes
  Explosion! 💥
"""

from abc import ABC, abstractmethod


"""
=============================================================================
2. BRIDGE SOLUTION — Separate the Two Dimensions
=============================================================================

Instead of M×N classes, you have M + N:
  2 shapes + 2 renderers = 4 classes (not 4 classes from 2×2)
  3 shapes + 3 renderers = 6 classes (not 9 classes from 3×3)
"""


# --- Implementation hierarchy (the "back end") ---

class Renderer(ABC):
    @abstractmethod
    def render_circle(self, radius: float) -> str: pass

    @abstractmethod
    def render_square(self, side: float) -> str: pass


class VectorRenderer(Renderer):
    def render_circle(self, radius):
        return f"Drawing circle (r={radius}) as vectors"

    def render_square(self, side):
        return f"Drawing square (s={side}) as vectors"


class RasterRenderer(Renderer):
    def render_circle(self, radius):
        return f"Drawing circle (r={radius}) as pixels"

    def render_square(self, side):
        return f"Drawing square (s={side}) as pixels"


# --- Abstraction hierarchy (the "front end") ---

class Shape(ABC):
    def __init__(self, renderer: Renderer):
        self._renderer = renderer    # Bridge to implementation

    @abstractmethod
    def draw(self) -> str: pass


class Circle(Shape):
    def __init__(self, renderer: Renderer, radius: float):
        super().__init__(renderer)
        self.radius = radius

    def draw(self):
        return self._renderer.render_circle(self.radius)


class Square(Shape):
    def __init__(self, renderer: Renderer, side: float):
        super().__init__(renderer)
        self.side = side

    def draw(self):
        return self._renderer.render_square(self.side)


"""
Adding a new shape? → New Shape class only. No renderer changes.
Adding a new renderer? → New Renderer class only. No shape changes.
Both vary INDEPENDENTLY.


=============================================================================
3. PYTHONIC BRIDGE — Using Callables
=============================================================================

In Python, you can use functions as the "implementation":
"""


def vector_draw(shape_type: str, **props) -> str:
    return f"[Vector] {shape_type}: {props}"


def raster_draw(shape_type: str, **props) -> str:
    return f"[Raster] {shape_type}: {props}"


class SimpleShape:
    def __init__(self, shape_type: str, draw_fn, **props):
        self._type = shape_type
        self._draw = draw_fn    # Bridge: function as implementation
        self._props = props

    def draw(self):
        return self._draw(self._type, **self._props)


"""
=============================================================================
4. REAL-WORLD EXAMPLE: Notifications × Channels
=============================================================================

Notification types: Urgent, Regular, Marketing
Channels: Email, SMS, Push, Slack

Without Bridge: 4 × 4 = 16 classes
With Bridge: 4 + 4 = 8 classes
"""


class NotificationChannel(ABC):
    @abstractmethod
    def send(self, title: str, body: str) -> str: pass


class EmailChannel(NotificationChannel):
    def send(self, title, body):
        return f"📧 Email: [{title}] {body}"


class SMSChannel(NotificationChannel):
    def send(self, title, body):
        return f"📱 SMS: {title} - {body[:50]}"


class SlackChannel(NotificationChannel):
    def send(self, title, body):
        return f"💬 Slack: *{title}* {body}"


class Notification(ABC):
    def __init__(self, channel: NotificationChannel):
        self._channel = channel

    @abstractmethod
    def notify(self, message: str) -> str: pass


class UrgentNotification(Notification):
    def notify(self, message):
        return self._channel.send("🚨 URGENT", message.upper())


class RegularNotification(Notification):
    def notify(self, message):
        return self._channel.send("Info", message)


class MarketingNotification(Notification):
    def notify(self, message):
        return self._channel.send("Special Offer", f"🎉 {message}")


"""
=============================================================================
5. BRIDGE vs STRATEGY vs ADAPTER
=============================================================================

| Pattern  | Intent                                           |
|----------|--------------------------------------------------|
| Bridge   | Decouple abstraction from implementation          |
|          | Both sides have hierarchies that vary independently|
| Strategy | Swap algorithms at runtime                        |
|          | One side varies, the context stays the same       |
| Adapter  | Make incompatible interfaces compatible           |
|          | Wraps existing code without changing it           |

Bridge: TWO hierarchies, both grow independently
Strategy: ONE hierarchy of algorithms, one context class
Adapter: Translates between two existing interfaces


=============================================================================
6. WHEN TO USE
=============================================================================

USE when:
  ✅ You see M × N class combinations forming
  ✅ Both dimensions need to extend independently
  ✅ You want to swap implementation at runtime
  ✅ Platform-independent code (Shape + Renderer, Notification + Channel)

DON'T USE when:
  ❌ Only one dimension varies (use Strategy instead)
  ❌ The abstraction and implementation are tightly coupled by design
  ❌ Premature — if you only have 1-2 implementations, YAGNI


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Bridge prevents M×N class explosion by separating two dimensions
2. Abstraction holds a reference to the Implementation (composition)
3. Both sides can grow independently without affecting each other
4. In Python, functions as implementations give you a lightweight Bridge
5. Common uses: rendering, notifications, persistence, platform abstraction
"""

if __name__ == "__main__":
    print("=== Classic Bridge: Shapes × Renderers ===")
    for renderer in [VectorRenderer(), RasterRenderer()]:
        c = Circle(renderer, 5)
        s = Square(renderer, 10)
        print(f"  {c.draw()}")
        print(f"  {s.draw()}")

    print("\n=== Pythonic Bridge: Function implementations ===")
    for draw_fn in [vector_draw, raster_draw]:
        s = SimpleShape("triangle", draw_fn, base=3, height=4)
        print(f"  {s.draw()}")

    print("\n=== Notifications × Channels ===")
    for channel in [EmailChannel(), SMSChannel(), SlackChannel()]:
        urgent = UrgentNotification(channel)
        regular = RegularNotification(channel)
        print(f"  {urgent.notify('Server is down!')}")
        print(f"  {regular.notify('Deploy completed')}")
        print()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Bridge: splitting an abstraction from its
#   implementation into separate hierarchies
#   https://refactoring.guru/design-patterns/bridge
# - SourceMaking -- Bridge: avoiding a combinatorial class explosion
#   https://sourcemaking.com/design_patterns/bridge
# - GoF, "Design Patterns" -- Bridge (Structural)
# =============================================================================
