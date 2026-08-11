# Chess

> Model a chess position well enough to generate exactly the legal moves - including castling,
> en passant and promotion - and to take any move back without losing a bit of state.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/chess)

## Problem


You are asked to design chess. Not an engine that plays well - nobody expects a search in
forty-five minutes - but the object model underneath one: pieces, a board, a move, and the rule
that decides whether a move is allowed. The moment you start writing it you discover that chess has
one hard rule and five easy ones. The easy ones are how each piece steps. The hard one is that a
move is illegal if it leaves your own king attacked, which means legality is not a property of a
move in isolation but of the position that results from it.

That single observation reorganises the whole design. If you try to encode "do not move a pinned
piece" as a rule inside `Knight`, you will write pin detection, discovered-check detection and
double-check detection by hand and get them wrong. If instead you separate pseudo-legal generation
(what the piece's movement rule permits) from legality (make the move, ask whether your king is
attacked, unmake it), every one of those cases falls out for free and the piece classes stay four
lines long. That make/unmake filter is the design.

The other thing that separates a good answer from an average one is noticing how much state is not
on the board. Castling rights outlive the king's position - once the rook on h1 has moved, you
cannot castle kingside even after it comes back. En passant is legal for exactly one ply. The
fifty-move counter resets on a pawn move or capture. All of it must be captured in a memento if
undo is going to be exact, and "exact" is testable: apply a move, undo it, and the FEN must be
byte-identical to what you started with.

## Requirements


### Functional

1. Represent a full position: piece placement, side to move, castling rights, en-passant target,
   halfmove clock and fullmove number.
2. Generate all pseudo-legal moves for each piece type, including sliding pieces blocked by
   occupancy.
3. Filter to legal moves by excluding any move that leaves the mover's own king attacked.
4. Support castling on both sides, refusing it when rights are gone, squares are occupied, or the
   king starts in, passes through, or lands on an attacked square.
5. Support en passant capture, including the fact that the captured pawn is not on the target
   square, and set the target only after a double push.
6. Support pawn promotion to queen, rook, bishop or knight as four distinct moves.
7. Report game status: in progress, check, checkmate, stalemate, fifty-move draw.
8. Apply and undo any move exactly, restoring every piece of auxiliary state.
9. Load and emit FEN so positions can be set up and compared.

### Non-functional

Single-threaded and confined: one `Board` has one owner. Move application and undo must be O(1)
allocations - the search that will eventually sit on top makes and unmakes millions of moves, so
copying the board per node is not acceptable even though it would be simpler. Correctness is
verified by perft (counting leaf nodes of the move tree to a fixed depth and comparing against
published values); this implementation matches on the start position and on the standard
castling-and-en-passant torture position through depth three.

### Out of scope

Search, evaluation and anything resembling playing strength. Also out of scope: SAN parsing and
disambiguation, threefold repetition (which needs a position-hash history rather than the last
move), insufficient-material draws, clocks, PGN, and variants. Moves are given in long algebraic
form (`e2e4`, `a7a8q`), which is unambiguous and needs no parser.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Game.play(uci) -> GameStatus`
The safe entry point, and the only one that enforces legality.
- **Caller must** pass long algebraic notation (`e2e4`, `e1g1` for a castle, `a7a8q` for a
  promotion). There is no SAN parser and no disambiguation.
- **Guarantees** the move is matched against the full legal move list before anything is touched, so
  a position can never be corrupted through this method. Returns the status of the position **after**
  the move: in progress, check, checkmate, stalemate or the fifty-move draw.
- **Raises** `IllegalMoveError` — including for a move that is legal in isolation but leaves your own
  king in check. The board is unchanged and it is still the same side to move.

### `Game.play_all(ucis) -> GameStatus` / `Game.takeback() -> Move`
`play_all` is **not atomic**: it applies moves one at a time and an `IllegalMoveError` partway
through leaves the earlier moves played. `takeback` reverses exactly one ply, board state and
history together, and **raises** `ChessError` on an empty history.

### `Board.legal_moves() -> list[Move]`
- **Guarantees** every move returned is fully legal — pins, discovered checks, double check, castling
  through an attacked square and en-passant-discovered-check are all already filtered out. An empty
  list means checkmate or stalemate, and `status()` is what tells you which.
- **Snapshot:** the list is computed for the position as it stands. Applying any move invalidates the
  rest of it, so never iterate it while mutating the board.

### `Board.status() -> GameStatus`
- **Guarantees** correct terminal detection, at the cost of generating every legal move on each call.
  Not free — do not call it per node of a search.
- **Guarantees nothing** about threefold repetition or insufficient material: those are out of scope
  and a caller must not read "in progress" as "not a draw".

### `Board.apply(move) -> MoveRecord` / `Board.undo() -> MoveRecord`
The escape hatch for code that has already established legality, such as a search.
- **Caller must** pass a move that is pseudo-legal in the current position. `apply` checks only that
  the origin holds a piece of the side to move; anything else silently produces a nonsense position.
  **This is the one place the design trades safety for speed, and it is deliberate.**
- **Guarantees** the returned `MoveRecord` carries everything overwritten — the captured piece *and
  the square it stood on*, castling rights, the en-passant square and both clocks — so `undo` is an
  exact inverse. Castling rights and the en-passant square are **not** derivable from the resulting
  position, which is why the record exists.
- **Raises** `IllegalMoveError` from `apply` only for an empty or wrong-coloured origin; `ChessError`
  from `undo` on an empty stack.

### `Board.from_fen(fen) -> Board` / `Board.to_fen() -> str`
- **Guarantees** a full round trip: castling rights, en-passant target and both clocks survive, which
  is exactly what makes the FEN comparison a usable regression test for `undo`.
- **Raises** `FenError` on a malformed field.

### Read-only views
`board[square]`, `board.occupied(color)`, `board.is_in_check(color)`, `board.king_square(color)`,
`board.render()`, and `game.history`. `is_attacked(square, by)` answers the question for an **empty**
square too — which is what castling needs and a moves-only model cannot express.
- **Not thread-safe, by design.** `Board` mutates in place; two threads sharing one is a data race
  with no cheap fix. Give each game or search worker its own board.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
