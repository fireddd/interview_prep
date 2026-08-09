"""Extension 2 (Senior) — SAN rendering, SAN parsing and atomic PGN import.

`solution.py` speaks UCI (`g1f3`), which is a pure function of the move object. SAN (`Nf3`,
`exd6`, `Qa3c1`, `Qxf7#`) is not: the same `Move` renders differently depending on the position
it is played in, and one SAN token needs *two* positions to produce.

The ordering, which is the whole exercise:

* the piece letter, the `x`, and above all the **disambiguation** come from the position
  *before* the move — and specifically from `legal_moves()`, not from the pseudo-legal set. A
  knight that could reach the square but is pinned is not a rival, so it must not force a
  disambiguating file onto its colleague's token.
* the `+`/`#` suffix comes from the position *after* the move, so rendering has to apply the move
  and undo it. `Board.apply`/`undo` is exact (the `MoveRecord` memento restores rights, clocks and
  the en-passant square), which is what makes a read-only-looking `render` safe.

That split is why `NotatedGame.play` must render *before* it delegates to `Game.play`: once the
move is on the board, the information needed to name it is gone.

The state this adds is a SAN history that must not drift from the move history. Two hazards:
`takeback` has to pop both, and a PGN import that fails on ply *k* must leave the game exactly as
it found it — a half-imported game whose SAN list and board disagree is worse than a rejected
import. `import_pgn` is therefore all-or-nothing: it marks the ply count, and on any
`IllegalMoveError` unwinds back to the mark before re-raising.

Client contract delta: `Game.play`, `takeback` and `history` are unchanged and still authoritative.
New reads `san_history()` and `to_pgn()`, new writes `play_san()` and `import_pgn()`. `import_pgn`
adds a guarantee the base class never had to make: it either applies every move or none.
`SanCodec.parse` is deliberately strict — it accepts exactly the token `render` would have
emitted (modulo check/annotation suffixes), so an over-disambiguated `Nbd2` where plain `Nd2` is
unambiguous is rejected rather than guessed at.

    python3 problems/chess/extension_2_san_notation.py
"""
from __future__ import annotations

import re

from solution import (
    Board,
    ChessError,
    Color,
    Game,
    GameStatus,
    IllegalMoveError,
    Move,
    PieceType,
    Square,
)

_DECORATIONS = re.compile(r"[+#!?]+$")
_PGN_NOISE = re.compile(r"\{[^}]*\}|;[^\n]*|\$\d+")
_MOVE_NUMBER = re.compile(r"^\d+\.(\.\.)?$")
_RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}


class SanCodec:
    """Stateless translator between `Move` and standard algebraic notation.

    Every method takes the board as an argument rather than holding one: SAN is a property of the
    (position, move) pair, and pretending otherwise is how notation layers grow silent bugs.
    """

    @staticmethod
    def render(board: Board, move: Move) -> str:
        legal = board.legal_moves()
        if move not in legal:
            raise IllegalMoveError(f"{move.uci()} is not legal in {board.to_fen()}")
        mover = board[move.origin]
        assert mover is not None  # guaranteed by legality

        if move.is_castle:
            core = "O-O" if move.target.file == 6 else "O-O-O"
        elif mover.type is PieceType.PAWN:
            captures = move.is_en_passant or board[move.target] is not None
            core = f"{str(move.origin)[0]}x" if captures else ""
            core += str(move.target)
            if move.promotion is not None:
                core += f"={move.promotion.value.upper()}"
        else:
            captures = board[move.target] is not None
            core = (
                mover.type.value.upper()
                + SanCodec._disambiguation(board, move, legal)
                + ("x" if captures else "")
                + str(move.target)
            )
        return core + SanCodec._suffix(board, move)

    @staticmethod
    def _disambiguation(board: Board, move: Move, legal: list[Move]) -> str:
        """File, rank, or both — whichever is the shortest prefix that is unique among the *legal*
        moves of the same piece type to the same square."""
        mover = board[move.origin]
        assert mover is not None
        rivals = [
            m
            for m in legal
            if m.target == move.target
            and m.origin != move.origin
            and (other := board[m.origin]) is not None
            and other.type is mover.type
            and other.color is mover.color
        ]
        if not rivals:
            return ""
        if all(r.origin.file != move.origin.file for r in rivals):
            return str(move.origin)[0]
        if all(r.origin.rank != move.origin.rank for r in rivals):
            return str(move.origin)[1]
        return str(move.origin)

    @staticmethod
    def _suffix(board: Board, move: Move) -> str:
        """Needs the position *after* the move, so it applies and undoes. Exactness of `undo` is
        the load-bearing assumption; the demo asserts the FEN is byte-identical afterwards."""
        board.apply(move)
        try:
            in_check = board.is_in_check(board.side_to_move)
            trapped = not board.legal_moves()
        finally:
            board.undo()
        if in_check:
            return "#" if trapped else "+"
        return ""

    @staticmethod
    def normalise(token: str) -> str:
        token = token.replace("0-0-0", "O-O-O").replace("0-0", "O-O")
        token = token.replace("e.p.", "").replace("ep", "") if "e.p." in token else token
        return _DECORATIONS.sub("", token).strip()

    @staticmethod
    def parse(board: Board, token: str) -> Move:
        """Resolve a SAN token against the legal move list by rendering each candidate.

        Rendering the candidates is O(m) applies rather than writing a second, parallel parser —
        and it makes `parse(render(m)) is m` true by construction instead of by testing.
        """
        wanted = SanCodec.normalise(token)
        if not wanted:
            raise IllegalMoveError(f"empty SAN token {token!r}")
        matches = [m for m in board.legal_moves() if SanCodec.normalise(SanCodec.render(board, m)) == wanted]
        if not matches:
            raise IllegalMoveError(f"{token!r} is not legal in position {board.to_fen()}")
        if len(matches) > 1:  # pragma: no cover - disambiguation is meant to prevent this
            raise ChessError(f"{token!r} is ambiguous: {[m.uci() for m in matches]}")
        return matches[0]


class NotatedGame(Game):
    """Subclass, not wrapper: `play` and `takeback` are the two events the SAN log must observe,
    and subclassing keeps `history` and the legality gate exactly as they were."""

    def __init__(self, board: Board | None = None) -> None:
        super().__init__(board)
        # (fullmove number, side, san) captured at the moment of play — the numbering is not
        # derivable from the SAN list alone once a game starts from a mid-game FEN.
        self._plies: list[tuple[int, Color, str]] = []

    def play(self, uci: str) -> GameStatus:
        move = next((m for m in self.board.legal_moves() if m.uci() == uci), None)
        if move is None:
            raise IllegalMoveError(f"{uci} is not legal in position {self.board.to_fen()}")
        stamp = (self.board.fullmove_number, self.board.side_to_move, SanCodec.render(self.board, move))
        status = super().play(uci)  # re-validates; the render above already proved legality
        self._plies.append(stamp)
        return status

    def play_san(self, token: str) -> GameStatus:
        return self.play(SanCodec.parse(self.board, token).uci())

    def takeback(self) -> Move:
        move = super().takeback()
        self._plies.pop()
        return move

    def san_history(self) -> list[str]:
        return [san for _, _, san in self._plies]

    def to_pgn(self, result: str = "*") -> str:
        out: list[str] = []
        for index, (number, side, san) in enumerate(self._plies):
            if side is Color.WHITE:
                out.append(f"{number}.")
            elif index == 0:
                out.append(f"{number}...")
            out.append(san)
        out.append(result)
        return " ".join(out)

    def import_pgn(self, text: str) -> int:
        """Play every move in `text`. All-or-nothing: on the first illegal token the game is
        unwound to where it started and the error is re-raised."""
        tokens = [
            t
            for t in _PGN_NOISE.sub(" ", text).split()
            if not _MOVE_NUMBER.match(t) and t not in _RESULTS
        ]
        mark = len(self.history)
        try:
            for token in tokens:
                self.play_san(token)
        except ChessError:
            while len(self.history) > mark:
                self.takeback()
            raise
        return len(self.history) - mark


SCHOLARS_MATE = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#"


def main() -> None:
    print("== rendering needs the position before the move and the position after it ==")
    game = NotatedGame()
    game.play_all(["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"])
    print("uci: ", " ".join(m.uci() for m in game.history))
    print("san: ", " ".join(game.san_history()))
    assert game.san_history() == ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"]
    assert game.to_pgn("1-0") == SCHOLARS_MATE + " 1-0", game.to_pgn("1-0")
    print("pgn: ", game.to_pgn("1-0"))

    print("\n== render is non-mutating: the FEN survives the apply/undo the suffix needs ==")
    board = Board.from_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    before = board.to_fen()
    rendered = sorted(SanCodec.render(board, m) for m in board.legal_moves())
    assert board.to_fen() == before
    assert rendered == [
        "Na3", "Nc3", "Nf3", "Nh3",
        "a3", "a4", "b3", "b4", "c3", "c4", "d3", "d4",
        "e3", "e4", "f3", "f4", "g3", "g4", "h3", "h4",
    ], rendered
    print(f"20 opening moves render cleanly, board unchanged: {board.to_fen() == before}")

    print("\n== disambiguation is the shortest unique prefix ==")
    def tokens_to(board: Board, target: str, letter: str) -> list[str]:
        return sorted(
            SanCodec.render(board, m)
            for m in board.legal_moves()
            if str(m.target) == target and board[m.origin].letter.upper() == letter
        )

    by_file = Board.from_fen("4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1")
    tokens = tokens_to(by_file, "d2", "N")
    print(f"knights on b1 and f1, both reach d2 -> {tokens}")
    assert tokens == ["Nbd2", "Nfd2"], tokens

    by_rank = Board.from_fen("4k3/8/8/8/8/1N6/8/1N2K3 w - - 0 1")
    tokens = tokens_to(by_rank, "d2", "N")
    print(f"knights on b1 and b3 share a file      -> {tokens}")
    assert tokens == ["N1d2", "N3d2"], tokens

    by_both = Board.from_fen("4k3/8/8/8/8/Q1Q5/8/Q3K3 w - - 0 1")
    tokens = tokens_to(by_both, "c1", "Q")
    print(f"queens on a1, a3, c3 all reach c1      -> {tokens}")
    assert tokens == ["Q1c1", "Qa3c1", "Qcc1"], tokens

    print("\n== a pinned rival is not a rival: disambiguation reads legal_moves, not pseudo ==")
    pinned = Board.from_fen("4r2k/8/8/8/4N3/1N6/8/4K3 w - - 0 1")
    reachers = [
        m
        for m in pinned.legal_moves()
        if str(m.target) == "d2" and pinned[m.origin].type is PieceType.KNIGHT
    ]
    assert [m.uci() for m in reachers] == ["b3d2"], [m.uci() for m in reachers]
    # The e4 knight geometrically attacks d2 too, but it is pinned by the rook on e8.
    assert any(str(s) == "d2" for s in pinned[Square.parse("e4")].attacks(pinned, Square.parse("e4")))
    assert not [m for m in pinned.legal_moves() if m.origin == Square.parse("e4")]
    token = SanCodec.render(pinned, reachers[0])
    print(f"e4 knight attacks d2 but is pinned -> b3-d2 renders as {token!r}, not 'Nbd2'")
    assert token == "Nd2", token

    print("\n== pawn captures, en passant and promotion ==")
    ep = Game(Board.from_fen("4k3/3p4/8/4P3/8/8/8/4K3 b - - 0 1"))
    ep.play("d7d5")
    capture = next(m for m in ep.board.legal_moves() if m.is_en_passant)
    assert SanCodec.render(ep.board, capture) == "exd6", SanCodec.render(ep.board, capture)
    print(f"en passant renders as {SanCodec.render(ep.board, capture)!r} (the target, not the captured square)")

    promo = Board.from_fen("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    tokens = sorted(SanCodec.render(promo, m) for m in promo.legal_moves() if m.promotion)
    print(f"promotions: {tokens}")
    assert tokens == ["a8=B", "a8=N", "a8=Q+", "a8=R+"], tokens

    print("\n== parse is the exact inverse of render, over every legal move of a real game ==")
    replay = NotatedGame()
    for token in game.san_history():
        move = SanCodec.parse(replay.board, token)
        assert SanCodec.render(replay.board, move) == token
        replay.play_san(token)
    assert replay.board.to_fen() == game.board.to_fen()
    assert replay.board.status() is GameStatus.CHECKMATE
    print(f"replayed by SAN to the same FEN: {replay.board.to_fen()}")

    print("\n== over-disambiguated input is refused, not guessed ==")
    strict = Board.from_fen("4r2k/8/8/8/4N3/1N6/8/4K3 w - - 0 1")
    try:
        SanCodec.parse(strict, "Nbd2")
    except IllegalMoveError as exc:
        print(f"rejected 'Nbd2': {type(exc).__name__}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("strictness is the documented contract")

    print("\n== import is atomic: a PGN that turns illegal leaves nothing behind ==")
    fresh = NotatedGame()
    plies = fresh.import_pgn(SCHOLARS_MATE + " 1-0")
    assert plies == 7 and len(fresh.history) == 7
    print(f"good pgn imported {plies} plies -> {fresh.board.status().value}")

    partial = NotatedGame()
    partial.import_pgn("1. d4 d5")
    snapshot_fen = partial.board.to_fen()
    snapshot_san = list(partial.san_history())
    bad = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Qxf7#"  # legal through ply 6, nonsense on ply 7
    try:
        partial.import_pgn(bad)
    except IllegalMoveError as exc:
        print(f"rejected on ply 7: {str(exc).split(' is not legal')[0]} is not legal")
    else:  # pragma: no cover - demo guard
        raise AssertionError("Qxf7 is not available in that position")
    assert partial.board.to_fen() == snapshot_fen, partial.board.to_fen()
    assert partial.san_history() == snapshot_san == ["d4", "d5"]
    assert len(partial.history) == 2 and len(partial.board._history) == 2
    print(f"game is byte-identical to before the import: {partial.board.to_fen()}")

    print("\n== takeback keeps the two histories in step ==")
    partial.play_san("c4")
    assert partial.san_history() == ["d4", "d5", "c4"]
    partial.takeback()
    assert partial.san_history() == ["d4", "d5"] and len(partial.history) == 2
    assert partial.to_pgn() == "1. d4 d5 *", partial.to_pgn()
    print(f"after takeback: {partial.to_pgn()}")

    print("\n== numbering survives a game that starts from a black-to-move FEN ==")
    midgame = NotatedGame(Board.from_fen("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 12"))
    midgame.import_pgn("12... Nf6 13. Nc3")
    print(f"pgn: {midgame.to_pgn()}")
    assert midgame.to_pgn() == "12... Nf6 13. Nc3 *", midgame.to_pgn()

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
