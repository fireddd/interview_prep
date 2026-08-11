"""Extension 1 (SDE-1) — Selection edits: type over a selection, undo it as one keystroke.

Real editors let you select a run of text and type over it. Today `Replica` exposes only `insert`
and `delete(length)`, and because a ranged delete is deliberately modelled as N unit `Delete`s
(see the docstring on `Delete`), replacing "world" with "there" costs six operations and six
presses of ctrl-Z.

The extension adds `SelectionReplica.replace(pos, length, text)` plus `cut` and `paste`, and makes
one gesture undo in one step. It adds no new case to `transform`: the transform has nine cases
because there are three wire operation types, and a fourth type is a fourth row *and* column in
that matrix — the opposite of a drop-in. A selection edit is not a new intention, it is a sequence
of existing intentions, so it expands at compose time and travels the wire as ordinary
`Delete`/`Insert` messages.

The part worth failing on first: **the inverse of a gesture is not the concatenation of the
inverses of its operations.** Undoing "delete w,o,r,l,d" one op at a time pops them in reverse and
re-inserts each at the same offset, and the insert-vs-insert tie-breaker puts each later insert to
the right of the earlier one — you get back `hello dlrow`. So the gesture records what it removed
and what it added, and hands the *existing* undo machinery a single correct inverse via `Gesture`,
a private `Operation` that is never applied and never sent. That is the seam: `undo` is written
against `Operation.inverse()`, so a new operation type slots in behind it without a core edit,
precisely because this one never reaches `transform`.

Contract delta: none on the wire. The server, `transform`, and `Broadcast` are untouched and a
peer running the unextended `Replica` still converges. Client-side, `undo()` now steps back one
gesture rather than one operation. Concurrency semantics are unchanged: a remote insert landing
inside the replaced range still survives, because each unit delete is transformed individually
exactly as before.

    python3 problems/collaborative-editor/extension_1_selection_edit.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    Delete,
    EditorError,
    Insert,
    OTServer,
    Operation,
    Replica,
    settle,
)


@dataclass(frozen=True, slots=True)
class Gesture(Operation):
    """One user gesture (`removed` was cut, `added` was typed in its place) at `pos`.

    Never applied to a document and never submitted to the server — it exists only so that the
    local undo stack holds one entry whose `inverse()` is the correct inverse of the whole
    gesture, valid on the document immediately after the gesture. `undo` then transforms that
    inverse forward through everything that arrived since, exactly as it does for a single op.
    """

    removed: str = ""
    added: str = ""

    def apply(self, text: str) -> str:
        raise EditorError("Gesture is a bookkeeping op: apply its expansion, not the gesture")

    def inverse(self) -> list[Operation]:
        # Right after the gesture, `added` sits at `pos`: N unit deletes there remove it, and one
        # insert puts `removed` back as a single run — which is what keeps the characters in order.
        undo_added = [Delete(self.pos, self.site, char) for char in self.added]
        restore = [Insert(self.pos, self.site, self.removed)] if self.removed else []
        return [*undo_added, *restore]

    def __repr__(self) -> str:
        return f"Gesture({self.pos},-{self.removed!r},+{self.added!r},{self.site})"


class SelectionReplica(Replica):
    """Adds selection replace. Subclasses rather than wraps, because `replace` must compose
    *through* the inherited `insert`/`delete` so the ops still enter `_buffer` and the Jupiter
    one-operation-in-flight invariant is preserved."""

    def replace(self, pos: int, length: int, text: str) -> list[Operation]:
        """Delete `length` characters at `pos`, then insert `text` there. One undo entry."""
        removed = self.document.text[pos:pos + length]
        depth = len(self._undo)
        ops: list[Operation] = []
        if length:
            ops.extend(self.delete(pos, length))
        if text:
            ops.append(self.insert(pos, text))
        if ops:
            # Collapse the per-op undo entries this gesture just pushed into one.
            last_index = self._undo[-1][1]
            del self._undo[depth:]
            self._undo.append((Gesture(pos, self.site, removed, text), last_index))
        return ops

    def paste(self, pos: int, text: str) -> list[Operation]:
        return self.replace(pos, 0, text)

    def cut(self, pos: int, length: int) -> list[Operation]:
        return self.replace(pos, length, "")


def main() -> None:
    server = OTServer("hello world")
    alice = SelectionReplica("alice", server)
    bob = SelectionReplica("bob", server)

    # -- 1. a selection edit is six operations but one undo entry -----------
    alice.replace(6, 5, "there")
    assert alice.text == "hello there", alice.text
    wire = alice.outstanding
    assert len(wire) == 6, wire
    assert all(isinstance(op, (Insert, Delete)) for op in wire), wire
    assert not any(isinstance(op, Gesture) for op in wire), "Gesture must never reach the wire"
    print(f"alice replace     -> {alice.text!r}  ({len(wire)} ops on the wire, 1 undo entry)")

    undone = alice.undo()
    assert alice.text == "hello world", alice.text
    assert len(undone) == 6, undone
    print(f"alice undo (1 key)-> {alice.text!r}  ({len(undone)} inverse ops, order preserved)")

    settle(alice, bob)
    assert alice.text == bob.text == server.text == "hello world"

    # -- 2. a concurrent insert inside the replaced range still survives ----
    # "hello world":  h0 e1 l2 l3 o4 _5 w6 o7 r8 l9 d10
    alice.go_offline()
    bob.go_offline()
    alice.replace(6, 5, "there")   # rip out "world", type "there"
    bob.insert(8, "!")             # between 'r' and 'l', inside alice's selection
    assert alice.text == "hello there", alice.text
    assert bob.text == "hello wo!rld", bob.text
    alice.go_online()
    bob.go_online()
    settle(alice, bob)

    assert alice.text == bob.text == server.text, (alice.text, bob.text, server.text)
    assert server.text == "hello there!", server.text
    print(f"concurrent insert -> {server.text!r}  (bob's '!' survived the replace)")

    # -- 3. undoing the gesture after a remote edit landed on top -----------
    # The gesture's single inverse is transformed past bob's '!', so "world" comes back intact
    # and the '!' stays where the network put it.
    undone = alice.undo()
    settle(alice, bob)
    assert alice.text == bob.text == server.text, (alice.text, bob.text)
    assert server.text == "hello world!", server.text
    print(f"undo across remote-> {server.text!r}")

    # -- 4. gestures interleave correctly with plain edits ------------------
    bob.insert(0, ">")
    settle(alice, bob)
    bob.cut(1, 5)                  # gesture: remove "hello"
    settle(alice, bob)
    assert bob.text == "> world!", bob.text
    bob.undo()                     # one keystroke restores the whole cut, in order
    settle(alice, bob)
    assert bob.text == ">hello world!", bob.text
    bob.undo()                     # the plain insert, still one op
    settle(alice, bob)
    assert bob.text == "hello world!", bob.text
    assert alice.text == bob.text == server.text
    print(f"cut/undo/undo     -> {bob.text!r}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
