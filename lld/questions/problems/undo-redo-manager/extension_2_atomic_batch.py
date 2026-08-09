"""Extension 2 — staged batches with savepoints, rehearsed before they touch the document.

What it adds
------------
`AtomicBatch` is a transaction you can change your mind inside. Commands are *staged*, not
executed: `savepoint("before-headers")` marks a position and `rollback_to("before-headers")` throws
away everything staged since — free, because nothing has run. On `commit()` the batch is rehearsed
against a throwaway copy of the document; only if every command survives the rehearsal *and* an
optional `validate(doc)` predicate accepts the rehearsed result does the batch reach the real
document, as one `MacroCommand` through the ordinary `manager.do()` path.

The point is the failure path. The core's `manager.transaction(...)` executes each command as it
arrives and unwinds on the way out, which is correct but leaves a window where the document is
half-edited and every listener has seen it. A staged batch has no such window: a failure partway
through is a failure *before* the first character changes, so "leaves nothing applied" is true by
construction rather than by careful unwinding.

Client-contract delta
---------------------
Additive, with one new rule the client must respect. `manager.do(...)` still means "apply now";
`AtomicBatch.stage(...)` means "apply later, or never", and a staged command must therefore be
executable twice — once against the rehearsal copy, once for real. Every `Command` in `solution.py`
already is: they recompute their inverse state (`DeleteText._removed`, `ReplaceRange._previous`)
inside `execute`, so the real run overwrites whatever the rehearsal recorded. A command that
captured its inverse in `__init__` would be silently wrong here, and that is the price of admission
this extension charges.

Nothing in `solution.py` changes. A failed batch is invisible to the manager: no history entry, no
listener callback, redo stack untouched, coalescing clock untouched.
"""

from __future__ import annotations

from typing import Callable, Iterable

from solution import (
    Command,
    CommandFailedError,
    DeleteText,
    Editor,
    FakeClock,
    HistoryBudget,
    HistoryError,
    HistoryListener,
    InsertText,
    MacroCommand,
    MenuState,
    NoMergePolicy,
    ReplaceRange,
    SetStyle,
    TextDocument,
    TypingMergePolicy,
    UndoManager,
)


class BatchAborted(HistoryError):
    """A batch refused to apply. Carries *where* it died, because "the batch failed" is not an
    error message a user can act on."""

    def __init__(self, label: str, stage: str, index: int | None, detail: str) -> None:
        position = "" if index is None else f" at command #{index}"
        super().__init__(f"batch {label!r} aborted during {stage}{position}: {detail}")
        self.label = label
        self.stage = stage
        self.index = index
        self.detail = detail


def rehearsal_copy(doc: TextDocument) -> TextDocument:
    """A disposable document with the same observable state, built through the public surface only.

    The receiver has no `clone`, and adding one would be a core change. It does not need one: the
    document's state *is* its text plus its styles, both of which are readable.
    """
    copy = TextDocument(doc.text)
    for key, value in doc.styles.items():
        copy.set_style(key, value)
    return copy


class AtomicBatch:
    """Stage commands, roll back to savepoints, then apply all of them or none of them.

    Composition over the manager, not a subclass of `MacroCommand`: a batch is a *builder* of one,
    and the difference matters because a batch has a lifecycle (stage, rehearse, commit) that a
    command must not have.
    """

    __slots__ = ("_manager", "label", "_validate", "_staged", "_marks", "_committed")

    def __init__(
        self,
        manager: UndoManager,
        label: str,
        *,
        validate: Callable[[TextDocument], str | None] | None = None,
        commands: Iterable[Command] = (),
    ) -> None:
        self._manager = manager
        self.label = label
        self._validate = validate
        self._staged: list[Command] = list(commands)
        self._marks: dict[str, int] = {}
        self._committed = False

    # -- staging -----------------------------------------------------------
    def stage(self, command: Command) -> "AtomicBatch":
        if self._committed:
            raise BatchAborted(self.label, "staging", None, "batch already committed")
        self._staged.append(command)
        return self

    @property
    def staged(self) -> list[Command]:
        return list(self._staged)

    def __len__(self) -> int:
        return len(self._staged)

    def savepoint(self, name: str) -> None:
        self._marks[name] = len(self._staged)

    def rollback_to(self, name: str) -> int:
        """Discard everything staged after the mark. Returns how many commands were dropped."""
        if name not in self._marks:
            raise BatchAborted(self.label, "staging", None, f"unknown savepoint {name!r}")
        mark = self._marks[name]
        dropped = len(self._staged) - mark
        del self._staged[mark:]
        # Marks taken after this one now point past the end; they die with the work they named.
        self._marks = {key: at for key, at in self._marks.items() if at <= mark}
        return dropped

    # -- committing --------------------------------------------------------
    def rehearse(self) -> TextDocument:
        """Run the staged commands against a copy and return it. Raises `BatchAborted` on the
        first command that will not apply, naming its index."""
        copy = rehearsal_copy(self._manager.document)
        for index, command in enumerate(self._staged):
            try:
                command.execute(copy)
            except Exception as exc:  # noqa: BLE001 - any receiver rejection aborts the batch
                raise BatchAborted(self.label, "rehearsal", index,
                                   f"{command.label}: {exc}") from exc
        if self._validate is not None:
            complaint = self._validate(copy)
            if complaint is not None:
                raise BatchAborted(self.label, "validation", None, complaint)
        return copy

    def commit(self) -> MacroCommand | None:
        """Rehearse, then apply for real as a single undo entry. `None` if nothing was staged."""
        if self._committed:
            raise BatchAborted(self.label, "commit", None, "batch already committed")
        if not self._staged:
            self._committed = True
            return None  # an empty batch is not an undo entry, matching `commit()` in the core
        self.rehearse()
        macro = MacroCommand(self.label, self._staged)
        self._manager.do(macro)  # atomic again inside MacroCommand.execute — belt and braces
        self._committed = True
        return macro

    def discard(self) -> int:
        """Walk away. Returns how many commands were thrown out unexecuted."""
        count = len(self._staged)
        self._staged.clear()
        self._marks.clear()
        self._committed = True
        return count

    # -- context-manager form ---------------------------------------------
    def __enter__(self) -> "AtomicBatch":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.discard()
        return False


class ChangeCounter(HistoryListener):
    """Proof-of-silence instrument: a failed batch must produce zero history notifications."""

    def __init__(self) -> None:
        self.changes = 0
        self.trims = 0

    def on_changed(self, manager: UndoManager) -> None:
        self.changes += 1

    def on_trimmed(self, dropped: Command) -> None:
        self.trims += 1


def no_shouting(doc: TextDocument) -> str | None:
    """A document-level invariant that no single command can check on its own."""
    if "!!" in doc.text:
        return "document must not contain '!!'"
    return None


def main() -> None:
    clock, menu, counter = FakeClock(), MenuState(), ChangeCounter()
    doc = TextDocument("chapter one\n")
    manager = UndoManager(doc, policy=TypingMergePolicy(window=0.5), clock=clock,
                          listeners=[menu, counter])
    editor = Editor(manager)

    # --- 1. a good batch is one undo entry --------------------------------
    batch = AtomicBatch(manager, "Insert boilerplate")
    batch.stage(InsertText(0, "TITLE: ")).stage(InsertText(len(doc) + 7, "chapter two\n"))
    assert len(batch) == 2
    assert doc.text == "chapter one\n", "staging must not touch the document"
    macro = batch.commit()
    assert macro is not None and len(macro) == 2
    assert doc.text == "TITLE: chapter one\nchapter two\n", doc.text
    assert manager.undo_depth == 1, manager.undo_depth
    assert menu.undo_label == "Undo Insert boilerplate", menu.undo_label
    print(f"2 staged commands -> 1 undo entry {menu.undo_label!r}, text={doc.text!r}")
    manager.undo()
    assert doc.text == "chapter one\n", doc.text
    manager.redo()

    # --- 2. a failure partway through leaves nothing applied --------------
    before_text, before_depth = doc.text, manager.undo_depth
    before_changes = counter.changes
    doomed = AtomicBatch(manager, "Half-valid batch")
    doomed.stage(InsertText(0, ">> "))
    doomed.stage(SetStyle("font", "mono"))
    doomed.stage(DeleteText(9999, 4))          # nothing at that offset: the batch dies here
    doomed.stage(InsertText(0, "never runs"))
    try:
        doomed.commit()
        raise AssertionError("the batch should have aborted")
    except BatchAborted as exc:
        assert exc.stage == "rehearsal", exc.stage
        assert exc.index == 2, exc.index
        print(f"caught: {exc}")
    assert doc.text == before_text, doc.text
    assert doc.styles == {}, doc.styles
    assert manager.undo_depth == before_depth, manager.undo_depth
    assert counter.changes == before_changes, "a failed batch must not notify listeners"
    print(f"  document untouched ({doc.text!r}), styles {doc.styles}, "
          f"history depth still {manager.undo_depth}, {counter.changes - before_changes} listener "
          f"callbacks fired")

    # --- 3. the failure did not eat the redo branch -----------------------
    manager.undo()                              # something to redo
    assert manager.redo_depth == 1, manager.redo_depth
    try:
        AtomicBatch(manager, "Doomed again").stage(DeleteText(500, 1)).commit()
        raise AssertionError("expected abort")
    except BatchAborted:
        pass
    assert manager.redo_depth == 1, "a batch that never applied must not clear redo"
    manager.redo()
    assert doc.text == before_text, doc.text
    print(f"a failed batch left the redo branch intact (depth 1) -> redo restored {doc.text!r}")

    # --- 4. document-level validation, which no single command can do -----
    shouty = AtomicBatch(manager, "Add emphasis", validate=no_shouting)
    shouty.stage(InsertText(len(doc), "wow!"))
    shouty.stage(InsertText(len(doc) + 4, "!"))  # legal alone, illegal together
    try:
        shouty.commit()
        raise AssertionError("validation should have rejected the batch")
    except BatchAborted as exc:
        assert exc.stage == "validation" and exc.index is None, (exc.stage, exc.index)
        print(f"caught: {exc}")
    assert doc.text == before_text, doc.text
    assert "wow" not in doc.text
    print(f"  every command applied cleanly and the *result* was still rejected; text={doc.text!r}")

    # --- 5. savepoints: change your mind before anything runs -------------
    partial = AtomicBatch(manager, "Speculative edit", validate=no_shouting)
    partial.stage(InsertText(0, "[draft] "))
    partial.savepoint("after-tag")
    partial.stage(InsertText(0, "!!"))
    partial.stage(InsertText(0, "??"))
    assert len(partial) == 3
    dropped = partial.rollback_to("after-tag")
    assert dropped == 2, dropped
    assert len(partial) == 1, len(partial)
    partial.commit()
    assert doc.text == "[draft] " + before_text, doc.text
    assert manager.undo_depth == before_depth + 1, manager.undo_depth
    print(f"rolled back {dropped} staged commands to a savepoint, committed the remaining "
          f"{len(partial)} -> {doc.text!r}")

    # --- 6. the context-manager form discards on any exception ------------
    text_before, depth_before = doc.text, manager.undo_depth
    try:
        with AtomicBatch(manager, "Interrupted") as scope:
            scope.stage(InsertText(0, "A"))
            scope.stage(InsertText(0, "B"))
            raise RuntimeError("user hit escape")
    except RuntimeError as exc:
        print(f"scope exited on {exc!r}")
    assert doc.text == text_before, doc.text
    assert manager.undo_depth == depth_before, manager.undo_depth
    print(f"  nothing staged ever ran; text={doc.text!r}, depth={manager.undo_depth}")

    # --- 7. a batch nests inside a core transaction as one child ----------
    text_before = doc.text
    with manager.transaction("Outer") as outer:
        AtomicBatch(manager, "Inner batch").stage(InsertText(0, "<")).stage(
            InsertText(len(doc) + 1, ">")).commit()
        manager.do(SetStyle("weight", "bold"))
        assert len(outer) == 2, len(outer)   # the whole batch counts as one child
    assert manager.undo_depth == depth_before + 1, manager.undo_depth
    assert doc.text.startswith("<") and doc.text.endswith(">"), doc.text
    manager.undo()
    assert doc.text == text_before, doc.text
    assert doc.style("weight") is None, doc.styles
    print(f"a batch nested in a transaction is one child of it; one undo removed both -> "
          f"{doc.text!r}")
    manager.redo()

    # --- 8. rehearsal does not double-apply, and re-derives the inverse ---
    probe = UndoManager(TextDocument("aaa bbb aaa"), policy=NoMergePolicy())
    swap = AtomicBatch(probe, "Swap")
    swap.stage(ReplaceRange(8, 3, "ccc")).stage(ReplaceRange(0, 3, "ccc"))
    swap.commit()
    assert probe.document.text == "ccc bbb ccc", probe.document.text
    probe.undo()
    assert probe.document.text == "aaa bbb aaa", probe.document.text
    print(f"commands ran twice (rehearsal + real) and undo still restored {probe.document.text!r}")

    # --- 9. the batch is one budget item, and it can evict a lot ----------
    audit = ChangeCounter()
    small = UndoManager(TextDocument(), policy=NoMergePolicy(),
                        budget=HistoryBudget(max_entries=4, max_bytes=1 << 20),
                        listeners=[audit])
    pen = Editor(small)
    for index in range(4):
        pen.type(f"{index}")
    assert small.undo_depth == 4 and audit.trims == 0
    fat = AtomicBatch(small, "Bulk import")
    for index in range(3):
        fat.stage(InsertText(index, "z"))
    fat.commit()
    assert small.undo_depth == 4, small.undo_depth
    assert audit.trims == 1, audit.trims
    assert small.dropped_count == 1, small.dropped_count
    print(f"a 3-command batch consumed exactly 1 of 4 history slots and evicted "
          f"{small.dropped_count} old entry")
    rewound = small.undo_all()
    assert small.document.text == "0", small.document.text
    print(f"  rewinding all {rewound} left {small.document.text!r} — the evicted first keystroke "
          f"is gone for good")

    # --- 10. a batch cannot be reused ------------------------------------
    spent = AtomicBatch(manager, "One shot")
    spent.stage(InsertText(0, "#"))
    spent.commit()
    try:
        spent.commit()
        raise AssertionError("a committed batch must refuse a second commit")
    except BatchAborted as exc:
        print(f"caught: {exc}")
    manager.undo()

    # --- 11. an empty batch is not an undo entry --------------------------
    depth_before = manager.undo_depth
    assert AtomicBatch(manager, "Nothing to do").commit() is None
    assert manager.undo_depth == depth_before, manager.undo_depth
    print(f"an empty batch committed to nothing; depth still {manager.undo_depth}")

    # --- 12. MacroCommand is still the last line of defence ---------------
    #  A command that lies during rehearsal (succeeds on a copy, fails for real) is caught by the
    #  core's own rollback, which is why the batch does not replace it.
    class FlakyDelete(DeleteText):
        __slots__ = ("_runs",)
        label = "Flaky"

        def __init__(self, position: int, length: int) -> None:
            super().__init__(position, length)
            self._runs = 0

        def execute(self, target: TextDocument) -> None:
            self._runs += 1
            if self._runs > 1:
                raise RuntimeError("only works on the rehearsal copy")
            super().execute(target)

    text_before, depth_before = doc.text, manager.undo_depth
    liar = AtomicBatch(manager, "Trusting batch")
    liar.stage(InsertText(0, "|")).stage(FlakyDelete(1, 2))
    try:
        liar.commit()
        raise AssertionError("the real run should have failed")
    except CommandFailedError as exc:
        print(f"rehearsal passed, real run failed: {exc}")
    assert doc.text == text_before, doc.text
    assert manager.undo_depth == depth_before, manager.undo_depth
    print(f"  MacroCommand rolled the half-applied macro back: {doc.text!r}, depth "
          f"{manager.undo_depth}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
