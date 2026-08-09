"""Extension 2 (Senior) -- undo coalescing: typing a word is one Ctrl-Z, not eight.

The core pushes one ``InsertText`` per call, so eight keystrokes are eight undo entries. Real
editors group a burst of typing into a single action and break the group on a word boundary, an
idle pause, a caret jump, or any non-typing edit.

What this adds is a ``CoalescingHistory`` that satisfies the same duck-typed interface ``Editor``
already expects from ``UndoStack`` (``apply`` / ``undo`` / ``redo`` / ``depths``) and delegates to
a real ``UndoStack`` underneath. Installing it is one assignment: ``editor.history = ...``.
Typing arrives as single-character ``InsertText`` commands; the history converts the first one
into a ``TypingRun`` and *extends that same command in place* for each subsequent keystroke.

Client-contract delta:

* ``depths`` no longer counts keystrokes. N characters may be one undo entry, and the label of
  that entry is ``"typing"``.
* The top of the undo stack is now **mutable while a run is open**. Anything that reads or
  replays commands must call ``break_run()`` first (``undo``, ``redo`` and every non-typing
  ``apply`` do this for you). ``open_run_text`` lets a caller see whether a run is live.
* Grouping is time-dependent, so the clock is injected. The default is ``time.monotonic``; tests
  pass a fake one. No sleeps anywhere.
* Multi-character inserts (paste, ``replace_all``, replace-selection macros) are never merged.
  Only single-character inserts look like keystrokes.

The invariant that has to survive: a command already on the *redo* stack must never be mutated,
or undo stops being exact. That is why undo and redo close the run before touching the inner
stack -- an open run and a non-empty redo stack cannot coexist, and ``main`` asserts it.
"""

from __future__ import annotations

import time
from typing import Callable

from solution import (
    Document,
    EditCommand,
    Editor,
    InsertText,
    UndoStack,
)

# ---------------------------------------------------------------------------
# A growable insert
# ---------------------------------------------------------------------------


def char_class(ch: str) -> str:
    """Keystrokes only merge with keystrokes of the same class -- that is the word boundary."""
    if ch.isspace():
        return "space"
    if ch.isalnum() or ch == "_":
        return "word"
    return "punct"


class TypingRun(EditCommand):
    """One burst of typing at a single spot. Undone and redone as a unit."""

    label = "typing"

    def __init__(self, pos: int, text: str) -> None:
        self.pos = pos
        self.text = text
        self._caret_before = 0

    @property
    def end(self) -> int:
        return self.pos + len(self.text)

    def execute(self, doc: Document) -> None:
        self._caret_before = doc.caret
        doc.buffer.insert(self.pos, self.text)
        doc.set_caret(self.end)

    def undo(self, doc: Document) -> None:
        doc.buffer.delete(self.pos, len(self.text))
        doc.set_caret(self._caret_before)

    def append(self, doc: Document, more: str) -> None:
        """Grow the run and the document together. Only legal while the run is open."""
        doc.buffer.insert(self.end, more)
        self.text += more
        doc.set_caret(self.end)


# ---------------------------------------------------------------------------
# The history that groups them
# ---------------------------------------------------------------------------


class CoalescingHistory:
    """Wraps an ``UndoStack`` and merges consecutive keystrokes into one entry.

    A run stays open while every one of these holds:
      * the next command is a single-character ``InsertText``,
      * it lands exactly at the end of the run (a caret jump breaks contiguity),
      * its character is the same class as the run's last character,
      * fewer than ``idle_gap`` seconds have passed since the last keystroke,
      * the run is shorter than ``max_run`` characters.
    A newline closes the run after being absorbed, so Enter is always its own undo step.
    """

    def __init__(
        self,
        inner: UndoStack | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        idle_gap: float = 1.0,
        max_run: int = 80,
    ) -> None:
        self._inner = inner or UndoStack()
        self._clock = clock
        self._idle_gap = idle_gap
        self._max_run = max_run
        self._run: TypingRun | None = None
        self._last_keystroke = 0.0

    # -- observation ---------------------------------------------------------

    @property
    def open_run_text(self) -> str | None:
        return None if self._run is None else self._run.text

    @property
    def depths(self) -> tuple[int, int]:
        return self._inner.depths

    def break_run(self) -> None:
        """Seal the open run. Idempotent, and safe to call from the UI on any caret move."""
        self._run = None

    # -- the UndoStack interface --------------------------------------------

    def apply(self, doc: Document, command: EditCommand) -> None:
        now = self._clock()
        if self._mergeable(command, now):
            assert isinstance(command, InsertText) and self._run is not None
            self._run.append(doc, command.text)
            self._last_keystroke = now
            if len(self._run.text) >= self._max_run or command.text == "\n":
                self.break_run()
            return

        self.break_run()
        if isinstance(command, InsertText) and len(command.text) == 1:
            run = TypingRun(command.pos, command.text)
            self._inner.apply(doc, run)
            self._last_keystroke = now
            if command.text != "\n":
                self._run = run
            return
        self._inner.apply(doc, command)

    def undo(self, doc: Document) -> str | None:
        self.break_run()  # never mutate a command that is about to move to the redo stack
        return self._inner.undo(doc)

    def redo(self, doc: Document) -> str | None:
        self.break_run()
        return self._inner.redo(doc)

    # -- internals -----------------------------------------------------------

    def _mergeable(self, command: EditCommand, now: float) -> bool:
        run = self._run
        if run is None or not isinstance(command, InsertText) or len(command.text) != 1:
            return False
        if command.pos != run.end:
            return False
        if now - self._last_keystroke > self._idle_gap:
            return False
        if len(run.text) >= self._max_run:
            return False
        return char_class(command.text) == char_class(run.text[-1])


class FakeClock:
    """Deterministic time. ``advance`` is the only way it ever moves."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def coalescing_editor(text: str = "", *, clock: Callable[[], float] = time.monotonic, **kwargs):
    """An ``Editor`` with grouped typing. Composition: the core class is not subclassed."""
    editor = Editor(text)
    editor.history = CoalescingHistory(clock=clock, **kwargs)  # type: ignore[assignment]
    return editor


def type_keys(editor: Editor, keys: str, clock: FakeClock, gap: float = 0.05) -> None:
    """Simulate a human typing, one character per call, advancing the fake clock between them."""
    for ch in keys:
        clock.advance(gap)
        editor.type_text(ch)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    plain = Editor("")
    for ch in "hello":
        plain.type_text(ch)
    print(f"core history for 5 keystrokes : depth {plain.history.depths[0]}")
    assert plain.history.depths == (5, 0), plain.history.depths

    editor = coalescing_editor("", clock=clock)
    history: CoalescingHistory = editor.history  # type: ignore[assignment]
    type_keys(editor, "hello", clock)
    print(f"coalescing history, same input : depth {history.depths[0]}")
    assert editor.text == "hello"
    assert history.depths == (1, 0), history.depths
    assert history.open_run_text == "hello", history.open_run_text

    print("\nthe piece table sees one contiguous run too")
    pieces_after_h = 1
    assert editor.doc.buffer.piece_count == pieces_after_h, editor.doc.buffer.piece_count
    print(f"  piece count after 5 keystrokes: {editor.doc.buffer.piece_count}")

    print("\na word boundary closes the run: space and the next word are separate entries")
    type_keys(editor, " world", clock)
    assert editor.text == "hello world"
    assert history.depths == (3, 0), history.depths  # 'hello' / ' ' / 'world'
    assert history.open_run_text == "world", history.open_run_text

    label = editor.undo()
    print(f"  one undo of {label!r} -> {editor.text!r}")
    assert label == "typing" and editor.text == "hello ", editor.text
    assert editor.doc.caret == 6, editor.doc.caret
    assert history.open_run_text is None, "undo must seal the run before popping it"
    assert editor.undo() == "typing" and editor.text == "hello"
    assert editor.undo() == "typing" and editor.text == ""
    assert editor.undo() is None and editor.text == ""

    print("\nredo replays each group as a unit")
    assert editor.redo() == "typing" and editor.text == "hello"
    assert editor.redo() == "typing" and editor.text == "hello "
    assert editor.redo() == "typing" and editor.text == "hello world"
    assert editor.redo() is None
    assert history.depths == (3, 0), history.depths

    print("\nan idle pause splits a run mid-word (clock is injected, no sleeps)")
    paused = coalescing_editor("", clock=(pause_clock := FakeClock()))
    paused_history: CoalescingHistory = paused.history  # type: ignore[assignment]
    type_keys(paused, "una", pause_clock)
    pause_clock.advance(5.0)
    type_keys(paused, "ble", pause_clock)
    print(f"  {paused.text!r} typed with a 5s think in the middle -> {paused_history.depths[0]} entries")
    assert paused.text == "unable"
    assert paused_history.depths == (2, 0), paused_history.depths
    assert paused.undo() == "typing" and paused.text == "una", paused.text

    print("\na caret jump breaks contiguity even with no pause")
    jumper = coalescing_editor("abcdef", clock=(jump_clock := FakeClock()))
    jump_history: CoalescingHistory = jumper.history  # type: ignore[assignment]
    jumper.move_to(0)
    type_keys(jumper, "XY", jump_clock)
    assert jumper.text == "XYabcdef", jumper.text
    assert jump_history.depths == (1, 0)
    jumper.move_to(len(jumper.text))
    type_keys(jumper, "Z", jump_clock)
    assert jumper.text == "XYabcdefZ", jumper.text
    assert jump_history.depths == (2, 0), jump_history.depths
    assert jumper.undo() == "typing" and jumper.text == "XYabcdef"
    assert jumper.undo() == "typing" and jumper.text == "abcdef"

    print("\nbackspace is not typing: it closes the run and stands alone")
    fixer = coalescing_editor("", clock=(fix_clock := FakeClock()))
    fix_history: CoalescingHistory = fixer.history  # type: ignore[assignment]
    type_keys(fixer, "teh", fix_clock)
    fixer.backspace()
    assert fix_history.open_run_text is None
    type_keys(fixer, "he", fix_clock)
    assert fixer.text == "tehe", fixer.text
    assert fix_history.depths == (3, 0), fix_history.depths  # 'teh' / delete / 'he'
    assert fixer.undo() == "typing" and fixer.text == "te"
    assert fixer.undo() == "delete" and fixer.text == "teh"
    assert fixer.undo() == "typing" and fixer.text == ""

    print("\nmulti-character inserts are pastes, never keystrokes")
    paster = coalescing_editor("", clock=(paste_clock := FakeClock()))
    paste_history: CoalescingHistory = paster.history  # type: ignore[assignment]
    type_keys(paster, "ab", paste_clock)
    paster.type_text("CDEF")  # a paste
    type_keys(paster, "gh", paste_clock)
    assert paster.text == "abCDEFgh", paster.text
    assert paste_history.depths == (3, 0), paste_history.depths
    assert paste_history.open_run_text == "gh"
    assert paster.undo() == "typing" and paster.text == "abCDEF"
    assert paster.undo() == "insert" and paster.text == "ab", "paste undoes as one insert"

    print("\nreplace_all is untouched: still exactly one entry, still one undo")
    bulk = coalescing_editor("red car, red bike", clock=(bulk_clock := FakeClock()))
    bulk_history: CoalescingHistory = bulk.history  # type: ignore[assignment]
    type_keys(bulk, "!", bulk_clock)
    assert bulk_history.open_run_text == "!"
    count = bulk.replace_all("red", "blue")
    assert count == 2 and bulk.text == "blue car, blue bike!", bulk.text
    assert bulk_history.open_run_text is None, "a macro must close the open run"
    assert bulk_history.depths == (2, 0), bulk_history.depths
    assert bulk.undo() is not None and bulk.text == "red car, red bike!"

    print("\nthe invariant: an open run never coexists with a pending redo")
    inv = coalescing_editor("", clock=(inv_clock := FakeClock()))
    inv_history: CoalescingHistory = inv.history  # type: ignore[assignment]
    type_keys(inv, "abc", inv_clock)
    inv.undo()
    assert inv_history.depths == (0, 1) and inv_history.open_run_text is None
    type_keys(inv, "z", inv_clock)
    assert inv_history.depths == (1, 0), "a new edit clears redo, as the core promises"
    assert inv.redo() is None and inv.text == "z"

    print("\na long paragraph is still chopped into bounded undo steps")
    long = coalescing_editor("", clock=(long_clock := FakeClock()), max_run=8)
    long_history: CoalescingHistory = long.history  # type: ignore[assignment]
    type_keys(long, "a" * 20, long_clock)
    assert long.text == "a" * 20
    assert long_history.depths == (3, 0), long_history.depths  # 8 / 8 / 4
    assert long.undo() == "typing" and long.text == "a" * 16, long.text

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
