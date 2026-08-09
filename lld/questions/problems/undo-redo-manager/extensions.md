# Extensions — Undo/Redo Manager

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **The stack holds `Command`,
not edits** — anything that can apply and invert itself belongs on it, and the manager never learns
what a document is. And **undo means restore the state `execute` changed** — which holds beautifully
for the first two extensions and is exactly what the third has to renegotiate.

## Extension 1 — Drag-and-drop, and a drag that is one undo entry *(SDE-1)*

**Ask.** Add `MoveRange(source, length, dest)`: cut a block of text here, drop it there, as one undo
entry. Then make a continuous drag — several drops of the same block before the user lets go —
collapse into a single entry, without changing how typing coalesces.

**Requirements.**
1. `dest` is the offset the drop cursor was over, in the document *before* the block is lifted. A
   rightward move therefore lands at `dest - length`; get that right in `execute`, in `undo`, and in
   the merge, from the same derivation.
2. A drop *inside* the dragged block is rejected in the constructor, before anything runs.
3. Coalescing goes through the existing `MergePolicy` seam and must leave typing granularity alone.
4. Zero changes to `solution.py`.

**Contract delta.** None. `Command` and `MergePolicy` are the two seams the core advertises;
`manager.do(MoveRange(...))` and `policy=DragMergePolicy(TypingMergePolicy())` both work on an
unmodified `UndoManager`.

**Why this tier.** This is the seam working as advertised, and the payoff is what you notice while
using it. `MoveRange` is the first command here that destroys nothing — the characters are still in
the document after it runs — so it stores no payload and its `footprint` is a flat 64 bytes however
much text it moves, while `DeleteText(0, 200)` costs 264. Same visible edit size, four times the
history cost, because one of them is the only place the removed text still exists. The demo asserts
both numbers.

The other thing to notice is that `merge_with` must work on a command that has never been executed:
the manager replaces the top of the undo stack with the merged command and never calls `execute` on
it, so the merged entry's `undo` has to be correct from its constructor arguments alone. That is why
`landing` is a derived property rather than a field written during `execute` — and why merging
re-expresses the second drop back in the original coordinate frame.

Solution: [`extension_1_move_range.py`](extension_1_move_range.py)

## Extension 2 — Batches that fail before they touch the document *(Senior)*

**Ask.** A transaction you can change your mind inside. Stage commands instead of running them,
mark savepoints and roll back to them, validate the *result* against a document-level rule, and only
then apply everything as one undo entry. A failure partway through must leave nothing applied.

**Requirements.**
1. `savepoint(name)` / `rollback_to(name)` discard staged work; nothing has run, so nothing unwinds.
2. `commit()` rehearses the whole batch against a throwaway copy of the document. The first command
   that will not apply aborts the batch, naming its index.
3. A `validate(doc)` predicate sees the rehearsed result and can reject a batch in which every
   individual command succeeded.
4. A failed batch is invisible: no history entry, **no listener callback**, redo stack untouched.
5. Still one undo entry on success, and still nests inside a core `manager.transaction(...)`.

**Contract delta.** Additive, with one new rule the client must respect. `do(...)` still means
"apply now"; `stage(...)` means "apply later, or never" — so a staged command must be executable
twice, once against the rehearsal copy and once for real. Every command in `solution.py` already is,
because they recompute their inverse state inside `execute` (`DeleteText._removed`,
`ReplaceRange._previous`). A command that captured its inverse in `__init__` would be silently wrong
here, and that is the price of admission this extension charges.

**Why this tier.** The core already has atomic macros, so the interesting part is not "make it
atomic" — it is the *window*. `manager.transaction(...)` executes each command as it arrives and
unwinds on the way out; correct, but there is a stretch of time where the document is half-edited
and every `HistoryListener` has already been told about it. Staging removes the window instead of
cleaning up after it, which turns "leaves nothing applied" from a property you maintain into one you
cannot violate. The demo asserts the silence directly, with a listener that counts `on_changed`
calls across a failed batch and expects zero.

Rehearsal is also the only way to get requirement 3. `no_shouting` rejects a document containing
`!!`, built from two inserts of `!` that are each perfectly legal — no command can check that, and
no command should have to. The rehearsal copy is built through the public surface (`doc.text`,
`doc.styles`) precisely because adding `TextDocument.clone()` would be a core change.

Two invariants the batch must not disturb, both asserted: a batch that never applied does not clear
the redo branch (it never reached `_record`), and a batch is exactly *one* budget item — three
staged commands consume one of four history slots and evict one old entry, not three.
`MacroCommand` stays underneath as the last line of defence, and the demo proves it earns its keep
with a command that passes the rehearsal and fails for real.

Solution: [`extension_2_atomic_batch.py`](extension_2_atomic_batch.py)

## Extension 3 — What does undo mean when the inverse does not exist? *(Staff)*

**Ask.** Put an email send, a file upload, and a push broadcast on the same undo stack as typing.
Decide what undo means for each, and make the irreversible visible *before* it happens rather than
after.

**Requirements.**
1. A command declares how far back it can be taken, and that rating may be dynamic.
2. Consequences are previewable without executing anything.
3. Undo may refuse, and the refusal must be distinguishable from an empty stack.
4. Undo may itself have external effects, so it asks for consent too — as does redo.
5. A `MacroCommand` must not be able to launder an irreversible child.

**The tension.** `Command.undo` promises to restore exactly the state `execute` changed. That
promise is a statement about memory, and the demo opens by showing what it is worth once a command
reaches outside memory: a bare `UndoManager` undoes a send, the receipt line vanishes from the
document, the manager reports a clean history — and the board still has the email. Nothing errored.
The abstraction did not fail loudly; it failed by continuing to work on the half of the state it
knows about, which is worse, because the user's evidence that the undo worked is the document.

Three answers exist. **Keep irreversible commands off the stack**: the send is not undoable and the
Edit menu never claims otherwise — honest, but it also means the four ordinary edits the user made
around it have to be reasoned about separately, and any tool that wraps a send in a macro puts it
back on the stack anyway. **Let undo do its best silently**: send a retraction, delete the blob, and
report success — this is the status quo dressed up, and it means "undo" spends the user's
credibility with their recipients without asking. **Split undo into kinds, declared by the command
and enforced by a gate that asks before the action, not after.**

The third is the only one that survives contact with a macro, and the reason is worth saying out
loud: the first two answers reason about commands, and the Composite means the thing on the stack is
not necessarily the thing with the effect. `rate()` recurses through `MacroCommand.children` and a
composite is rated by its worst child, so wrapping a broadcast in "Publish release" changes nothing
about what the user is told.

So `Reversibility` has four values, and each earns its place. **REVERSIBLE** is memory: no prompt,
nothing changes. **DEFERRED** is the grace window — mail sits in an `Outbox` until a clock the test
owns says it is due, and undo inside the window is a *genuine* inverse because nothing left the
process. **COMPENSABLE** is the honest middle: the delivered email can be answered with a retraction
and the uploaded blob can be deleted, but both leave a mark, so undo asks first and a refusal leaves
the entry on the stack, still undoable later. **IRREVERSIBLE** is the broadcast, and it becomes a
*barrier*: `GuardedHistory` records a floor and refuses to cross it with `SealedHistoryError`, which
is deliberately not `NothingToUndoError` — the entries below are still there and still correct, they
are simply unreachable. `NotifySubscribers.undo` raises rather than shrugging, and that line is
unreachable by construction.

The same command is `DEFERRED` at t+2s and `COMPENSABLE` at t+10s with no field on it changed; only
the clock moved. That is why the rating is a method rather than a class attribute, and why undo has
to re-ask at undo time instead of trusting what the gate was told at `do` time.

Requirement 2 is the part that most repays the effort. `preview()` returns the effects *and* the
cost of accepting them — "buzzes 5000 phones" plus "and permanently seals 1 earlier undo entry" —
computed and shown while the world is still untouched, which the demo checks by asserting the push
service is empty after previewing. Telling a user their history is sealed is a bug report if it
arrives afterwards and a decision if it arrives before.

One case is left deliberately unresolved rather than papered over: an irreversible macro stays
*fully applied*, memory half included, because half-undoing a macro to be tidy about the reversible
part would leave a state the user never asked for and no entry to get back from.

Solution: [`extension_3_irreversible_effects.py`](extension_3_irreversible_effects.py)
