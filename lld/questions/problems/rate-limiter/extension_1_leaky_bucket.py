"""Extension 1 (SDE-1) — Leaky bucket by virtual scheduling (GCRA).

A fifth algorithm behind the existing `RateLimitStrategy` interface. Where the token bucket
tolerates a burst the size of its capacity, a leaky bucket enforces a *smooth output rate*: one
request per emission interval, with a burst tolerance you dial up from 1 rather than get for
free. That is the algorithm you want in front of a fragile downstream that cannot take a hundred
requests in the same millisecond however quiet the previous minute was.

Implemented as GCRA — a generic cell rate algorithm keeps one float, the theoretical arrival
time of the next conforming request, instead of a queue of drips. Constant memory, no timer, and
the same lazy arithmetic style as the token bucket's refill.

Client contract delta: none. `RateLimiter`, `TieredRateLimiter`, `Decision.headers()`, per-key
isolation and `evict_idle` all work unchanged, because the algorithm was always a constructor
argument. If adding a fifth algorithm had required touching `RateLimiter`, the Strategy seam
would not have been real.

    python3 problems/rate-limiter/extension_1_leaky_bucket.py
"""
from __future__ import annotations

import math

from solution import (
    Decision,
    FakeClock,
    InvalidLimitError,
    RateLimiter,
    RateLimitStrategy,
    SlidingWindowLogStrategy,
    TieredRateLimiter,
    TokenBucketStrategy,
)


class LeakyBucketStrategy(RateLimitStrategy):
    """Constant-rate leak, `burst` requests of slack. GCRA formulation, one float of state.

    `_tat` is the theoretical arrival time: the instant at which the bucket would next be empty
    if every admitted request had arrived exactly on schedule. A request conforms when it is no
    more than the tolerance ahead of that schedule. Setting `burst=1` gives a tolerance of one
    emission interval and therefore perfectly spaced admissions, which is the whole reason to
    prefer this over a token bucket.
    """

    __slots__ = ("_interval", "_burst", "_tolerance", "_tat")

    def __init__(self, rate_per_second: float, burst: int = 1, start: float = 0.0) -> None:
        if rate_per_second <= 0:
            raise InvalidLimitError("rate must be positive")
        if burst < 1:
            raise InvalidLimitError("burst must be at least 1; a bucket admitting nothing is a wall")
        self._interval = 1.0 / rate_per_second
        self._burst = burst
        # Tolerance is measured in seconds of permitted earliness, not in tokens.
        self._tolerance = burst * self._interval
        self._tat = start

    def try_acquire(self, now: float, cost: int = 1) -> Decision:
        spacing = self._interval * cost
        # max() is the same backwards-clock guard the token bucket needs: a clock that steps back
        # must never let a request conform earlier than the schedule already promised.
        tat = max(self._tat, now)
        allow_at = tat + spacing - self._tolerance
        if allow_at > now:
            return Decision(False, 0.0, retry_after=allow_at - now, limit=self._burst)
        self._tat = tat + spacing
        return Decision(True, self._remaining(now), limit=self._burst)

    def _remaining(self, now: float) -> float:
        """How many further requests would conform at this instant."""
        return max(0.0, (now + self._tolerance - max(self._tat, now)) / self._interval)

    def snapshot(self, now: float) -> float:
        return max(0.0, min(float(self._burst), (max(self._tat, now) - now) / self._interval))

    @property
    def limit(self) -> int:
        return self._burst


def main() -> None:
    # --- 1. strict spacing: burst=1 means one request per interval, ever ---------
    clock = FakeClock()
    smooth = RateLimiter(lambda: LeakyBucketStrategy(rate_per_second=2.0, burst=1), clock)
    first = smooth.try_acquire("payments")
    second = smooth.try_acquire("payments")
    assert first.allowed and not second.allowed, (first, second)
    assert math.isclose(second.retry_after, 0.5), second.retry_after
    assert second.headers()["Retry-After"] == "0.500", second.headers()
    print(f"leaky bucket 2/s: 1st allowed, 2nd denied with retry_after {second.retry_after:.3f}s")

    clock.advance(0.5)
    assert smooth.try_acquire("payments").allowed, "exactly one interval later it conforms"
    assert not smooth.try_acquire("payments").allowed
    clock.advance(0.4999)
    assert not smooth.try_acquire("payments").allowed, "a hair early is still non-conforming"
    clock.advance(0.0011)
    assert smooth.try_acquire("payments").allowed
    print("spacing holds to the millisecond: 0.4999s is refused, 0.5010s is admitted")

    # --- 2. the defining difference from a token bucket --------------------------
    # Both are configured for 2 requests per second. Both sit idle for a minute. Only one of
    # them then lets a minute of unused budget out of the door at once.
    idle = FakeClock()
    bursty = RateLimiter(lambda: TokenBucketStrategy(capacity=5, refill_per_second=2.0), idle)
    paced = RateLimiter(lambda: LeakyBucketStrategy(rate_per_second=2.0, burst=1), idle)
    idle.advance(60.0)
    token_admits = sum(1 for _ in range(10) if bursty.try_acquire("k").allowed)
    leaky_admits = sum(1 for _ in range(10) if paced.try_acquire("k").allowed)
    assert token_admits == 5, token_admits
    assert leaky_admits == 1, leaky_admits
    print(f"after 60s idle, 10 requests at once: token bucket admitted {token_admits} "
          f"(its whole capacity), leaky bucket admitted {leaky_admits}")

    # --- 3. burst is a dial, not an accident ------------------------------------
    dial = FakeClock()
    tolerant = RateLimiter(lambda: LeakyBucketStrategy(rate_per_second=2.0, burst=3), dial)
    admitted = sum(1 for _ in range(10) if tolerant.try_acquire("k").allowed)
    assert admitted == 3, admitted
    dial.advance(1.0)  # one second buys exactly two more emissions at 2/s
    assert sum(1 for _ in range(10) if tolerant.try_acquire("k").allowed) == 2
    print(f"burst=3: {admitted} admitted instantly, then exactly 2 more after 1.0s at 2/s")

    # --- 4. cost > 1 consumes several emission intervals ------------------------
    weighted = LeakyBucketStrategy(rate_per_second=4.0, burst=8)
    heavy = weighted.try_acquire(0.0, cost=8)
    assert heavy.allowed and math.isclose(heavy.remaining, 0.0), heavy
    blocked = weighted.try_acquire(0.0, cost=1)
    assert not blocked.allowed and math.isclose(blocked.retry_after, 0.25), blocked
    assert math.isclose(weighted.snapshot(0.0), 8.0), weighted.snapshot(0.0)
    print(f"cost=8 against burst=8 drains it exactly; the next unit waits "
          f"{blocked.retry_after:.2f}s")

    # --- 5. it drops into every piece of machinery built around the interface ----
    tier_clock = FakeClock()
    tiered = TieredRateLimiter({
        "smooth-per-second": RateLimiter(
            lambda: LeakyBucketStrategy(rate_per_second=5.0, burst=1), tier_clock),
        "per-minute": RateLimiter(
            lambda: SlidingWindowLogStrategy(limit=100, window_seconds=60.0), tier_clock),
    })
    assert tiered.try_acquire("gita")[0] is None, "the first request clears both tiers"
    denied_tier, decision = tiered.try_acquire("gita")
    assert denied_tier == "smooth-per-second", denied_tier
    assert math.isclose(decision.retry_after, 0.2), decision.retry_after
    print(f"tiered composition: {denied_tier!r} bound first, retry_after "
          f"{decision.retry_after:.1f}s")

    isolation = FakeClock()
    shared = RateLimiter(lambda: LeakyBucketStrategy(rate_per_second=1.0, burst=1), isolation)
    assert shared.try_acquire("alice").allowed and not shared.try_acquire("alice").allowed
    assert shared.try_acquire("bob").allowed, "keys are still independent"
    assert shared.tracked_keys == 2 and shared.usage("alice") == 1.0
    isolation.advance(3600.0)
    assert shared.evict_idle(idle_for=600.0) == 2 and shared.tracked_keys == 0
    print("registry unchanged: 2 keys isolated, both swept by evict_idle")

    # --- 6. misconfiguration is refused, same as the other four ------------------
    for bad in ({"rate_per_second": 0.0}, {"rate_per_second": 1.0, "burst": 0}):
        try:
            LeakyBucketStrategy(**bad)  # type: ignore[arg-type]
            raise AssertionError(f"{bad} should have been rejected")
        except InvalidLimitError as exc:
            print(f"config validated: {bad} -> {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
