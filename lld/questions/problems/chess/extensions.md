# Extensions — Chess

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Chess is single-threaded here, so none of these are about concurrency. They are about where a rule
belongs, and what a generator is allowed to promise.

## Extension 1 — Threefold and fivefold repetition *(SDE-1)*

**Ask.** `Board.status()` never reports a repetition draw, and the contract says so out loud: *a
caller must not read "in progress" as "not a draw."* Supply the missing rule.

**Requirements.**
1. A position occurring three times is claimable as a draw; five times is automatic.
2. Positions compare by placement, side to move, castling rights and en-passant square — not by
   move number or clocks.
3. `Board` is not modified.

**Contract delta.** None to `Board`. `Game` gains a repetition report that `status()` still does
not make.

**Why this tier.** The seam is `Game`, not `Board` — and picking the right one is the whole
exercise. Counting inside `Board.apply` looks natural and is wrong: `legal_moves()` applies and
undoes every candidate to filter for king safety, so an apply-side counter would see ~30 phantom
positions per real ply. `Game.play` is the only place a position becomes *played*. The comparison
key is free — `to_fen()`'s first four fields are exactly the four components, and its last two are
exactly the ones to exclude.

Solution: [`extension_1_threefold.py`](extension_1_threefold.py)

## Extension 2 — SAN rendering, parsing and atomic PGN import *(Senior)*

**Ask.** The engine speaks UCI (`g1f3`). Humans and every PGN file speak SAN (`Nf3`, `exd6`,
`Qa3c1`, `Qxf7#`). Render it, parse it, and import a whole game.

**Requirements.**
1. Render any legal move to correct SAN, including minimal disambiguation.
2. Parse SAN back to a move against a given position.
3. PGN import is atomic: a file that goes wrong at move 30 leaves the game untouched.

**Contract delta.** New rendering and parsing entry points; the board's own API is unchanged.

**Why this tier.** UCI is a pure function of the move; SAN is not. One token needs *two*
positions. The piece letter, the `x` and above all the disambiguation come from the position
**before** — and specifically from `legal_moves()`, not the pseudo-legal set, because a knight
that could reach the square but is pinned is not a rival and must not force a disambiguating file
onto its colleague. The `+`/`#` suffix comes from the position **after**, so rendering must apply
and undo. Getting that ordering wrong produces tokens that are subtly, unfalsifiably wrong.

Solution: [`extension_2_san_notation.py`](extension_2_san_notation.py)

## Extension 3 — One generator, two clients, two different promises *(Staff)*

**Ask.** Add a search. It needs moves from the same board the validator uses.

**Requirements.**
1. The validator keeps its current guarantee, unchanged.
2. The search gets candidates lazily, captures first, without paying the validator's price.
3. State precisely what each client is promised, and make the weaker promise safe to rely on.

**The tension.** `Board.legal_moves()` makes the strongest promise in the codebase — *every move
in this list is legal* — and buys it with a make/unmake and an `is_in_check` per candidate. For a
UI drawing dots, or a server rejecting a cheat, that is exactly right and the cost is irrelevant
at one call per human move.

A search wants the opposite trade and pays twice over against that promise: every legal move is
applied and undone once to vet it, then applied again to descend into it; and at a node where
alpha-beta cuts off after one child, the other ~30 candidates were vetted for nothing. That work
is pure loss.

So the same method cannot serve both. The resolution is two entry points with two *stated*
guarantees — vetted-and-complete for the validator, pseudo-legal-and-lazy for the search, with the
legality check moved to where the search was going to apply the move anyway. The interesting part
is not the speed, it is writing down the weaker promise precisely enough that a caller cannot
misuse it.

Solution: [`extension_3_dual_generator.py`](extension_3_dual_generator.py)
