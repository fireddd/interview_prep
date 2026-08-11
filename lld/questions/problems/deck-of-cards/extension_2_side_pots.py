"""Extension 2 (Senior) — All-in side pots and the showdown that settles them.

Three players go all in for different amounts and a fourth folds after putting money in. There is
no longer *a* pot: there is a main pot every live player can win, and a side pot only the players
who covered the larger bet may win. Getting this wrong pays a short stack money it never risked,
which is the one bug in a card room that is also a theft.

Nothing in `Deck`, `Card` or the evaluators changes. This layer takes the chips each seat
committed, builds the pot layers, and settles them with the `HandValue` comparison that already
exists — including the `TypeError` on a cross-game comparison, which here stops a blackjack value
from being paid out of a poker pot.

Three things make this harder than it looks, and all three are about ordering:

* **Layers are built in ascending contribution order, not seat order.** Each distinct commitment
  level opens a layer; a player's eligibility for a layer is decided by whether they reached that
  level, not by whether they are still in the hand.
* **Folded money stays in but its owner does not.** Dead chips join the lowest layers and are won
  by someone else, so "contributors to a layer" and "contenders for a layer" are two different
  sets and conflating them loses chips.
* **The odd chip is a fairness policy, not a rounding detail.** A pot of 75 split two ways is 38
  and 37, and if the extra chip always goes to the lowest seat index then one seat is quietly
  subsidised all night. It goes to the first seat left of the button, which rotates.

Client contract delta: none to the deck. `settle` guarantees exact chip conservation — the sum
awarded always equals the sum committed — and raises `CardError` rather than paying out when a
contender is missing a hand value. A pot with exactly one contender is awarded without a showdown,
because an uncontested pot is never shown.

    python3 problems/deck-of-cards/extension_2_side_pots.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from solution import (
    BlackjackEvaluator,
    CardError,
    Deck,
    Dealer,
    Hand,
    HandValue,
    PokerEvaluator,
    hand_of,
)


@dataclass(frozen=True, slots=True)
class Seat:
    """What one seat committed this hand, and whether it is still live."""

    name: str
    position: int  # clockwise index at the table; the button is one of these
    committed: int
    folded: bool = False

    def __post_init__(self) -> None:
        if self.committed < 0:
            raise CardError(f"{self.name} cannot commit {self.committed}")


@dataclass(frozen=True, slots=True)
class Pot:
    """One layer of the pot: a size, and exactly who may win it."""

    level: int
    amount: int
    contenders: tuple[str, ...]
    uncalled: bool = False

    def __str__(self) -> str:
        who = ", ".join(self.contenders)
        tag = " (uncalled, returned)" if self.uncalled else ""
        return f"{self.amount:>4} up to {self.level:>4}: {who}{tag}"


def build_pots(seats: Sequence[Seat]) -> list[Pot]:
    """Layer the chips by ascending commitment level. Main pot first, side pots after."""
    if not seats:
        raise CardError("no seats")
    pots: list[Pot] = []
    previous = 0
    for level in sorted({s.committed for s in seats if s.committed > 0}):
        band = level - previous
        contributors = [s for s in seats if s.committed >= level]
        amount = band * len(contributors)
        contenders = tuple(s.name for s in sorted(contributors, key=lambda s: s.position)
                           if not s.folded)
        # One contributor at this level means nobody called it: it is returned, not won.
        uncalled = len(contributors) == 1
        if not contenders and not uncalled:
            # Every contributor to this layer folded. Their chips fall to the layer below,
            # which by construction has contenders, so fold it into the previous pot.
            if not pots:  # pragma: no cover - defensive: the lowest layer always has a live seat
                raise CardError("no live seat can be paid")
            merged = pots[-1]
            pots[-1] = Pot(merged.level, merged.amount + amount, merged.contenders)
        else:
            pots.append(Pot(level, amount, contenders or (contributors[0].name,), uncalled))
        previous = level
    return pots


class Showdown:
    """Settles a layered pot against hand values, with a button-relative odd-chip rule."""

    def __init__(self, seats: Sequence[Seat], button: int) -> None:
        positions = [s.position for s in seats]
        if len(set(positions)) != len(positions):
            raise CardError("two seats cannot share a position")
        if button not in positions:
            raise CardError(f"the button must be at an occupied seat, not {button}")
        self.seats = list(seats)
        self.button = button
        self._at = {s.name: s for s in seats}

    def _clockwise(self, names: Sequence[str]) -> list[str]:
        """Seat order starting from the first seat left of the button."""
        size = max(s.position for s in self.seats) + 1
        return sorted(names, key=lambda n: (self._at[n].position - self.button - 1) % size)

    def settle(self, values: Mapping[str, HandValue]) -> dict[str, int]:
        pots = build_pots(self.seats)
        awards = {s.name: 0 for s in self.seats}
        for pot in pots:
            if len(pot.contenders) == 1:
                awards[pot.contenders[0]] += pot.amount  # uncontested: no hand is shown
                continue
            missing = [n for n in pot.contenders if n not in values]
            if missing:
                raise CardError(f"no hand value for {', '.join(missing)}")
            # Compare the values themselves, not their sort keys: that is what makes a value
            # from another game raise `TypeError` here instead of quietly winning a poker pot.
            best = max(values[n] for n in pot.contenders)
            winners = self._clockwise([n for n in pot.contenders if values[n] == best])
            share, odd = divmod(pot.amount, len(winners))
            for index, name in enumerate(winners):
                awards[name] += share + (1 if index < odd else 0)
        committed = sum(s.committed for s in self.seats)
        if sum(awards.values()) != committed:  # pragma: no cover - the invariant this exists for
            raise CardError(f"chips leaked: {sum(awards.values())} paid of {committed}")
        return awards


def stacked_deck(hands: Sequence[Sequence[str]]) -> Deck:
    """A deck ordered so that round-robin dealing produces exactly these hands."""
    cards_each = len(hands[0])
    order = [hands[seat][round_] for round_ in range(cards_each) for seat in range(len(hands))]
    return Deck(hand_of(*reversed(order)))


def main() -> None:
    poker = PokerEvaluator()

    print("== the hands come off a real deck, dealt round-robin ==")
    wanted = [
        ["AH", "AD", "AS", "7C", "2H"],   # Ada    trip aces
        ["KH", "KD", "KS", "9C", "3H"],   # Grace  trip kings
        ["QH", "QD", "QS", "8C", "4H"],   # Alan   trip queens
        ["JH", "JD", "JS", "6C", "5H"],   # Wes    trip jacks (folds)
    ]
    names = ["Ada", "Grace", "Alan", "Wes"]
    hands = [Hand(n) for n in names]
    Dealer(stacked_deck(wanted)).deal(hands, cards_each=5)
    values = {h.owner: poker.evaluate(h.cards) for h in hands}
    for hand in hands:
        print(f"  {hand.owner:<6} {hand}  {values[hand.owner].describe()}")
    assert [str(c) for c in hands[0].cards] == ["A♥", "A♦", "A♠", "7♣", "2♥"]
    assert values["Ada"] > values["Grace"] > values["Alan"] > values["Wes"]

    print("\n== three all-ins for different amounts, and a fold that leaves money behind ==")
    seats = [
        Seat("Ada", 0, committed=100),           # all in for 100
        Seat("Grace", 1, committed=300),         # all in for 300
        Seat("Alan", 2, committed=300),          # called it
        Seat("Wes", 3, committed=50, folded=True),
    ]
    pots = build_pots(seats)
    for pot in pots:
        print(f"  {pot}")
    assert [p.amount for p in pots] == [200, 150, 400], [p.amount for p in pots]
    assert pots[0].contenders == ("Ada", "Grace", "Alan"), "Wes' dead chips stay in"
    assert pots[2].contenders == ("Grace", "Alan"), "Ada never covered the side pot"
    assert sum(p.amount for p in pots) == 750 == sum(s.committed for s in seats)

    print("\n== the best hand wins only what it paid for ==")
    awards = Showdown(seats, button=3).settle(values)
    for name in names:
        print(f"  {name:<6} committed {dict((s.name, s.committed) for s in seats)[name]:>4} "
              f"-> wins {awards[name]:>4}")
    assert awards == {"Ada": 350, "Grace": 400, "Alan": 0, "Wes": 0}, awards
    assert sum(awards.values()) == 750, "not one chip may be created or destroyed"
    print("  Ada has the best hand in the room and still cannot touch the 400 side pot")

    print("\n== a tie splits, and the odd chip is a policy about the button ==")
    tied = [Seat("Ada", 0, committed=25), Seat("Grace", 1, committed=25),
            Seat("Alan", 2, committed=25)]
    same = {"Ada": poker.evaluate(hand_of("AH", "AD", "KS", "7C", "2H")),
            "Grace": poker.evaluate(hand_of("AS", "AC", "KH", "7D", "2C")),
            "Alan": poker.evaluate(hand_of("QH", "QD", "8S", "5C", "3H"))}
    assert same["Ada"].sort_key == same["Grace"].sort_key, "identical ranks, different suits"
    for button in (2, 0):
        split = Showdown(tied, button=button).settle(same)
        first = "Ada" if button == 2 else "Grace"
        print(f"  button at seat {button}: {split}  (odd chip to {first})")
        assert sum(split.values()) == 75 and split["Alan"] == 0
        assert split[first] == 38 and min(split["Ada"], split["Grace"]) == 37
    print("  the odd chip follows the button, so no seat is subsidised over a session")

    print("\n== an uncalled bet is returned, and an uncontested pot is never shown ==")
    walked = [Seat("Ada", 0, committed=500),
              Seat("Grace", 1, committed=100, folded=True),
              Seat("Alan", 2, committed=100, folded=True)]
    layers = build_pots(walked)
    for pot in layers:
        print(f"  {pot}")
    assert [p.amount for p in layers] == [300, 400]
    assert layers[1].uncalled and layers[1].contenders == ("Ada",)
    solo = Showdown(walked, button=2).settle({})
    print(f"  awards with no hand values at all: {solo}")
    assert solo == {"Ada": 700, "Grace": 0, "Alan": 0}

    print("\n== a missing hand value is refused rather than guessed ==")
    try:
        Showdown(seats, button=3).settle({"Ada": values["Ada"]})
    except CardError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("settling a contested pot without every hand must fail")

    print("\n== and a blackjack hand cannot be paid out of a poker pot ==")
    mixed = dict(values)
    mixed["Alan"] = BlackjackEvaluator().evaluate(hand_of("AS", "KD"))
    try:
        Showdown(seats, button=3).settle(mixed)
    except TypeError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("cross-game comparison must fail loudly at the boundary")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
