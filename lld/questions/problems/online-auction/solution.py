"""Online Auction — proxy bidding, anti-sniping, and a state machine with five states.

Central abstraction: `Auction.place_bid(bidder, max_amount)`. A bid is a secret maximum, not a
price; the auction runs the eBay proxy algorithm so the highest maximum leads at one increment
above the second highest, and the leader's own ceiling is never revealed or fully spent.

Patterns: State (draft/open/extended/closed/settled with a legal-transition table), Strategy
(IncrementPolicy and ExtensionPolicy), Observer (bid broadcast to audit, notifier and ticker),
injected clock so anti-sniping is tested in microseconds instead of minutes.
"""

from __future__ import annotations

import bisect
import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Sequence

# ---------------------------------------------------------------------------
# Money. Integer cents throughout: floats and money do not mix, and an increment
# ladder built on floats produces bids that are one hundredth of a cent too low.
# ---------------------------------------------------------------------------

Cents = int


def money(cents: Cents) -> str:
    return f"${cents / 100:,.2f}"


# ---------------------------------------------------------------------------
# Errors — one per rule, so a caller can react rather than parse a string
# ---------------------------------------------------------------------------


class AuctionError(Exception):
    """Base class for every failure this module raises."""


class InvalidTransitionError(AuctionError):
    """Raised when the lifecycle is driven into a state it cannot reach from here."""

    def __init__(self, auction_id: str, source: AuctionState, target: AuctionState) -> None:
        super().__init__(f"auction {auction_id!r}: cannot go {source.value} -> {target.value}")
        self.source = source
        self.target = target


class AuctionNotLiveError(AuctionError):
    """Raised when bidding on an auction that has not opened or has already ended."""


class BidTooLowError(AuctionError):
    """Raised when a maximum does not clear the current price plus the minimum increment."""

    def __init__(self, offered: Cents, required: Cents) -> None:
        super().__init__(f"bid of {money(offered)} is below the required {money(required)}")
        self.offered = offered
        self.required = required


class SelfBiddingError(AuctionError):
    """Raised when the seller bids on their own lot — shill bidding, and it is fraud."""


class ReserveNotMetError(AuctionError):
    """Raised when settling an auction that closed without clearing its reserve."""


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


class AuctionState(Enum):
    DRAFT = "draft"
    OPEN = "open"
    EXTENDED = "extended"
    CLOSED = "closed"
    SETTLED = "settled"


# The legal-transition table is the state machine. Keeping it as data rather than as `if`
# statements scattered through the methods means an illegal transition is impossible to write
# by accident, and adding a state is one line here plus its guard.
_LEGAL_TRANSITIONS: dict[AuctionState, frozenset[AuctionState]] = {
    AuctionState.DRAFT: frozenset({AuctionState.OPEN, AuctionState.CLOSED}),
    AuctionState.OPEN: frozenset({AuctionState.EXTENDED, AuctionState.CLOSED}),
    AuctionState.EXTENDED: frozenset({AuctionState.EXTENDED, AuctionState.CLOSED}),
    AuctionState.CLOSED: frozenset({AuctionState.SETTLED}),
    AuctionState.SETTLED: frozenset(),
}

_LIVE_STATES = frozenset({AuctionState.OPEN, AuctionState.EXTENDED})


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bid:
    """A bidder's secret ceiling, not a price.

    `sequence` is the tie-breaker and the reason it exists: when two bidders name the same
    maximum, the one who committed first wins, and comparing timestamps is not enough because a
    fake clock — or a real one at millisecond resolution — hands out duplicates.
    """

    bidder_id: str
    max_amount: Cents
    placed_at: float
    sequence: int


@dataclass(frozen=True, slots=True)
class BidResult:
    """What the bidder is told: never the leader's ceiling, only whether they are winning."""

    accepted: bool
    leading: bool
    price: Cents
    leader_id: str
    your_max: Cents

    def __str__(self) -> str:
        verdict = "leading" if self.leading else f"outbid by {self.leader_id}"
        return f"{verdict} at {money(self.price)}"


@dataclass(frozen=True, slots=True)
class Outcome:
    """The result of closing. `sold` is false for no bids and for an unmet reserve alike, but the
    reason differs and the seller cares about the difference."""

    sold: bool
    winner_id: str | None
    price: Cents
    reason: str


@dataclass(frozen=True, slots=True)
class AuctionSnapshot:
    """A consistent read of a live auction, taken under the lock so the fields agree with each
    other. Handing out the `Auction` itself would let a UI read a price from one instant and a
    leader from another."""

    auction_id: str
    item: str
    state: AuctionState
    price: Cents
    leader_id: str | None
    bid_count: int
    ends_at: float
    extensions: int
    reserve_met: bool


# ---------------------------------------------------------------------------
# Events and observers — the bid broadcast
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AuctionEvent:
    auction_id: str
    at: float

    @property
    def kind(self) -> str:
        return type(self).__name__


@dataclass(frozen=True, slots=True)
class BidAccepted(AuctionEvent):
    bidder_id: str
    price: Cents
    leader_id: str


@dataclass(frozen=True, slots=True)
class Outbid(AuctionEvent):
    """Sent to whoever just lost the lead — including a bidder who lost it in the same call that
    accepted their bid, because a proxy can outbid you the instant you bid."""

    bidder_id: str
    price: Cents
    leader_id: str


@dataclass(frozen=True, slots=True)
class AuctionExtended(AuctionEvent):
    old_end: float
    new_end: float
    extension: int


@dataclass(frozen=True, slots=True)
class AuctionOpened(AuctionEvent):
    ends_at: float


@dataclass(frozen=True, slots=True)
class AuctionFinished(AuctionEvent):
    outcome: Outcome


class AuctionObserver(ABC):
    """One method, so adding an observer never widens an interface every observer must implement.

    Observers run on the bidding thread but outside the auction lock. They must be fast and they
    must not raise; the dispatcher isolates them anyway, because a broken audit log must not stop
    an auction.
    """

    @abstractmethod
    def notify(self, event: AuctionEvent) -> None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class AuditTrail(AuctionObserver):
    """Every event, in order, forever. The compliance answer to "who bid what, when"."""

    def __init__(self) -> None:
        self.events: list[AuctionEvent] = []
        self._lock = threading.Lock()

    def notify(self, event: AuctionEvent) -> None:
        with self._lock:  # observers are notified from bidder threads; the list is shared
            self.events.append(event)

    def of_kind(self, kind: str) -> list[AuctionEvent]:
        with self._lock:
            return [e for e in self.events if e.kind == kind]

    def __len__(self) -> int:
        with self._lock:
            return len(self.events)


class OutbidNotifier(AuctionObserver):
    """Reacts to exactly one event type and ignores the rest.

    Stands in for the email or push pipeline. It deliberately does not know the leader's maximum,
    because that is the one number an auction must never leak — knowing it turns proxy bidding
    into a first-price auction.
    """

    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def notify(self, event: AuctionEvent) -> None:
        if not isinstance(event, Outbid):
            return
        text = f"you were outbid on {event.auction_id}; the price is now {money(event.price)}"
        with self._lock:
            self.messages.append((event.bidder_id, text))

    def for_bidder(self, bidder_id: str) -> list[str]:
        with self._lock:
            return [text for who, text in self.messages if who == bidder_id]


class PriceTicker(AuctionObserver):
    """The live price feed a watcher's browser subscribes to. Records only price changes, which
    is what makes its history a clean proof that the price never went backwards."""

    def __init__(self) -> None:
        self.history: list[tuple[float, Cents]] = []
        self._lock = threading.Lock()

    def notify(self, event: AuctionEvent) -> None:
        if not isinstance(event, BidAccepted):
            return
        with self._lock:
            if not self.history or self.history[-1][1] != event.price:
                self.history.append((event.at, event.price))

    @property
    def prices(self) -> list[Cents]:
        with self._lock:
            return [price for _, price in self.history]


class FlakyObserver(AuctionObserver):
    """Exists to prove isolation: it raises on every event, and the auction does not care."""

    def __init__(self) -> None:
        self.calls = 0

    def notify(self, event: AuctionEvent) -> None:
        self.calls += 1
        raise RuntimeError("downstream notification service is down")


# ---------------------------------------------------------------------------
# Strategy 1: what counts as a meaningful raise
# ---------------------------------------------------------------------------


class IncrementPolicy(ABC):
    """The minimum a bid must clear the current price by. This is the anti-penny-war rule: without
    it, a $500 lot takes four thousand bids to move a dollar."""

    @abstractmethod
    def minimum_increment(self, price: Cents) -> Cents: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class FixedIncrement(IncrementPolicy):
    """One step, whatever the price. Fine for a single-category marketplace, wrong the moment the
    catalogue spans a $3 paperback and a $30,000 car."""

    def __init__(self, step: Cents) -> None:
        if step <= 0:
            raise AuctionError("increment step must be positive")
        self._step = step

    def minimum_increment(self, price: Cents) -> Cents:
        return self._step


class TieredIncrement(IncrementPolicy):
    """The eBay ladder: the increment grows in bands as the price does.

    Thresholds are kept sorted so the lookup is a binary search rather than a walk, which matters
    because this is called at least twice on every bid on the hot path.
    """

    _DEFAULT: tuple[tuple[Cents, Cents], ...] = (
        (100, 5), (500, 25), (2_500, 50), (10_000, 100), (25_000, 250),
        (50_000, 500), (100_000, 1_000), (250_000, 2_500), (500_000, 5_000),
    )

    def __init__(self, bands: Sequence[tuple[Cents, Cents]] | None = None,
                 top_increment: Cents = 10_000) -> None:
        bands = tuple(bands) if bands is not None else self._DEFAULT
        if any(b <= 0 or inc <= 0 for b, inc in bands):
            raise AuctionError("band bounds and increments must be positive")
        if list(bands) != sorted(bands):
            raise AuctionError("bands must be sorted by upper bound")
        self._bounds = [bound for bound, _ in bands]
        self._steps = [step for _, step in bands]
        self._top = top_increment

    def minimum_increment(self, price: Cents) -> Cents:
        index = bisect.bisect_right(self._bounds, price)
        return self._steps[index] if index < len(self._steps) else self._top


class PercentageIncrement(IncrementPolicy):
    """A percentage of the current price with a floor. Smooth where the ladder is steppy, and the
    natural choice when the same engine runs charity lots and industrial surplus."""

    def __init__(self, percent: float, floor: Cents = 100) -> None:
        if percent <= 0 or floor <= 0:
            raise AuctionError("percent and floor must be positive")
        self._percent = percent
        self._floor = floor

    def minimum_increment(self, price: Cents) -> Cents:
        return max(self._floor, int(price * self._percent / 100.0))


# ---------------------------------------------------------------------------
# Strategy 2: anti-sniping
# ---------------------------------------------------------------------------


class ExtensionPolicy(ABC):
    """Given a bid landing at `now`, decide the new end time — or None to leave it alone.

    Sniping is not cheating, but a hard deadline turns an auction into a reflex test and
    systematically underprices lots. Extending on a late bid restores the "keep bidding until
    nobody raises" property that makes the price mean something.
    """

    @abstractmethod
    def extend(self, now: float, ends_at: float, extensions: int) -> float | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NoExtension(ExtensionPolicy):
    """Hard deadline. Predictable for the seller, and a snipe wins by definition."""

    def extend(self, now: float, ends_at: float, extensions: int) -> float | None:
        return None


class SlidingWindowExtension(ExtensionPolicy):
    """If a bid lands within `window` of the end, push the end out — capped at `max_extensions`.

    The cap is not decoration. Without it two bidders with deep pockets can keep an auction open
    indefinitely, and every downstream system that assumed auctions end has to grow a timeout.
    `max()` guarantees the end never moves earlier, which matters when a bid arrives just after a
    previous extension already pushed the end well past `now + extend_by`.
    """

    def __init__(self, window: float, extend_by: float, max_extensions: int = 10) -> None:
        if window <= 0 or extend_by <= 0 or max_extensions < 0:
            raise AuctionError("window and extension must be positive")
        self._window = window
        self._extend_by = extend_by
        self._max = max_extensions

    def extend(self, now: float, ends_at: float, extensions: int) -> float | None:
        if extensions >= self._max or ends_at - now > self._window:
            return None
        return max(ends_at, now + self._extend_by)


# ---------------------------------------------------------------------------
# The auction
# ---------------------------------------------------------------------------


class Auction:
    """One lot: its lifecycle, its proxy-bidding engine and its observers.

    Thread safety is one `RLock` per auction rather than one global lock, because a marketplace's
    contention is always within a lot and never across them. The lock covers read-decide-write as
    a single critical section: computing the required bid, comparing it against the stored leader
    and installing the new leader must be atomic, or two bidders both read a price of $41 and both
    become leader. Observers are notified after the lock is released — calling out to unknown code
    while holding a lock is how deadlocks are made.
    """

    def __init__(self, auction_id: str, item: str, seller_id: str, starting_price: Cents,
                 duration: float, *, reserve_price: Cents = 0,
                 increments: IncrementPolicy | None = None,
                 extensions: ExtensionPolicy | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if starting_price < 0 or duration <= 0:
            raise AuctionError("starting price must be non-negative and duration positive")
        self.auction_id = auction_id
        self.item = item
        self.seller_id = seller_id
        self.starting_price = starting_price
        self.reserve_price = reserve_price
        self._duration = duration
        self._increments = increments or TieredIncrement()
        self._extensions = extensions or NoExtension()
        self._clock = clock

        self._state = AuctionState.DRAFT
        self._price = starting_price
        self._leader: Bid | None = None
        self._bids: list[Bid] = []
        self._sequence = itertools.count(1)
        self._ends_at = float("inf")
        self._extension_count = 0
        self._outcome: Outcome | None = None
        self._observers: list[AuctionObserver] = []
        self._lock = threading.RLock()
        self.observer_failures = 0

    # -- observer registration ---------------------------------------------

    def subscribe(self, observer: AuctionObserver) -> AuctionObserver:
        with self._lock:
            self._observers.append(observer)
        return observer

    def _publish(self, events: Sequence[AuctionEvent]) -> None:
        """Called outside the auction lock. Each observer is isolated: a listener that raises is
        counted and skipped, because losing an audit line is better than losing the bid."""
        with self._lock:
            observers = list(self._observers)
        for event in events:
            for observer in observers:
                try:
                    observer.notify(event)
                except Exception:  # noqa: BLE001 - deliberate isolation boundary
                    self.observer_failures += 1

    # -- lifecycle ----------------------------------------------------------

    def _transition(self, target: AuctionState) -> None:
        """Every state change goes through here. Caller must hold the lock."""
        if target not in _LEGAL_TRANSITIONS[self._state]:
            raise InvalidTransitionError(self.auction_id, self._state, target)
        self._state = target

    def open(self) -> float:
        with self._lock:
            self._transition(AuctionState.OPEN)
            now = self._clock()
            self._ends_at = now + self._duration
            ends_at = self._ends_at
        self._publish([AuctionOpened(self.auction_id, now, ends_at)])
        return ends_at

    def close(self, *, force: bool = False) -> Outcome:
        """Idempotent on purpose: a timer sweep and a seller's manual close can race, and the
        second caller should get the same answer rather than an exception."""
        with self._lock:
            if self._state in (AuctionState.CLOSED, AuctionState.SETTLED):
                assert self._outcome is not None
                return self._outcome
            now = self._clock()
            if not force and self._state in _LIVE_STATES and now < self._ends_at:
                raise AuctionNotLiveError(
                    f"auction {self.auction_id!r} does not end for another "
                    f"{self._ends_at - now:.1f}s")
            self._transition(AuctionState.CLOSED)
            self._outcome = self._decide_outcome()
            outcome = self._outcome
        self._publish([AuctionFinished(self.auction_id, now, outcome)])
        return outcome

    def _decide_outcome(self) -> Outcome:
        if self._leader is None:
            return Outcome(False, None, self._price, "no bids were placed")
        if self._price < self.reserve_price:
            return Outcome(False, None, self._price,
                           f"reserve of {money(self.reserve_price)} not met")
        return Outcome(True, self._leader.bidder_id, self._price, "sold")

    def settle(self) -> Outcome:
        """Payment captured and the lot handed over. Terminal."""
        with self._lock:
            if self._state is not AuctionState.CLOSED:
                raise InvalidTransitionError(self.auction_id, self._state, AuctionState.SETTLED)
            assert self._outcome is not None
            if not self._outcome.sold:
                raise ReserveNotMetError(
                    f"auction {self.auction_id!r} cannot be settled: {self._outcome.reason}")
            self._transition(AuctionState.SETTLED)
            return self._outcome

    # -- bidding ------------------------------------------------------------

    def next_valid_bid(self) -> Cents:
        """What the UI shows in the bid box. Derived, never stored, so it cannot go stale."""
        with self._lock:
            if self._leader is None:
                return self.starting_price
            return self._price + self._increments.minimum_increment(self._price)

    def place_bid(self, bidder_id: str, max_amount: Cents) -> BidResult:
        """Place a proxy bid: `max_amount` is the ceiling, not the price paid.

        The eBay rule, in three branches. A strictly higher maximum takes the lead and pays one
        increment above the previous leader's ceiling, capped at its own. An equal maximum loses
        to the incumbent — first commitment wins — and pushes the price to the tied amount. A
        lower maximum loses immediately but still raises the price to one increment above itself,
        which is why a bidder can be outbid by the same call that accepted their bid.
        """
        events: list[AuctionEvent] = []
        with self._lock:
            now = self._clock()
            self._assert_biddable(now)
            if bidder_id == self.seller_id:
                raise SelfBiddingError(
                    f"{bidder_id!r} is the seller of {self.auction_id!r} and may not bid")
            required = self.next_valid_bid()
            if max_amount < required:
                raise BidTooLowError(max_amount, required)

            bid = Bid(bidder_id, max_amount, now, next(self._sequence))
            self._bids.append(bid)
            previous_leader = self._leader

            if previous_leader is None:
                self._leader = bid
                self._price = self.starting_price
            elif max_amount > previous_leader.max_amount:
                step = self._increments.minimum_increment(previous_leader.max_amount)
                self._price = min(max_amount, previous_leader.max_amount + step)
                self._leader = bid
            else:
                # Ties included: the incumbent keeps the lead, the challenger sets the price.
                step = self._increments.minimum_increment(max_amount)
                self._price = min(previous_leader.max_amount, max_amount + step)

            leader = self._leader
            assert leader is not None
            leading = leader is bid
            events.append(BidAccepted(self.auction_id, now, bidder_id, self._price,
                                      leader.bidder_id))
            loser = previous_leader if leading else bid
            if loser is not None:
                events.append(Outbid(self.auction_id, now, loser.bidder_id, self._price,
                                     leader.bidder_id))
            events.extend(self._maybe_extend(now))
            result = BidResult(True, leading, self._price, leader.bidder_id, max_amount)

        self._publish(events)
        return result

    def _assert_biddable(self, now: float) -> None:
        if self._state is AuctionState.DRAFT:
            raise AuctionNotLiveError(f"auction {self.auction_id!r} has not opened yet")
        if self._state not in _LIVE_STATES:
            raise AuctionNotLiveError(f"auction {self.auction_id!r} is {self._state.value}")
        if now >= self._ends_at:
            raise AuctionNotLiveError(
                f"auction {self.auction_id!r} ended {now - self._ends_at:.1f}s ago")

    def _maybe_extend(self, now: float) -> list[AuctionEvent]:
        """Anti-sniping. Caller holds the lock; the policy decides, the auction records."""
        new_end = self._extensions.extend(now, self._ends_at, self._extension_count)
        if new_end is None or new_end <= self._ends_at:
            return []
        old_end, self._ends_at = self._ends_at, new_end
        self._extension_count += 1
        if self._state is AuctionState.OPEN:
            self._transition(AuctionState.EXTENDED)
        return [AuctionExtended(self.auction_id, now, old_end, new_end, self._extension_count)]

    # -- reads --------------------------------------------------------------

    def snapshot(self) -> AuctionSnapshot:
        with self._lock:
            return AuctionSnapshot(
                self.auction_id, self.item, self._state, self._price,
                self._leader.bidder_id if self._leader else None, len(self._bids),
                self._ends_at, self._extension_count, self._price >= self.reserve_price)

    @property
    def state(self) -> AuctionState:
        with self._lock:
            return self._state

    @property
    def price(self) -> Cents:
        with self._lock:
            return self._price

    @property
    def leader_id(self) -> str | None:
        with self._lock:
            return self._leader.bidder_id if self._leader else None

    @property
    def ends_at(self) -> float:
        with self._lock:
            return self._ends_at

    @property
    def bid_history(self) -> list[Bid]:
        with self._lock:
            return list(self._bids)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class AuctionHouse:
    """Owns the auctions and the house-wide observers.

    Its lock guards only the registry dictionary, never a bid: holding a house lock across a bid
    would serialise every lot in the marketplace behind the busiest one.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._auctions: dict[str, Auction] = {}
        self._house_observers: list[AuctionObserver] = []
        self._lock = threading.Lock()

    def subscribe(self, observer: AuctionObserver) -> AuctionObserver:
        """Attach to every auction, existing and future — the audit log and the fraud monitor."""
        with self._lock:
            self._house_observers.append(observer)
            auctions = list(self._auctions.values())
        for auction in auctions:
            auction.subscribe(observer)
        return observer

    def create(self, auction_id: str, item: str, seller_id: str, starting_price: Cents,
               duration: float, **kwargs: object) -> Auction:
        with self._lock:
            if auction_id in self._auctions:
                raise AuctionError(f"auction {auction_id!r} already exists")
            auction = Auction(auction_id, item, seller_id, starting_price, duration,
                              clock=self._clock, **kwargs)  # type: ignore[arg-type]
            self._auctions[auction_id] = auction
            observers = list(self._house_observers)
        for observer in observers:
            auction.subscribe(observer)
        return auction

    def get(self, auction_id: str) -> Auction:
        with self._lock:
            try:
                return self._auctions[auction_id]
            except KeyError:
                raise AuctionError(f"no auction {auction_id!r}") from None

    def close_due(self) -> list[tuple[str, Outcome]]:
        """The sweeper a scheduler runs. Auctions do not close themselves — nothing here has a
        thread — so an expired auction is closed by whoever notices first."""
        now = self._clock()
        with self._lock:
            candidates = list(self._auctions.values())
        finished = []
        for auction in candidates:
            if auction.state in _LIVE_STATES and now >= auction.ends_at:
                finished.append((auction.auction_id, auction.close()))
        return finished

    def live(self) -> list[AuctionSnapshot]:
        with self._lock:
            auctions = list(self._auctions.values())
        return [a.snapshot() for a in auctions if a.state in _LIVE_STATES]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Anti-sniping is a property of a two-minute window. An injected clock is what turns a
    two-minute test into a microsecond one, with exact assertions instead of tolerances."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    clock = FakeClock()
    house = AuctionHouse(clock)
    audit = house.subscribe(AuditTrail())
    assert isinstance(audit, AuditTrail)

    camera = house.create(
        "lot-101", "Leica M3", "seller-1", starting_price=1_000, duration=100.0,
        increments=TieredIncrement(),
        extensions=SlidingWindowExtension(window=10.0, extend_by=15.0, max_extensions=2),
    )
    notifier = camera.subscribe(OutbidNotifier())
    ticker = camera.subscribe(PriceTicker())
    flaky = camera.subscribe(FlakyObserver())
    assert isinstance(notifier, OutbidNotifier) and isinstance(ticker, PriceTicker)
    assert isinstance(flaky, FlakyObserver)

    # --- 1. a draft auction takes no bids ---------------------------------
    try:
        camera.place_bid("alice", 5_000)
        raise AssertionError("a draft auction must refuse bids")
    except AuctionNotLiveError as exc:
        print(f"state machine: {exc}")

    ends_at = camera.open()
    assert camera.state is AuctionState.OPEN and ends_at == 100.0
    print(f"opened {camera.item!r} at {money(camera.starting_price)}, ending at t={ends_at:.0f}")

    # --- 2. proxy bidding: the leader does not pay their maximum -----------
    first = camera.place_bid("alice", 10_000)
    assert first.leading and camera.price == 1_000, camera.price
    print(f"alice sets a secret max of {money(10_000)} -> price stays at "
          f"{money(camera.price)} (she pays the start, not her ceiling)")

    second = camera.place_bid("bob", 4_000)
    assert not second.leading and camera.leader_id == "alice"
    assert camera.price == 4_100, camera.price  # bob's max plus one $1.00 increment
    print(f"bob bids {money(4_000)} and is outbid inside the same call: price {money(camera.price)},"
          f" leader still {camera.leader_id}")
    assert notifier.for_bidder("bob"), "bob must be told immediately"

    # --- 3. taking the lead costs one increment over the old ceiling -------
    third = camera.place_bid("bob", 12_000)
    assert third.leading and camera.leader_id == "bob"
    assert camera.price == 10_250, camera.price  # alice's 100.00 ceiling + the 2.50 band step
    print(f"bob raises to {money(12_000)} and leads at {money(camera.price)} — one increment "
          f"above alice's ceiling, not his own")
    assert notifier.for_bidder("alice"), "alice must be told she lost the lead"

    # --- 4. an exact tie goes to whoever committed first --------------------
    tie = camera.place_bid("carol", 12_000)
    assert not tie.leading and camera.leader_id == "bob", camera.leader_id
    assert camera.price == 12_000, camera.price
    print(f"carol matches bob's {money(12_000)} exactly: price {money(camera.price)}, "
          f"lead stays with {camera.leader_id} (earlier sequence wins)")

    # --- 5. the increment rule, and the seller who may not bid -------------
    required = camera.next_valid_bid()
    assert required == 12_250, required
    try:
        camera.place_bid("dan", 12_100)
        raise AssertionError("a bid inside the increment must be refused")
    except BidTooLowError as exc:
        print(f"increment enforced: {exc}")
    try:
        camera.place_bid("seller-1", 50_000)
        raise AssertionError("the seller must not bid on their own lot")
    except SelfBiddingError as exc:
        print(f"shill bidding blocked: {exc}")

    # --- 6. anti-sniping: a late bid moves the deadline --------------------
    clock.advance(95.0)
    snipe = camera.place_bid("dan", 20_000)
    assert snipe.leading and camera.state is AuctionState.EXTENDED
    assert camera.ends_at == 110.0, camera.ends_at
    print(f"snipe at t=95 (5s left): extended to t={camera.ends_at:.0f}, "
          f"dan leads at {money(camera.price)}")

    clock.advance(10.0)
    camera.place_bid("erin", 25_000)
    assert camera.ends_at == 120.0, camera.ends_at
    print(f"second snipe at t=105: extended again to t={camera.ends_at:.0f}")

    clock.advance(13.0)
    camera.place_bid("frank", 30_000)
    assert camera.ends_at == 120.0, "the two-extension cap must hold"
    assert camera.leader_id == "frank" and camera.price == 25_500, camera.price
    print(f"third snipe at t=118: cap of 2 extensions reached, end stays t="
          f"{camera.ends_at:.0f}, frank leads at {money(camera.price)}")

    # --- 7. closing, and the bids that arrive one second too late ----------
    clock.advance(3.0)
    try:
        camera.place_bid("gita", 40_000)
        raise AssertionError("a bid after the end must be refused")
    except AuctionNotLiveError as exc:
        print(f"deadline honoured: {exc}")

    outcome = camera.close()
    assert outcome.sold and outcome.winner_id == "frank" and outcome.price == 25_500
    assert camera.state is AuctionState.CLOSED
    assert camera.close() == outcome, "closing twice must be idempotent"
    print(f"closed: sold to {outcome.winner_id} at {money(outcome.price)} "
          f"(his ceiling was {money(30_000)} — proxy bidding never spends it all)")

    settled = camera.settle()
    assert camera.state is AuctionState.SETTLED and settled.sold
    try:
        camera.settle()
        raise AssertionError("settling twice must be refused")
    except InvalidTransitionError as exc:
        print(f"terminal state: {exc}")

    # --- 8. the observers saw all of it, and the broken one changed nothing -
    accepted = audit.of_kind("BidAccepted")
    extended = audit.of_kind("AuctionExtended")
    assert len(accepted) == 7 and len(extended) == 2, (len(accepted), len(extended))
    assert ticker.prices == sorted(ticker.prices), "the price must never move backwards"
    assert camera.observer_failures == flaky.calls == len(audit), camera.observer_failures
    print(f"observers: {len(audit)} audited events, {len(notifier.messages)} outbid notices, "
          f"ticker {[money(p) for p in ticker.prices[:4]]}...")
    print(f"a listener that raises on every event was called {flaky.calls} times and broke nothing")

    # --- 9. a reserve that is never met ------------------------------------
    reserve_clock = FakeClock()
    reserve_house = AuctionHouse(reserve_clock)
    vase = reserve_house.create("lot-202", "Ming vase", "seller-2", starting_price=1_000,
                                duration=50.0, reserve_price=100_000)
    vase.open()
    vase.place_bid("hugo", 30_000)
    assert vase.price == 1_000 and not vase.snapshot().reserve_met
    reserve_clock.advance(60.0)
    swept = reserve_house.close_due()
    assert [aid for aid, _ in swept] == ["lot-202"], swept
    unsold = swept[0][1]
    assert not unsold.sold and "reserve" in unsold.reason
    print(f"reserve auction closed by the sweeper: {unsold.reason}, top bid {money(vase.price)}")
    try:
        vase.settle()
        raise AssertionError("an unsold lot cannot be settled")
    except ReserveNotMetError as exc:
        print(f"settlement refused: {exc}")

    # --- 10. the same bids under three increment policies ------------------
    print("same two bids (max 100.00 then max 40.00) under three increment policies:")
    for policy in (TieredIncrement(), FixedIncrement(500), PercentageIncrement(10.0)):
        probe_clock = FakeClock()
        lot = Auction("probe", "probe", "s", 1_000, 10.0, increments=policy, clock=probe_clock)
        lot.open()
        lot.place_bid("a", 10_000)
        lot.place_bid("b", 4_000)
        print(f"  {policy.name:<20} price after the losing bid: {money(lot.price)}")
        assert lot.leader_id == "a" and lot.price <= 10_000

    # --- 11. hard deadline: the same snipe with extensions turned off ------
    hard_clock = FakeClock()
    hard = Auction("lot-303", "First edition", "seller-3", 1_000, 100.0,
                   extensions=NoExtension(), clock=hard_clock)
    hard.open()
    hard.place_bid("ida", 5_000)
    hard_clock.advance(99.5)
    hard.place_bid("jack", 9_000)
    assert hard.state is AuctionState.OPEN and hard.ends_at == 100.0
    hard_clock.advance(1.0)
    assert hard.close().winner_id == "jack"
    print("with NoExtension the identical snipe wins on a hard deadline — the policy is the "
          "whole difference")

    # --- 12. concurrent bidders on one lot ---------------------------------
    race_clock = FakeClock()
    race = Auction("lot-404", "Contended lot", "seller-4", 1_000, 1_000.0, clock=race_clock)
    race_ticker = race.subscribe(PriceTicker())
    assert isinstance(race_ticker, PriceTicker)
    race.open()
    maxima = {f"bidder-{i}": 5_000 + i * 1_000 for i in range(8)}
    accepted_bids: list[str] = []
    rejected = 0
    tally_lock = threading.Lock()
    gate = threading.Barrier(len(maxima))

    def bid_once(bidder: str, amount: Cents) -> None:
        nonlocal rejected
        gate.wait()  # start together, so the read-decide-write really does interleave
        try:
            race.place_bid(bidder, amount)
        except BidTooLowError:
            with tally_lock:
                rejected += 1
            return
        with tally_lock:
            accepted_bids.append(bidder)

    threads = [threading.Thread(target=bid_once, args=(b, m)) for b, m in maxima.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    winner = max(maxima, key=lambda b: maxima[b])
    assert race.leader_id == winner, (race.leader_id, winner)
    assert race.price <= maxima[winner], "the leader can never be charged above their ceiling"
    assert len(accepted_bids) + rejected == len(maxima)
    assert race_ticker.prices == sorted(race_ticker.prices), "price monotonicity under contention"
    seqs = [bid.sequence for bid in race.bid_history]
    assert seqs == list(range(1, len(accepted_bids) + 1)), seqs
    print(f"8 concurrent bidders: {len(accepted_bids)} accepted and {rejected} rejected as too "
          f"low (the split depends on arrival order; the winner does not) — leader "
          f"{race.leader_id} at {money(race.price)}, ceiling {money(maxima[winner])}")

    assert len(house.live()) == 0 and len(reserve_house.live()) == 0
    print("all auction invariants hold")


if __name__ == "__main__":
    demo()
