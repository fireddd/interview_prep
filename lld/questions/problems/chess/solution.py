"""Chess: board state, piece hierarchy and legal-move generation.

Central abstraction: `Board`, which owns the 64 squares plus the state that is not visible in
them (side to move, castling rights, en-passant target, halfmove clock) and can apply and undo
a move exactly. Pieces are immutable flyweights behind a `Piece` ABC that answers two questions:
which squares do I attack, and which pseudo-legal moves can I make. Legality is one filter on
top: play the move, ask whether your own king is attacked, take it back.
Patterns: Flyweight (shared piece instances), Template Method (`Piece.pseudo_moves`), Memento
(`MoveRecord` for undo), Factory (FEN parsing), Strategy-free by design.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Iterator

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ChessError(Exception):
    """Base class for rule violations."""


class IllegalMoveError(ChessError):
    """The move is not in the legal move list for the side to move."""


class FenError(ChessError):
    """Malformed FEN string."""


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


class Color(Enum):
    WHITE = "w"
    BLACK = "b"

    @property
    def opponent(self) -> Color:
        return Color.BLACK if self is Color.WHITE else Color.WHITE


class PieceType(Enum):
    PAWN = "p"
    KNIGHT = "n"
    BISHOP = "b"
    ROOK = "r"
    QUEEN = "q"
    KING = "k"


class CastleSide(Enum):
    KING = "king"
    QUEEN = "queen"


@dataclass(frozen=True, slots=True, order=True)
class Square:
    file: int  # 0..7 -> a..h
    rank: int  # 0..7 -> 1..8

    @staticmethod
    def parse(name: str) -> Square:
        if len(name) != 2 or name[0] not in "abcdefgh" or name[1] not in "12345678":
            raise FenError(f"bad square {name!r}")
        return Square(ord(name[0]) - 97, int(name[1]) - 1)

    def offset(self, df: int, dr: int) -> Square | None:
        f, r = self.file + df, self.rank + dr
        return Square(f, r) if 0 <= f < 8 and 0 <= r < 8 else None

    def __str__(self) -> str:
        return f"{chr(97 + self.file)}{self.rank + 1}"


@dataclass(frozen=True, slots=True)
class Move:
    origin: Square
    target: Square
    promotion: PieceType | None = None
    is_castle: bool = False
    is_en_passant: bool = False

    def uci(self) -> str:
        suffix = self.promotion.value if self.promotion else ""
        return f"{self.origin}{self.target}{suffix}"

    def __str__(self) -> str:
        return self.uci()


class GameStatus(Enum):
    IN_PROGRESS = "in_progress"
    CHECK = "check"
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    FIFTY_MOVE_DRAW = "fifty_move_draw"


# ---------------------------------------------------------------------------
# Piece hierarchy: attacks() is the primitive, pseudo_moves() the template
# ---------------------------------------------------------------------------


class Piece(ABC):
    """Immutable: a piece knows its colour and its movement rule, never its square.

    That is what lets the same six-times-two instances be shared across every board
    (Flyweight) and what keeps `Board` the single owner of position.
    """

    __slots__ = ("color",)

    def __init__(self, color: Color) -> None:
        self.color = color

    @property
    @abstractmethod
    def type(self) -> PieceType: ...

    @abstractmethod
    def attacks(self, board: Board, origin: Square) -> Iterator[Square]:
        """Squares this piece controls, whether or not they are occupied."""

    def pseudo_moves(self, board: Board, origin: Square) -> Iterator[Move]:
        """Template method: by default you may move where you attack, if not self-occupied."""
        for target in self.attacks(board, origin):
            occupant = board[target]
            if occupant is None or occupant.color is not self.color:
                yield Move(origin, target)

    @property
    def letter(self) -> str:
        ch = self.type.value
        return ch.upper() if self.color is Color.WHITE else ch

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.color.value}{self.type.value}"


class _Slider(Piece):
    __slots__ = ()
    DIRECTIONS: tuple[tuple[int, int], ...] = ()

    def attacks(self, board: Board, origin: Square) -> Iterator[Square]:
        for df, dr in self.DIRECTIONS:
            square = origin.offset(df, dr)
            while square is not None:
                yield square
                if board[square] is not None:
                    break
                square = square.offset(df, dr)


class _Stepper(Piece):
    __slots__ = ()
    STEPS: tuple[tuple[int, int], ...] = ()

    def attacks(self, board: Board, origin: Square) -> Iterator[Square]:
        for df, dr in self.STEPS:
            square = origin.offset(df, dr)
            if square is not None:
                yield square


ROOK_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
BISHOP_DIRS = ((1, 1), (1, -1), (-1, 1), (-1, -1))


class Rook(_Slider):
    __slots__ = ()
    DIRECTIONS = ROOK_DIRS
    type = PieceType.ROOK  # type: ignore[assignment]


class Bishop(_Slider):
    __slots__ = ()
    DIRECTIONS = BISHOP_DIRS
    type = PieceType.BISHOP  # type: ignore[assignment]


class Queen(_Slider):
    __slots__ = ()
    DIRECTIONS = ROOK_DIRS + BISHOP_DIRS
    type = PieceType.QUEEN  # type: ignore[assignment]


class Knight(_Stepper):
    __slots__ = ()
    STEPS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
    type = PieceType.KNIGHT  # type: ignore[assignment]


class King(_Stepper):
    __slots__ = ()
    STEPS = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
    type = PieceType.KING  # type: ignore[assignment]

    def pseudo_moves(self, board: Board, origin: Square) -> Iterator[Move]:
        yield from super().pseudo_moves(board, origin)
        yield from self._castles(board, origin)

    def _castles(self, board: Board, origin: Square) -> Iterator[Move]:
        home = 0 if self.color is Color.WHITE else 7
        if origin != Square(4, home) or board.is_in_check(self.color):
            return
        enemy = self.color.opponent
        for side, rook_file, empties, path in (
            (CastleSide.KING, 7, (5, 6), (5, 6)),
            (CastleSide.QUEEN, 0, (1, 2, 3), (2, 3)),
        ):
            if (self.color, side) not in board.castling_rights:
                continue
            rook = board[Square(rook_file, home)]
            if rook is None or rook.type is not PieceType.ROOK or rook.color is not self.color:
                continue
            if any(board[Square(f, home)] is not None for f in empties):
                continue
            # The king may not start in, pass through, or land on an attacked square.
            if any(board.is_attacked(Square(f, home), enemy) for f in path):
                continue
            yield Move(origin, Square(path[-1] if side is CastleSide.KING else 2, home),
                       is_castle=True)


class Pawn(Piece):
    __slots__ = ()
    type = PieceType.PAWN  # type: ignore[assignment]

    def _forward(self) -> int:
        return 1 if self.color is Color.WHITE else -1

    def attacks(self, board: Board, origin: Square) -> Iterator[Square]:
        dr = self._forward()
        for df in (-1, 1):
            square = origin.offset(df, dr)
            if square is not None:
                yield square

    def pseudo_moves(self, board: Board, origin: Square) -> Iterator[Move]:
        dr = self._forward()
        start_rank = 1 if self.color is Color.WHITE else 6
        last_rank = 7 if self.color is Color.WHITE else 0

        one = origin.offset(0, dr)
        if one is not None and board[one] is None:
            yield from self._maybe_promote(origin, one, last_rank)
            two = one.offset(0, dr)
            if origin.rank == start_rank and two is not None and board[two] is None:
                yield Move(origin, two)

        for target in self.attacks(board, origin):
            occupant = board[target]
            if occupant is not None and occupant.color is not self.color:
                yield from self._maybe_promote(origin, target, last_rank)
            elif occupant is None and target == board.en_passant:
                yield Move(origin, target, is_en_passant=True)

    @staticmethod
    def _maybe_promote(origin: Square, target: Square, last_rank: int) -> Iterator[Move]:
        if target.rank == last_rank:
            for promo in (PieceType.QUEEN, PieceType.ROOK, PieceType.BISHOP, PieceType.KNIGHT):
                yield Move(origin, target, promotion=promo)
        else:
            yield Move(origin, target)


_CLASSES: dict[PieceType, type[Piece]] = {
    PieceType.PAWN: Pawn,
    PieceType.KNIGHT: Knight,
    PieceType.BISHOP: Bishop,
    PieceType.ROOK: Rook,
    PieceType.QUEEN: Queen,
    PieceType.KING: King,
}
# Flyweight pool: pieces are immutable, so twelve instances serve every board in the process.
_POOL: dict[tuple[PieceType, Color], Piece] = {
    (t, c): cls(c) for t, cls in _CLASSES.items() for c in Color
}


def piece(kind: PieceType, color: Color) -> Piece:
    return _POOL[(kind, color)]


def piece_from_letter(letter: str) -> Piece:
    color = Color.WHITE if letter.isupper() else Color.BLACK
    try:
        return piece(PieceType(letter.lower()), color)
    except ValueError as exc:  # pragma: no cover - defensive
        raise FenError(f"unknown piece {letter!r}") from exc


# ---------------------------------------------------------------------------
# Memento for undo
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MoveRecord:
    move: Move
    moved: Piece
    captured: Piece | None
    captured_square: Square | None
    castling_rights: frozenset[tuple[Color, CastleSide]]
    en_passant: Square | None
    halfmove_clock: int
    fullmove_number: int


# ---------------------------------------------------------------------------
# Board: position plus the state the squares do not show
# ---------------------------------------------------------------------------

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class Board:
    def __init__(self) -> None:
        self._squares: list[Piece | None] = [None] * 64
        self.side_to_move: Color = Color.WHITE
        self.castling_rights: set[tuple[Color, CastleSide]] = set()
        self.en_passant: Square | None = None
        self.halfmove_clock = 0
        self.fullmove_number = 1
        self._history: list[MoveRecord] = []

    # -- construction -------------------------------------------------------

    @classmethod
    def from_fen(cls, fen: str = START_FEN) -> Board:
        parts = fen.split()
        if len(parts) < 4:
            raise FenError("FEN needs at least four fields")
        board = cls()
        ranks = parts[0].split("/")
        if len(ranks) != 8:
            raise FenError("FEN placement needs eight ranks")
        for row, line in enumerate(ranks):
            rank, file = 7 - row, 0
            for ch in line:
                if ch.isdigit():
                    file += int(ch)
                else:
                    board._squares[rank * 8 + file] = piece_from_letter(ch)
                    file += 1
            if file != 8:
                raise FenError(f"rank {rank + 1} does not describe eight files")
        board.side_to_move = Color.WHITE if parts[1] == "w" else Color.BLACK
        mapping = {
            "K": (Color.WHITE, CastleSide.KING),
            "Q": (Color.WHITE, CastleSide.QUEEN),
            "k": (Color.BLACK, CastleSide.KING),
            "q": (Color.BLACK, CastleSide.QUEEN),
        }
        board.castling_rights = {mapping[c] for c in parts[2] if c in mapping}
        board.en_passant = None if parts[3] == "-" else Square.parse(parts[3])
        board.halfmove_clock = int(parts[4]) if len(parts) > 4 else 0
        board.fullmove_number = int(parts[5]) if len(parts) > 5 else 1
        return board

    def to_fen(self) -> str:
        rows = []
        for rank in range(7, -1, -1):
            row, gap = "", 0
            for file in range(8):
                occupant = self._squares[rank * 8 + file]
                if occupant is None:
                    gap += 1
                    continue
                if gap:
                    row, gap = row + str(gap), 0
                row += occupant.letter
            rows.append(row + (str(gap) if gap else ""))
        order = [
            (Color.WHITE, CastleSide.KING, "K"),
            (Color.WHITE, CastleSide.QUEEN, "Q"),
            (Color.BLACK, CastleSide.KING, "k"),
            (Color.BLACK, CastleSide.QUEEN, "q"),
        ]
        rights = "".join(ch for c, s, ch in order if (c, s) in self.castling_rights) or "-"
        ep = str(self.en_passant) if self.en_passant else "-"
        return (
            f"{'/'.join(rows)} {self.side_to_move.value} {rights} {ep} "
            f"{self.halfmove_clock} {self.fullmove_number}"
        )

    # -- queries ------------------------------------------------------------

    def __getitem__(self, square: Square) -> Piece | None:
        return self._squares[square.rank * 8 + square.file]

    def _put(self, square: Square, occupant: Piece | None) -> None:
        self._squares[square.rank * 8 + square.file] = occupant

    def occupied(self, color: Color | None = None) -> Iterator[tuple[Square, Piece]]:
        for index, occupant in enumerate(self._squares):
            if occupant is not None and (color is None or occupant.color is color):
                yield Square(index % 8, index // 8), occupant

    def king_square(self, color: Color) -> Square:
        for square, occupant in self.occupied(color):
            if occupant.type is PieceType.KING:
                return square
        raise ChessError(f"no {color.value} king on the board")

    def is_attacked(self, square: Square, by: Color) -> bool:
        """Uses `attacks()` only, never `pseudo_moves()`, so castling cannot recurse into it."""
        return any(square in p.attacks(self, origin) for origin, p in self.occupied(by))

    def is_in_check(self, color: Color) -> bool:
        return self.is_attacked(self.king_square(color), color.opponent)

    def legal_moves(self) -> list[Move]:
        """Pseudo-legal generation plus a make/unmake filter: the simple, correct approach."""
        mover = self.side_to_move
        legal: list[Move] = []
        for origin, occupant in list(self.occupied(mover)):
            for move in occupant.pseudo_moves(self, origin):
                self.apply(move)
                if not self.is_in_check(mover):
                    legal.append(move)
                self.undo()
        return legal

    def status(self) -> GameStatus:
        if not self.legal_moves():
            return GameStatus.CHECKMATE if self.is_in_check(self.side_to_move) else GameStatus.STALEMATE
        if self.halfmove_clock >= 100:
            return GameStatus.FIFTY_MOVE_DRAW
        return GameStatus.CHECK if self.is_in_check(self.side_to_move) else GameStatus.IN_PROGRESS

    def render(self) -> str:
        lines = []
        for rank in range(7, -1, -1):
            cells = (self._squares[rank * 8 + f] for f in range(8))
            lines.append(f"{rank + 1} " + " ".join(c.letter if c else "." for c in cells))
        return "\n".join(lines) + "\n  a b c d e f g h"

    # -- mutation -----------------------------------------------------------

    def apply(self, move: Move) -> MoveRecord:
        """Applies a *pseudo-legal* move. `legal_moves` is what filters for king safety."""
        mover = self[move.origin]
        if mover is None:
            raise IllegalMoveError(f"no piece on {move.origin}")
        if mover.color is not self.side_to_move:
            raise IllegalMoveError(f"it is {self.side_to_move.value} to move")

        captured_square = move.target
        if move.is_en_passant:
            captured_square = Square(move.target.file, move.origin.rank)
        captured = self[captured_square]
        record = MoveRecord(
            move, mover, captured, captured_square if captured else None,
            frozenset(self.castling_rights), self.en_passant,
            self.halfmove_clock, self.fullmove_number,
        )

        if captured is not None:
            self._put(captured_square, None)
        self._put(move.origin, None)
        landed = piece(move.promotion, mover.color) if move.promotion else mover
        self._put(move.target, landed)

        if move.is_castle:
            home = move.origin.rank
            rook_from, rook_to = (7, 5) if move.target.file == 6 else (0, 3)
            rook = self[Square(rook_from, home)]
            self._put(Square(rook_from, home), None)
            self._put(Square(rook_to, home), rook)

        self._update_rights(move, mover, captured_square, captured)
        self.en_passant = (
            Square(move.origin.file, (move.origin.rank + move.target.rank) // 2)
            if mover.type is PieceType.PAWN and abs(move.target.rank - move.origin.rank) == 2
            else None
        )
        self.halfmove_clock = (
            0 if mover.type is PieceType.PAWN or captured is not None else self.halfmove_clock + 1
        )
        if self.side_to_move is Color.BLACK:
            self.fullmove_number += 1
        self.side_to_move = self.side_to_move.opponent
        self._history.append(record)
        return record

    def _update_rights(
        self, move: Move, mover: Piece, captured_square: Square, captured: Piece | None
    ) -> None:
        if mover.type is PieceType.KING:
            self.castling_rights -= {(mover.color, CastleSide.KING), (mover.color, CastleSide.QUEEN)}
        corners = {
            Square(0, 0): (Color.WHITE, CastleSide.QUEEN),
            Square(7, 0): (Color.WHITE, CastleSide.KING),
            Square(0, 7): (Color.BLACK, CastleSide.QUEEN),
            Square(7, 7): (Color.BLACK, CastleSide.KING),
        }
        # A rook that leaves home, or is captured on home, kills that side's right.
        for square in (move.origin, captured_square if captured else None):
            if square is not None and square in corners:
                self.castling_rights.discard(corners[square])

    def undo(self) -> MoveRecord:
        if not self._history:
            raise ChessError("no move to undo")
        record = self._history.pop()
        move = record.move
        self._put(move.target, None)
        self._put(move.origin, record.moved)
        if record.captured is not None and record.captured_square is not None:
            self._put(record.captured_square, record.captured)
        if move.is_castle:
            home = move.origin.rank
            rook_from, rook_to = (7, 5) if move.target.file == 6 else (0, 3)
            rook = self[Square(rook_to, home)]
            self._put(Square(rook_to, home), None)
            self._put(Square(rook_from, home), rook)
        self.castling_rights = set(record.castling_rights)
        self.en_passant = record.en_passant
        self.halfmove_clock = record.halfmove_clock
        self.fullmove_number = record.fullmove_number
        self.side_to_move = self.side_to_move.opponent
        return record


# ---------------------------------------------------------------------------
# Game: legality gate plus history
# ---------------------------------------------------------------------------


class Game:
    """Thin session over a `Board`: only legal moves get in, and every one is remembered."""

    def __init__(self, board: Board | None = None) -> None:
        self.board = board or Board.from_fen()
        self.history: list[Move] = []

    def play(self, uci: str) -> GameStatus:
        for candidate in self.board.legal_moves():
            if candidate.uci() == uci:
                self.board.apply(candidate)
                self.history.append(candidate)
                return self.board.status()
        raise IllegalMoveError(f"{uci} is not legal in position {self.board.to_fen()}")

    def play_all(self, ucis: Iterable[str]) -> GameStatus:
        status = self.board.status()
        for uci in ucis:
            status = self.play(uci)
        return status

    def takeback(self) -> Move:
        if not self.history:
            raise ChessError("no move to take back")
        self.board.undo()
        return self.history.pop()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    print("== 1. Opening position: 20 legal moves, and FEN round-trips ==")
    game = Game()
    opening = game.board.legal_moves()
    print(game.board.render())
    assert len(opening) == 20, f"expected 20 opening moves, got {len(opening)}"
    assert game.board.to_fen() == START_FEN
    print(f"legal moves for white: {len(opening)}  status={game.board.status().value}")

    print("\n== 2. Scholar's mate ends the game ==")
    status = game.play_all(["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"])
    print("moves:", " ".join(m.uci() for m in game.history))
    print(f"status={status.value}, black legal replies={len(game.board.legal_moves())}")
    assert status is GameStatus.CHECKMATE
    assert game.board.is_in_check(Color.BLACK)

    print("\n== 3. Castling moves the rook too, and undo restores the position exactly ==")
    b = Board.from_fen("r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1")
    before = b.to_fen()
    castles = [m.uci() for m in b.legal_moves() if m.is_castle]
    print(f"available castles: {sorted(castles)}")
    assert sorted(castles) == ["e1c1", "e1g1"]
    b.apply(next(m for m in b.legal_moves() if m.uci() == "e1g1"))
    assert b[Square.parse("g1")].type is PieceType.KING
    assert b[Square.parse("f1")].type is PieceType.ROOK, "rook must jump to f1"
    assert not b.castling_rights & {(Color.WHITE, CastleSide.KING), (Color.WHITE, CastleSide.QUEEN)}
    print("after e1g1:", b.to_fen())
    b.undo()
    assert b.to_fen() == before, "undo must restore squares, rights, clocks and side to move"
    print("after undo: ", b.to_fen())

    print("\n== 4. You may not castle out of, through, or into check ==")
    through = Board.from_fen("4k3/8/8/8/8/8/5q2/R3K2R w KQ - 0 1")  # f2 queen hits f1 and e1
    assert not [m for m in through.legal_moves() if m.is_castle], "f1 attacked blocks O-O"
    blocked = Board.from_fen("4k3/8/8/8/8/8/6q1/R3K2R w KQ - 0 1")  # g2 queen hits g1
    sides = [m.uci() for m in blocked.legal_moves() if m.is_castle]
    print(f"queen on g2 -> castles available: {sides}")
    assert sides == ["e1c1"], "kingside is out, queenside survives"

    print("\n== 5. En passant captures a pawn that is not on the target square ==")
    ep = Board.from_fen("4k3/3p4/8/4P3/8/8/8/4K3 b - - 0 1")
    ep.apply(next(m for m in ep.legal_moves() if m.uci() == "d7d5"))
    assert ep.en_passant == Square.parse("d6"), "double push must set the en-passant target"
    capture = next(m for m in ep.legal_moves() if m.is_en_passant)
    print(f"black played d7d5; white replies {capture.uci()} (en passant)")
    ep.apply(capture)
    assert ep[Square.parse("d5")] is None, "the captured pawn was on d5, not d6"
    assert ep[Square.parse("d6")].type is PieceType.PAWN
    ep.undo()
    assert ep[Square.parse("d5")].type is PieceType.PAWN, "undo must resurrect the pawn on d5"
    print("undo restored the black pawn on d5")

    print("\n== 6. A pinned piece has no moves ==")
    pin = Board.from_fen("4r2k/8/8/8/8/8/4N3/4K3 w - - 0 1")
    knight_moves = [m for m in pin.legal_moves() if m.origin == Square.parse("e2")]
    print(f"knight on e2 pinned by the rook on e8 -> {len(knight_moves)} legal knight moves")
    assert knight_moves == [], "moving the knight would expose the king"

    print("\n== 7. Stalemate is not checkmate ==")
    stale = Board.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    print(f"black to move: status={stale.status().value}, in_check={stale.is_in_check(Color.BLACK)}")
    assert stale.status() is GameStatus.STALEMATE and not stale.is_in_check(Color.BLACK)

    print("\n== 8. Promotion offers four pieces, and illegal input is refused ==")
    promo = Game(Board.from_fen("4k3/P7/8/8/8/8/8/4K3 w - - 0 1"))
    options = sorted(m.uci() for m in promo.board.legal_moves() if m.promotion)
    print("promotion moves:", options)
    assert options == ["a7a8b", "a7a8n", "a7a8q", "a7a8r"]
    promo.play("a7a8n")
    assert promo.board[Square.parse("a8")].type is PieceType.KNIGHT
    try:
        promo.play("e1e3")
    except IllegalMoveError as exc:
        print(f"rejected: {type(exc).__name__}: {str(exc).split(' in position')[0]}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a two-square king move must be illegal")

    print("\nAll chess invariants held.")


if __name__ == "__main__":
    demo()
