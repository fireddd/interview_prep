"""Minesweeper: mine placement, flood-fill reveal, flagging and win/lose detection.

Central abstraction: `Board`, which owns the grid and the only two interesting algorithms -
an iterative flood fill that opens a whole empty region in one click, and the safe-cell counter
that decides a win without rescanning. Mine layout is a `MinePlacer` strategy, and first-click
safety is a decorator over any placer rather than a special case inside the board.
Patterns: Strategy (mine placement), Decorator (`FirstClickSafePlacer`), State enum for the
game lifecycle, Value Object (`Position`), injected clock for a testable timer.
"""

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MinesweeperError(Exception):
    """Base class for rule violations."""


class OutOfBoundsError(MinesweeperError):
    """The position is not on the grid."""


class GameOverError(MinesweeperError):
    """An action was attempted after the game ended."""


class TooManyMinesError(MinesweeperError):
    """More mines were requested than the grid can hold, given the safe zone."""


class CellNotRevealableError(MinesweeperError):
    """The cell is flagged or already open, so revealing it is a no-op the caller should know about."""


# ---------------------------------------------------------------------------
# Value objects and state
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class Position:
    row: int
    col: int

    def __str__(self) -> str:
        return f"({self.row},{self.col})"


class CellState(Enum):
    HIDDEN = "hidden"
    REVEALED = "revealed"
    FLAGGED = "flagged"


class GameStatus(Enum):
    READY = "ready"  # mines are not placed until the first click
    IN_PROGRESS = "in_progress"
    WON = "won"
    LOST = "lost"


class Difficulty(Enum):
    BEGINNER = (9, 9, 10)
    INTERMEDIATE = (16, 16, 40)
    EXPERT = (16, 30, 99)

    @property
    def rows(self) -> int:
        return self.value[0]

    @property
    def cols(self) -> int:
        return self.value[1]

    @property
    def mines(self) -> int:
        return self.value[2]


@dataclass(slots=True)
class Cell:
    position: Position
    is_mine: bool = False
    adjacent_mines: int = 0
    state: CellState = CellState.HIDDEN

    @property
    def is_hidden(self) -> bool:
        return self.state is CellState.HIDDEN


# ---------------------------------------------------------------------------
# Strategy: where the mines go
# ---------------------------------------------------------------------------


class MinePlacer(ABC):
    """The seam. Random for play, fixed for tests and daily puzzles, decorated for fairness."""

    @abstractmethod
    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        ...


class RandomMinePlacer(MinePlacer):
    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        candidates = [Position(r, c) for r in range(rows) for c in range(cols)
                      if Position(r, c) not in safe]
        if count > len(candidates):
            raise TooManyMinesError(
                f"{count} mines will not fit in {len(candidates)} eligible cells"
            )
        return set(self._rng.sample(candidates, count))


class FixedMinePlacer(MinePlacer):
    """Reproduces an exact layout: how you write a regression test for a reported board."""

    def __init__(self, mines: Sequence[Position]) -> None:
        self._mines = set(mines)

    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        for mine in self._mines:
            if not (0 <= mine.row < rows and 0 <= mine.col < cols):
                raise OutOfBoundsError(f"fixed mine {mine} is off a {rows}x{cols} grid")
        return set(self._mines)


class FirstClickSafePlacer(MinePlacer):
    """Decorator: wrap any placer so the first click always opens an empty region.

    Relocating the offenders rather than resampling keeps the mine count exact and terminates
    in one pass, which matters on dense expert boards where resampling can retry for a while.
    """

    def __init__(self, inner: MinePlacer) -> None:
        self._inner = inner

    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        mines = self._inner.place(rows, cols, count, safe)
        offenders = mines & safe
        if not offenders:
            return mines
        free = [
            Position(r, c)
            for r in range(rows)
            for c in range(cols)
            if Position(r, c) not in mines and Position(r, c) not in safe
        ]
        if len(free) < len(offenders):
            raise TooManyMinesError("cannot relocate mines out of the safe zone")
        mines -= offenders
        mines.update(free[: len(offenders)])
        return mines


# ---------------------------------------------------------------------------
# Board: grid, flood fill, and the counters that decide the game
# ---------------------------------------------------------------------------

NEIGHBOUR_OFFSETS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


class Board:
    def __init__(self, rows: int, cols: int, mine_count: int, placer: MinePlacer) -> None:
        if rows < 1 or cols < 1:
            raise MinesweeperError("grid must have at least one cell")
        if mine_count >= rows * cols:
            raise TooManyMinesError(f"{mine_count} mines do not fit in {rows * cols} cells")
        self.rows, self.cols, self.mine_count = rows, cols, mine_count
        self._placer = placer
        self._grid = [[Cell(Position(r, c)) for c in range(cols)] for r in range(rows)]
        self._mines_placed = False
        self._revealed_safe = 0
        self._flags = 0

    # -- queries ------------------------------------------------------------

    def __getitem__(self, position: Position) -> Cell:
        self._require_in_bounds(position)
        return self._grid[position.row][position.col]

    @property
    def safe_cells(self) -> int:
        return self.rows * self.cols - self.mine_count

    @property
    def revealed_safe(self) -> int:
        return self._revealed_safe

    @property
    def flags_placed(self) -> int:
        return self._flags

    @property
    def mines_remaining(self) -> int:
        """What the counter in the corner shows: mines minus flags, however wrong the flags are."""
        return self.mine_count - self._flags

    @property
    def all_safe_revealed(self) -> bool:
        return self._revealed_safe == self.safe_cells

    def neighbours(self, position: Position) -> Iterator[Cell]:
        for dr, dc in NEIGHBOUR_OFFSETS:
            r, c = position.row + dr, position.col + dc
            if 0 <= r < self.rows and 0 <= c < self.cols:
                yield self._grid[r][c]

    def mines(self) -> Iterator[Cell]:
        return (cell for row in self._grid for cell in row if cell.is_mine)

    def render(self, reveal_all: bool = False) -> str:
        lines = []
        for row in self._grid:
            chars = []
            for cell in row:
                if cell.state is CellState.FLAGGED and not reveal_all:
                    chars.append("F")
                elif cell.state is CellState.REVEALED or reveal_all:
                    if cell.is_mine:
                        chars.append("*")
                    else:
                        chars.append(str(cell.adjacent_mines) if cell.adjacent_mines else ".")
                else:
                    chars.append("#")
            lines.append(" ".join(chars))
        return "\n".join(lines)

    # -- mutation -----------------------------------------------------------

    def arm(self, first_click: Position) -> None:
        """Deferred placement: mines are laid after the first click, never before."""
        if self._mines_placed:
            return
        safe = frozenset({first_click} | {c.position for c in self.neighbours(first_click)})
        for mine in self._placer.place(self.rows, self.cols, self.mine_count, safe):
            self[mine].is_mine = True
        for row in self._grid:
            for cell in row:
                if not cell.is_mine:
                    cell.adjacent_mines = sum(1 for n in self.neighbours(cell.position) if n.is_mine)
        self.mine_count = sum(1 for _ in self.mines())
        self._mines_placed = True

    def toggle_flag(self, position: Position) -> CellState:
        cell = self[position]
        if cell.state is CellState.REVEALED:
            raise CellNotRevealableError(f"{position} is already open")
        cell.state = CellState.HIDDEN if cell.state is CellState.FLAGGED else CellState.FLAGGED
        self._flags += 1 if cell.state is CellState.FLAGGED else -1
        return cell.state

    def reveal(self, position: Position) -> tuple[list[Cell], bool]:
        """Flood fill from `position`. Returns the cells opened and whether a mine was hit.

        Iterative on purpose: a 16x30 expert board can cascade through 400 cells, and the
        recursive version is both slower and a stack-depth question nobody wants to answer.
        """
        cell = self[position]
        if cell.state is not CellState.HIDDEN:
            raise CellNotRevealableError(f"{position} is {cell.state.value}")
        if cell.is_mine:
            cell.state = CellState.REVEALED
            return [cell], True

        opened: list[Cell] = []
        stack = [cell]
        seen = {position}
        while stack:
            current = stack.pop()
            if current.state is not CellState.HIDDEN:
                continue
            current.state = CellState.REVEALED
            self._revealed_safe += 1
            opened.append(current)
            if current.adjacent_mines:
                continue  # numbered cells stop the cascade
            for neighbour in self.neighbours(current.position):
                if neighbour.position not in seen and neighbour.is_hidden and not neighbour.is_mine:
                    seen.add(neighbour.position)
                    stack.append(neighbour)
        return opened, False

    def _require_in_bounds(self, position: Position) -> None:
        if not (0 <= position.row < self.rows and 0 <= position.col < self.cols):
            raise OutOfBoundsError(f"{position} is off a {self.rows}x{self.cols} grid")


# ---------------------------------------------------------------------------
# Game: lifecycle, timer, and the chord convenience
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Game:
    board: Board
    clock: Callable[[], float] = time.monotonic
    status: GameStatus = GameStatus.READY
    _started_at: float | None = field(default=None, repr=False)
    _ended_at: float | None = field(default=None, repr=False)

    @classmethod
    def new(cls, difficulty: Difficulty, placer: MinePlacer,
            clock: Callable[[], float] = time.monotonic) -> Game:
        board = Board(difficulty.rows, difficulty.cols, difficulty.mines, placer)
        return cls(board, clock)

    @property
    def is_over(self) -> bool:
        return self.status in (GameStatus.WON, GameStatus.LOST)

    @property
    def elapsed(self) -> float:
        if self._started_at is None:
            return 0.0
        return (self._ended_at or self.clock()) - self._started_at

    def flag(self, position: Position) -> CellState:
        self._require_live()
        return self.board.toggle_flag(position)

    def reveal(self, position: Position) -> list[Cell]:
        self._require_live()
        if self.status is GameStatus.READY:
            self.board.arm(position)
            self.status = GameStatus.IN_PROGRESS
            self._started_at = self.clock()
        opened, hit_mine = self.board.reveal(position)
        if hit_mine:
            self._finish(GameStatus.LOST)
        elif self.board.all_safe_revealed:
            self._finish(GameStatus.WON)
        return opened

    def chord(self, position: Position) -> list[Cell]:
        """Open every hidden neighbour when the flags around an open number already match it.

        Pure convenience built on `reveal` - it adds speed for the player and no new rules.
        """
        self._require_live()
        cell = self.board[position]
        if cell.state is not CellState.REVEALED or not cell.adjacent_mines:
            raise CellNotRevealableError(f"{position} is not an open numbered cell")
        flags = sum(1 for n in self.board.neighbours(position) if n.state is CellState.FLAGGED)
        if flags != cell.adjacent_mines:
            return []
        opened: list[Cell] = []
        for neighbour in list(self.board.neighbours(position)):
            if neighbour.is_hidden:
                opened.extend(self.reveal(neighbour.position))
                if self.is_over:
                    break
        return opened

    def _finish(self, status: GameStatus) -> None:
        self.status = status
        self._ended_at = self.clock()
        if status is GameStatus.LOST:
            for mine in self.board.mines():
                mine.state = CellState.REVEALED

    def _require_live(self) -> None:
        if self.is_over:
            raise GameOverError(f"game is {self.status.value}")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Injected instead of `time.monotonic` so the timer assertions are exact."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def demo() -> None:
    print("== 1. A fixed layout gives a reproducible board ==")
    mines = [Position(0, 4), Position(2, 2), Position(4, 0)]
    clock = FakeClock()
    game = Game(Board(5, 5, len(mines), FixedMinePlacer(mines)), clock)
    game.reveal(Position(0, 0))
    print(game.board.render(reveal_all=True))
    assert game.board[Position(1, 1)].adjacent_mines == 1, "one mine touches (1,1)"
    assert game.board[Position(3, 3)].adjacent_mines == 1
    assert game.board[Position(0, 0)].adjacent_mines == 0

    print("\n== 2. Flood fill opens a whole empty region from one click ==")
    fresh = Game(Board(5, 5, len(mines), FixedMinePlacer(mines)), FakeClock())
    opened = fresh.reveal(Position(0, 0))
    print(fresh.board.render())
    print(f"one click opened {len(opened)} cells; "
          f"{fresh.board.safe_cells - fresh.board.revealed_safe} safe cells still hidden")
    assert len(opened) > 1, "a zero cell must cascade"
    assert all(c.state is CellState.REVEALED for c in opened)
    assert all(not c.is_mine for c in opened), "the cascade must never open a mine"

    print("\n== 3. Flags block reveals and drive the corner counter ==")
    print(f"  counter before flagging: {fresh.board.mines_remaining}")
    fresh.flag(Position(2, 2))
    fresh.flag(Position(0, 4))
    print(f"  counter after two flags: {fresh.board.mines_remaining}")
    assert fresh.board.mines_remaining == 1
    try:
        fresh.reveal(Position(2, 2))
    except CellNotRevealableError as exc:
        print(f"  clicking a flagged cell: {type(exc).__name__}: {exc}")
    fresh.flag(Position(2, 2))  # toggling back
    assert fresh.board[Position(2, 2)].state is CellState.HIDDEN
    assert fresh.board.mines_remaining == 2

    print("\n== 4. Chording opens the neighbours of a satisfied number ==")
    chord_game = Game(Board(3, 3, 2, FixedMinePlacer([Position(0, 0), Position(0, 2)])),
                      FakeClock())
    chord_game.reveal(Position(2, 0))  # cascades up to the numbered row, leaving (0,1) hidden
    chord_game.flag(Position(0, 0))
    chord_game.flag(Position(0, 2))
    before = chord_game.board.revealed_safe
    assert chord_game.board[Position(0, 1)].is_hidden
    chord_game.chord(Position(1, 1))
    print(f"  chord on (1,1): both mines flagged, so it opened "
          f"{chord_game.board.revealed_safe - before} more cell(s)")
    assert chord_game.status is GameStatus.WON, "chording finished the board"

    print("\n== 5. Hitting a mine ends the game and exposes every mine ==")
    doomed = Game(Board(5, 5, len(mines), FixedMinePlacer(mines)), clock)
    doomed.reveal(Position(0, 0))
    doomed.reveal(Position(2, 2))
    print(f"  status={doomed.status.value}, elapsed={doomed.elapsed:.1f} fake seconds")
    assert doomed.status is GameStatus.LOST
    assert all(m.state is CellState.REVEALED for m in doomed.board.mines())
    for label, action in (("reveal", lambda: doomed.reveal(Position(4, 4))),
                          ("flag", lambda: doomed.flag(Position(4, 4)))):
        try:
            action()
        except GameOverError as exc:
            print(f"  {label} after the end: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} must be refused after the game ends")

    print("\n== 6. Revealing every safe cell wins, and flags are not required ==")
    winner = Game(Board(4, 4, 2, FixedMinePlacer([Position(0, 0), Position(3, 3)])), FakeClock())
    winner.reveal(Position(0, 2))
    for r in range(4):
        for c in range(4):
            pos = Position(r, c)
            if winner.board[pos].is_hidden and not winner.board[pos].is_mine:
                winner.reveal(pos)
    print(f"  revealed {winner.board.revealed_safe}/{winner.board.safe_cells} safe cells "
          f"-> {winner.status.value} with {winner.board.flags_placed} flags placed")
    assert winner.status is GameStatus.WON and winner.board.flags_placed == 0

    print("\n== 7. The first click is always safe, on 50 seeded expert boards ==")
    for seed in range(50):
        placer = FirstClickSafePlacer(RandomMinePlacer(random.Random(seed)))
        expert = Game.new(Difficulty.EXPERT, placer, FakeClock())
        first = Position(seed % Difficulty.EXPERT.rows, (seed * 7) % Difficulty.EXPERT.cols)
        opened = expert.reveal(first)
        assert expert.status is GameStatus.IN_PROGRESS, "the first click must never lose"
        assert len(opened) > 1, "first click opens a region, so its neighbours are clear too"
        assert expert.board.mine_count == Difficulty.EXPERT.mines, "relocation preserved the count"
    print("  50/50 expert boards opened a region on the first click, mine counts intact")

    print("\n== 8. Impossible configurations are rejected ==")
    for label, thunk in (
        ("more mines than cells", lambda: Board(2, 2, 4, FixedMinePlacer([]))),
        ("mines will not fit around the safe zone",
         lambda: Board(3, 3, 8, RandomMinePlacer(random.Random(1))).arm(Position(1, 1))),
    ):
        try:
            thunk()
        except TooManyMinesError as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} should have raised")

    print("\nAll minesweeper invariants held.")


if __name__ == "__main__":
    demo()
