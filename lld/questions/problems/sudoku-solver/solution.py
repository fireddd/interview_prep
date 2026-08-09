"""Sudoku: a validator, a constraint-propagating solver, and a puzzle generator.

Central abstraction: `ConstraintModel`, which holds one bitmask per row, column and box so that
"which digits may go here" is a single AND of three integers, and placing or retracting a digit
is O(1). Solving is that model plus propagation (naked and hidden singles) plus backtracking on
the most-constrained cell; generation is the solver run backwards, digging holes while a
uniqueness check still passes.
Patterns: Strategy (`SolverStrategy`, `DiggingStrategy`), Memento-style undo lists for search,
Value Object (`Position`), Enum for difficulty.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SudokuError(Exception):
    """Base class for puzzle problems."""


class InvalidPuzzleError(SudokuError):
    """The givens already violate a constraint, so no solution can exist."""


class UnsolvablePuzzleError(SudokuError):
    """The puzzle is internally consistent but the search exhausted without a solution."""


class SearchBudgetExceededError(SudokuError):
    """The solver hit its step limit; the puzzle is too hard for this strategy."""


class GenerationError(SudokuError):
    """The generator could not reach the requested number of givens."""


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------

SIZE = 9
BOX = 3
ALL_DIGITS = (1 << SIZE) - 1  # bit d-1 set means digit d is used


@dataclass(frozen=True, slots=True, order=True)
class Position:
    row: int
    col: int

    @property
    def box(self) -> int:
        return (self.row // BOX) * BOX + self.col // BOX

    def __str__(self) -> str:
        return f"r{self.row + 1}c{self.col + 1}"


class Difficulty(Enum):
    """Givens are a crude proxy for difficulty, but it is the one generators can target."""

    EASY = 45
    MEDIUM = 36
    HARD = 30


@dataclass(frozen=True, slots=True)
class Conflict:
    position: Position
    digit: int
    unit: str

    def __str__(self) -> str:
        return f"{self.digit} repeats in {self.unit} at {self.position}"


class Grid:
    """The board. Digits 1..9, zero for empty. Deliberately dumb: no rules live here."""

    __slots__ = ("_cells",)

    def __init__(self, cells: Sequence[int] | None = None) -> None:
        self._cells = list(cells) if cells is not None else [0] * (SIZE * SIZE)
        if len(self._cells) != SIZE * SIZE:
            raise InvalidPuzzleError(f"a grid needs {SIZE * SIZE} cells")
        if any(not 0 <= v <= SIZE for v in self._cells):
            raise InvalidPuzzleError("digits must be 0..9")

    @classmethod
    def parse(cls, text: str) -> Grid:
        """Accepts the usual 81-character form, with '.' or '0' for blanks."""
        digits = [0 if ch in "._" else int(ch) for ch in text if ch not in " \n|-+"]
        return cls(digits)

    def __getitem__(self, position: Position) -> int:
        return self._cells[position.row * SIZE + position.col]

    def __setitem__(self, position: Position, digit: int) -> None:
        self._cells[position.row * SIZE + position.col] = digit

    def copy(self) -> Grid:
        return Grid(self._cells)

    def positions(self) -> Iterator[Position]:
        for r in range(SIZE):
            for c in range(SIZE):
                yield Position(r, c)

    def empties(self) -> Iterator[Position]:
        return (p for p in self.positions() if self[p] == 0)

    @property
    def givens(self) -> int:
        return sum(1 for v in self._cells if v)

    @property
    def is_complete(self) -> bool:
        return all(self._cells)

    def to_string(self) -> str:
        return "".join(str(v) if v else "." for v in self._cells)

    def render(self) -> str:
        lines = []
        for r in range(SIZE):
            row = [str(self[Position(r, c)] or ".") for c in range(SIZE)]
            lines.append(" ".join(" ".join(row[i:i + BOX]) for i in range(0, SIZE, BOX)))
            if r % BOX == BOX - 1 and r != SIZE - 1:
                lines.append("")
        return "\n".join(lines)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Grid) and self._cells == other._cells


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class Validator:
    """Independent of the solver on purpose: it must be able to judge the solver's output."""

    @staticmethod
    def units() -> Iterator[tuple[str, list[Position]]]:
        for r in range(SIZE):
            yield f"row {r + 1}", [Position(r, c) for c in range(SIZE)]
        for c in range(SIZE):
            yield f"col {c + 1}", [Position(r, c) for r in range(SIZE)]
        for b in range(SIZE):
            top, left = (b // BOX) * BOX, (b % BOX) * BOX
            yield (f"box {b + 1}",
                   [Position(top + dr, left + dc) for dr in range(BOX) for dc in range(BOX)])

    @classmethod
    def conflicts(cls, grid: Grid) -> list[Conflict]:
        found: list[Conflict] = []
        for name, unit in cls.units():
            seen: dict[int, Position] = {}
            for position in unit:
                digit = grid[position]
                if digit == 0:
                    continue
                if digit in seen:
                    found.append(Conflict(position, digit, name))
                else:
                    seen[digit] = position
        return found

    @classmethod
    def is_consistent(cls, grid: Grid) -> bool:
        return not cls.conflicts(grid)

    @classmethod
    def is_solved(cls, grid: Grid) -> bool:
        return grid.is_complete and cls.is_consistent(grid)


# ---------------------------------------------------------------------------
# The constraint model: three bitmasks are the whole trick
# ---------------------------------------------------------------------------


class ConstraintModel:
    """Row, column and box occupancy as bitmasks over the digits 1..9.

    `candidates` is one AND of three integers, and place/retract are two XORs each, so the
    search never rescans a unit. This is what makes propagation cheap enough to run at every
    node instead of only at the root.
    """

    __slots__ = ("grid", "_rows", "_cols", "_boxes")

    def __init__(self, grid: Grid) -> None:
        self.grid = grid
        self._rows = [0] * SIZE
        self._cols = [0] * SIZE
        self._boxes = [0] * SIZE
        for position in grid.positions():
            digit = grid[position]
            if digit and not self._occupy(position, digit):
                raise InvalidPuzzleError(f"digit {digit} repeats at {position}")

    def _occupy(self, position: Position, digit: int) -> bool:
        bit = 1 << (digit - 1)
        if (self._rows[position.row] | self._cols[position.col] | self._boxes[position.box]) & bit:
            return False
        self._rows[position.row] |= bit
        self._cols[position.col] |= bit
        self._boxes[position.box] |= bit
        return True

    def candidates(self, position: Position) -> int:
        used = self._rows[position.row] | self._cols[position.col] | self._boxes[position.box]
        return ALL_DIGITS & ~used

    def place(self, position: Position, digit: int) -> None:
        bit = 1 << (digit - 1)
        self._rows[position.row] |= bit
        self._cols[position.col] |= bit
        self._boxes[position.box] |= bit
        self.grid[position] = digit

    def retract(self, position: Position, digit: int) -> None:
        bit = 1 << (digit - 1)
        self._rows[position.row] &= ~bit
        self._cols[position.col] &= ~bit
        self._boxes[position.box] &= ~bit
        self.grid[position] = 0

    def most_constrained(self) -> tuple[Position, int] | None:
        """Minimum-remaining-values heuristic: branch where the branching factor is smallest."""
        best: tuple[Position, int] | None = None
        best_count = SIZE + 1
        for position in self.grid.empties():
            mask = self.candidates(position)
            count = mask.bit_count()
            if count < best_count:
                best, best_count = (position, mask), count
                if count <= 1:
                    break
        return best


def digits_in(mask: int) -> Iterator[int]:
    while mask:
        low = mask & -mask
        yield low.bit_length()
        mask ^= low


# ---------------------------------------------------------------------------
# Strategy: how to solve
# ---------------------------------------------------------------------------


class SolverStrategy(ABC):
    """Two implementations, same contract: the naive one exists to be beaten."""

    @abstractmethod
    def solve(self, grid: Grid) -> Grid: ...

    @property
    @abstractmethod
    def steps(self) -> int:
        """Cells assigned during the last search - the honest measure of work done."""


class BacktrackingSolver(SolverStrategy):
    """Plain depth-first search in reading order. Correct, and exponential on hard puzzles."""

    def __init__(self, step_limit: int = 500_000) -> None:
        self._limit = step_limit
        self._steps = 0

    @property
    def steps(self) -> int:
        return self._steps

    def solve(self, grid: Grid) -> Grid:
        working = grid.copy()
        model = ConstraintModel(working)
        self._steps = 0
        if not self._search(model):
            raise UnsolvablePuzzleError("no solution exists")
        return working

    def _search(self, model: ConstraintModel) -> bool:
        position = next(model.grid.empties(), None)
        if position is None:
            return True
        for digit in digits_in(model.candidates(position)):
            self._steps += 1
            if self._steps > self._limit:
                raise SearchBudgetExceededError(
                    f"{type(self).__name__} gave up after {self._limit} assignments"
                )
            model.place(position, digit)
            if self._search(model):
                return True
            model.retract(position, digit)
        return False


class ConstraintPropagationSolver(SolverStrategy):
    """Propagate naked and hidden singles to a fixed point, then branch on the MRV cell.

    An `rng` may be injected to shuffle candidate order, which is what turns the solver into a
    random-full-grid generator without a second search implementation.
    """

    def __init__(self, step_limit: int = 500_000, rng: random.Random | None = None) -> None:
        self._limit = step_limit
        self._rng = rng
        self._steps = 0

    @property
    def steps(self) -> int:
        return self._steps

    def solve(self, grid: Grid) -> Grid:
        working = grid.copy()
        model = ConstraintModel(working)
        self._steps = 0
        if not self._search(model):
            raise UnsolvablePuzzleError("no solution exists")
        return working

    def count_solutions(self, grid: Grid, limit: int = 2) -> int:
        """Stops at `limit`: uniqueness only needs to know whether a second solution exists."""
        working = grid.copy()
        model = ConstraintModel(working)
        self._steps = 0
        return self._count(model, limit)

    # -- propagation --------------------------------------------------------

    def _propagate(self, model: ConstraintModel) -> list[tuple[Position, int]] | None:
        """Assign every forced cell. Returns the trail to undo, or None on contradiction."""
        trail: list[tuple[Position, int]] = []
        progress = True
        while progress:
            progress = False
            for position in list(model.grid.empties()):
                mask = model.candidates(position)
                if mask == 0:
                    self._undo(model, trail)
                    return None
                if mask.bit_count() == 1:  # naked single
                    digit = next(digits_in(mask))
                    model.place(position, digit)
                    trail.append((position, digit))
                    self._steps += 1
                    progress = True
            for _, unit in Validator.units():  # hidden singles
                empties = [p for p in unit if model.grid[p] == 0]
                if not empties:
                    continue
                for digit in range(1, SIZE + 1):
                    bit = 1 << (digit - 1)
                    homes = [p for p in empties if model.candidates(p) & bit]
                    if len(homes) == 1 and model.grid[homes[0]] == 0:
                        model.place(homes[0], digit)
                        trail.append((homes[0], digit))
                        self._steps += 1
                        progress = True
                        empties.remove(homes[0])
        return trail

    @staticmethod
    def _undo(model: ConstraintModel, trail: Sequence[tuple[Position, int]]) -> None:
        for position, digit in reversed(trail):
            model.retract(position, digit)

    def _search(self, model: ConstraintModel) -> bool:
        trail = self._propagate(model)
        if trail is None:
            return False
        if model.grid.is_complete:
            return True
        choice = model.most_constrained()
        assert choice is not None  # grid is incomplete, so an empty cell exists
        position, mask = choice
        options = list(digits_in(mask))
        if self._rng is not None:
            self._rng.shuffle(options)
        for digit in options:
            self._steps += 1
            if self._steps > self._limit:
                raise SearchBudgetExceededError(f"gave up after {self._limit} assignments")
            model.place(position, digit)
            if self._search(model):
                return True
            model.retract(position, digit)
        self._undo(model, trail)
        return False

    def _count(self, model: ConstraintModel, limit: int) -> int:
        trail = self._propagate(model)
        if trail is None:
            return 0
        if model.grid.is_complete:
            self._undo(model, trail)
            return 1
        choice = model.most_constrained()
        assert choice is not None
        position, mask = choice
        total = 0
        for digit in digits_in(mask):
            model.place(position, digit)
            total += self._count(model, limit - total)
            model.retract(position, digit)
            if total >= limit:
                break
        self._undo(model, trail)
        return total


# ---------------------------------------------------------------------------
# Strategy: which cells the generator tries to empty
# ---------------------------------------------------------------------------


class DiggingStrategy(ABC):
    @abstractmethod
    def groups(self, rng: random.Random) -> list[list[Position]]:
        """Cells to remove together. Removing a group is all-or-nothing."""


class RandomDigging(DiggingStrategy):
    def groups(self, rng: random.Random) -> list[list[Position]]:
        cells = [[Position(r, c)] for r in range(SIZE) for c in range(SIZE)]
        rng.shuffle(cells)
        return cells


class SymmetricDigging(DiggingStrategy):
    """Removes 180-degree mirror pairs, which is what makes newspaper grids look designed."""

    def groups(self, rng: random.Random) -> list[list[Position]]:
        seen: set[Position] = set()
        groups: list[list[Position]] = []
        for r in range(SIZE):
            for c in range(SIZE):
                a = Position(r, c)
                b = Position(SIZE - 1 - r, SIZE - 1 - c)
                if a in seen:
                    continue
                seen.update({a, b})
                groups.append([a] if a == b else [a, b])
        rng.shuffle(groups)
        return groups


@dataclass(frozen=True, slots=True)
class Puzzle:
    givens: Grid
    solution: Grid

    @property
    def clue_count(self) -> int:
        return self.givens.givens


class PuzzleGenerator:
    """Fill a grid at random, then dig holes while the puzzle still has exactly one solution."""

    def __init__(self, digging: DiggingStrategy, rng: random.Random) -> None:
        self._digging = digging
        self._rng = rng

    def full_grid(self) -> Grid:
        solver = ConstraintPropagationSolver(rng=self._rng)
        return solver.solve(Grid())

    def generate(self, difficulty: Difficulty) -> Puzzle:
        solution = self.full_grid()
        puzzle = solution.copy()
        checker = ConstraintPropagationSolver()
        for group in self._digging.groups(self._rng):
            if puzzle.givens - len(group) < difficulty.value:
                continue
            removed = [(p, puzzle[p]) for p in group]
            for position, _ in removed:
                puzzle[position] = 0
            if checker.count_solutions(puzzle, limit=2) != 1:
                for position, digit in removed:  # put it back: the hole broke uniqueness
                    puzzle[position] = digit
        if puzzle.givens > difficulty.value + 8:
            raise GenerationError(f"stalled at {puzzle.givens} givens")
        return Puzzle(puzzle, solution)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

# A deliberately hard puzzle: 17 givens is the proven minimum for a unique solution.
HARD = "....7..2.8.......6.1.2.5...9.54....8.........3....85.1...3.2.8.4.......9.7..6...."
# Arto Inkala's "world's hardest", built to defeat naive reading-order backtracking.
INKALA = "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."


def find_deadly_rectangle(grid: Grid) -> list[Position] | None:
    """Find an unavoidable set: four cells whose two digits can be swapped diagonally.

    Two rows in the same band and two columns in *different* bands, holding a,b / b,a. Blanking
    them always yields exactly two solutions, which is why no puzzle can leave all four empty.
    """
    for r1 in range(SIZE):
        for r2 in range(r1 + 1, SIZE):
            if r1 // BOX != r2 // BOX:
                continue
            for c1 in range(SIZE):
                for c2 in range(c1 + 1, SIZE):
                    if c1 // BOX == c2 // BOX:
                        continue
                    a, b = grid[Position(r1, c1)], grid[Position(r1, c2)]
                    if grid[Position(r2, c1)] == b and grid[Position(r2, c2)] == a:
                        return [Position(r1, c1), Position(r1, c2),
                                Position(r2, c1), Position(r2, c2)]
    return None


def demo() -> None:
    print("== 1. The validator judges a grid without solving it ==")
    puzzle = Grid.parse(HARD)
    print(puzzle.render())
    print(f"givens={puzzle.givens} consistent={Validator.is_consistent(puzzle)} "
          f"solved={Validator.is_solved(puzzle)}")
    assert Validator.is_consistent(puzzle) and not Validator.is_solved(puzzle)

    print("\n== 2. Constraint propagation solves it, and the validator confirms it ==")
    solver = ConstraintPropagationSolver()
    solved = solver.solve(puzzle)
    print(solved.render())
    print(f"assignments made: {solver.steps}")
    assert Validator.is_solved(solved), "the solver must produce a legal complete grid"
    for position in puzzle.positions():
        if puzzle[position]:
            assert solved[position] == puzzle[position], "givens must be preserved"

    print("\n== 3. Propagation versus naive backtracking on Inkala's puzzle ==")
    inkala = Grid.parse(INKALA)
    smart = ConstraintPropagationSolver()
    answer = smart.solve(inkala)
    assert Validator.is_solved(answer)
    print(f"  ConstraintPropagationSolver: solved in {smart.steps} assignments")
    naive = BacktrackingSolver(step_limit=200_000)
    naive.solve(inkala)
    print(f"  BacktrackingSolver:          solved in {naive.steps} assignments "
          f"({naive.steps // smart.steps}x more work)")
    assert naive.steps > 10 * smart.steps, "propagation must be far cheaper than blind search"
    try:
        BacktrackingSolver(step_limit=5_000).solve(inkala)
    except SearchBudgetExceededError as exc:
        print(f"  with a 5,000-step budget: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("naive search cannot fit in 5,000 steps here")

    print("\n== 4. Inconsistent givens are rejected before any search ==")
    broken = Grid.parse("11" + "." * 79)
    conflicts = Validator.conflicts(broken)
    print(f"  {len(conflicts)} conflict(s): {conflicts[0]}")
    assert conflicts
    try:
        ConstraintPropagationSolver().solve(broken)
    except InvalidPuzzleError as exc:
        print(f"  solver refuses it: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a duplicated given must raise")

    print("\n== 5. A consistent but unsolvable puzzle fails in the search, not the parser ==")
    # Legal so far: row 1 rules out 2..9 for r1c1 and column 1 rules out 1, so nothing fits.
    dead = Grid.parse(".23456789" + "4........" + "5........" + "6........" +
                      "7........" + "8........" + "9........" + "1........" + ".........")
    assert Validator.is_consistent(dead)
    try:
        ConstraintPropagationSolver().solve(dead)
    except UnsolvablePuzzleError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("this grid has no completion")

    print("\n== 6. Uniqueness is a counted search that stops at two ==")
    unique_puzzle = Grid.parse(HARD)
    counter = ConstraintPropagationSolver()
    assert counter.count_solutions(unique_puzzle, limit=2) == 1
    rectangle = find_deadly_rectangle(solved)
    assert rectangle is not None, "every solved grid contains at least one unavoidable set"
    ambiguous = solved.copy()
    for position in rectangle:
        ambiguous[position] = 0
    found = counter.count_solutions(ambiguous, limit=5)
    cells = " ".join(str(p) for p in rectangle)
    print("  original puzzle: 1 solution")
    print(f"  solution with the deadly rectangle {cells} blanked: {found} solutions")
    assert found == 2, "the two diagonal fillings of an unavoidable set are both legal"

    print("\n== 7. The generator digs holes only while uniqueness survives ==")
    for strategy in (SymmetricDigging(), RandomDigging()):
        generator = PuzzleGenerator(strategy, random.Random(42))
        made = generator.generate(Difficulty.EASY)
        checker = ConstraintPropagationSolver()
        assert checker.count_solutions(made.givens, limit=2) == 1, "generated puzzle must be unique"
        assert Validator.is_solved(made.solution)
        assert checker.solve(made.givens) == made.solution
        symmetric = all(
            (made.givens[p] == 0) == (made.givens[Position(8 - p.row, 8 - p.col)] == 0)
            for p in made.givens.positions()
        )
        print(f"  {type(strategy).__name__:<18} -> {made.clue_count} clues, "
              f"unique=True, 180-degree symmetric={symmetric}")
    assert PuzzleGenerator(SymmetricDigging(), random.Random(7)).generate(
        Difficulty.EASY
    ).givens.to_string() == PuzzleGenerator(SymmetricDigging(), random.Random(7)).generate(
        Difficulty.EASY
    ).givens.to_string(), "same seed must give the same puzzle"
    print("  same seed reproduces the same puzzle exactly")

    print("\nAll sudoku invariants held.")


if __name__ == "__main__":
    demo()
