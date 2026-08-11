"""Extension 3 (Staff): deciding what a proxy auction is allowed to say, and to whom.

The tension
-----------
`solution.py` states its privacy promise twice — "the leader's own ceiling is never revealed
or fully spent", and, on `OutbidNotifier`, "it deliberately does not know the leader's
maximum, because that is the one number an auction must never leak". Both are true about
the *leader*. Neither is true about anyone else, and the leader's turn to be somebody else
comes on the very next bid.

The engine computes `price = previous_leader_ceiling + increment`. The price is public. The
increment ladder is public. So the published price is an invertible function of a private
ceiling: read the price, solve for the ceiling, and you have it exactly. Alice's hidden
$100.00 against Bob's $40.00 publishes $41.00 — which is Bob's ceiling plus a known $1.00.
And a seller with a second account extracts Alice's number in a single bid: bid absurdly
high, watch the price land on $102.50, subtract the $2.50 band step, and Alice's secret is
$100.00. `SelfBiddingError` checks one string, `seller_id`; it does not know about the
seller's cousin's account.

That is not a bug in an otherwise sound design. It is the mechanism working as specified.
The second-price property that makes proxy bidding worth having — bid your true value, you
will not be charged it — is only sound while ceilings are secret, and the mechanism's own
public output is what breaks the secrecy. Price discovery requires publishing a price; the
price *is* the private information.

The resolution, and what it costs
---------------------------------
You cannot publish an exact second price and keep ceilings secret. So this module stops
publishing an exact price while the auction is live, and renegotiates the contract:

  1. **The live feed is banded, not exact.** `LadderBand` publishes an interval whose width
     is a small multiple of the increment already in force at that price, so the resolution
     of the leak is the same order as the tick bidders already tolerate.
  2. **`place_bid` no longer returns the exact price.** This is the painful part.
     `SealedBidResult` carries `leading`, the ask, and the band — everything needed to
     decide the next move, and nothing that identifies a rival's ceiling. A bidder is an
     adversary too; the API cannot hand the number to whoever asks first.
  3. **The seller's view is the poorest view in the system.** No leader identity while
     live. A seller who cannot tell whether their own shill is currently winning cannot
     shill safely, because the downside of a shill that wins is owning your own lot.
  4. **Identities are per-auction handles.** A ceiling that leaks attaches to `h:4f2a` on
     this lot and to nothing else — the cross-auction dossier is what turns one leak into a
     business model.
  5. **Linked accounts are refused at the door.** `LinkedAccountRegistry` extends the
     self-bidding rule from "the seller" to "anyone the risk team has tied to the seller".

What this does **not** do, stated plainly: it does not close the leak. At settlement the
seller must be told the exact amount they are owed, and that number still encodes the
underbidder's ceiling. Banding only widens the interval an attacker must search; a
determined prober can still bisect it. The claim is weaker and honest — extraction is made
*expensive, bounded and auditable* rather than free. Each probe must take the lead, and a
probe that takes the lead and is never beaten has bought the lot at a real price.

The price of all this is charged to honest bidders: a banded ask is a coarser tick, so a
minimum-increment bidder climbs in bigger jumps and the lot clears higher than it would
have. The demo measures that cost rather than asserting it away. Paying a wider tick to
keep ceilings secret is the right trade, because the alternative is a second-price auction
whose second price is public — which is a first-price auction with extra steps.

Client-contract delta
---------------------
`solution.py` is untouched; `Auction` alone behaves exactly as before, exact price and all.
Clients that opt into `SealedAuction` accept a strictly narrower contract:

  * `place_bid` returns `SealedBidResult`, not `BidResult`. `price` is gone. Migration:
    read `leading` for the verdict and `ask` for what to bid next; call `view(...)` for
    a band; wait for `close()` for the exact number.
  * `view(audience, viewer_id=...)` replaces `snapshot()` as the read path, and returns
    different things to different audiences. `Audience.AUDITOR` is unrestricted and exists
    so compliance is never the reason to widen anybody else's view.
  * `SelfBiddingError` is now raised for linked accounts as well as for `seller_id`.
  * The wrapped `Auction` is deliberately not exposed. Handing it out would hand out the
    exact price, and every promise above with it. Observers are registered through
    `subscribe_confidential`, which is documented as trusted, in-house code.
"""

from __future__ import annotations

import hashlib
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from solution import (
    Auction,
    AuctionError,
    AuctionEvent,
    AuctionObserver,
    AuctionState,
    BidAccepted,
    Cents,
    FakeClock,
    IncrementPolicy,
    NoExtension,
    Outbid,
    Outcome,
    SelfBiddingError,
    TieredIncrement,
    money,
)

# ---------------------------------------------------------------------------
# The leak, as a function
# ---------------------------------------------------------------------------


def ceilings_consistent_with(low: Cents, high: Cents, policy: IncrementPolicy,
                             search_to: Cents) -> list[Cents]:
    """Every ceiling `m` a watcher can rule *in* given that the price lies in [low, high).

    This is the attacker, written down. The engine sets `price = m + increment(m)` when the
    incumbent with ceiling `m` is displaced, so publishing the price publishes the solution
    set of that equation. When the published figure is exact the set has one element.
    """
    return [m for m in range(0, search_to + 1)
            if low <= m + policy.minimum_increment(m) < high]


# ---------------------------------------------------------------------------
# Bands
# ---------------------------------------------------------------------------


class Band(ABC):
    """Maps an exact figure to the interval published in its place."""

    @abstractmethod
    def bracket(self, amount: Cents) -> tuple[Cents, Cents]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class ExactBand(Band):
    """No blurring at all — the base solution's behaviour, kept so the leak it permits can
    be measured against the alternative rather than merely asserted about."""

    def bracket(self, amount: Cents) -> tuple[Cents, Cents]:
        return (amount, amount + 1)


class LadderBand(Band):
    """Band width is `multiple` times the increment already in force at that price.

    A fixed width would be absurd at both ends of a catalogue: $25 is invisible on a car and
    is most of a paperback. Tying the width to the ladder means the blur is always the same
    size as the tick bidders already accept, which is the only width that is defensible at
    every price point.
    """

    def __init__(self, policy: IncrementPolicy, multiple: int = 4) -> None:
        if multiple < 1:
            raise AuctionError("band multiple must be at least 1")
        self._policy = policy
        self._multiple = multiple

    def width(self, amount: Cents) -> Cents:
        return self._policy.minimum_increment(amount) * self._multiple

    def bracket(self, amount: Cents) -> tuple[Cents, Cents]:
        w = self.width(amount)
        low = (amount // w) * w
        return (low, low + w)


# ---------------------------------------------------------------------------
# Audiences and views
# ---------------------------------------------------------------------------


class Audience(Enum):
    PUBLIC = "public"      # anyone with the listing URL
    BIDDER = "bidder"      # a named participant, asking about their own position
    SELLER = "seller"      # the one party with both an interest and a second account
    AUDITOR = "auditor"    # compliance; sees everything, always


@dataclass(frozen=True, slots=True)
class PriceView:
    """What one audience is told at one instant. Every optional field is a deliberate
    refusal: `None` means "you are not entitled to this", not "unknown"."""

    audience: Audience
    state: AuctionState
    band_low: Cents
    band_high: Cents
    ask: Cents
    reserve_met: bool
    bid_count: int
    leader_handle: str | None
    you_are_leading: bool | None
    exact_price: Cents | None

    def __str__(self) -> str:
        exact = money(self.exact_price) if self.exact_price is not None else "sealed"
        return (f"[{self.audience.value}] {money(self.band_low)}–{money(self.band_high)} "
                f"(exact: {exact}), ask {money(self.ask)}, "
                f"leader {self.leader_handle or 'withheld'}")


@dataclass(frozen=True, slots=True)
class SealedBidResult:
    """The replacement for `BidResult`. Note what is missing and why: `price` would let any
    bidder — including the seller's second account — solve for the incumbent's ceiling."""

    accepted: bool
    leading: bool
    ask: Cents
    band_low: Cents
    band_high: Cents
    your_max: Cents

    def __str__(self) -> str:
        verdict = "leading" if self.leading else "outbid"
        return f"{verdict}; next ask {money(self.ask)}"


@dataclass(frozen=True, slots=True)
class PriceTruth:
    """The engine's actual state, assembled once so every audience is a projection of one
    consistent read rather than of several racing ones."""

    state: AuctionState
    price: Cents
    ask: Cents
    leader_id: str | None
    reserve_met: bool
    bid_count: int
    closed: bool


# ---------------------------------------------------------------------------
# Disclosure policy
# ---------------------------------------------------------------------------


class DisclosurePolicy(ABC):
    """The rule for turning the truth into a view. A strategy, so that a jurisdiction that
    mandates a live exact price gets a different object, not a different codebase."""

    @abstractmethod
    def reveal(self, audience: Audience, truth: PriceTruth, viewer_id: str | None,
               handle: "Handles") -> PriceView: ...


class FullDisclosure(DisclosurePolicy):
    """What the system does today: everybody sees the exact price and the leader's name.
    Present so the demo can show, not merely claim, what that permits."""

    def reveal(self, audience: Audience, truth: PriceTruth, viewer_id: str | None,
               handle: "Handles") -> PriceView:
        return PriceView(audience, truth.state, truth.price, truth.price + 1, truth.ask,
                         truth.reserve_met, truth.bid_count, truth.leader_id,
                         None if viewer_id is None else truth.leader_id == viewer_id,
                         truth.price)


class BandedDisclosure(DisclosurePolicy):
    """Bands the live price, seals the exact figure until close, and gives the seller the
    poorest view in the system.

    The seller's missing `leader_handle` is the load-bearing refusal. Shilling is only
    profitable if you can push the price up and then stop before you win; a seller who
    cannot see whether their probe is currently the leader is a seller running a real risk
    of buying their own lot at their own inflated price, on which they also owe fees.
    """

    def __init__(self, band: Band) -> None:
        self._band = band

    def reveal(self, audience: Audience, truth: PriceTruth, viewer_id: str | None,
               handle: "Handles") -> PriceView:
        low, high = self._band.bracket(truth.price)
        ask_low, ask_high = self._band.bracket(truth.ask)
        published_ask = ask_high if ask_high > truth.ask else truth.ask
        leader_handle = handle.of(truth.leader_id)
        you_lead = None if viewer_id is None else truth.leader_id == viewer_id

        if audience is Audience.AUDITOR:
            return PriceView(audience, truth.state, truth.price, truth.price + 1, truth.ask,
                             truth.reserve_met, truth.bid_count, truth.leader_id, you_lead,
                             truth.price)
        if audience is Audience.SELLER:
            # Exact only once the money is real: an invoice needs a number.
            return PriceView(audience, truth.state, low, high, published_ask,
                             truth.reserve_met, truth.bid_count, None, None,
                             truth.price if truth.closed else None)
        if audience is Audience.BIDDER:
            return PriceView(audience, truth.state, low, high, published_ask,
                             truth.reserve_met, truth.bid_count, leader_handle, you_lead,
                             truth.price if truth.closed and you_lead else None)
        return PriceView(audience, truth.state, low, high, published_ask, truth.reserve_met,
                         truth.bid_count, leader_handle, None, None)


# ---------------------------------------------------------------------------
# Pseudonyms and linked accounts
# ---------------------------------------------------------------------------


class Handles:
    """Per-auction pseudonyms. Deterministic — same salt, same handle — so an audit can be
    replayed, and salted per auction so the same bidder is unlinkable across lots.

    A hash, not a counter: a counter leaks join order, and join order plus a public bid feed
    is most of an identity.
    """

    def __init__(self, salt: str) -> None:
        self._salt = salt.encode()

    def of(self, bidder_id: str | None) -> str | None:
        if bidder_id is None:
            return None
        digest = hashlib.blake2s(self._salt + bidder_id.encode(), digest_size=4).hexdigest()
        return f"h:{digest}"


class LinkedAccountRegistry:
    """Accounts the risk team has tied to a seller: shared card, shared address, shared
    device. `Auction` already refuses `seller_id`; this is the same rule with a realistic
    notion of who the seller is."""

    def __init__(self) -> None:
        self._links: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def link(self, seller_id: str, account_id: str) -> None:
        with self._lock:
            self._links.setdefault(seller_id, set()).add(account_id)

    def is_linked(self, seller_id: str, account_id: str) -> bool:
        with self._lock:
            return account_id in self._links.get(seller_id, ())


class ProbeMonitor(AuctionObserver):
    """Counts bids that are accepted and outbid in the same instant — the signature of an
    account walking upward to find out where somebody's proxy stops.

    It cannot see maxima and does not need to: the pattern is in the event stream. Note the
    honest limitation — one instant outbid is the most ordinary event in the system (it is
    exactly what happens to Bob in the README). Only repetition by one account is a signal,
    which is why this flags for human review and blocks nothing.
    """

    def __init__(self, threshold: int = 3) -> None:
        self._threshold = threshold
        self._last_accept: dict[str, tuple[float, bool]] = {}
        self.probes: dict[str, int] = {}
        self._lock = threading.Lock()

    def notify(self, event: AuctionEvent) -> None:
        with self._lock:
            if isinstance(event, BidAccepted):
                self._last_accept[event.bidder_id] = (event.at, event.leader_id == event.bidder_id)
            elif isinstance(event, Outbid):
                last = self._last_accept.get(event.bidder_id)
                if last == (event.at, False):  # outbid by the very call that accepted it
                    self.probes[event.bidder_id] = self.probes.get(event.bidder_id, 0) + 1

    def flagged(self) -> list[str]:
        with self._lock:
            return sorted(who for who, n in self.probes.items() if n >= self._threshold)


# ---------------------------------------------------------------------------
# The sealed auction
# ---------------------------------------------------------------------------


class SealedAuction:
    """Owns an `Auction` and never lends it out.

    Composition is the whole security argument: the exact price exists in exactly one
    object, and the only routes out of that object are `view` — which applies the disclosure
    policy — and `close`, which is when the money becomes real.
    """

    def __init__(self, auction: Auction, policy: DisclosurePolicy, *, salt: str,
                 links: LinkedAccountRegistry | None = None) -> None:
        self._auction = auction
        self._policy = policy
        self._handles = Handles(salt)
        self._links = links or LinkedAccountRegistry()

    def subscribe_confidential(self, observer: AuctionObserver) -> AuctionObserver:
        """Observers see exact prices in their events. In-house, trusted code only — an
        observer is a hole in every promise this class makes."""
        return self._auction.subscribe(observer)

    def handle_for(self, bidder_id: str) -> str:
        handle = self._handles.of(bidder_id)
        assert handle is not None
        return handle

    def open(self) -> float:
        return self._auction.open()

    def place_bid(self, bidder_id: str, max_amount: Cents) -> SealedBidResult:
        if self._links.is_linked(self._auction.seller_id, bidder_id):
            raise SelfBiddingError(
                f"{bidder_id!r} is linked to the seller of {self._auction.auction_id!r} "
                f"and may not bid")
        result = self._auction.place_bid(bidder_id, max_amount)
        view = self.view(Audience.BIDDER, bidder_id)
        return SealedBidResult(result.accepted, result.leading, view.ask, view.band_low,
                               view.band_high, result.your_max)

    def close(self, *, force: bool = False) -> Outcome:
        return self._auction.close(force=force)

    def settle(self) -> Outcome:
        return self._auction.settle()

    def view(self, audience: Audience, viewer_id: str | None = None) -> PriceView:
        snap = self._auction.snapshot()
        closed = snap.state in (AuctionState.CLOSED, AuctionState.SETTLED)
        truth = PriceTruth(snap.state, snap.price, self._auction.next_valid_bid(),
                           snap.leader_id, snap.reserve_met, snap.bid_count, closed)
        return self._policy.reveal(audience, truth, viewer_id, self._handles)

    @property
    def state(self) -> AuctionState:
        return self._auction.state


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _lot(policy: DisclosurePolicy, *, salt: str = "lot-601",
         links: LinkedAccountRegistry | None = None) -> tuple[SealedAuction, FakeClock]:
    clock = FakeClock()
    auction = Auction("lot-601", "Leica M3", "seller-1", 1_000, 100.0,
                      increments=TieredIncrement(), extensions=NoExtension(), clock=clock)
    return SealedAuction(auction, policy, salt=salt, links=links), clock


def main() -> None:
    ladder = TieredIncrement()

    # --- 1. the leak, demonstrated rather than asserted --------------------
    leaky, leaky_clock = _lot(FullDisclosure())
    leaky.open()
    leaky.place_bid("alice", 10_000)
    probe = leaky.place_bid("seller-1-alt", 99_999_999)
    exposed = leaky.view(Audience.PUBLIC)
    assert probe.leading and exposed.exact_price == 10_250, exposed.exact_price
    solved = ceilings_consistent_with(exposed.band_low, exposed.band_high, ladder, 20_000)
    assert solved == [10_000], solved
    print(f"full disclosure: one probe publishes {money(exposed.exact_price)}, and exactly "
          f"{len(solved)} ceiling is consistent with it — alice's secret {money(solved[0])}")

    # The README's hard case leaks the loser without anybody probing at all.
    plain, _ = _lot(FullDisclosure())
    plain.open()
    plain.place_bid("alice", 10_000)
    plain.place_bid("bob", 4_000)
    bobbed = plain.view(Audience.PUBLIC)
    assert bobbed.exact_price == 4_100
    assert ceilings_consistent_with(4_100, 4_101, ladder, 20_000) == [4_000]
    print(f"and no probe is needed for the loser: the published {money(4_100)} pins bob's "
          f"{money(4_000)} on the ordinary path every auction takes")

    # --- 2. the same probe against a banded feed ---------------------------
    band = LadderBand(ladder, multiple=4)
    sealed, clock = _lot(BandedDisclosure(band))
    sealed.open()
    sealed.place_bid("alice", 10_000)
    probe2 = sealed.place_bid("mallory", 99_999_999)
    public = sealed.view(Audience.PUBLIC)
    assert probe2.leading and public.exact_price is None, public.exact_price
    assert (public.band_low, public.band_high) == (10_000, 11_000), public
    candidates = ceilings_consistent_with(public.band_low, public.band_high, ladder, 20_000)
    assert 10_000 in candidates, "the band must be honest: the truth is inside it"
    assert len(candidates) == 850, len(candidates)
    print(f"banded: the same probe publishes {money(public.band_low)}–"
          f"{money(public.band_high)}; {len(candidates)} ceilings remain consistent, and "
          f"the exact price is {public.exact_price if public.exact_price else 'sealed'}")

    # --- 3. what each audience is told at the same instant -----------------
    seller_view = sealed.view(Audience.SELLER, "seller-1")
    bidder_view = sealed.view(Audience.BIDDER, "mallory")
    auditor_view = sealed.view(Audience.AUDITOR)
    assert seller_view.leader_handle is None, "the seller must not know who is winning"
    assert seller_view.exact_price is None and seller_view.you_are_leading is None
    assert seller_view.reserve_met is True and seller_view.bid_count == 2
    assert bidder_view.you_are_leading is True and bidder_view.exact_price is None
    assert bidder_view.leader_handle == sealed.handle_for("mallory")
    assert bidder_view.leader_handle.startswith("h:") and "mallory" not in bidder_view.leader_handle
    assert auditor_view.exact_price == 10_250 and auditor_view.leader_handle == "mallory"
    for view in (seller_view, bidder_view, public):
        assert view.band_low <= 10_250 < view.band_high, view
    print(f"one instant, four views:\n  {seller_view}\n  {bidder_view}\n  {public}\n  "
          f"{auditor_view}")

    # --- 4. handles are stable within a lot and unlinkable across lots -----
    other, _ = _lot(BandedDisclosure(band), salt="lot-999")
    assert sealed.handle_for("mallory") == sealed.handle_for("mallory"), "stable"
    assert sealed.handle_for("mallory") != other.handle_for("mallory"), "unlinkable"
    assert sealed.handle_for("mallory") != sealed.handle_for("alice")
    print(f"mallory is {sealed.handle_for('mallory')} on this lot and "
          f"{other.handle_for('mallory')} on the next: a leaked ceiling attaches to a lot, "
          f"not to a person")

    # --- 5. the search a determined prober can still run -------------------
    # Banding hides the price but `leading` is a boolean the bidder is entitled to, and a
    # boolean is a bit. The search it permits is one-sided, and that asymmetry is the
    # defence: "you were outbid" is free and only ever raises a lower bound; "you are
    # leading" is the only answer that gives an upper bound, and it costs you the lot.
    hunt, hunt_clock = _lot(BandedDisclosure(band), salt="hunt")
    monitor = hunt.subscribe_confidential(ProbeMonitor(threshold=3))
    assert isinstance(monitor, ProbeMonitor)
    hunt.open()
    hunt.place_bid("alice", 10_000)  # the secret the prober is hunting for
    lower_bound = 0
    upper_bound: Cents | None = None
    probes = 0
    for guess in (2_000, 5_000, 8_000, 9_500, 12_000):
        hunt_clock.advance(1.0)
        shot = hunt.place_bid("mallory", guess)
        probes += 1
        if shot.leading:
            upper_bound = guess
            break
        lower_bound = guess  # free, and it only ever moves this way

    assert probes == 5 and lower_bound == 9_500 and upper_bound == 12_000
    assert monitor.probes["mallory"] == 4, monitor.probes
    assert monitor.flagged() == ["mallory"], monitor.flagged()
    final_band = hunt.view(Audience.PUBLIC)
    assert (final_band.band_low, final_band.band_high) == (10_000, 11_000), final_band
    surviving = ceilings_consistent_with(final_band.band_low, final_band.band_high,
                                         ladder, 20_000)
    assert 10_000 in surviving and len(surviving) == 850, len(surviving)
    print(f"the one-sided search: 4 free probes pinned alice's ceiling to "
          f"> {money(lower_bound)}; the 5th, the only one that could bound it from above, "
          f"took the lead — and left {len(surviving)} candidates, not one")

    hunt_clock.advance(200.0)
    outcome = hunt.close()
    assert outcome.sold and outcome.winner_id == "mallory" and outcome.price == 10_250, outcome
    print(f"and the search terminated by buying the lot: {outcome.winner_id} owes "
          f"{money(outcome.price)} for a camera she was only measuring. That is the price "
          f"of the last bit of information, and it is why the attack does not scale")

    winner_view = hunt.view(Audience.BIDDER, "mallory")
    loser_view = hunt.view(Audience.BIDDER, "alice")
    settled_seller = hunt.view(Audience.SELLER, "seller-1")
    assert winner_view.exact_price == outcome.price, winner_view
    assert settled_seller.exact_price == outcome.price, settled_seller
    assert loser_view.exact_price is None, "a loser learns the band and no more"
    assert hunt.view(Audience.PUBLIC).exact_price is None
    assert monitor.flagged() == ["mallory"], "and the pattern is on the fraud team's desk"
    print(f"at close the exact {money(outcome.price)} reaches the winner, the seller and the "
          f"auditor — and nobody else, because nobody else is owed a number")

    # --- 6. the residual leak, named ---------------------------------------
    residual = ceilings_consistent_with(outcome.price, outcome.price + 1, ladder, 200_000)
    assert residual == [10_000], residual
    print(f"the residual leak, stated plainly: the seller's invoice of "
          f"{money(outcome.price)} still pins the underbidder's ceiling at exactly "
          f"{money(residual[0])}. Banding buys time; settlement always tells. What the "
          f"handles buy is that it pins it to {hunt.handle_for('alice')} and to no one")

    # --- 7. the linked account never gets that far -------------------------
    links = LinkedAccountRegistry()
    links.link("seller-1", "seller-1-alt")
    guarded, _ = _lot(BandedDisclosure(band), links=links)
    guarded.open()
    guarded.place_bid("alice", 10_000)
    for shill in ("seller-1", "seller-1-alt"):
        try:
            guarded.place_bid(shill, 99_999_999)
            raise AssertionError(f"{shill} must not be able to bid")
        except SelfBiddingError as exc:
            print(f"shill refused: {exc}")
    unrelated = guarded.place_bid("carol", 12_000)
    assert unrelated.leading, "an unrelated bidder is unaffected"

    # --- 8. what the privacy costs an honest minimum bidder ----------------
    finals: dict[str, Cents] = {}
    for label, disclosure in (("exact ask", FullDisclosure()),
                              ("banded ask", BandedDisclosure(band))):
        lot, _ = _lot(disclosure, salt=label)
        lot.open()
        lot.place_bid("alice", 10_000)
        for _ in range(3):
            ask = lot.view(Audience.PUBLIC).ask
            lot.place_bid("min-bidder", ask)
        finals[label] = lot.view(Audience.AUDITOR).exact_price or 0
        assert lot.view(Audience.AUDITOR).leader_handle == "alice", "the winner is unchanged"
        assert finals[label] <= 10_000, "alice is still never charged above her ceiling"
    assert finals["banded ask"] > finals["exact ask"], finals
    surcharge = finals["banded ask"] - finals["exact ask"]
    print(f"cost of the blur: three minimum bids clear at {money(finals['exact ask'])} on an "
          f"exact ask and {money(finals['banded ask'])} on a banded one — a "
          f"{money(surcharge)} surcharge, charged to honest bidders, paid for secrecy")

    # --- 9. the band is always honest --------------------------------------
    for amount in range(0, 60_000, 97):
        low, high = band.bracket(amount)
        assert low <= amount < high, (amount, low, high)
        assert high - low == band.width(amount) >= ladder.minimum_increment(amount)
    print("checked 619 brackets: every published band contains the exact price it hides, "
          "and is never narrower than the increment already in force")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
