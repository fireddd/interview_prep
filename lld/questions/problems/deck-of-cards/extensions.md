# Extensions — Deck of Cards

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Deuces wild *(SDE-1)*

**Ask.** The card room adds a deuces-wild table. Every two counts as whatever card its holder
needs, so a hand containing one is scored as the best hand it could legally become. The regular
tables are unaffected, and the same pack of cards moves between the two rooms all night.

**Requirements.**
1. A hand with no wild in it scores exactly as it does today — the same value object, not merely
   an equal one.
2. A hand with wilds scores as the best legal substitution, and the caller can ask *what* the
   wilds became, because a UI has to render it.
3. Substitutes come from the cards not already in the hand: one pack is on the table, so a wild
   cannot become a card somebody is holding. That constraint is why five of a kind never appears.
4. The rule composes with any evaluator, including blackjack, without knowing anything about
   either game.
5. Nothing in `Deck`, `Card`, `Rank` or `Suit` changes.

**Contract delta.** None. `evaluate` still returns a `HandValue` of the inner evaluator's own
type, so cross-game comparison still raises `TypeError` and same-category poker hands still compare
by tiebreak tuple. One new failure mode is added deliberately: more than `max_wilds` wild cards
raises `InvalidHandError` rather than quietly running for a minute, because the brute-force
substitution is `C(47, k)` inner evaluations and that cost should be refused out loud, not hidden.

**Why this tier.** `HandEvaluator` is already the seam, and "deuces wild" is not a property of the
two of hearts — the card is unchanged, the scoring is not. If you find yourself adding a `wild:
bool` to `Card` or a `Joker` member to `Rank`, you have taught the deck a game rule, and the next
game, which does not use wilds, inherits it.

Solution: [`extension_1_wild_cards.py`](extension_1_wild_cards.py)

## Extension 2 — All-in side pots *(Senior)*

**Ask.** Three players go all in for different amounts and a fourth folds after already putting
money in. There is no longer *a* pot. There is a main pot every live player can win and a side pot
only the players who covered the larger bet may win, and the showdown has to settle each layer
against the right set of contenders. Paying a short stack money it never risked is the one bug in a
card room that is also a theft.

**Requirements.**
1. Build the pot layers from what each seat committed. Every chip committed ends up in exactly one
   layer, and the sum of the layers equals the sum committed.
2. Eligibility for a layer is decided by whether a seat *reached* that commitment level, not by
   whether it is still in the hand — so a player who is all in for less cannot win the side pot
   even holding the best hand at the table.
3. Folded money stays in the pot but its owner does not. "Contributors to a layer" and "contenders
   for a layer" are different sets, and conflating them loses chips.
4. A layer with one contributor was never called: it is returned, not won. A layer with one
   contender is awarded without a showdown, because an uncontested pot is never shown.
5. Split pots divide evenly and the odd chip goes to the first seat left of the button, so no seat
   is quietly subsidised over a session.
6. Settling with a missing hand value fails rather than guessing.

**Contract delta.** None to the deck — this layer is built entirely on the existing `HandValue`
comparison, including the `TypeError` on a cross-game comparison, which here is what stops a
blackjack twenty being paid out of a poker pot. `settle` adds one guarantee of its own: exact chip
conservation, checked rather than assumed.

**Why this tier.** Everything hard about it is ordering. Layers are built in ascending
contribution order rather than seat order; dead chips fall to the layers below; the odd chip is a
fairness policy rather than a rounding detail. None of it needs new deck machinery, which is the
point — a correct value object and a correct comparison are enough to build a settlement engine on
top of.

Solution: [`extension_2_side_pots.py`](extension_2_side_pots.py)

## Extension 3 — A provably fair shuffle *(Staff)*

**Ask.** The game moves online for real money. A player who has just lost a stack, and the
regulator standing behind them, must be able to prove after the fact that the deck was not stacked
against them. At the same time no player may be able to work out the deck before it is dealt. Both
of those are requirements, and satisfying either one naively destroys the other.

**Requirements.**
1. After a hand, anyone holding the published record can recompute the exact deck order and check
   it against the cards they actually saw.
2. Before the reveal, neither the house nor the player can compute that order.
3. The house must not be able to pick a deck after learning anything about the player, and must
   not be able to rewrite the record afterwards.
4. Fresh deck order every hand, without republishing a commitment each time.
5. The permutation must still be uniform. An auditable shuffle that is biased is worse than an
   unauditable fair one, because it is biased *and* trusted.
6. Cards, hands, evaluators and the dealer do not change — this is a `ShuffleStrategy`.

**The tension.** Auditability and unpredictability are the same property seen from either side of
one moment in time. A verifiable permutation is by definition a function of published inputs, and
anyone holding those inputs before the deal knows the deck. The only thing that can separate them
is *when* each input is published, so the resolution is commit-reveal with player-supplied
entropy: the house publishes `sha256(server_seed)` first and is bound by it, the player then
chooses a client seed the house cannot grind against, the deck is
`Fisher-Yates(HMAC-SHA256(server_seed, client_seed || nonce))`, and the seed is published only
after the hand is settled.

The second half of the tension is in the interface, and it is the part most attempts miss.
`ShuffleStrategy` promises only "same multiset in, same multiset out" — a permutation of whatever
list it is handed. That is too weak to verify, because `Deck.shuffle` returns the dealt cards to
the stack first, so the pre-shuffle order encodes the whole deal history of the session and a
verifier holding only the seeds cannot reproduce it. **A permutation is not a deck order.** The
resolution is to widen the strategy's contract: canonicalise the incoming multiset by sorting it
before permuting, so the output is a total function of the transcript and independent of history.

**Contract delta.** For this strategy only, `shuffle(strategy)` no longer means "permutes the
current order" — it means "produces the transcript's order". Still a permutation of the same
multiset, so no existing caller breaks, but stacking a deck by hand and then shuffling it with this
strategy does nothing. `NoShuffle` and `RiffleShuffle` keep the old, weaker behaviour. Two further
promises are narrower than they look and are stated rather than assumed: the cut is *derived* from
the seed rather than performed by a human, because a physical cut is unverifiable input that would
otherwise have to be recorded; and verification needs the pack composition, not just the seeds, so
a deck with a card missing cannot be verified from a transcript at all. Finally, `reveal` raises
`CardError` while the hand is live — publishing the seed mid-hand hands the player the undealt
deck, so the unpredictability half of the guarantee is enforced as a state machine rather than
promised as operator discipline.

**The new guarantee, stated exactly.** Not "the shuffle is random" — that is unprovable. It is:
*neither party alone determined the deck order, neither could compute it before the reveal, and
everyone can verify it afterwards.* That is strictly narrower, and it is the one a regulator can
actually check.

Solution: [`extension_3_provable_fairness.py`](extension_3_provable_fairness.py)
