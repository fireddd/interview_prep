"""Extension 3 (Staff) — Undo in a shared document, and the promise it can no longer keep.

**The tension.** Single-user undo means one thing: *restore the document to the state before my
last edit*. In a shared document that sentence is not merely hard to implement, it is wrong — it
would silently discard every keystroke your collaborators typed after yours. Undo has to be
redefined, and the redefinition is the work; the code is thirty lines of inverse-and-transform
that `Replica.undo` already sketches.

**What undo is redefined to mean here.** Undo inverts *your* operation and transforms that inverse
past everything applied since, yours and theirs. Formally the promise becomes:

    U1  Every character that edit inserted is removed; every character it deleted comes back.
    U2  No operation by another site is reverted, ever.
    U3  Positions are not promised. The result need not equal any state the document was ever in,
        and usually does not — "hello" undone out of the middle of someone else's sentence leaves
        their sentence, reflowed.

U3 is the guarantee being given up, and it must be given up: U2 and "restore the previous
document" are flatly contradictory the moment two people type. Dropping U3 is what buys U2.

**Two consequences the contract has to name, because users will hit both.**

1. *Undo can have nothing to do.* If bob deleted the character your edit inserted, your inverse
   annihilates to `Noop` — the transform is correct, and the keystroke does nothing. A ctrl-Z that
   visibly does nothing reads as a broken editor, so this implementation **skips annihilated
   entries and keeps walking your history until one has an effect**, reporting how many it passed.
   The price, stated plainly: one ctrl-Z can step further back through your history than one edit.
   The alternative — consume the entry and change nothing — is worse, and *not* consuming it is
   worse still: the entry can never become effective again, so it would wedge the stack forever.

2. *Redo must not resurrect a peer's deletion.* Naively, redo re-applies your original intention,
   so if you insert "cat", bob deletes the "a", you undo and then redo, the "a" comes back — you
   have overruled bob by pressing ctrl-Z ctrl-Y. This implementation defines redo as **the inverse
   of what the undo actually applied**, not as a replay of the original intention. Undo could only
   remove the "c" and the "t", so redo can only restore the "c" and the "t". The "a" stays dead.
   That makes undo/redo mutually inverse *with respect to the current document*, which is the only
   frame in which the pair can be inverse at all.

Undo and redo are then literally the same routine over two stacks, which is the design falling
out of the contract rather than being imposed on it: pop a run, invert it, transform the inverse
past everything since, apply, push the applied form onto the other stack.

**Contract delta.** `undo()` no longer restores a previous document state and no longer promises
to be visible; it returns an `UndoResult` naming what it did and how many dead entries it stepped
over, and raises `NothingToUndoError` when your entire remaining history has been annihilated.
`redo()` is new. Convergence is untouched: inverses are ordinary `Insert`/`Delete` operations
submitted through the same buffer, so every replica still converges.

    python3 problems/collaborative-editor/extension_3_collaborative_undo.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    EditorError,
    NothingToUndoError,
    OTServer,
    Operation,
    Replica,
    settle,
    transform_position,
    transform_sequences,
)


@dataclass(frozen=True, slots=True)
class Run(Operation):
    """A contiguous run of operations, treated as one undo step.

    Never applied and never sent — it exists so an undo stack entry can be a *group* (an undo that
    applied three inverses, a paste that expanded into five ops) while `undo` keeps working
    against the single `Operation.inverse()` seam. Inverting a run is the one place where order
    matters and no transformation is needed: `inv(o1..ok)` applied immediately afterwards is
    `inv(ok)`, then `inv(o(k-1))`, ... — each one lands on exactly the state its own operation
    produced.
    """

    ops: tuple[Operation, ...] = ()

    def apply(self, text: str) -> str:
        raise EditorError("Run is a bookkeeping op; apply its members, not the run")

    def inverse(self) -> list[Operation]:
        return [inv for op in reversed(self.ops) for inv in op.inverse()]

    def __repr__(self) -> str:
        return f"Run({list(self.ops)})"


@dataclass(frozen=True, slots=True)
class UndoResult:
    """What a ctrl-Z actually did, which is no longer obvious enough to leave implicit."""

    applied: tuple[Operation, ...] = ()
    skipped: int = 0
    text_before: str = ""
    text_after: str = ""

    @property
    def visible(self) -> bool:
        return self.text_before != self.text_after


@dataclass(frozen=True, slots=True)
class _Entry:
    """A stack entry: the operation (or run) to invert, and where it sits in `document.applied`."""

    op: Operation
    index: int
    label: str = ""


class UndoableReplica(Replica):
    """Selective undo/redo. Overrides `Replica.undo` rather than wrapping it, because the decision
    this extension is about — what to do when the inverse annihilates — is taken *inside* the base
    method, between transforming the inverse and applying it."""

    def __init__(self, site: str, server: OTServer) -> None:
        super().__init__(site, server)
        self._undo_stack: list[_Entry] = []
        self._redo_stack: list[_Entry] = []

    # -- local edits: one gesture per call, and redo is invalidated ----------

    def insert(self, pos: int, text: str) -> Operation:
        op = super().insert(pos, text)
        self._record(op, f"insert {text!r}@{pos}")
        return op

    def delete(self, pos: int, length: int = 1) -> list[Operation]:
        ops = super().delete(pos, length)
        self._record(Run(pos, self.site, tuple(ops)), f"delete {length}@{pos}")
        return ops

    def _record(self, op: Operation, label: str) -> None:
        # The base class pushes one entry per unit op onto `_undo`; this class keeps its own stack
        # with one entry per *gesture*, so a ctrl-Z is a keystroke rather than a character.
        self._undo.clear()
        self._undo_stack.append(_Entry(op, len(self.document.applied) - 1, label))
        self._redo_stack.clear()

    # -- the shared routine -------------------------------------------------

    def _step(self, source: list[_Entry], sink: list[_Entry], what: str) -> UndoResult:
        """Pop a run, invert it, transform the inverse past everything applied since, apply.

        `since` is *everything* — the peer operations that arrived and this replica's own later
        edits alike. There is no distinction to make: an inverse has to be valid against the
        document as it is now, and the document as it is now contains both.
        """
        before = self.document.text
        skipped = 0
        while source:
            entry = source.pop()
            since = self.document.applied[entry.index + 1:]
            inverses, _ = transform_sequences(entry.op.inverse(), since, self._tie)
            effective = [inv for inv in inverses if not inv.is_noop]
            if not effective:
                # U-consequence 1: the edit has no surviving effect. Consume the entry (it can
                # never become effective again) and keep walking.
                skipped += 1
                continue
            for inv in effective:
                self.document.apply(inv)
                self.cursor = transform_position(self.cursor, inv)
                self._buffer.append(inv)
                self._send_next()
            sink.append(_Entry(Run(0, self.site, tuple(effective)),
                               len(self.document.applied) - 1, entry.label))
            return UndoResult(tuple(effective), skipped, before, self.document.text)
        raise NothingToUndoError(
            f"{self.site!r} has nothing left to {what}"
            + (f" ({skipped} entries had already been annihilated by other sites)" if skipped else "")
        )

    def undo(self) -> UndoResult:
        return self._step(self._undo_stack, self._redo_stack, "undo")

    def redo(self) -> UndoResult:
        """Inverse of what the undo *applied*, never a replay of the original intention."""
        return self._step(self._redo_stack, self._undo_stack, "redo")


def main() -> None:
    server = OTServer("")
    alice = UndoableReplica("alice", server)
    bob = UndoableReplica("bob", server)

    # -- 1. undo cannot mean "restore the previous document" ----------------
    alice.insert(0, "cat")
    settle(alice, bob)
    bob.insert(2, "X")                     # bob types inside alice's word
    settle(alice, bob)
    assert alice.text == bob.text == "caXt", alice.text

    result = alice.undo()
    settle(alice, bob)
    # Restoring the snapshot from before alice's insert would have produced "" — silently
    # deleting bob's keystroke. U2 says that is not undo's to give away.
    assert alice.text == bob.text == server.text == "X", alice.text
    assert result.text_before == "caXt" and result.text_after == "X"
    assert len(result.applied) == 3 and result.skipped == 0
    print(f"alice undo 'cat'  {result.text_before!r} -> {result.text_after!r} "
          f"(snapshot-restore would have given '' and eaten bob's X)")

    # -- 2. redo is the inverse of what the undo applied --------------------
    result = alice.redo()
    settle(alice, bob)
    assert alice.text == bob.text == "caXt", alice.text
    print(f"alice redo        {result.text_before!r} -> {result.text_after!r}")

    # ...and now bob kills a character in the middle of alice's word.
    bob.delete(1, 1)                       # the 'a' of "cat"
    settle(alice, bob)
    assert alice.text == "cXt", alice.text

    result = alice.undo()
    settle(alice, bob)
    assert alice.text == bob.text == "X", alice.text
    assert len(result.applied) == 2, result.applied   # only 'c' and 't' survived to be removed
    print(f"alice undo again  {result.text_before!r} -> {result.text_after!r} "
          f"({len(result.applied)} inverses: the 'a' bob deleted annihilated)")

    result = alice.redo()
    settle(alice, bob)
    # The punchline: redo restores what the undo removed, so bob's deletion of the 'a' stands.
    # A redo defined as "replay my original insert of 'cat'" would have resurrected it.
    assert alice.text == bob.text == "cXt", alice.text
    assert "a" not in alice.text
    print(f"alice redo        {result.text_before!r} -> {result.text_after!r} "
          f"(bob's deletion of 'a' is NOT resurrected)")

    # -- 3. undo can have nothing to do, so it walks ------------------------
    alice.insert(3, "!")                   # "cXt!"
    settle(alice, bob)
    assert alice.text == "cXt!", alice.text
    bob.delete(3, 1)                       # bob removes the '!' alice just typed
    settle(alice, bob)
    assert alice.text == bob.text == "cXt", alice.text

    result = alice.undo()                  # top entry is annihilated: skip it, undo 'cat' again
    settle(alice, bob)
    assert result.skipped == 1, result.skipped
    assert result.visible and alice.text == bob.text == "X", alice.text
    print(f"alice undo        skipped {result.skipped} annihilated entry, "
          f"{result.text_before!r} -> {result.text_after!r}")

    # -- 4. exhaustion is an error, not a silent no-op ----------------------
    alice.redo()                           # back to "cXt"
    settle(alice, bob)
    assert alice.text == "cXt"
    alice.undo()                           # "X" again; alice's history is now empty
    settle(alice, bob)
    assert alice.text == bob.text == "X", alice.text
    try:
        alice.undo()
    except NothingToUndoError as exc:
        print(f"alice undo        NothingToUndoError: {exc}")
    else:
        raise AssertionError("an exhausted undo stack must raise, not silently do nothing")

    # -- 5. and bob's own history is untouched by any of it -----------------
    # Every one of alice's inverses was an ordinary operation on the wire, so bob can still undo
    # his own edits, and the two histories never interfere.
    result = bob.undo()                    # bob's most recent edit: deleting alice's '!'
    settle(alice, bob)
    print(f"bob undo          {result.text_before!r} -> {result.text_after!r} "
          f"(skipped {result.skipped})")
    assert alice.text == bob.text == server.text, (alice.text, bob.text, server.text)
    assert alice.settled() and bob.settled()
    print(f"converged         {server.text!r}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
