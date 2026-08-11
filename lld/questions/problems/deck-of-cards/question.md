# Deck of Cards

> Design a deck of cards good enough that blackjack and poker are both built on it without the
> deck learning either game's rules.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/deck-of-cards)

## Problem


Fifty-two cards, four suits, thirteen ranks. Shuffle, deal, evaluate. The reason this appears in
interviews so often is that it is a component-design question wearing a game's clothing: the deck is
a library, and the grading criterion is whether it stays a library. The failure mode is specific and
predictable - a candidate writes `Card.value()` returning 10 for a king, and the deck now believes in
blackjack. Two questions later the interviewer asks for poker, where a king is worth thirteen and an
ace is either fourteen or one depending on the straight, and the value method has to grow a
game parameter.

The right cut is that a card has a *rank* and a *suit* and no value. Rank has a natural order,
because ordering cards is universal. What a rank is worth is a game rule, so it lives in an
evaluator: `BlackjackEvaluator` knows an ace is eleven until that busts, `PokerEvaluator` knows an
ace is high except in the wheel. The same `Card` objects flow through both, and the demo evaluates
the same deck under both rule sets to prove it.

The second thing worth designing rather than assuming is the shuffle. `random.shuffle` is the right
answer for a game, but the question "is your shuffle uniform, and does it matter" is where the
interesting discussion lives - a physical riffle needs about seven passes to mix a deck, and modelling
that badly is how online card rooms end up with predictable decks. Making shuffling a strategy costs
one interface and makes the deterministic test possible, which is worth more than the pattern points.

## Requirements


### Functional

1. Model a card as an immutable, hashable value object of rank and suit, with a compact string form
   and a parser for fixtures.
2. Build a standard 52-card deck, or a multi-pack shoe.
3. Shuffle through a pluggable strategy; every strategy must be a permutation.
4. Draw one card or draw many atomically, failing rather than dealing short.
5. Deal round-robin to a set of hands.
6. Cut the deck, burn cards, and return dealt cards to the deck on reshuffle.
7. Evaluate a hand through a pluggable evaluator, with blackjack and five-card poker both
   implemented.
8. Compare two hand values within a game, including kicker tie-breaks, and refuse to compare across
   games.
9. Track a shoe's penetration and report when it needs reshuffling.

### Non-functional

Thread-safe drawing: the deck is the one genuinely contended resource at a table, and a draw is a
read-modify-write, so it takes a lock. Everything else - cards, hand values - is immutable and needs
none. Deterministic given a seeded RNG, so a dealt hand can be reproduced exactly in a test. Card and
hand-value objects use `slots` and are cheap to create, because a simulation deals millions of hands.

### Out of scope

Betting, chips, table limits, insurance, splitting and doubling, and the actual turn structure of
either game - this is the deck and the evaluators, not the casino. Also out of scope: seven-card
poker evaluation (choosing the best five from seven), jokers and wild cards, and card counting.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Card(rank, suit)` / `Card.parse('AS') -> Card`
- **Guarantees** frozen, hashable and shareable across threads without synchronisation. A card has a
  rank and a suit and **no value** — what a rank is worth is a game rule and lives in an evaluator.
- **Raises** `CardError` on a malformed two-character code.
- Ordering exists but breaks ties by suit letter, which is **arbitrary**: do not read `a < b` as a
  game-meaningful ranking.

### `Deck.standard(packs=1) -> Deck` / `Shoe(packs=6, penetration=0.75)`
Constructs the full cross product in one place, so nobody hand-builds a 51-card deck. `Shoe`
**raises** `CardError` for a penetration outside (0, 1).

### `draw() -> Card`
- **Guarantees** thread safety: the pop and the record of what was dealt happen under one lock, so
  two concurrent drawers can never receive the same card.
- **Raises** `EmptyDeckError` rather than returning `None`.

### `draw_many(count) -> list[Card]` / `burn(count=1) -> list[Card]`
- **Guarantees atomicity**: either you get all `count` cards, or the deck is **completely untouched**.
  A failed deal never leaves a half-dealt table. `burn` is the same operation with the result
  discarded by convention.
- **Raises** `EmptyDeckError` before drawing anything.

### `shuffle(strategy) -> None`
- **Guarantees** dealt cards are **returned to the deck** first — this is a table reshuffle, not a
  shuffle of the remainder — and that the result is a permutation of the same multiset.
- Under the same lock as drawing, so it cannot interleave with a deal in flight.

### `cut(index) -> None`
Rotates the stack. **Raises** `CardError` for an index at or beyond either end, because a cut that
moves nothing is a caller bug.

### `Dealer.deal(hands, cards_each) -> None`
- **Guarantees** round-robin order — one card to each hand, then round again — which is what a human
  does and what determines who gets what under an imperfect shuffle.
- **Raises** `EmptyDeckError` up front if the total needed exceeds what remains.
- **Not atomic across the whole deal.** The count check and the draws are separate operations, so two
  dealers sharing one deck can both pass the check and then run it dry. Correct for one dealer per
  deck, which is the physical arrangement; a shared deck needs the acquisition to be a single
  `draw_many`.

### `HandEvaluator.evaluate(cards) -> HandValue`
- **Guarantees** the deck and the cards are unchanged — evaluation is a pure read.
- **Guarantees** blackjack aces are demoted from eleven while the total busts, so any number of aces
  is handled, and that poker recognises the wheel (A-2-3-4-5 is a straight to the five).
- **Guarantees** same-category poker hands compare correctly by a **tiebreak tuple**, not a single
  score, which is what makes A-A-K beat A-A-Q rather than tie with it.
- **Raises** `InvalidHandError` on the wrong number of cards for the game.

### `HandValue` comparison
- **Raises `TypeError` on a cross-game comparison.** A blackjack twenty and a poker flush are not
  comparable in any meaningful sense, and silently comparing their sort keys would produce a
  plausible-looking wrong answer — the worst possible outcome. Failing at the boundary is the whole
  reason the base class exists.

### Read-only views
`len(deck)`, `deck.remaining`, `deck.dealt` (a tuple copy), iteration over the deck (also a copy),
`shoe.needs_reshuffle`, `hand.cards`, and each value's `describe()`.
- **Snapshot vs live:** `remaining` and `needs_reshuffle` are snapshots that are stale the instant
  they return. Harmless for a cut-card prompt; do **not** check them and then draw — call `draw` or
  `draw_many` and handle `EmptyDeckError`.
- There is deliberately no `Game`, `Player` or `Table` here. Those belong to blackjack and poker, and
  pulling them in is exactly the coupling this problem tests for.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
