"""
=============================================================================
MODULE 1.3: Liskov Substitution Principle (LSP)
=============================================================================

DEFINITION: Objects of a superclass should be replaceable with objects of
            a subclass without breaking the program.

Formally: If S is a subtype of T, then objects of type T may be replaced
          with objects of type S without altering the correctness of the program.

=============================================================================
1. THE INTUITION
=============================================================================

If code works with a `Shape`, it must work with `Circle`, `Rectangle`,
or ANY subclass of Shape — without knowing the specific type.

If a subclass:
  ❌ Throws unexpected exceptions
  ❌ Silently ignores a method (no-op)
  ❌ Changes the meaning of a method
  ❌ Requires the caller to check the subtype
Then it VIOLATES LSP.

WHY THIS MATTERS — what a violation actually costs you:
The whole point of polymorphism is that a function written against the base type
works for EVERY subtype, forever, without knowing which one it got. Break LSP and
that promise collapses: the caller starts writing `if isinstance(x, Square): ...`
to special-case the misbehaving subtype — which defeats the inheritance you
introduced in the first place and spreads type-checks through code that was meant
to stay generic. LSP is the rule that keeps subclasses safe to substitute, so
callers never have to look at the concrete type.


=============================================================================
2. CLASSIC VIOLATION: Rectangle / Square
=============================================================================
"""


class RectangleBad:
    def __init__(self, width, height):
        self._width = width
        self._height = height

    @property
    def width(self):
        return self._width

    @width.setter
    def width(self, value):
        self._width = value

    @property
    def height(self):
        return self._height

    @height.setter
    def height(self, value):
        self._height = value

    def area(self):
        return self._width * self._height


class SquareBad(RectangleBad):
    """Violates LSP: setting width also sets height (unexpected!)"""
    def __init__(self, side):
        super().__init__(side, side)

    @RectangleBad.width.setter
    def width(self, value):
        self._width = value
        self._height = value    # side effect!

    @RectangleBad.height.setter
    def height(self, value):
        self._width = value     # side effect!
        self._height = value


def test_rectangle(rect):
    """This function expects Rectangle behavior."""
    rect.width = 5
    rect.height = 10
    assert rect.area() == 50    # ❌ FAILS for SquareBad (area = 100)


"""
WHY IT FAILS:
  - For Rectangle: set width=5, height=10 → area=50 ✓
  - For Square: set width=5 (height→5), set height=10 (width→10) → area=100 ✗
  - Square violates the expected behavior of a Rectangle

THE FIX: Don't make Square inherit from Rectangle.
         Instead, use a common Shape interface:
"""

from abc import ABC, abstractmethod


class Shape(ABC):
    @abstractmethod
    def area(self) -> float:
        pass


class Rectangle(Shape):
    def __init__(self, width, height):
        self._width = width
        self._height = height

    def area(self):
        return self._width * self._height


class Square(Shape):
    def __init__(self, side):
        self._side = side

    def area(self):
        return self._side ** 2


"""
Now Rectangle and Square are SIBLINGS, not parent-child.
Both satisfy the Shape interface without violating expectations.


=============================================================================
3. CLASSIC VIOLATION: Bird / Penguin
=============================================================================
"""


class BirdBad:
    def fly(self):
        return "Flying"

    def eat(self):
        return "Eating"


class PenguinBad(BirdBad):
    def fly(self):
        raise NotImplementedError("Penguins can't fly!")
        # ❌ LSP violation: code expecting any Bird to fly() will crash


"""
THE FIX: Separate "can fly" from "is a bird":
"""


class Bird(ABC):
    @abstractmethod
    def move(self):
        pass

    @abstractmethod
    def eat(self):
        pass


class FlyingBird(Bird):
    def move(self):
        return "Flying through the air"


class SwimmingBird(Bird):
    def move(self):
        return "Swimming in the water"


class Eagle(FlyingBird):
    def eat(self):
        return "Eagle catches prey"


class Penguin(SwimmingBird):
    def eat(self):
        return "Penguin catches fish"


"""
Now ALL birds can move() and eat(). No exceptions, no surprises.
Eagle moves by flying. Penguin moves by swimming. Both are valid Birds.


=============================================================================
4. LSP RULES (Contract Rules)
=============================================================================

Preconditions (input requirements):
  ✅ Subclass can WEAKEN preconditions (accept MORE inputs)
  ❌ Subclass CANNOT STRENGTHEN preconditions (reject valid inputs)

Postconditions (output guarantees):
  ✅ Subclass can STRENGTHEN postconditions (guarantee MORE)
  ❌ Subclass CANNOT WEAKEN postconditions (guarantee LESS)

Invariants (things always true):
  ❌ Subclass CANNOT break invariants of the parent

EXAMPLES:

  Parent: accepts any positive number
  ❌ Child: only accepts even numbers (strengthened precondition)
  ✅ Child: accepts any number (weakened precondition)

  Parent: returns non-negative number
  ✅ Child: returns positive number (strengthened postcondition)
  ❌ Child: may return negative (weakened postcondition)

WHY THESE RULES ARE JUST VARIANCE (the deeper "why" behind the checklist):
These aren't two arbitrary rules — they're the SAME rule seen from the caller's
side. A caller holds the base type and does `result = obj.method(input)`. It was
written to satisfy the BASE's contract, so substitution is safe only if the
subtype keeps accepting every `input` the caller might pass and keeps returning
something the caller can use.
  - Inputs (parameters) are CONTRAVARIANT: the subtype may accept the same type
    or a WIDER one (a supertype), never a narrower one. Widening = weakening the
    precondition (more inputs allowed). Narrowing would reject inputs the caller
    is entitled to send → broken substitution.
  - Outputs (return) are COVARIANT: the subtype may return the same type or a
    NARROWER one (a subtype), never wider. Narrowing = strengthening the
    postcondition (the caller still gets everything it relied on, and more).
    Widening would hand back something the caller's code can't handle.
So "weaken preconditions / strengthen postconditions" is literally "parameters
contravariant / return covariant" — the type-system name for the same safety
guarantee.


=============================================================================
5. DETECTING LSP VIOLATIONS
=============================================================================

RED FLAGS:
  ❌ Subclass method raises NotImplementedError
  ❌ Subclass method is a no-op (empty body / pass)
  ❌ isinstance() checks before calling a method
  ❌ Subclass has surprising side effects in inherited methods
  ❌ Documentation says "don't call X on this subclass"

TEST: For every subclass, write the parent's tests. They must ALL pass.
      If you need to skip tests for a subclass, LSP is violated.


=============================================================================
6. LSP AND PYTHON
=============================================================================

Python doesn't have compile-time type checking, so LSP violations are
often caught at RUNTIME. This makes LSP even more important in Python:

  - Use ABC to enforce method signatures
  - Use Protocol for structural matching
  - Write tests that work with the base type
  - Use type hints for documentation
"""


from typing import Protocol


class Sendable(Protocol):
    def send(self, message: str) -> bool:
        ...


class EmailSender:
    def send(self, message: str) -> bool:
        print(f"Email: {message}")
        return True


class SMSSender:
    def send(self, message: str) -> bool:
        print(f"SMS: {message}")
        return True


def notify(sender: Sendable, message: str):
    """Works with ANY Sendable — LSP compliant."""
    result = sender.send(message)
    if not result:
        print("Notification failed!")


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================

1. If you can't substitute a subclass for its parent, the hierarchy is wrong
2. Classic violations: Square/Rectangle, Penguin/Bird
3. Don't raise NotImplementedError in inherited methods — restructure instead
4. Subclasses can be MORE permissive on inputs, MORE strict on outputs
5. Write tests for the base class, run them on ALL subclasses
6. When in doubt, prefer composition or sibling classes over deep inheritance
"""

if __name__ == "__main__":
    print("=== LSP-Compliant Shapes ===")
    shapes = [Rectangle(5, 10), Square(7)]
    for s in shapes:
        print(f"  {s.__class__.__name__}: area = {s.area()}")

    print("\n=== LSP-Compliant Birds ===")
    birds = [Eagle(), Penguin()]
    for b in birds:
        print(f"  {b.__class__.__name__}: {b.move()}, {b.eat()}")

    print("\n=== LSP-Compliant Senders ===")
    for sender in [EmailSender(), SMSSender()]:
        notify(sender, "Hello!")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robert C. Martin -- "The Liskov Substitution Principle" (original
#   article, PDF): subtypes must honor their base type's contract
#   https://web.archive.org/web/20151128004108/http://www.objectmentor.com/resources/articles/lsp.pdf
# - Wikipedia -- Liskov substitution principle: pre/postconditions and
#   parameter/return variance rules
#   https://en.wikipedia.org/wiki/Liskov_substitution_principle
# - Robert C. Martin -- "Design Principles and Design Patterns" (PDF):
#   the paper that framed the full SOLID set
#   https://web.archive.org/web/20150906155800/http://www.objectmentor.com/resources/articles/Principles_and_Patterns.pdf
# =============================================================================
