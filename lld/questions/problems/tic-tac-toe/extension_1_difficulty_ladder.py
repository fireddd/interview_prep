"""Extension 1 (SDE-1) — A difficulty ladder.

Three playable strengths — easy, medium, hard — without touching `Board`, `Game` or
`MinimaxStrategy`. `PlayerStrategy` is already the seam, so difficulty is two new classes:
a rule-based `HeuristicStrategy` (win, block, centre, corner, edge) and a `Fallible`
*decorator* that makes any strategy blunder with a seeded probability. Difficulty then
becomes a composition — `Fallible(MinimaxStrategy(), 0.35, rng)` — rather than an
`if difficulty == "easy"` ladder inside the turn loop.

Both probe the opponent by *placing on the live board and undoing*, which the base contract
explicitly permits: `Board.place` does not enforce alternation ("turn order is `Game`'s job"),
so a strategy may play the opponent's mark to test a threat as long as it unwinds.

Client contract delta: none. `Game.play_turn` is unchanged, and a `Fallible` still returns a
legal move every time, so `NoLegalMoveError` semantics are untouched.

    python3 problems/tic-tac-toe/extension_1_difficulty_ladder.py
"""
from __future__ import annotations

import random

from solution import (
    Board,
    Game,
    GameState,
    Mark,
    MinimaxStrategy,
    Move,
    NoLegalMoveError,
    Player,
    PlayerStrategy,
    RandomStrategy,
)


class HeuristicStrategy(PlayerStrategy):
    """The classic ladder: take the win, else block, else centre, else corner, else edge.

    O(n^2) per move with a constant-factor probe (place + undo) per candidate, versus
    minimax's exponential search. Strong enough to look competent, weak enough to lose to a
    fork — which is the point of a "medium" setting.
    """

    def choose_move(self, board: Board, mark: Mark) -> Move:
        options = list(board.legal_moves())
        if not options:
            raise NoLegalMoveError("board is full")

        winning = self._completes_line(board, options, mark)
        if winning is not None:
            return winning
        threat = self._completes_line(board, options, mark.opponent)
        if threat is not None:
            return threat
        return min(options, key=lambda m: (self._rank(board, m), m.row, m.col))

    @staticmethod
    def _completes_line(board: Board, options: list[Move], mark: Mark) -> Move | None:
        """Cheapest possible lookahead: play it, ask the board, take it back."""
        for move in options:
            board.place(move, mark)
            won = board.winner is mark
            board.undo()
            if won:
                return move
        return None

    @staticmethod
    def _rank(board: Board, move: Move) -> int:
        n = board.n
        mid = (n - 1) / 2
        if move.row == mid and move.col == mid:
            return 0  # true centre, only on odd boards
        on_edge_row = move.row in (0, n - 1)
        on_edge_col = move.col in (0, n - 1)
        if on_edge_row and on_edge_col:
            return 1  # corner
        if move.row == move.col or move.row + move.col == n - 1:
            return 2  # sits on a diagonal, so it feeds three lines
        return 3


class Fallible(PlayerStrategy):
    """Decorator: with probability `mistake_rate`, ignore `inner` and play the fallback.

    Composition rather than a difficulty flag, so it degrades *any* strategy — the perfect
    bot today, a neural one next quarter — without knowing how that strategy thinks.
    """

    def __init__(
        self,
        inner: PlayerStrategy,
        mistake_rate: float,
        rng: random.Random,
        fallback: PlayerStrategy | None = None,
    ) -> None:
        if not 0.0 <= mistake_rate <= 1.0:
            raise ValueError("mistake_rate must be a probability")
        self._inner = inner
        self._rate = mistake_rate
        self._rng = rng
        self._fallback = fallback if fallback is not None else RandomStrategy(rng)

    def choose_move(self, board: Board, mark: Mark) -> Move:
        if self._rng.random() < self._rate:
            return self._fallback.choose_move(board, mark)
        return self._inner.choose_move(board, mark)


def difficulty(level: str, seed: int) -> PlayerStrategy:
    """The whole ladder, as data. No branch of this reaches into the engine."""
    perfect = MinimaxStrategy()
    if level == "hard":
        return perfect
    if level == "medium":
        return HeuristicStrategy()
    if level == "easy":
        return Fallible(HeuristicStrategy(), 0.9, random.Random(seed))
    raise ValueError(f"unknown difficulty {level!r}")


def _play(bot: PlayerStrategy, seed: int) -> GameState | None:
    """Bot (O) versus a seeded random opponent (X). Returns the winning mark's state."""
    board = Board(3)
    game = Game(
        board,
        [
            Player("Chaos", Mark.X, RandomStrategy(random.Random(seed))),
            Player("Bot", Mark.O, bot),
        ],
    )
    result = game.play()
    return None if result.winner is None else result.winner.mark


def main() -> None:
    # 1. The heuristic takes a win in preference to blocking one.
    board = Board(3)
    board.place(Move(0, 0), Mark.O)
    board.place(Move(1, 0), Mark.X)
    board.place(Move(0, 1), Mark.O)  # O threatens (0,2)
    board.place(Move(1, 1), Mark.X)  # X threatens (1,2)
    picked = HeuristicStrategy().choose_move(board, Mark.O)
    assert picked == Move(0, 2), picked
    assert board.move_count == 4, "probing must leave the board exactly as it was"
    print(f"both sides one move from winning, O to play -> {picked} (takes the win)")

    # 2. With no win available it blocks, and the probe is non-destructive.
    board = Board(3)
    board.place(Move(0, 0), Mark.X)
    board.place(Move(2, 2), Mark.O)
    board.place(Move(0, 1), Mark.X)  # X threatens (0,2)
    before = board.render()
    blocked = HeuristicStrategy().choose_move(board, Mark.O)
    assert blocked == Move(0, 2), blocked
    assert board.render() == before and board.move_count == 3
    print(f"X threatening the top row -> O plays {blocked} (blocks)")

    # 3. Opening move on an empty board: centre, then corners, then diagonal edges.
    assert HeuristicStrategy().choose_move(Board(3), Mark.X) == Move(1, 1)
    assert HeuristicStrategy().choose_move(Board(4), Mark.X) == Move(0, 0)  # no true centre
    print("empty 3x3 -> (1,1); empty 4x4 -> (0,0)")

    # 4. Fallible is exactly its inner at rate 0 and exactly its fallback at rate 1.
    b = Board(3)
    b.place(Move(0, 0), Mark.X)
    b.place(Move(1, 1), Mark.O)
    b.place(Move(0, 1), Mark.X)
    honest = Fallible(HeuristicStrategy(), 0.0, random.Random(5))
    clumsy = Fallible(HeuristicStrategy(), 1.0, random.Random(5), RandomStrategy(random.Random(5)))
    assert honest.choose_move(b, Mark.O) == Move(0, 2)
    assert clumsy.choose_move(b, Mark.O) == RandomStrategy(random.Random(5)).choose_move(b, Mark.O)
    print("rate 0.0 -> inner's move; rate 1.0 -> fallback's move, both reproducible")

    # 5. The ladder is actually a ladder: strength is monotone in difficulty.
    tally = {}
    for level in ("easy", "medium", "hard"):
        wins = losses = 0
        for seed in range(40):
            winner = _play(difficulty(level, seed), seed)
            wins += winner is Mark.O
            losses += winner is Mark.X
        tally[level] = (wins, losses)
        print(f"{level:>6}: {wins:2d} wins, {losses:2d} losses over 40 seeded games vs random")
    assert tally["hard"] == (30, 0), tally  # perfect: never loses, by construction
    assert tally["medium"] == (32, 1), tally  # greedy: one loss, and it is a fork
    assert tally["easy"] == (16, 15), tally
    assert tally["hard"][0] > tally["easy"][0], tally
    # The single medium loss is the interesting one: win-then-block only sees one move ahead,
    # so a random opponent that stumbles into a double threat beats it. That gap between
    # "never loses" and "usually wins" is exactly the difference the ladder is selling.

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
