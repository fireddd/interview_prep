"""Text Editor -- a piece table buffer, a cursor, undoable commands and find/replace.

Central abstraction: PieceTable stores the document as an ordered list of spans into two
append-only buffers, so an edit anywhere is a list splice rather than a memmove. Document adds
a Cursor and a Selection; every mutation is an EditCommand pushed onto an UndoStack, and
replace-all is a MacroCommand so it undoes in one step. Patterns: Command (undo/redo),
Composite (MacroCommand), Strategy (SearchStrategy), Facade (Editor).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Iterator, Sequence

# ---------------------------------------------------------------------------
# Piece table
# ---------------------------------------------------------------------------


class Source(Enum):
    ORIGINAL = "original"
    ADDED = "added"


@dataclass(slots=True)
class Piece:
    """A span of one of the two buffers. Documents are lists of these, in display order."""

    source: Source
    start: int
    length: int


class PositionError(Exception):
    """An offset or range outside the document."""


class PieceTable:
    """The document as spans into an immutable original and an append-only add buffer.

    Neither buffer is ever mutated or reordered, which is what makes undo cheap and lets every
    span be recovered later. The cost is that reading is a walk over the piece list.
    """

    def __init__(self, text: str = "") -> None:
        self._original = text
        self._added: list[str] = []
        self._add_len = 0
        self._pieces: list[Piece] = [Piece(Source.ORIGINAL, 0, len(text))] if text else []
        self.length = len(text)

    # -- reading -------------------------------------------------------------

    def text(self) -> str:
        original = self._original
        added = "".join(self._added)
        parts = []
        for piece in self._pieces:
            buf = original if piece.source is Source.ORIGINAL else added
            parts.append(buf[piece.start : piece.start + piece.length])
        return "".join(parts)

    def substring(self, start: int, length: int) -> str:
        self._check(start, length)
        return self.text()[start : start + length]

    @property
    def piece_count(self) -> int:
        return len(self._pieces)

    # -- internals -----------------------------------------------------------

    def _check(self, pos: int, length: int = 0) -> None:
        if pos < 0 or length < 0 or pos + length > self.length:
            raise PositionError(f"range [{pos}, {pos + length}) outside 0..{self.length}")

    def _split_at(self, pos: int) -> int:
        """Ensure a piece boundary at `pos` and return the index of the piece starting there."""
        offset = 0
        for i, piece in enumerate(self._pieces):
            if offset == pos:
                return i
            if offset + piece.length > pos:
                cut = pos - offset
                tail = Piece(piece.source, piece.start + cut, piece.length - cut)
                piece.length = cut
                self._pieces.insert(i + 1, tail)
                return i + 1
            offset += piece.length
        return len(self._pieces)

    # -- writing -------------------------------------------------------------

    def insert(self, pos: int, text: str) -> None:
        if not text:
            return
        self._check(pos)
        start = self._add_len
        self._added.append(text)
        self._add_len += len(text)
        index = self._split_at(pos)
        # Typing coalesces: consecutive keystrokes extend the previous piece instead of
        # appending a new one, which keeps the piece list from growing per character.
        if index > 0:
            prev = self._pieces[index - 1]
            if prev.source is Source.ADDED and prev.start + prev.length == start:
                prev.length += len(text)
                self.length += len(text)
                return
        self._pieces.insert(index, Piece(Source.ADDED, start, len(text)))
        self.length += len(text)

    def delete(self, pos: int, length: int) -> str:
        """Remove a range and return what was removed, so the command can undo itself."""
        if length == 0:
            return ""
        self._check(pos, length)
        removed = self.substring(pos, length)
        self._split_at(pos)
        self._split_at(pos + length)
        kept: list[Piece] = []
        offset = 0
        for piece in self._pieces:
            if pos <= offset < pos + length:
                offset += piece.length
                continue
            kept.append(piece)
            offset += piece.length
        self._pieces = kept
        self.length -= length
        return removed


# ---------------------------------------------------------------------------
# Cursor and selection
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Selection:
    """Anchor is where the drag started, head is where the caret is. Either may be larger."""

    anchor: int
    head: int

    @property
    def start(self) -> int:
        return min(self.anchor, self.head)

    @property
    def end(self) -> int:
        return max(self.anchor, self.head)

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def empty(self) -> bool:
        return self.anchor == self.head


class Document:
    """Buffer plus caret plus selection. Commands are the only thing allowed to mutate it."""

    def __init__(self, text: str = "") -> None:
        self.buffer = PieceTable(text)
        self.caret = len(text)
        self.selection = Selection(self.caret, self.caret)

    @property
    def text(self) -> str:
        return self.buffer.text()

    def set_caret(self, pos: int, extend: bool = False) -> None:
        pos = max(0, min(pos, self.buffer.length))
        anchor = self.selection.anchor if extend else pos
        self.caret = pos
        self.selection = Selection(anchor, pos)

    def selected_text(self) -> str:
        return self.buffer.substring(self.selection.start, self.selection.length)


# ---------------------------------------------------------------------------
# Commands -- every mutation is undoable
# ---------------------------------------------------------------------------


class EditCommand(ABC):
    """Do and undo, including caret restoration. Undo must be exact, not approximate."""

    label: str = "edit"

    @abstractmethod
    def execute(self, doc: Document) -> None: ...

    @abstractmethod
    def undo(self, doc: Document) -> None: ...


class InsertText(EditCommand):
    label = "insert"

    def __init__(self, pos: int, text: str) -> None:
        self.pos = pos
        self.text = text
        self._caret_before = 0

    def execute(self, doc: Document) -> None:
        self._caret_before = doc.caret
        doc.buffer.insert(self.pos, self.text)
        doc.set_caret(self.pos + len(self.text))

    def undo(self, doc: Document) -> None:
        doc.buffer.delete(self.pos, len(self.text))
        doc.set_caret(self._caret_before)


class DeleteRange(EditCommand):
    label = "delete"

    def __init__(self, pos: int, length: int) -> None:
        self.pos = pos
        self.length = length
        self.removed = ""
        self._caret_before = 0

    def execute(self, doc: Document) -> None:
        self._caret_before = doc.caret
        self.removed = doc.buffer.delete(self.pos, self.length)
        doc.set_caret(self.pos)

    def undo(self, doc: Document) -> None:
        doc.buffer.insert(self.pos, self.removed)
        doc.set_caret(self._caret_before)


class MacroCommand(EditCommand):
    """Composite: many edits that undo as one. Replace-all is the canonical use."""

    def __init__(self, label: str, commands: Sequence[EditCommand]) -> None:
        self.label = label
        self.commands = list(commands)

    def execute(self, doc: Document) -> None:
        for command in self.commands:
            command.execute(doc)

    def undo(self, doc: Document) -> None:
        for command in reversed(self.commands):  # order matters: offsets shift
            command.undo(doc)


class UndoStack:
    """Two stacks. Pushing a new command clears redo, which is what every editor does."""

    def __init__(self, limit: int = 500) -> None:
        self._undo: list[EditCommand] = []
        self._redo: list[EditCommand] = []
        self._limit = limit

    def apply(self, doc: Document, command: EditCommand) -> None:
        command.execute(doc)
        self._undo.append(command)
        del self._undo[: max(0, len(self._undo) - self._limit)]
        self._redo.clear()

    def undo(self, doc: Document) -> str | None:
        if not self._undo:
            return None
        command = self._undo.pop()
        command.undo(doc)
        self._redo.append(command)
        return command.label

    def redo(self, doc: Document) -> str | None:
        if not self._redo:
            return None
        command = self._redo.pop()
        command.execute(doc)
        self._undo.append(command)
        return command.label

    @property
    def depths(self) -> tuple[int, int]:
        return len(self._undo), len(self._redo)


# ---------------------------------------------------------------------------
# Search strategies
# ---------------------------------------------------------------------------


class SearchStrategy(ABC):
    """How a needle is matched. Swapping this is how the editor gets a match-case toggle."""

    name: str = "search"

    @abstractmethod
    def find(self, haystack: str, needle: str, start: int) -> int:
        """Index of the first match at or after `start`, or -1."""

    def find_all(self, haystack: str, needle: str) -> Iterator[int]:
        pos = 0
        while (hit := self.find(haystack, needle, pos)) != -1:
            yield hit
            pos = hit + max(1, len(needle))


class PlainSearch(SearchStrategy):
    name = "case-sensitive"

    def find(self, haystack: str, needle: str, start: int) -> int:
        return haystack.find(needle, start) if needle else -1


class CaseInsensitiveSearch(SearchStrategy):
    name = "ignore-case"

    def find(self, haystack: str, needle: str, start: int) -> int:
        if not needle:
            return -1
        return haystack.casefold().find(needle.casefold(), start)


# ---------------------------------------------------------------------------
# Editor facade
# ---------------------------------------------------------------------------


class Editor:
    """What the UI talks to. Every mutating call goes through the undo stack, without exception."""

    def __init__(self, text: str = "", search: SearchStrategy | None = None) -> None:
        self.doc = Document(text)
        self.history = UndoStack()
        self.search = search or PlainSearch()

    # -- navigation ----------------------------------------------------------

    def move_to(self, pos: int, extend: bool = False) -> None:
        self.doc.set_caret(pos, extend)

    def select(self, start: int, end: int) -> None:
        self.doc.set_caret(start)
        self.doc.set_caret(end, extend=True)

    # -- editing -------------------------------------------------------------

    def type_text(self, text: str) -> None:
        """Typing over a selection replaces it, and the pair undoes as one action."""
        selection = self.doc.selection
        if selection.empty:
            self.history.apply(self.doc, InsertText(self.doc.caret, text))
            return
        macro = MacroCommand(
            "replace selection",
            [DeleteRange(selection.start, selection.length), InsertText(selection.start, text)],
        )
        self.history.apply(self.doc, macro)

    def backspace(self) -> None:
        selection = self.doc.selection
        if not selection.empty:
            self.history.apply(self.doc, DeleteRange(selection.start, selection.length))
        elif self.doc.caret > 0:
            self.history.apply(self.doc, DeleteRange(self.doc.caret - 1, 1))

    def delete_selection(self) -> None:
        selection = self.doc.selection
        if not selection.empty:
            self.history.apply(self.doc, DeleteRange(selection.start, selection.length))

    # -- find and replace ----------------------------------------------------

    def find_next(self, needle: str, from_pos: int | None = None) -> int:
        start = self.doc.caret if from_pos is None else from_pos
        hit = self.search.find(self.doc.text, needle, start)
        if hit == -1:
            hit = self.search.find(self.doc.text, needle, 0)  # wrap around
        if hit != -1:
            self.select(hit, hit + len(needle))
        return hit

    def replace_all(self, needle: str, replacement: str) -> int:
        """One MacroCommand, so a thousand replacements are one Ctrl-Z.

        Offsets are computed against the pre-edit text and then shifted by the running delta,
        which is why the commands must be built in document order.
        """
        text = self.doc.text
        hits = list(self.search.find_all(text, needle))
        if not hits:
            return 0
        commands: list[EditCommand] = []
        shift = 0
        for hit in hits:
            pos = hit + shift
            commands.append(DeleteRange(pos, len(needle)))
            commands.append(InsertText(pos, replacement))
            shift += len(replacement) - len(needle)
        self.history.apply(self.doc, MacroCommand(f"replace all {needle!r}", commands))
        return len(hits)

    # -- history -------------------------------------------------------------

    def undo(self) -> str | None:
        return self.history.undo(self.doc)

    def redo(self) -> str | None:
        return self.history.redo(self.doc)

    @property
    def text(self) -> str:
        return self.doc.text


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    editor = Editor("the quick brown fox")
    print(f"opened : {editor.text!r}")
    print(f"pieces : {editor.doc.buffer.piece_count} (the whole original file is one span)")
    assert editor.doc.buffer.piece_count == 1

    print("\ntyping in the middle splits a piece instead of copying the document")
    editor.move_to(9)
    editor.type_text(" and lazy")
    assert editor.text == "the quick and lazy brown fox", editor.text
    print(f"  {editor.text!r}")
    print(f"  pieces now {editor.doc.buffer.piece_count}, caret at {editor.doc.caret}")
    assert editor.doc.buffer.piece_count == 3

    print("\nconsecutive keystrokes coalesce into one piece")
    before = editor.doc.buffer.piece_count
    for ch in "!!!":
        editor.type_text(ch)
    assert editor.doc.buffer.piece_count == before, editor.doc.buffer.piece_count
    print(f"  typed 3 more characters, piece count stayed at {editor.doc.buffer.piece_count}")
    for _ in range(3):
        editor.undo()

    print("\nselect and type: replace undoes as a single action")
    editor.select(4, 9)
    assert editor.doc.selected_text() == "quick"
    depth_before = editor.history.depths[0]
    editor.type_text("slow")
    print(f"  {editor.text!r}")
    assert editor.text == "the slow and lazy brown fox"
    assert editor.history.depths[0] == depth_before + 1, "one macro, not two commands"

    print("\nfind wraps around the end of the document")
    editor.move_to(len(editor.text))
    hit = editor.find_next("and")
    assert hit == 9 and editor.doc.selected_text() == "and", (hit, editor.doc.selected_text())
    print(f"  searching from the end found 'and' at {hit} by wrapping")
    assert editor.find_next("zebra") == -1
    print("  'zebra' is not present: -1, and the selection is left alone")

    print("\nswapping the search strategy is a one-line change")
    editor.search = CaseInsensitiveSearch()
    assert editor.find_next("THE", from_pos=0) == 0
    print(f"  with {editor.search.name}, 'THE' matches at 0")
    editor.search = PlainSearch()

    print("\nreplace-all is one macro command")
    doc = Editor("red car, red bike, red van")
    count = doc.replace_all("red", "blue")
    print(f"  {count} replacements -> {doc.text!r}")
    assert count == 3 and doc.text == "blue car, blue bike, blue van"
    assert doc.history.depths == (1, 0), doc.history.depths
    label = doc.undo()
    print(f"  one undo of {label!r} -> {doc.text!r}")
    assert doc.text == "red car, red bike, red van"
    assert doc.redo() is not None and doc.text == "blue car, blue bike, blue van"

    print("\nundo past the beginning is a no-op, not a crash")
    fresh = Editor("abc")
    fresh.type_text("d")
    assert fresh.undo() == "insert" and fresh.text == "abc"
    assert fresh.undo() is None and fresh.text == "abc"
    print(f"  stack empty: undo() returned None, text still {fresh.text!r}")

    print("\na new edit after undo discards the redo branch")
    fresh.redo()
    fresh.undo()
    assert fresh.history.depths == (0, 1)
    fresh.type_text("Z")
    assert fresh.history.depths == (1, 0), fresh.history.depths
    assert fresh.redo() is None and fresh.text == "abcZ"
    print(f"  redo stack cleared, text is {fresh.text!r}")

    print("\nout-of-range edits are rejected by the buffer")
    try:
        fresh.doc.buffer.delete(2, 99)
    except PositionError as exc:
        print(f"  {exc}")
    else:
        raise AssertionError("delete past the end should have failed")

    print("\nall text-editor assertions passed")


if __name__ == "__main__":
    demo()
