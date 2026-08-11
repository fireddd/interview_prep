"""Extension 3 (Staff) — A shuffle a player can audit but nobody can predict.

**The tension.** Real money wants two things that pull in opposite directions. A regulator, and a
player who just lost a stack, must be able to prove *after* the hand that the deck was not stacked
— which means the permutation has to be a reproducible function of published inputs. But if the
permutation is a function of published inputs, anyone holding those inputs *before* the deal knows
the whole deck. Auditability and unpredictability are the same property viewed from either side of
a moment in time, and the only thing that can separate them is that moment.

**The resolution: commit-reveal, with the player contributing entropy.**

1. The house draws a secret `server_seed` and publishes only `sha256(server_seed)` — the
   commitment. It is now bound: it cannot change the seed later without the hash failing.
2. *Then* the player supplies a `client_seed` of their choosing. The house has already committed,
   so it cannot grind seeds to pick a deck that beats this player's known client seed.
3. The deck is `Fisher-Yates(HMAC-SHA256(server_seed, client_seed || nonce))` over the pack in
   canonical order.
4. After the hand is over, the server seed is published. Anyone replays the transcript and gets the
   deck, card for card.

Neither party alone controls the order, and neither party can compute it before the reveal: the
player lacks the seed, the house is bound by the hash. That is the new guarantee, and it is a
strictly *narrower* claim than "random" — see below.

**The contract delta, which is the interesting part.**

`ShuffleStrategy` is documented as "same multiset in, same multiset out" — a permutation of
whatever list it is handed. That is too weak to be verifiable. `Deck.shuffle` returns the dealt
cards to the stack before shuffling, so the pre-shuffle order depends on the entire deal history
of the session; a verifier holding only `(server_seed, client_seed, nonce)` cannot reproduce it.
A permutation is not a deck order.

So `ProvablyFairShuffle` **widens the contract**: it ignores the incoming order and sorts the
incoming multiset into canonical order before permuting. Still a permutation of the same multiset,
so no existing caller breaks — but now the output is a total function of the transcript alone, and
history-independent. The cost is stated plainly: this strategy is **not** a shuffle of the stack in
front of it, and stacking a deck by hand and then "shuffling" it with this strategy does nothing.
`NoShuffle` and `RiffleShuffle` keep the old, weaker behaviour.

Two further promises, both narrower than they look:

* The cut is **derived from the same seed**, not performed by a human. A physical cut is
  unverifiable input, so it would have to be recorded in the transcript to be replayable; deriving
  it keeps the transcript fixed-size, at the cost of the one step players trust *because* a human
  does it.
* Verification needs the **pack composition**, not just the seeds — a permutation is meaningless
  without knowing what was permuted. The transcript therefore carries `packs`, and this only works
  for a standard pack. A deck with a card missing cannot be verified from a transcript, which is
  the honest limit of the scheme.

Client contract delta: `shuffle(strategy)` no longer implies "permutes the current order" for this
one strategy — it means "produces the transcript's order". `reveal` **raises `CardError` while the
hand is live**, because a seed published mid-hand lets the player read the undealt deck; that
refusal is the unpredictability half of the guarantee, expressed as code rather than as a promise.

    python3 problems/deck-of-cards/extension_3_provable_fairness.py
"""
from __future__ import annotations

import hashlib
import hmac
from collections import Counter
from dataclasses import dataclass, replace
from typing import Sequence

from solution import (
    Card,
    CardError,
    Deck,
    Dealer,
    Hand,
    Rank,
    ShuffleStrategy,
    Suit,
)


class _SeedStream:
    """HMAC-SHA256 in counter mode: an unbounded byte stream keyed by the secret seed.

    A CSPRNG rather than `random.Random`, because Mersenne Twister's state is recoverable from
    624 outputs — a player who watched enough hands could predict the next deck without ever
    learning a seed, and no amount of commit-reveal would help.
    """

    def __init__(self, key: bytes, message: bytes) -> None:
        self._key, self._message = key, message
        self._counter = 0
        self._buffer = b""

    def take(self, count: int) -> bytes:
        while len(self._buffer) < count:
            self._buffer += hmac.new(
                self._key, self._message + self._counter.to_bytes(8, "big"), hashlib.sha256
            ).digest()
            self._counter += 1
        head, self._buffer = self._buffer[:count], self._buffer[count:]
        return head

    def below(self, bound: int) -> int:
        """Uniform in [0, bound) by rejection, not modulo.

        `int(bytes) % 52` is biased towards the low ranks by about 0.5%, which is invisible in
        testing and worth real money over a million hands. Rejection sampling costs an occasional
        extra byte and removes the bias entirely.
        """
        if bound <= 1:
            return 0
        bits = (bound - 1).bit_length()
        width, mask = (bits + 7) // 8, (1 << bits) - 1
        while True:
            value = int.from_bytes(self.take(width), "big") & mask
            if value < bound:
                return value


@dataclass(frozen=True, slots=True)
class Transcript:
    """Everything a stranger needs to recompute the deal — and, before the reveal, cannot.

    `server_seed` is `None` until the hand is over. A transcript with a seed is verifiable; a
    transcript without one is only a commitment.
    """

    commitment: str
    client_seed: str
    nonce: int
    packs: int
    server_seed: str | None = None

    @property
    def revealed(self) -> bool:
        return self.server_seed is not None


class ProvablyFairShuffle(ShuffleStrategy):
    """A deck order that is a pure function of `(server_seed, client_seed, nonce)`.

    Deliberately stateless across calls: shuffling twice with the same instance yields the same
    order. That is not a bug to be fixed with an internal counter — it is the property that makes
    the strategy replayable by a verifier who never touched the original deck. Fresh randomness
    per hand comes from the nonce, which the table owns.
    """

    def __init__(self, server_seed: str, client_seed: str, nonce: int) -> None:
        self._server_seed = server_seed
        self.client_seed = client_seed
        self.nonce = nonce

    @staticmethod
    def commit_to(server_seed: str) -> str:
        return hashlib.sha256(server_seed.encode()).hexdigest()

    @property
    def commitment(self) -> str:
        return self.commit_to(self._server_seed)

    def _stream(self, tag: str) -> _SeedStream:
        message = f"{self.client_seed}:{self.nonce}:{tag}".encode()
        return _SeedStream(self._server_seed.encode(), message)

    def shuffle(self, cards: list[Card]) -> None:
        # Canonicalise first: the incoming order is deal history, and history is not verifiable.
        cards.sort()
        stream = self._stream("deal")
        for i in range(len(cards) - 1, 0, -1):
            j = stream.below(i + 1)
            cards[i], cards[j] = cards[j], cards[i]

    def cut_index(self, size: int) -> int:
        """The cut, derived rather than performed, so it lands inside the transcript."""
        if size < 2:
            raise CardError(f"cannot cut a deck of {size}")
        return 1 + self._stream("cut").below(size - 1)


def replay(transcript: Transcript) -> list[Card]:
    """Recompute the deck from a revealed transcript, bottom first, as `Deck` holds it."""
    if transcript.server_seed is None:
        raise CardError("cannot replay an unrevealed transcript")
    if ProvablyFairShuffle.commit_to(transcript.server_seed) != transcript.commitment:
        raise CardError("revealed seed does not match the published commitment")
    deck = Deck.standard(transcript.packs)
    strategy = ProvablyFairShuffle(
        transcript.server_seed, transcript.client_seed, transcript.nonce
    )
    deck.shuffle(strategy)
    deck.cut(strategy.cut_index(len(deck)))
    return list(deck)


def verify(transcript: Transcript, observed: Sequence[Card]) -> bool:
    """True when the cards the player actually saw are the prefix of the replayed deck.

    Observed cards come off the top, which is the *end* of the stack, so the comparison runs
    backwards. Only a prefix is checked because an interrupted hand leaves the rest undealt.
    """
    try:
        expected = replay(transcript)
    except CardError:
        return False
    top_down = list(reversed(expected))
    return list(observed) == top_down[: len(observed)]


class ProvablyFairTable:
    """Sequences commit, seed, deal and reveal, and refuses any other order.

    The state machine is the whole security argument. Accepting a client seed before the
    commitment is published lets the house grind seeds; revealing before the hand ends lets the
    player read the deck. Both are refused here rather than documented as operator discipline.
    """

    def __init__(self, packs: int = 1) -> None:
        self.packs = packs
        self._server_seed: str | None = None
        self._commitment: str | None = None
        self._client_seed: str | None = None
        self._nonce = 0
        self._live = False
        self._strategy: ProvablyFairShuffle | None = None

    @property
    def commitment(self) -> str:
        if self._commitment is None:
            raise CardError("nothing has been committed yet")
        return self._commitment

    def commit(self, server_seed: str) -> str:
        if self._live:
            raise CardError("cannot re-commit during a live hand")
        self._server_seed = server_seed
        self._commitment = ProvablyFairShuffle.commit_to(server_seed)
        self._nonce = 0
        return self._commitment

    def accept_client_seed(self, client_seed: str) -> None:
        if self._commitment is None:
            raise CardError("the house must commit before the player seeds")
        if self._live:
            raise CardError("cannot change the client seed during a live hand")
        self._client_seed = client_seed

    def deal(self, names: Sequence[str], cards_each: int) -> tuple[list[Hand], Deck]:
        if self._server_seed is None or self._client_seed is None:
            raise CardError("need both a commitment and a client seed before dealing")
        self._nonce += 1
        self._strategy = ProvablyFairShuffle(self._server_seed, self._client_seed, self._nonce)
        deck = Deck.standard(self.packs)
        deck.shuffle(self._strategy)
        deck.cut(self._strategy.cut_index(len(deck)))
        hands = [Hand(name) for name in names]
        Dealer(deck).deal(hands, cards_each)
        self._live = True
        return hands, deck

    def end_hand(self) -> None:
        self._live = False

    def transcript(self) -> Transcript:
        """The record so far. Carries the seed only once the hand is settled."""
        if self._strategy is None or self._client_seed is None:
            raise CardError("no hand has been dealt")
        return Transcript(
            commitment=self.commitment,
            client_seed=self._client_seed,
            nonce=self._nonce,
            packs=self.packs,
            server_seed=None if self._live else self._server_seed,
        )

    def reveal(self) -> Transcript:
        if self._live:
            raise CardError("the seed cannot be published while the hand is live")
        return self.transcript()


def main() -> None:
    print("== 1. The house commits before the player has said anything ==")
    table = ProvablyFairTable()
    commitment = table.commit("house-seed-2f9c")
    print(f"  published commitment: {commitment[:24]}...")
    assert commitment == hashlib.sha256(b"house-seed-2f9c").hexdigest()
    try:
        ProvablyFairTable().accept_client_seed("player-picks-this")
    except CardError as exc:
        print(f"  seeding an uncommitted table: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a client seed before the commitment must be refused")

    print("\n== 2. Only then does the player choose their seed, and the hand is dealt ==")
    table.accept_client_seed("bourbon-and-a-bad-beat")
    hands, deck = table.deal(["Ada", "Grace", "Alan"], cards_each=5)
    for hand in hands:
        print(f"  {hand.owner:<6} {hand}")
    assert [str(c) for c in hands[0].cards] == ["T♣", "5♠", "3♥", "Q♦", "Q♠"], hands[0].cards
    assert deck.remaining == 37
    dealt_in_order = list(deck.dealt)
    assert len(set(dealt_in_order)) == 15

    print("\n== 3. Mid-hand, the seed is not for sale ==")
    try:
        table.reveal()
    except CardError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("revealing mid-hand hands the player the undealt deck")
    live = table.transcript()
    assert not live.revealed, "a live transcript is a commitment, not a proof"
    assert not verify(live, dealt_in_order), "and it verifies nothing on its own"

    print("\n== 4. Hand over: reveal, and a stranger replays it card for card ==")
    table.end_hand()
    proof = table.reveal()
    print(f"  server seed {proof.server_seed!r}, client seed {proof.client_seed!r}, "
          f"nonce {proof.nonce}")
    assert proof.revealed
    assert verify(proof, dealt_in_order), "the audit is the whole point"
    rebuilt = list(reversed(replay(proof)))
    print(f"  replayed top of deck: {' '.join(str(c) for c in rebuilt[:5])}")
    assert rebuilt[:15] == dealt_in_order
    assert Counter(rebuilt) == Counter(Deck.standard()), "still a permutation of one pack"

    print("\n== 5. The commitment is what stops the house rewriting history ==")
    forged = replace(proof, server_seed="house-seed-that-would-have-won")
    assert not verify(forged, dealt_in_order), "a swapped seed fails the hash"
    try:
        replay(forged)
    except CardError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a seed that misses the commitment must not replay")
    # And a transcript that hashes correctly but claims a different client seed replays to a
    # different deck, so the house cannot quietly re-run the deal against a seed it prefers.
    relabelled = replace(proof, client_seed="bourbon-and-a-bad-beat ")
    assert ProvablyFairShuffle.commit_to(relabelled.server_seed or "") == relabelled.commitment
    assert not verify(relabelled, dealt_in_order), "one trailing space is a different deck"
    print("  a one-character change to the client seed replays to a completely different deck")

    print("\n== 6. The order is a function of the transcript, not of the deck's history ==")
    strategy = ProvablyFairShuffle(proof.server_seed or "", proof.client_seed, proof.nonce)
    used = Deck.standard()
    used.draw_many(30)          # a session's worth of deal history sitting in `dealt`
    used.cut(11)
    used.shuffle(strategy)
    fresh = Deck.standard()
    fresh.shuffle(strategy)
    assert list(used) == list(fresh), "canonicalising first is what makes replay possible"
    print("  a mid-session deck and a boxed pack shuffle to the identical order")
    # The price of that: a short deck still shuffles, but its transcript cannot describe it.
    short_pack = list(Deck.standard())[:5]
    stacked = Deck(short_pack)
    stacked.shuffle(ProvablyFairShuffle("s", "c", 1))
    assert Counter(stacked) == Counter(short_pack), "multiset preserved, so no caller breaks"
    short = Transcript(ProvablyFairShuffle.commit_to("s"), "c", 1, packs=1, server_seed="s")
    assert len(replay(short)) == 52, "the transcript says one pack, so replay builds one pack"
    assert not verify(short, list(reversed(list(stacked)))), "and the five-card deal fails audit"
    print("  but a five-card deck fails its own audit: composition is not in the transcript")

    print("\n== 7. Fresh entropy per hand comes from the nonce, not from a new commitment ==")
    table.accept_client_seed("bourbon-and-a-bad-beat")
    second, _ = table.deal(["Ada", "Grace", "Alan"], cards_each=5)
    table.end_hand()
    proof_two = table.reveal()
    assert proof_two.nonce == 2 and proof_two.commitment == proof.commitment
    assert [str(c) for c in second[0].cards] != [str(c) for c in hands[0].cards]
    print(f"  nonce 1 dealt Ada {hands[0]}")
    print(f"  nonce 2 dealt Ada {second[0]}")
    assert verify(proof_two, list(_.dealt))

    print("\n== 8. Auditability did not cost uniformity ==")
    trials = 5200
    positions = Counter()
    ace = Card(Rank.ACE, Suit.SPADES)
    for nonce in range(trials):
        cards = list(Deck.standard())
        ProvablyFairShuffle("uniformity-probe", "player", nonce).shuffle(cards)
        positions[cards.index(ace)] += 1
    expected = trials / 52
    chi2 = sum((positions[p] - expected) ** 2 / expected for p in range(52))
    print(f"  ace of spades over {trials} deals: chi-squared {chi2:.1f} on 51 df "
          f"(critical 92.0 at p=0.001)")
    assert len(positions) == 52, "every position must be reachable"
    assert chi2 < 92.0, chi2
    # Rejection sampling is why: a modulo-reduced stream would skew towards the low indices.
    biased = Counter(int.from_bytes(bytes([b]), "big") % 52 for b in range(256))
    assert biased[0] == 5 and biased[51] == 4, "modulo over one byte favours the first 48 slots"
    print("  the same stream reduced with % 52 would deal position 0 25 percent more often")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
