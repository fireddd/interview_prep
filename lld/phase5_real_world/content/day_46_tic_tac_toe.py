"""
=============================================================================
PROBLEM 12: Tic-Tac-Toe (generalizable to N x N)
=============================================================================

Tic-Tac-Toe is a warm-up LLD that rewards clean separation of concerns: a Board
that only knows about cells and win lines, Players that only know how to pick a
move, and a Game that owns the turn loop and terminal-state detection. Written
well it generalizes to an N x N board with a K-in-a-row win condition for free.

This lesson is fully unattended: instead of reading `input()`, players are
driven by a Strategy (a scripted move list, or a simple rule-based bot), so the
whole game runs deterministically when you execute the file.

=============================================================================
CLARIFYING QUESTIONS (ask these in the interview)
=============================================================================

  - Fixed 3x3 or general N x N? (We build N x N with a K-in-a-row rule; classic
    3x3 is N=3, K=3.)
  - Two human players, human vs bot, bot vs bot? (Pluggable player strategies.)
  - How do you detect a win efficiently? (Incremental counters per row/col/
    diagonal updated on each move — O(1) per move, no full board scan.)
  - What are the terminal states? (WIN for the mover, or DRAW when the board
    fills with no winner.)

=============================================================================
DESIGN
=============================================================================

  Symbol        -> enum for X / O (and EMPTY).
  Board         -> N x N grid; place(), win detection via incremental counters.
  MoveStrategy  -> Strategy: given the board + symbol, return the next (r, c).
                     - ScriptedStrategy: replays a predetermined move list.
                     - FirstAvailableStrategy: simple deterministic bot.
  Player        -> a Symbol + a MoveStrategy.
  Game          -> owns Board + Players; runs the turn loop; reports GameResult.

WIN DETECTION (the interesting bit)
  Naively you rescan the board after every move (O(N^2)). Instead keep, for the
  moving player, a signed counter per row, per column, and for the two diagonals.
  X adds +1, O adds -1. Right after X plays (r, c): if any of the touched
  counters equals +N (or K for the K-in-a-row variant), X just won. This is O(1)
  per move and the standard "how would you scale it" answer.

DESIGN PATTERNS
  Strategy  -> MoveStrategy decouples "how a move is chosen" from the game loop.
  State-ish -> GameStatus (IN_PROGRESS / WIN / DRAW) drives loop termination.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Symbol(Enum):
    EMPTY = " "
    X = "X"
    O = "O"


class GameStatus(Enum):
    IN_PROGRESS = "in_progress"
    WIN = "win"
    DRAW = "draw"


class InvalidMoveError(Exception):
    """Raised when a move is off-board or targets an occupied cell."""


# --- Board -------------------------------------------------------------------

class Board:
    """N x N board with O(1) incremental win detection for a K-in-a-row rule."""

    def __init__(self, size: int = 3, win_len: Optional[int] = None):
        if size < 1:
            raise ValueError("size must be >= 1")
        self.size = size
        self.win_len = win_len or size
        if self.win_len > size:
            raise ValueError("win_len cannot exceed size")
        self._grid = [[Symbol.EMPTY] * size for _ in range(size)]
        self._moves_made = 0
        # Signed counters: X contributes +1, O contributes -1.
        self._row = [0] * size
        self._col = [0] * size
        self._diag = 0        # main diagonal (r == c)
        self._anti = 0        # anti-diagonal (r + c == size - 1)
        # Per-line window trackers are only needed for K < N; for the classic
        # K == N game the whole line must match, which the counters above cover.

    def cell(self, r: int, c: int) -> Symbol:
        return self._grid[r][c]

    def is_full(self) -> bool:
        return self._moves_made == self.size * self.size

    def available_cells(self) -> list:
        return [(r, c) for r in range(self.size)
                for c in range(self.size) if self._grid[r][c] == Symbol.EMPTY]

    def place(self, r: int, c: int, symbol: Symbol) -> bool:
        """Place `symbol` at (r, c). Return True if this move wins the game."""
        if not (0 <= r < self.size and 0 <= c < self.size):
            raise InvalidMoveError(f"({r},{c}) is off the {self.size}x{self.size} board")
        if self._grid[r][c] != Symbol.EMPTY:
            raise InvalidMoveError(f"({r},{c}) is already occupied by {self._grid[r][c].value!r}")
        self._grid[r][c] = symbol
        self._moves_made += 1

        delta = 1 if symbol == Symbol.X else -1
        target = self.win_len if symbol == Symbol.X else -self.win_len

        self._row[r] += delta
        self._col[c] += delta
        if r == c:
            self._diag += delta
        if r + c == self.size - 1:
            self._anti += delta

        # For the classic K == N case, a full row/col/diagonal is a win.
        if self.win_len == self.size:
            if (self._row[r] == target or self._col[c] == target
                    or self._diag == target or self._anti == target):
                return True
            return False

        # General K < N: scan the four lines through (r, c) for a K-run.
        return self._has_k_run(r, c, symbol)

    def _has_k_run(self, r: int, c: int, symbol: Symbol) -> bool:
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            count = 1
            for sign in (1, -1):
                rr, cc = r + dr * sign, c + dc * sign
                while (0 <= rr < self.size and 0 <= cc < self.size
                       and self._grid[rr][cc] == symbol):
                    count += 1
                    rr += dr * sign
                    cc += dc * sign
            if count >= self.win_len:
                return True
        return False

    def render(self) -> str:
        sep = "\n" + "---+" * (self.size - 1) + "---\n"
        rows = []
        for row in self._grid:
            rows.append(" " + " | ".join(cell.value for cell in row) + " ")
        return sep.join(rows)


# --- Move strategies ---------------------------------------------------------

class MoveStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    How a player chooses a move is the one thing that varies — a human typing at
    a prompt, a trivial bot, a minimax AI, or a fixed script. The game engine
    cares about none of that: it only needs "given this board, where do you play?"
    Bake input() into Game and you've welded the rules to the console, which also
    makes the engine untestable — you'd have to stub stdin to play a single game.
    Behind this interface Game just calls next_move(board, symbol), so a human and
    a bot are interchangeable, and ScriptedStrategy below makes an entire game
    DETERMINISTIC: you replay a fixed move list and assert the winner, no I/O
    involved. That testability is the real payoff, not just AI extensibility.
    """

    @abstractmethod
    def next_move(self, board: Board, symbol: Symbol) -> tuple:
        """Return (row, col) for the next move."""
        raise NotImplementedError


class ScriptedStrategy(MoveStrategy):
    """Replays a fixed list of (r, c) moves — deterministic, for demos/tests."""

    def __init__(self, moves: list):
        self._moves = list(moves)
        self._i = 0

    def next_move(self, board: Board, symbol: Symbol) -> tuple:
        if self._i >= len(self._moves):
            raise InvalidMoveError(f"{symbol.value} ran out of scripted moves")
        move = self._moves[self._i]
        self._i += 1
        return move


class FirstAvailableStrategy(MoveStrategy):
    """Deterministic bot: take the first free cell in row-major order."""

    def next_move(self, board: Board, symbol: Symbol) -> tuple:
        cells = board.available_cells()
        if not cells:
            raise InvalidMoveError("no available cells")
        return cells[0]


# --- Player and Game ---------------------------------------------------------

@dataclass
class Player:
    name: str
    symbol: Symbol
    strategy: MoveStrategy


@dataclass
class GameResult:
    status: GameStatus
    winner: Optional[Player]
    moves: int


class Game:
    """Owns the board and turn loop. X always moves first."""

    def __init__(self, player_x: Player, player_o: Player,
                 size: int = 3, win_len: Optional[int] = None):
        assert player_x.symbol == Symbol.X and player_o.symbol == Symbol.O
        self.board = Board(size, win_len)
        self._players = [player_x, player_o]
        self._turn = 0

    def play(self, verbose: bool = True) -> GameResult:
        if verbose:
            print(self.board.render())
        while True:
            player = self._players[self._turn % 2]
            r, c = player.strategy.next_move(self.board, player.symbol)
            won = self.board.place(r, c, player.symbol)
            self._turn += 1
            if verbose:
                print(f"\n{player.name} ({player.symbol.value}) -> ({r},{c})")
                print(self.board.render())
            if won:
                return GameResult(GameStatus.WIN, player, self._turn)
            if self.board.is_full():
                return GameResult(GameStatus.DRAW, None, self._turn)


# =============================================================================
# DEMO
# =============================================================================

def _print_result(result: GameResult) -> None:
    if result.status == GameStatus.WIN:
        print(f"\n>> {result.winner.name} ({result.winner.symbol.value}) "
              f"wins in {result.moves} moves!")
    else:
        print(f"\n>> Draw after {result.moves} moves.")


if __name__ == "__main__":
    print("=== Tic-Tac-Toe LLD Demo ===")

    # --- Game 1: X wins on the top row (a scripted win) ---
    print("\n" + "=" * 40)
    print("GAME 1: X wins across the top row")
    print("=" * 40)
    #   X | X | X
    #   O | O | .
    #   . | . | .
    x1 = Player("Alice", Symbol.X, ScriptedStrategy([(0, 0), (0, 1), (0, 2)]))
    o1 = Player("Bob", Symbol.O, ScriptedStrategy([(1, 0), (1, 1)]))
    result1 = Game(x1, o1).play()
    _print_result(result1)
    assert result1.status == GameStatus.WIN and result1.winner.name == "Alice"
    assert result1.moves == 5

    # --- Game 2: a full board that ends in a draw ---
    print("\n" + "=" * 40)
    print("GAME 2: a drawn game (board fills, no winner)")
    print("=" * 40)
    #   X | O | X
    #   X | O | O
    #   O | X | X
    x_moves = [(0, 0), (0, 2), (1, 0), (2, 1), (2, 2)]
    o_moves = [(0, 1), (1, 1), (1, 2), (2, 0)]
    x2 = Player("Alice", Symbol.X, ScriptedStrategy(x_moves))
    o2 = Player("Bob", Symbol.O, ScriptedStrategy(o_moves))
    result2 = Game(x2, o2).play()
    _print_result(result2)
    assert result2.status == GameStatus.DRAW
    assert result2.moves == 9

    # --- Game 3: bot vs bot on a 4x4 board, win_len=3 (generalization) ---
    print("\n" + "=" * 40)
    print("GAME 3: bot vs bot, 4x4 board, 3-in-a-row to win")
    print("=" * 40)
    xb = Player("BotX", Symbol.X, FirstAvailableStrategy())
    ob = Player("BotO", Symbol.O, ScriptedStrategy([(1, 0), (1, 1), (1, 2), (1, 3), (3, 3)]))
    result3 = Game(xb, ob, size=4, win_len=3).play()
    _print_result(result3)
    # BotX takes (0,0),(0,1),(0,2) on its first three turns -> 3-in-a-row win.
    assert result3.status == GameStatus.WIN and result3.winner.name == "BotX"

    print("\nAll assertions passed.")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: make the move policy pluggable
#   (scripted list vs rule-based bot)
#   https://refactoring.guru/design-patterns/strategy
# - Wikipedia -- Minimax: the optimal game-tree bot, the next step up
#   from a first-available strategy
#   https://en.wikipedia.org/wiki/Minimax
# =============================================================================
