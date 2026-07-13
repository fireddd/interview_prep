"""
=============================================================================
MODULE 1.2: Open/Closed Principle (OCP)
=============================================================================

DEFINITION: Software entities should be OPEN for extension but CLOSED for
            modification.

Translation: You should be able to ADD new behavior WITHOUT CHANGING
             existing code.

=============================================================================
1. THE PROBLEM — Why We Need OCP
=============================================================================

Every time you modify existing code:
  - You risk introducing bugs in working features
  - You need to re-test everything the code touches
  - You create merge conflicts if others are working on it

The if/elif anti-pattern:
"""


# ❌ VIOLATION — Every new shape requires modifying this function
def calculate_area_bad(shape):
    if shape["type"] == "circle":
        import math
        return math.pi * shape["radius"] ** 2
    elif shape["type"] == "rectangle":
        return shape["width"] * shape["height"]
    elif shape["type"] == "triangle":
        return 0.5 * shape["base"] * shape["height"]
    # Every new shape = modify this function = OCP violation!


"""
=============================================================================
2. THE SOLUTION — Extend, Don't Modify
=============================================================================

APPROACH 1: Polymorphism (class hierarchy)
"""

from abc import ABC, abstractmethod
import math


class Shape(ABC):
    @abstractmethod
    def area(self) -> float:
        pass


class CircleShape(Shape):
    def __init__(self, radius):
        self._radius = radius

    def area(self):
        return math.pi * self._radius ** 2


class RectangleShape(Shape):
    def __init__(self, width, height):
        self._width = width
        self._height = height

    def area(self):
        return self._width * self._height


# Adding a new shape? Just create a new class. NO existing code changes.
class TriangleShape(Shape):
    def __init__(self, base, height):
        self._base = base
        self._height = height

    def area(self):
        return 0.5 * self._base * self._height


def total_area(shapes: list[Shape]) -> float:
    """This function NEVER needs to change, regardless of new shapes."""
    return sum(s.area() for s in shapes)


"""
APPROACH 2: Strategy Pattern (Pythonic — dict of functions)
"""


AREA_CALCULATORS = {}


def register_area(shape_type):
    def decorator(func):
        AREA_CALCULATORS[shape_type] = func
        return func
    return decorator


"""
DESUGARING `@register_area("circle")` — why this is Open/Closed at RUNTIME

Notice `@register_area("circle")` has parentheses — it's a decorator FACTORY, the
exact three-layer shape from Day 4's `@retry(...)`. The `@` line is just sugar;
Python rewrites it into plain calls. For:

    @register_area("circle")
    def circle_area(radius): ...

Python does, top to bottom:

    circle_area = register_area("circle")(circle_area)
                  └──── call #1 ────────┘└──── call #2 ────┘

  Call #1  register_area("circle")     runs FIRST. Takes the CONFIG (the shape
                                        name) and RETURNS the inner `decorator`
                                        function, which has closed over
                                        shape_type="circle".
  Call #2  decorator(circle_area)      runs next. Takes the FUNCTION, stores it
                                        in AREA_CALCULATORS["circle"], and returns
                                        `func` UNCHANGED (note: not a wrapper — we
                                        only wanted the side effect of registering).

So after the two calls, `circle_area` is still the original function AND the
registry now has "circle" → circle_area. Two layers of parentheses = two calls =
the factory pattern; the config (`"circle"`) is baked into the returned decorator
via a closure, which is how `decorator` still "knows" the name at call #2.

WHY THIS IS OPEN/CLOSED. Look at `calculate_area` below — it does NOT contain a
single `if shape_type == ...`. It just looks the name up in the dict. To add a
new shape (see the triangle further down) you write a NEW function with a NEW
`@register_area(...)` line — and you EDIT NOTHING that already exists. No dispatch
code changes, no existing calculator changes. New behavior arrives purely by
ADDING code. Contrast `calculate_area_bad` at the top: every new shape forced an
edit to its `if/elif` chain. The registry moved the dispatch table from
hardcoded-branches (closed only) to a dict you extend at import time (open for
extension). That is OCP achieved at runtime, by registration rather than editing.
"""


@register_area("circle")
def circle_area(radius):
    return math.pi * radius ** 2


@register_area("rectangle")
def rectangle_area(width, height):
    return width * height


def calculate_area(shape_type, **kwargs):
    calculator = AREA_CALCULATORS.get(shape_type)
    if not calculator:
        raise ValueError(f"Unknown shape: {shape_type}")
    return calculator(**kwargs)


# Adding triangle? Just register it. ZERO changes to existing code:
@register_area("triangle")
def triangle_area(base, height):
    return 0.5 * base * height


"""
APPROACH 3: Plugin system with __init_subclass__
"""


class Formatter:
    _formats = {}

    def __init_subclass__(cls, format_name=None, **kwargs):
        super().__init_subclass__(**kwargs)
        if format_name:
            Formatter._formats[format_name] = cls

    @classmethod
    def get(cls, name):
        return cls._formats[name]()

    def format(self, data):
        raise NotImplementedError


class JSONFormatter(Formatter, format_name="json"):
    def format(self, data):
        import json
        return json.dumps(data)


class CSVFormatter(Formatter, format_name="csv"):
    def format(self, data):
        return ",".join(str(v) for v in data.values())


# New format? Just create a new subclass. Auto-registered!


"""
=============================================================================
3. DETECTING OCP VIOLATIONS
=============================================================================

RED FLAGS:
  ❌ if/elif chains that check object type or string type
  ❌ Adding a new feature requires changing existing switch/if blocks
  ❌ isinstance() checks scattered through the code
  ❌ Comments like "add new types here"
  ❌ Same enum/type checked in multiple places

GREEN FLAGS (OCP-compliant):
  ✅ New features = new classes/functions, existing code untouched
  ✅ Plugin/registry pattern
  ✅ Strategy pattern (swappable behavior)
  ✅ Polymorphism (same interface, different implementations)


=============================================================================
4. PYTHON MAKES OCP EASIER
=============================================================================

Python's dynamic features make extension easy:

  1. Duck typing       — no interface declaration needed
  2. First-class funcs — pass new behavior as functions
  3. Dict registries   — map names to callables
  4. __init_subclass__ — auto-registration of new types
  5. Decorators        — add behavior without modifying
  6. Monkey patching   — modify classes at runtime (use cautiously!)


=============================================================================
5. WHEN OCP IS OVERKILL
=============================================================================

Don't over-engineer for changes that will NEVER happen:

  - If you have 2-3 types and they'll never grow, if/elif is fine
  - If the variation is truly stable (days of week, card suits), hardcode
  - Premature abstraction is worse than a simple if/elif

APPLY OCP when:
  - You've ALREADY seen the pattern of "add new type → modify code"
  - The area of code changes frequently
  - Multiple developers work on the same code path
  - You're building a library/framework for others


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. OCP = Add new behavior by writing new code, not changing old code
2. Techniques: polymorphism, strategy pattern, plugin registry, decorators
3. Python's dict + functions is the simplest OCP implementation
4. Look for if/elif type-checking chains as the #1 OCP smell
5. Don't over-apply — simple stable code doesn't need OCP patterns
"""

if __name__ == "__main__":
    print("=== Polymorphism approach ===")
    shapes = [CircleShape(5), RectangleShape(4, 6), TriangleShape(3, 8)]
    for s in shapes:
        print(f"  {s.__class__.__name__}: area = {s.area():.2f}")
    print(f"  Total: {total_area(shapes):.2f}")

    print("\n=== Registry approach ===")
    print(f"  circle: {calculate_area('circle', radius=5):.2f}")
    print(f"  rectangle: {calculate_area('rectangle', width=4, height=6):.2f}")
    print(f"  triangle: {calculate_area('triangle', base=3, height=8):.2f}")

    print("\n=== Plugin approach ===")
    data = {"name": "Alice", "age": 30}
    for fmt_name in Formatter._formats:
        f = Formatter.get(fmt_name)
        print(f"  {fmt_name}: {f.format(data)}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robert C. Martin -- "The Open-Closed Principle" (original article,
#   PDF): open for extension, closed for modification
#   https://web.archive.org/web/20260622104121/http://objectmentor.com/resources/articles/ocp.pdf
# - Uncle Bob (Clean Coder blog) -- The Open Closed Principle revisited
#   https://blog.cleancoder.com/uncle-bob/2014/05/12/TheOpenClosedPrinciple.html
# - Wikipedia -- Open-closed principle: Meyer's vs the polymorphic OCP
#   https://en.wikipedia.org/wiki/Open%E2%80%93closed_principle
# =============================================================================
