"""Extension 3 (Staff) — K in a row on an N x N board (gomoku).

The tension. `Board.place` publishes two things that cannot both survive K < N:

  1. "**Guarantees** O(1) regardless of N ... derived from the four lines through the played
     cell rather than a rescan."
  2. A win is a *full* line, which is what lets one signed accumulator per line stand in for
     two players: X adds +1, O adds -1, and |total| == n can only be reached by n same marks.

K in a row needs *consecutive* cells, and a signed sum has no notion of adjacency. There is no
counter-shaped fix: a mixed row 'XXXXOO' sums to +2 on an 6-wide board and a run of four X is
invisible in that number. So one of the two promises has to go, and it is the complexity one.

**Resolution.** `place` is renegotiated from O(1) to **O(K)**, and K is bounded by N, so it is
O(N) worst case and O(1) in the parameter that actually grows in practice (board area). The
win test becomes a directional scan outward from the played cell along four axes. I keep the
inherited counters rather than ripping them out, for one reason only: they are a *sound but
incomplete* fast path — |total| == n implies a full line implies K in a row for any K <= N —
so `super().place()` stays the first thing called and the scan only runs when it says nothing.
That also means `undo` is inherited unchanged and is still an exact inverse, because the scan
is stateless. The cost of keeping them is honest and stated: 4 counter updates per move that
are redundant for K < N. If profiling ever cared, they would go, and `undo` would get simpler.

**What else this renegotiates.** "Move selection is behind one interface, so ... depth-limited
minimax" quietly meant *exhaustive* minimax; at K = N = 3 the depth limit exceeds the tree, so
the bot is perfect. At K = 4, N = 6 the tree is ~10^40 and every leaf at the horizon evaluates
to 0.0, so a depth-limited `MinimaxStrategy` cannot distinguish any two moves and returns the
first legal cell — demonstrated below with an assertion, because a silently degenerate bot is
worse than a missing one. Search needs a non-zero leaf evaluation to mean anything here, so
this ships `ThreatStrategy`, an O(N^2 * K) tactical player, and states plainly that a real
gomoku engine needs threat-space search rather than a deeper limit.

Client contract delta: `KBoard(n, k)` widens `Board`. `place` is O(K), not O(1). `WIN` now
means "K consecutive", so `board.winner` is no longer implied by any counter, and a caller
that was reading a full line off the grid must stop. `undo`, the three error types, atomicity
and every read-only view are unchanged, and at k == n the two classes are observationally
identical — asserted below over 300 seeded games.

    python3 problems/tic-tac-toe/extension_3_k_in_a_row.py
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

AXES = ((0, 1), (1, 0), (1, 1), (1, -1))  # the four lines through any cell


class KBoard(Board):
    """N x N board won by K consecutive marks. Subclasses `Board`; nothing was copied.

    Subclassing rather than wrapping because the win rule lives *inside* `place`, between the
    grid write and the state read, and there is no hook there. The override is a strict
    extension: call `super().place`, then, only if it did not already declare a winner, scan.
    """

    __slots__ = ("k",)

    def __init__(self, n: int = 3, k: int | None = None) -> None:
        super().__init__(n)
        k = n if k is None else k
        if not 3 <= k <= n:
            raise ValueError(f"win length must be between 3 and {n}, got {k}")
        self.k = k

    def place(self, move: Move, mark: Mark) -> GameState:
        state = super().place(move, mark)  # validation, grid, counters, history — all reused
        if self._winner is None and self.run_through(move, mark) >= self.k:
            self._winner = mark
            return GameState.WIN
        return state

    def run_through(self, move: Move, mark: Mark) -> int:
        """Longest run of `mark` through this cell, in cells. O(K) — it stops at K.

        Public because it is also the threat primitive: asking it about an *empty* cell is
        "what would this move be worth", which is the K-in-a-row analogue of the base
        solution's place-then-undo probe, without the mutation.
        """
        best = 1
        for dr, dc in AXES:
            count = 1
            for sign in (1, -1):
                r, c = move.row + dr * sign, move.col + dc * sign
                while (
                    0 <= r < self.n
                    and 0 <= c < self.n
                    and self._cells[r][c] is mark
                    and count < self.k
                ):
                    count += 1
                    r += dr * sign
                    c += dc * sign
            best = max(best, count)
        return best


class ThreatStrategy(PlayerStrategy):
    """Win, block, then extend your own longest run. O(N^2 * K), no search at all.

    Not a good gomoku player — it has no concept of a double threat — but it is honest about
    its horizon, which a depth-limited minimax with a zero leaf evaluation is not.
    """

    def choose_move(self, board: KBoard, mark: Mark) -> Move:
        options = list(board.legal_moves())
        if not options:
            raise NoLegalMoveError("board is full")
        for candidate in (mark, mark.opponent):  # take the win first, then deny theirs
            for move in options:
                if board.run_through(move, candidate) >= board.k:
                    return move
        return max(options, key=lambda m: (board.run_through(m, mark), -m.row, -m.col))


def _random_game(board: Board, seed: int) -> tuple[GameState, Mark | None, tuple]:
    game = Game(
        board,
        [
            Player("X", Mark.X, RandomStrategy(random.Random(seed))),
            Player("O", Mark.O, RandomStrategy(random.Random(seed + 10_000))),
        ],
    )
    result = game.play()
    return result.state, board.winner, board.history


def main() -> None:
    # 1. Equivalence at k == n: the renegotiated board must not change the old game.
    for seed in range(300):
        base = _random_game(Board(3), seed)
        wide = _random_game(KBoard(3, 3), seed)
        assert base == wide, f"k=n divergence at seed {seed}"
    print("300 seeded random games: Board(3) and KBoard(3, 3) agree move for move")

    # 2. Four in a row on a 6x6 board wins; three does not; a blocked four does not.
    b = KBoard(6, 4)
    for col in range(3):
        assert b.place(Move(2, col), Mark.X) is GameState.IN_PROGRESS
        b.place(Move(5, col), Mark.O)
    assert b.place(Move(2, 3), Mark.X) is GameState.WIN
    assert b.winner is Mark.X and b.move_count == 7
    print("6x6, k=4: X wins on the 4th consecutive cell, not on the 3rd")

    split = KBoard(6, 4)
    for col in (0, 1, 3, 4):
        split.place(Move(0, col), Mark.X)
        split.place(Move(5, col), Mark.O)
    split.place(Move(0, 2), Mark.O)  # X now has XX O XX: five cells, longest run two
    assert split.winner is None and split.state is GameState.IN_PROGRESS
    print("XX-O-XX across five cells: no win, because a sum cannot see adjacency but a scan can")

    # 3. Runs must not wrap around a row edge — (0,5) and (1,0) are neighbours in memory only.
    #    (`Board.place` does not enforce alternation, so four X in a row is a legal setup.)
    wrap = KBoard(6, 4)
    for r, c in ((0, 4), (0, 5), (1, 0), (1, 1)):
        assert wrap.place(Move(r, c), Mark.X) is GameState.IN_PROGRESS
    assert wrap.winner is None, "four cells that wrap the edge are not four in a row"
    print("edge wrap-around correctly rejected")

    # 4. undo is still an exact inverse, counters and all — the scan added no state.
    u = KBoard(5, 3)
    for col in range(2):
        u.place(Move(1, col), Mark.X)
        u.place(Move(4, col), Mark.O)
    snapshot = u.render()
    assert u.place(Move(1, 2), Mark.X) is GameState.WIN
    u.undo()
    assert u.state is GameState.IN_PROGRESS and u.winner is None and u.render() == snapshot
    assert u.place(Move(1, 2), Mark.X) is GameState.WIN, "replaying must re-detect the win"
    print("place -> WIN -> undo -> IN_PROGRESS -> place -> WIN: undo stayed exact")

    # 5. The bot contract, strained. Depth-limited minimax evaluates every quiet leaf at 0.0,
    #    so on a 6x6 k=4 board it cannot rank moves and falls through to the first legal cell.
    quiet = KBoard(6, 4)
    quiet.place(Move(4, 4), Mark.X)
    quiet.place(Move(5, 5), Mark.O)
    degenerate = MinimaxStrategy(max_depth=2).choose_move(quiet, Mark.O)
    assert degenerate == Move(0, 0), degenerate
    print(f"minimax(depth=2) on a quiet 6x6 board plays {degenerate} — the top-left corner")

    #    ThreatStrategy has the same horizon but spends it on the right thing: it blocks. Here
    #    the threat is one-ended, which is exactly the case a depth-2 search *can* also see —
    #    so the two agree, and the disagreement above is about evaluation, not depth.
    threat = KBoard(6, 4)
    for col in (1, 2, 3):
        threat.place(Move(3, col), Mark.X)
    for cell in (Move(3, 0), Move(0, 0), Move(2, 5)):
        threat.place(cell, Mark.O)  # one end already sealed; only (3,4) completes the four
    assert threat.state is GameState.IN_PROGRESS
    block = ThreatStrategy().choose_move(threat, Mark.O)
    assert block == Move(3, 4), block
    assert MinimaxStrategy(max_depth=2).choose_move(threat, Mark.O) == block
    print(f"X threatening a four, O to play -> both players block at {block}")

    #    And it wins in preference to blocking, on the same scan.
    both = KBoard(6, 4)
    for col in (0, 1, 2):
        both.place(Move(1, col), Mark.O)
        both.place(Move(4, col), Mark.X)  # X is one move from a four as well
    assert ThreatStrategy().choose_move(both, Mark.O) == Move(1, 3)
    print("O one from a four while X is one from a four -> O takes the win, not the block")

    # 6. ThreatStrategy beats a random mover on the large board, where minimax degenerates.
    wins = 0
    for seed in range(10):
        board = KBoard(6, 4)
        game = Game(
            board,
            [
                Player("Chaos", Mark.X, RandomStrategy(random.Random(seed))),
                Player("Tactician", Mark.O, ThreatStrategy()),
            ],
        )
        game.play()
        if board.winner is Mark.O:
            wins += 1
    assert wins == 10, wins
    print(f"ThreatStrategy vs random on 6x6 k=4: {wins}/10 wins")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
