# Undo/Redo Manager

> Two stacks and four rules: new work clears redo, rapid typing collapses into one entry, a
> transaction is one entry, and history has a ceiling.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/undo-redo-manager)

## Problem

Every editor needs undo, and the naive version — a stack of document snapshots — is wrong on both
axes. It uses memory proportional to the document size times the history depth, and it gives the
wrong granularity: the user typed a sentence and expects Ctrl-Z to remove a word, not the whole
sentence and not one letter. The right model is a stack of *reversible operations*, each storing
only the delta it needs to invert itself, and the design work is in the rules around those
operations rather than in the operations themselves.

There are four rules and each one is a place candidates go wrong. The first is that a new action
clears the redo stack — once you undo three edits and then type something new, the three you undid
are unreachable, because history has branched and the linear model cannot represent both branches.
The second is coalescing: a user generating sixty keystrokes a second must not generate sixty undo
entries, so consecutive compatible edits fold into one — but the folding has to break on a pause,
on a word boundary and on a newline, or a fast typist gets one giant entry and undo becomes useless
in the other direction. The third is transactional grouping: a replace-all that rewrites twelve
occurrences is conceptually one edit, and the undo stack has to be able to hold "twelve edits that
behave as one." The fourth is that history is not free — an unbounded undo stack in a long-running
editor is a memory leak with a friendly name.

The pattern that carries all of this is Command: an object that holds an operation, its arguments,
and enough of the prior state to reverse it. Once edits are objects, grouping them is a Composite,
coalescing them is a method on the pair, and bounding history is arithmetic over a `footprint`
property. The manager itself ends up small, which is the sign the decomposition is right.

## Requirements

### Functional

1. Execute an edit and record it, so it can be undone and then redone.
2. Undo and redo in LIFO order; raise a specific error at either end of the history.
3. Clear the redo stack whenever new work is recorded.
4. Coalesce consecutive compatible edits into one undo entry, under a pluggable policy, breaking
   the run on a time gap, a word boundary, a newline or a non-contiguous cursor move.
5. Group arbitrary edits into a single undo entry via a macro command, with a context-manager form
   that commits on success and rolls back on any exception.
6. Roll back a partially applied macro if one of its children fails, leaving the document
   untouched.
7. Bound history by both entry count and retained bytes, dropping the oldest entries and
   announcing each drop.
8. Notify listeners so a toolbar knows whether the buttons are enabled and what they should say.

### Non-functional

The manager holds an `RLock` because `commit` re-enters `_record` and because a background
autosave could plausibly read the depth while an edit is being applied — though the honest note is
that a single-user editor has little real contention. Memory accounting is approximate by design:
`footprint` returns an estimate, and being off by a constant factor changes when trimming happens,
not whether trimming is correct. Coalescing decisions depend on elapsed time, so the clock is
injected and the demo controls every gap explicitly rather than sleeping.

### Out of scope

Selective (non-linear) undo, where the user picks an arbitrary past command to reverse — that needs
operational transforms or a command tree and is a genuinely different problem. Collaborative
editing and conflict resolution. Persisting history across sessions. Cursor and selection
restoration, which real editors fold into each command and which would be an extra field rather
than a design change. Efficient text storage: a real editor uses a rope or piece table, and nothing
in the undo machinery depends on which.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Command` | One reversible edit: `execute`, `undo`, a memory `footprint`, and a `merge_with` hook. |
| `InsertText` | Typing. The command that coalesces, since it is the one users generate in bursts. |
| `DeleteText` | Backspace or cut; stores the removed text because nothing else can reconstruct it. |
| `ReplaceRange` | A single replace, storing the text it overwrote. |
| `SetStyle` | A non-text edit, proving the stack is not text-specific. |
| `MacroCommand` | Composite of commands that behaves as one undo entry, and rolls back on partial failure. |
| `MergePolicy` | Strategy deciding whether two adjacent commands should collapse. |
| `NoMergePolicy` | Every keystroke is its own entry. |
| `TypingMergePolicy` | Collapses bursts, breaking on pause, whitespace, newline or run length. |
| `AlwaysMergeSameTypePolicy` | Aggressive coalescing for scripted or batch contexts. |
| `HistoryBudget` | The two ceilings: entry count and retained bytes. |
| `UndoManager` | The two stacks, the four rules, the transaction scopes and the trimming. |
| `_Transaction` | Context-manager form: commit on clean exit, abort on exception. |
| `HistoryListener` | Observer interface for history changes and trims. |
| `MenuState` | Mirrors the Edit menu: enabled flags and labels. |
| `TrimAudit` | Records what fell off the bottom, since a dropped command is permanently unreachable. |
| `TextDocument` | The receiver. Knows nothing about undo. |
| `Editor` | Thin facade turning gestures into commands, including replace-all as one transaction. |
| `FakeClock` | Explicit time control for the coalescing window. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`UndoManager` owns the history; the document is the receiver and knows nothing about undo. The
`Command` objects you hand in cross the boundary, as does the merge policy and the budget. How the
history is stored — two stacks, one list and a cursor, a tree — is not part of this contract.

### `do(command) -> None`
Execute and record. **The only way work enters the history.**

- **Caller must** supply a command whose `undo` is an exact inverse of its `execute`. Nothing here
  verifies that, and a command that lies corrupts the document silently.
- **Guarantees** that on success the redo branch is **discarded**. Undo three edits, type one new
  character, and those three are gone forever — history has branched and a linear model cannot
  represent both sides. This is a rule, not an implementation detail, and a caller must not expect
  redo to survive new work.
- **Guarantees** the command may be **folded into the previous entry** rather than becoming its own.
  Whether that happens depends on both the command (can these combine — a question about offsets
  and types) and the installed policy (should they — a question about pauses and word boundaries).
  So `do` does **not** promise that `undo_depth` increases by one.
- **Guarantees** that if the command raises, the history is untouched: no entry, no redo clear.
- **Raises** `CommandFailedError`, wrapping whatever the command threw.
- Inside an open transaction, the edit lands in **the transaction, not the history**. It has
  changed the document but is not yet undoable as its own entry.

### `undo() -> Command` / `redo() -> Command`
Strict LIFO. Returns the command that moved.

- **Guarantees** the coalescing run is **broken** by every undo and redo. Text typed immediately
  after an undo must not fold into the entry that was just restored, or the next undo silently
  removes both — the bug that only shows up when a user types fast right after undoing.
- **Guarantees** a macro entry undoes its children in **reverse** order. Forward order is wrong the
  moment two children touch overlapping ranges, which is precisely what a replace-all does.
- **Raises** `NothingToUndoError` / `NothingToRedoError` at either end — distinct from each other so
  a caller can tell which end it hit. `TransactionError` if a transaction is open: undo and redo are
  meaningless mid-transaction, and refusing is better than guessing.
- **Guarantees nothing about reaching the original document.** If history has been trimmed,
  undoing everything lands you at whatever state existed when the oldest surviving entry was made,
  not at the start.

### `begin(label)` / `commit()` / `abort()` / `transaction(label)`
Grouping, with the context-manager form committing on a clean exit and aborting on any exception.

- **Guarantees** a committed transaction is **exactly one** undo entry, however many edits it
  contains.
- **Guarantees** an aborted transaction leaves **no history entry at all** — not an entry that is
  immediately undone. The user pressed something, it failed, and the correct state of the world
  includes the Edit menu.
- **Guarantees** nesting works: an inner transaction becomes a child of the outer rather than a
  second entry.
- **Guarantees** an empty transaction commits to nothing, returning `None`.
- **Raises** `TransactionError` on a `commit` or `abort` with no matching `begin`.
- **Warning about scope:** the open transaction is **global to the manager**, not per caller. Any
  edit issued by any thread while a transaction is open joins that transaction. A background
  formatter running during a user's replace-all will be swallowed by it.

### `undo_all() -> int`
Unwinds everything still in history and returns the count. Subject to the trimming caveat above.

### History budget and trimming
- **Guarantees** the manager never refuses an edit because history is full. It trims from the
  **oldest** end instead — refusing new work in an editor is absurd.
- **Guarantees** every dropped entry is announced to listeners. A trimmed command is an action the
  user can never take back, and a system that loses it silently is worse than one that says so.
- The byte ceiling is enforced against an **estimate**. Being off by a constant factor changes when
  trimming happens, not whether it is correct.

### Read-only views
`document`, `can_undo`, `can_redo`, `undo_depth`, `redo_depth`, `bytes_held`, `dropped_count`,
`peek_undo()`, `peek_redo()`, `labels()`. Snapshots. `peek_undo()` returns the command itself —
read its label, do not execute it.

### The one thing that invalidates everything
Commands hold **positions**, not references to text. Any mutation of the document that bypasses
this manager leaves every offset on both stacks pointing at the wrong place, and undo will
cheerfully corrupt the document. `TextDocument.revision` exists as the hook for detecting that;
this version does not enforce it. **Caller must** route every edit through `do`.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — push a copy of the document

Before every edit, append the current text to a list; undo pops the previous snapshot back in. Six
lines, obviously correct, and no edit type can get its inverse wrong.

**What breaks.** A 4 MB file and a minute of typing is hundreds of 4 MB snapshots. And a snapshot
has no identity, so the Edit menu can only say "Undo", never "Undo Typing", and nothing can decide
that eleven keystrokes were really one action.

### V2 — commands with an inverse, two stacks

Each edit becomes an object with `execute` and `undo`, storing exactly what its inverse needs:
`DeleteText` keeps the removed string, `ReplaceRange` keeps what it overwrote.

**What breaks.** Undo three edits, then type one character. The redo stack still holds an insert at
offset 40 for a document that is now twelve characters long; redo applies it and corrupts the file.
History has branched and two stacks cannot hold both sides.

### V3 — clear redo on new work, coalesce typing

`_record` discards the redo branch first, then asks two separate questions: *can* these combine
(`merge_with`, about offsets and types) and *should* they (`MergePolicy`, about pauses, word
boundaries and run length).

**What breaks.** Type `hello`, undo it, type `x`. The restored entry is still on top and the
elapsed gap is small, so `x` folds into it — and the next undo silently removes both. Coalescing is
a property of an uninterrupted run, and undo interrupts the run.

### V4 — break the run, group, and bound the history

Shipped: `undo` and `redo` set `_last_at` to `-inf` so nothing merges across them; `MacroCommand`
and `_Transaction` make replace-all one entry that undoes its children in reverse and rolls back on
partial failure; `HistoryBudget` trims the oldest end and announces every drop.

**What it costs.** Commands hold offsets, not references, so any edit bypassing `do` leaves every
position on both stacks wrong — `TextDocument.revision` is the hook for detecting that, not an
enforcement. The open transaction is global to the manager. Selective undo would need a command
tree instead of two stacks; name that, do not build it unprompted.

## Design patterns

**Command** is the foundation. Each edit is an object holding its arguments plus whatever prior
state its inverse needs — `DeleteText` keeps the removed string, `ReplaceRange` keeps the
overwritten text, `SetStyle` keeps both the old value and whether the key existed at all. That last
distinction matters: undoing the first `SetStyle` on a key has to *remove* the key rather than set
it to `None`, and the only way to know is to have recorded it. Because commands are objects rather
than closures, they can be inspected, labelled for the menu, sized for the budget and merged.

**Composite** is `MacroCommand`, which is itself a `Command`. That single fact is why the manager
needs no concept of nesting: a macro can contain a macro, `undo` recurses, and a nested transaction
is just the inner macro being appended to the outer instead of to the stack. Its `undo` walks
children in reverse, which is not a stylistic choice — forward order is wrong the moment two
children touch overlapping ranges, which is exactly what a replace-all does.

**Strategy** is `MergePolicy`, and the split between it and `Command.merge_with` is the part worth
defending in an interview. `merge_with` answers whether two edits *can* be combined — a structural
question about offsets and types that only the command knows. The policy answers whether they
*should* be — a UX question about timing and word boundaries that varies per application. Keeping
them apart means a batch runner can install `AlwaysMergeSameTypePolicy` and get whole-script undo
without any command changing, which the demo shows: the same five keystrokes produce five entries
under one policy and one under another.

**Observer** is `HistoryListener`, with `MenuState` mirroring the Edit menu and `TrimAudit`
recording drops. The trim callback exists because a dropped command is an action the user can never
take back, and a system that silently loses that is worse than one that says so.

**Memento, in its cheap form.** Each command is a partial snapshot: only the bytes needed to
reverse that one edit, rather than a copy of the document. That is the difference between history
costing `O(edits × document)` and `O(total edited text)`, and it is the whole reason to use Command
instead of snapshotting.

## Key decisions and trade-offs

I chose two stacks over one list plus a cursor. They are informationally identical — undo pops from
one and pushes to the other — but the two-stack form makes rule 2 a single `self._redo.clear()` in
one place, and it makes "is redo available" a truth test rather than an index comparison. The
cursor form is better if you ever want to show the future branch greyed out in a history panel, and
that is the condition under which I would switch.

I chose to break the typing run on whitespace, not just on time. Time alone produces one enormous
entry for a fast typist, which is the failure mode users describe as "undo deleted my whole
paragraph." Breaking after each word gives undo the granularity people actually have a mental model
for. The cost is that the rule is arbitrary and locale-specific — it is wrong for languages without
spaces, which is exactly why it lives in a swappable policy rather than in `InsertText`.

I chose to make an aborted transaction leave *no* history entry at all, rather than pushing a macro
that is immediately undone. The user pressed something, it failed, and the correct state of the
world is that nothing happened — including in the Edit menu. This is why `do` routes into the open
macro instead of the stack while a transaction is live: until commit, the edits exist in the
document but not in the history, so `abort` can erase them completely.

I chose to trim from the oldest end rather than refuse new edits when the budget is hit. The
alternative — stop accepting work when history is full — is absurd in an editor. The consequence is
honest and worth stating out loud: the trimmed prefix is permanently unreachable, so undoing
everything in a trimmed history does *not* return the document to its original state. The demo
asserts exactly that rather than hiding it, and `TrimAudit` exists so a UI could tell the user.

I chose to reset the coalescing clock after every undo and redo. Without it, text typed immediately
after an undo folds into the entry that was just restored, and the next undo removes both — a
genuinely confusing bug that only appears when the user types fast after undoing. It is one line
(`self._last_at = float("-inf")`) and it is the kind of detail that separates an implementation
that works from one that feels right.

I chose to have `MacroCommand.execute` roll back its own partial application rather than leaving
recovery to the manager. The macro is the transaction boundary, so it owns atomicity; putting the
rollback in `UndoManager` would mean every future composite command had to re-implement it.

## Concurrency and failure modes

The shared mutable state is the two stacks, the byte counter, the open-transaction list and the
last-edit timestamp. All public methods take one `RLock`, re-entrant because `commit` calls
`_record`, which can call `_trim`, which notifies listeners.

The honest assessment is that this is a single-writer structure: an editor has one user, and the
lock exists for the plausible second thread — an autosave reading `undo_depth`, a background linter
issuing a formatting command — rather than for genuine contention. What the lock does *not* solve
is the deeper problem: if a background thread applies a command while the user is mid-transaction,
that command silently joins the user's transaction, because `do` routes into whatever macro is
open. A real editor scopes transactions per originator; here the open-macro stack is global, and
that is a documented limitation rather than a bug the lock could fix.

Failure modes that remain. A command whose `undo` is not an exact inverse corrupts the document
silently, and nothing here verifies it — the strongest available check is a debug mode that
snapshots before `execute` and compares after `undo`, which is expensive but catches every such bug
immediately. Commands hold direct references to the document implicitly through their offsets, so
any mutation that bypasses the manager invalidates every offset on the stack; the `revision`
counter on `TextDocument` exists as the hook for detecting that, though this version does not
enforce it. And `footprint` is an estimate that ignores Python object overhead, so the byte ceiling
is accurate to a constant factor, not to the byte.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The user presses Ctrl-Z three times and then types a character. Those three
> undone edits must become permanently unreachable — history has branched and two stacks cannot
> hold both branches — and the character they just typed must **not** coalesce into the entry that
> the last undo restored, or the next Ctrl-Z removes two edits at once. Both halves pass a
> happy-path demo; only a demo that undoes and then types immediately catches the second.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Undo and redo work in LIFO order and hit distinct errors at either end.
- Edits are reversible command objects storing only their delta, not document snapshots.

### Senior — expected
- New work clears redo, in exactly one place, and the clock that drives coalescing is reset by
  undo and redo so a post-undo keystroke starts a fresh run.
- Coalescing breaks on a pause **and** on a word boundary and a newline — time alone gives a fast
  typist one enormous entry, which is the "undo deleted my paragraph" complaint.
- Grouping is a composite command that is itself a command, so nesting needs no special case and a
  transaction is one undo entry whatever it contains.
- History is bounded on both entry count and retained bytes, trimming from the oldest end rather
  than refusing edits.

### Staff — differentiators
- Splits "can these two merge" (the command's structural question) from "should they" (the
  policy's UX question), and can say why a batch runner wants a different answer to the second
  without changing any command.
- States out loud that a trimmed prefix makes undo-everything **not** return to the original
  document, and surfaces that to the user instead of hiding it.
- Names the invalidation risk: every command holds offsets, so any mutation bypassing the manager
  poisons the whole stack, and a revision counter is the cheapest detector.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Snapshotting the whole document per edit. It is the first thing everyone reaches for, it is
`O(document)` memory per keystroke, and it makes coalescing meaningless because there is nothing to
merge. The interviewer is waiting for the candidate to reject it.

Forgetting that a new action clears the redo stack. This one is nearly universal, and the resulting
bug is spectacular: redo after divergent work replays a command against a document that no longer
has the state it assumed, so it either raises or silently corrupts the text.

Coalescing on time alone. It passes the demo and fails the user, because a fast typist ends up with
one undo entry for a paragraph. The word boundary is the missing rule.

Undoing a macro's children in forward order. It works for independent edits and breaks the instant
two children overlap — which a replace-all guarantees, since undoing the first replacement shifts
every later offset.

Letting a partially applied macro survive a failure. If the fourth of six edits raises and the
first three stay applied, the document is in a state the user never asked for and no single undo
can fix.

Storing only the arguments of a delete, not its content. `DeleteText(5, 3)` cannot be undone: the
three characters are gone and the document cannot regenerate them. Every destructive command must
capture what it destroyed *during* execute, not in the constructor.

Not resetting the merge window after an undo. Rare, subtle, and immediately obvious to a user who
types quickly.

## Follow-up questions

1. **How would you implement selective undo — reverting one old command without touching the ones
   after it?** You cannot, in general, with a linear stack: later commands may depend on the one
   being reverted. The workable approaches are to compute an inverse command and *apply it as new
   work* (which keeps history linear and is what most editors do), or to move to a command tree with
   operational transforms, which is the collaborative-editing problem.

2. **How does this change for a collaborative editor?** Undo becomes per-user: each client undoes
   its own last operation, transformed against everyone else's operations since. That requires
   commands to be transformable against each other, a property nothing here has, and it is the point
   at which Command-with-undo stops being sufficient.

3. **How do you restore the cursor and selection?** Add them to each command as
   `(before, after)` positions and restore in `undo`/`execute`. It is a data change, not a design
   change, which is a good sign — and it is why editors that got this wrong originally could retrofit
   it.

4. **How would you persist history across sessions?** Commands must become serialisable, which
   rules out closures and means `MergePolicy` decisions have to be reproducible from data. The
   deeper issue is that a persisted command references offsets in a document that may have been
   edited by another program, so persistence needs a document fingerprint and a refusal to load
   history that does not match.

5. **What if a command is expensive to undo but cheap to redo, or vice versa?** The budget should
   weigh commands by more than bytes. `footprint` is already the seam; add a `cost` and let the trim
   policy — which would then become a strategy of its own — drop the expensive ones first.

6. **How do you test that undo is really an inverse?** Property-based testing: generate a random
   sequence of commands, apply them, undo all, and assert the document equals its initial state;
   then redo all and assert it equals the post-application state. The demo does the small version of
   this with `undo_all`.

7. **Why is coalescing split between the command and the policy?** Because possibility and
   desirability are different questions with different owners. `InsertText.merge_with` knows that
   two inserts must be offset-contiguous — a structural fact. `TypingMergePolicy` knows that a
   700ms pause means the user finished a thought — a product decision that differs between a code
   editor and a chat box.

8. **What happens when the user undoes into a trimmed region?** Nothing: the stack is empty and
   `NothingToUndoError` is raised. The important part is that the UI should have been told, which is
   what `on_trimmed` is for — a greyed-out Undo with no explanation is a bug report.

## Complexity

`do` is `O(1)` amortised: one execute, one optional merge (which copies the merged text, so `O(n)`
in the merged run length, bounded by the policy's `max_run`), one push, and a trim that pops from
the front. The front-pop makes `_trim` `O(k)` per dropped entry because the undo stack is a list;
with a bounded budget and one drop per push that is `O(1)` amortised, and a `deque` would make it
`O(1)` outright — worth doing if the budget were large. `undo` and `redo` are `O(1)` plus the cost
of the command's own inverse, which for a macro is `O(children)`. `MacroCommand.footprint` walks its
children on every call and would be worth caching if macros grew large. Space is `O(total retained
delta bytes)`, hard-bounded by `HistoryBudget.max_bytes` — which is the entire reason that class
exists, and the property a snapshot-based design cannot offer.

## Run it

```bash
python3 problems/undo-redo-manager/solution.py
```

The demo types eleven characters and shows them collapse into two undo entries, proves a pause
breaks the run, undoes and then types new text to watch the redo stack disappear, rewrites three
occurrences with a replace-all and takes all three back with one undo, aborts a transaction and
confirms it left no trace, fails a macro halfway and confirms the document is untouched, then fills
a five-entry budget with twelve edits and shows exactly what a bounded history costs.
