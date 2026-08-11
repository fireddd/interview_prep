# Minesweeper

> Design the Minesweeper board: where mines go, how one click cascades through an empty region,
> what flagging means, and how the game knows you have won without rescanning the grid.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/minesweeper)

## Problem

A rectangular grid hides a fixed number of mines. Clicking a cell either kills you or reveals the
number of mines touching it; if that number is zero, the region of empty cells around it opens too,
all the way to its numbered border. You may flag cells you believe are mines. You win when every
cell that is not a mine has been revealed - note that flagging is irrelevant to winning, which is a
detail candidates routinely get wrong.

Two things make this a real design problem rather than a grid exercise. The first is the cascade:
one click can open four hundred cells on an expert board, and the obvious recursive implementation
is both slower than it needs to be and an unbounded stack. The interesting part is the stopping
rule - the flood spreads through zero cells but *includes* the numbered cells at the boundary and
stops there - which is easy to state and easy to get subtly wrong in either direction.

The second is mine placement, which is where every modern implementation differs from the 1990
original. If mines are laid before the first click, one in five games ends on move one, which is a
terrible experience. Real Minesweeper defers placement until the first click and guarantees that the
click opens a region rather than a single number. That requirement - "place N mines, but not in
these nine cells" - is the seam that turns placement into a strategy, and first-click safety into a
decorator that wraps any placement policy rather than an `if` buried inside the board.

## Requirements

### Functional

1. Support a grid of arbitrary size with a configurable mine count, plus the three standard
   difficulties.
2. Defer mine placement until the first reveal, and guarantee that first click is safe and opens a
   region.
3. Compute each safe cell's adjacent-mine count once, at arming time.
4. Reveal a cell: hitting a mine loses immediately; a zero cell cascades through the empty region
   and stops at the numbered border.
5. Toggle a flag on a hidden cell; a flagged cell cannot be revealed, and the mine counter reflects
   flags placed whether or not they are correct.
6. Chord: clicking an open number whose adjacent flags equal its value opens the remaining hidden
   neighbours.
7. Win when every non-mine cell is revealed, regardless of flags; lose on the first mine, revealing
   all mines.
8. Refuse any action after the game ends, with a specific error.
9. Track elapsed time from the first click through an injectable clock.

### Non-functional

Reveal must be iterative, not recursive - an expert board cascades through hundreds of cells and
stack depth is not a thing to leave to chance. Win detection must be O(1) per reveal: the board
keeps a running count of revealed safe cells rather than scanning the grid after every click.
Everything is deterministic given a seeded RNG and an injected clock, so the demo can assert exact
outcomes. Single-threaded and confined to one owner; a board is not shared.

### Out of scope

Rendering beyond an ASCII dump, input handling, undo, hint or auto-solve, and the no-guess board
generator that guarantees a board is solvable by logic alone. Question-mark cells are omitted
because they add a third flag state and no design interest.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Position` | Frozen row/column value object, hashable so it can key the safe-zone set |
| `CellState` | Enum: hidden, revealed, flagged - the states a single cell moves between |
| `GameStatus` | Enum: ready, in progress, won, lost |
| `Difficulty` | Enum carrying the three standard grid-and-mine presets |
| `Cell` | Mutable cell: its position, whether it is a mine, its adjacent count, its state |
| `MinePlacer` | Abstract placement policy, told the grid size, the count, and the forbidden safe zone |
| `RandomMinePlacer` | Uniform sample from the eligible cells using an injected `random.Random` |
| `FixedMinePlacer` | Exact layout, for regression tests and daily puzzles |
| `FirstClickSafePlacer` | Decorator that relocates any mine that landed in the safe zone |
| `Board` | Owns the grid, arms it on first click, runs the flood fill, tracks flags and revealed-safe counts |
| `Game` | Lifecycle, timer, chord convenience, and the guard that refuses actions after the end |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Game.new(difficulty, placer, clock=time.monotonic) -> Game`
Builds a board at one of the three standard presets. **Raises** `TooManyMinesError` when the count
cannot fit — which includes the case that is easy to miss: enough mines for the grid, but not once
the nine-cell first-click safe zone is excluded. A 3x3 board with eight mines is unarmable even
though eight is less than nine.

### `Game.reveal(position) -> list[Cell]`
The only method that opens cells, and the reason every other path routes through it.
- **Caller must** target a cell that is currently hidden — not already open, not flagged.
- **Guarantees** the first call arms the board: mines are laid *after* this click, never before, and
  the clicked cell and all eight of its neighbours are guaranteed mine-free, so the first click
  always opens a region rather than a single number.
- **Guarantees** the cascade rule exactly: the flood spreads *through* zero-adjacency cells,
  **includes** the numbered cells at the boundary, and stops there. Every returned cell is now
  `REVEALED`, each appears once, and none of them is a mine.
- **Guarantees** the cascade does not cross a flag. A flagged cell inside an empty region halts the
  fill at that point and leaves the far side hidden — correct, and surprising if you assumed flags
  were cosmetic.
- **Guarantees** win detection happens on this call and is O(1), not a grid scan. On a mine, the
  status becomes `LOST` and **every** mine is revealed before the call returns.
- **Raises** `OutOfBoundsError`, `CellNotRevealableError` (already open, or flagged), `GameOverError`
  once the game is decided. The board is unchanged in all three cases.

### `Game.flag(position) -> CellState`
Toggles, and returns the resulting state — call it twice and you are back where you started.
- **Guarantees** flags are **irrelevant to winning**. You win by revealing every non-mine cell, with
  zero flags placed if you like. Flags only block reveals and drive the counter.
- **Raises** `CellNotRevealableError` on an already-open cell; `GameOverError` after the game ends.

### `Game.chord(position) -> list[Cell]`
- **Caller must** target an **open, numbered** cell — not a blank, not a hidden one.
- **Guarantees** it opens nothing unless the adjacent flag count already equals the number; when it
  does not match it returns an empty list rather than raising, because a mismatched chord is a normal
  player action. **It is not safe:** if those flags are wrong, this opens a mine and loses the game.
- **Not atomic.** It is a loop of `reveal` calls and stops at the first one that ends the game, so a
  losing chord returns the cells opened up to that point, not all of them.
- **Raises** `CellNotRevealableError` when the target is not an open number.

### Read-only views
`board.mines_remaining` is **mines minus flags placed**, however wrong those flags are — it can go
negative, and it is not "mines left to find". `board.revealed_safe`, `board.safe_cells`,
`board.flags_placed`, `board.all_safe_revealed`, `board[position]`, `board.neighbours(position)`,
`board.render(reveal_all=False)`, `game.status`, `game.is_over` and `game.elapsed` (which freezes
when the game ends, and reads 0.0 before the first click).
- **Snapshot vs live:** `board[position]` returns the **live, mutable** `Cell`. Writing
  `cell.state = REVEALED` directly bypasses the revealed-safe counter and silently stops the win
  condition from ever firing.

## Design evolution

### V1 — scatter the mines, recurse on reveal

Build the grid, drop the mines, precompute neighbour counts. `reveal` opens a cell and recurses
into its eight neighbours.

**What breaks.** The cascade opens the mine next to the 1. A numbered cell must be *opened but not
expanded from* — it is the border of the empty region. One way a click detonates a mine you never
touched; the other way every region stays ringed by unopened 1s.

### V2 — an explicit stack that stops at the border

`reveal` pushes the start cell, pops, opens, and pushes neighbours only when `adjacent_mines` is
zero. Iterative, because an expert cascade opens hundreds of cells.

**What breaks.** The first click. With mines already down, 99 of 480 expert cells end the game
before the player has seen a single number — and a survivable first click on a 3 gives them
nothing to reason from.

### V3 — arm the board on the first click

`arm(first_click)` runs once, from the first `reveal`, with the click *and its eight neighbours*
declared safe, so the clicked cell is necessarily a zero and necessarily cascades.
`FirstClickSafePlacer` *relocates* offenders rather than resampling, keeping the count exact.

**What breaks.** Winning. The obvious wrong check is "flags placed equals mine count" — a player
who flags nothing must still win, and one who flags nine wrong cells must not.

### V4 — a running count of revealed safe cells

The fill increments `_revealed_safe` at the one place a cell changes state, so `all_safe_revealed`
is an integer comparison. `GameStatus` splits READY from IN_PROGRESS, which starts the timer on
the first click.

**What it costs.** `_revealed_safe` is derived state held true by exactly one increment site; undo
would have to re-derive it. And the injected clock buys exact timer assertions at the cost of
every caller passing one.

## Design patterns

**Strategy** for mine placement. `MinePlacer` takes the grid dimensions, the count, and the set of
cells it must avoid, and returns positions. `RandomMinePlacer` is the game; `FixedMinePlacer` is how
you turn a bug report into a test, since a reproducible layout is the only way to debug "the
cascade opened the wrong cells on this board".

**Decorator** for first-click safety. `FirstClickSafePlacer` wraps *any* `MinePlacer` and repairs
its output, which means the fairness policy composes with the placement policy instead of being
duplicated inside each one. This is the pattern earning its keep rather than decorating: the
alternative - a `safe_zone` parameter honoured by every placer - puts the same relocation logic in
every implementation and lets a new placer forget it.

**State** as an enum on two levels. `CellState` governs what a cell will accept (you cannot flag an
open cell, you cannot reveal a flagged one) and `GameStatus` governs what the game will accept.
Both are checked in exactly one place each - `Board.toggle_flag`/`Board.reveal` and
`Game._require_live` - so there is no scattered boolean like `is_game_over` to fall out of sync.

**Dependency injection for the clock.** `Game.clock` defaults to `time.monotonic` but the demo
passes a `FakeClock` that advances one second per call, which is why the elapsed-time assertion is
exact and the test suite does not sleep. Monotonic rather than wall clock, because a game timer that
jumps when NTP corrects the system clock is a bug report.

## Key decisions and trade-offs

I chose deferred placement plus relocation over pre-placement or resampling. Pre-placement is
simplest and loses one game in five on the first click. Resampling ("draw again if a mine landed in
the safe zone") is fair but has unbounded worst-case time on dense boards - an expert grid is 20 per
cent mines, so the retry probability is real. Relocation is one pass, preserves the exact mine count,
and its only cost is a slight bias in where relocated mines end up, which no player can perceive. If
mine layout ever had to be cryptographically fair - a wagering context - I would flip to seeded
resampling with a published seed, because "provably uniform" beats "fast".

I chose an iterative stack for the flood fill over recursion. Depth on a 16x30 board can exceed
Python's default recursion limit in a pathological layout, and the iterative version also lets me
mark cells as seen at push time, which prevents the same cell entering the stack eight times. The
trade-off is a few extra lines and a `seen` set; the alternative is a crash that only appears on
large boards.

I chose to track `_revealed_safe` as a counter incremented in the fill rather than scanning for the
win condition. Win detection is then O(1) per reveal instead of O(cells), which matters because a
cascade already touched hundreds of cells and rescanning after each click doubles the work. The
price is an invariant to maintain: any code path that reveals a cell must go through the fill, which
is why `Game.chord` calls `Game.reveal` rather than opening neighbours itself.

I chose to make flags irrelevant to winning, matching the real game. It is tempting to define the
win as "all mines flagged and all safe cells open", and it is wrong - you can win an expert board
with zero flags, and the demo asserts exactly that. This is the requirement candidates most often
invert, and stating it deliberately is worth a sentence in the room.

I chose to let `Board.reveal` raise on an already-open or flagged cell rather than returning an
empty list. A misdirected click in a UI should be swallowed by the UI, but a caller inside the
engine passing a flagged position is a bug, and a silent no-op hides it. `Game.chord` is the one
place that legitimately clicks many cells, and it filters for hidden ones before calling.

## Concurrency and failure modes

There is no shared mutable state here worth locking: a `Board` is owned by one `Game`, which is
owned by one session. Putting a lock on `reveal` would be pattern decoration. The honest answer to
"make it multiplayer" is that the board becomes a single-writer actor - clicks arrive on a queue and
are applied in order - because the flood fill is a multi-cell mutation that must be atomic. Two
threads cascading simultaneously would double-count `_revealed_safe` and could declare a win on a
board that is not finished, and no per-cell lock fixes that; the transaction boundary is the whole
reveal, not the cell.

The failure modes that remain are configuration and invariant ones. `TooManyMinesError` covers both
the static case (more mines than cells) and the interesting dynamic one (enough mines to fit the
grid but not once the nine-cell safe zone is excluded - a 3x3 board with eight mines is unarmable).
The counter invariant is the fragile part: if any future code path sets `state = REVEALED` directly
instead of going through the fill, the win condition silently stops firing. That is the standard
argument for making `Cell.state` private with a board-mediated setter, which I would do the moment a
second module could touch cells. A `FirstClickSafePlacer` wrapping a placer that ignores its count
would also silently change the mine total, which is why `Board.arm` recounts the mines it actually
laid rather than trusting the requested number.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The stopping rule of the zero-adjacency cascade. The flood spreads *through*
> cells with no adjacent mines, *includes* the numbered ring at the boundary, and stops there. Let it
> continue past the numbers and one click opens the whole board; stop before them and you leave a
> hidden halo no real Minesweeper has. Both bugs pass a happy-path demo on a board with few zeros.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Mines are placed, adjacency counts are correct, a click reveals, a mine loses, and every non-mine
  cell revealed wins.
- Cell state is an enum with three values and the game lifecycle is another, rather than a pair of
  `is_revealed` / `is_flagged` booleans that can both be true.

### Senior — expected
- The cascade is iterative with a `seen` set checked **at push time**, not on pop — eight neighbours
  each means the stack grows roughly eightfold before duplicates are discarded.
- Mine placement is deferred to the first click and the nine-cell neighbourhood is excluded, so the
  opening click opens a region; the fairness rule wraps the placement policy instead of being copied
  into each one.
- Win detection is a counter maintained by the fill, O(1) per reveal rather than O(cells), and the
  invariant that every reveal path goes through the fill is stated and held — which is why chording
  calls `reveal` rather than opening neighbours itself.
- Winning depends on revealed cells only. Flags are irrelevant, the counter is mines-minus-flags and
  is allowed to go negative, and adjacency counts are computed once at arming rather than per click.

### Staff — differentiators
- Spots the placement failure that is not "more mines than cells": enough mines to fit the grid but
  not once the safe zone is excluded, and recounts the mines actually laid rather than trusting the
  requested number.
- Says that the transaction boundary for a multiplayer board is the **whole reveal**, not the cell —
  two concurrent cascades would double-count the revealed counter and declare a win on an unfinished
  board, and no per-cell lock fixes that.
- Names the fragile invariant unprompted: a mutable `Cell` handed to callers means any future write
  to `state` outside the fill silently disables the win condition, and proposes a board-mediated
  setter before a second module can touch cells.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Recursive flood fill. It works on a 9x9 and is the first thing an interviewer probes on a 16x30.

Cascading through numbered cells. The flood must reveal the numbered border and stop; letting it
continue opens the entire board from one click, and letting it stop *before* the border leaves a
ring of hidden cells that no real Minesweeper has.

Placing mines in the constructor. Every candidate does it, and it makes first-click safety
impossible without moving mines mid-game, which is a much uglier fix than deferring placement.

Requiring all mines to be flagged to win. Wrong rule, and it also means a player who flags nothing
can never win a board they have completely solved.

Computing adjacent counts on demand inside `reveal`. It is eight lookups per cell per click instead
of once per cell per game, and it makes the cascade measurably slower for no benefit.

Scanning the grid after every click to test the win condition. O(cells) per click when an integer
counter is O(1).

Letting the flood fill enqueue a cell many times because `seen` is only checked on pop. Every cell
has eight neighbours, so the stack grows roughly eightfold before the duplicates are discarded.

Treating the mine counter as "mines remaining", when it is really "mines minus flags" and can go
negative in the real game if the player over-flags.

## Follow-up questions

1. **How would you guarantee a board is solvable without guessing?** Generate a candidate, then run
   a constraint solver over the revealed frontier - each numbered cell is an equation over its
   hidden neighbours - and reject boards where no deterministic move exists at some point. That is a
   generate-and-test loop around the existing `MinePlacer` seam, so no board code changes.
2. **How would you implement a hint button?** Same solver, stopped at the first cell it can prove
   safe. The interesting design question is whether the hint is computed from the player's flags
   (which may be wrong) or from ground truth; the honest version uses only revealed information.
3. **How do you support very large boards, say 10,000 by 10,000?** Stop materialising the grid.
   Generate mines from a hash of `(seed, row, col)` so cell contents are computed on demand, keep
   only revealed and flagged cells in dictionaries, and page the viewport. The cascade then needs a
   bound or it can open an unbounded region.
4. **How would you add undo?** Every reveal returns the list of cells it opened, which is already a
   memento - push `(opened_cells, previous_status)` onto a stack and reverse it. Undo past a loss
   also has to un-reveal the mines that `_finish` exposed.
5. **How would you make this multiplayer, with two players clicking the same board?** Serialise
   clicks through a single owner of the board, since a reveal is a multi-cell transaction. Then
   decide the rules question that actually matters: does hitting a mine end the game for everyone,
   or cost that player points and continue?
6. **How would you score it?** 3BV (the minimum number of clicks to clear the board) divided by
   elapsed time is the standard skill metric, and computing 3BV is exactly the flood-fill you
   already have, run over the solved board.
7. **How would you persist and replay a game?** The seed, the difficulty and the click sequence are
   the whole game; `FixedMinePlacer` plus the recorded clicks reproduces it exactly. That is why the
   placer is an interface rather than a method.
8. **What changes if you want a "safe first click" that opens exactly one number rather than a
   region?** Only the safe zone passed to the placer - shrink it from the nine-cell neighbourhood to
   the single clicked cell. The decorator does not change, which is the point of having it.

## Complexity

Let r and c be the grid dimensions and n = r*c. Arming is O(n) for the placement plus O(n) to
compute all adjacency counts, done once. `Board.reveal` is O(k) where k is the size of the opened
region, with each cell pushed at most once because `seen` is checked before pushing; the worst case
is O(n) for a board that opens entirely on one click. `toggle_flag`, `mines_remaining` and the win
test are O(1). `Game.chord` is O(8) plus the cost of the reveals it triggers. Space is O(n) for the
grid plus O(k) transient for the fill's stack and seen set.

## Run it

```bash
python3 problems/minesweeper/solution.py
```

The demo lays a fixed 5x5 layout and checks the adjacency counts, opens a twelve-cell region with a
single click, flags cells and shows the corner counter and the blocked reveal, chords a satisfied
number to finish a board, loses a game and confirms all mines are exposed and further input is
refused, wins a board with zero flags placed, then verifies across fifty seeded expert boards that
the first click always opens a region with the mine count preserved.
