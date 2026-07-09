"""
=============================================================================
MODULE 4.10: Visitor Pattern
=============================================================================

INTENT: Represent an operation to be performed on elements of an object
        structure. Visitor lets you define a new operation without changing
        the classes of the elements on which it operates.

ANALOGY: A tax inspector visits different types of businesses. Each
         business type accepts the inspector differently, and the inspector
         applies different rules to each type.

WHEN TO USE:
  - You have a stable class hierarchy but need to add operations frequently
  - You want to perform operations across diverse classes without modifying them
  - Related operations should be grouped together (not scattered across classes)

=============================================================================
1. CLASSIC VISITOR (GoF — Double Dispatch)
=============================================================================

WHY DO WE NEED THIS?
Put area() on Shape and it works fine. Then perimeter() arrives, then render(),
then to_json(), then a tax calculation. Each one edits all three shape classes,
so Circle slowly accumulates geometry, drawing, serialization, and finance —
four unrelated reasons to change in one class, and an import of your JSON
library inside a class about radii. The shapes are STABLE; the operations are
what keep coming. Yet the shapes are what you keep editing.

Visitor flips the axis. An operation becomes one class — AreaCalculator below
holds every shape's area rule together, and adding PerimeterCalculator touches
no shape at all. Related logic that was scattered across the hierarchy is now
co-located, which also means it can share private helpers and state.

Now, why the odd accept() dance instead of a single visitor.visit(shape)?
Because Python — like Java and C++ — dispatches on the RECEIVER only.
Inside one visit() the visitor would have to ask `isinstance(shape, Circle)`,
which is the type-switch we were trying to delete. So we spend two dispatches
to buy static type-based selection:

    shape.accept(visitor)        # dispatch 1: on the shape's runtime type
    return visitor.visit_circle(self)   # dispatch 2: on the visitor's type

That is double dispatch. accept() carries no logic; its only job is to know
its own type and name the matching visit_* method. The behaviour is selected by
the pair (shape type, visitor type) — something neither object could pick on
its own.

The price is precisely the mirror image of the benefit, and it is why Visitor
is a bet on which axis grows. Adding an operation is cheap: one new visitor.
Adding a Hexagon is expensive: a visit_hexagon() on ShapeVisitor and on EVERY
visitor that already exists. Cheap operations, expensive types. This is the
"expression problem": you get to make one axis cheap, and the other becomes
the one that hurts. Ordinary methods on Shape make the opposite bet. Take
Visitor when the hierarchy has stopped moving and the operations have not.
"""

from abc import ABC, abstractmethod


# --- Element hierarchy (stable — rarely changes) ---

class Shape(ABC):
    @abstractmethod
    def accept(self, visitor: "ShapeVisitor"):
        """Double dispatch: shape calls visitor's type-specific method."""
        pass


class Circle(Shape):
    def __init__(self, radius: float):
        self.radius = radius

    def accept(self, visitor):
        return visitor.visit_circle(self)


class Rectangle(Shape):
    def __init__(self, width: float, height: float):
        self.width = width
        self.height = height

    def accept(self, visitor):
        return visitor.visit_rectangle(self)


class Triangle(Shape):
    def __init__(self, base: float, height: float):
        self.base = base
        self.height = height

    def accept(self, visitor):
        return visitor.visit_triangle(self)


# --- Visitor hierarchy (changes frequently — new operations) ---

class ShapeVisitor(ABC):
    @abstractmethod
    def visit_circle(self, circle: Circle): pass
    @abstractmethod
    def visit_rectangle(self, rect: Rectangle): pass
    @abstractmethod
    def visit_triangle(self, tri: Triangle): pass


class AreaCalculator(ShapeVisitor):
    """New operation: calculate area."""
    import math

    def visit_circle(self, circle):
        import math
        return math.pi * circle.radius ** 2

    def visit_rectangle(self, rect):
        return rect.width * rect.height

    def visit_triangle(self, tri):
        return 0.5 * tri.base * tri.height


class PerimeterCalculator(ShapeVisitor):
    """Another operation: calculate perimeter."""
    def visit_circle(self, circle):
        import math
        return 2 * math.pi * circle.radius

    def visit_rectangle(self, rect):
        return 2 * (rect.width + rect.height)

    def visit_triangle(self, tri):
        import math
        hypotenuse = math.sqrt(tri.base**2 + tri.height**2)
        return tri.base + tri.height + hypotenuse


class JSONSerializer(ShapeVisitor):
    """Yet another operation: serialize to JSON."""
    def visit_circle(self, circle):
        return {"type": "circle", "radius": circle.radius}

    def visit_rectangle(self, rect):
        return {"type": "rectangle", "width": rect.width, "height": rect.height}

    def visit_triangle(self, tri):
        return {"type": "triangle", "base": tri.base, "height": tri.height}


"""
DOUBLE DISPATCH explained:
  1. Client calls shape.accept(visitor)          → dispatch on shape type
  2. Shape calls visitor.visit_circle(self)       → dispatch on visitor type
  Two dispatches → correct method for (shape type, operation type) combination

Adding new operations: Create new Visitor class. ZERO changes to shapes.
Adding new shapes: Modify ALL visitors. (This is the trade-off!)


=============================================================================
2. PYTHONIC VISITOR — Using functools.singledispatch
=============================================================================

Python's singledispatch provides single dispatch on argument type:
"""

from functools import singledispatch


@singledispatch
def calculate_area(shape):
    raise NotImplementedError(f"No area formula for {type(shape)}")


@calculate_area.register(Circle)
def _(circle):
    import math
    return math.pi * circle.radius ** 2


@calculate_area.register(Rectangle)
def _(rect):
    return rect.width * rect.height


@calculate_area.register(Triangle)
def _(tri):
    return 0.5 * tri.base * tri.height


"""
singledispatch: cleaner but single dispatch (on one argument only).
Classic Visitor: double dispatch (on element AND visitor type).


=============================================================================
3. PYTHONIC VISITOR — Dict-Based Dispatch
=============================================================================
"""


def make_visitor(handlers):
    """Create a visitor from a dict of type → handler."""
    def visit(element):
        handler = handlers.get(type(element))
        if handler is None:
            raise TypeError(f"No handler for {type(element).__name__}")
        return handler(element)
    return visit


area_visitor = make_visitor(
    {
        Circle: lambda c: 3.14159 * c.radius ** 2,
        Rectangle: lambda r: r.width * r.height,
        Triangle: lambda t: 0.5 * t.base * t.height,
    }
)


"""
=============================================================================
4. REAL-WORLD: Document Export
=============================================================================
"""


class DocumentNode(ABC):
    @abstractmethod
    def accept(self, visitor): pass


class Heading(DocumentNode):
    def __init__(self, text: str, level: int = 1):
        self.text = text
        self.level = level

    def accept(self, visitor):
        return visitor.visit_heading(self)


class Paragraph(DocumentNode):
    def __init__(self, text: str):
        self.text = text

    def accept(self, visitor):
        return visitor.visit_paragraph(self)


class Image(DocumentNode):
    def __init__(self, url: str, alt: str = ""):
        self.url = url
        self.alt = alt

    def accept(self, visitor):
        return visitor.visit_image(self)


class HTMLExporter:
    def visit_heading(self, h):
        return f"<h{h.level}>{h.text}</h{h.level}>"

    def visit_paragraph(self, p):
        return f"<p>{p.text}</p>"

    def visit_image(self, img):
        return f'<img src="{img.url}" alt="{img.alt}"/>'


class MarkdownExporter:
    def visit_heading(self, h):
        return f"{'#' * h.level} {h.text}"

    def visit_paragraph(self, p):
        return f"\n{p.text}\n"

    def visit_image(self, img):
        return f"![{img.alt}]({img.url})"


class PlainTextExporter:
    def visit_heading(self, h):
        return f"\n{h.text.upper()}\n{'=' * len(h.text)}"

    def visit_paragraph(self, p):
        return p.text

    def visit_image(self, img):
        return f"[Image: {img.alt}]"


def export_document(nodes: list[DocumentNode], exporter) -> str:
    return "\n".join(node.accept(exporter) for node in nodes)


"""
=============================================================================
5. WHEN TO USE VISITOR
=============================================================================

USE when:
  ✅ Element hierarchy is STABLE (shapes, AST nodes, document elements)
  ✅ Operations change frequently (new exporters, calculators, validators)
  ✅ You want to group related operations in one class

DON'T USE when:
  ❌ Element hierarchy changes often (every new element → modify all visitors)
  ❌ Only 1-2 operations (just add methods directly)
  ❌ Single dispatch suffices (use @singledispatch)

TRADE-OFF:
  Easy to add: NEW OPERATIONS (new Visitor class)
  Hard to add: NEW ELEMENT TYPES (modify all Visitors)


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Visitor adds operations to stable class hierarchies without modifying them
2. Double dispatch: element.accept(visitor) → visitor.visit_type(element)
3. Easy to add new operations, hard to add new element types
4. Pythonic alternatives: @singledispatch, dict-based dispatch
5. Common uses: compilers (AST), document processing, shape operations
6. Only worth it when you frequently add new operations
"""

if __name__ == "__main__":
    shapes = [Circle(5), Rectangle(4, 6), Triangle(3, 8)]
    area_calc = AreaCalculator()
    perim_calc = PerimeterCalculator()
    json_ser = JSONSerializer()

    print("=== Classic Visitor ===")
    for shape in shapes:
        name = shape.__class__.__name__
        print(f"  {name}: area={shape.accept(area_calc):.2f}, "
              f"perimeter={shape.accept(perim_calc):.2f}")
        print(f"    JSON: {shape.accept(json_ser)}")

    print("\n=== singledispatch ===")
    for shape in shapes:
        print(f"  {shape.__class__.__name__}: area={calculate_area(shape):.2f}")

    print("\n=== Document Export ===")
    doc_nodes = [
        Heading("My Document", 1),
        Paragraph("This is the first paragraph."),
        Image("photo.jpg", "A photo"),
        Heading("Section 2", 2),
        Paragraph("More content here."),
    ]

    for exp_name, exporter in [("HTML", HTMLExporter()),
                                ("Markdown", MarkdownExporter()),
                                ("PlainText", PlainTextExporter())]:
        print(f"\n  --- {exp_name} ---")
        print(export_document(doc_nodes, exporter))


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Visitor: add operations to an object structure
#   without changing its element classes (double dispatch)
#   https://refactoring.guru/design-patterns/visitor
# - SourceMaking -- Visitor: separating algorithms from the structure
#   https://sourcemaking.com/design_patterns/visitor
# - GoF, "Design Patterns" -- Visitor chapter (no stable URL)
# =============================================================================
