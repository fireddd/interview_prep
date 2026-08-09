"""Extension 3 (Staff) — one generator, two clients, two different promises.

`Board.legal_moves()` makes the strongest promise in the codebase: *every move in this list is
legal*. It buys that promise with a make/unmake and an `is_in_check` per candidate. For the
validator client — a UI drawing dots on squares, a server rejecting a cheat — that is exactly
right, and the cost is irrelevant at one call per human move.

A search is the second client, and it wants the opposite trade. It does not want a vetted list;
it wants the *next* candidate as cheaply as possible, captures first, and it is going to apply the
move anyway. Against `legal_moves()` a search pays twice over:

* every legal move is applied and undone once to vet it, then applied again to descend into it;
* and at a node where alpha-beta cuts off after one child, the other ~30 candidates were still
  fully vetted. That work is pure loss.

The two requirements genuinely conflict, and `solution.py` already contains the escape hatch:
`Board.apply` is documented to accept a *pseudo-legal* move, which is precisely how
`legal_moves()` implements its own filter. Speed is available today by calling `apply` on unvetted
moves — at the price of a board that can sit in an illegal position with nothing to say so.

THE TENSION AND THE RESOLUTION
------------------------------
Rejected — one method that keeps the promise: the search pays 2x forever and cutoffs never help.
Rejected — one method that drops it: `legal_moves()` is what a UI renders and what a server
trusts; a list that "usually" contains only legal moves is a cheat vector, and no caller can tell
from the type which kind of list it is holding.

Chosen — split the *promise*, not just the method, and make the weaker one impossible to misuse.
`MoveSource` is the seam. Both implementations expose the same `visit()` generator, and the
renegotiated guarantee is:

    A move a source yields from `visit()` is legal, and while the consumer holds it the board is
    in the resulting position; the source restores the board before the next candidate and on
    early exit. Nothing else is promised. In particular `candidates()` is only vetted when
    `source.SAFE` is true, and any code that shows moves to a user must go through
    `moves_for_display`, which refuses an unsafe source at runtime.

So the escape hatch stays — it is sealed inside `SearchSource.visit`, which applies an unvetted
move, discovers the illegality, and undoes it before anyone can observe it. Illegal positions
exist for a few instructions inside one method; they are never handed out. What the search gets in
exchange is pay-per-visit: a node it abandons after one child costs one apply and one check
instead of thirty of each.

Two consequences worth naming, both demonstrated below:

* `finally: board.undo()` around the `yield` is not tidiness. A cutoff `break`s out of the
  generator mid-iteration, and without the `finally` (and a `closing()` at every consumer) the
  abandoned move stays on the board and corrupts the parent node.
* `Piece.pseudo_moves` is a *lazy* generator over live board state. Iterating it while applying
  moves silently generates the rest of the candidates from the wrong position, so `SearchSource`
  materialises its candidate list before it applies anything. This is the bug that makes the fast
  path look correct at depth 1 and wrong at depth 3.

Correctness of the fast path is not argued, it is measured: `perft` over both sources must agree
with each other and with the published node counts, at which point the slow, obviously-correct
generator is serving as the oracle for the fast one.

Client contract delta: `Board` and `Game` are untouched, and `legal_moves()` keeps its full
promise for every existing caller. New: `MoveSource`, `ValidatingSource`, `SearchSource`,
`moves_for_display`, `perft`. The weaker guarantee is opt-in and typed — you cannot get an
unvetted move without naming `SearchSource`.

    python3 problems/chess/extension_3_dual_generator.py
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import closing
from typing import Iterator

from solution import Board, ChessError, Color, Move, PieceType, Square


class UnsafeSourceError(ChessError):
    """Raised when a source that does not vet its candidates is asked for a list to show a user."""


class MoveSource(ABC):
    """Strategy over move generation whose implementations differ in what they *promise*."""

    SAFE: bool = False
    label: str = "source"

    @abstractmethod
    def candidates(self, board: Board) -> list[Move]:
        """Moves to consider. Legal only if `SAFE`; otherwise merely pseudo-legal."""

    @abstractmethod
    def visit(self, board: Board) -> Iterator[Move]:
        """Yield each legal move *with the move already applied*, undoing before the next.

        Consumers must wrap this in `contextlib.closing` so that abandoning the iteration still
        runs the `finally` that undoes the move in flight.
        """


class ValidatingSource(MoveSource):
    """The existing contract, unchanged: everything is vetted up front."""

    SAFE = True
    label = "validating"

    def candidates(self, board: Board) -> list[Move]:
        return board.legal_moves()

    def visit(self, board: Board) -> Iterator[Move]:
        for move in board.legal_moves():  # already filtered; the apply below is the second one
            board.apply(move)
            try:
                yield move
            finally:
                board.undo()


class SearchSource(MoveSource):
    """Pay-per-visit generation: unvetted candidates, captures first, legality checked once, at
    the moment of application, and never observable from outside."""

    SAFE = False
    label = "search"

    def candidates(self, board: Board) -> list[Move]:
        """Materialised on purpose: `pseudo_moves` reads the board lazily, and the caller is about
        to mutate it."""
        moves: list[Move] = []
        for origin, occupant in list(board.occupied(board.side_to_move)):
            moves.extend(occupant.pseudo_moves(board, origin))
        moves.sort(key=lambda m: self._priority(board, m))
        return moves

    @staticmethod
    def _priority(board: Board, move: Move) -> int:
        """Captures and promotions first — the ordering that makes alpha-beta cut off early. Cheap
        and static; a real engine would score by victim value."""
        if move.is_en_passant or board[move.target] is not None:
            return 0
        return 1 if move.promotion is not None else 2

    def visit(self, board: Board) -> Iterator[Move]:
        mover = board.side_to_move
        for move in self.candidates(board):
            board.apply(move)
            if board.is_in_check(mover):  # the escape hatch, sealed: discovered, then erased
                board.undo()
                continue
            try:
                yield move
            finally:
                board.undo()


def moves_for_display(board: Board, source: MoveSource) -> list[str]:
    """The validator client. Refuses an unsafe source rather than trusting the caller to have read
    the docstring — the renegotiated contract has to be enforced somewhere."""
    if not source.SAFE:
        raise UnsafeSourceError(f"{source.label} source does not vet candidates; use ValidatingSource")
    return sorted(m.uci() for m in source.candidates(board))


def perft(board: Board, depth: int, source: MoveSource) -> int:
    if depth == 0:
        return 1
    total = 0
    with closing(source.visit(board)) as moves:
        for _ in moves:
            total += perft(board, depth - 1, source)
    return total


def cutoff_search(board: Board, depth: int, source: MoveSource, width: int) -> int:
    """The shape alpha-beta leaves behind: explore `width` children, then cut. Counts nodes."""
    if depth == 0:
        return 1
    total, seen = 0, 0
    with closing(source.visit(board)) as moves:
        for _ in moves:
            total += cutoff_search(board, depth - 1, source, width)
            seen += 1
            if seen >= width:
                break
    return total or 1


class CountingBoard(Board):
    """Instrumentation only. `from_fen` is a classmethod over `cls()`, so this subclasses cleanly
    without touching `solution.py`."""

    def __init__(self) -> None:
        super().__init__()
        self.applies = 0
        self.checks = 0

    def apply(self, move: Move):  # type: ignore[override]
        self.applies += 1
        return super().apply(move)

    def is_in_check(self, color: Color) -> bool:
        self.checks += 1
        return super().is_in_check(color)

    def reset_counters(self) -> None:
        self.applies = self.checks = 0


START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
PROMOTIONS = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
PINS = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"
# A knight absolutely pinned by the rook on e8: eight pseudo-legal jumps, none of them legal.
PINNED_KNIGHT = "4r2k/8/8/8/4N3/8/8/4K3 w - - 0 1"

PERFT_CASES = [
    ("start", START, 1, 20),
    ("start", START, 2, 400),
    ("start", START, 3, 8902),
    ("kiwipete", KIWIPETE, 1, 48),
    ("kiwipete", KIWIPETE, 2, 2039),
    ("promotions", PROMOTIONS, 2, 264),
    ("promotions", PROMOTIONS, 3, 9467),
    ("pins", PINS, 2, 1486),
]


def main() -> None:
    validating, search = ValidatingSource(), SearchSource()

    print("== the fast source is verified against the slow one, and both against published perft ==")
    for name, fen, depth, expected in PERFT_CASES:
        slow = perft(Board.from_fen(fen), depth, validating)
        fast = perft(Board.from_fen(fen), depth, search)
        print(f"  {name:<11} depth {depth}: validating={slow:<6} search={fast:<6} expected={expected}")
        assert slow == expected, (name, depth, slow, expected)
        assert fast == expected, (name, depth, fast, expected)

    print("\n== full enumeration: same work, minus the second apply ==")
    board = CountingBoard.from_fen(START)
    with closing(validating.visit(board)) as gen:
        vetted = [m.uci() for m in gen]
    v_applies, v_checks = board.applies, board.checks
    board.reset_counters()
    with closing(search.visit(board)) as gen:
        lazy = [m.uci() for m in gen]
    s_applies, s_checks = board.applies, board.checks
    print(f"  validating: {len(vetted):>2} moves, {v_applies} applies, {v_checks} check tests")
    print(f"  search:     {len(lazy):>2} moves, {s_applies} applies, {s_checks} check tests")
    assert sorted(vetted) == sorted(lazy) == sorted(moves_for_display(board, validating))
    assert (v_applies, s_applies) == (40, 20), (v_applies, s_applies)

    print("\n== a cutoff node is where the promise costs real money ==")
    for depth, width in ((3, 1), (3, 2)):
        b1 = CountingBoard.from_fen(KIWIPETE)
        nodes_v = cutoff_search(b1, depth, validating, width)
        b2 = CountingBoard.from_fen(KIWIPETE)
        nodes_s = cutoff_search(b2, depth, search, width)
        ratio = b1.checks / b2.checks
        print(
            f"  depth {depth} width {width}: nodes {nodes_v}=={nodes_s} | "
            f"check tests {b1.checks} vs {b2.checks} ({ratio:.1f}x)"
        )
        assert nodes_v == nodes_s == width ** depth
        assert ratio > 5, ratio
    # The saving is not a constant factor on generation: it is the vetting of ~30 siblings that
    # the search never looks at, which is exactly what the strong promise forces you to buy.

    print("\n== captures first: the ordering the search is actually paying for ==")
    kiwi = Board.from_fen(KIWIPETE)
    # The capture set is read off a *pristine* board, not off `kiwi` inside the loop. While the
    # consumer holds a yielded move the board is in the resulting position, so `kiwi[m.target]`
    # would report the mover that just landed there and call every move a capture. That is the
    # renegotiated contract biting: `visit` hands you a move *and* a board you no longer own.
    probe = Board.from_fen(KIWIPETE)
    capture_ucis = {
        m.uci() for m in probe.legal_moves()
        if m.is_en_passant or probe[m.target] is not None
    }
    with closing(search.visit(kiwi)) as gen:
        ordered = [(m.uci(), m.uci() in capture_ucis) for m in gen]
    lead = [uci for uci, cap in ordered[:8]]
    print(f"  first eight yielded: {lead}")
    assert all(cap for _, cap in ordered[:8]), ordered[:8]
    assert not ordered[8][1], ordered[8]
    assert sum(1 for _, cap in ordered if cap) == 8, "kiwipete has exactly 8 legal captures"

    print("\n== the escape hatch is sealed: an illegal candidate never leaves the method ==")
    pinned = CountingBoard.from_fen(PINNED_KNIGHT)
    fen_before = pinned.to_fen()
    raw = search.candidates(pinned)
    with closing(search.visit(pinned)) as gen:
        yielded = [m.uci() for m in gen]
    knight_raw = [m.uci() for m in raw if m.origin == Square.parse("e4")]
    print(f"  pinned knight offers {len(knight_raw)} pseudo-legal moves, yields {len([u for u in yielded if u.startswith('e4')])}")
    assert len(knight_raw) == 8 and not [u for u in yielded if u.startswith("e4")]
    assert pinned.to_fen() == fen_before, "every rejected candidate was undone"
    assert not pinned.is_in_check(Color.WHITE), "the restored position is legal, not merely equal"

    print("\n== breaking out mid-iteration must not leave a move on the board ==")
    board = Board.from_fen(KIWIPETE)
    fen_before = board.to_fen()
    with closing(search.visit(board)) as gen:
        for move in gen:
            print(f"  abandoned the search after {move.uci()}, in position {board.to_fen().split()[0]}")
            break
    assert board.to_fen() == fen_before, board.to_fen()
    print(f"  board restored: {board.to_fen()}")

    print("\n== why candidates() is a list and not a generator ==")
    lazy_board = Board.from_fen("4k3/8/8/2N5/8/8/8/R3K3 w - - 0 1")
    a1 = Square.parse("a1")
    rook = lazy_board[a1]
    assert rook is not None and rook.type is PieceType.ROOK
    snapshot = list(rook.pseudo_moves(lazy_board, a1))
    stream = rook.pseudo_moves(lazy_board, a1)
    consumed = [next(stream) for _ in range(3)]  # b1, c1, d1 — the rank ray
    knight_jump = next(m for m in lazy_board.legal_moves() if m.uci() == "c5a4")
    lazy_board.apply(knight_jump)  # a white knight lands on a4, mid-iteration
    tail = list(stream)
    print(f"  snapshot before any mutation: {len(snapshot)} rook moves")
    print(f"  same generator, interrupted:  {len(consumed) + len(tail)} rook moves ({[m.uci() for m in tail]})")
    assert len(snapshot) == 10, [m.uci() for m in snapshot]
    assert len(consumed) + len(tail) == 5, [m.uci() for m in consumed + tail]
    lazy_board.undo()
    # Five of the rook's ten moves vanished because the a-file ray was generated after the knight
    # blocked it. A search that iterated pseudo_moves directly would drop legal moves at depth >= 2
    # and still pass every depth-1 test.

    print("\n== the weak promise cannot leak into the validator client ==")
    ui = moves_for_display(Board.from_fen(START), validating)
    assert len(ui) == 20 and ui[0] == "a2a3"
    try:
        moves_for_display(Board.from_fen(PINNED_KNIGHT), search)
    except UnsafeSourceError as exc:
        print(f"  refused: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("an unsafe source must never reach a display path")
    unsafe = search.candidates(Board.from_fen(PINNED_KNIGHT))
    legal = Board.from_fen(PINNED_KNIGHT).legal_moves()
    print(f"  and it would have mattered: {len(unsafe)} pseudo-legal vs {len(legal)} legal moves")
    # A UI fed the unsafe list would draw eight dots around a knight that cannot move at all.
    assert (len(unsafe), len(legal)) == (13, 5), (len(unsafe), len(legal))

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
