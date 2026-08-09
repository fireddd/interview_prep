# Extensions — Collaborative Text Editor

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Selection edits *(SDE-1)*

**Ask.** Users want to select a run of text and type over it, and they want cut and paste. Today
the editor only offers "insert at a point" and "delete N characters", and because a ranged delete
is modelled as N unit `Delete`s, replacing `world` with `there` costs six operations and six
presses of ctrl-Z. Add `replace(pos, length, text)`, `cut`, and `paste`, and make one user gesture
undo in one keystroke.

**Requirements.**
1. `replace(pos, length, text)` removes `length` characters at `pos` and inserts `text` there.
2. The wire format does not change: the server, `transform`, and `Broadcast` are untouched, and a
   peer running the unextended `Replica` still converges.
3. One `undo()` reverses the whole gesture, and reverses it *correctly* — the deleted run comes
   back in the order it was deleted.
4. A concurrent remote insert that lands inside the replaced range still survives.

**Contract delta.** None on the wire. Client-side, `undo()` now steps back one gesture rather
than one operation.

**Why this tier.** No new case in `transform`. A selection edit is not a new intention, it is a
sequence of existing intentions, so it expands at compose time. The trap worth failing on: the
inverse of a gesture is *not* the concatenation of the inverses of its operations — undoing five
unit deletes at a shared offset one at a time re-inserts each to the right of the last and gives
you back `hello dlrow`. The gesture therefore records what it removed and hands the existing undo
machinery one correct inverse, through the `Operation.inverse()` seam.

Solution: [`extension_1_selection_edit.py`](extension_1_selection_edit.py)

## Extension 2 — Presence and remote carets *(Senior)*

**Ask.** Show everyone else's caret and selection, coloured, live. The catch is that a caret is an
index into text somebody else is rewriting: the instant bob publishes "I am at offset 11", alice
deletes five characters in front of him and the number is wrong — yet bob's caret has not moved,
so alice must draw it where bob *would* be having seen her edit.

**Requirements.**
1. A presence beacon carries a selection *and the revision it was computed against*.
2. Viewers rebase a beacon the rest of the way to their own revision **and past their own
   outstanding ops** — the local edits the server has not acknowledged yet.
3. A beacon that is newer than the viewer's revision is held, not guessed at.
4. A selection whose text is deleted collapses to a caret.
5. Presence is soft state and expires on a TTL, with a heartbeat to refresh it.

**Contract delta.** Additive, and deliberately weaker than the document's. No new operation
crosses the wire and text convergence is untouched. The new promise is *eventual exactness*: once
a replica has drained the server and has nothing outstanding, every peer caret it reports equals
that peer's own caret. Transiently, peer carets are estimates — always inside `[0, len(text)]`,
and `None` (not renderable) rather than wrong when the beacon outruns the viewer.

**Why this tier.** It adds state with a lifecycle (publish, rebase, expire, heartbeat) that
interacts with an existing invariant, and it forces the ordering question: beacons can arrive
before the edits they describe, and the "rebase past your own unacked ops" step is invisible until
you notice every remote caret jumping whenever your own keystrokes are acknowledged. It also
forces the design call that a beacon must stay *outside* the OT stream — put it inside and you
have added a fourth row to the transform matrix for something that is allowed to be wrong.

Solution: [`extension_2_presence.py`](extension_2_presence.py)

## Extension 3 — Undo in a shared document *(Staff)*

**Ask.** Ctrl-Z. In a single-user editor it means "restore the document to the state before my
last edit". Define what it means here, then implement it — including redo.

**Requirements.**
1. Undo removes the effect of *your* operation and never reverts anyone else's.
2. Undo when your edit has already been annihilated by a peer must not read as a broken editor.
3. Redo must not overrule a collaborator: pressing ctrl-Z ctrl-Y must not resurrect a character
   someone else deliberately deleted.
4. Exhausting your history is an error, not a silent no-op.
5. Every replica still converges, before and after undo.

**Contract delta.** `undo()` no longer restores a previous document state and no longer promises
to be visible. It returns an `UndoResult` naming what it applied and how many dead history entries
it stepped over, and raises `NothingToUndoError` once your remaining history has all been
annihilated. `redo()` is new.

**The tension.** "Restore the previous document" and "never revert another site's operation" are
flatly contradictory the moment two people type — the first would silently discard every keystroke
your collaborators made after yours. The resolution keeps the second and gives up on positions:
undo guarantees that every character your edit inserted is removed and every character it deleted
comes back, but promises *nothing* about the resulting document matching any state it was ever in.
Two consequences the contract has to name rather than hide. **Undo can have nothing to do** — if
bob deleted the character you inserted, your inverse annihilates to `Noop`; this implementation
consumes the dead entry and keeps walking your history until one has an effect, accepting that one
ctrl-Z can then step back further than one edit, because the alternatives (do nothing visible, or
leave a permanently ineffective entry wedged on the stack) are both worse. And **redo is defined
as the inverse of what the undo actually applied**, not as a replay of your original intention: if
you typed `cat`, bob deleted the `a`, and you undo, only `c` and `t` were removable — so redo
restores only `c` and `t`, and bob's deletion stands. That is the only frame in which undo and
redo can be mutually inverse at all.

Solution: [`extension_3_collaborative_undo.py`](extension_3_collaborative_undo.py)
