"""Extension 1 — a drag-and-drop `MoveRange` command, and a policy that folds a drag into one entry.

What it adds
------------
`MoveRange(source, length, dest)` relocates a block of text: cut here, paste there, as one undo
entry. It is the first command in this problem that destroys *nothing* — the characters are still
in the document after it runs — so its `footprint` is a flat 64 bytes no matter how much text it
moves, and `undo` recovers the payload by slicing it back out of the receiver. `DeleteText` has to
carry its bytes; a move does not, and the budget notices.

`DragMergePolicy` is a Strategy decorator: it answers "yes" for two moves that form one continuous
drag (the second picks up exactly where the first put the block down) and delegates every other
pair to the policy it wraps, so typing keeps whatever granularity the app already chose.

Client-contract delta
---------------------
None. `Command` and `MergePolicy` are the two seams the core advertises, and this uses both without
touching `solution.py`: `manager.do(MoveRange(...))` works on an unmodified `UndoManager`, and
`DragMergePolicy(TypingMergePolicy())` is a drop-in for the `policy=` argument.
"""

from __future__ import annotations

from solution import (
    Command,
    DeleteText,
    DocumentError,
    Editor,
    FakeClock,
    HistoryBudget,
    InsertText,
    MergePolicy,
    NoMergePolicy,
    TextDocument,
    TypingMergePolicy,
    UndoManager,
)


class MoveRange(Command):
    """Move `length` characters from `source` to `dest`, where `dest` is an offset in the
    document *as the user sees it now* — before the block is lifted out.

    Two positions matter and they are not the same one. `dest` is what the drop cursor was over;
    `landing` is where the block actually ends up, which is `dest - length` for a rightward move
    because removing the block shifts everything after it left. Getting these confused is the whole
    bug surface of drag-and-drop, so `landing` is derived, never stored, and derived the same way
    for `execute`, for `undo`, and for the merge — a command that has never been executed can still
    say where its text will be.
    """

    __slots__ = ("source", "length", "dest")
    label = "Move"

    def __init__(self, source: int, length: int, dest: int) -> None:
        if length <= 0:
            raise DocumentError("move length must be positive")
        if source < 0 or dest < 0:
            raise DocumentError("move offsets must be non-negative")
        if source < dest < source + length:
            raise DocumentError(
                f"cannot drop a block inside itself: dest {dest} lies within [{source}, {source + length})"
            )
        self.source = source
        self.length = length
        self.dest = dest

    @property
    def landing(self) -> int:
        """Where the block sits after the move. Rightward drops shift left by their own length."""
        return self.dest - self.length if self.dest > self.source else self.dest

    def execute(self, doc: TextDocument) -> None:
        moved = doc.delete(self.source, self.length)
        doc.insert(self.landing, moved)

    def undo(self, doc: TextDocument) -> None:
        # No stored payload: the text was never destroyed, only relocated, so the receiver is the
        # cheapest place to keep it.
        moved = doc.delete(self.landing, self.length)
        doc.insert(self.source, moved)

    @property
    def footprint(self) -> int:
        return 64

    def merge_with(self, other: Command) -> Command | None:
        """One continuous drag: the second move must lift the block from exactly where this one
        dropped it, and move the same amount of text."""
        if not isinstance(other, MoveRange):
            return None
        if other.source != self.landing or other.length != self.length:
            return None
        final = other.landing
        # Re-express the second drop in the *original* coordinate frame, so a single MoveRange
        # from `self.source` lands the block where the pair of moves left it.
        dest = final + self.length if final >= self.source else final
        return MoveRange(self.source, self.length, dest)

    def __repr__(self) -> str:
        return f"MoveRange({self.source} +{self.length} -> {self.dest})"


class DragMergePolicy(MergePolicy):
    """Decorator over any other policy: owns the move case, delegates everything else.

    Composition rather than a subclass of `TypingMergePolicy` because the two rules are unrelated —
    an app that wants no typing coalescing at all still wants a drag to be one undo entry.
    """

    def __init__(self, inner: MergePolicy, *, window: float = 1.0) -> None:
        self.inner = inner
        self.window = window

    def should_merge(self, previous: Command, incoming: Command, gap: float) -> bool:
        if isinstance(previous, MoveRange) and isinstance(incoming, MoveRange):
            return gap <= self.window
        return self.inner.should_merge(previous, incoming, gap)

    @property
    def name(self) -> str:
        return f"DragMergePolicy({self.inner.name})"


class DragEditor:
    """Composition, not inheritance: holds an `Editor` for the gestures it already knows and adds
    the one it does not."""

    def __init__(self, manager: UndoManager) -> None:
        self._m = manager
        self.keys = Editor(manager)

    @property
    def text(self) -> str:
        return self._m.document.text

    def drag(self, source: int, length: int, dest: int) -> None:
        self._m.do(MoveRange(source, length, dest))


def main() -> None:
    clock = FakeClock()
    manager = UndoManager(
        TextDocument("alpha beta gamma"),
        policy=DragMergePolicy(TypingMergePolicy(window=0.5)),
        clock=clock,
    )
    editor = DragEditor(manager)

    # --- 1. a rightward drag: "alpha " to the end -------------------------
    editor.drag(0, 6, 16)
    assert editor.text == "beta gammaalpha ", editor.text
    assert manager.undo_depth == 1, manager.undo_depth
    assert manager.peek_undo() is not None and manager.peek_undo().label == "Move"
    print(f"dragged 'alpha ' to the end -> {editor.text!r} in {manager.undo_depth} undo entry")

    manager.undo()
    assert editor.text == "alpha beta gamma", editor.text
    print(f"undo put it back byte for byte: {editor.text!r}")
    manager.redo()
    assert editor.text == "beta gammaalpha "

    # --- 2. a leftward drag needs no offset correction --------------------
    clock.tick(5.0)
    editor.drag(10, 6, 0)
    assert editor.text == "alpha beta gamma", editor.text
    assert manager.undo_depth == 2, manager.undo_depth
    print(f"dragged it back leftward -> {editor.text!r} ({manager.undo_depth} entries)")

    # --- 3. one continuous drag collapses into one entry ------------------
    drag_manager = UndoManager(
        TextDocument("0123456789"),
        policy=DragMergePolicy(NoMergePolicy(), window=0.5),
        clock=clock,
    )
    dragger = DragEditor(drag_manager)
    clock.tick(0.1)
    dragger.drag(0, 2, 5)          # "01" -> position 3
    assert dragger.text == "2340156789", dragger.text
    clock.tick(0.1)
    dragger.drag(3, 2, 8)          # keep dragging: pick up where it landed
    assert dragger.text == "2345670189", dragger.text
    assert drag_manager.undo_depth == 1, drag_manager.labels()
    print(f"two drops of one drag -> {drag_manager.undo_depth} undo entry, text={dragger.text!r}")
    drag_manager.undo()
    assert dragger.text == "0123456789", dragger.text
    print(f"one undo rewound the whole drag: {dragger.text!r}")

    # --- 4. a pause between drops breaks the run --------------------------
    paused = UndoManager(
        TextDocument("0123456789"),
        policy=DragMergePolicy(NoMergePolicy(), window=0.5),
        clock=clock,
    )
    slow = DragEditor(paused)
    clock.tick(1.0)
    slow.drag(0, 2, 5)
    clock.tick(2.0)                # the user let go, thought, then dragged again
    slow.drag(3, 2, 8)
    depth = paused.undo_depth
    assert depth == 2, depth
    paused.undo()
    assert slow.text == "2340156789", slow.text
    print(f"a 2s pause between drops -> {depth} entries; one undo left {slow.text!r}")

    # --- 5. a move retains nothing, so the budget barely feels it ---------
    weighed = UndoManager(TextDocument("x" * 500), policy=NoMergePolicy(),
                          budget=HistoryBudget(max_entries=50, max_bytes=1 << 20))
    weighed.do(MoveRange(0, 200, 500))
    move_bytes = weighed.bytes_held
    weighed.do(DeleteText(0, 200))
    delete_bytes = weighed.bytes_held - move_bytes
    assert move_bytes == 64, move_bytes
    assert delete_bytes == 264, delete_bytes
    print(f"moving 200 chars costs {move_bytes}B of history; deleting 200 costs {delete_bytes}B")

    # --- 6. a drop inside the dragged block is rejected up front ----------
    try:
        MoveRange(2, 5, 4)
        raise AssertionError("dropping a block inside itself must raise")
    except DocumentError as exc:
        print(f"rejected before anything ran: {exc}")

    # --- 7. moves interleave with typing on the same stack ----------------
    mixed = UndoManager(TextDocument("cat dog"), policy=DragMergePolicy(TypingMergePolicy()),
                        clock=clock)
    clock.tick(5.0)
    mixed.do(MoveRange(0, 4, 7))
    assert mixed.document.text == "dogcat ", mixed.document.text
    clock.tick(5.0)
    mixed.do(InsertText(7, "!"))
    assert mixed.document.text == "dogcat !", mixed.document.text
    assert mixed.labels() == ["Move", "Typing"], mixed.labels()
    mixed.undo()
    mixed.undo()
    assert mixed.document.text == "cat dog", mixed.document.text
    print(f"move and typing share one stack {['Move', 'Typing']} -> rewound to "
          f"{mixed.document.text!r}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
