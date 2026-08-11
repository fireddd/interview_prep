"""Extension 1 (SDE-1) — Deuces wild, as an evaluation rule rather than a card.

"Deuces wild" is not a property of the two of hearts. The card is still the two of hearts; what
changed is how a *hand containing it* is scored. So this is a `HandEvaluator` that wraps another
one, substitutes every wild card for the best legal replacement, and returns whatever the inner
evaluator makes of the result.

The whole point is that `Deck`, `Card`, `Rank` and `Suit` do not move. If you found yourself
adding a `wild: bool` to `Card`, or a `Joker` member to `Rank`, the deck has been made to know a
game rule — and the next game, which does not use wilds, inherits it.

Because it wraps rather than replaces, the same decorator makes a wild ace out of a two in
blackjack and a full house out of one in poker, with no knowledge of either game.

Client contract delta: none. `evaluate` still returns a `HandValue` of the inner evaluator's own
type, so cross-game comparison still raises `TypeError` and same-category poker hands still
compare by tiebreak tuple. One new failure mode is added deliberately: more than `max_wilds` wild
cards raises `InvalidHandError` rather than quietly running for a minute (see `best_hand`).

    python3 problems/deck-of-cards/extension_1_wild_cards.py
"""
from __future__ import annotations

from itertools import combinations
from typing import Sequence

from solution import (
    BlackjackEvaluator,
    Card,
    Deck,
    HandEvaluator,
    HandValue,
    InvalidHandError,
    PokerCategory,
    PokerEvaluator,
    Rank,
    hand_of,
)

FULL_DECK: tuple[Card, ...] = tuple(Deck.standard())


class WildRankEvaluator(HandEvaluator):
    """Decorator: treat one rank as wild and score the best hand it can become.

    Substitutes are drawn from the cards **not already in the hand**, which is the physically
    honest rule — there is one pack on the table, so a wild cannot become a card somebody is
    holding. That single constraint is why five of a kind never appears: making five aces would
    need a fifth ace, and the pack does not contain one. The existing `PokerCategory` ladder is
    therefore complete for a one-pack wild game. Add a joker to the *deck* and it stops being
    complete, and that is an edit to the enum and to every stored `sort_key` — a much larger
    change than this one, and a good reason to keep wildness in the evaluator.
    """

    def __init__(self, inner: HandEvaluator, wild: Rank, max_wilds: int = 3) -> None:
        self._inner = inner
        self._wild = wild
        self._max_wilds = max_wilds

    @property
    def wild(self) -> Rank:
        return self._wild

    def evaluate(self, cards: Sequence[Card]) -> HandValue:
        return self.best_hand(cards)[0]

    def best_hand(self, cards: Sequence[Card]) -> tuple[HandValue, tuple[Card, ...]]:
        """The value, plus what the wilds became — which is what a UI wants to render."""
        fixed = [c for c in cards if c.rank is not self._wild]
        wild_count = len(cards) - len(fixed)
        if wild_count == 0:
            return self._inner.evaluate(cards), ()
        if wild_count > self._max_wilds:
            # Brute force is C(47, k) inner evaluations: 47, then 1081, then 16215, then 178365.
            # A production evaluator reasons backwards from the target category instead of
            # enumerating; bounding it here keeps the cost honest rather than hidden.
            raise InvalidHandError(
                f"{wild_count} wild cards exceeds max_wilds={self._max_wilds}"
            )
        held = set(cards)
        universe = [c for c in FULL_DECK if c not in held]
        best_value: HandValue | None = None
        best_subs: tuple[Card, ...] = ()
        for substitutes in combinations(universe, wild_count):
            value = self._inner.evaluate(fixed + list(substitutes))
            if best_value is None or best_value.sort_key < value.sort_key:
                best_value, best_subs = value, substitutes
        assert best_value is not None  # the universe is never empty for a legal hand
        return best_value, best_subs


def show(label: str, codes: str, evaluator: WildRankEvaluator) -> HandValue:
    cards = hand_of(*codes.split())
    value, subs = evaluator.best_hand(cards)
    became = " ".join(str(c) for c in subs) or "-"
    print(f"  {label:<22} {codes:<16} -> {value.describe():<16} (wilds became {became})")
    return value


def main() -> None:
    poker = PokerEvaluator()
    deuces = WildRankEvaluator(poker, Rank.TWO)

    print("== a hand with no wild in it is scored by the inner evaluator, untouched ==")
    plain = hand_of("AH", "AD", "8S", "8C", "9H")
    assert deuces.evaluate(plain) == poker.evaluate(plain), "the decorator must be transparent"
    print(f"  A A 8 8 9 -> {deuces.evaluate(plain).describe()} (identical value object)")

    print("\n== one wild turns two pair into a full house ==")
    without = poker.evaluate(hand_of("2H", "AS", "AD", "KC", "KD"))
    with_wild = show("deuces wild", "2H AS AD KC KD", deuces)
    print(f"  {'same cards, no wild rule':<22} {'2H AS AD KC KD':<16} -> "
          f"{without.describe()}")
    assert without.category is PokerCategory.TWO_PAIR
    assert with_wild.category is PokerCategory.FULL_HOUSE
    assert with_wild.tiebreak == (14, 13), "aces full of kings, not kings full of aces"
    assert with_wild > without

    print("\n== two wilds, and the best available kicker comes along for free ==")
    quads = show("three nines", "2H 2D 9H 9D 9S", deuces)
    assert quads.category is PokerCategory.FOUR_OF_A_KIND
    assert quads.tiebreak == (9, 14), quads.tiebreak

    print("\n== five of a kind never appears, because the pack has only four aces ==")
    aces = show("three aces", "2H 2D AS AD AC", deuces)
    assert aces.category is PokerCategory.FOUR_OF_A_KIND
    assert aces.tiebreak == (14, 13), aces.tiebreak
    print("  the fourth ace is the last one in the pack; the second wild can only fetch a king")

    print("\n== a wild also completes a straight flush, which is the hand it is really for ==")
    monster = show("open-ended, one wild", "2H 9H 8H 7H 6H", deuces)
    assert monster.category is PokerCategory.STRAIGHT_FLUSH
    assert monster.tiebreak == (10,), "it takes the ten of hearts, not the five"

    print("\n== the same decorator over a different game, knowing nothing about either ==")
    wild_blackjack = WildRankEvaluator(BlackjackEvaluator(), Rank.TWO)
    natural = wild_blackjack.evaluate(hand_of("2H", "KS"))
    soft = wild_blackjack.evaluate(hand_of("2H", "9D"))
    print(f"  2H KS -> {natural.describe()}   2H 9D -> {soft.describe()}")
    assert natural.blackjack and natural.total == 21, "a wild two makes a natural"
    assert soft.total == 20 and soft.soft, "ace, not king: eleven beats ten here"
    assert BlackjackEvaluator().evaluate(hand_of("2H", "KS")).total == 12, "without the rule"

    print("\n== the cost is bounded out loud rather than quietly ==")
    try:
        deuces.evaluate(hand_of("2H", "2D", "2S", "2C", "AH"))
    except InvalidHandError as exc:
        print(f"  four wilds: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("four wilds must be refused, not enumerated")
    try:
        deuces.evaluate(hand_of("AH", "KH"))
    except InvalidHandError as exc:
        print(f"  a short hand still fails inside the inner evaluator: "
              f"{type(exc).__name__}: {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
