# Sudoku Solver

> Build a Sudoku engine: a validator that judges any grid, a solver that propagates constraints
> before it guesses, and a generator that digs a puzzle out of a solution while uniqueness holds.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/sudoku-solver)

## Problem


Sudoku is nine rows, nine columns and nine boxes, each of which must contain the digits one to nine
exactly once. Given a partially filled grid, complete it. Everybody can write the brute-force
version - walk the empty cells in reading order, try each digit, recurse, backtrack - and on a
newspaper puzzle it finishes instantly. The interviewer's next move is to hand you a grid built
specifically to defeat that, and to ask why yours takes ten million assignments while a good solver
takes two thousand.

The answer is that brute force treats Sudoku as a search problem when it is mostly a deduction
problem. Two deductions do almost all the work. A *naked single* is a cell with only one candidate
left; a *hidden single* is a digit that has only one home left in some row, column or box. Applying
both to a fixed point before every guess collapses the tree, and choosing the most-constrained cell
when you finally do guess collapses it again. Neither deduction is clever - they are what a human
does on the bus - but expressing them requires a representation where "which digits may go here" is
cheap, which is the actual design question.

That representation is three bitmasks per unit. A row, a column and a box each carry a nine-bit
integer of digits already used, so candidates are one AND of three integers and placing a digit is
three ORs. Once you have that, the third part of the problem - generating puzzles - becomes almost
free: fill a grid by solving an empty one with randomised candidate order, then remove clues one at
a time, keeping each removal only if the puzzle still has exactly one solution. Uniqueness is a
solution count that stops at two, which is the same search you already wrote.

## Requirements


### Functional

1. Parse and render a grid from the standard 81-character form with `.` or `0` for blanks.
2. Validate any grid, reporting every conflict as a (cell, digit, unit) triple rather than a bool.
3. Distinguish a consistent-but-incomplete grid from a solved one.
4. Solve a puzzle, preserving all givens, and verify the result with the validator.
5. Offer at least two solving strategies behind one interface, so their cost can be compared.
6. Bound the search with a step budget and fail with a specific error rather than hanging.
7. Reject inconsistent givens before searching, and report unsolvable-but-consistent puzzles
   distinctly.
8. Count solutions up to a limit, so uniqueness can be tested without enumerating everything.
9. Generate a puzzle at a target clue count whose solution is unique, with the removal pattern
   pluggable (random or 180-degree symmetric).

### Non-functional

Deterministic: the generator takes an injected `random.Random`, so the same seed produces the same
puzzle, which the demo asserts. Candidate lookup and digit placement must be O(1) - the search
executes them millions of times in the worst case, and any per-unit rescan shows up immediately.
Single-threaded; the solver mutates one grid and unwinds, so there is no shared state. The whole
demo, including two puzzle generations with uniqueness checks, runs in about two seconds.

### Out of scope

Advanced human techniques (naked and hidden pairs, pointing pairs, X-wing, colouring) beyond the two
singles - they reduce the search further but add no new structure. Also out of scope: dancing links
and exact-cover formulations, grids other than 9x9, difficulty rating beyond clue count, and any UI.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Grid.parse(text) -> Grid` / `grid.to_string()` / `grid.render()`
Accepts the usual 81-character form with `.` or `0` for blanks, ignoring layout characters, and
round-trips through `to_string`. **Raises** `InvalidPuzzleError` on the wrong cell count or a digit
outside 0–9. It checks the *shape* of the input, not its legality — a grid with two 5s in a row
parses fine, because judging a grid is the validator's job.

### `Validator.conflicts(grid) -> list[Conflict]`
- **Guarantees** a list of `(cell, digit, unit name)` triples, not a bool — which cell and which of
  the 27 units it broke, so a UI can highlight and a user can act.
- **Guarantees independence.** The validator never consults the solver's bookkeeping, which is the
  only reason it can be trusted to check the solver's own output. `is_consistent` is "no conflicts";
  `is_solved` is "complete **and** consistent", and the two are deliberately different questions.

### `solve(grid) -> Grid`
Same signature for both strategies, so they are swappable and, more usefully, comparable.
- **Guarantees the input grid is never mutated.** You get a new grid back; every given in the input
  is present and unchanged in the result.
- **Raises** `InvalidPuzzleError` for givens that already conflict — detected *before* any search, so
  the message points at the input. **Raises** `UnsolvablePuzzleError` for consistent givens with no
  completion, which requires exhausting the tree and points at the puzzle. These two are deliberately
  distinct: they have different causes and different fixes.
- **Raises** `SearchBudgetExceededError` at the step limit. "This strategy is not strong enough for
  this puzzle" is a first-class, testable outcome rather than a hang.
- **Guarantees nothing about which** solution you get when a puzzle has several — only that the one
  returned is valid.

### `solver.steps -> int`
Cells assigned during the **last** search, reset on each `solve` or `count_solutions`. This is the
honest measure of work, and it is what makes "propagation beats naive backtracking 18 to 1 on this
puzzle" an assertion rather than a claim.

### `count_solutions(grid, limit=2) -> int`
- **Guarantees** it stops as soon as it reaches `limit`, so the answer is `min(actual, limit)` — never
  a full enumeration. Uniqueness only needs to know whether a second solution exists.
- **Guarantees** the input grid is untouched, and that the search leaves no state behind: it must
  undo its own propagation trail before returning, or the caller's next probe of the same cell starts
  from a corrupted model.

### `PuzzleGenerator.generate(difficulty) -> Puzzle`
- **Guarantees** the returned `Puzzle` pairs a clue grid with **its** solution, and that the clue grid
  has **exactly one** solution — every candidate hole is uniqueness-checked and put back if it fails.
- **Guarantees** reproducibility: the same injected `random.Random` seed produces the same puzzle.
- **Guarantees** the clue count is *near* the difficulty target, not equal to it. **Raises**
  `GenerationError` when digging stalls more than eight clues above target rather than looping
  forever chasing a number that may be unreachable.
- Difficulty here is clue count, which is **a proxy and not a measure** — a 30-clue puzzle solvable by
  singles alone is easier than a 40-clue one needing an X-wing.

### Read-only views
`grid.givens`, `grid.is_complete` (no blanks — says nothing about correctness), `grid.copy()`,
`grid.positions()`, `grid.empties()`, `position.box`, `puzzle.clue_count`, `Validator.units()`.
- **Snapshot vs live:** `grid.empties()` is a generator over the live grid. Assigning while iterating
  it is undefined; materialise it first.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
