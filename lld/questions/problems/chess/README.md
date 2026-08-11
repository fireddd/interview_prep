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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Color` | Enum of the two sides, with `opponent` |
| `PieceType` | Enum of the six piece kinds, keyed by their FEN letter |
| `CastleSide` | Enum distinguishing kingside from queenside rights |
| `Square` | Frozen file/rank value object with algebraic parsing and bounds-checked `offset` |
| `Move` | Frozen origin/target plus the three flags that make a move special: promotion, castle, en passant |
| `GameStatus` | Enum of position outcomes |
| `Piece` | ABC: knows colour and movement rule, never its own square; `attacks` is abstract, `pseudo_moves` is the template |
| `_Slider` | Shared ray-walking implementation for rook, bishop and queen |
| `_Stepper` | Shared fixed-offset implementation for knight and king |
| `Rook`, `Bishop`, `Queen`, `Knight` | Direction and step tables only |
| `King` | Steps plus castling generation, which is the only move that reads board-level rights |
| `Pawn` | The irregular piece: push, double push, diagonal capture, en passant, promotion |
| `MoveRecord` | Memento holding everything `apply` overwrote, so `undo` is exact |
| `Board` | Owns the 64 squares and the invisible state; applies, undoes, detects attacks and checks, generates legal moves, reads and writes FEN |
| `Game` | Session over a board: admits only legal moves, keeps the move history, supports takeback |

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

## Design evolution

### V1 — each piece generates its own moves

A class per piece kind with a `moves(board)`: the rook walks rays until blocked, the knight steps
its offsets, the pawn pushes. Geometry is most of chess.

**What breaks.** A white knight on e2, white king on e1, black rook on e8. The knight's geometry
offers eight squares and every one loses the king. Legality belongs to the position a move
produces, so nothing local can decide it.

### V2 — generate pseudo-legal, then make/unmake to filter

`legal_moves` plays each candidate, asks `is_in_check(mover)`, and takes it back. Pins, blocking a
check and walking into an attack fall out of one rule instead of three routines.

**What breaks.** Taking it back. Undoing `e1g1` must move a rook nobody mentioned; undoing `e5d6`
must resurrect a pawn that was never on the target square. And nothing on the board records that
black's h-rook once moved or that a double push just happened — `castling_rights`, `en_passant`
and `halfmove_clock` are not derivable from the 64 squares.

### V3 — a memento of everything `apply` overwrote

`MoveRecord` snapshots the captured piece *and its square*, the rights, the en-passant target and
both clocks before anything is touched. A FEN round-trip is the test: a forgotten field shows up
as a diff.

**What breaks.** Castling asks whether f1 is attacked, and if "attacked" means "appears in
someone's move list", the enemy king's list generates *its* castles, which asks who attacks *its*
f-file — straight into recursion.

### V4 — `attacks()` as the primitive, pieces as flyweights

`attacks` is abstract and `pseudo_moves` a template over it, so `is_attacked` consults only the
former and castling cannot recurse. A piece never learns its square, so twelve shared instances
serve every board while `Board` owns all position.

**What it costs.** The filter applies and undoes a move per pseudo-legal candidate — an order of
magnitude more mutations than moves returned. Pin masks and check-evasion generation are the
engine answer; that path is named, not built.

## Design patterns

**Template Method** is what keeps the piece classes tiny. `Piece.pseudo_moves` is written once:
for every square you attack, if it is empty or holds an enemy, that is a move. `Rook` and `Knight`
therefore contribute nothing but a tuple of directions. `Pawn` overrides it entirely, because a
pawn is the one piece whose moves and attacks are different sets, and `King` extends it to append
castling. The split between the abstract `attacks` and the concrete `pseudo_moves` is not
decoration - it is the reason `is_attacked` can ask "does anything hit this empty square", which
castling needs and a moves-only model cannot answer.

**Flyweight**: pieces are immutable (colour and type, nothing else), so the module builds twelve
instances in `_POOL` and every board on the heap shares them. This is the pattern's textbook case -
intrinsic state in the shared object, extrinsic state (the square) in the context - and it has a
practical payoff beyond memory: a captured piece can be stashed in a memento and restored by
reference with no cloning question to answer.

**Memento**: `MoveRecord` captures the moved piece, the captured piece and *where it was*, the
castling rights, the en-passant square and both clocks. `Board.undo` replays them backwards. The
alternative - recomputing the previous state from the position - is impossible, because castling
rights and the en-passant square are not derivable from the board.

**Factory**: `piece_from_letter` and `Board.from_fen` turn text into objects, keeping the FEN
grammar in exactly one place so the rest of the code never parses a character.

## Key decisions and trade-offs

I chose pseudo-legal generation plus a make/unmake legality filter over generating strictly legal
moves directly. The filter costs an apply-and-undo per candidate move, roughly a 30-40x slowdown
against a real engine that computes pin rays and check evasions up front. I took it because it is
provably correct with no special cases: pins, discovered checks, double check and "the king cannot
step along the ray that attacks it" all fall out of one rule. If this had to feed a search, I would
add a pinned-piece mask and a check-evasion generator, keeping the filter as the reference
implementation to test the fast one against.

I chose an array of 64 nullable piece references over bitboards. Bitboards are between one and two
orders of magnitude faster and are what every serious engine uses, but they turn every rule into
shift-and-mask arithmetic that reads like nothing at all on a whiteboard. For a design interview
the mailbox representation shows the object model, which is what is being graded. I would flip the
moment performance entered the requirements, and I would keep `Board`'s public API identical while
doing it - that the representation is swappable is the point.

I chose to put castling in `King.pseudo_moves` rather than in a separate `MoveGenerator`. It is the
king's move, so it belongs to the king, and keeping it there means `Board.legal_moves` has zero
special cases. The cost is that `King` reaches back into `Board.castling_rights` and
`Board.is_attacked`, which is a coupling the other pieces do not have. That coupling is exactly why
`is_attacked` is implemented over `attacks()` and never over `pseudo_moves()`: if it used
`pseudo_moves`, generating a castle would ask whether a square is attacked, which would generate a
castle, and the recursion would not terminate.

I chose to keep `Board` mutable with explicit undo rather than making positions immutable and
returning new boards. Immutable positions are easier to reason about and trivially thread-safe, and
for a UI that is the right call. But a chess board is the canonical case where make/unmake wins:
the state is large, the delta is tiny, and the access pattern is a depth-first walk that always
comes back. The price is that `Board` is not safe to share, which I accept and document rather than
paper over with a lock.

I chose to model status as a single `status()` call that runs move generation. It is O(moves) to
ask "is this checkmate", which is wasteful if you call it every ply. A real engine gets this for
free because it already generated the moves; if that mattered here I would have `legal_moves`
return a small result object carrying both the list and the status.

## Concurrency and failure modes

There is no concurrency in this design and adding it would be a mistake at this level: `Board`
mutates in place, so two threads sharing one is a data race with no cheap fix. The correct shape for
a multi-game server is one board per game confined to one thread or one actor, with the game loop
serialising moves - thread safety by ownership, not by locking. For a parallel search you would
give each worker its own board copied once at the root, which is the standard answer.

The real failure modes are state-corruption ones. If `apply` is called with a move that was not
generated for the current position, the board silently enters a nonsense state - `apply` checks
only that the origin holds a piece of the side to move, because a full legality re-check would
double the cost of the search. `Game.play` is the gate that enforces legality; calling `Board.apply`
directly is the documented escape hatch for search code that already knows its move is legal.

Undo is the other sharp edge. Every mutation in `apply` must have an exact inverse in `undo`, and
the two are written as mirror images on purpose. The failure this design defends against is the
classic one: forgetting that castling rights are lost permanently, so undoing `O-O` leaves the king
back on e1 with no right to castle. The FEN round-trip assertion in the demo exists precisely to
catch that class of bug, and perft catches the rest - a single mishandled en-passant edge shows up
as a wrong node count at depth three.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A move that is legal in isolation but illegal because it leaves your own king in check — including the pinned-piece and en-passant-discovered-check cases.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Pieces are polymorphic; movement is a method, not a switch on a character.
- Board coordinates are a type, and off-board access is impossible rather than caught.

### Senior — expected
- Pseudo-legal generation and legality filtering are separate stages — this separation is what makes check detection tractable.
- Castling, en passant and promotion are handled with their real preconditions, including the rights-lost-on-move rules.
- Move application is reversible, so legality can be tested by make/unmake.

### Staff — differentiators
- Handles the discovered-check cases rather than only direct attacks on the king.
- Separates game state that is board-derivable from state that must be carried (castling rights, en passant square, halfmove clock) and can say why.
- Discusses what changes if the engine must later search, not merely validate.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Building `Pawn`, `Knight` and the rest as subclasses that each reimplement bounds checking and
occupancy. The movement rules differ in one tuple of offsets; the walking logic does not.

Encoding pin detection by hand. Candidates who do this write two hundred lines and still miss the
case where a king in double check may only move, or where en passant exposes the king along a rank
because two pawns leave the fifth rank at once.

Forgetting that `is_attacked` must consider empty squares. Generating pawn attacks only where an
enemy piece stands makes castling through check look legal, and it is a bug that no simple game will
surface.

Treating en passant as a capture on the target square. The captured pawn is one rank away, and undo
has to restore it there, which is why `MoveRecord` stores the captured square separately.

Storing the square inside the piece. It duplicates the board's map, and now every move has two
places to update and one of them will drift.

Losing castling rights only when the king or rook moves, and not when a rook is *captured* on its
home square. Both `move.origin` and the captured square have to be checked against the four corners.

Making `undo` restore the board but not the halfmove clock or the en-passant square. It looks
correct until a search revisits a position and generates a phantom en-passant capture.

## Follow-up questions

1. **How would you add threefold repetition?** A position is repeated when placement, side to move,
   castling rights and en-passant square all match. Hash those four into a Zobrist key, keep a
   count per key in a stack that pushes on apply and pops on undo, and declare a draw at three.
2. **How would you add SAN (`Nf3`, `exd5`, `O-O`)?** Generate the legal moves first, then render or
   parse against that list. Disambiguation is a function of the candidate set - if two knights can
   reach f3 you add the file, and if they share a file you add the rank - which is why SAN must be
   built on top of move generation rather than beside it.
3. **How would you make this fast enough for a search?** Bitboards for occupancy and attacks,
   incremental Zobrist hashing in `apply`/`undo`, a pinned-piece mask so most moves skip the
   make/unmake filter, and staged generation (captures first) for better alpha-beta ordering. Keep
   the current implementation as the oracle in a perft-based test.
4. **How do you support Chess960?** Castling stops being "e1 to g1" and becomes "king and rook end
   on g1/f1 wherever they started". Store rook start files in the position, express castling rights
   as those files, and rewrite `_castles` in terms of them - which is contained precisely because
   castling lives in one method.
5. **How would you support undo across a network game with two clients?** Move application becomes
   a command applied to an authoritative server-side board, with a per-game sequence number so a
   replayed message is idempotent. Takeback becomes a negotiated request, not a local operation,
   because both clients must agree on the resulting position.
6. **How would you persist a game?** The move list plus the starting FEN is the whole state and
   replays in microseconds; storing a FEN per ply is larger and can drift. Persist both if you want
   O(1) seek to an arbitrary ply.
7. **How would you add a draw offer, resignation and a clock?** Those are session concerns, not
   position concerns - they belong in `Game`, which already owns history. The clock wants an
   injectable time source so tests do not sleep.
8. **How would you test this?** Perft against published counts is the industry-standard answer: it
   exercises castling, en passant, promotion and check evasion in combination in a way that
   hand-written cases never do, and a single wrong count localises the bug by depth.

## Complexity

Let p be the number of pieces on the board (at most 32) and m the number of pseudo-legal moves
(typically 20-40, at most 218). `Piece.attacks` is O(1) for steppers and O(8) ray length for
sliders. `Board.is_attacked` is O(p * 8) since it walks every enemy piece's attack set.
`Board.is_in_check` adds an O(64) king lookup, which a real implementation would cache.
`Board.apply` and `Board.undo` are O(1) - a handful of array writes plus one small frozenset copy
for the rights. `Board.legal_moves` is O(m * p * 8), dominated by the make/unmake filter's check
test. Space is O(64) for the position plus O(1) per move in the history, and the twelve flyweight
pieces are shared process-wide.

## Run it

```bash
python3 problems/chess/solution.py
```

The demo counts the twenty opening moves, plays Scholar's mate to a verified checkmate, castles and
proves undo restores the FEN byte for byte, shows castling refused through an attacked square,
executes an en passant capture and takes it back, demonstrates that a pinned knight has zero legal
moves, distinguishes stalemate from checkmate, and lists the four promotion choices before
rejecting an illegal king move.
