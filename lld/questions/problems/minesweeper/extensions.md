# Extensions — Minesweeper

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **The board owns its
counters** — `revealed_safe`, `_flags` and therefore `mines_remaining` and `all_safe_revealed`
are only correct if every mutation goes through `reveal` and `toggle_flag`. And **mines do not
exist until the first click** — `Board.arm` is where placement happens, which means anything
that wants to know about a mine has to arm the board first, and anything that wants to *choose*
mines gets exactly one shot at it.

## Extension 1 — Any board size, and replaying the board a player reported *(SDE-1)*

**Ask.** `Difficulty` has three entries. Support arbitrary sizes ("7x9 at 15% density") without
touching the enum, and make a random game reproducible: a player reports a board, you replay it
cell for cell.

**Requirements.**
1. A `LayoutSpec` value object validated up front — impossible sizes fail before a `Board` exists,
   with the core's own error types.
2. `from_density` and `from_difficulty`, so the classic sizes stay defined in one place.
3. A `RecordingPlacer` that captures whatever layout its inner placer produced and hands it back
   as a `FixedMinePlacer`. Zero core edits.

**Contract delta.** None. `LayoutSpec` only calls the public `Board(rows, cols, mine_count, placer)`
constructor, and `RecordingPlacer` satisfies the existing `MinePlacer.place` signature, so it drops
anywhere a placer drops.

**Why this tier.** This is the `MinePlacer` seam working exactly as advertised, and the whole
exercise is one ordering decision. `RecordingPlacer` can wrap the raw placer or wrap
`FirstClickSafePlacer`, and only one of those is right: `FirstClickSafePlacer` *relocates* mines
out of the safe zone, so a recorder sitting underneath captures a layout that never hit the grid.
Wrap the decorated placer and the replay is exact; wrap the inner one and you get a board that is
almost the reported one, which is worse than not replaying at all. The demo asserts the recorded
layout has no mine in the first click's neighbourhood — the tell that the recorder is on the
outside.

Solution: [`extension_1_layout_catalog.py`](extension_1_layout_catalog.py)

## Extension 2 — A safety net: the first N booms become flags *(Senior)*

**Ask.** Give the player lives. Clicking a mine while lives remain spends a life and flags that
mine instead of ending the game. At zero lives the classic rules return, unchanged.

**Requirements.**
1. Lives, spent lives, and the list of averted positions are new state; the board's counters must
   stay correct alongside it.
2. Chording is covered too — a chord fired over a misplaced flag is the most common way to hit a
   mine.
3. Winning still means opening every safe cell. Lives change the price of a mistake, not the
   definition of a win.
4. No core edits: compose a `Game`, call only public methods.

**Contract delta.** New guarantee for clients that opt in: while `lives_remaining > 0`, `reveal`
never transitions the game to LOST — it returns an empty list and appends to `averted`. Every
existing error still surfaces unchanged, and clients holding a plain `Game` see no difference.

**Why this tier.** The new state is trivial; keeping it consistent with state the core already
owns is the work, and there are four separate collisions.

*Flags.* An averted mine must be flagged through `Game.flag`, never by assigning `cell.state` —
assigning would leave `Board._flags` stale and quietly corrupt `mines_remaining`. Going through
the board also means the rescued cell is now genuinely flagged, so the very next click on it
raises `CellNotRevealableError` from the core, for free.

*Arming.* You cannot peek at `cell.is_mine` before `Board.arm` has run, so an intercepted *first*
click has to arm the board itself — and then the game is still READY, because nothing was opened.
That is the right answer rather than a workaround: the timer should start when the player first
opens a cell, and a rescued click opened nothing.

*Winning.* Auto-flagging never touches `revealed_safe`, so `all_safe_revealed` is untouched and a
rescued game is won exactly like any other. The demo makes the consequence concrete: a cascade
finishes the board while a third mine sits unflagged, and the corner counter still reads 1 at the
moment of victory. Minesweeper never required flags to win, and the net does not change that.

*Losing.* One inherited wart, stated rather than hidden: `Game._finish` reveals every mine on a
loss, including the ones the net flagged, so `flags_placed` is stale once the game is LOST. That
counter was only ever meaningful while the game was live.

Solution: [`extension_2_safety_net.py`](extension_2_safety_net.py)

## Extension 3 — Is this board fair? *(Staff)*

**Ask.** Build a solver that proves cells rather than guessing them, then use it to generate boards
that can be won by proof alone — and say what that costs.

**Requirements.**
1. `deduce(board)` sees only what a player sees, and returns the cells that are mines in *every*
   consistent completion, the cells safe in every completion, and whether the position is decidable.
2. The global mine counter must participate, not just the numbers.
3. `autoplay` finishes a board using nothing but proven moves, and reports where a guess would have
   been forced.
4. `NoGuessPlacer` produces layouts a player can always reason out, with the mine count and the
   first-click safe zone intact.

**Contract delta.** `NoGuessPlacer` satisfies `MinePlacer.place` with no core change, but it changes
what `place` *costs* and what it can *promise*. `place` was O(cells); it now runs a fully solved
simulation per candidate layout (the demo's 16x16/40 board samples 318 of them). `place` was total —
fit the mines or raise `TooManyMinesError` — and fairness is not achievable at every size and
density, so the placer takes a bounded `attempts` budget and either raises `UnfairBoardError`
(`strict=True`) or degrades to an ordinary layout (`strict=False`). The caller picks; there is no
third option that is both honest and terminating.

**The tension.** `MinePlacer.place(rows, cols, count, safe)` deliberately tells the placer *which
cells must be clear* and not *which cell was clicked* — the right abstraction while placement is a
question about the grid. Fairness is not a question about the grid. Whether a layout forces a guess
depends on the cascade the first click produces, and therefore on the click itself. The one placer
that needs the click is the one the interface was designed not to tell.

Three answers exist. **Widen the seam** to `place(..., first_click)`: cleanest to read, and wrong —
it changes the contract for every existing placer to serve one of them, `FixedMinePlacer` still
would not care, and it leaks a Game-level concept into a grid-level interface. **Move fairness into
`Board.arm`**, which does know the click: that demotes fairness from a pluggable policy to a
property of the board, and puts a rejection-sampling loop inside the class that owns the invariants
— the worst possible home for it. **Keep the seam and invert the safe set**: the click is the unique
`p` with `{p} | neighbours(p) == safe`. Chosen. Where the inversion is ambiguous — 2x2 and other
degenerate grids, where two cells share a neighbourhood — the placer verifies fairness from *all*
candidate clicks, so the guarantee holds rather than being quietly weakened on exactly the boards
nobody tests.

The solver itself is where "provable" has to be earned. Per-open-number constraints (`hidden
neighbours sum to number − flags`) split into independent components by shared cells, each
enumerated exhaustively; a cell is forced when it is a mine in every solution or safe in every
solution. Local reasoning alone is not enough, and section 3 of the demo is the proof: a ring of
eight mines encloses `(2,2)`, no open number ever touches the centre, and only "every mine is
accounted for" decides it. So component totals are reconciled against `mine_count − flags_placed`
via a DP over per-component mine totals, which also settles the cells outside every constraint.
Soundness is preserved when the search is truncated by falling back to per-component reasoning and
setting `complete=False` — a truncated search may miss a deduction, but it must never claim one,
and `guess_required` is only ever asserted about a position that was searched exhaustively.

The honest cost of the resolution: `place` is now expensive and fallible, and a guess-free board is
a different game. 19 of 20 ordinary random 9x9/20 layouts force a guess somewhere; removing that is
not a bug fix, it is a product decision, and it means a loss is now always the player's error.
`NoGuessPlacer` makes that decision explicit at construction instead of the engine imposing it.

Solution: [`extension_3_no_guess.py`](extension_3_no_guess.py)
