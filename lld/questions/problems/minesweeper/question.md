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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
