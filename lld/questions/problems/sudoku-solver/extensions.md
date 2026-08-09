# Extensions — Sudoku Solver

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **The model is the only
authority on legality** — `ConstraintModel`'s three bitmasks decide what may go where, and nothing
else is allowed a second opinion about it. And **every mutation is paired with its retraction** —
`place`/`retract`, and above them the propagation trail that `_search` and `_count` unwind before
returning. The README's hard case is exactly this: `_count` must undo its own trail *before it
returns a number*, or the caller inherits a dirtied model.

## Extension 1 — Branching policy behind the MRV seam *(SDE-1)*

**Ask.** `ConstraintModel.most_constrained` bakes in one decision: branch on the empty cell with
the fewest candidates. That is a heuristic, not a law, and it is the only thing `_search` asks the
model about variable order. Make it replaceable, then measure whether it was worth having.

**Requirements.**
1. Three policies behind one interface: `ReadingOrder` (the naive rule `BacktrackingSolver` uses),
   `MinimumRemainingValues` (a bit-for-bit replica of the built-in), and `MostConstrainingCell`
   (MRV tie-broken by how many empty peers the cell touches).
2. Not one line of `solution.py` changes, and not one line of the search is copied. `_search`,
   `_count`, `_propagate` and `_undo` are inherited verbatim.
3. Every policy must produce the *same grid*. Ordering may change cost; it may never change the
   answer, and the demo asserts grid equality against a reference solve.

**Contract delta.** Additive only. `OrderedSolver(policy)` IS-A `ConstraintPropagationSolver` and
therefore IS-A `SolverStrategy`, so `solve`, `count_solutions`, `steps` and `PuzzleGenerator` all
keep working; the default policy makes it behaviourally identical to the base solver. Nothing
existing is weakened.

**Why this tier.** The seam already exists and is exactly one method wide. `_PolicyModel` subclasses
`ConstraintModel` and overrides `most_constrained` — that is the whole adapter. `OrderedSolver`
overrides only the two entry points, and only to construct that model instead of the plain one.
It is the smallest possible change that makes a hard-coded decision into a parameter.

The reason to actually run it is the number that comes out. On `HARD`, the ranking is what the
textbook promises: 546 assignments for reading order, 248 for MRV, 129 with the degree tie-break.
On Inkala's puzzle it **inverts** — 624 for reading order against 2,723 for MRV. Inkala was built
to defeat *naive* search, but "naive" there meant search without propagation; once propagation runs
underneath, the cell order that pays off is a different question entirely, and MRV loses. The
extension keeps that result and asserts it rather than picking a friendlier puzzle. A heuristic is
a bet, and the seam's real value is that you can now settle the bet with a measurement instead of
an argument.

Solution: [`extension_1_ordering.py`](extension_1_ordering.py)

## Extension 2 — Deductions with reasons, so the solver can hint *(Senior)*

**Ask.** A player wants a nudge, not an answer. `_propagate` already finds naked and hidden singles
— but it mutates the model, appends to a trail, and says nothing about *why*. Produce a solver that
returns the cheapest next deduction, in a sentence a human can check, and a full transcript when
asked.

**Requirements.**
1. Four techniques, ordered by cost: naked single, hidden single, naked pair, pointing pair. The
   last two are **eliminations** — they place no digit at all.
2. `hint(grid)` returns one step and must not touch the caller's grid. `explain(grid)` returns the
   ordered transcript. `rate(grid)` returns the hardest technique the transcript needed.
3. Every placement in a transcript must match what `ConstraintPropagationSolver` produces, and no
   elimination may remove a digit that is actually in the solution. An explanation that disagrees
   with the solver is a lie, and the demo checks both directions.

**Contract delta.** Additive; `solution.py` is untouched. `HumanSolver` is deliberately **not** a
`SolverStrategy` — it cannot solve every puzzle, so it cannot honour `solve() -> Grid`. Being stuck
is returned as a `Stuck` value rather than raised, because on a hard puzzle it is the normal
outcome and callers must handle it, not catch it.

**Why this tier.** The new state is what makes this senior work. Naked pairs and pointing pairs
produce knowledge that `ConstraintModel` **cannot represent**: "r1c3 is not 8" is not derivable from
row/column/box occupancy, because 8 is still unused in all three units. So a `CandidateLedger` has
to exist alongside the model, and now two answers to "what can go here" coexist and must be kept
coherent.

The invariant that holds them together is containment: the ledger is always a **subset** of
`model.candidates`, never a superset, because eliminations only ever remove. `_check_coherent`
asserts that after every step. Restoring it on a placement is the fiddly part — the model updates
three bitmasks in O(1), while the ledger has to be told explicitly to close the cell and strip the
digit from all twenty peers. And the two representations fail differently: when a technique empties
a cell, the model would shrug (a zero mask is just a dead branch to backtrack out of), but the human
solver has no backtracking, so `LedgerContradiction` is raised rather than guessed past.

The honest result is in the output. `EASY` and `GENTLE` fall to naked singles alone — 51 and 49
steps, and because techniques run cheapest-first the pair rules never get a turn. `HARD` is the
opposite: four of its six deductions are pure eliminations, they do the real work, and then the
solver stops with 57 cells still empty. Four techniques is not a solver; it is a hinting service
that knows its own limits.

Solution: [`extension_2_hints.py`](extension_2_hints.py)

## Extension 3 — Generate to a difficulty *(Staff)*

**Ask.** "Give me a puzzle a human would call medium." `PuzzleGenerator` cannot do this, and says so
in its own docstring: `Difficulty` is a clue count, and givens are "a crude proxy".

**Requirements.**
1. Rate a generated puzzle by the hardest technique needed to finish it, reusing extension 2.
2. Hit a *target* rating, or fail in a way the caller can act on.
3. Never weaken uniqueness to afford the rating.

**The tension.** Three forces pull against each other.

`generate(difficulty) -> Puzzle` promises a **unique** solution, and uniqueness is only provable by
exhaustive search — `count_solutions(limit=2)`. The core already pays that cost roughly forty times
per puzzle, once per candidate hole, and it is the dominant term. Rating by technique means a second
full pass over the puzzle. Doing both per candidate hole multiplies the two.

And the rating is not the same *kind* of thing as the uniqueness. Uniqueness is a property of the
grid, settled by search, and it is either true or false. Difficulty is a claim about a person: it is
the verdict of one fixed technique set, and the technique set is arbitrary. Add an X-wing and
puzzles get easier. Take away everything but naked singles and almost everything becomes impossible.
Returning both from the same function, in the same tone of voice, would be the actual mistake.

Three answers exist. Rate inside the digging loop, which is correct and unaffordable. Keep guessing
from clue count, which is what the core does and is what the ask rejects. Or **split the two claims
and give them different epistemic status** — which is the resolution here.

Uniqueness stays a proof: checked exhaustively on the accepted candidate, exactly as the core does,
never weakened. `RatedPuzzle.unique` is `True` because a search said so. Difficulty becomes a
measured, attributed, falsifiable claim: `RatingReport` carries the `rater` that produced it, the
step count, and the technique histogram that justifies it. Two raters are allowed to disagree, and
the type says which one spoke. The cost is paid once per finished puzzle, not per hole, inside a
rejection sampler with a declared budget — `generate_rated(target, seed, attempts)`.

`RatedGenerator` **composes** `PuzzleGenerator` rather than subclassing it, and the reason is the
whole point: `generate(difficulty) -> Puzzle` is total, and `generate_rated` is not. Inheriting the
method and widening its failure mode would break every existing caller. So the new capability gets a
new name and a new return type, and the old contract stays exactly what it was — `RatedPuzzle.puzzle`
hands back a plain `Puzzle` for anyone who only wanted that.

Failure is where the design earns itself. `DifficultyNotReachedError` carries the full histogram of
what the pipeline actually produced, so asking for `TOUGH` and getting nothing tells you *why*:
`trivial=1, gentle=3, moderate=1, beyond=1`. That is far more useful than a silently mislabelled
puzzle, which is what any design that quietly rounds to the nearest achievable rating would hand you.

The measurements back the premise. Eight seeds at 45 clues: eight trivial puzzles. At 36 clues: five
trivial, three gentle — same clue count, different difficulty. At 30 clues: two trivial, four gentle,
one moderate, one beyond. Even at the core's hardest clue target, a quarter of the output is solvable
by naked singles alone. Clue count correlates with difficulty and controls nothing. And the two
raters, differing only in which techniques they know, disagree on five of eight puzzles — which is
the strongest available evidence that difficulty was never a property of the grid.

Solution: [`extension_3_difficulty.py`](extension_3_difficulty.py)
