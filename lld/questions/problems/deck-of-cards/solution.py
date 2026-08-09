"""Deck of Cards: value objects, shuffle strategies, and one deck serving two games.

Central abstraction: `Deck`, an ordered stack of immutable `Card` value objects that knows how
to be shuffled, cut and dealt but knows nothing about any game. Game rules live in
`HandEvaluator` implementations - `BlackjackEvaluator` and `PokerEvaluator` - which is what
proves the deck is a reusable component rather than a blackjack table in disguise.
Patterns: Strategy (`ShuffleStrategy`, `HandEvaluator`), Value Object (`Card`, `HandValue`),
Factory (`Deck.standard`, `Shoe`), and a lock around the one genuinely contended resource.
"""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CardError(Exception):
    """Base class for deck and hand problems."""


class EmptyDeckError(CardError):
    """More cards were requested than the deck holds."""


class InvalidHandError(CardError):
    """The hand does not have the shape this evaluator requires."""


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


class Suit(Enum):
    CLUBS = ("C", "♣")
    DIAMONDS = ("D", "♦")
    HEARTS = ("H", "♥")
    SPADES = ("S", "♠")

    @property
    def letter(self) -> str:
        return self.value[0]

    @property
    def symbol(self) -> str:
        return self.value[1]


class Rank(Enum):
    """Order is the natural rank order; game-specific values live in the evaluators."""

    TWO = (2, "2")
    THREE = (3, "3")
    FOUR = (4, "4")
    FIVE = (5, "5")
    SIX = (6, "6")
    SEVEN = (7, "7")
    EIGHT = (8, "8")
    NINE = (9, "9")
    TEN = (10, "T")
    JACK = (11, "J")
    QUEEN = (12, "Q")
    KING = (13, "K")
    ACE = (14, "A")

    @property
    def order(self) -> int:
        return self.value[0]

    @property
    def symbol(self) -> str:
        return self.value[1]


@dataclass(frozen=True, slots=True)
class Card:
    """Immutable and hashable, so a hand can be a set and a shoe can be counted."""

    rank: Rank
    suit: Suit

    def __lt__(self, other: Card) -> bool:
        return (self.rank.order, self.suit.letter) < (other.rank.order, other.suit.letter)

    def __str__(self) -> str:
        return f"{self.rank.symbol}{self.suit.symbol}"

    @staticmethod
    def parse(code: str) -> Card:
        """'AS' -> ace of spades. Useful for fixtures and for reading a hand out of a log."""
        if len(code) != 2:
            raise CardError(f"bad card code {code!r}")
        ranks = {r.symbol: r for r in Rank}
        suits = {s.letter: s for s in Suit}
        try:
            return Card(ranks[code[0].upper()], suits[code[1].upper()])
        except KeyError as exc:
            raise CardError(f"bad card code {code!r}") from exc


def hand_of(*codes: str) -> list[Card]:
    return [Card.parse(code) for code in codes]


# ---------------------------------------------------------------------------
# Strategy: how the deck gets shuffled
# ---------------------------------------------------------------------------


class ShuffleStrategy(ABC):
    """Every implementation must be a permutation: same multiset in, same multiset out."""

    @abstractmethod
    def shuffle(self, cards: list[Card]) -> None: ...


class FisherYatesShuffle(ShuffleStrategy):
    """Uniform over all 52! orderings, which is what you want and what casinos do not have."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def shuffle(self, cards: list[Card]) -> None:
        for i in range(len(cards) - 1, 0, -1):
            j = self._rng.randint(0, i)
            cards[i], cards[j] = cards[j], cards[i]


class RiffleShuffle(ShuffleStrategy):
    """Models a physical riffle: cut near the middle, interleave with a random bias, repeat.

    Included because it is measurably worse than Fisher-Yates for a small number of passes -
    seven riffles is the classic number needed to mix a deck - which is a real modelling
    decision, not a novelty.
    """

    def __init__(self, rng: random.Random, passes: int = 3) -> None:
        self._rng, self._passes = rng, passes

    def shuffle(self, cards: list[Card]) -> None:
        for _ in range(self._passes):
            cut = len(cards) // 2 + self._rng.randint(-3, 3)
            left, right = cards[:cut], cards[cut:]
            merged: list[Card] = []
            while left and right:
                take_left = self._rng.random() < len(left) / (len(left) + len(right))
                merged.append(left.pop(0) if take_left else right.pop(0))
            merged.extend(left or right)
            cards[:] = merged


class NoShuffle(ShuffleStrategy):
    """Identity permutation: how you write a deterministic test for a dealing algorithm."""

    def shuffle(self, cards: list[Card]) -> None:
        return None


# ---------------------------------------------------------------------------
# Deck and shoe
# ---------------------------------------------------------------------------


class Deck:
    """An ordered stack of cards. Knows nothing about blackjack, poker or players.

    The lock is not decoration: at a table with concurrent player threads the deck is the one
    shared mutable resource, and a draw is read-modify-write. Without it two players get the
    same card, which is the exact bug this class exists to prevent.
    """

    def __init__(self, cards: Iterable[Card]) -> None:
        self._cards = list(cards)
        self._dealt: list[Card] = []
        self._lock = threading.RLock()

    @classmethod
    def standard(cls, packs: int = 1) -> Deck:
        return cls(Card(rank, suit) for _ in range(packs) for suit in Suit for rank in Rank)

    def __len__(self) -> int:
        return len(self._cards)

    def __iter__(self) -> Iterator[Card]:
        return iter(tuple(self._cards))

    @property
    def remaining(self) -> int:
        return len(self._cards)

    @property
    def dealt(self) -> tuple[Card, ...]:
        return tuple(self._dealt)

    def shuffle(self, strategy: ShuffleStrategy) -> None:
        with self._lock:
            self._cards.extend(self._dealt)
            self._dealt.clear()
            strategy.shuffle(self._cards)

    def draw(self) -> Card:
        with self._lock:
            if not self._cards:
                raise EmptyDeckError("the deck is empty")
            card = self._cards.pop()
            self._dealt.append(card)
            return card

    def draw_many(self, count: int) -> list[Card]:
        """Atomic: either you get all `count` cards or the deck is untouched."""
        with self._lock:
            if count > len(self._cards):
                raise EmptyDeckError(f"asked for {count}, only {len(self._cards)} left")
            return [self.draw() for _ in range(count)]

    def burn(self, count: int = 1) -> list[Card]:
        return self.draw_many(count)

    def cut(self, index: int) -> None:
        with self._lock:
            if not 0 < index < len(self._cards):
                raise CardError(f"cannot cut at {index} in a deck of {len(self._cards)}")
            self._cards = self._cards[index:] + self._cards[:index]


class Shoe(Deck):
    """Several packs with a cut card: past the penetration point, the shoe wants reshuffling."""

    def __init__(self, packs: int = 6, penetration: float = 0.75) -> None:
        super().__init__(Card(r, s) for _ in range(packs) for s in Suit for r in Rank)
        if not 0 < penetration < 1:
            raise CardError("penetration must be between 0 and 1")
        self._total = len(self)
        self._penetration = penetration

    @property
    def needs_reshuffle(self) -> bool:
        return self.remaining <= self._total * (1 - self._penetration)


# ---------------------------------------------------------------------------
# Hands and dealing
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Hand:
    owner: str
    cards: list[Card] = field(default_factory=list)

    def add(self, *cards: Card) -> None:
        self.cards.extend(cards)

    def __len__(self) -> int:
        return len(self.cards)

    def __str__(self) -> str:
        return " ".join(str(c) for c in self.cards)


class Dealer:
    """Deals round-robin, the way a human does, because pile dealing changes who gets what."""

    def __init__(self, deck: Deck) -> None:
        self.deck = deck

    def deal(self, hands: Sequence[Hand], cards_each: int) -> None:
        if cards_each * len(hands) > self.deck.remaining:
            raise EmptyDeckError(
                f"{cards_each * len(hands)} cards needed, {self.deck.remaining} left"
            )
        for _ in range(cards_each):
            for hand in hands:
                hand.add(self.deck.draw())


# ---------------------------------------------------------------------------
# Strategy: what a hand is worth, which is the only game-specific part
# ---------------------------------------------------------------------------


class HandValue(ABC):
    """Comparable within one game. Comparing a blackjack total to a poker rank is nonsense."""

    @property
    @abstractmethod
    def sort_key(self) -> tuple[int, ...]: ...

    @abstractmethod
    def describe(self) -> str: ...

    def __lt__(self, other: HandValue) -> bool:
        # `>` works by reflection. Equality comes from the frozen dataclass subclasses.
        if type(self) is not type(other):
            raise TypeError("cannot compare values from different games")
        return self.sort_key < other.sort_key


class HandEvaluator(ABC):
    @abstractmethod
    def evaluate(self, cards: Sequence[Card]) -> HandValue: ...


# -- blackjack ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BlackjackValue(HandValue):
    total: int
    soft: bool
    blackjack: bool

    @property
    def busted(self) -> bool:
        return self.total > 21

    @property
    def sort_key(self) -> tuple[int, ...]:
        # A bust loses to everything; a natural blackjack beats a made 21.
        return (0, 0) if self.busted else (self.total, int(self.blackjack))

    def describe(self) -> str:
        if self.busted:
            return f"bust ({self.total})"
        if self.blackjack:
            return "blackjack"
        return f"{'soft' if self.soft else 'hard'} {self.total}"


class BlackjackEvaluator(HandEvaluator):
    """Aces count eleven until that busts, then one - which is what 'soft' means."""

    VALUES = {Rank.JACK: 10, Rank.QUEEN: 10, Rank.KING: 10, Rank.ACE: 11}

    def evaluate(self, cards: Sequence[Card]) -> BlackjackValue:
        if not cards:
            raise InvalidHandError("blackjack needs at least one card")
        total = sum(self.VALUES.get(c.rank, c.rank.order) for c in cards)
        aces = sum(1 for c in cards if c.rank is Rank.ACE)
        while total > 21 and aces:
            total -= 10
            aces -= 1
        soft = aces > 0 and total <= 21
        return BlackjackValue(total, soft, total == 21 and len(cards) == 2)


# -- poker -------------------------------------------------------------------


class PokerCategory(Enum):
    HIGH_CARD = 1
    PAIR = 2
    TWO_PAIR = 3
    THREE_OF_A_KIND = 4
    STRAIGHT = 5
    FLUSH = 6
    FULL_HOUSE = 7
    FOUR_OF_A_KIND = 8
    STRAIGHT_FLUSH = 9


@dataclass(frozen=True, slots=True)
class PokerHandValue(HandValue):
    category: PokerCategory
    tiebreak: tuple[int, ...]

    @property
    def sort_key(self) -> tuple[int, ...]:
        return (self.category.value, *self.tiebreak)

    def describe(self) -> str:
        return self.category.name.replace("_", " ").lower()


class PokerEvaluator(HandEvaluator):
    """Five-card evaluation. The tiebreak tuple is what makes two hands of a kind comparable."""

    def evaluate(self, cards: Sequence[Card]) -> PokerHandValue:
        if len(cards) != 5:
            raise InvalidHandError(f"poker needs exactly five cards, got {len(cards)}")
        if len(set(cards)) != 5:
            raise InvalidHandError("duplicate card in hand")
        orders = sorted((c.rank.order for c in cards), reverse=True)
        counts = Counter(orders)
        # Sort by count first, then by rank: trips before the kicker, always.
        ranked = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
        shape = tuple(count for _, count in ranked)
        tiebreak = tuple(order for order, _ in ranked)

        flush = len({c.suit for c in cards}) == 1
        straight_high = self._straight_high(orders)

        if flush and straight_high:
            return PokerHandValue(PokerCategory.STRAIGHT_FLUSH, (straight_high,))
        if shape == (4, 1):
            return PokerHandValue(PokerCategory.FOUR_OF_A_KIND, tiebreak)
        if shape == (3, 2):
            return PokerHandValue(PokerCategory.FULL_HOUSE, tiebreak)
        if flush:
            return PokerHandValue(PokerCategory.FLUSH, tuple(orders))
        if straight_high:
            return PokerHandValue(PokerCategory.STRAIGHT, (straight_high,))
        if shape == (3, 1, 1):
            return PokerHandValue(PokerCategory.THREE_OF_A_KIND, tiebreak)
        if shape == (2, 2, 1):
            return PokerHandValue(PokerCategory.TWO_PAIR, tiebreak)
        if shape == (2, 1, 1, 1):
            return PokerHandValue(PokerCategory.PAIR, tiebreak)
        return PokerHandValue(PokerCategory.HIGH_CARD, tuple(orders))

    @staticmethod
    def _straight_high(orders: Sequence[int]) -> int | None:
        unique = sorted(set(orders), reverse=True)
        if len(unique) != 5:
            return None
        if unique[0] - unique[4] == 4:
            return unique[0]
        if unique == [14, 5, 4, 3, 2]:  # the wheel: the ace plays low and the straight is to five
            return 5
        return None


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    print("== 1. A standard deck is 52 distinct cards ==")
    deck = Deck.standard()
    print("  first eight in factory order:", " ".join(str(c) for c in list(deck)[:8]))
    assert len(deck) == 52 and len(set(deck)) == 52
    assert sum(1 for c in deck if c.suit is Suit.SPADES) == 13
    assert Card.parse("AS") == Card(Rank.ACE, Suit.SPADES)

    print("\n== 2. Every shuffle strategy is a permutation ==")
    original = set(Deck.standard())
    for strategy in (FisherYatesShuffle(random.Random(42)),
                     RiffleShuffle(random.Random(42), passes=3),
                     NoShuffle()):
        d = Deck.standard()
        d.shuffle(strategy)
        top = " ".join(str(c) for c in list(d)[-5:])
        print(f"  {type(strategy).__name__:<18} top five: {top}")
        assert set(d) == original, "a shuffle must not create or lose cards"
        assert len(d) == 52
    fresh = Deck.standard()
    fresh.shuffle(NoShuffle())
    assert list(fresh) == list(Deck.standard()), "NoShuffle must be the identity"

    print("\n== 3. Dealing round-robin from one deck ==")
    table = Deck.standard()
    table.shuffle(FisherYatesShuffle(random.Random(7)))
    hands = [Hand(name) for name in ("North", "East", "South", "West")]
    Dealer(table).deal(hands, cards_each=5)
    for hand in hands:
        print(f"  {hand.owner:<6} {hand}")
    assert table.remaining == 52 - 20
    all_dealt = [c for h in hands for c in h.cards]
    assert len(set(all_dealt)) == 20, "no card may be dealt twice"

    print("\n== 4. The same deck plays blackjack ==")
    blackjack = BlackjackEvaluator()
    cases = [
        ("AS KD", "a natural"),
        ("AS 9H", "ace still counts eleven"),
        ("AS 9H 5C", "the ace demotes itself"),
        ("KH QD 5S", "no ace to save it"),
        ("AS AD 9C", "two aces, only one can be high"),
    ]
    for codes, note in cases:
        value = blackjack.evaluate(hand_of(*codes.split()))
        print(f"  {codes:<10} -> {value.describe():<12} ({note})")
    assert blackjack.evaluate(hand_of("AS", "KD")).blackjack
    assert blackjack.evaluate(hand_of("AS", "9H")).describe() == "soft 20"
    assert blackjack.evaluate(hand_of("AS", "9H", "5C")).total == 15
    assert blackjack.evaluate(hand_of("KH", "QD", "5S")).busted
    assert blackjack.evaluate(hand_of("AS", "AD", "9C")).total == 21
    natural = blackjack.evaluate(hand_of("AS", "KD"))
    made = blackjack.evaluate(hand_of("7S", "7D", "7C"))
    assert made < natural, "a natural beats a made 21"

    print("\n== 5. ...and the same deck plays poker ==")
    poker = PokerEvaluator()
    showdown = {
        "straight flush": hand_of("9H", "8H", "7H", "6H", "5H"),
        "four of a kind": hand_of("9H", "9D", "9S", "9C", "5H"),
        "full house": hand_of("9H", "9D", "9S", "5C", "5H"),
        "flush": hand_of("AH", "JH", "8H", "6H", "2H"),
        "wheel straight": hand_of("AH", "2D", "3S", "4C", "5H"),
        "two pair": hand_of("AH", "AD", "8S", "8C", "2H"),
        "high card": hand_of("AH", "JD", "8S", "6C", "2H"),
    }
    values = {name: poker.evaluate(cards) for name, cards in showdown.items()}
    for name, value in sorted(values.items(), key=lambda kv: kv[1].sort_key, reverse=True):
        print(f"  {' '.join(str(c) for c in showdown[name]):<16} {value.describe()}")
    assert values["straight flush"] > values["four of a kind"] > values["full house"]
    assert values["full house"] > values["flush"] > values["wheel straight"]
    assert values["wheel straight"].tiebreak == (5,), "the ace plays low in the wheel"
    assert values["two pair"] > values["high card"]

    print("\n== 6. Tie-breaks compare kickers, not just categories ==")
    aces_king = poker.evaluate(hand_of("AH", "AD", "KS", "7C", "2H"))
    aces_queen = poker.evaluate(hand_of("AS", "AC", "QS", "7D", "2C"))
    print(f"  A A K 7 2 vs A A Q 7 2 -> {'first' if aces_king > aces_queen else 'second'} wins")
    assert aces_king > aces_queen and aces_king.category is aces_queen.category
    try:
        aces_king < natural  # noqa: B015 - comparing across games must fail loudly
    except TypeError as exc:
        print(f"  comparing a poker hand to a blackjack hand: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("cross-game comparison must raise")

    print("\n== 7. Running out of cards is an error, not a silent short deal ==")
    tiny = Deck(hand_of("AS", "KS", "QS"))
    tiny.draw_many(2)
    try:
        Dealer(tiny).deal([Hand("a"), Hand("b")], cards_each=1)
    except EmptyDeckError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    assert tiny.remaining == 1, "the failed deal must not have consumed a card"
    for _ in range(1):
        tiny.draw()
    try:
        tiny.draw()
    except EmptyDeckError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\n== 8. A six-pack shoe asks for a reshuffle at the cut card ==")
    shoe = Shoe(packs=6, penetration=0.75)
    print(f"  shoe holds {shoe.remaining} cards, needs_reshuffle={shoe.needs_reshuffle}")
    shoe.draw_many(int(shoe.remaining * 0.75))
    print(f"  after 75 percent dealt: remaining={shoe.remaining} "
          f"needs_reshuffle={shoe.needs_reshuffle}")
    assert shoe.needs_reshuffle
    shoe.shuffle(FisherYatesShuffle(random.Random(1)))
    assert shoe.remaining == 312 and not shoe.needs_reshuffle, "reshuffle returns the dealt cards"

    print("\n== 9. Four player threads draw a whole deck with no duplicates ==")
    contended = Deck.standard()
    drawn: list[list[Card]] = [[] for _ in range(4)]

    def player(slot: int) -> None:
        for _ in range(13):
            drawn[slot].append(contended.draw())

    threads = [threading.Thread(target=player, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    flat = [c for pile in drawn for c in pile]
    print(f"  {len(flat)} cards drawn across 4 threads, {len(set(flat))} distinct, "
          f"{contended.remaining} left")
    assert len(flat) == 52 and len(set(flat)) == 52, "the lock is what makes this hold"

    print("\nAll deck-of-cards invariants held.")


if __name__ == "__main__":
    demo()
