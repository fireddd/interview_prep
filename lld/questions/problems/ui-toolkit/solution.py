"""Cross-Platform UI Toolkit -- widget abstractions bridged onto platform renderers.

Central abstraction: a Widget tree that knows nothing about pixels. Layout runs as a two-pass
measure/arrange over the tree, painting is delegated to a Renderer, and input is delivered by
hit-testing to a target and then walking the ancestor chain in capture and bubble phases.
Patterns: Bridge (Widget vs Renderer), Composite (Container holds Widgets), Strategy
(LayoutStrategy), Chain of Responsibility (event propagation), Template Method (Widget.paint).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Sequence

# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Size:
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    def contains(self, px: int, py: int) -> bool:
        return self.x <= px < self.x + self.width and self.y <= py < self.y + self.height

    def inset(self, by: int) -> Rect:
        return Rect(self.x + by, self.y + by, self.width - 2 * by, self.height - 2 * by)


@dataclass(frozen=True, slots=True)
class Constraints:
    """What a parent offers a child during measure. Children may use less, never more."""

    max_width: int
    max_height: int

    def shrink(self, dw: int, dh: int) -> Constraints:
        return Constraints(max(0, self.max_width - dw), max(0, self.max_height - dh))


# ---------------------------------------------------------------------------
# Renderer -- the implementor side of the Bridge
# ---------------------------------------------------------------------------


class Renderer(ABC):
    """Every drawing primitive the widget layer is allowed to use.

    Deliberately tiny. The wider this interface grows, the more work each new platform is,
    and the more widget code leaks platform assumptions.
    """

    @abstractmethod
    def measure_text(self, text: str) -> Size: ...

    @abstractmethod
    def draw_box(self, rect: Rect, label: str, style: str) -> None: ...

    @abstractmethod
    def draw_text(self, rect: Rect, text: str, style: str) -> None: ...

    def begin_frame(self, size: Size) -> None:
        """Optional hook: reset per-frame state."""

    def end_frame(self) -> str:
        """Return the rendered artifact -- a screen buffer, a markup string, a display list."""
        return ""


class TerminalRenderer(Renderer):
    """Paints into a character grid. One cell per character, so text is one row tall."""

    def __init__(self, size: Size) -> None:
        self._size = size
        self._grid: list[list[str]] = []
        self.begin_frame(size)

    def begin_frame(self, size: Size) -> None:
        self._size = size
        self._grid = [[" "] * size.width for _ in range(size.height)]

    def measure_text(self, text: str) -> Size:
        return Size(len(text), 1)

    def _put(self, x: int, y: int, ch: str) -> None:
        if 0 <= y < len(self._grid) and 0 <= x < len(self._grid[0]):
            self._grid[y][x] = ch

    def draw_box(self, rect: Rect, label: str, style: str) -> None:
        edge = "=" if style == "primary" else "-"
        for x in range(rect.x, rect.x + rect.width):
            self._put(x, rect.y, edge)
            self._put(x, rect.y + rect.height - 1, edge)
        for y in range(rect.y, rect.y + rect.height):
            self._put(rect.x, y, "|")
            self._put(rect.x + rect.width - 1, y, "|")
        if label:
            self.draw_text(Rect(rect.x + 2, rect.y + 1, rect.width - 4, 1), label, style)

    def draw_text(self, rect: Rect, text: str, style: str) -> None:
        rendered = text.upper() if style == "primary" else text
        for i, ch in enumerate(rendered[: max(0, rect.width)]):
            self._put(rect.x + i, rect.y, ch)

    def end_frame(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self._grid)


class HtmlRenderer(Renderer):
    """Emits absolutely positioned markup. Same widget tree, entirely different output."""

    def __init__(self, char_width: int = 8, line_height: int = 16) -> None:
        self._cw = char_width
        self._lh = line_height
        self._parts: list[str] = []

    def begin_frame(self, size: Size) -> None:
        self._parts = [f'<div class="root" style="width:{size.width * self._cw}px">']

    def measure_text(self, text: str) -> Size:
        return Size(len(text), 1)

    def _box_style(self, rect: Rect) -> str:
        return (
            f"left:{rect.x * self._cw}px;top:{rect.y * self._lh}px;"
            f"width:{rect.width * self._cw}px;height:{rect.height * self._lh}px"
        )

    def draw_box(self, rect: Rect, label: str, style: str) -> None:
        self._parts.append(f'<div class="box {style}" style="{self._box_style(rect)}">{label}</div>')

    def draw_text(self, rect: Rect, text: str, style: str) -> None:
        self._parts.append(f'<span class="{style}" style="{self._box_style(rect)}">{text}</span>')

    def end_frame(self) -> str:
        return "\n".join([*self._parts, "</div>"])


# ---------------------------------------------------------------------------
# Events -- capture, target, bubble
# ---------------------------------------------------------------------------


class EventType(Enum):
    CLICK = "click"
    KEY = "key"


class Phase(Enum):
    CAPTURE = "capture"
    BUBBLE = "bubble"


@dataclass(slots=True)
class Event:
    type: EventType
    x: int = 0
    y: int = 0
    key: str = ""
    target: Widget | None = None
    phase: Phase = Phase.BUBBLE
    _stopped: bool = False

    def stop_propagation(self) -> None:
        self._stopped = True

    @property
    def stopped(self) -> bool:
        return self._stopped


Handler = Callable[[Event], None]


# ---------------------------------------------------------------------------
# Widgets -- the abstraction side of the Bridge, and a Composite
# ---------------------------------------------------------------------------


class Widget(ABC):
    """A node in the UI tree. Knows its identity, its bounds and its handlers -- not its pixels."""

    def __init__(self, name: str, style: str = "default") -> None:
        self.name = name
        self.style = style
        self.visible = True
        self.enabled = True
        self.bounds = Rect(0, 0, 0, 0)
        self.parent: Container | None = None
        self._handlers: dict[tuple[EventType, Phase], list[Handler]] = {}

    # -- event registration --------------------------------------------------

    def on(self, event: EventType, handler: Handler, phase: Phase = Phase.BUBBLE) -> Widget:
        self._handlers.setdefault((event, phase), []).append(handler)
        return self

    def fire(self, event: Event) -> None:
        if not self.enabled:
            return  # a disabled widget is transparent to handlers but still occupies space
        for handler in self._handlers.get((event.type, event.phase), ()):
            handler(event)
            if event.stopped:
                return

    # -- layout: two passes over the tree ------------------------------------

    @abstractmethod
    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        """Bottom-up: how big do I want to be, given what my parent can offer?"""

    def arrange(self, rect: Rect) -> None:
        """Top-down: this is where you actually are. Containers override to place children."""
        self.bounds = rect

    # -- painting: Template Method -------------------------------------------

    def paint(self, renderer: Renderer) -> None:
        if not self.visible:
            return
        self.paint_self(renderer)
        for child in self.children():
            child.paint(renderer)

    @abstractmethod
    def paint_self(self, renderer: Renderer) -> None: ...

    def children(self) -> Sequence[Widget]:
        return ()

    # -- hit testing ---------------------------------------------------------

    def hit_test(self, x: int, y: int) -> Widget | None:
        if not self.visible or not self.bounds.contains(x, y):
            return None
        for child in reversed(self.children()):  # topmost child wins
            if hit := child.hit_test(x, y):
                return hit
        return self

    def path_from_root(self) -> list[Widget]:
        path: list[Widget] = []
        node: Widget | None = self
        while node is not None:
            path.append(node)
            node = node.parent
        path.reverse()
        return path

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name})"


class Label(Widget):
    """Leaf: a run of text, one line tall."""

    def __init__(self, name: str, text: str, style: str = "default") -> None:
        super().__init__(name, style)
        self.text = text

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        natural = renderer.measure_text(self.text)
        return Size(min(natural.width, constraints.max_width), natural.height)

    def paint_self(self, renderer: Renderer) -> None:
        renderer.draw_text(self.bounds, self.text, self.style)


class Button(Widget):
    """Leaf: a bordered, clickable box with a caption."""

    PADDING = 2

    def __init__(self, name: str, caption: str, style: str = "default") -> None:
        super().__init__(name, style)
        self.caption = caption
        self.clicks = 0
        self.on(EventType.CLICK, self._count)

    def _count(self, event: Event) -> None:
        self.clicks += 1

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        text = renderer.measure_text(self.caption)
        return Size(
            min(text.width + 2 * self.PADDING, constraints.max_width),
            min(text.height + 2, constraints.max_height),
        )

    def paint_self(self, renderer: Renderer) -> None:
        renderer.draw_box(self.bounds, self.caption, self.style if self.enabled else "disabled")


# ---------------------------------------------------------------------------
# Layout strategies
# ---------------------------------------------------------------------------


class LayoutStrategy(ABC):
    """How a container sizes and positions its children. The axis of variation containers have."""

    @abstractmethod
    def measure(
        self, children: Sequence[Widget], constraints: Constraints, renderer: Renderer
    ) -> Size: ...

    @abstractmethod
    def arrange(self, children: Sequence[Widget], rect: Rect, renderer: Renderer) -> None: ...


@dataclass(frozen=True, slots=True)
class ColumnLayout(LayoutStrategy):
    spacing: int = 0

    def measure(
        self, children: Sequence[Widget], constraints: Constraints, renderer: Renderer
    ) -> Size:
        width = height = 0
        for i, child in enumerate(children):
            size = child.measure(constraints.shrink(0, height), renderer)
            width = max(width, size.width)
            height += size.height + (self.spacing if i else 0)
        return Size(width, height)

    def arrange(self, children: Sequence[Widget], rect: Rect, renderer: Renderer) -> None:
        y = rect.y
        for i, child in enumerate(children):
            size = child.measure(Constraints(rect.width, rect.height), renderer)
            y += self.spacing if i else 0
            child.arrange(Rect(rect.x, y, min(size.width, rect.width), size.height))
            y += size.height


@dataclass(frozen=True, slots=True)
class RowLayout(LayoutStrategy):
    spacing: int = 1

    def measure(
        self, children: Sequence[Widget], constraints: Constraints, renderer: Renderer
    ) -> Size:
        width = height = 0
        for i, child in enumerate(children):
            size = child.measure(constraints.shrink(width, 0), renderer)
            width += size.width + (self.spacing if i else 0)
            height = max(height, size.height)
        return Size(width, height)

    def arrange(self, children: Sequence[Widget], rect: Rect, renderer: Renderer) -> None:
        x = rect.x
        for i, child in enumerate(children):
            size = child.measure(Constraints(rect.width, rect.height), renderer)
            x += self.spacing if i else 0
            child.arrange(Rect(x, rect.y, size.width, min(size.height, rect.height)))
            x += size.width


class Container(Widget):
    """Composite: holds children and defers their placement to a LayoutStrategy."""

    def __init__(
        self,
        name: str,
        layout: LayoutStrategy | None = None,
        style: str = "default",
        padding: int = 0,
    ) -> None:
        super().__init__(name, style)
        self.layout = layout or ColumnLayout()
        self.padding = padding
        self._children: list[Widget] = []

    def add(self, *widgets: Widget) -> Container:
        for widget in widgets:
            widget.parent = self
            self._children.append(widget)
        return self

    def children(self) -> Sequence[Widget]:
        return tuple(w for w in self._children if w.visible)

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        pad = 2 * self.padding
        inner = self.layout.measure(self.children(), constraints.shrink(pad, pad), renderer)
        return Size(min(inner.width + pad, constraints.max_width), inner.height + pad)

    def arrange(self, rect: Rect) -> None:
        self.bounds = rect

    def arrange_tree(self, rect: Rect, renderer: Renderer) -> None:
        self.bounds = rect
        self.layout.arrange(self.children(), rect.inset(self.padding), renderer)
        for child in self.children():
            if isinstance(child, Container):
                child.arrange_tree(child.bounds, renderer)

    def paint_self(self, renderer: Renderer) -> None:
        if self.style != "default":
            renderer.draw_box(self.bounds, "", self.style)


# ---------------------------------------------------------------------------
# The application shell -- ties tree, renderer and input together
# ---------------------------------------------------------------------------


class UiApp:
    """Owns the root widget and one renderer. Swapping the renderer swaps the platform."""

    def __init__(self, root: Container, renderer: Renderer, size: Size) -> None:
        self.root = root
        self.renderer = renderer
        self.size = size

    def layout(self) -> None:
        """Measure the tree, then arrange it. Two passes, never interleaved."""
        self.root.measure(Constraints(self.size.width, self.size.height), self.renderer)
        self.root.arrange_tree(Rect(0, 0, self.size.width, self.size.height), self.renderer)

    def render(self) -> str:
        self.renderer.begin_frame(self.size)
        self.root.paint(self.renderer)
        return self.renderer.end_frame()

    def dispatch(self, event: Event) -> list[str]:
        """Hit-test to a target, then run capture down the chain and bubble back up.

        Returns the visiting order, which is what makes the phase model testable.
        """
        target = self.root.hit_test(event.x, event.y) or self.root
        event.target = target
        chain = target.path_from_root()
        visited: list[str] = []
        for phase, order in ((Phase.CAPTURE, chain), (Phase.BUBBLE, list(reversed(chain)))):
            event.phase = phase
            for widget in order:
                visited.append(f"{phase.value}:{widget.name}")
                widget.fire(event)
                if event.stopped:
                    return visited
        return visited


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_form() -> tuple[Container, Button, Button]:
    save = Button("save", "Save", style="primary")
    cancel = Button("cancel", "Cancel")
    buttons = Container("buttons", RowLayout(spacing=2)).add(save, cancel)
    panel = Container("panel", ColumnLayout(spacing=1), style="panel", padding=1)
    panel.add(Label("title", "New Order", style="primary"), Label("hint", "Ctrl-S to save"))
    panel.add(buttons)
    root = Container("root", ColumnLayout()).add(panel)
    return root, save, cancel


def demo() -> None:
    root, save, cancel = build_form()
    app = UiApp(root, TerminalRenderer(Size(34, 11)), Size(34, 11))
    app.layout()

    print("terminal renderer")
    print(app.render())
    assert save.bounds.width == len("Save") + 4, save.bounds
    assert cancel.bounds.x > save.bounds.x, "row layout places cancel to the right of save"
    print(f"\n  save   -> {save.bounds}")
    print(f"  cancel -> {cancel.bounds}")

    print("\nsame tree, HTML renderer -- this is the Bridge")
    html_app = UiApp(root, HtmlRenderer(), Size(34, 11))
    html_app.layout()
    markup = html_app.render()
    print("\n".join(markup.splitlines()[:4]))
    assert 'class="box primary"' in markup, "the Save button keeps its style"
    assert markup.count("<div") == 4, markup.count("<div")

    print("\nclicking Save: capture down, then bubble up")
    log: list[str] = []
    root.on(EventType.CLICK, lambda e: log.append("root heard it"))
    order = app.dispatch(Event(EventType.CLICK, x=save.bounds.x + 1, y=save.bounds.y + 1))
    print(f"  path: {' -> '.join(order)}")
    assert order[0] == "capture:root" and order[-1] == "bubble:root"
    assert save.clicks == 1 and log == ["root heard it"]

    print("\na handler can stop the event before it reaches the root")
    panel = root.children()[0]
    panel.on(EventType.CLICK, lambda e: e.stop_propagation())
    log.clear()
    order = app.dispatch(Event(EventType.CLICK, x=cancel.bounds.x + 1, y=cancel.bounds.y + 1))
    print(f"  path: {' -> '.join(order)}")
    assert order[-1] == "bubble:panel" and log == [], "root must not see a stopped event"
    assert cancel.clicks == 1

    print("\na disabled widget still occupies space but runs no handlers")
    cancel.enabled = False
    app.dispatch(Event(EventType.CLICK, x=cancel.bounds.x + 1, y=cancel.bounds.y + 1))
    assert cancel.clicks == 1, "disabled button must not count the click"
    print(f"  cancel.clicks stayed at {cancel.clicks}")

    print("\nhiding a widget re-flows the layout on the next pass")
    before_y = save.bounds.y
    hint = next(w for w in panel.children() if w.name == "hint")
    hint.visible = False
    app.layout()
    assert save.bounds.y < before_y, (before_y, save.bounds.y)
    assert cancel.bounds.y == save.bounds.y, "the row stays aligned"
    print(f"  the button row moved from y={before_y} to y={save.bounds.y}")

    print("\nclicks outside every child land on the root")
    order = app.dispatch(Event(EventType.CLICK, x=33, y=10))
    assert order[0] == "capture:root", order
    print(f"  path: {' -> '.join(order)}")

    print("\nall ui-toolkit assertions passed")


if __name__ == "__main__":
    demo()
