"""Extension 1 -- a Divider leaf widget and a StackLayout that overlays children.

What this adds
--------------
Two drop-ins that use seams the toolkit already exposes and requires no core change:

* ``Divider`` -- a ``Widget`` leaf that draws a horizontal rule. It measures as
  "as wide as you will let me, one row tall", which is the first widget in the
  toolkit that *wants* the whole offered width instead of its natural width.
* ``StackLayout`` -- a ``LayoutStrategy`` that gives every child the same origin,
  so children paint on top of one another in tree order. Measure reports the
  union (the max on each axis) rather than a sum.

Client-contract delta
---------------------
Purely additive. ``Divider`` is constructed like any other leaf and dropped into
any ``Container``; ``StackLayout`` is passed to ``Container(name, layout=...)``
exactly where ``RowLayout``/``ColumnLayout`` go. Nothing in ``solution.py``
changes, no existing call site behaves differently, and both new pieces honour
the existing rules: measure never returns more than the constraints offer, and
arrange places children in the rect it is handed.

One caveat inherited from the core: the toolkit fuses measure into arrange
(``ColumnLayout.arrange`` re-measures each child), so a strategy cannot centre a
child -- it never learns the leftover space separately from the child's wish.
``StackLayout`` therefore left-aligns every child rather than pretending to
centre; see extension 3 for what it would take to renegotiate that.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    Button,
    ColumnLayout,
    Constraints,
    Container,
    Label,
    LayoutStrategy,
    Rect,
    Renderer,
    Size,
    TerminalRenderer,
    UiApp,
    Widget,
)


class Divider(Widget):
    """Leaf: a horizontal rule that takes all the width it is offered."""

    def __init__(self, name: str, glyph: str = "-", style: str = "default") -> None:
        super().__init__(name, style)
        self.glyph = glyph

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        return Size(constraints.max_width, min(1, constraints.max_height))

    def paint_self(self, renderer: Renderer) -> None:
        if self.bounds.width <= 0 or self.bounds.height <= 0:
            return
        renderer.draw_text(self.bounds, self.glyph * self.bounds.width, self.style)


@dataclass(frozen=True, slots=True)
class StackLayout(LayoutStrategy):
    """Overlay: every child gets the same origin, later children paint on top."""

    def measure(
        self, children: Sequence[Widget], constraints: Constraints, renderer: Renderer
    ) -> Size:
        width = height = 0
        for child in children:
            size = child.measure(constraints, renderer)
            width = max(width, size.width)
            height = max(height, size.height)
        return Size(width, height)

    def arrange(self, children: Sequence[Widget], rect: Rect, renderer: Renderer) -> None:
        for child in children:
            size = child.measure(Constraints(rect.width, rect.height), renderer)
            child.arrange(
                Rect(rect.x, rect.y, min(size.width, rect.width), min(size.height, rect.height))
            )


def main() -> None:
    renderer = TerminalRenderer(Size(24, 8))

    # --- Divider: it fills the width the column offers it ------------------
    rule = Divider("rule", glyph="~")
    title = Label("title", "Order")
    column = Container("column", ColumnLayout()).add(title, rule)
    app = UiApp(column, renderer, Size(24, 8))
    app.layout()

    assert rule.bounds == Rect(0, 1, 24, 1), rule.bounds
    assert title.bounds == Rect(0, 0, 5, 1), title.bounds
    frame = app.render().splitlines()
    assert frame[0] == "Order", repr(frame[0])
    assert frame[1] == "~" * 24, repr(frame[1])

    # A narrower shell shrinks the divider, because it reads its constraints.
    narrow = UiApp(column, TerminalRenderer(Size(9, 4)), Size(9, 4))
    narrow.layout()
    assert rule.bounds.width == 9, rule.bounds

    # --- StackLayout: children share an origin ------------------------------
    back = Button("back", "OK")           # measures 2 + 2*2 = 6 wide, 3 tall
    front = Label("badge", "!!")          # measures 2 wide, 1 tall
    stack = Container("stack", StackLayout())
    stack.add(back, front)
    holder = Container("holder", ColumnLayout()).add(stack)
    stacked = UiApp(holder, TerminalRenderer(Size(20, 6)), Size(20, 6))
    stacked.layout()

    assert back.bounds == Rect(0, 0, 6, 3), back.bounds
    assert front.bounds == Rect(0, 0, 2, 1), front.bounds
    assert (back.bounds.x, back.bounds.y) == (front.bounds.x, front.bounds.y)
    assert stack.measure(Constraints(20, 6), renderer) == Size(6, 3), "union, not sum"

    # Painting order is tree order, so the badge lands on top of the button edge.
    painted = stacked.render().splitlines()
    assert painted[0] == "!!---|", repr(painted[0])

    # Hit-testing still prefers the topmost child, unchanged from the core rule.
    assert holder.hit_test(0, 0) is front, holder.hit_test(0, 0)
    assert holder.hit_test(4, 0) is back, holder.hit_test(4, 0)

    print("extension 1 ok")


if __name__ == "__main__":
    main()
