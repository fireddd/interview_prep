"""Tic Tac Toe generalised to an N x N board.

Central abstraction: `Board`, which keeps signed occupancy counters per row, column and
diagonal so that `place()` decides the winner in O(1) instead of rescanning the grid.
Players are pluggable via the `PlayerStrategy` interface (scripted, random, minimax with
alpha-beta), so "make the bot smarter" is a new class rather than an edit.
Patterns: Strategy (move selection), Command-ish move history with undo (used by search),
Value Object (`Move`), State enum for the game lifecycle.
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


class TicTacToeError(Exception):
    """Base class for every rule violation in this module."""


class OutOfBoundsError(TicTacToeError):
    """The requested cell is not on the board."""


class CellOccupiedError(TicTacToeError):
    """The requested cell already holds a mark."""


class GameOverError(TicTacToeError):
    """A move was attempted after the game reached a terminal state."""


class NoLegalMoveError(TicTacToeError):
    """A strategy could not produce a move."""


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


class Mark(Enum):
    X = "X"
    O = "O"

    @property
    def opponent(self) -> Mark:
        return Mark.O if self is Mark.X else Mark.X


@dataclass(frozen=True, slots=True)
class Move:
    row: int
    col: int

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"({self.row},{self.col})"


class GameState(Enum):
    IN_PROGRESS = "in_progress"
    WIN = "win"
    DRAW = "draw"


# ---------------------------------------------------------------------------
# Board: the O(1) incremental win check lives here
# ---------------------------------------------------------------------------


class Board:
    """N x N grid with signed line counters.

    X contributes +1 to every line it touches, O contributes -1. A line is won exactly when
    its counter reaches +n or -n, so `place` never scans the grid: four counter bumps and
    four comparisons, regardless of n.
    """

    __slots__ = ("n", "_cells", "_rows", "_cols", "_diag", "_anti", "_history", "_winner")

    def __init__(self, n: int = 3) -> None:
        if n < 3:
            raise ValueError("board size must be at least 3")
        self.n = n
        self._cells: list[list[Mark | None]] = [[None] * n for _ in range(n)]
        self._rows = [0] * n
        self._cols = [0] * n
        self._diag = 0
        self._anti = 0
        self._history: list[tuple[Move, Mark]] = []
        self._winner: Mark | None = None

    # -- queries ------------------------------------------------------------

    def __getitem__(self, pos: tuple[int, int]) -> Mark | None:
        row, col = pos
        self._require_in_bounds(row, col)
        return self._cells[row][col]

    @property
    def winner(self) -> Mark | None:
        return self._winner

    @property
    def move_count(self) -> int:
        return len(self._history)

    @property
    def history(self) -> tuple[tuple[Move, Mark], ...]:
        return tuple(self._history)

    @property
    def is_full(self) -> bool:
        return len(self._history) == self.n * self.n

    @property
    def state(self) -> GameState:
        if self._winner is not None:
            return GameState.WIN
        return GameState.DRAW if self.is_full else GameState.IN_PROGRESS

    def legal_moves(self) -> Iterator[Move]:
        for r in range(self.n):
            for c in range(self.n):
                if self._cells[r][c] is None:
                    yield Move(r, c)

    def render(self) -> str:
        sep = "\n" + "-" * (4 * self.n - 1) + "\n"
        return sep.join(
            " " + " | ".join(cell.value if cell else " " for cell in row) for row in self._cells
        )

    # -- mutation -----------------------------------------------------------

    def place(self, move: Move, mark: Mark) -> GameState:
        if self.state is not GameState.IN_PROGRESS:
            raise GameOverError("game already finished")
        self._require_in_bounds(move.row, move.col)
        if self._cells[move.row][move.col] is not None:
            raise CellOccupiedError(f"cell {move} is taken")

        delta = 1 if mark is Mark.X else -1
        self._cells[move.row][move.col] = mark
        self._rows[move.row] += delta
        self._cols[move.col] += delta
        if move.row == move.col:
            self._diag += delta
        if move.row + move.col == self.n - 1:
            self._anti += delta
        self._history.append((move, mark))

        lines = (self._rows[move.row], self._cols[move.col], self._diag, self._anti)
        if any(abs(total) == self.n for total in lines):
            self._winner = mark
        return self.state

    def undo(self) -> tuple[Move, Mark]:
        """Reverse the last placement. Used by the minimax search, not by the game loop."""
        if not self._history:
            raise TicTacToeError("nothing to undo")
        move, mark = self._history.pop()
        delta = -1 if mark is Mark.X else 1
        self._cells[move.row][move.col] = None
        self._rows[move.row] += delta
        self._cols[move.col] += delta
        if move.row == move.col:
            self._diag += delta
        if move.row + move.col == self.n - 1:
            self._anti += delta
        self._winner = None
        return move, mark

    def _require_in_bounds(self, row: int, col: int) -> None:
        if not (0 <= row < self.n and 0 <= col < self.n):
            raise OutOfBoundsError(f"({row},{col}) is outside a {self.n}x{self.n} board")


# ---------------------------------------------------------------------------
# Strategy seam: how a player picks a move
# ---------------------------------------------------------------------------


class PlayerStrategy(ABC):
    """Everything that varies between a human, a bot and a replay lives behind this."""

    @abstractmethod
    def choose_move(self, board: Board, mark: Mark) -> Move: ...


class ScriptedStrategy(PlayerStrategy):
    """Stands in for a human at a keyboard: the moves are supplied up front.

    Real UIs implement the same interface and block on input; the game loop cannot tell.
    """

    def __init__(self, moves: Sequence[Move]) -> None:
        self._queue = list(moves)

    def choose_move(self, board: Board, mark: Mark) -> Move:
        if not self._queue:
            raise NoLegalMoveError("script exhausted")
        return self._queue.pop(0)


class RandomStrategy(PlayerStrategy):
    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def choose_move(self, board: Board, mark: Mark) -> Move:
        options = list(board.legal_moves())
        if not options:
            raise NoLegalMoveError("board is full")
        return self._rng.choice(options)


class MinimaxStrategy(PlayerStrategy):
    """Alpha-beta search over the exact game tree, depth-limited for large boards.

    Depth is subtracted from the score so the bot prefers a win in two over a win in four,
    which is what makes it look like it is playing to win rather than merely not losing.
    """

    def __init__(self, max_depth: int = 9) -> None:
        self._max_depth = max_depth

    def choose_move(self, board: Board, mark: Mark) -> Move:
        alpha, beta = float("-inf"), float("inf")
        best: Move | None = None
        for move in list(board.legal_moves()):
            board.place(move, mark)
            score = -self._negamax(board, mark.opponent, 1, -beta, -alpha)
            board.undo()
            if best is None or score > alpha:
                alpha, best = score, move
        if best is None:
            raise NoLegalMoveError("board is full")
        return best

    def _negamax(self, board: Board, to_move: Mark, depth: int, alpha: float, beta: float) -> float:
        winner = board.winner
        if winner is not None:
            # The side that just moved won, so the side to move is losing.
            return -(100 - depth)
        if board.is_full or depth >= self._max_depth:
            return 0.0
        best = float("-inf")
        for move in list(board.legal_moves()):
            board.place(move, to_move)
            score = -self._negamax(board, to_move.opponent, depth + 1, -beta, -alpha)
            board.undo()
            best = max(best, score)
            alpha = max(alpha, score)
            if alpha >= beta:
                break
        return best


# ---------------------------------------------------------------------------
# Players and the turn loop
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Player:
    name: str
    mark: Mark
    strategy: PlayerStrategy


@dataclass(frozen=True, slots=True)
class GameResult:
    state: GameState
    winner: Player | None
    moves: tuple[tuple[Move, Mark], ...]


class Game:
    """Owns the turn order and nothing else. Rules live in `Board`, choices in strategies."""

    def __init__(self, board: Board, players: Sequence[Player]) -> None:
        if len(players) != 2 or players[0].mark is players[1].mark:
            raise ValueError("need exactly two players with distinct marks")
        self._board = board
        self._players = tuple(players)
        self._turn = 0

    @property
    def board(self) -> Board:
        return self._board

    @property
    def current_player(self) -> Player:
        return self._players[self._turn % 2]

    def play_turn(self) -> GameState:
        player = self.current_player
        move = player.strategy.choose_move(self._board, player.mark)
        state = self._board.place(move, player.mark)
        self._turn += 1
        return state

    def play(self) -> GameResult:
        while self._board.state is GameState.IN_PROGRESS:
            self.play_turn()
        winner = None
        if self._board.winner is not None:
            winner = next(p for p in self._players if p.mark is self._board.winner)
        return GameResult(self._board.state, winner, self._board.history)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    print("== 1. Scripted 3x3 game, X takes the main diagonal ==")
    board = Board(3)
    x_moves = [Move(0, 0), Move(1, 1), Move(2, 2)]
    o_moves = [Move(0, 1), Move(0, 2)]
    game = Game(
        board,
        [
            Player("Ada", Mark.X, ScriptedStrategy(x_moves)),
            Player("Linus", Mark.O, ScriptedStrategy(o_moves)),
        ],
    )
    result = game.play()
    print(board.render())
    print(f"state={result.state.value} winner={result.winner.name} in {len(result.moves)} moves")
    assert result.state is GameState.WIN and result.winner is not None
    assert result.winner.mark is Mark.X

    print("\n== 2. The win check is O(1): a 12x12 column win costs four counter bumps ==")
    big = Board(12)
    for row in range(12):
        if row:
            big.place(Move(row - 1, 5), Mark.O)  # O trails harmlessly one column over
        state = big.place(Move(row, 4), Mark.X)
    assert state is GameState.WIN and big.winner is Mark.X, "column win not detected"
    print(f"12x12 board: X won on column 4 after {big.move_count} total placements")

    print("\n== 3. Minimax never loses: bot (O) vs seeded random (X), 20 games ==")
    losses = 0
    for seed in range(20):
        b = Board(3)
        g = Game(
            b,
            [
                Player("Chaos", Mark.X, RandomStrategy(random.Random(seed))),
                Player("Bot", Mark.O, MinimaxStrategy()),
            ],
        )
        outcome = g.play()
        if outcome.winner is not None and outcome.winner.mark is Mark.X:
            losses += 1
    print(f"bot losses across 20 games: {losses}")
    assert losses == 0, "a perfect player must never lose at 3x3"

    print("\n== 4. Minimax blocks an immediate threat ==")
    b = Board(3)
    b.place(Move(0, 0), Mark.X)
    b.place(Move(1, 1), Mark.O)
    b.place(Move(0, 1), Mark.X)  # X threatens (0,2)
    blocked = MinimaxStrategy().choose_move(b, Mark.O)
    print(f"O to move, X threatening the top row -> O plays {blocked}")
    assert blocked == Move(0, 2), "minimax must block the winning square"

    print("\n== 5. Rule violations raise specific errors ==")
    b = Board(3)
    b.place(Move(1, 1), Mark.X)
    for label, thunk, expected in [
        ("occupied cell", lambda: b.place(Move(1, 1), Mark.O), CellOccupiedError),
        ("off board", lambda: b.place(Move(3, 0), Mark.O), OutOfBoundsError),
    ]:
        try:
            thunk()
        except expected as exc:
            print(f"{label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} should have raised {expected.__name__}")

    print("\n== 6. A drawn board is terminal, and further moves are rejected ==")
    drawn = Board(3)
    script = [(0, 0), (0, 1), (0, 2), (1, 1), (1, 0), (1, 2), (2, 1), (2, 0), (2, 2)]
    marks = [Mark.X, Mark.O]
    for i, (r, c) in enumerate(script):
        drawn.place(Move(r, c), marks[i % 2])
    assert drawn.state is GameState.DRAW and drawn.winner is None
    print(f"filled board -> {drawn.state.value}")
    drawn.undo()
    assert drawn.state is GameState.IN_PROGRESS, "undo must reopen the game"
    drawn.place(Move(2, 2), Mark.X)
    try:
        drawn.place(Move(2, 2), Mark.O)
    except (GameOverError, CellOccupiedError) as exc:
        print(f"move after the board closed: {type(exc).__name__}: {exc}")

    print("\nAll tic-tac-toe invariants held.")


if __name__ == "__main__":
    demo()
