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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Position` | Frozen row/column value object that also computes its box index |
| `Difficulty` | Enum mapping a name to a target number of givens |
| `Conflict` | Frozen record of a duplicated digit, its cell and the unit it broke |
| `Grid` | The board and nothing else: parse, render, copy, iterate cells; holds no rules |
| `Validator` | Judges a grid independently of the solver: unit enumeration, conflicts, solved-ness |
| `ConstraintModel` | Row, column and box bitmasks; O(1) candidates, place, retract, and the MRV pick |
| `SolverStrategy` | The solving seam, with a step counter so implementations can be compared |
| `BacktrackingSolver` | Plain reading-order depth-first search - correct, and the baseline to beat |
| `ConstraintPropagationSolver` | Naked and hidden singles to a fixed point, then MRV branching; also counts solutions |
| `DiggingStrategy` | Which cells the generator tries to blank, and in what groups |
| `RandomDigging` | One cell at a time, shuffled |
| `SymmetricDigging` | 180-degree mirror pairs removed together, as printed puzzles do |
| `Puzzle` | Frozen pairing of the clue grid with its solution |
| `PuzzleGenerator` | Random full grid, then dig while the uniqueness check passes |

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

## Design evolution

### V1 — reading-order backtracking with a legality scan

Walk to the first empty cell, try 1 through 9, and for each scan the row, the column and the box.
It solves a newspaper puzzle instantly.

**What breaks.** Inkala's puzzle, built to defeat reading-order search. It needs hundreds of
thousands of assignments, each paying a 27-cell rescan to re-derive what one placement changed by
one bit in three units.

### V2 — three bitmasks instead of three scans

`ConstraintModel` holds row, column and box occupancy as integers: `candidates` is one AND of
three ints, `place` three ORs, `retract` three AND-NOTs.

**What breaks.** Cheap moves, still stupid ones. The search branches on the *first* empty cell
even when it has eight candidates and one three rows down has a single candidate nobody noticed.

### V3 — propagate to a fixed point, then branch where it hurts least

Assign every forced cell first — naked then hidden singles — and branch on `most_constrained`.
Propagation assigns many cells per node, so a failed branch needs a `trail` to retract everything
it forced, not just the guess.

**What breaks.** Generating puzzles. Digging a hole is legal only while exactly one solution
remains, and a solver returning the first answer it finds cannot tell you that.

### V4 — count solutions, but stop at two

`count_solutions(grid, limit=2)` reuses the propagation and MRV machinery and stops the moment a
second solution appears. Generation is that solver run twice: an injected `rng` makes the full
grid, then each dug group is restored if it breaks uniqueness.

**What it costs.** A full search per group, so an easy symmetric puzzle is dozens of them. And
some four-cell sets — the deadly rectangle in the demo — can never all be blank, so digging
genuinely stalls.

## Design patterns

**Strategy** twice, on the two genuinely varying axes. `SolverStrategy` lets the naive and the
propagating solver be swapped and, more usefully, *measured against each other* - they share a
`steps` counter, and the demo prints an 18x difference on the same puzzle, which is a far better
argument than a paragraph. `DiggingStrategy` varies the shape of the generated puzzle without the
generator knowing anything about symmetry.

**Value Object** for `Position`, `Conflict` and `Puzzle`. `Position.box` being derived rather than
stored means a position cannot disagree with itself, and `Conflict` carrying the unit name is what
turns "invalid" into a message a user can act on.

**Memento-style trails.** Propagation may assign dozens of cells before the search decides to
backtrack, so `_propagate` returns the exact list of assignments it made and `_undo` reverses them.
Without that trail you would have to copy the grid at every node, which is the single biggest cost
in a naive implementation.

**Separation of validator from solver** is not a named pattern but it is the important structural
choice: `Validator` never consults `ConstraintModel`, so it can be trusted to check the solver's
output. A validator implemented in terms of the solver's own bookkeeping validates nothing.

## Key decisions and trade-offs

I chose three bitmask arrays over a per-cell candidate set. Candidate sets are the classic
Norvig-style formulation and they support stronger inferences (eliminating a candidate from peers
lets you spot naked pairs), but they are 81 mutable sets to copy or trail on every assignment.
Bitmasks make `candidates()` an AND of three integers and make retraction two instructions, which is
why propagation is affordable at every node. If I needed the advanced techniques, I would flip to
per-cell candidate sets with an explicit elimination queue and accept the copying cost.

I chose propagation plus MRV backtracking over dancing links. Knuth's Algorithm X on the exact-cover
matrix is faster and is what you would ship in a solver product, but it turns Sudoku into a generic
cover problem, and in an interview it demonstrates that you have read a paper rather than that you
can decompose a domain. Propagation also gives you the human-facing feature - explain the next move -
that exact cover cannot. I would flip if the requirement were raw throughput over millions of grids.

I chose to bound the search with an explicit step budget and raise. A solver that hangs is
indistinguishable from a solver that is slow, and on adversarial input a naive search genuinely does
not terminate in reasonable time. Raising `SearchBudgetExceededError` makes "this strategy is not
strong enough for this puzzle" a first-class, testable outcome, which is exactly what the demo
asserts against the naive solver.

I chose to generate by digging holes from a full solution rather than by adding clues to an empty
grid. Digging guarantees a solution exists by construction and the only check needed is uniqueness;
adding clues requires solving from scratch after every addition and can paint you into an
unsolvable corner. The cost is one uniqueness check per candidate hole - roughly forty searches per
puzzle - which is affordable because each search starts from a nearly complete grid where
propagation does almost all the work.

I chose clue count as the difficulty target, and I would defend it only as a proxy. Real difficulty
is which techniques a puzzle requires - a 30-clue puzzle solvable by singles alone is easier than a
40-clue puzzle needing an X-wing. The honest upgrade is to rate a puzzle by the hardest technique
needed to crack it without guessing, which means the solver has to report *which* rules fired, not
just the answer.

## Concurrency and failure modes

There is no concurrency and adding it would be misplaced: the solver mutates one `Grid` and one
`ConstraintModel` and relies on unwinding them in exact reverse order, so sharing either across
threads is a data race with no cheap remedy. The parallel version of this problem is embarrassingly
parallel at a higher level - fan out one puzzle per worker, each with its own grid - which is the
answer to give rather than reaching for a lock. The generator's uniqueness checks are likewise
independent and could be parallelised per candidate hole, at the cost of needing to re-check
sequentially at the end, since removals interact.

The failure modes worth naming are all about the trail. Every assignment made during propagation
must be recorded, or backtracking leaves phantom digits behind and the solver reports a wrong answer
rather than crashing - the worst kind of bug, which is exactly why the demo runs the independent
`Validator` over the solver's output rather than trusting it. `_count` has the same requirement and
one extra subtlety: it must undo its own propagation trail before returning, because the caller will
try other digits in the same cell. The step budget protects against pathological inputs but not
against a mis-implemented propagation loop that oscillates without progress; the `progress` flag
guards that by only looping while something was assigned.

The generator has a liveness failure of its own: if too many removals break uniqueness it stalls
above the target clue count, which is reported as `GenerationError` rather than looping forever
trying to reach 17 clues.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Backtracking out of a propagation step. One round of singles may assign thirty
> cells before the branch above it fails, and every one of them must be retracted from the three
> bitmasks in reverse — including inside `count_solutions`, which must undo its own trail before
> returning because the caller is about to try another digit in the same cell. Miss one retraction
> and the solver does not crash: it returns a **wrong grid**, confidently.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A depth-first search fills the blanks, preserves the givens, and produces a grid the validator
  agrees is solved.
- Cells, conflicts and puzzles are typed objects — a `Conflict` names its cell and its unit — rather
  than raw index arithmetic on an 81-character string.

### Senior — expected
- Candidate lookup is O(1) from per-unit occupancy rather than a rescan of 27 cells, and placement is
  place-and-retract on the live grid rather than a copy per node.
- Naked singles and hidden singles are both implemented — they are duals, and a puzzle that stalls on
  one progresses on the other — applied to a fixed point before each guess.
- Branching picks the most-constrained cell, not the first blank: MRV alone is worth more than every
  micro-optimisation in the loop.
- Inconsistent givens, consistent-but-unsolvable, and budget-exceeded are three distinct errors, and
  the search is bounded so a pathological input fails loudly instead of hanging.

### Staff — differentiators
- Keeps the validator structurally independent of the solver and says why: a validator written in
  terms of the solver's own bookkeeping validates nothing, which is exactly what you need when a
  missed retraction produces a silently wrong answer.
- Names unavoidable sets unprompted — four cells forming two rows and two columns holding a,b/b,a
  always admit two fillings — so a generator without a uniqueness check produces a grid that looks
  like a Sudoku and has four solutions.
- Argues that clue count is a proxy for difficulty and that the real measure is the hardest technique
  required, which means the solver must report *which rule fired*, not just the answer — and that
  this is a refactor of the propagation loop into an ordered list of techniques.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Rescanning the row, column and box to compute candidates inside the recursion. It is 27 lookups per
candidate test, executed millions of times, and it is the reason most hand-written solvers are a
hundred times slower than they need to be.

Copying the grid at every node instead of place-and-retract. Correct, allocation-heavy, and it hides
the fact that undo is trivial once you have the masks.

Guessing in reading order. The first empty cell often has eight candidates and the most-constrained
cell frequently has one; MRV alone is worth more than any micro-optimisation in the loop.

Implementing hidden singles by looking only at cells, or naked singles by looking only at units.
They are duals and you need both - a puzzle can stall on one and progress on the other.

Treating "valid" as a bool. When a user pastes a broken grid they need to know which cell and which
unit, and the same `Conflict` list is what a UI highlights in red.

Confusing "inconsistent givens" with "unsolvable". The first is caught before any search and points
at the input; the second requires exhausting the tree and points at the puzzle. Different errors,
different messages.

Generating puzzles without a uniqueness check. The result looks like a Sudoku and has four
solutions, which no solver will tell you about unless you ask it to count.

Assuming any set of blanks can be dug out. Unavoidable sets - four cells forming two rows and two
columns holding a, b / b, a - always admit two fillings, so at least one of them must remain a
given. The demo constructs one explicitly to show why the uniqueness check cannot be skipped.

## Follow-up questions

1. **How would you rate a puzzle's difficulty properly?** Have the solver report which rule fired
   for each assignment, then rate the puzzle by the hardest rule it needed and how often. That
   requires a solver built as an ordered list of techniques, which is the natural next refactor of
   `_propagate`.
2. **How would you add naked pairs, pointing pairs and X-wing?** Each is a candidate *elimination*
   rather than an assignment, so the bitmask model has to grow a per-cell candidate mask that
   techniques can clear. That is the moment the representation trade-off flips.
3. **How would you produce a hint for a stuck player?** Run propagation one step and return the cell,
   the digit and the rule name. The player-facing version must only use information visible to the
   player, which means running the solver on the player's current grid, not on the stored solution.
4. **How do you generate a puzzle with exactly 17 clues?** You largely do not - 17 is the proven
   minimum and such grids are rare, so they are found by search over known catalogues rather than by
   digging. Ask whether the requirement is really "hard" rather than "minimal".
5. **How would you generalise to 16x16 or to jigsaw variants?** Parameterise `SIZE` and `BOX`, and
   replace `Validator.units()` with an injected unit list - the box shape is the only thing a
   jigsaw variant changes, and every other component consumes units abstractly.
6. **How would you solve a million puzzles per second?** Bitboards over all 81 cells, dancing links
   or a SAT encoding, and no Python. The design answer is that `SolverStrategy` is the seam where
   that implementation lands without touching the validator or the generator.
7. **How would you support collaborative solving with several users on one grid?** The grid becomes
   shared mutable state, so moves go through a single owner with a version per cell, and conflicting
   simultaneous entries resolve by last-write-wins plus a broadcast. The validator runs server-side
   because clients cannot be trusted.
8. **How would you test this?** Solve a corpus of published puzzles and check every result with the
   independent validator, assert givens are preserved, assert the solution count is one for each,
   and round-trip the generator: generate, solve, and compare to the stored solution.

## Complexity

Let n = 9. `ConstraintModel.candidates`, `place` and `retract` are O(1). `most_constrained` is
O(cells) = O(n^2) per call, which is the cost of MRV and is dominated by the search anyway. One pass
of `_propagate` is O(n^2) for naked singles plus O(n * n * n) for hidden singles across the 27
units, and it repeats until a fixed point - bounded by the number of empty cells, since each
iteration that makes progress fills at least one. Worst-case solving is exponential, O(9^k) in the
number of blanks k, but propagation plus MRV brings typical puzzles to a few hundred assignments and
adversarial ones to a few thousand. `count_solutions` is the same search with the cutoff at `limit`.
Generation is O(holes) uniqueness checks, each a near-complete solve. Space is O(n^2) for the grid,
O(n) for the masks, and O(k) for the recursion and its trails.

## Run it

```bash
python3 problems/sudoku-solver/solution.py
```

The demo validates a 22-clue puzzle without solving it, solves it and re-checks the answer with the
independent validator, contrasts propagation against naive backtracking on Inkala's hardest puzzle
(2,723 assignments versus 49,558) and shows the naive solver blowing a 5,000-step budget, rejects a
grid with duplicated givens, reports a consistent-but-unsolvable grid, blanks an unavoidable
rectangle to show the solution count rising to exactly two, and finally generates puzzles with both
digging strategies, asserting uniqueness, symmetry and seed reproducibility.
