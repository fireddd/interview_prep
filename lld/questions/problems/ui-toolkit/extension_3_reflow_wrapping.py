"""Extension 3 -- width-dependent height, and a bounded layout contract to survive it.

What this adds
--------------
``WrapLabel``: a text widget whose *height* is a function of the *width* it is
given. Its natural size is one long line; squeeze it and it grows taller. Put one
inside a column whose width is chosen from the widest child, and measure and
arrange stop being two clean passes:

    measure -> the wrap label asks for 40x1
    arrange -> the column hands it 20 wide, so it becomes 20x3
    the column is now 2 rows too short, so its own measure was wrong
    re-measure -> the column reports 20x3, which may change the offered width...

The toolkit's core contract says "Two passes, never interleaved" (``UiApp.layout``)
and containers happily re-measure children inside ``arrange``. That is fine while
every widget's size is width-independent -- re-measuring is idempotent. A wrapping
widget breaks the idempotence, so this extension replaces the promise with an
explicit, bounded one.

Client-contract delta
---------------------
1. ``ReflowApp.layout()`` returns a ``LayoutResult`` instead of ``None``. The old
   ``UiApp.layout()`` returned nothing because there was nothing to say; now there
   is (``passes``, ``converged``, ``unstable``). ``UiApp`` is untouched and still
   works for width-independent trees -- ``ReflowApp`` composes one.
2. The toolkit now promises **at most ``max_passes`` (default 3) measure/arrange
   rounds**, and promises that layout **always terminates with a fully arranged,
   paintable tree** -- never a half-arranged one, never an exception.
3. Non-convergence is a reported condition, not a crash. ``LayoutResult.converged``
   is False and ``unstable`` names the widgets still moving. The final geometry is
   the last completed round, which is self-consistent for every widget that did
   settle.
4. ``MeasureCache`` makes the extra rounds affordable and, more importantly, makes
   "did anything change?" cheap and exact: a round converged iff every widget's
   arranged rect equals the previous round's.
5. New widget-level opt-in: a widget declares ``reflows = True`` to say "my height
   depends on my width". Widgets that do not declare it are assumed stable, which
   is why an all-``Label`` tree still converges in one round and pays nothing.

The tension is written up in extensions.md; the short version is that a fused
measure/arrange and a width-dependent widget cannot both be right, and the
resolution here is to keep the fusion (it is what makes the existing layout
strategies short) and pay for it with bounded iteration plus an honest failure
report, rather than to unfuse the passes and rewrite every strategy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    Button,
    ColumnLayout,
    Constraints,
    Container,
    Label,
    Rect,
    Renderer,
    RowLayout,
    Size,
    TerminalRenderer,
    UiApp,
    Widget,
)

# ---------------------------------------------------------------------------
# A widget whose height depends on the width it is handed
# ---------------------------------------------------------------------------


def wrap(words: list[str], width: int) -> list[str]:
    """Greedy word wrap. A word longer than `width` gets its own overlong line."""
    if width <= 0:
        return list(words)
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if len(candidate) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


class WrapLabel(Widget):
    """Leaf: multi-line text. Narrower means taller -- the whole point."""

    reflows = True

    def __init__(self, name: str, text: str, style: str = "default") -> None:
        super().__init__(name, style)
        self.words = text.split()
        self.lines: list[str] = [text]

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        natural = renderer.measure_text(" ".join(self.words)).width
        width = min(natural, constraints.max_width)
        lines = wrap(self.words, width)
        used = max((len(line) for line in lines), default=0)
        return Size(min(used, constraints.max_width), min(len(lines), constraints.max_height))

    def arrange(self, rect: Rect) -> None:
        # Committing the final wrap here is what makes paint agree with layout.
        self.bounds = rect
        self.lines = wrap(self.words, rect.width)

    def paint_self(self, renderer: Renderer) -> None:
        for i, line in enumerate(self.lines[: self.bounds.height]):
            renderer.draw_text(Rect(self.bounds.x, self.bounds.y + i, self.bounds.width, 1),
                               line, self.style)


class OscillatingLabel(WrapLabel):
    """Pathological: it never settles. Exists to prove non-convergence is reported.

    Given an even width it wants to be one wider; given an odd width it wants to
    be one narrower. No fixed point exists, so no number of passes will converge.
    """

    def measure(self, constraints: Constraints, renderer: Renderer) -> Size:
        seed = self.bounds.width or constraints.max_width
        want = seed + 1 if seed % 2 == 0 else max(1, seed - 1)
        return Size(min(want, constraints.max_width), 1)


# ---------------------------------------------------------------------------
# Caching + the bounded multi-pass driver
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class MeasureCache(Renderer):
    """Decorator around a Renderer: memoises text metrics within a layout round."""

    inner: Renderer
    hits: int = 0
    misses: int = 0
    _text: dict[str, Size] = field(default_factory=dict)

    def reset(self) -> None:
        self._text.clear()

    def measure_text(self, text: str) -> Size:
        if text in self._text:
            self.hits += 1
            return self._text[text]
        self.misses += 1
        size = self.inner.measure_text(text)
        self._text[text] = size
        return size

    def draw_box(self, rect: Rect, label: str, style: str) -> None:
        self.inner.draw_box(rect, label, style)

    def draw_text(self, rect: Rect, text: str, style: str) -> None:
        self.inner.draw_text(rect, text, style)

    def begin_frame(self, size: Size) -> None:
        self.inner.begin_frame(size)

    def end_frame(self) -> str:
        return self.inner.end_frame()


@dataclass(frozen=True, slots=True)
class LayoutResult:
    """What the toolkit now tells you about a layout it just performed."""

    passes: int
    converged: bool
    unstable: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return self.converged


class ReflowApp:
    """Composes a UiApp and runs measure/arrange until the geometry stops moving.

    The promise: at most `max_passes` rounds; on return the tree is always fully
    arranged and paintable; `converged` says whether the geometry is a fixed point.
    """

    def __init__(
        self,
        root: Container,
        renderer: Renderer,
        size: Size,
        max_passes: int = 3,
    ) -> None:
        if max_passes < 1:
            raise ValueError("layout needs at least one pass")
        self.cache = MeasureCache(renderer)
        self.app = UiApp(root, self.cache, size)
        self.max_passes = max_passes
        self.last: LayoutResult = LayoutResult(0, False)

    # -- geometry snapshotting ----------------------------------------------

    @staticmethod
    def _snapshot(node: Widget, into: dict[str, Rect]) -> dict[str, Rect]:
        into[node.name] = node.bounds
        for child in node.children():
            ReflowApp._snapshot(child, into)
        return into

    @staticmethod
    def _reflowing(node: Widget) -> bool:
        if getattr(node, "reflows", False):
            return True
        return any(ReflowApp._reflowing(child) for child in node.children())

    def layout(self) -> LayoutResult:
        # A tree with no width-dependent widget is stable by construction: one
        # round, and we do not pay for a verification round we do not need.
        budget = self.max_passes if self._reflowing(self.app.root) else 1
        history: list[dict[str, Rect]] = []
        for round_index in range(1, budget + 1):
            self.cache.reset()
            self.app.layout()
            current = self._snapshot(self.app.root, {})
            if history and current == history[-1]:
                self.last = LayoutResult(round_index, True)
                return self.last
            history.append(current)
        if budget == 1:
            self.last = LayoutResult(1, True)
            return self.last
        last, prior = history[-1], history[-2]
        moving = tuple(sorted(name for name, rect in last.items() if prior.get(name) != rect))
        self.last = LayoutResult(budget, False, moving)
        return self.last

    def render(self) -> str:
        return self.app.render()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    # --- 1. a wrap label really is width-dependent --------------------------
    renderer = TerminalRenderer(Size(30, 12))
    solo = WrapLabel("body", "ship the layout when it stops moving")
    assert solo.measure(Constraints(60, 12), renderer) == Size(36, 1), solo.measure(
        Constraints(60, 12), renderer
    )
    assert solo.measure(Constraints(14, 12), renderer) == Size(14, 3), solo.measure(
        Constraints(14, 12), renderer
    )
    assert wrap("ship the layout".split(), 8) == ["ship the", "layout"]

    # --- 2. inside a column it forces a second round ------------------------
    body = WrapLabel("body", "resize me and watch the height change")
    row = Container("row", RowLayout(spacing=1)).add(
        Button("ok", "OK"), Button("no", "No")
    )
    panel = Container("panel", ColumnLayout(spacing=1), padding=1).add(
        Label("title", "Notice"), body, row
    )
    root = Container("root", ColumnLayout()).add(panel)

    app = ReflowApp(root, TerminalRenderer(Size(20, 14)), Size(20, 14))
    result = app.layout()

    assert result.converged, result
    assert result.passes == 2, result  # one round to lay out, one to prove it stable
    # 20 wide minus the panel's padding leaves 18 offered; the greedy wrap only
    # consumes 16 of it, and the widget reports what it used, not what it was given.
    assert body.bounds.width == 16, body.bounds
    assert body.bounds.height == 3, body.bounds       # wrapped from 1 line to 3
    assert body.lines == ["resize me and", "watch the height", "change"], body.lines
    # The row below the wrapped text was pushed down by the extra two lines.
    assert row.bounds.y == body.bounds.y + body.bounds.height + 1, (row.bounds, body.bounds)
    assert app.render().splitlines()[3] == " resize me and", repr(
        app.render().splitlines()[3]
    )

    # --- 3. a narrower shell reflows to a taller body -----------------------
    narrow = ReflowApp(root, TerminalRenderer(Size(12, 16)), Size(12, 16))
    narrow_result = narrow.layout()
    assert narrow_result.converged, narrow_result
    assert body.bounds.width == 10 and body.bounds.height == 4, body.bounds
    assert body.lines == ["resize me", "and watch", "the height", "change"], body.lines

    # --- 4. the no-reflow fast path still costs exactly one pass ------------
    plain_root = Container("root", ColumnLayout()).add(
        Container("panel", ColumnLayout(spacing=1), padding=1).add(
            Label("title", "Plain"), Button("go", "Go")
        )
    )
    plain = ReflowApp(plain_root, TerminalRenderer(Size(20, 8)), Size(20, 8))
    plain_result = plain.layout()
    assert plain_result == LayoutResult(1, True, ()), plain_result

    # --- 5. the cache earns its keep across the repeated measures -----------
    counted = ReflowApp(root, TerminalRenderer(Size(20, 14)), Size(20, 14))
    counted.layout()
    assert counted.cache.hits > counted.cache.misses, (
        counted.cache.hits,
        counted.cache.misses,
    )

    # --- 6. non-convergence is reported, not raised -------------------------
    bad = OscillatingLabel("flip", "x")
    bad_root = Container("root", ColumnLayout()).add(
        Container("panel", ColumnLayout()).add(bad)
    )
    bad_app = ReflowApp(bad_root, TerminalRenderer(Size(9, 6)), Size(9, 6), max_passes=4)
    bad_result = bad_app.layout()

    assert bad_result.converged is False, bad_result
    assert bad_result.passes == 4, bad_result
    assert bad_result.unstable == ("flip", "panel"), bad_result.unstable
    assert bool(bad_result) is False, "LayoutResult is falsy when it did not settle"
    # The promise that survives: the tree is still fully arranged and paintable.
    assert bad.bounds.width > 0 and bad.bounds.height == 1, bad.bounds
    assert isinstance(bad_app.render(), str)

    # Raising the budget cannot rescue a widget with no fixed point.
    patient = ReflowApp(bad_root, TerminalRenderer(Size(9, 6)), Size(9, 6), max_passes=12)
    assert patient.layout().converged is False, "more passes, same answer"

    print("extension 3 ok")


if __name__ == "__main__":
    main()
