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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
