"""Extension 2 (Senior): a soft close that cannot itself be used as a weapon.

What it adds
------------
`SlidingWindowExtension` in the base solution extends on *any* accepted bid inside the
window, capped only by a global count. That turns the anti-sniping rule into a strategy of
its own. Two exploits it permits:

  * **The ratchet.** Bob knows he cannot beat Alice's proxy. He does not have to. He drops
    a minimum bid every few seconds inside the closing window; each one is accepted, each
    one extends, and the lot stays open as long as Bob keeps typing — while he waits for a
    friend to arrive, for a rival's payment method to lapse, or simply to burn the global
    cap so a genuine late bidder finds a hard deadline.
  * **Bidding against yourself.** The leader raising their own ceiling is also "an accepted
    bid inside the window", so the incumbent can hold the lot open indefinitely at no risk.

This module adds `SoftCloseExtension`: an extension policy that carries state — a ledger of
who has been granted what — and grants time only to a bid that actually *changed the
leader*, with a per-bidder budget on top of the global cap, and a geometric decay so the
tail converges instead of ambling. Every decision, granted or refused, is recorded with a
reason, because "why is this lot still open" is a question support gets asked.

To know who bid, the policy must be told; `ExtensionPolicy.extend` is handed a clock and a
deadline and nothing else. Rather than widen that interface — every existing policy would
have to grow a parameter it ignores — `SoftCloseAuction` composes over `Auction` and arms
the policy with the bidder and the incumbent immediately before delegating.

Client-contract delta
---------------------
`solution.py` is unchanged and `Auction` still works standalone.

  * **New handle.** Clients bid through `SoftCloseAuction.place_bid(bidder_id, max_amount)`,
    which returns the same `BidResult`. Reads (`price`, `leader_id`, `state`, `ends_at`,
    `snapshot`, `close`, `settle`) are delegated unchanged.
  * **Weakened promise.** Under `SlidingWindowExtension` a client could assume "an accepted
    bid in the window extends the auction unless the cap is hit". That is no longer true: a
    bid can be accepted, move the price, and buy no time at all. `BidResult` never claimed
    otherwise — it carries `accepted`, `leading` and `price`, not a deadline — so a client
    that wants the new end must read `ends_at` or watch `AuctionExtended`. That was always
    the correct way to ask.
  * **Fails closed.** The policy refuses to extend for a bid it cannot attribute. Anything
    placed on the wrapped `Auction` directly, bypassing the facade, gets a hard deadline.
    A hard deadline is a safe default; an unattributable extension is not.
  * **Locking.** The facade's gate is always acquired *before* the auction's lock and never
    the other way round, so the two locks cannot deadlock. The gate also serialises bids on
    one lot, which the auction's own lock already effectively did.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import Enum

from solution import (
    Auction,
    AuctionError,
    AuctionEvent,
    AuctionExtended,
    AuctionHouse,
    AuctionSnapshot,
    AuctionState,
    AuditTrail,
    BidResult,
    BidTooLowError,
    Cents,
    ExtensionPolicy,
    FakeClock,
    Outcome,
    PriceTicker,
    TieredIncrement,
    money,
)

# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------


class Refusal(Enum):
    """Why an extension was not granted. One value per rule, so the support answer to
    "why did my lot close" is a lookup and not a re-reading of the code."""

    UNATTRIBUTABLE = "bid was not placed through the soft-close handle"
    OUTSIDE_WINDOW = "bid landed outside the closing window"
    GLOBAL_CAP = "the auction has used all of its extensions"
    NO_LEAD_CHANGE = "the bid did not take the lead"
    BIDDER_BUDGET = "this bidder has used all of their extensions"
    NO_TIME_ADDED = "the deadline is already later than the extension would set"


@dataclass(frozen=True, slots=True)
class Grant:
    """One extension, and who caused it. Note what is *not* here: no maximum, no ceiling.
    The ledger is readable by the seller and by support, and neither may learn a bidder's
    reserve price from it."""

    at: float
    bidder_id: str
    displaced_id: str | None
    old_end: float
    new_end: float
    index: int


@dataclass(frozen=True, slots=True)
class Refused:
    at: float
    bidder_id: str | None
    reason: Refusal


class ExtensionLedger:
    """Shared, mutable, and therefore locked. Bids arrive on bidder threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.grants: list[Grant] = []
        self.refusals: list[Refused] = []
        self._per_bidder: dict[str, int] = {}

    def record_grant(self, grant: Grant) -> None:
        with self._lock:
            self.grants.append(grant)
            self._per_bidder[grant.bidder_id] = self._per_bidder.get(grant.bidder_id, 0) + 1

    def record_refusal(self, refused: Refused) -> None:
        with self._lock:
            self.refusals.append(refused)

    def granted_to(self, bidder_id: str) -> int:
        with self._lock:
            return self._per_bidder.get(bidder_id, 0)

    def refusals_for(self, reason: Refusal) -> list[Refused]:
        with self._lock:
            return [r for r in self.refusals if r.reason is reason]

    @property
    def total_grants(self) -> int:
        with self._lock:
            return len(self.grants)

    def per_bidder(self) -> dict[str, int]:
        with self._lock:
            return dict(self._per_bidder)


# ---------------------------------------------------------------------------
# The policy
# ---------------------------------------------------------------------------


class SoftCloseExtension(ExtensionPolicy):
    """Extend only for a bid that changed the leader, within budget, by a decaying amount.

    `arm`/`disarm` are called by `SoftCloseAuction` around the delegated `place_bid`, so
    that when the auction calls `extend` — on the same thread, inside its own lock — the
    policy knows the bidder and the incumbent it displaced. The facade's gate serialises
    those calls, which is what makes a single `_armed` slot safe.

    Deliberately the policy asks the auction for the *current* leader rather than being
    told the outcome. The auction lock is an `RLock` and `extend` runs on the thread that
    holds it, so `auction.leader_id` re-enters harmlessly and returns the leader as of this
    bid — which is exactly the fact the rule turns on.
    """

    def __init__(self, *, window: float, first_extension: float, decay: float = 0.5,
                 floor: float, max_total: int = 5, per_bidder: int = 2,
                 ledger: ExtensionLedger | None = None) -> None:
        if window <= 0 or first_extension <= 0 or floor <= 0:
            raise AuctionError("window, first extension and floor must be positive")
        if not 0.0 < decay <= 1.0:
            raise AuctionError("decay must be in (0, 1]")
        if max_total < 0 or per_bidder < 0:
            raise AuctionError("caps must be non-negative")
        self._window = window
        self._first = first_extension
        self._decay = decay
        self._floor = floor
        self._max_total = max_total
        self._per_bidder = per_bidder
        self.ledger = ledger or ExtensionLedger()
        self._auction: Auction | None = None
        self._armed: tuple[str, str | None] | None = None

    def bind(self, auction: Auction) -> None:
        self._auction = auction

    def arm(self, bidder_id: str, incumbent_id: str | None) -> None:
        self._armed = (bidder_id, incumbent_id)

    def disarm(self) -> None:
        self._armed = None

    def extension_for(self, index: int) -> float:
        """Geometric decay with a floor: 60s, 30s, 15s, then 10s forever. Without decay a
        determined pair of bidders turns a ten-minute lot into an afternoon; without the
        floor the last extensions are too short for a human to react inside."""
        return max(self._floor, self._first * (self._decay ** index))

    def extend(self, now: float, ends_at: float, extensions: int) -> float | None:
        armed = self._armed
        if armed is None:
            self._refuse(now, None, Refusal.UNATTRIBUTABLE)
            return None
        bidder_id, incumbent_id = armed
        if extensions >= self._max_total:
            self._refuse(now, bidder_id, Refusal.GLOBAL_CAP)
            return None
        if ends_at - now > self._window:
            self._refuse(now, bidder_id, Refusal.OUTSIDE_WINDOW)
            return None
        leader_now = self._auction.leader_id if self._auction is not None else None
        if leader_now != bidder_id or incumbent_id == bidder_id:
            self._refuse(now, bidder_id, Refusal.NO_LEAD_CHANGE)
            return None
        if self.ledger.granted_to(bidder_id) >= self._per_bidder:
            self._refuse(now, bidder_id, Refusal.BIDDER_BUDGET)
            return None

        new_end = max(ends_at, now + self.extension_for(extensions))
        if new_end <= ends_at:
            # `Auction._maybe_extend` discards an end that does not move, and would not
            # bump its own counter. Recording a grant here would leave the ledger claiming
            # an extension the auction never made — two sources of truth, disagreeing.
            self._refuse(now, bidder_id, Refusal.NO_TIME_ADDED)
            return None
        self.ledger.record_grant(
            Grant(now, bidder_id, incumbent_id, ends_at, new_end, extensions + 1))
        return new_end

    def _refuse(self, now: float, bidder_id: str | None, reason: Refusal) -> None:
        self.ledger.record_refusal(Refused(now, bidder_id, reason))


# ---------------------------------------------------------------------------
# The facade
# ---------------------------------------------------------------------------


class SoftCloseAuction:
    """Owns an `Auction` and the policy bound to it. Composition, not inheritance: the
    lifecycle, the proxy engine and the observers are all correct already; the only thing
    that needs wrapping is the one call that has to be attributed."""

    def __init__(self, auction: Auction, policy: SoftCloseExtension) -> None:
        self._auction = auction
        self._policy = policy
        policy.bind(auction)
        self._gate = threading.Lock()

    @classmethod
    def create(cls, house: AuctionHouse, auction_id: str, item: str, seller_id: str,
               starting_price: Cents, duration: float, *, policy: SoftCloseExtension,
               **kwargs: object) -> SoftCloseAuction:
        auction = house.create(auction_id, item, seller_id, starting_price, duration,
                               extensions=policy, **kwargs)
        return cls(auction, policy)

    @property
    def auction(self) -> Auction:
        """The wrapped lot, for subscribing observers and for reads. Bidding on it directly
        is legal and safe — it simply gets a hard deadline, because the policy will not
        extend for a bid it cannot attribute."""
        return self._auction

    @property
    def ledger(self) -> ExtensionLedger:
        return self._policy.ledger

    def place_bid(self, bidder_id: str, max_amount: Cents) -> BidResult:
        # Lock order: gate, then the auction's lock (taken inside `place_bid`). Nothing in
        # this module ever takes the gate while holding the auction lock, so no cycle.
        with self._gate:
            self._policy.arm(bidder_id, self._auction.leader_id)
            try:
                return self._auction.place_bid(bidder_id, max_amount)
            finally:
                self._policy.disarm()

    # -- delegated reads and lifecycle --------------------------------------

    def open(self) -> float:
        return self._auction.open()

    def close(self, *, force: bool = False) -> Outcome:
        return self._auction.close(force=force)

    def settle(self) -> Outcome:
        return self._auction.settle()

    def snapshot(self) -> AuctionSnapshot:
        return self._auction.snapshot()

    def next_valid_bid(self) -> Cents:
        return self._auction.next_valid_bid()

    @property
    def price(self) -> Cents:
        return self._auction.price

    @property
    def leader_id(self) -> str | None:
        return self._auction.leader_id

    @property
    def state(self) -> AuctionState:
        return self._auction.state

    @property
    def ends_at(self) -> float:
        return self._auction.ends_at


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    house = AuctionHouse(clock)
    audit = house.subscribe(AuditTrail())
    assert isinstance(audit, AuditTrail)
    policy = SoftCloseExtension(window=10.0, first_extension=60.0, decay=0.5, floor=10.0,
                                max_total=5, per_bidder=2)
    lot = SoftCloseAuction.create(house, "lot-501", "Leica M3", "seller-1",
                                  starting_price=1_000, duration=100.0, policy=policy,
                                  increments=TieredIncrement())
    ticker = lot.auction.subscribe(PriceTicker())
    assert isinstance(ticker, PriceTicker)
    ledger = lot.ledger

    assert [policy.extension_for(i) for i in range(5)] == [60.0, 30.0, 15.0, 10.0, 10.0]
    assert lot.open() == 100.0

    # --- 1. early bids: the README's hard case, far from the deadline -------
    lot.place_bid("alice", 10_000)
    assert lot.leader_id == "alice" and lot.price == 1_000
    lot.place_bid("bob", 4_000)
    assert lot.leader_id == "alice" and lot.price == 4_100, lot.price
    assert lot.state is AuctionState.OPEN and lot.ends_at == 100.0
    assert len(ledger.refusals_for(Refusal.OUTSIDE_WINDOW)) == 2
    print(f"t=0: alice's hidden {money(10_000)} beats bob's {money(4_000)} at "
          f"{money(lot.price)}; nothing extends 90s from the end")

    # --- 2. the ratchet, neutralised ---------------------------------------
    clock.advance(95.0)
    for _ in range(3):
        lot.place_bid("bob", lot.next_valid_bid())
    assert lot.price == 4_700, lot.price
    assert lot.leader_id == "alice", "bob never takes the lead and knows it"
    assert lot.state is AuctionState.OPEN, lot.state
    assert lot.ends_at == 100.0, "three bids in the window bought no time"
    assert len(ledger.refusals_for(Refusal.NO_LEAD_CHANGE)) == 3
    assert ledger.total_grants == 0
    print(f"t=95 (5s left): bob's ratchet — 3 accepted bids inside the window, price up to "
          f"{money(lot.price)}, deadline still t={lot.ends_at:.0f}, extensions granted 0")

    # --- 3. a real lead change buys time -----------------------------------
    clock.advance(1.0)
    carol = lot.place_bid("carol", 12_000)
    assert carol.leading and lot.price == 10_250, lot.price
    assert lot.state is AuctionState.EXTENDED, lot.state
    assert lot.ends_at == 156.0, lot.ends_at
    assert ledger.total_grants == 1
    first_grant = ledger.grants[0]
    assert first_grant.bidder_id == "carol" and first_grant.displaced_id == "alice"
    assert (first_grant.old_end, first_grant.new_end) == (100.0, 156.0), first_grant
    print(f"t=96: carol takes the lead at {money(lot.price)} and the lot extends "
          f"{first_grant.new_end - first_grant.old_end:.0f}s to t={lot.ends_at:.0f}")

    # --- 4. the tail decays ------------------------------------------------
    clock.advance(54.0)
    lot.place_bid("dan", 15_000)
    assert lot.ends_at == 180.0 and lot.price == 12_250, (lot.ends_at, lot.price)
    clock.advance(25.0)
    lot.place_bid("carol", 20_000)
    assert lot.ends_at == 190.0 and lot.price == 15_250, (lot.ends_at, lot.price)
    clock.advance(10.0)
    lot.place_bid("dan", 30_000)
    assert lot.ends_at == 195.0 and lot.price == 20_250, (lot.ends_at, lot.price)
    assert ledger.total_grants == 4
    granted_seconds = [g.new_end - g.old_end for g in ledger.grants]
    assert granted_seconds == [56.0, 24.0, 10.0, 5.0], granted_seconds
    print(f"four lead changes bought {granted_seconds} seconds — the decaying ladder plus "
          f"`max(ends_at, ...)` means each fight adds less than the last")

    # --- 5. the per-bidder budget bites ------------------------------------
    assert ledger.per_bidder() == {"carol": 2, "dan": 2}, ledger.per_bidder()
    clock.advance(7.0)
    carol_again = lot.place_bid("carol", 40_000)
    assert carol_again.leading and lot.leader_id == "carol"
    assert lot.price == 30_500, lot.price
    assert lot.ends_at == 195.0, "carol's budget is spent; the price moved, the clock did not"
    assert len(ledger.refusals_for(Refusal.BIDDER_BUDGET)) == 1
    print(f"t=192: carol retakes the lead at {money(lot.price)} but has used both her "
          f"extensions, so the deadline holds at t={lot.ends_at:.0f}")

    # --- 6. a fresh bidder still gets the last slot, then the global cap ----
    clock.advance(2.0)
    lot.place_bid("erin", 50_000)
    assert lot.ends_at == 204.0 and lot.price == 40_500, (lot.ends_at, lot.price)
    assert ledger.total_grants == 5
    clock.advance(6.0)
    lot.place_bid("frank", 60_000)
    assert lot.leader_id == "frank" and lot.price == 51_000, lot.price
    assert lot.ends_at == 204.0, "the global cap of 5 holds"
    assert len(ledger.refusals_for(Refusal.GLOBAL_CAP)) == 1
    print(f"t=200: frank takes the lead at {money(lot.price)} and gets nothing — 5 of 5 "
          f"extensions used, so downstream systems still get an auction that ends")

    # --- 7. it ends, and the ledger explains why ---------------------------
    clock.advance(5.0)
    swept = house.close_due()
    assert [aid for aid, _ in swept] == ["lot-501"], swept
    outcome = swept[0][1]
    assert outcome.sold and outcome.winner_id == "frank" and outcome.price == 51_000, outcome
    assert outcome.price < 60_000, "the winner still never spends their whole ceiling"
    assert len(audit.of_kind("AuctionExtended")) == ledger.total_grants == 5
    assert ticker.prices == sorted(ticker.prices), "price monotonicity survives the new state"
    reasons = {r.reason for r in ledger.refusals}
    assert reasons == {Refusal.OUTSIDE_WINDOW, Refusal.NO_LEAD_CHANGE,
                       Refusal.BIDDER_BUDGET, Refusal.GLOBAL_CAP}, reasons
    assert len(ledger.refusals) == 7, len(ledger.refusals)
    print(f"closed at t={clock.now:.0f}: sold to {outcome.winner_id} at {money(outcome.price)}; "
          f"{ledger.total_grants} extensions granted, {len(ledger.refusals)} refused across "
          f"{len(reasons)} distinct reasons")

    leaked = [f for f in Grant.__annotations__ if "max" in f or "amount" in f]
    assert leaked == [], leaked
    print("the ledger is seller-readable: bidders, times and deadlines, never a ceiling")

    # --- 8. the incumbent cannot hold the lot open by bidding against himself
    solo_clock = FakeClock()
    solo_policy = SoftCloseExtension(window=10.0, first_extension=60.0, floor=10.0)
    solo = SoftCloseAuction(
        Auction("lot-502", "Sniped lot", "seller-2", 1_000, 100.0,
                extensions=solo_policy, clock=solo_clock), solo_policy)
    solo.open()
    solo.place_bid("alice", 10_000)
    solo_clock.advance(95.0)
    self_raise = solo.place_bid("alice", 20_000)
    assert self_raise.leading and solo.leader_id == "alice"
    assert solo.price == 10_250, solo.price  # she raised the price against her own old ceiling
    assert solo.state is AuctionState.OPEN and solo.ends_at == 100.0
    assert len(solo.ledger.refusals_for(Refusal.NO_LEAD_CHANGE)) == 1
    print(f"the incumbent raising her own ceiling in the window buys no time — and costs her "
          f"{money(solo.price - 1_000)}, which is its own deterrent")

    # --- 9. fails closed for a bid that bypasses the handle ----------------
    solo_clock.advance(1.0)
    raw = solo.auction.place_bid("bob", 30_000)
    assert raw.leading and solo.ends_at == 100.0, solo.ends_at
    assert len(solo.ledger.refusals_for(Refusal.UNATTRIBUTABLE)) == 1
    print("a bid placed on the wrapped Auction directly cannot be attributed, so it gets a "
          "hard deadline: unsafe input loses time, it never gains it")

    # --- 10. ledger and auction agree under contention ---------------------
    race_clock = FakeClock()
    race_policy = SoftCloseExtension(window=100.0, first_extension=5.0, decay=1.0, floor=5.0,
                                     max_total=4, per_bidder=1)
    race = SoftCloseAuction(
        Auction("lot-503", "Contended lot", "seller-3", 1_000, 1.0,
                extensions=race_policy, clock=race_clock), race_policy)
    race_ticker = race.auction.subscribe(PriceTicker())
    assert isinstance(race_ticker, PriceTicker)
    race.open()
    maxima = {f"bidder-{i}": 5_000 + i * 1_000 for i in range(8)}
    gate = threading.Barrier(len(maxima))
    rejected = 0
    tally = threading.Lock()

    def bid_once(bidder: str, amount: Cents) -> None:
        nonlocal rejected
        gate.wait()
        try:
            race.place_bid(bidder, amount)
        except BidTooLowError:
            with tally:
                rejected += 1

    threads = [threading.Thread(target=bid_once, args=item) for item in maxima.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Two pieces of state now describe the same fact — the ledger's grant count and the
    # auction's `extensions`. Under eight-way contention they must still be one number.
    grants = race.ledger.total_grants
    assert grants == race.snapshot().extensions, (grants, race.snapshot().extensions)
    assert 1 <= grants <= 4, grants
    assert all(count <= 1 for count in race.ledger.per_bidder().values()), race.ledger.per_bidder()
    assert race.leader_id == max(maxima, key=lambda b: maxima[b]), race.leader_id
    assert race.price <= maxima[race.leader_id or ""], race.price
    assert race_ticker.prices == sorted(race_ticker.prices)
    assert race.ends_at <= 1.0 + 4 * 5.0, race.ends_at
    accepted = 8 - rejected
    assert len(race.ledger.grants) + len(race.ledger.refusals) == accepted, (
        "one extension decision per accepted bid, no more and no fewer")
    print(f"8 concurrent bidders through one handle: {accepted} bids accepted, {rejected} "
          f"rejected as too low, {grants} extension(s) granted and recorded identically by "
          f"the ledger and the auction, leader {race.leader_id} at {money(race.price)}, "
          f"deadline t={race.ends_at:.0f}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
