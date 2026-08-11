"""Extension 3 (Staff): a constraint solver, and boards that are provably winnable without guessing.

What it adds
------------
1. `ConstraintSolver` - reads only what a player can see (revealed numbers, flags, hidden
   cells) and returns a `Deduction`: the cells that are mines in *every* consistent
   completion, the cells that are safe in every completion, and whether the position is
   decidable at all. It enumerates each independent frontier component exhaustively and
   then closes the loop with the global mine counter, which is what settles the endgame
   positions local reasoning cannot.
2. `autoplay` - drives a real `Game` with nothing but proven moves and reports the first
   position where the player would have had to guess.
3. `NoGuessPlacer` - a `MinePlacer` that keeps sampling layouts until the solver can prove
   the whole board out from the first click, so the resulting game never forces a coin flip.

Client-contract delta
---------------------
`NoGuessPlacer` satisfies `MinePlacer.place` and needs no core change, but it changes what
`place` *costs* and what it can *promise*, and clients must opt in knowingly:

* `place` was O(cells); it now runs a full solved simulation per candidate layout and may
  make many attempts. It is a generation-time cost, paid once on the first click.
* `place` was total (it either fit the mines or raised `TooManyMinesError`). Fairness cannot
  be guaranteed for every size and density, so `NoGuessPlacer` takes a bounded `attempts`
  budget and either raises `UnfairBoardError` (`strict=True`) or degrades to an ordinary
  layout (`strict=False`). Callers must decide which they want; there is no third option
  that is both honest and terminating.
* The mine count is still exact and the first-click safe zone is still respected, so
  `Board.arm`, `mine_count`, `mines_remaining` and win detection are all unaffected.

The tension
-----------
`MinePlacer.place(rows, cols, count, safe)` deliberately tells the placer *which cells must
be clear* and not *which cell was clicked* - the right abstraction when placement is a
question about the grid. Fairness is not a question about the grid: whether a layout forces
a guess depends on the cascade the first click produces, which depends on the click itself.
So a fairness-aware placer has to reconstruct the click from the safe set (it is the unique
`p` with `{p} | neighbours(p) == safe`) and then simulate a whole game inside `place`.

Three ways out were on the table:

* Widen the seam to `place(..., first_click)`. Cleanest to read, and wrong: it changes the
  contract for every existing placer to serve one of them, and `FixedMinePlacer` still would
  not care. It also leaks a Game concept into a grid-level interface.
* Move fairness into `Board.arm`, which does know the click. That makes fairness a property
  of the board instead of a pluggable policy, and puts a search loop inside the class that
  owns the invariants - the worst place for it.
* Keep the seam and recover the click. Chosen. The recovery is total for every grid where
  fairness is a meaningful ask, and where it is ambiguous (2x2 and other degenerate boards,
  where two cells can share a neighbourhood) the placer simply verifies fairness from *all*
  candidate clicks, so the guarantee holds rather than being quietly weakened.

The honest cost of the resolution: `place` is now expensive and fallible, and a "no-guess"
board is a different game - it is decidable end to end, so a loss is always the player's
error. That is a product decision the placer makes explicit rather than a rule the engine
imposes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from itertools import product

from solution import (
    Board,
    CellState,
    FirstClickSafePlacer,
    FixedMinePlacer,
    Game,
    GameStatus,
    MinePlacer,
    MinesweeperError,
    Position,
    RandomMinePlacer,
)

# ---------------------------------------------------------------------------
# Constraints read off a board the way a player reads it
# ---------------------------------------------------------------------------


class UnfairBoardError(MinesweeperError):
    """No layout within the attempt budget could be proved guess-free."""


@dataclass(frozen=True, slots=True)
class Constraint:
    cells: frozenset[Position]
    mines: int


@dataclass(frozen=True, slots=True)
class Deduction:
    safe: frozenset[Position]
    mines: frozenset[Position]
    complete: bool  # False when a component was too large to enumerate exhaustively

    @property
    def guess_required(self) -> bool:
        """A decidable-but-empty deduction is the definition of a forced guess."""
        return self.complete and not self.safe and not self.mines


def read_constraints(board: Board) -> tuple[list[Constraint], set[Position]]:
    """Every open number becomes `hidden neighbours sum to number - flags`."""
    constraints: list[Constraint] = []
    hidden: set[Position] = set()
    for r in range(board.rows):
        for c in range(board.cols):
            cell = board[Position(r, c)]
            if cell.state is CellState.HIDDEN:
                hidden.add(cell.position)
            if cell.state is not CellState.REVEALED or cell.is_mine:
                continue
            unknown = frozenset(
                n.position for n in board.neighbours(cell.position)
                if n.state is CellState.HIDDEN
            )
            flags = sum(1 for n in board.neighbours(cell.position)
                        if n.state is CellState.FLAGGED)
            need = cell.adjacent_mines - flags
            if unknown and 0 <= need <= len(unknown):
                constraints.append(Constraint(unknown, need))
    return constraints, hidden


# ---------------------------------------------------------------------------
# Solver
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Component:
    cells: list[Position]
    constraints: list[Constraint]
    # total mines in this component -> (solution count, per-cell mine count)
    totals: dict[int, tuple[int, list[int]]] = field(default_factory=dict)
    exhausted: bool = True  # False if the enumeration cap was hit


class ConstraintSolver:
    """Exhaustive per-component enumeration plus the global mine counter."""

    def __init__(self, max_component: int = 22, solution_cap: int = 200_000,
                 use_global_count: bool = True) -> None:
        self.max_component = max_component
        self.solution_cap = solution_cap
        self.use_global_count = use_global_count

    # -- public -------------------------------------------------------------

    def deduce(self, board: Board) -> Deduction:
        constraints, hidden = read_constraints(board)
        frontier = {p for con in constraints for p in con.cells}
        sea = sorted(hidden - frontier)
        components = [self._enumerate(comp) for comp in self._split(constraints)]
        complete = all(comp.exhausted for comp in components)

        remaining = board.mine_count - board.flags_placed
        participating: list[set[int]] = []
        sea_ks: set[int] = set()
        if complete and self.use_global_count:
            participating, sea_ks = self._reconcile(components, remaining, len(sea))
            if not sea_ks and components:
                complete = False  # counter and constraints disagree: stay silent, stay sound
        else:
            complete = False
            participating = [set(comp.totals) for comp in components]

        safe: set[Position] = set()
        mines: set[Position] = set()
        for comp, allowed in zip(components, participating or [set(c.totals) for c in components]):
            if not comp.totals:
                continue
            for index, position in enumerate(comp.cells):
                as_mine = sum(comp.totals[t][1][index] for t in allowed if t in comp.totals)
                solutions = sum(comp.totals[t][0] for t in allowed if t in comp.totals)
                if solutions == 0:
                    continue
                if as_mine == 0:
                    safe.add(position)
                elif as_mine == solutions:
                    mines.add(position)
        if sea and sea_ks:
            if sea_ks == {0}:
                safe.update(sea)
            elif sea_ks == {len(sea)}:
                mines.update(sea)
        return Deduction(frozenset(safe), frozenset(mines), complete)

    # -- internals ----------------------------------------------------------

    def _split(self, constraints: list[Constraint]) -> list[list[Constraint]]:
        """Group constraints that share cells: independent groups are solved independently."""
        parent = list(range(len(constraints)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        owner: dict[Position, int] = {}
        for i, con in enumerate(constraints):
            for pos in con.cells:
                if pos in owner:
                    a, b = find(i), find(owner[pos])
                    parent[a] = b
                else:
                    owner[pos] = i
        groups: dict[int, list[Constraint]] = {}
        for i, con in enumerate(constraints):
            groups.setdefault(find(i), []).append(con)
        return list(groups.values())

    def _enumerate(self, constraints: list[Constraint]) -> _Component:
        cells = sorted({p for con in constraints for p in con.cells})
        comp = _Component(cells, constraints)
        if len(cells) > self.max_component:
            comp.exhausted = False
            return comp
        index = {p: i for i, p in enumerate(cells)}
        con_cells = [[index[p] for p in con.cells] for con in constraints]
        need = [con.mines for con in constraints]
        touching: list[list[int]] = [[] for _ in cells]
        for j, members in enumerate(con_cells):
            for i in members:
                touching[i].append(j)
        current = [0] * len(constraints)
        unassigned = [len(members) for members in con_cells]
        assignment = [0] * len(cells)
        found = 0

        def record(total: int) -> None:
            entry = comp.totals.get(total)
            if entry is None:
                entry = (0, [0] * len(cells))
            count, per_cell = entry
            for i, value in enumerate(assignment):
                if value:
                    per_cell[i] += 1
            comp.totals[total] = (count + 1, per_cell)

        def recurse(i: int, mines_so_far: int) -> bool:
            nonlocal found
            if i == len(cells):
                record(mines_so_far)
                found += 1
                return found <= self.solution_cap
            for value in (0, 1):
                for j in touching[i]:
                    current[j] += value
                    unassigned[j] -= 1
                feasible = all(
                    current[j] <= need[j] and current[j] + unassigned[j] >= need[j]
                    for j in touching[i]
                )
                if feasible:
                    assignment[i] = value
                    ok = recurse(i + 1, mines_so_far + value)
                    assignment[i] = 0
                    if not ok:
                        for j in touching[i]:
                            current[j] -= value
                            unassigned[j] += 1
                        return False
                for j in touching[i]:
                    current[j] -= value
                    unassigned[j] += 1
            return True

        if not recurse(0, 0):
            comp.exhausted = False
            comp.totals.clear()
        return comp

    def _reconcile(self, components: list[_Component], remaining: int,
                   sea_size: int) -> tuple[list[set[int]], set[int]]:
        """Keep only component totals that can add up to the mines actually left."""
        reachable: list[set[int]] = [{0}]
        for comp in components:
            reachable.append({s + t for s in reachable[-1] for t in comp.totals})
        suffix: list[set[int]] = [{0}]
        for comp in reversed(components):
            suffix.append({s + t for s in suffix[-1] for t in comp.totals})
        suffix.reverse()  # suffix[i] = sums reachable by components i..end

        def valid(total: int) -> bool:
            return 0 <= remaining - total <= sea_size

        participating: list[set[int]] = []
        for i, comp in enumerate(components):
            others = {a + b for a, b in product(reachable[i], suffix[i + 1])}
            participating.append({t for t in comp.totals if any(valid(o + t) for o in others)})
        sea_ks = {remaining - s for s in reachable[-1] if valid(s)}
        return participating, sea_ks


# ---------------------------------------------------------------------------
# Playing with proofs only
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Outcome:
    won: bool
    moves: int
    stuck_at: str  # "" when the board was finished by proof alone


def autoplay(game: Game, solver: ConstraintSolver) -> Outcome:
    """Reveal only proven-safe cells and flag only proven mines. Never guesses."""
    moves = 0
    while not game.is_over:
        deduction = solver.deduce(game.board)
        acted = False
        for position in sorted(deduction.mines):
            if game.board[position].state is CellState.HIDDEN:
                game.flag(position)
                acted = True
                moves += 1
        for position in sorted(deduction.safe):
            if game.is_over:
                break
            if game.board[position].state is CellState.HIDDEN:
                game.reveal(position)
                acted = True
                moves += 1
                if game.status is GameStatus.LOST:
                    raise AssertionError(f"solver called {position} safe and it was a mine")
        if not acted:
            reason = "undecidable" if deduction.complete else "search truncated"
            return Outcome(False, moves, reason)
    return Outcome(game.status is GameStatus.WON, moves, "")


# ---------------------------------------------------------------------------
# Generating boards that never force a guess
# ---------------------------------------------------------------------------


class NoGuessPlacer(MinePlacer):
    """Decorator: resample until the solver proves the board out from the first click."""

    def __init__(self, inner: MinePlacer, solver: ConstraintSolver | None = None,
                 attempts: int = 200, strict: bool = True) -> None:
        self._inner = FirstClickSafePlacer(inner)
        self._solver = solver or ConstraintSolver()
        self._attempts = attempts
        self._strict = strict
        self.attempts_used = 0
        self.fell_back = False

    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        clicks = self._recover_clicks(rows, cols, safe)
        last: set[Position] = set()
        for attempt in range(1, self._attempts + 1):
            self.attempts_used = attempt
            last = self._inner.place(rows, cols, count, safe)
            if all(self._provable(rows, cols, count, last, click) for click in clicks):
                self.fell_back = False
                return last
        if self._strict:
            raise UnfairBoardError(
                f"no guess-free {rows}x{cols}/{count} layout in {self._attempts} attempts"
            )
        self.fell_back = True
        return last

    def _provable(self, rows: int, cols: int, count: int,
                  mines: set[Position], click: Position) -> bool:
        probe = Game(Board(rows, cols, count, FixedMinePlacer(sorted(mines))))
        probe.reveal(click)
        if probe.is_over:  # a one-click win is trivially guess-free
            return probe.status is GameStatus.WON
        return autoplay(probe, self._solver).won

    @staticmethod
    def _recover_clicks(rows: int, cols: int, safe: frozenset[Position]) -> list[Position]:
        """`place` is told the safe zone, not the click. Invert it; keep every candidate."""
        probe = Board(rows, cols, 0, FixedMinePlacer([]))
        clicks = [
            p for p in sorted(safe)
            if frozenset({p} | {n.position for n in probe.neighbours(p)}) == safe
        ]
        if not clicks:
            raise MinesweeperError(f"safe zone {sorted(safe)} is not a cell neighbourhood")
        return clicks


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

RING = [Position(1, 1), Position(1, 2), Position(1, 3),
        Position(2, 1), Position(2, 3),
        Position(3, 1), Position(3, 2), Position(3, 3)]


def main() -> None:
    solver = ConstraintSolver()

    print("== 1. The solver proves cells without seeing the mines ==")
    game = Game(Board(3, 3, 2, FixedMinePlacer([Position(0, 0), Position(0, 2)])))
    game.reveal(Position(2, 0))
    print(game.board.render())
    deduction = solver.deduce(game.board)
    assert deduction.mines == frozenset({Position(0, 0), Position(0, 2)}), \
        f"both corners are forced mines, got {sorted(deduction.mines)}"
    assert deduction.safe == frozenset({Position(0, 1)}), \
        f"the middle is forced safe, got {sorted(deduction.safe)}"
    assert deduction.complete and not deduction.guess_required
    print(f"  proved mines {sorted(map(str, deduction.mines))} "
          f"and safe {sorted(map(str, deduction.safe))}")

    print("\n== 2. A 1-in-3 corner is decidably undecidable ==")
    fifty = Game(Board(2, 2, 1, FixedMinePlacer([Position(1, 1)])))
    fifty.reveal(Position(0, 0))
    blank = solver.deduce(fifty.board)
    assert blank.safe == frozenset() and blank.mines == frozenset()
    assert blank.complete, "the position was searched exhaustively"
    assert blank.guess_required, "one mine among three cells is a guess, not a deduction"
    outcome = autoplay(fifty, solver)
    assert outcome.won is False and outcome.stuck_at == "undecidable"
    print(f"  autoplay stopped: won={outcome.won}, reason={outcome.stuck_at!r}")

    print("\n== 3. The mine counter settles what the numbers cannot ==")
    # A ring of 8 mines encloses (2,2). No open number ever touches the centre, so local
    # reasoning says nothing about it; only "every mine is accounted for" does.
    walled = Game(Board(5, 5, len(RING), FixedMinePlacer(RING)))
    walled.reveal(Position(0, 0))
    for r in range(5):
        for c in range(5):
            if (r in (0, 4) or c in (0, 4)) and walled.board[Position(r, c)].is_hidden:
                walled.reveal(Position(r, c))
    print(walled.board.render())
    local_only = ConstraintSolver(use_global_count=False).deduce(walled.board)
    assert Position(2, 2) not in local_only.safe, "no constraint mentions the centre"
    counted = solver.deduce(walled.board)
    assert counted.mines == frozenset(RING), "the ring is forced by the numbers"
    proved = autoplay(walled, solver)
    assert proved.won is True, f"autoplay should finish the walled board, got {proved}"
    assert walled.board[Position(2, 2)].state is CellState.REVEALED
    assert walled.board.revealed_safe == walled.board.safe_cells == 17
    print(f"  local reasoning left (2,2) unknown; with the counter autoplay won in "
          f"{proved.moves} proven moves")

    print("\n== 4. NoGuessPlacer: layouts that a player can always reason out ==")
    first = Position(4, 4)
    fair_wins = 0
    for seed in range(6):
        placer = NoGuessPlacer(RandomMinePlacer(random.Random(seed)), solver, attempts=500)
        fair = Game(Board(9, 9, 20, placer))
        fair.reveal(first)
        assert fair.board.mine_count == 20, "fairness must not change the mine count"
        assert not fair.board[first].is_mine
        assert not any(n.is_mine for n in fair.board.neighbours(first)), \
            "the first-click safe zone survives the search"
        result = autoplay(fair, solver)
        assert result.won is True, f"seed {seed} still needed a guess: {result}"
        assert fair.status is GameStatus.WON
        assert fair.board.revealed_safe == fair.board.safe_cells == 61
        fair_wins += 1
        print(f"  seed {seed}: guess-free 9x9/20 layout after {placer.attempts_used} "
              f"attempt(s), won in {result.moves} proven moves")
    assert fair_wins == 6

    print("\n== 5. Ordinary random boards are not fair, and that is the point ==")
    forced_guesses = 0
    for seed in range(20):
        plain = Game(Board(9, 9, 20, FirstClickSafePlacer(RandomMinePlacer(random.Random(seed)))))
        plain.reveal(first)
        if not autoplay(plain, solver).won:
            forced_guesses += 1
    assert forced_guesses == 19, f"expected 19/20 unfair layouts, got {forced_guesses}"
    print(f"  {forced_guesses}/20 random layouts forced a guess at some point, "
          f"which is why the search is worth its cost")

    print("\n== 5b. That cost is real and grows with the board ==")
    big = NoGuessPlacer(RandomMinePlacer(random.Random(0)), solver, attempts=1000)
    intermediate = Game(Board(16, 16, 40, big))
    intermediate.reveal(Position(8, 8))
    assert intermediate.board.mine_count == 40
    assert autoplay(intermediate, solver).won is True
    print(f"  16x16/40 needed {big.attempts_used} sampled layouts, "
          f"each one a fully solved simulation")

    print("\n== 6. Fairness is bounded work, and says so when it fails ==")
    dense = NoGuessPlacer(RandomMinePlacer(random.Random(7)), solver, attempts=3, strict=True)
    try:
        Game(Board(4, 4, 8, dense)).reveal(Position(0, 0))
    except UnfairBoardError as exc:
        print(f"  strict: {type(exc).__name__}: {exc}")
    else:
        raise AssertionError("a dense 4x4 should not be provably fair in 3 attempts")
    assert dense.attempts_used == 3

    lenient = NoGuessPlacer(RandomMinePlacer(random.Random(7)), solver, attempts=3, strict=False)
    degraded = Game(Board(4, 4, 8, lenient))
    degraded.reveal(Position(0, 0))
    assert lenient.fell_back is True, "the lenient placer degrades instead of raising"
    assert degraded.board.mine_count == 8, "a degraded board still has the right mine count"
    assert degraded.status is GameStatus.IN_PROGRESS
    print(f"  lenient: fell back to an ordinary layout with "
          f"{degraded.board.mine_count} mines intact")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
