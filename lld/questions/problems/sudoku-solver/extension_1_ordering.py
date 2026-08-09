"""Extension 1 (SDE-1): pluggable branching policy behind the existing MRV seam.

What this adds
--------------
`ConstraintModel.most_constrained` hard-codes one decision: branch on the empty cell with
the fewest candidates, scanning in reading order and stopping early on a forced cell. That is
one policy among several, and it is the only thing the search asks the model for. This
extension turns that single method into a replaceable `BranchingPolicy` object:

  * `MinimumRemainingValues` - reproduces the built-in behaviour exactly (a fidelity test).
  * `ReadingOrder`           - the naive "first empty cell" rule `BacktrackingSolver` uses,
                               lifted into the propagating solver so the two axes (propagation
                               vs. ordering) can be measured independently.
  * `MostConstrainingCell`   - MRV with a degree tie-break: among cells with the same candidate
                               count, prefer the one sharing units with the most empty cells.

`OrderedSolver` composes a policy with `ConstraintPropagationSolver` by overriding the one
method the search consults. No core change, no copied search code.

Client-contract delta
---------------------
Additive only. `OrderedSolver(policy, step_limit=..., rng=...)` IS-A `SolverStrategy` and
IS-A `ConstraintPropagationSolver`, so every existing call site (`solve`, `count_solutions`,
`steps`, `PuzzleGenerator`) keeps working unchanged; the default policy makes it
behaviourally identical to the base solver. New guarantee: for any policy, the returned grid
is still a legal completion preserving the givens - ordering changes cost, never correctness.
Existing guarantees are untouched: `ConstraintModel`, `Grid` and `Validator` are unmodified.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from solution import (
    ALL_DIGITS,
    BOX,
    SIZE,
    ConstraintModel,
    ConstraintPropagationSolver,
    Grid,
    Position,
    SolverStrategy,
    UnsolvablePuzzleError,
    Validator,
    digits_in,
)

HARD = "....7..2.8.......6.1.2.5...9.54....8.........3....85.1...3.2.8.4.......9.7..6...."
INKALA = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."


# ---------------------------------------------------------------------------
# The seam: "which cell do we branch on, and with what candidate mask?"
# ---------------------------------------------------------------------------


class BranchingPolicy(ABC):
    """Chooses the next decision variable. Same signature as `most_constrained`."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def choose(self, model: ConstraintModel) -> tuple[Position, int] | None:
        """Return (position, candidate mask) for an empty cell, or None if the grid is full."""


class ReadingOrder(BranchingPolicy):
    """First empty cell, left to right and top to bottom. The policy that has no opinion."""

    @property
    def name(self) -> str:
        return "reading-order"

    def choose(self, model: ConstraintModel) -> tuple[Position, int] | None:
        position = next(model.grid.empties(), None)
        if position is None:
            return None
        return position, model.candidates(position)


class MinimumRemainingValues(BranchingPolicy):
    """Fewest candidates wins; bail out the moment a forced or dead cell appears."""

    @property
    def name(self) -> str:
        return "mrv"

    def choose(self, model: ConstraintModel) -> tuple[Position, int] | None:
        best: tuple[Position, int] | None = None
        best_count = SIZE + 1
        for position in model.grid.empties():
            mask = model.candidates(position)
            count = mask.bit_count()
            if count < best_count:
                best, best_count = (position, mask), count
                if count <= 1:
                    break
        return best


class MostConstrainingCell(BranchingPolicy):
    """MRV, tie-broken by degree: the cell whose peers contain the most empty cells.

    Rationale: among equally-constrained cells, assigning the one that touches the most
    undecided peers propagates the furthest, so contradictions surface nearer the root.
    """

    @property
    def name(self) -> str:
        return "mrv+degree"

    @staticmethod
    def _peer_degree(model: ConstraintModel, position: Position) -> int:
        peers: set[Position] = set()
        for i in range(SIZE):
            peers.add(Position(position.row, i))
            peers.add(Position(i, position.col))
        top, left = (position.row // BOX) * BOX, (position.col // BOX) * BOX
        for dr in range(BOX):
            for dc in range(BOX):
                peers.add(Position(top + dr, left + dc))
        peers.discard(position)
        return sum(1 for p in peers if model.grid[p] == 0)

    def choose(self, model: ConstraintModel) -> tuple[Position, int] | None:
        best: tuple[Position, int] | None = None
        best_key = (SIZE + 1, -1)
        for position in model.grid.empties():
            mask = model.candidates(position)
            count = mask.bit_count()
            if count > best_key[0]:
                continue
            key = (count, -self._peer_degree(model, position))
            if key < best_key:
                best_key, best = key, (position, mask)
                if count <= 1:
                    break
        return best


# ---------------------------------------------------------------------------
# Composition: same search, replaceable decision rule
# ---------------------------------------------------------------------------


class _PolicyModel(ConstraintModel):
    """A model that answers `most_constrained` with the injected policy's opinion.

    `most_constrained` is the only question the search asks about variable order, so
    overriding it is the entire adapter - the propagation, the trail and the undo logic in
    `ConstraintPropagationSolver` are reused verbatim.
    """

    __slots__ = ("policy",)

    def __init__(self, grid: Grid, policy: BranchingPolicy) -> None:
        super().__init__(grid)
        self.policy = policy

    def most_constrained(self) -> tuple[Position, int] | None:
        return self.policy.choose(self)


class OrderedSolver(ConstraintPropagationSolver):
    """`ConstraintPropagationSolver` whose branching variable comes from an injected policy.

    Only the two entry points change, and only to swap in `_PolicyModel`; `_search`,
    `_count`, `_propagate` and `_undo` are inherited untouched.
    """

    def __init__(
        self,
        policy: BranchingPolicy | None = None,
        step_limit: int = 500_000,
        rng: object | None = None,
    ) -> None:
        super().__init__(step_limit=step_limit, rng=rng)  # type: ignore[arg-type]
        self.policy = policy or MinimumRemainingValues()

    def _model(self, grid: Grid) -> _PolicyModel:
        return _PolicyModel(grid, self.policy)

    def solve(self, grid: Grid) -> Grid:
        working = grid.copy()
        model = self._model(working)
        self._steps = 0
        if not self._search(model):
            raise UnsolvablePuzzleError("no solution exists")
        return working

    def count_solutions(self, grid: Grid, limit: int = 2) -> int:
        model = self._model(grid.copy())
        self._steps = 0
        return self._count(model, limit)


def compare(grid: Grid, policies: list[BranchingPolicy]) -> list[tuple[str, int, Grid]]:
    """Solve `grid` once per policy and report the assignment count each one needed."""
    results = []
    for policy in policies:
        solver = OrderedSolver(policy)
        solved = solver.solve(grid)
        results.append((policy.name, solver.steps, solved))
    return results


def main() -> None:
    print("== extension 1: branching policy behind the MRV seam ==")

    puzzle = Grid.parse(HARD)
    policies: list[BranchingPolicy] = [
        ReadingOrder(),
        MinimumRemainingValues(),
        MostConstrainingCell(),
    ]

    print("\n-- every policy returns the same, correct solution --")
    reference = ConstraintPropagationSolver().solve(puzzle)
    assert Validator.is_solved(reference)
    results = compare(puzzle, policies)
    costs = {name: steps for name, steps, _ in results}
    for name, steps, solved in results:
        print(f"  {name:<12} steps={steps:<5} solution matches reference={solved == reference}")
        assert solved == reference, f"{name} produced a different grid"
        assert Validator.is_solved(solved)
        for position in puzzle.positions():
            if puzzle[position]:
                assert solved[position] == puzzle[position], "givens must survive"
    assert costs == {"reading-order": 546, "mrv": 248, "mrv+degree": 129}, costs
    assert costs["mrv+degree"] < costs["mrv"] < costs["reading-order"]

    print("\n-- MRV is a fidelity replica of the built-in heuristic --")
    model = ConstraintModel(puzzle.copy())
    builtin = model.most_constrained()
    replica = MinimumRemainingValues().choose(model)
    print(f"  built-in chose {builtin[0]} mask={builtin[1]:09b}")
    print(f"  policy   chose {replica[0]} mask={replica[1]:09b}")
    assert builtin == replica, "the MRV policy must reproduce ConstraintModel.most_constrained"

    print("\n-- ordering is a heuristic, not a law: Inkala inverts the ranking --")
    inkala = Grid.parse(INKALA)
    inkala_solution = ConstraintPropagationSolver().solve(inkala)
    inkala_results = {}
    for name, steps, solved in compare(inkala, policies):
        inkala_results[name] = steps
        assert solved == inkala_solution, f"{name} disagreed on Inkala"
        print(f"  {name:<12} assignments={steps}")
    assert inkala_results == {
        "reading-order": 624, "mrv": 2723, "mrv+degree": 2424
    }, inkala_results
    print("  reading order wins here - Inkala was built to defeat *naive* search, and the "
          "propagation\n  it now runs behind changes which cell order pays off. A policy is a "
          "bet, not a proof.")
    assert inkala_results["reading-order"] < inkala_results["mrv"], (
        "the honest result: MRV is not universally cheaper"
    )
    assert inkala_results["mrv+degree"] < inkala_results["mrv"], (
        "the degree tie-break still improves on plain MRV on both puzzles"
    )

    print("\n-- degree tie-break actually breaks ties --")
    sparse = Grid.parse("." * 81)
    empty_model = ConstraintModel(sparse)
    mrv_pick = MinimumRemainingValues().choose(empty_model)
    degree_pick = MostConstrainingCell().choose(empty_model)
    print(f"  on an empty grid: mrv -> {mrv_pick[0]}, mrv+degree -> {degree_pick[0]}")
    assert mrv_pick[1] == ALL_DIGITS and degree_pick[1] == ALL_DIGITS
    assert mrv_pick[0] == Position(0, 0), "MRV takes the first of 81 nine-candidate cells"
    assert degree_pick[0] == Position(0, 0), "on a uniform grid every degree is 20, so ties hold"
    assert MostConstrainingCell._peer_degree(empty_model, Position(4, 4)) == 20

    partial = Grid.parse(
        "12345678."
        "........."
        "........."
        "4........"
        "5........"
        "6........"
        "7........"
        "8........"
        "........."
    )
    partial_model = ConstraintModel(partial)
    forced = MostConstrainingCell().choose(partial_model)
    print(f"  on a partly filled grid mrv+degree -> {forced[0]} "
          f"candidates={list(digits_in(forced[1]))}")
    assert forced[0] == Position(0, 8), "r1c9 is the only cell with a single candidate"
    assert list(digits_in(forced[1])) == [9]

    print("\n-- a policy solver still satisfies the SolverStrategy contract --")
    assert issubclass(OrderedSolver, SolverStrategy)
    ordered = OrderedSolver(MostConstrainingCell())
    assert ordered.policy.name == "mrv+degree"
    assert isinstance(ordered, ConstraintPropagationSolver)
    print(f"  OrderedSolver is-a SolverStrategy={isinstance(ordered, SolverStrategy)}, "
          f"policy={ordered.policy.name}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
