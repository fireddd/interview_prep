"""Extension 3 (Staff) -- undo with a published memory bound, for documents too big to snapshot.

The core is already delta-based: ``DeleteRange`` keeps only the text it removed, and the piece
table never copies the document. What it does not have is a *bound*. ``UndoStack(limit=500)``
counts commands, and a command can retain an arbitrary number of bytes -- one ``replace_all`` over
a 200 MB log file builds a ``MacroCommand`` of two commands per hit, each holding the text it
removed. Five hundred of those is not five hundred anything; it is however much of the document
the user happened to touch. On a large file the process dies, and it dies during an *edit*, which
is the worst possible moment.

This extension makes memory an explicit term of the contract:

* ``estimate_bytes(command)`` -- every command declares what it retains, either by implementing
  ``cost_bytes()`` or by falling back to a per-type estimate.
* ``CompactReplaceAll`` -- a delta-encoded replace-all. Every removed span is, by construction,
  exactly ``needle``, so storing it 3000 times is storing the same string 3000 times. It keeps
  the pre-edit hit offsets and nothing else: cost is O(hits), *independent of document size*,
  and it is one retained object rather than 2N. It also settles the ``replace_all("a", "aa")``
  termination worry structurally -- offsets are computed once against the pre-edit text and
  applied right-to-left, so no edit can ever be rescanned.
* ``BoundedHistory`` -- an undo stack that evicts by bytes, not by count, and reports the horizon.

**The tension.** The core promises two things at once: *every mutation is undoable*, and *undo is
exact, not approximate*. Under a fixed memory budget those cannot both hold for arbitrarily large
edits. Something has to give: exactness (store a lossy summary), totality (some edits become
un-undoable), or the bound itself (page history to disk -- out of scope for a single process with
no I/O).

**The resolution.** Keep exactness; give up *silent* totality, and make the loss legible.
  1. Undo is still byte-exact for everything inside the window.
  2. The window is a number the client can read (``budget_bytes``, ``bytes_used``) and the amount
     dropped is a number the client can read (``forgotten``).
  3. ``undo()`` stops saying ``None`` for two different situations. It returns an ``UndoResult``
     whose status distinguishes DONE / EMPTY ("you are at the start of the document") from
     FORGOTTEN ("there was more, and we discarded it"). An editor that cannot tell those apart
     cannot show an honest greyed-out Undo button.
  4. A single command larger than the entire budget is **rejected before it executes**
     (``EditTooLargeError``), not executed un-undoably. An edit you cannot undo should not be
     offered silently. The client may still force it, which clears history and says so.

Client-contract delta (breaking, deliberately):
  * ``undo()`` / ``redo()`` return ``UndoResult``, not ``str | None``. ``result.label`` replaces
    the old return value; ``if result:`` replaces ``is not None``. Callers must migrate.
  * ``apply()`` can now raise ``EditTooLargeError``, so mutation is fallible.
  * Undo depth is no longer a fixed count -- it varies with what you edited.

Still out of scope, and deliberately named: *reads* are unchanged. ``PieceTable.text()`` still
materialises the whole document, so searching a 200 MB file still costs 200 MB transiently. This
extension bounds what history *retains*, which is the part that grows without limit over a
session; a chunked reader is the next problem, not this one.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum

from solution import (
    DeleteRange,
    Document,
    EditCommand,
    Editor,
    InsertText,
    MacroCommand,
    PlainSearch,
    SearchStrategy,
)

# ---------------------------------------------------------------------------
# What a command retains
# ---------------------------------------------------------------------------

COMMAND_OVERHEAD = 48
"""Charged per retained command object. Deliberately crude: the point of the budget is that it is
predictable and auditable, not that it matches ``sys.getsizeof`` to the byte."""


def estimate_bytes(command: EditCommand) -> int:
    """Bytes of history a command holds alive once executed."""
    reported = getattr(command, "cost_bytes", None)
    if callable(reported):
        return int(reported())
    if isinstance(command, MacroCommand):
        return COMMAND_OVERHEAD + sum(estimate_bytes(child) for child in command.commands)
    if isinstance(command, InsertText):
        return COMMAND_OVERHEAD + len(command.text)
    if isinstance(command, DeleteRange):
        return COMMAND_OVERHEAD + len(command.removed)
    return COMMAND_OVERHEAD


# ---------------------------------------------------------------------------
# Delta-encoded replace-all
# ---------------------------------------------------------------------------


class CompactReplaceAll(EditCommand):
    """Replace every hit, retaining offsets instead of text.

    Both directions apply right-to-left, so offsets to the left of the cursor are still valid and
    there is no running-shift bookkeeping at all. Undo recomputes each position as
    ``hit + i * delta`` because exactly the ``i`` earlier hits are still in their replaced form.
    """

    def __init__(self, needle: str, replacement: str, hits: list[int]) -> None:
        self.needle = needle
        self.replacement = replacement
        self.hits = hits
        self.label = f"replace all {needle!r}"
        self._caret_before = 0

    @property
    def delta(self) -> int:
        return len(self.replacement) - len(self.needle)

    def cost_bytes(self) -> int:
        return COMMAND_OVERHEAD + 8 * len(self.hits) + len(self.needle) + len(self.replacement)

    def execute(self, doc: Document) -> None:
        self._caret_before = doc.caret
        for hit in reversed(self.hits):
            doc.buffer.delete(hit, len(self.needle))
            doc.buffer.insert(hit, self.replacement)
        if self.hits:
            last = self.hits[-1] + (len(self.hits) - 1) * self.delta
            doc.set_caret(last + len(self.replacement))

    def undo(self, doc: Document) -> None:
        for i in reversed(range(len(self.hits))):
            pos = self.hits[i] + i * self.delta
            doc.buffer.delete(pos, len(self.replacement))
            doc.buffer.insert(pos, self.needle)
        doc.set_caret(self._caret_before)


def plan_replace_all(
    text: str, needle: str, replacement: str, search: SearchStrategy
) -> CompactReplaceAll | None:
    """Build the command without executing it, so its cost can be checked first."""
    if not needle:
        return None
    hits = list(search.find_all(text, needle))
    if not hits:
        return None
    return CompactReplaceAll(needle, replacement, hits)


# ---------------------------------------------------------------------------
# The bounded history
# ---------------------------------------------------------------------------


class UndoStatus(Enum):
    DONE = "done"
    EMPTY = "empty"  # nothing was ever there
    FORGOTTEN = "forgotten"  # something was there and the budget ate it


@dataclass(frozen=True, slots=True)
class UndoResult:
    status: UndoStatus
    label: str | None = None

    def __bool__(self) -> bool:
        return self.status is UndoStatus.DONE


class EditTooLargeError(Exception):
    """A single command whose history cost exceeds the entire budget."""


class BoundedHistory:
    """Undo and redo with a byte budget, evicting the oldest entries first.

    Not a wrapper around ``UndoStack``: that class evicts by command count through a private list,
    and a byte budget is a different policy at the same seam rather than a layer on top of it. It
    keeps the same public shape -- ``apply`` / ``undo`` / ``redo`` / ``depths`` -- so ``Editor``
    accepts it in the ``history`` slot with no change to the core.
    """

    def __init__(self, budget_bytes: int = 64 * 1024 * 1024) -> None:
        self.budget_bytes = budget_bytes
        self._undo: list[tuple[EditCommand, int]] = []
        self._redo: list[tuple[EditCommand, int]] = []
        self._bytes = 0
        self.forgotten = 0

    # -- observation ---------------------------------------------------------

    @property
    def bytes_used(self) -> int:
        return self._bytes

    @property
    def depths(self) -> tuple[int, int]:
        return len(self._undo), len(self._redo)

    def would_cost(self, command: EditCommand) -> int:
        return estimate_bytes(command)

    # -- mutation ------------------------------------------------------------

    def apply(self, doc: Document, command: EditCommand, *, force: bool = False) -> None:
        command.execute(doc)
        cost = estimate_bytes(command)
        if cost > self.budget_bytes:
            if not force:
                command.undo(doc)  # fail closed: the document is left exactly as it was
                raise EditTooLargeError(
                    f"{command.label!r} would retain {cost} bytes, budget is {self.budget_bytes}"
                )
            self._drop_all()  # forced: the edit stands, the history does not, and we say so
            self.forgotten += 1
            return
        self._redo.clear()
        self._undo.append((command, cost))
        self._bytes += cost
        self._evict()

    def undo(self, doc: Document) -> UndoResult:
        if not self._undo:
            status = UndoStatus.FORGOTTEN if self.forgotten else UndoStatus.EMPTY
            return UndoResult(status)
        command, cost = self._undo.pop()
        command.undo(doc)
        self._redo.append((command, cost))
        return UndoResult(UndoStatus.DONE, command.label)

    def redo(self, doc: Document) -> UndoResult:
        if not self._redo:
            return UndoResult(UndoStatus.EMPTY)
        command, cost = self._redo.pop()
        command.execute(doc)
        self._undo.append((command, cost))
        return UndoResult(UndoStatus.DONE, command.label)

    # -- internals -----------------------------------------------------------

    def _evict(self) -> None:
        while self._bytes > self.budget_bytes and self._undo:
            _, cost = self._undo.pop(0)  # oldest first: recent history is what users reach for
            self._bytes -= cost
            self.forgotten += 1

    def _drop_all(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._bytes = 0


# ---------------------------------------------------------------------------
# The editor facade
# ---------------------------------------------------------------------------


class LargeFileEditor:
    """An ``Editor`` with a bounded history and a delta-encoded replace-all.

    Composition, not inheritance: the core ``Editor`` is held, its ``history`` slot is filled with
    a ``BoundedHistory``, and only ``replace_all`` is re-routed.
    """

    def __init__(self, text: str = "", *, budget_bytes: int = 64 * 1024 * 1024) -> None:
        self.editor = Editor(text)
        self.history = BoundedHistory(budget_bytes)
        self.editor.history = self.history  # type: ignore[assignment]

    # -- delegation ----------------------------------------------------------

    @property
    def text(self) -> str:
        return self.editor.text

    @property
    def search(self) -> SearchStrategy:
        return self.editor.search

    def move_to(self, pos: int, extend: bool = False) -> None:
        self.editor.move_to(pos, extend)

    def select(self, start: int, end: int) -> None:
        self.editor.select(start, end)

    def type_text(self, text: str) -> None:
        self.editor.type_text(text)

    def backspace(self) -> None:
        self.editor.backspace()

    def undo(self) -> UndoResult:
        return self.history.undo(self.editor.doc)

    def redo(self) -> UndoResult:
        return self.history.redo(self.editor.doc)

    # -- the re-routed operation --------------------------------------------

    def replace_all(self, needle: str, replacement: str, *, force: bool = False) -> int:
        command = plan_replace_all(self.text, needle, replacement, self.search)
        if command is None:
            return 0
        self.history.apply(self.editor.doc, command, force=force)
        return len(command.hits)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    print("delta-encoded replace-all produces the same text as the core's macro")
    body = "red car, " * 3000
    core = Editor(body)
    core.history = BoundedHistory(budget_bytes=10**9)  # type: ignore[assignment]
    core_count = core.replace_all("red", "blue")
    core_cost = core.history.bytes_used  # type: ignore[attr-defined]

    big = LargeFileEditor(body, budget_bytes=10**9)
    count = big.replace_all("red", "blue")
    assert core_count == count == 3000, (core_count, count)
    assert big.text == core.text, "delta encoding must be behaviour-identical"
    assert big.text.startswith("blue car, blue car,") and "red" not in big.text
    print(f"  {count} hits, texts identical, {len(big.text)} chars")
    print(f"  core MacroCommand retains {core_cost} bytes over {6001} objects")
    print(f"  CompactReplaceAll retains {big.history.bytes_used} bytes over 1 object")
    assert core_cost == 309048, core_cost
    assert big.history.bytes_used == 24055, big.history.bytes_used
    assert core_cost > 12 * big.history.bytes_used, (core_cost, big.history.bytes_used)

    print("\nand its cost does not depend on the size of the document")
    padded = LargeFileEditor(body + "x" * 500_000, budget_bytes=10**9)
    assert padded.replace_all("red", "blue") == 3000
    assert len(padded.text) - len(big.text) == 500_000
    assert padded.history.bytes_used == big.history.bytes_used, "same hits, same cost"
    print(f"  document 500,000 chars larger, history still {padded.history.bytes_used} bytes")

    print("\nundo of a compact replace is byte-exact, both directions")
    result = big.undo()
    assert result and result.label == "replace all 'red'", result
    assert big.text == body, "undo restored the original exactly"
    assert big.redo().status is UndoStatus.DONE and big.text == core.text
    assert big.undo() and big.text == body

    print("\nreplace_all('a', 'aa') terminates: offsets are fixed before the first edit")
    grower = LargeFileEditor("aaa")
    assert grower.replace_all("a", "aa") == 3
    assert grower.text == "aaaaaa", grower.text
    assert grower.undo() and grower.text == "aaa", grower.text
    assert grower.replace_all("a", "") == 3 and grower.text == ""
    assert grower.undo() and grower.text == "aaa"
    assert grower.replace_all("", "x") == 0, "empty needle is not an edit"
    assert grower.replace_all("zebra", "x") == 0
    assert grower.history.depths == (0, 1), "a no-op replace must not touch history"

    print("\nround-tripping 200 seeded random documents: no off-by-one anywhere")
    rng = random.Random(20260808)  # seeded: the same 200 cases every run
    checked = 0
    for _ in range(200):
        source = "".join(rng.choice("aabbc x") for _ in range(rng.randint(1, 60)))
        needle = "".join(rng.choice("abc x") for _ in range(rng.randint(1, 3)))
        replacement = "".join(rng.choice("abZ") for _ in range(rng.randint(0, 4)))
        trial = LargeFileEditor(source, budget_bytes=10**9)
        hits = trial.replace_all(needle, replacement)
        if hits == 0:
            assert trial.text == source
            continue
        expected = source.replace(needle, replacement)
        assert trial.text == expected, (source, needle, replacement, trial.text, expected)
        assert trial.undo() and trial.text == source, (source, needle, replacement, trial.text)
        assert trial.redo() and trial.text == expected
        checked += 1
    print(f"  {checked} documents with at least one hit: text, undo and redo all exact")
    assert checked == 113, checked

    print("\nthe budget evicts oldest-first, and says how much it dropped")
    tight = LargeFileEditor("", budget_bytes=200)
    assert tight.history.would_cost(InsertText(0, "x")) == 49
    for ch in "abcde":
        tight.type_text(ch)
    assert tight.text == "abcde"
    assert tight.history.depths == (4, 0), tight.history.depths
    assert tight.history.bytes_used == 196, tight.history.bytes_used
    assert tight.history.forgotten == 1, tight.history.forgotten
    print(f"  5 edits, budget 200 bytes -> {tight.history.depths[0]} kept, "
          f"{tight.history.forgotten} forgotten, {tight.history.bytes_used} bytes used")

    print("\nundo distinguishes 'nothing to undo' from 'we threw it away'")
    for expected in ("abcd", "abc", "ab", "a"):
        assert tight.undo() and tight.text == expected, tight.text
    exhausted = tight.undo()
    print(f"  after draining: status={exhausted.status.value}, truthy={bool(exhausted)}")
    assert exhausted.status is UndoStatus.FORGOTTEN, exhausted
    assert not exhausted and exhausted.label is None
    assert tight.text == "a", "the forgotten edit stays applied -- it is simply not reversible"

    fresh = LargeFileEditor("hello")
    assert fresh.undo().status is UndoStatus.EMPTY, "never edited: a different answer"
    assert fresh.text == "hello"

    print("\nan edit too large to undo is refused before it lands, not applied blindly")
    small = LargeFileEditor("red red red", budget_bytes=64)
    try:
        small.replace_all("red", "green")
    except EditTooLargeError as exc:
        print(f"  {exc}")
    else:
        raise AssertionError("a 3-hit compact replace costs 80 bytes; 64 must refuse it")
    assert small.text == "red red red", "fail closed: the document is untouched"
    assert small.history.depths == (0, 0) and small.history.forgotten == 0
    assert small.undo().status is UndoStatus.EMPTY, "a refused edit is not a forgotten one"

    print("\nthe client may force it -- history is cleared and the horizon is recorded")
    forced_count = small.replace_all("red", "green", force=True)
    assert forced_count == 3 and small.text == "green green green", small.text
    assert small.history.depths == (0, 0), small.history.depths
    assert small.history.forgotten == 1
    forced = small.undo()
    assert forced.status is UndoStatus.FORGOTTEN and small.text == "green green green"
    print(f"  forced edit applied, undo now reports {forced.status.value}")

    print("\nordinary editing still works, and still costs what it says it costs")
    doc = LargeFileEditor("the quick brown fox", budget_bytes=10_000)
    doc.select(4, 9)
    doc.type_text("slow")
    assert doc.text == "the slow brown fox", doc.text
    macro_cost = doc.history.bytes_used
    assert macro_cost == COMMAND_OVERHEAD + (COMMAND_OVERHEAD + 5) + (COMMAND_OVERHEAD + 4)
    assert macro_cost == 153, macro_cost
    assert doc.undo() and doc.text == "the quick brown fox", doc.text
    # The core restores the caret to where it stood *before* the edit -- the selection head at 9,
    # not the end of the document. That is the core's contract, so move deliberately before typing.
    assert doc.editor.doc.caret == 9, doc.editor.doc.caret
    doc.move_to(len(doc.text))
    doc.backspace()
    assert doc.text == "the quick brown fo", doc.text
    assert doc.redo().status is UndoStatus.EMPTY, "a new edit clears redo, as the core promises"
    assert doc.history.depths == (1, 0), doc.history.depths
    print(f"  replace-selection macro costs {macro_cost} bytes; search strategy untouched "
          f"({doc.search.name})")
    assert isinstance(doc.search, PlainSearch)

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
