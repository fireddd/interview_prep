# Extensions — Text Editor

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two rules hold throughout. Nothing copies code out of `solution.py` — every extension imports it
and composes. And undo stays **exact**: a command that cannot restore the document byte for byte,
caret included, is a bug, not a trade-off. Tier 3 is where that promise starts to cost something.

## Extension 1 — Whole-word search and case transforms *(SDE-1)*

**Ask.** Two things the find bar and the edit menu are missing. Searching for `cat` should not
match inside `concatenate`. Selecting text and choosing Upper Case should change it, as one
undoable action.

**Requirements.**
1. Whole-word matching is a `SearchStrategy`, so `find_next` *and* `replace_all` both get it
   without either one being told.
2. It composes with `CaseInsensitiveSearch` rather than duplicating it — "whole word" and
   "ignore case" are two independent toggles in the find bar, not four strategy classes.
3. The case transform is one entry on the undo stack, and upper / lower / title differ only by
   which `str` method they pass.
4. Neither change costs the core file a line.

**Contract delta.** None. `WholeWordSearch` goes in the existing `search` slot; `TransformRange`
is an `EditCommand` pushed onto the existing `UndoStack`, built internally out of the existing
`DeleteRange` + `InsertText` inside a `MacroCommand`. A caller that never imports the module sees
no difference at all.

**Why this tier.** Both seams were already cut. The work is recognising that `WholeWordSearch`
should *wrap* a strategy rather than subclass one, and that a case transform is a delete plus an
insert rather than a new kind of buffer mutation — reuse in the shape the design already suggests,
with no new state and no new invariants.

Solution: [`extension_1_whole_word_and_case.py`](extension_1_whole_word_and_case.py)

## Extension 2 — Typing a word is one Ctrl-Z *(Senior)*

**Ask.** The core pushes one `InsertText` per call, so typing `hello` takes five undos to remove.
Group a burst of keystrokes into a single undo entry, and break the group where a user would
expect it to break.

**Requirements.**
1. A run of typing is one entry; a word boundary, an idle pause, a caret jump, a non-typing edit
   and Enter each end the run.
2. A paste is not typing. Multi-character inserts — including `replace_all` and the
   replace-selection macro — are never merged.
3. Time is injected. The default clock is `time.monotonic`, the tests pass a fake one, and there
   are no sleeps.
4. A long paragraph still ends up in bounded steps, so one Ctrl-Z never eats a page.

**Contract delta.** `depths` stops counting keystrokes — N characters may be one entry, labelled
`"typing"`. More importantly, **the top of the undo stack becomes mutable while a run is open**:
each keystroke grows a command that is already on the stack. Anything that reads or replays
commands must seal the run first, which `undo`, `redo` and every non-typing `apply` do for you;
`break_run()` is public for the UI to call on an explicit caret move, and `open_run_text` lets a
caller see whether a run is live.

**Why this tier.** The grouping rules are the easy half. The hard half is the invariant that a
mutable top-of-stack creates: **a command already on the redo stack must never be mutated.** Undo
pops the open run and pushes it to redo — if the next keystroke then extended that same object,
redo would replay a command that has grown since it was recorded, and the document would silently
diverge from history. That is why `undo` and `redo` seal the run before touching the inner stack,
and why an open run and a non-empty redo stack can never coexist. `main` asserts exactly that.

The other half of the tier is where the change goes. `CoalescingHistory` satisfies the same
duck-typed interface `Editor` already expects of `UndoStack` — `apply` / `undo` / `redo` /
`depths` — so installing it is one assignment and the core is untouched, and `backspace`,
`type_text` and `replace_all` all route through it without knowing.

Solution: [`extension_2_undo_coalescing.py`](extension_2_undo_coalescing.py)

## Extension 3 — Undo with a published memory bound *(Staff)*

**Ask.** Open a 200 MB log file. `replace_all("ERROR", "WARN")` builds a `MacroCommand` holding
two commands per hit, each retaining the text it removed. `UndoStack(limit=500)` counts commands,
not bytes, so 500 of those is not a bound on anything — it is however much of the document the
user happened to touch. Give history a memory budget that actually holds.

**Requirements.**
1. Every command declares what it retains; the stack evicts by bytes, oldest first.
2. Replace-all must be delta-encoded: cost proportional to the number of hits and **independent
   of document size**, one retained object instead of 2N.
3. `replace_all("a", "aa")` must still terminate, and undo must still be byte-exact — proved on
   seeded random documents, not asserted by hand.
4. Say what happens when the budget binds. Not "it works until it doesn't".

**The tension.** The core promises two things in the same breath: *every mutation is undoable*,
and *undo must be exact, not approximate*. Under a fixed memory budget those cannot both hold for
arbitrarily large edits. One of three things has to give — exactness (keep a lossy summary and
restore something close), totality (some edits stop being reversible), or the bound itself (page
history to disk, which is a different problem with I/O in it).

Note what is *not* the tension. Delta-versus-snapshot is already settled: the piece table never
copies the document and `DeleteRange` already keeps only the span it removed. The core is
delta-based and always was. What it has no notion of is *how much* those deltas add up to, and
adding that notion is what forces a client-visible change.

**The resolution.** Keep exactness, give up **silent** totality, and make the loss legible.

* Undo stays byte-exact for everything inside the window; nothing is ever approximated.
* The window is a number the client can read (`budget_bytes`, `bytes_used`) and so is the amount
  discarded (`forgotten`). A bound nobody can query is not a contract, it is a surprise.
* `undo()` stops answering `None` to two different questions. It returns an `UndoResult` whose
  status separates `DONE` / `EMPTY` ("you are at the start of the document") from `FORGOTTEN`
  ("there was more and we discarded it"). An editor that cannot tell those apart cannot grey out
  its Undo button honestly, and will tell the user their document is pristine when it is not.
* A single command costing more than the entire budget is **refused before it lands**
  (`EditTooLargeError`, document untouched), rather than applied un-undoably. An edit you cannot
  undo should not be offered silently. The client can still force it, which applies the edit,
  clears history, and records the horizon so the refusal is a decision rather than an accident.

`CompactReplaceAll` is what keeps this from biting in practice: every removed span is by
construction exactly `needle`, so retaining it per hit is retaining the same string thousands of
times. Keeping the pre-edit offsets instead drops a 3000-hit replace from 309,048 bytes over 6001
objects to 24,055 bytes over one — and applying right-to-left in both directions means there is no
running-shift arithmetic anywhere, which is also why `("a", "aa")` cannot loop: offsets are fixed
before the first edit and no region is ever rescanned.

**Contract delta (breaking, deliberately).** `undo()` / `redo()` return `UndoResult` instead of
`str | None` — `result.label` replaces the old return value and `if result:` replaces `is not
None`; every caller must migrate. `apply()` can now raise, so mutation is fallible. Undo depth is
no longer a fixed count but a function of what you edited. Reads are explicitly *not* fixed:
`PieceTable.text()` still materialises the whole document, so searching a huge file still costs a
transient copy. This extension bounds what history **retains** — the part that grows without limit
across a session. A chunked reader is the next problem, and saying so is part of the answer.

Solution: [`extension_3_bounded_history.py`](extension_3_bounded_history.py)
