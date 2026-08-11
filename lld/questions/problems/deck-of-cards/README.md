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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Suit` | Enum of the four suits, carrying both a letter and a display symbol |
| `Rank` | Enum of the thirteen ranks with a natural order and a symbol - but no game value |
| `Card` | Frozen, hashable rank-and-suit value object with a two-character parser |
| `ShuffleStrategy` | Abstract permutation of a card list |
| `FisherYatesShuffle` | Uniform over all orderings, using an injected `random.Random` |
| `RiffleShuffle` | Models a physical riffle with a configurable number of passes |
| `NoShuffle` | Identity permutation, for deterministic dealing tests |
| `Deck` | Ordered stack: shuffle, draw, draw many atomically, burn, cut; lock-protected |
| `Shoe` | Multi-pack deck with a penetration threshold and a `needs_reshuffle` flag |
| `Hand` | A named collection of cards |
| `Dealer` | Deals round-robin from a deck to a set of hands |
| `HandValue` | Abstract comparable hand value; refuses cross-game comparison |
| `BlackjackValue` | Total, soft flag, natural flag, bust derived |
| `BlackjackEvaluator` | Ace demotion, face cards as ten, natural detection |
| `PokerCategory` | Enum of the nine five-card categories, ordered by strength |
| `PokerHandValue` | Category plus the tiebreak tuple that resolves same-category hands |
| `PokerEvaluator` | Five-card evaluation including the wheel straight and kicker ordering |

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

## Design evolution

### V1 — a deck that knows blackjack

Build 52 cards, give each a `value`, shuffle with `random.shuffle`, add `hand_total()` that sums a
hand and demotes aces.

**What breaks.** Poker. A card's value is not a property of the card: an ace is eleven-or-one at
blackjack and the top rank at poker. Anything numeric on `Card` makes the second game a rewrite.

### V2 — the deck knows nothing, evaluators know the game

`Rank` carries only the natural ordering and `Card` is a frozen value object; `HandEvaluator`
implementations own everything game-specific.

**What breaks.** Returning a number. A natural and a made 21 are both 21 and the natural wins; a
bust on 22 must lose to a 17 despite being larger. At poker, A A 8 8 K and A A 8 8 Q differ only
in the kicker.

### V3 — hand values that sort, and refuse to sort against each other

Each evaluator returns a `HandValue` with a `sort_key` tuple: bust collapses to `(0, 0)`, poker is
`(category, *tiebreak)` ordered by count *then* rank so trips precede the kicker. Both keys are int
tuples, so `__lt__` raises `TypeError` across games rather than answering.

**What breaks.** The boring parts. A five-card deal to four players that runs out on the
eighteenth card has already mutated three hands, and `random.shuffle` is only one of the shuffles
a casino simulation wants.

### V4 — shuffling as a strategy, dealing as all-or-nothing

Every `ShuffleStrategy` holds one invariant — same multiset in, same multiset out — with
`NoShuffle` as the identity that makes a dealing test deterministic. `draw_many` checks the count
before drawing anything, and `Dealer` goes round-robin.

**What it costs.** `_dealt` roughly doubles the deck's memory purely to make reshuffle exact, and
`Deck` locks every draw because a draw is read-modify-write on the one object a table of player
threads shares.

## Design patterns

**Strategy** twice, and the second one is the point of the problem. `ShuffleStrategy` is the
conventional use - three implementations, one of them the identity so tests are deterministic.
`HandEvaluator` is the load-bearing one: it is what keeps every game rule out of `Deck` and `Card`.
Adding baccarat is a new evaluator and zero edits, and that claim is checked by the demo running
both existing evaluators over cards from the same factory.

**Value Object** for `Card`, `BlackjackValue` and `PokerHandValue`. `Card` being frozen and hashable
is what lets the demo assert "twenty dealt cards, twenty distinct" with a set, and what makes cards
safe to share across threads without a thought. `PokerHandValue` carrying a *tiebreak tuple* rather
than a single score is the design detail that makes comparison correct: A-A-K beats A-A-Q because
the tuples differ at the third element, and no arithmetic hash of a hand gets that right by accident.

**Factory methods** on `Deck.standard` and `Shoe.__init__` keep the construction of the 52-card
cross product in one place, so nobody builds a deck by hand and gets 51 cards.

**Template-free deliberate omission**: there is no `Game`, `Player` or `Table` class here, and that
is a decision rather than an oversight. Those belong to blackjack and poker respectively, and pulling
them into the deck library is exactly the coupling the problem is testing for.

## Key decisions and trade-offs

I chose to give `Rank` an order but no value. Order is intrinsic - every card game agrees a king
outranks a queen - while value is a rule, and the two get conflated constantly. The cost is that
`BlackjackEvaluator` carries its own small mapping, which looks like duplication until poker needs a
different one. If a dozen games all needed the same face-card-is-ten rule I would extract a shared
`FaceCardValues` helper, not move it onto `Rank`.

I chose composition of `Shoe` from `Deck` by inheritance, which is the one inheritance in the file.
A shoe *is* a deck with more cards and a cut-card policy - it adds a property and overrides nothing -
so subclassing is honest here. If shoes gained different draw semantics (continuous shuffle machines
deal from a reservoir, not a stack) I would flip to composition with a `CardSource` interface.

I chose `draw_many` to be atomic: it checks the count under the lock before drawing anything, so a
failed deal leaves the deck untouched. The alternative - drawing until you run out and returning a
short list - produces half-dealt tables that are much harder to recover from than an exception. The
demo asserts the deck is untouched after a failed deal, because "atomic" is a claim worth testing.

I chose to have `HandValue.__lt__` raise `TypeError` on a cross-game comparison rather than return
`NotImplemented` and let Python fall back. A blackjack twenty and a poker flush are not comparable in
any meaningful sense, and silently comparing their sort keys would produce a plausible-looking wrong
answer - the worst outcome. Failing loudly at the boundary is the whole reason the base class exists.

I chose to keep dealt cards in the deck object rather than discarding them. It costs one list and it
buys two things: `shuffle` can return them to the deck, which is what actually happens at a table,
and `Shoe.needs_reshuffle` can be computed from what has left the shoe. A deck that forgets its
dealt cards cannot model a shoe at all.

## Concurrency and failure modes

This is one of the few problems in the archetype with genuine contention, and it is worth being
precise about where. `Card` and every `HandValue` are immutable, so they are shareable without
synchronisation - that is the first half of the answer, and the more important half. `Deck` holds
the mutable state: `draw` pops from a list and appends to another, which is a read-modify-write, and
two threads racing it can hand the same card to two players. That is the classic double-deal bug, so
`draw`, `draw_many`, `shuffle` and `cut` all take an `RLock`. It is re-entrant specifically because
`draw_many` calls `draw` under the same lock; a plain `Lock` would deadlock on the first multi-card
deal, which is a mistake worth making once.

The demo runs four threads drawing thirteen cards each and asserts all 52 are distinct. Without the
lock this fails intermittently, which is exactly why the assertion is there rather than a comment.

What still breaks: the lock protects a single deck operation, not a transaction across operations.
`Dealer.deal` checks the remaining count and then draws in a loop, so two dealers sharing a deck can
both pass the check and then run it dry - the check-then-act race. Fixing it properly means either
holding the deck lock for the whole deal or making `deal` acquire the cards in one `draw_many` and
distribute afterwards. The second is better and is what I would do if multiple dealers were real;
for one dealer per deck, which is the physical arrangement, the current version is correct.
`needs_reshuffle` is likewise a snapshot that can be stale by the time the caller acts on it, which
is harmless for its purpose but would not be if it gated correctness.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two hands in the same poker category. A-A-K against A-A-Q is decided by the
> third element of a tiebreak tuple, and any design that collapses a hand to one arithmetic score
> gets it wrong only on the hands where money changes hands. Its blackjack twin is three aces: "count
> aces as one and add ten if it fits" works for one ace and quietly breaks for three, while demoting
> from eleven while the total busts handles any number.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A 52-card deck shuffles, deals and draws; blackjack and poker hands are evaluated.
- `Card` is an immutable, hashable value object of rank and suit, built from enums rather than
  strings and integers — and it has no `face_up` flag, because face-up-ness belongs to a position in
  a game, not to the card.

### Senior — expected
- `Card` and `Rank` carry **order but no value**. Every game rule lives in an evaluator, so adding
  baccarat is a new class and zero edits to the deck.
- `draw_many` is atomic — the count is checked before anything leaves the deck — so a failed deal
  leaves the table recoverable instead of half dealt.
- The deck is the one contended object and takes a re-entrant lock; cards and hand values are
  immutable and take none. Knowing *which* object is contended is the point.
- Poker compares by `(category, tiebreak tuple)`, blackjack demotes aces, the wheel is a straight, and
  a short deal raises rather than returning fewer cards than asked for.

### Staff — differentiators
- Names the check-then-act that survives the lock: `deal` validates the remaining count and *then*
  draws in a loop, so two dealers on one deck both pass and one runs it dry — the fix is one atomic
  acquisition, and the reason it is acceptable today is one dealer per deck.
- Refuses cross-game comparison at the type boundary and explains that the alternative is not an
  error but a plausible wrong answer.
- Raises provable fairness unprompted — commit to a hashed server seed, publish it after the hand —
  and points at the shuffle strategy as exactly where that implementation lands.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Putting `value()` on `Card` or `Rank`. It is the defining error of this problem: the deck now belongs
to one game, and the second game breaks it.

Making `Card` mutable, or giving it a `face_up` flag. Face-up-ness is a property of a card *in a
particular game position*, not of the card; put it on the hand or the table slot, and keep cards
shareable.

Shuffling with `sorted(cards, key=lambda c: random.random())`. It works by accident, is O(n log n)
instead of O(n), and it is a reliable signal that the candidate has not thought about permutations.

Dealing all of one player's cards before moving to the next. It changes who gets what compared to
round-robin, which matters the moment anyone shuffles imperfectly - and it is not how anyone deals.

Scoring poker with a single integer computed by arithmetic on ranks. Kickers stop working, and the
bug shows up only on the hands where money changes hands. A `(category, tiebreak tuple)` compares
correctly by construction.

Forgetting the wheel - A-2-3-4-5 is a straight to the five, not an ace-high nothing - and forgetting
that A-K-Q-J-T is the only ace-high straight.

Handling the blackjack ace by counting aces as one and adding ten if it fits. It works for one ace
and quietly breaks for three; demoting from eleven while the total busts handles any number.

Returning a short deal instead of raising when the deck runs out. Half a hand is worse than no hand.

Adding a lock to `Card` or to the evaluators. There is no mutable state there, and the lock advertises
that the candidate has not worked out which object is actually contended.

## Follow-up questions

1. **How would you evaluate the best five-card hand out of seven, as Texas hold'em needs?** Enumerate
   the 21 five-card combinations and take the maximum by `sort_key`. It is fast enough for a table;
   a high-throughput evaluator uses a precomputed lookup keyed by a perfect hash of the seven cards.
2. **How would you add jokers or wild cards?** A wild card is not a `Card` variation, it is an
   evaluation rule: the evaluator tries each substitution and keeps the best. That is another reason
   values belong to evaluators - the deck does not change at all.
3. **How do you make the shuffle provably fair for real money?** Seed a CSPRNG from a server seed
   plus a client seed, publish the hash of the server seed before the hand and the seed itself
   afterwards, so players can verify the permutation. `ShuffleStrategy` is where that implementation
   goes.
4. **How would you support a continuous shuffle machine?** It is not a stack, so `Deck`'s draw
   semantics no longer fit; introduce a `CardSource` interface with `draw`, implement it over a
   reservoir that returns dealt cards immediately, and have `Dealer` depend on the interface.
5. **How would you deal to multiple tables from one shoe?** You would not, physically - but if you
   did, `Dealer.deal` needs to become one atomic acquisition under the deck lock, because the
   check-then-act race described above becomes reachable.
6. **How would you test a shuffle is uniform?** Chi-squared over the distribution of a fixed card's
   final position across many trials, plus a check that the multiset is preserved. The riffle
   implementation exists partly so you can show it *fails* that test at three passes and passes at
   seven.
7. **How would you persist a game in progress?** Cards are two-character codes, so the deck order,
   the dealt list and each hand serialise to short strings. Storing the RNG seed and the draw count
   is smaller still, and reproduces the deck exactly.
8. **What changes for a game where suits are ranked, like bridge?** `Card.__lt__` already breaks ties
   by suit letter, which is arbitrary. Make the comparison a policy - a `CardOrdering` passed to the
   evaluator - rather than baking bridge's ordering into `Card`.

## Complexity

Building a deck is O(52) or O(52p) for p packs. `FisherYatesShuffle` is O(n) time and O(1) extra
space; `RiffleShuffle` is O(n) per pass but with a `pop(0)` on a list it is O(n^2) as written, which
is fine for 52 cards and would use a deque at scale; `NoShuffle` is O(1). `draw` is O(1) amortised,
`draw_many(k)` is O(k), and `cut` is O(n) because it rebuilds the list. `Dealer.deal` is O(hands *
cards each). `BlackjackEvaluator.evaluate` is O(cards). `PokerEvaluator.evaluate` is O(1) - five
cards, a counter and a couple of sorts over five elements - and comparison is a tuple compare of at
most six integers. Space is O(n) for the deck plus O(1) per hand value.

## Run it

```bash
python3 problems/deck-of-cards/solution.py
```

The demo builds a 52-card deck, checks all three shuffle strategies preserve the multiset, deals
five cards round-robin to four hands, then evaluates hands from the same deck under blackjack rules
(natural, soft twenty, ace demotion, bust) and poker rules (a full ranking from straight flush down
to high card, including the wheel), resolves an A-A-K versus A-A-Q kicker, refuses to compare a poker
hand to a blackjack hand, fails an over-large deal without consuming cards, walks a six-pack shoe
past its cut card, and finally has four threads draw the deck concurrently and asserts all 52 cards
are distinct.
