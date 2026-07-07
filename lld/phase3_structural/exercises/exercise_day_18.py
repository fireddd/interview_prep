"""
Module 3.2: Bridge Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What problem does the Bridge pattern solve?
# A) Creating objects
# B) Separating abstraction from implementation so they vary independently
# C) Adding responsibilities to objects
# D) Controlling object access

# Q2: How does Bridge differ from Adapter?
# A) They are the same
# B) Adapter makes incompatible interfaces work together; Bridge separates abstraction from implementation upfront
# C) Bridge is simpler
# D) Adapter is for new code, Bridge is for legacy

# Q3: What is the "bridge" in the Bridge pattern?
# A) A base class
# B) The reference from the abstraction to the implementation
# C) A static method
# D) An import statement

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Bridge separates abstraction from implementation
# Q2: B — Adapter is retrofit; Bridge is designed upfront
# Q3: B — The composition link between abstraction and implementation


# ============================================================================
# EXERCISE 1: Shape × Renderer Bridge
# ============================================================================
# Task: Create a Shape (Circle, Square) × Renderer (Vector, Raster) bridge
#   - Shapes delegate rendering to a Renderer
#   - Adding a new shape doesn't require new renderers
#   - Adding a new renderer doesn't require new shapes

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class Renderer(ABC):
    @abstractmethod
    def render_circle(self, radius):
        pass

    @abstractmethod
    def render_square(self, side):
        pass


class VectorRenderer(Renderer):
    def render_circle(self, radius):
        return f"Drawing circle (r={radius}) as vector lines"

    def render_square(self, side):
        return f"Drawing square (s={side}) as vector paths"


class RasterRenderer(Renderer):
    def render_circle(self, radius):
        return f"Drawing circle (r={radius}) as pixels"

    def render_square(self, side):
        return f"Drawing square (s={side}) as pixel grid"


class SVGRenderer(Renderer):
    def render_circle(self, radius):
        return f'<circle r="{radius}" />'

    def render_square(self, side):
        return f'<rect width="{side}" height="{side}" />'


class ShapeBridge(ABC):
    def __init__(self, renderer):
        self._renderer = renderer

    @abstractmethod
    def draw(self):
        pass

    @abstractmethod
    def resize(self, factor):
        pass


class CircleBridge(ShapeBridge):
    def __init__(self, renderer, radius):
        super().__init__(renderer)
        self._radius = radius

    def draw(self):
        return self._renderer.render_circle(self._radius)

    def resize(self, factor):
        self._radius *= factor


class SquareBridge(ShapeBridge):
    def __init__(self, renderer, side):
        super().__init__(renderer)
        self._side = side

    def draw(self):
        return self._renderer.render_square(self._side)

    def resize(self, factor):
        self._side *= factor


# ============================================================================
# EXERCISE 2: Notification × Channel Bridge
# ============================================================================
# Task: Create a bridge between:
#   - Message types: UrgentMessage, RegularMessage
#   - Channels: EmailChannel, SMSChannel, PushChannel
#   - Message types control formatting; channels control delivery

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Channel(ABC):
    @abstractmethod
    def deliver(self, formatted_message):
        pass


class EmailChannel(Channel):
    def deliver(self, formatted_message):
        return f"[Email] {formatted_message}"


class SMSChannel(Channel):
    def deliver(self, formatted_message):
        return f"[SMS] {formatted_message}"


class PushChannel(Channel):
    def deliver(self, formatted_message):
        return f"[Push] {formatted_message}"


class Message(ABC):
    def __init__(self, channel):
        self._channel = channel

    @abstractmethod
    def format(self, text):
        pass

    def send(self, text):
        formatted = self.format(text)
        return self._channel.deliver(formatted)


class UrgentMessage(Message):
    def format(self, text):
        return f"🚨 URGENT: {text.upper()} 🚨"


class RegularMessage(Message):
    def format(self, text):
        return text


def _verify():
    # Exercise 1: same shape renders differently per renderer (impl varies independently)
    assert "vector" in CircleBridge(VectorRenderer(), 5).draw()
    assert "pixels" in CircleBridge(RasterRenderer(), 5).draw()
    assert CircleBridge(SVGRenderer(), 5).draw() == '<circle r="5" />'
    # same renderer draws different shapes (abstraction varies independently)
    assert SquareBridge(SVGRenderer(), 4).draw() == '<rect width="4" height="4" />'
    # resize on the abstraction changes what the implementor renders
    c = CircleBridge(VectorRenderer(), 5)
    c.resize(2)
    assert "r=10" in c.draw()

    # Exercise 2: message type controls formatting, channel controls delivery
    assert (
        UrgentMessage(EmailChannel()).send("server is down")
        == "[Email] 🚨 URGENT: SERVER IS DOWN 🚨"
    )
    assert RegularMessage(SMSChannel()).send("hi") == "[SMS] hi"
    # same message type across channels only changes the delivery prefix
    assert RegularMessage(PushChannel()).send("x") == "[Push] x"


if __name__ == "__main__":
    print("=== Exercise 1: Shape × Renderer Bridge ===")
    renderers = [VectorRenderer(), RasterRenderer(), SVGRenderer()]
    for renderer in renderers:
        c = CircleBridge(renderer, 5)
        s = SquareBridge(renderer, 10)
        print(f"  {c.draw()}")
        print(f"  {s.draw()}")
        print()

    print("=== Exercise 2: Message × Channel Bridge ===")
    channels = [EmailChannel(), SMSChannel(), PushChannel()]
    for ch in channels:
        urgent = UrgentMessage(ch)
        regular = RegularMessage(ch)
        print(f"  {urgent.send('Server is down')}")
        print(f"  {regular.send('Weekly report ready')}")

    _verify()
    print("\n[OK] exercise_day_18.py verification passed")
