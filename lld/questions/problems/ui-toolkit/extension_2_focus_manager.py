"""Extension 2 -- focus management and keyboard traversal over a mutating tree.

What this adds
--------------
A ``FocusManager`` that layers keyboard focus onto the existing widget tree:

* ``Focusable`` marks which widgets can take focus (a mixin flag stored in a
  side table, so no ``Widget`` subclass is required).
* Tab order is *derived*, not stored: it is the depth-first, visible, enabled
  traversal of the tree at the moment you ask. Adding, hiding, disabling or
  removing widgets therefore cannot desynchronise an index -- there is no index
  to desynchronise. The manager remembers the focused *widget*, and re-derives
  its position on every ``focus_next``/``focus_prev``.
* When the focused widget leaves the order (hidden, disabled, or detached), the
  manager does not silently reset to the first tab stop. It resolves the
  *successor* of where that widget used to be, using a remembered predecessor
  anchor -- so tabbing after a deletion continues from the hole, not from the top.
* ``KeyRouter`` dispatches ``EventType.KEY`` through the real capture/bubble
  machinery of ``UiApp`` by targeting the focused widget instead of hit-testing.

Client-contract delta
---------------------
Additive, but it introduces state that must stay consistent with existing
invariants:

* ``UiApp.dispatch`` hit-tests by coordinate. Key events have no coordinate, so
  ``KeyRouter.press`` builds the chain from ``focused.path_from_root()`` and runs
  the same two-phase walk, returning the same ``["capture:name", ...]`` shape.
  Capture-phase ``stop_propagation`` must cancel the bubble phase entirely --
  the router preserves that, and a stopped key event also suppresses the default
  focus move, which is the intended escape hatch for a widget that wants Tab.
* ``enabled`` already means "occupies space but runs no handlers". Focus honours
  that reading: a disabled widget is skipped by traversal and cannot be focused.
* ``visible`` already re-flows layout. Focus reuses ``Container.children()``,
  which filters invisible widgets, so hiding a widget removes it from tab order
  with no extra bookkeeping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

from solution import (
    Button,
    ColumnLayout,
    Container,
    Event,
    EventType,
    Phase,
    RowLayout,
    Size,
    TerminalRenderer,
    UiApp,
    Widget,
)


@dataclass(slots=True)
class FocusManager:
    """Derives tab order from the live tree; remembers a widget, never an index."""

    root: Container
    _focused: Widget | None = None
    _anchor: Widget | None = None  # last widget that preceded the focused one
    _focusable: set[int] = field(default_factory=set)

    # -- registration --------------------------------------------------------

    def register(self, *widgets: Widget) -> FocusManager:
        for widget in widgets:
            self._focusable.add(id(widget))
        return self

    def is_focusable(self, widget: Widget) -> bool:
        return id(widget) in self._focusable and widget.visible and widget.enabled

    # -- derived order -------------------------------------------------------

    def _walk(self, node: Widget) -> Iterator[Widget]:
        if not node.visible:
            return
        if self.is_focusable(node):
            yield node
        for child in node.children():
            yield from self._walk(child)

    def tab_order(self) -> list[Widget]:
        return list(self._walk(self.root))

    # -- focus state ---------------------------------------------------------

    @property
    def focused(self) -> Widget | None:
        if self._focused is not None and not self.is_focusable(self._focused):
            return None
        return self._focused

    def focus(self, widget: Widget | None) -> Widget | None:
        if widget is None:
            self._focused = self._anchor = None
            return None
        if not self.is_focusable(widget):
            raise ValueError(f"{widget!r} is not focusable")
        order = self.tab_order()
        index = order.index(widget)
        self._anchor = order[index - 1] if index else None
        self._focused = widget
        return widget

    def _resume_index(self, order: list[Widget]) -> int:
        """Where the cursor sits now, as an index into a freshly derived order.

        Returns -1 when there is nothing to resume from, so ``+1`` lands on 0.
        """
        current = self.focused
        if current is not None:
            return order.index(current)
        # The focused widget vanished. Resume from the anchor that preceded it,
        # walking back through anchors that also vanished.
        anchor = self._anchor
        seen: set[int] = set()
        while anchor is not None and id(anchor) not in seen:
            seen.add(id(anchor))
            if anchor in order:
                return order.index(anchor)
            anchor = anchor.parent
        return -1

    def focus_next(self) -> Widget | None:
        order = self.tab_order()
        if not order:
            self._focused = self._anchor = None
            return None
        index = (self._resume_index(order) + 1) % len(order)
        return self.focus(order[index])

    def focus_prev(self) -> Widget | None:
        order = self.tab_order()
        if not order:
            self._focused = self._anchor = None
            return None
        resume = self._resume_index(order)
        index = (resume - 1) % len(order) if resume >= 0 else len(order) - 1
        return self.focus(order[index])


@dataclass(slots=True)
class KeyRouter:
    """Sends key events down/up the focused widget's ancestor chain."""

    app: UiApp
    focus: FocusManager
    NEXT: str = "Tab"
    PREV: str = "ShiftTab"

    def press(self, key: str) -> list[str]:
        target = self.focus.focused
        if target is None:
            target = self.focus.focus_next()
        if target is None:
            return []
        event = Event(EventType.KEY, key=key, target=target)
        chain = target.path_from_root()
        visited: list[str] = []
        for phase, order in ((Phase.CAPTURE, chain), (Phase.BUBBLE, list(reversed(chain)))):
            event.phase = phase
            for widget in order:
                visited.append(f"{phase.value}:{widget.name}")
                widget.fire(event)
                if event.stopped:
                    return visited
        if key == self.NEXT:
            self.focus.focus_next()
        elif key == self.PREV:
            self.focus.focus_prev()
        return visited


def build() -> tuple[UiApp, Container, dict[str, Button]]:
    save = Button("save", "Save", style="primary")
    cancel = Button("cancel", "Cancel")
    reset = Button("reset", "Reset")
    row = Container("row", RowLayout(spacing=1)).add(save, cancel)
    panel = Container("panel", ColumnLayout(spacing=1), padding=1).add(row, reset)
    root = Container("root", ColumnLayout()).add(panel)
    app = UiApp(root, TerminalRenderer(Size(40, 12)), Size(40, 12))
    app.layout()
    return app, root, {"save": save, "cancel": cancel, "reset": reset}


def main() -> None:
    app, root, b = build()
    focus = FocusManager(root).register(b["save"], b["cancel"], b["reset"])

    # --- order is depth-first over the live tree ----------------------------
    assert [w.name for w in focus.tab_order()] == ["save", "cancel", "reset"]
    assert focus.focused is None

    assert focus.focus_next() is b["save"]
    assert focus.focus_next() is b["cancel"]
    assert focus.focus_next() is b["reset"]
    assert focus.focus_next() is b["save"], "tab wraps"
    assert focus.focus_prev() is b["reset"], "shift-tab wraps backwards"

    # --- adding a widget mid-session joins the order in tree position -------
    focus.focus(b["save"])
    extra = Button("apply", "Apply")
    row = next(w for w in root.children()[0].children() if w.name == "row")
    row.add(extra)
    focus.register(extra)
    app.layout()
    assert [w.name for w in focus.tab_order()] == ["save", "cancel", "apply", "reset"]
    assert focus.focus_next() is b["cancel"]
    assert focus.focus_next() is extra, "the new button is reachable without re-seeding"

    # --- hiding the focused widget resumes from the hole, not from the top --
    focus.focus(b["cancel"])
    b["cancel"].visible = False
    app.layout()
    assert focus.focused is None, "a hidden widget cannot hold focus"
    assert [w.name for w in focus.tab_order()] == ["save", "apply", "reset"]
    assert focus.focus_next() is extra, "resume after the hole, not at save"

    b["cancel"].visible = True
    app.layout()
    assert [w.name for w in focus.tab_order()] == ["save", "cancel", "apply", "reset"]

    # --- disabling follows the same reading of `enabled` as event dispatch --
    focus.focus(extra)
    extra.enabled = False
    assert focus.focused is None
    assert [w.name for w in focus.tab_order()] == ["save", "cancel", "reset"]
    assert focus.focus_next() is b["reset"], "skips the disabled widget, resumes after it"
    extra.enabled = True

    # --- key events run the real two-phase walk -----------------------------
    router = KeyRouter(app, focus)
    seen: list[str] = []
    b["save"].on(EventType.KEY, lambda e: seen.append(f"save:{e.key}"))
    root.on(EventType.KEY, lambda e: seen.append(f"root:{e.key}"), phase=Phase.CAPTURE)

    focus.focus(b["save"])
    order = router.press("Enter")
    assert order == [
        "capture:root",
        "capture:panel",
        "capture:row",
        "capture:save",
        "bubble:save",
        "bubble:row",
        "bubble:panel",
        "bubble:root",
    ], order
    assert seen == ["root:Enter", "save:Enter"], seen
    assert focus.focused is b["save"], "a non-Tab key does not move focus"

    # Tab moves focus after the event has fully propagated.
    seen.clear()
    router.press("Tab")
    assert focus.focused is b["cancel"], focus.focused

    # --- capture-phase stop cancels the bubble AND the default focus move ---
    row.on(EventType.KEY, lambda e: e.stop_propagation(), phase=Phase.CAPTURE)
    seen.clear()
    order = router.press("Tab")
    assert order == ["capture:root", "capture:panel", "capture:row"], order
    assert seen == ["root:Tab"], seen
    assert focus.focused is b["cancel"], "a stopped Tab must not move focus"

    print("extension 2 ok")


if __name__ == "__main__":
    main()
