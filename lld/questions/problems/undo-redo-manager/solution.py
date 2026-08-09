"""Undo/Redo Manager — the Command pattern with coalescing, transactions and a memory budget.

Central abstraction: `Command`, which knows how to apply itself, how to invert itself, how much
memory it costs, and whether it can absorb the command that follows it. `UndoManager` owns two
stacks and the four rules that make undo feel right: new work clears redo, rapid typing collapses
into one entry, a transaction is one entry, and history is bounded.

Patterns: Command (with undo), Composite (MacroCommand), Strategy (MergePolicy), Observer
(HistoryListener), Memento-lite (commands store only the deltas they need to invert), and an
injected clock so the coalescing window is testable without sleeping.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Iterable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class HistoryError(Exception):
    """Base class for everything the manager refuses."""


class NothingToUndoError(HistoryError):
    """The undo stack is empty — either nothing happened, or it fell off the memory budget."""


class NothingToRedoError(HistoryError):
    """The redo stack is empty, usually because new work cleared it."""


class TransactionError(HistoryError):
    """A transaction was committed or aborted out of order, or nested illegally."""


class CommandFailedError(HistoryError):
    """A command raised while executing. The document is left as it was."""

    def __init__(self, label: str, cause: BaseException) -> None:
        super().__init__(f"{label} failed: {cause}")
        self.label = label
        self.cause = cause


class DocumentError(Exception):
    """The receiver rejected an edit — bad range, usually."""


# ---------------------------------------------------------------------------
# The receiver
# ---------------------------------------------------------------------------


class TextDocument:
    """The thing being edited. Knows nothing about undo, which is the point of Command.

    Kept as a plain string plus a style map: a real editor uses a rope or a piece table, and the
    only property the undo machinery relies on is that every mutation is expressible as a small
    delta that can be inverted with information the command already stored.
    """

    __slots__ = ("_text", "_styles", "revision")

    def __init__(self, text: str = "") -> None:
        self._text = text
        self._styles: dict[str, str] = {}
        self.revision = 0

    @property
    def text(self) -> str:
        return self._text

    def __len__(self) -> int:
        return len(self._text)

    def _check(self, position: int, length: int = 0) -> None:
        if position < 0 or position + length > len(self._text):
            raise DocumentError(
                f"range [{position}, {position + length}) outside document of length {len(self._text)}"
            )

    def insert(self, position: int, text: str) -> None:
        self._check(position)
        self._text = self._text[:position] + text + self._text[position:]
        self.revision += 1

    def delete(self, position: int, length: int) -> str:
        self._check(position, length)
        removed = self._text[position:position + length]
        self._text = self._text[:position] + self._text[position + length:]
        self.revision += 1
        return removed

    def slice(self, position: int, length: int) -> str:
        self._check(position, length)
        return self._text[position:position + length]

    def set_style(self, key: str, value: str) -> str | None:
        previous = self._styles.get(key)
        self._styles[key] = value
        self.revision += 1
        return previous

    def clear_style(self, key: str) -> None:
        self._styles.pop(key, None)
        self.revision += 1

    def style(self, key: str) -> str | None:
        return self._styles.get(key)

    @property
    def styles(self) -> dict[str, str]:
        return dict(self._styles)


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


class Command(ABC):
    """One reversible edit.

    `undo` must restore exactly the state `execute` changed, which is why a delete command stores
    the text it removed: the receiver cannot reconstruct it. That storage is also why commands have
    a `footprint` — an undo stack is a memory leak with a nice name unless somebody bounds it.

    `merge_with` is the coalescing hook. It returns a *new* command representing both edits, or
    None if they cannot be combined. Whether to even attempt a merge is a separate decision made by
    the `MergePolicy`; this method only answers whether it is possible.
    """

    # Empty slots on the base so the subclasses' slots actually save memory: an undo stack is
    # tens of thousands of these, and a per-instance __dict__ would dwarf the payload.
    __slots__ = ()

    #: Shown in the Edit menu: "Undo Typing", "Undo Replace All".
    label: str = "Edit"

    @abstractmethod
    def execute(self, doc: TextDocument) -> None: ...

    @abstractmethod
    def undo(self, doc: TextDocument) -> None: ...

    @property
    def footprint(self) -> int:
        """Bytes of retained state, used by the history budget. An estimate is fine; being wrong
        by a constant factor changes when trimming happens, not whether it is correct."""
        return 64

    def merge_with(self, other: "Command") -> "Command | None":
        return None

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.label!r})"


class InsertText(Command):
    """Typing. The one command that coalesces, because it is the one users generate 60 of a second."""

    __slots__ = ("position", "text")
    label = "Typing"

    def __init__(self, position: int, text: str) -> None:
        self.position = position
        self.text = text

    def execute(self, doc: TextDocument) -> None:
        doc.insert(self.position, self.text)

    def undo(self, doc: TextDocument) -> None:
        doc.delete(self.position, len(self.text))

    @property
    def footprint(self) -> int:
        return 64 + len(self.text)

    def merge_with(self, other: Command) -> Command | None:
        # Only contiguous forward typing merges: the next insert must start exactly where this one
        # ended. Anything else — the user clicked elsewhere — is a new undo entry, which is what
        # makes undo predictable rather than surprising.
        if not isinstance(other, InsertText):
            return None
        if other.position != self.position + len(self.text):
            return None
        return InsertText(self.position, self.text + other.text)


class DeleteText(Command):
    """Backspace or cut. Stores what it removed, because nothing else can."""

    __slots__ = ("position", "length", "_removed")
    label = "Delete"

    def __init__(self, position: int, length: int) -> None:
        if length <= 0:
            raise DocumentError("delete length must be positive")
        self.position = position
        self.length = length
        self._removed = ""

    def execute(self, doc: TextDocument) -> None:
        self._removed = doc.delete(self.position, self.length)

    def undo(self, doc: TextDocument) -> None:
        doc.insert(self.position, self._removed)

    @property
    def footprint(self) -> int:
        return 64 + len(self._removed)

    def merge_with(self, other: Command) -> Command | None:
        # Held-down backspace: each delete removes the character immediately before the last one.
        if not isinstance(other, DeleteText):
            return None
        if other.position + other.length != self.position:
            return None
        merged = DeleteText(other.position, other.length + self.length)
        merged._removed = other._removed + self._removed
        return merged


class ReplaceRange(Command):
    """A single replace. Stores the old text so undo does not need the document's history."""

    __slots__ = ("position", "length", "replacement", "_previous")
    label = "Replace"

    def __init__(self, position: int, length: int, replacement: str) -> None:
        self.position = position
        self.length = length
        self.replacement = replacement
        self._previous = ""

    def execute(self, doc: TextDocument) -> None:
        self._previous = doc.delete(self.position, self.length)
        doc.insert(self.position, self.replacement)

    def undo(self, doc: TextDocument) -> None:
        doc.delete(self.position, len(self.replacement))
        doc.insert(self.position, self._previous)

    @property
    def footprint(self) -> int:
        return 64 + len(self.replacement) + len(self._previous)


class SetStyle(Command):
    """A non-text edit, present to prove the manager is not text-specific: the stack holds
    `Command`, and anything that can invert itself belongs on it."""

    __slots__ = ("key", "value", "_previous", "_existed")
    label = "Format"

    def __init__(self, key: str, value: str) -> None:
        self.key = key
        self.value = value
        self._previous: str | None = None
        self._existed = False

    def execute(self, doc: TextDocument) -> None:
        self._previous = doc.style(self.key)
        self._existed = self._previous is not None
        doc.set_style(self.key, self.value)

    def undo(self, doc: TextDocument) -> None:
        if self._existed and self._previous is not None:
            doc.set_style(self.key, self._previous)
        else:
            doc.clear_style(self.key)


class MacroCommand(Command):
    """Composite: many commands that behave as one undo entry.

    Two properties make this worth its own class rather than a list in the manager. First,
    `execute` is transactional — if the fourth child raises, the three that already ran are undone
    in reverse before the error propagates, so the document is never left half-edited. Second,
    because it *is* a `Command`, a macro can contain a macro, and the manager needs no concept of
    nesting at all.
    """

    __slots__ = ("_children", "label")

    def __init__(self, label: str, children: Iterable[Command] = ()) -> None:
        self._children: list[Command] = list(children)
        self.label = label

    def add(self, command: Command) -> None:
        self._children.append(command)

    @property
    def children(self) -> list[Command]:
        return list(self._children)

    def __len__(self) -> int:
        return len(self._children)

    def execute(self, doc: TextDocument) -> None:
        done: list[Command] = []
        try:
            for child in self._children:
                child.execute(doc)
                done.append(child)
        except Exception as exc:  # noqa: BLE001 - the macro is the transaction boundary
            for child in reversed(done):
                child.undo(doc)
            raise CommandFailedError(self.label, exc) from exc

    def undo(self, doc: TextDocument) -> None:
        # Reverse order. Forward order would be wrong the moment two children touch overlapping
        # ranges, which is exactly what a replace-all does.
        for child in reversed(self._children):
            child.undo(doc)

    @property
    def footprint(self) -> int:
        return 64 + sum(child.footprint for child in self._children)


# ---------------------------------------------------------------------------
# Merge policy — Strategy over "should these two collapse into one undo entry?"
# ---------------------------------------------------------------------------


class MergePolicy(ABC):
    """Decides whether the manager should even try to coalesce. Kept separate from
    `Command.merge_with`, which answers whether coalescing is *possible*: possibility is a
    structural property of the two edits, desirability is a UX policy that varies per application.
    """

    @abstractmethod
    def should_merge(self, previous: Command, incoming: Command, gap: float) -> bool: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NoMergePolicy(MergePolicy):
    """Every keystroke is its own undo entry. Correct, and infuriating."""

    def should_merge(self, previous: Command, incoming: Command, gap: float) -> bool:
        return False


class TypingMergePolicy(MergePolicy):
    """Collapse a burst of typing, but break the run on a pause, on a word boundary, or on a
    newline.

    The boundaries are the whole design. A user who types a paragraph and hits undo expects to lose
    a word, not the paragraph and not one letter. Time alone is not enough — a fast typist would
    get one giant entry — so the run also breaks at whitespace, which is what makes undo granular
    the way people expect.
    """

    def __init__(self, window: float = 1.0, max_run: int = 40) -> None:
        self.window = window
        self.max_run = max_run

    def should_merge(self, previous: Command, incoming: Command, gap: float) -> bool:
        if type(previous) is not type(incoming):
            return False
        if gap > self.window:
            return False
        if isinstance(incoming, InsertText):
            if "\n" in incoming.text:
                return False                      # a newline is always an undo boundary
            if previous.text.endswith((" ", "\t")):
                return False                      # break the run after each word
            return len(previous.text) + len(incoming.text) <= self.max_run
        if isinstance(incoming, DeleteText):
            return incoming.length + previous.length <= self.max_run
        return False


class AlwaysMergeSameTypePolicy(MergePolicy):
    """Aggressive coalescing for a batch or scripted context, where one undo should revert the
    whole script regardless of pauses."""

    def should_merge(self, previous: Command, incoming: Command, gap: float) -> bool:
        return type(previous) is type(incoming)


# ---------------------------------------------------------------------------
# Observers
# ---------------------------------------------------------------------------


class HistoryListener(ABC):
    """What a toolbar needs: whether the buttons are enabled and what they say."""

    def on_changed(self, manager: "UndoManager") -> None: ...

    def on_trimmed(self, dropped: Command) -> None: ...


class MenuState(HistoryListener):
    """Mirrors the Edit menu. Recomputed on every change, because it is three field reads."""

    def __init__(self) -> None:
        self.undo_label = "Undo"
        self.redo_label = "Redo"
        self.undo_enabled = False
        self.redo_enabled = False

    def on_changed(self, manager: "UndoManager") -> None:
        top_undo, top_redo = manager.peek_undo(), manager.peek_redo()
        self.undo_enabled = top_undo is not None
        self.redo_enabled = top_redo is not None
        self.undo_label = f"Undo {top_undo.label}" if top_undo else "Undo"
        self.redo_label = f"Redo {top_redo.label}" if top_redo else "Redo"


class TrimAudit(HistoryListener):
    """Records what fell off the bottom of the history. Worth surfacing: a dropped command is an
    action the user can never take back, and silently losing that is a bad surprise."""

    def __init__(self) -> None:
        self.dropped: list[str] = []

    def on_trimmed(self, dropped: Command) -> None:
        self.dropped.append(dropped.label)


# ---------------------------------------------------------------------------
# The manager
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HistoryBudget:
    """Two independent ceilings. Count keeps the menu sane; bytes keep a 200MB paste from pinning
    memory forever. Whichever binds first wins."""

    max_entries: int = 100
    max_bytes: int = 1 << 20

    def __post_init__(self) -> None:
        if self.max_entries < 1 or self.max_bytes < 1:
            raise HistoryError("budget ceilings must be positive")


class UndoManager:
    """Two stacks, one document, four rules.

    1. `do` executes a command and pushes it onto the undo stack.
    2. A new command clears the redo stack — the redo branch is unreachable once history diverges.
    3. Consecutive compatible commands coalesce into one entry, per the merge policy.
    4. The undo stack is bounded; the oldest entries are dropped, and dropping is announced.

    Undo and redo themselves never clear anything: undo pops from one stack and pushes to the other,
    so the pair is a single list with a cursor, expressed as two stacks because that makes rule 2
    a one-liner.
    """

    def __init__(
        self,
        document: TextDocument,
        *,
        policy: MergePolicy | None = None,
        budget: HistoryBudget | None = None,
        clock: Callable[[], float] = lambda: 0.0,
        listeners: Iterable[HistoryListener] = (),
    ) -> None:
        self._doc = document
        self._policy = policy or TypingMergePolicy()
        self._budget = budget or HistoryBudget()
        self._clock = clock
        self._listeners = list(listeners)
        self._undo: list[Command] = []
        self._redo: list[Command] = []
        self._last_at = float("-inf")
        self._open: list[MacroCommand] = []
        self._bytes = 0
        self._dropped = 0
        self._lock = threading.RLock()
        self._notify()

    # -- introspection -----------------------------------------------------
    @property
    def document(self) -> TextDocument:
        return self._doc

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_depth(self) -> int:
        return len(self._undo)

    @property
    def redo_depth(self) -> int:
        return len(self._redo)

    @property
    def bytes_held(self) -> int:
        return self._bytes

    @property
    def dropped_count(self) -> int:
        return self._dropped

    def peek_undo(self) -> Command | None:
        return self._undo[-1] if self._undo else None

    def peek_redo(self) -> Command | None:
        return self._redo[-1] if self._redo else None

    def labels(self) -> list[str]:
        return [c.label for c in self._undo]

    # -- the main entry point ---------------------------------------------
    def do(self, command: Command) -> None:
        """Execute and record. The only way work enters the history."""
        with self._lock:
            try:
                command.execute(self._doc)
            except CommandFailedError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise CommandFailedError(command.label, exc) from exc

            if self._open:
                # Inside a transaction: the macro collects it and the stacks stay untouched until
                # commit, so an aborted transaction leaves no trace in the history at all.
                self._open[-1].add(command)
                return

            self._record(command)

    def _record(self, command: Command) -> None:
        now = self._clock()
        gap = now - self._last_at
        self._last_at = now

        # Rule 2: any new work invalidates the redo branch.
        self._redo.clear()

        # Rule 3: try to fold into the previous entry.
        if self._undo and self._policy.should_merge(self._undo[-1], command, gap):
            merged = self._undo[-1].merge_with(command)
            if merged is not None:
                self._bytes -= self._undo[-1].footprint
                self._undo[-1] = merged
                self._bytes += merged.footprint
                self._trim()
                self._notify()
                return

        self._undo.append(command)
        self._bytes += command.footprint
        self._trim()
        self._notify()

    # -- undo / redo -------------------------------------------------------
    def undo(self) -> Command:
        with self._lock:
            if self._open:
                raise TransactionError("cannot undo inside an open transaction")
            if not self._undo:
                raise NothingToUndoError("nothing to undo")
            command = self._undo.pop()
            self._bytes -= command.footprint
            command.undo(self._doc)
            self._redo.append(command)
            # Break the coalescing run: text typed after an undo must not fold into the entry
            # that was undone before it.
            self._last_at = float("-inf")
            self._notify()
            return command

    def redo(self) -> Command:
        with self._lock:
            if self._open:
                raise TransactionError("cannot redo inside an open transaction")
            if not self._redo:
                raise NothingToRedoError("nothing to redo")
            command = self._redo.pop()
            command.execute(self._doc)
            self._undo.append(command)
            self._bytes += command.footprint
            self._last_at = float("-inf")
            self._notify()
            return command

    def undo_all(self) -> int:
        count = 0
        while self.can_undo:
            self.undo()
            count += 1
        return count

    # -- transactions ------------------------------------------------------
    def begin(self, label: str) -> MacroCommand:
        """Open a grouping scope. Nesting is allowed: an inner macro becomes a child of the outer,
        which is exactly what the Composite buys."""
        with self._lock:
            macro = MacroCommand(label)
            self._open.append(macro)
            return macro

    def commit(self) -> MacroCommand | None:
        with self._lock:
            if not self._open:
                raise TransactionError("commit without a matching begin")
            macro = self._open.pop()
            if len(macro) == 0:
                return None  # an empty transaction is not an undo entry
            if self._open:
                self._open[-1].add(macro)
                return macro
            self._record(macro)
            return macro

    def abort(self) -> None:
        """Undo everything the open transaction did, and leave no history entry behind."""
        with self._lock:
            if not self._open:
                raise TransactionError("abort without a matching begin")
            macro = self._open.pop()
            macro.undo(self._doc)
            self._notify()

    def transaction(self, label: str) -> "_Transaction":
        return _Transaction(self, label)

    # -- budget ------------------------------------------------------------
    def _trim(self) -> None:
        """Drop the oldest entries until both ceilings are satisfied.

        Dropping from the bottom is the only choice that keeps recent undo working, and it is the
        reason the manager announces trims: a dropped command is an action the user can never take
        back, and hiding that is worse than a disabled menu item.
        """
        while self._undo and (
            len(self._undo) > self._budget.max_entries or self._bytes > self._budget.max_bytes
        ):
            oldest = self._undo.pop(0)
            self._bytes -= oldest.footprint
            self._dropped += 1
            for listener in self._listeners:
                listener.on_trimmed(oldest)

    def _notify(self) -> None:
        for listener in self._listeners:
            listener.on_changed(self)


class _Transaction:
    """Context manager form. Commits on a clean exit, aborts on any exception — the behaviour
    everybody expects and nobody remembers to write by hand."""

    __slots__ = ("_manager", "_label", "macro")

    def __init__(self, manager: UndoManager, label: str) -> None:
        self._manager = manager
        self._label = label
        self.macro: MacroCommand | None = None

    def __enter__(self) -> MacroCommand:
        self.macro = self._manager.begin(self._label)
        return self.macro

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self._manager.commit()
        else:
            self._manager.abort()
        return False


# ---------------------------------------------------------------------------
# A convenience layer, so the demo reads like an editor rather than a test
# ---------------------------------------------------------------------------


class Editor:
    """Thin facade turning user gestures into commands. Exists to keep `UndoManager` free of any
    knowledge of what a document is."""

    def __init__(self, manager: UndoManager) -> None:
        self._m = manager

    @property
    def text(self) -> str:
        return self._m.document.text

    def type(self, text: str, at: int | None = None) -> None:
        position = len(self._m.document) if at is None else at
        self._m.do(InsertText(position, text))

    def type_run(self, text: str, at: int | None = None) -> None:
        """One keystroke per character, which is what the merge policy exists to survive."""
        position = len(self._m.document) if at is None else at
        for offset, char in enumerate(text):
            self._m.do(InsertText(position + offset, char))

    def backspace(self, count: int = 1) -> None:
        for _ in range(count):
            self._m.do(DeleteText(len(self._m.document) - 1, 1))

    def replace_all(self, needle: str, replacement: str, label: str | None = None) -> int:
        """Every occurrence, as one undo entry. Right to left so earlier offsets stay valid."""
        doc = self._m.document
        hits = []
        start = doc.text.find(needle)
        while start != -1:
            hits.append(start)
            start = doc.text.find(needle, start + len(needle))
        if not hits:
            return 0
        with self._m.transaction(label or f"Replace All {needle!r}") as macro:
            for position in reversed(hits):
                self._m.do(ReplaceRange(position, len(needle), replacement))
            assert len(macro) == len(hits)
        return len(hits)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Explicit time control: the coalescing window is a rule about gaps, so the test has to own
    the gaps."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def tick(self, seconds: float = 0.01) -> None:
        self.now += seconds


def demo() -> None:
    clock, menu, audit = FakeClock(), MenuState(), TrimAudit()
    doc = TextDocument()
    manager = UndoManager(doc, policy=TypingMergePolicy(window=0.5, max_run=40),
                          clock=clock, listeners=[menu, audit])
    editor = Editor(manager)

    assert not menu.undo_enabled and menu.undo_label == "Undo"
    print(f"empty document: undo_enabled={menu.undo_enabled}, label={menu.undo_label!r}")

    # --- 1. coalescing: 11 keystrokes, far fewer undo entries --------------
    for char in "hello world":
        clock.tick(0.05)                       # fast typing, inside the window
        editor.type(char)
    assert editor.text == "hello world"
    assert manager.undo_depth == 2, manager.labels()   # the space ends the first run
    print(f"typed {len('hello world')} characters -> {manager.undo_depth} undo entries "
          f"({manager.labels()}), text={editor.text!r}")

    undone = manager.undo()
    assert editor.text == "hello ", editor.text
    print(f"one undo removed the whole word: {undone.label!r} -> text={editor.text!r}")

    # --- 2. a pause breaks the run -----------------------------------------
    manager.redo()
    clock.tick(2.0)                            # long pause: outside the window
    editor.type("!")
    assert manager.undo_depth == 3, manager.labels()
    manager.undo()
    assert editor.text == "hello world", editor.text
    print(f"after a 2s pause the '!' became its own entry; undo left {editor.text!r}")
    manager.redo()

    # --- 3. redo works, and new work destroys it ---------------------------
    manager.undo()                             # drop the "!"
    assert manager.can_redo and menu.redo_label == "Redo Typing"
    print(f"undo -> {editor.text!r}, menu says {menu.redo_label!r} "
          f"(redo depth {manager.redo_depth})")
    clock.tick(2.0)
    editor.type("?")                           # new work on a diverged history
    assert not manager.can_redo, "a new action must clear the redo stack"
    assert editor.text == "hello world?"
    print(f"typed '?' instead -> redo stack cleared (depth {manager.redo_depth}), "
          f"text={editor.text!r}")
    try:
        manager.redo()
        raise AssertionError("redo should have been unavailable")
    except NothingToRedoError as exc:
        print(f"  {exc}")

    # --- 4. transactional grouping: replace-all is ONE undo ---------------
    clock.tick(2.0)
    editor.type(" hello hello")
    before = editor.text
    assert before == "hello world? hello hello", before
    count = editor.replace_all("hello", "goodbye")
    assert count == 3 and editor.text == "goodbye world? goodbye goodbye", editor.text
    print(f"replace-all rewrote {count} occurrences -> {editor.text!r}")
    print(f"  but the history grew by exactly one entry: {menu.undo_label!r}")
    manager.undo()
    assert editor.text == before, editor.text
    print(f"one undo restored all {count}: {editor.text!r}")
    manager.redo()
    assert editor.text == "goodbye world? goodbye goodbye"

    # --- 5. an aborted transaction leaves no trace -------------------------
    depth_before = manager.undo_depth
    text_before = editor.text
    try:
        with manager.transaction("Risky batch"):
            manager.do(InsertText(0, ">> "))
            manager.do(InsertText(len(doc), " <<"))
            raise RuntimeError("validation failed halfway")
    except RuntimeError as exc:
        print(f"transaction aborted: {exc}")
    assert editor.text == text_before, editor.text
    assert manager.undo_depth == depth_before, "an aborted transaction is not an undo entry"
    print(f"  document rolled back to {editor.text!r}, history depth still {manager.undo_depth}")

    # --- 6. a macro whose child fails rolls itself back --------------------
    doomed = MacroCommand("Doomed", [
        InsertText(0, "A"),
        InsertText(1, "B"),
        DeleteText(999, 5),                    # out of range: raises
    ])
    text_before = editor.text
    try:
        manager.do(doomed)
        raise AssertionError("the macro should have failed")
    except CommandFailedError as exc:
        print(f"macro failed atomically: {exc}")
    assert editor.text == text_before, "partial macro must not survive"

    # --- 7. non-text commands ride the same stack --------------------------
    clock.tick(2.0)
    manager.do(SetStyle("font", "serif"))
    manager.do(SetStyle("font", "mono"))
    assert doc.style("font") == "mono"
    manager.undo()
    assert doc.style("font") == "serif", doc.styles
    manager.undo()
    assert doc.style("font") is None, "undoing the first SetStyle removes the key entirely"
    print(f"formatting undone through the same stack: styles now {doc.styles}")
    manager.redo()
    manager.redo()

    # --- 8. undo past the beginning ----------------------------------------
    steps = manager.undo_all()
    assert editor.text == "", f"undoing everything must empty the document, got {editor.text!r}"
    print(f"undo_all rewound {steps} entries -> text={editor.text!r}, "
          f"undo_enabled={menu.undo_enabled}")
    try:
        manager.undo()
        raise AssertionError("undo past the beginning must raise")
    except NothingToUndoError as exc:
        print(f"  {exc}")

    # --- 9. the memory budget bounds history -------------------------------
    small = UndoManager(TextDocument(), policy=NoMergePolicy(),
                        budget=HistoryBudget(max_entries=5, max_bytes=1 << 20),
                        clock=clock, listeners=[audit])
    pen = Editor(small)
    for index in range(12):
        clock.tick(1.0)
        pen.type(f"{index}")
    assert small.undo_depth == 5, small.undo_depth
    assert small.dropped_count == 7
    print(f"budget of 5 entries: 12 edits typed, {small.undo_depth} undoable, "
          f"{small.dropped_count} dropped permanently")
    rewound = small.undo_all()
    assert small.document.text == "0123456", small.document.text
    print(f"  rewinding all {rewound} leaves {small.document.text!r} — the trimmed prefix is "
          f"unreachable, which is the honest cost of a bounded history")

    # --- 10. the byte ceiling binds before the count ceiling ---------------
    byte_capped = UndoManager(TextDocument(), policy=NoMergePolicy(),
                              budget=HistoryBudget(max_entries=1000, max_bytes=400))
    quill = Editor(byte_capped)
    for _ in range(10):
        quill.type("x" * 100)
    assert byte_capped.undo_depth < 10 and byte_capped.bytes_held <= 400
    print(f"byte ceiling: 10 x 100-char pastes -> {byte_capped.undo_depth} entries, "
          f"{byte_capped.bytes_held}B held (limit 400B)")

    # --- 11. policy is swappable: same keystrokes, different granularity ---
    for policy, expected in ((NoMergePolicy(), 5), (AlwaysMergeSameTypePolicy(), 1)):
        probe = UndoManager(TextDocument(), policy=policy, clock=clock)
        typist = Editor(probe)
        typist.type_run("abcde")
        assert probe.undo_depth == expected, (policy.name, probe.undo_depth)
        print(f"  {policy.name:<28} 5 keystrokes -> {probe.undo_depth} undo entr"
              f"{'y' if probe.undo_depth == 1 else 'ies'}")

    print("all undo/redo invariants hold")


if __name__ == "__main__":
    demo()
