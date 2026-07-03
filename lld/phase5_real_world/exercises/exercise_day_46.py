"""
Phase 5, Problem 12: Tic-Tac-Toe
Key Patterns: Strategy (player moves), State-ish (game status)

Design a Tic-Tac-Toe engine that:
- Supports an N x N board with a K-in-a-row win rule
- Detects a win in O(1) per move using incremental line counters
- Detects a draw when the board fills with no winner

============================================================================
QUIZ
============================================================================
Q1: A naive win check rescans the whole board after each move. What is its cost?
    A) O(1)    B) O(N)    C) O(N^2)    D) O(N^3)

Q2: The O(1) trick keeps signed counters per row/col/diagonal (X:+1, O:-1). X
    just wins when a touched counter reaches:
    A) 0    B) +N (or +K)    C) -N    D) any nonzero value

Q3: Which pattern lets you swap "human move", "scripted move", and "bot move"
    without touching the game loop?
    A) Singleton    B) Strategy    C) Observer    D) Factory

Q4: What are the terminal states of the game?
    A) Only WIN    B) WIN or DRAW    C) WIN, DRAW, or IN_PROGRESS forever
    D) Only DRAW

Answers: Q1-C, Q2-B, Q3-B, Q4-B

============================================================================
YOUR TASK
============================================================================
Implement the methods marked `# --- YOUR CODE HERE ---`:
  1) Board.place(r, c, symbol) -> bool     (place + return True iff it wins)
  2) Board.is_full() -> bool
Use O(1) incremental counters for the classic K == N game.

Reference solution is shown below each stub. `tests()` validates behaviour.
"""

from enum import Enum
from typing import Optional


class Symbol(Enum):
    EMPTY = " "
    X = "X"
    O = "O"


class InvalidMoveError(Exception):
    pass


# ============================================================================
# REFERENCE SOLUTION
# ============================================================================

class Board:
    def __init__(self, size: int = 3):
        self.size = size
        self._grid = [[Symbol.EMPTY] * size for _ in range(size)]
        self._moves = 0
        self._row = [0] * size
        self._col = [0] * size
        self._diag = 0
        self._anti = 0

    def cell(self, r: int, c: int) -> Symbol:
        return self._grid[r][c]

    def place(self, r: int, c: int, symbol: Symbol) -> bool:
        """Place symbol; return True iff this move completes a full line."""
        # --- YOUR CODE HERE ---
        if not (0 <= r < self.size and 0 <= c < self.size):
            raise InvalidMoveError(f"({r},{c}) off board")
        if self._grid[r][c] != Symbol.EMPTY:
            raise InvalidMoveError(f"({r},{c}) occupied")
        self._grid[r][c] = symbol
        self._moves += 1
        delta = 1 if symbol == Symbol.X else -1
        target = self.size if symbol == Symbol.X else -self.size
        self._row[r] += delta
        self._col[c] += delta
        if r == c:
            self._diag += delta
        if r + c == self.size - 1:
            self._anti += delta
        return (self._row[r] == target or self._col[c] == target
                or self._diag == target or self._anti == target)

    def is_full(self) -> bool:
        # --- YOUR CODE HERE ---
        return self._moves == self.size * self.size


def play(size: int, x_moves: list, o_moves: list) -> tuple:
    """Drive a scripted game. Return (status, winner_symbol_or_None, moves)."""
    board = Board(size)
    scripts = {Symbol.X: iter(x_moves), Symbol.O: iter(o_moves)}
    turn = Symbol.X
    count = 0
    while True:
        r, c = next(scripts[turn])
        won = board.place(r, c, turn)
        count += 1
        if won:
            return "WIN", turn, count
        if board.is_full():
            return "DRAW", None, count
        turn = Symbol.O if turn == Symbol.X else Symbol.X


# ============================================================================
# TESTS
# ============================================================================

def tests() -> None:
    # X wins on the top row.
    status, winner, moves = play(3, [(0, 0), (0, 1), (0, 2)], [(1, 0), (1, 1)])
    assert status == "WIN" and winner == Symbol.X and moves == 5

    # O wins on a diagonal.
    #  X | X | O
    #  X | O | .
    #  O | . | .
    status, winner, _ = play(3, [(0, 0), (0, 1), (1, 0)], [(0, 2), (1, 1), (2, 0)])
    assert status == "WIN" and winner == Symbol.O

    # A drawn game.
    #  X | O | X
    #  X | O | O
    #  O | X | X
    status, winner, moves = play(
        3,
        [(0, 0), (0, 2), (1, 0), (2, 1), (2, 2)],
        [(0, 1), (1, 1), (1, 2), (2, 0)],
    )
    assert status == "DRAW" and winner is None and moves == 9

    # Illegal move rejected.
    b = Board(3)
    b.place(0, 0, Symbol.X)
    try:
        b.place(0, 0, Symbol.O)
        assert False, "expected InvalidMoveError"
    except InvalidMoveError:
        pass

    print("All tests passed.")


if __name__ == "__main__":
    print("=== Exercise: Tic-Tac-Toe ===\n")
    tests()
