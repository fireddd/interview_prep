"""Extension 1 (SDE-1): composable increment ladders and a leak-free reserve monitor.

What it adds
------------
Three new `IncrementPolicy` implementations, all *decorators* over an existing policy
rather than replacements for it, plus one observer:

  * `RoundedIncrement(inner, unit)` — widens each step just enough that the resulting
    price lands on a clean multiple ($45.00, not $41.00). Buyers read round numbers as
    prices and odd numbers as glitches.
  * `ReserveAwareIncrement(inner, reserve, coarse_step)` — coarse steps below the reserve,
    the wrapped ladder at or above it. Stops a time-waster walking a $500 reserve upward
    in $1.00 nuisance bids, each of which costs the house an outbid email.
  * `CompositeIncrement(*policies)` — the strictest of several rules wins. This is how a
    marketplace runs "at least 5% and at least $5" without writing a fourth class.
  * `ReserveWatch` — an observer that tells the seller the instant the reserve is cleared,
    using only the public price in `BidAccepted`.

The point of the tier: the `Auction` calls `minimum_increment` twice on the hot path and
otherwise knows nothing about how the number is produced. Everything here lives behind
that call. `solution.py` is untouched, and every existing policy still works as-is because
each of these takes one as its `inner`.

Client-contract delta
---------------------
Purely additive. No existing method changes signature, no existing invariant is weakened:
the price still only rises, the leader is still never charged above their own ceiling, and
the leader's ceiling is still never published.

One behaviour a client must know about `RoundedIncrement`: roundness is a property of the
*ladder*, not a guarantee about the final price. When a bidder's own maximum is lower than
the next rung, `place_bid` clamps to that maximum — and a bidder may name any number they
like. Rounding the ladder cannot round a ceiling somebody typed by hand, and pretending
otherwise would mean charging a bidder more than they authorised.
"""

from __future__ import annotations

from solution import (
    Auction,
    AuctionError,
    AuctionEvent,
    AuctionObserver,
    AuditTrail,
    BidAccepted,
    Cents,
    FakeClock,
    FixedIncrement,
    IncrementPolicy,
    PercentageIncrement,
    TieredIncrement,
    money,
)

# ---------------------------------------------------------------------------
# Ladder decorators
# ---------------------------------------------------------------------------


def _round_up(value: Cents, unit: Cents) -> Cents:
    """Smallest multiple of `unit` that is >= `value`. Integer arithmetic only: `math.ceil`
    on a division would route money through a float, and a float ladder produces steps that
    are a hundredth of a cent short."""
    return ((value + unit - 1) // unit) * unit


class RoundedIncrement(IncrementPolicy):
    """Widen `inner`'s step so that `base + step` lands on a multiple of `unit`.

    The auction always asks for the increment above the exact number it is about to add to
    — `minimum_increment(previous_ceiling)` when computing the new price, and
    `minimum_increment(price)` when computing `next_valid_bid()`. That is what makes this
    decorator possible from outside the class: the argument *is* the base, so rounding the
    sum is a pure function of the argument.

    The step is never smaller than `inner`'s, so this can only make the ladder stricter —
    it can never let through a bid the wrapped policy would have rejected.
    """

    def __init__(self, inner: IncrementPolicy, unit: Cents) -> None:
        if unit <= 0:
            raise AuctionError("rounding unit must be positive")
        self._inner = inner
        self._unit = unit

    def minimum_increment(self, base: Cents) -> Cents:
        step = self._inner.minimum_increment(base)
        return _round_up(base + step, self._unit) - base


class ReserveAwareIncrement(IncrementPolicy):
    """`coarse_step` below `reserve`, `inner` at or above it.

    Price discovery that matters all happens above the reserve; below it the auction is
    just climbing, and climbing should be cheap in bids. The switch is on the *base* the
    auction is adding to, so the first bid that lands at or above the reserve is also the
    first bid priced by the fine ladder.
    """

    def __init__(self, inner: IncrementPolicy, reserve: Cents, coarse_step: Cents) -> None:
        if reserve < 0 or coarse_step <= 0:
            raise AuctionError("reserve must be non-negative and the coarse step positive")
        self._inner = inner
        self._reserve = reserve
        self._coarse = coarse_step

    def minimum_increment(self, base: Cents) -> Cents:
        return self._coarse if base < self._reserve else self._inner.minimum_increment(base)


class CompositeIncrement(IncrementPolicy):
    """The strictest of several policies. `max`, not `sum`: each rule states a floor the
    raise must clear, and satisfying all of them means clearing the highest floor."""

    def __init__(self, *policies: IncrementPolicy) -> None:
        if not policies:
            raise AuctionError("a composite needs at least one policy")
        self._policies = policies

    def minimum_increment(self, base: Cents) -> Cents:
        return max(policy.minimum_increment(base) for policy in self._policies)

    @property
    def name(self) -> str:
        return "CompositeIncrement(" + ", ".join(p.name for p in self._policies) + ")"


# ---------------------------------------------------------------------------
# The reserve monitor
# ---------------------------------------------------------------------------


class ReserveWatch(AuctionObserver):
    """Fires once, when the price first reaches the reserve.

    Deliberately built on `BidAccepted.price` and nothing else. The seller learns that
    their floor has been cleared; they do not learn by how much the leader could have gone,
    because `BidAccepted` does not carry a maximum and this class does not ask the auction
    for one. A seller who knew the leader's ceiling could withdraw and relist — or worse,
    shill against it.
    """

    def __init__(self, reserve: Cents) -> None:
        self._reserve = reserve
        self.met_at: float | None = None
        self.met_price: Cents | None = None
        self.bids_seen = 0

    def notify(self, event: AuctionEvent) -> None:
        if not isinstance(event, BidAccepted):
            return
        self.bids_seen += 1
        if self.met_at is None and event.price >= self._reserve:
            self.met_at = event.at
            self.met_price = event.price


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    # --- 1. the README's hard case, on a rounded ladder ---------------------
    baseline_clock = FakeClock()
    baseline = Auction("plain", "Leica M3", "seller-1", 1_000, 100.0,
                       increments=TieredIncrement(), clock=baseline_clock)
    baseline.open()
    baseline.place_bid("alice", 10_000)
    baseline.place_bid("bob", 4_000)
    assert baseline.leader_id == "alice" and baseline.price == 4_100, baseline.price

    clock = FakeClock()
    rounded = Auction("rounded", "Leica M3", "seller-1", 1_000, 100.0,
                      increments=RoundedIncrement(TieredIncrement(), unit=500), clock=clock)
    audit = rounded.subscribe(AuditTrail())
    assert isinstance(audit, AuditTrail)
    rounded.open()

    first = rounded.place_bid("alice", 10_000)
    assert first.leading and rounded.price == 1_000, rounded.price
    second = rounded.place_bid("bob", 4_000)
    assert not second.leading and rounded.leader_id == "alice", rounded.leader_id
    assert rounded.price == 4_500, rounded.price
    print(f"alice's hidden {money(10_000)} against bob's {money(4_000)}: "
          f"plain ladder {money(baseline.price)}, rounded ladder {money(rounded.price)} "
          f"— same winner, a price a buyer can read")

    assert rounded.next_valid_bid() == 5_000, rounded.next_valid_bid()
    assert rounded.next_valid_bid() % 500 == 0

    third = rounded.place_bid("carol", 12_000)
    assert third.leading and rounded.leader_id == "carol"
    assert rounded.price == 10_500, rounded.price  # alice's 100.00 ceiling rounded up
    assert rounded.price % 500 == 0
    print(f"carol takes the lead at {money(rounded.price)} — one rounded rung above alice's "
          f"ceiling, and alice's ceiling is still not printed anywhere")

    # --- 2. rounding the ladder cannot round somebody's hand-typed ceiling --
    clamp_clock = FakeClock()
    clamp = Auction("clamp", "probe", "s", 1_000, 100.0,
                    increments=RoundedIncrement(FixedIncrement(500), unit=500),
                    clock=clamp_clock)
    clamp.open()
    clamp.place_bid("a", 4_237)
    assert clamp.next_valid_bid() == 1_500, clamp.next_valid_bid()
    clamp.place_bid("b", 4_300)
    # The rounded rung above a's ceiling is $50.00, but b only authorised $43.00.
    assert clamp.leader_id == "b" and clamp.price == 4_300, clamp.price
    assert clamp.price % 500 != 0
    print(f"but when the next rung ({money(5_000)}) is above b's own ceiling the price clamps "
          f"to {money(clamp.price)}: rounding is a property of the ladder, never a licence to "
          f"charge past a ceiling")

    # --- 3. every rung the rounded ladder can produce is round --------------
    ladder = RoundedIncrement(TieredIncrement(), unit=500)
    for base in range(0, 200_000, 137):
        step = ladder.minimum_increment(base)
        assert step >= TieredIncrement().minimum_increment(base), base
        assert (base + step) % 500 == 0, (base, step)
    print("checked 1460 rungs: each is at least as strict as the tiered ladder and each "
          "lands on a $5.00 boundary")

    # --- 4. reserve-aware increments: the climb is cheap, the fight is fine -
    reserve = 50_000
    policy = ReserveAwareIncrement(TieredIncrement(), reserve=reserve, coarse_step=5_000)
    assert policy.minimum_increment(1_000) == 5_000, policy.minimum_increment(1_000)
    assert policy.minimum_increment(49_999) == 5_000
    assert policy.minimum_increment(51_000) == 1_000, policy.minimum_increment(51_000)
    assert TieredIncrement().minimum_increment(1_000) == 50, "the fine ladder moves in 50c steps"

    walk_clock = FakeClock()
    walk = Auction("walk", "Ming vase", "seller-2", 1_000, 100.0, reserve_price=reserve,
                   increments=policy, clock=walk_clock)
    watch = walk.subscribe(ReserveWatch(reserve))
    assert isinstance(watch, ReserveWatch)
    walk.open()
    walk.place_bid("hugo", 60_000)
    assert walk.price == 1_000 and watch.met_at is None

    nuisance_bids = 0
    while walk.next_valid_bid() <= 45_000:
        walk.place_bid("nuisance", walk.next_valid_bid())
        nuisance_bids += 1
        assert nuisance_bids < 50, "a coarse ladder must reach the reserve in a handful of bids"
    assert nuisance_bids == 4, nuisance_bids
    assert walk.price == 41_000, walk.price
    assert watch.met_at is None, "the reserve is not met yet and the seller has not been told"
    print(f"{nuisance_bids} nuisance bids moved the price from {money(1_000)} to "
          f"{money(walk.price)}; the $1.00 ladder would have needed hundreds")

    walk_clock.advance(10.0)
    walk.place_bid("nuisance", walk.next_valid_bid())
    assert walk.price == 51_000, walk.price
    assert walk.leader_id == "hugo", "the nuisance never outbids the real ceiling"
    assert watch.met_at == 10.0 and watch.met_price == 51_000, (watch.met_at, watch.met_price)
    print(f"reserve cleared at t={watch.met_at:.0f} at {money(watch.met_price)} — the seller is "
          f"told the price and nothing else")

    leaked = {f for f in BidAccepted.__dataclass_fields__ if "max" in f or "ceiling" in f}
    assert leaked == set(), leaked
    assert watch.bids_seen == 6, watch.bids_seen

    walk_clock.advance(100.0)
    outcome = walk.close()
    assert outcome.sold and outcome.winner_id == "hugo" and outcome.price == 51_000, outcome
    assert outcome.price < 60_000, "the winner never spends their whole ceiling"
    print(f"closed: {outcome.reason} to {outcome.winner_id} at {money(outcome.price)} "
          f"against a ceiling of {money(60_000)}")

    # --- 5. the strictest rule wins ----------------------------------------
    composite = CompositeIncrement(FixedIncrement(500), PercentageIncrement(10.0, floor=100))
    assert composite.minimum_increment(1_000) == 500, composite.minimum_increment(1_000)
    assert composite.minimum_increment(100_000) == 10_000, composite.minimum_increment(100_000)
    assert composite.minimum_increment(5_000) == 500, composite.minimum_increment(5_000)
    for base in (0, 1, 999, 5_000, 123_456):
        got = composite.minimum_increment(base)
        assert got == max(FixedIncrement(500).minimum_increment(base),
                          PercentageIncrement(10.0, floor=100).minimum_increment(base)), base
    print(f"{composite.name}: {money(500)} at {money(1_000)}, "
          f"{money(10_000)} at {money(100_000)} — one class, both rules")

    # --- 6. every decorator composes with every other -----------------------
    stacked = RoundedIncrement(
        ReserveAwareIncrement(
            CompositeIncrement(TieredIncrement(), PercentageIncrement(5.0, floor=100)),
            reserve=20_000, coarse_step=2_500),
        unit=1_000)
    stack_clock = FakeClock()
    stack = Auction("stack", "Stacked lot", "s", 1_000, 100.0, reserve_price=20_000,
                    increments=stacked, clock=stack_clock)
    stack.open()
    stack.place_bid("p", 90_000)
    prices = []
    for amount in (5_000, 15_000, 35_000, 60_000):
        stack.place_bid("q", amount)
        prices.append(stack.price)
    assert prices == sorted(prices), prices
    assert all(p % 1_000 == 0 for p in prices), prices
    assert stack.leader_id == "p" and stack.price <= 90_000, (stack.leader_id, stack.price)
    print(f"three decorators deep, prices stay monotone and round: "
          f"{[money(p) for p in prices]}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
