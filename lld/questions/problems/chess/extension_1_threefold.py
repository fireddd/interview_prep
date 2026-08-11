"""Extension 1 (SDE-1) — Threefold and fivefold repetition.

`Board.status()` is documented to guarantee *nothing* about repetition: "a caller must not read
'in progress' as 'not a draw'." This extension supplies the missing rule without touching the
board, by counting positions at the session layer where `Game` already owns the move history.

Two things make this an SDE-1 exercise rather than a redesign:

* The seam is `Game`, not `Board`. It is tempting to count inside `Board.apply`, and it is wrong:
  `legal_moves()` applies and undoes every candidate move to filter for king safety, so an
  apply-side counter would see roughly thirty phantom positions per real ply. `Game.play` is the
  only place a position becomes *played*.
* A repeated position is defined by placement, side to move, castling rights and the en-passant
  square — and `to_fen()` already emits exactly those as its first four fields, with the two
  clocks (which must be excluded) as fields five and six. So the position key is a `split()`.

FIDE nuance kept: threefold is *claimable* by the side to move, not automatic, while fivefold ends
the game on its own. `RepetitionLedger` keeps a count keyed by position and a stack parallel to the
move list, so `takeback` decrements rather than recomputes.

Client contract delta: `DrawAwareGame.play` still returns a `GameStatus` and still raises
`IllegalMoveError`, unchanged. New reads: `repetition_count()`, `can_claim_draw()` and
`status()`, which returns `GameStatus | DrawReason` — a caller that only understands `GameStatus`
should keep using `play`'s return value and is no worse off than before.

    python3 problems/chess/extension_1_threefold.py
"""
from __future__ import annotations

from collections import Counter
from enum import Enum

from solution import Board, Game, GameStatus, Move


class DrawReason(Enum):
    """Draws the base `GameStatus` does not model. Deliberately a separate enum: `GameStatus`
    belongs to `Board`, and repetition is not a property of a position but of a game."""

    THREEFOLD_REPETITION = "threefold_repetition"  # claimable by the side to move
    FIVEFOLD_REPETITION = "fivefold_repetition"  # automatic, no claim needed


class RepetitionLedger:
    """Counts positions by key, with a stack so undo is O(1) instead of a rescan.

    The key is FEN fields 1-4. Halfmove clock and fullmove number are excluded on purpose: two
    positions with different clocks are the *same* position for repetition, and including them
    would make every repetition look unique.
    """

    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()
        self._stack: list[str] = []

    @staticmethod
    def key(board: Board) -> str:
        return " ".join(board.to_fen().split()[:4])

    def push(self, board: Board) -> int:
        k = self.key(board)
        self._counts[k] += 1
        self._stack.append(k)
        return self._counts[k]

    def pop(self) -> None:
        k = self._stack.pop()
        self._counts[k] -= 1
        if not self._counts[k]:
            del self._counts[k]

    def count(self, board: Board) -> int:
        return self._counts[self.key(board)]

    def __len__(self) -> int:
        return len(self._stack)


class DrawAwareGame(Game):
    """Subclass rather than wrapper: `Game.play` and `Game.takeback` are the two events the ledger
    needs, and subclassing keeps `history` and the legality gate exactly as they were. Nothing in
    `Board` changes."""

    def __init__(self, board: Board | None = None) -> None:
        super().__init__(board)
        self.ledger = RepetitionLedger()
        self.ledger.push(self.board)  # the starting position counts as an occurrence

    def play(self, uci: str) -> GameStatus:
        status = super().play(uci)  # raises before we record, so a rejected move leaves no trace
        self.ledger.push(self.board)
        return status

    def takeback(self) -> Move:
        move = super().takeback()
        self.ledger.pop()
        return move

    def repetition_count(self) -> int:
        return self.ledger.count(self.board)

    def can_claim_draw(self) -> bool:
        return self.repetition_count() >= 3

    def status(self) -> GameStatus | DrawReason:
        """Checkmate and stalemate outrank repetition: a position with no legal moves is over
        whatever its history says. Fivefold is automatic; threefold is only claimable, so it is
        not reported here — ask `can_claim_draw()`."""
        base = self.board.status()
        if base in (GameStatus.CHECKMATE, GameStatus.STALEMATE):
            return base
        if self.repetition_count() >= 5:
            return DrawReason.FIVEFOLD_REPETITION
        return base


SHUFFLE = ["g1f3", "g8f6", "f3g1", "f6g8"]


def main() -> None:
    game = DrawAwareGame()
    start_key = RepetitionLedger.key(game.board)
    print(f"start key: {start_key}")
    assert game.repetition_count() == 1
    assert not game.can_claim_draw()

    print("\n== knights shuffle back to the start ==")
    for cycle in range(1, 5):
        game.play_all(SHUFFLE)
        n = game.repetition_count()
        print(f"cycle {cycle}: {' '.join(SHUFFLE)}  -> occurrences={n}  claimable={game.can_claim_draw()}")
        if cycle == 1:
            assert n == 2 and not game.can_claim_draw(), n
        if cycle == 2:
            assert n == 3 and game.can_claim_draw(), n
            assert game.status() is GameStatus.IN_PROGRESS, "threefold is claimable, not automatic"

    assert game.repetition_count() == 5
    assert game.status() is DrawReason.FIVEFOLD_REPETITION
    print(f"status after the fourth cycle: {game.status().value}")

    print("\n== the halfmove clock is excluded, so the key is stable across the shuffle ==")
    assert RepetitionLedger.key(game.board) == start_key
    assert game.board.to_fen().split()[4] == "16", game.board.to_fen()
    print(f"same key with halfmove clock {game.board.to_fen().split()[4]}: {start_key}")

    print("\n== takeback decrements, it does not rescan ==")
    for _ in range(4):
        game.takeback()
    assert game.repetition_count() == 4, game.repetition_count()
    assert game.status() is GameStatus.IN_PROGRESS
    print(f"after undoing one cycle: occurrences={game.repetition_count()}, status={game.status().value}")

    print("\n== en passant is part of the position, so it splits an otherwise-equal key ==")
    # Same placement, same side to move, same rights — but in the first the black d4 pawn may
    # capture on e3 and in the second it may not, so they are different positions.
    live = Board.from_fen("4k3/8/8/8/3pP3/8/8/4K3 b - e3 0 1")
    dead = Board.from_fen("4k3/8/8/8/3pP3/8/8/4K3 b - - 0 1")
    print(f"with e.p. target: {RepetitionLedger.key(live)}")
    print(f"without:          {RepetitionLedger.key(dead)}")
    assert RepetitionLedger.key(live).split()[:3] == RepetitionLedger.key(dead).split()[:3]
    assert RepetitionLedger.key(live) != RepetitionLedger.key(dead)
    assert len(live.legal_moves()) == len(dead.legal_moves()) + 1, "the extra move is d4xe3 e.p."
    print(f"legal replies: {len(live.legal_moves())} vs {len(dead.legal_moves())} — the e.p. capture")
    # Known approximation: FIDE compares en passant only when the capture is actually available,
    # while this key splits on the raw field. That can only miss a repetition, never invent one.

    print("\n== a rejected move leaves the ledger untouched ==")
    before = len(game.ledger)
    try:
        game.play("e1e3")
    except Exception as exc:
        print(f"rejected: {type(exc).__name__}")
    assert len(game.ledger) == before == len(game.history) + 1

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
