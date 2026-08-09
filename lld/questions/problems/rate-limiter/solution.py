"""Rate Limiter — four algorithms behind one strategy interface, keyed per client.

Central abstraction: `RateLimitStrategy.try_acquire(now, cost) -> Decision`. Token bucket,
sliding window log, sliding window counter and fixed window all implement it, so the registry,
the clock and the locking are written once and the algorithm is a constructor argument.

Patterns: Strategy (the four algorithms), Factory (StrategyFactory per limiter), Flyweight-ish
per-key registry with lazy creation, injected clock so every assertion is deterministic.
"""

from __future__ import annotations

import math
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Callable, Protocol

# ---------------------------------------------------------------------------
# Errors and value objects
# ---------------------------------------------------------------------------


class RateLimitError(Exception):
    """Base class for rate limiter failures."""


class RateLimitExceeded(RateLimitError):
    """Raised by the enforcing wrapper when a request is denied."""

    def __init__(self, key: str, retry_after: float) -> None:
        super().__init__(f"rate limit exceeded for {key!r}; retry in {retry_after:.3f}s")
        self.key = key
        self.retry_after = retry_after


class InvalidLimitError(RateLimitError):
    """Raised when a limit is configured with nonsensical parameters."""


@dataclass(frozen=True, slots=True)
class Decision:
    """What the limiter decided, and everything the caller needs to build a 429 response."""

    allowed: bool
    remaining: float
    retry_after: float = 0.0
    limit: int = 0

    def headers(self) -> dict[str, str]:
        """The standard trio. Returning these is why `remaining` is on the decision at all."""
        out = {"X-RateLimit-Limit": str(self.limit), "X-RateLimit-Remaining": str(int(self.remaining))}
        if not self.allowed:
            out["Retry-After"] = f"{self.retry_after:.3f}"
        return out


ALLOWED_ZERO = Decision(True, 0.0)


# ---------------------------------------------------------------------------
# The strategy interface
# ---------------------------------------------------------------------------


class RateLimitStrategy(ABC):
    """One algorithm, one key. Never thread-safe on its own — the bucket owns the lock.

    `now` is passed in rather than read inside, so every implementation is a pure function of
    (state, now, cost). That is what makes these testable without sleeping.
    """

    @abstractmethod
    def try_acquire(self, now: float, cost: int = 1) -> Decision: ...

    @abstractmethod
    def snapshot(self, now: float) -> float:
        """Current usage against the limit, for observability."""

    @property
    @abstractmethod
    def limit(self) -> int: ...

    @property
    def name(self) -> str:
        return type(self).__name__


# ---------------------------------------------------------------------------
# 1. Token bucket — allows bursts up to capacity, then smooths to the refill rate
# ---------------------------------------------------------------------------


class TokenBucketStrategy(RateLimitStrategy):
    """Capacity tokens, refilled at `rate` per second. Lazy refill: no background timer.

    The defining property is burst tolerance. A client idle for a minute can spend the whole
    bucket at once, which is usually what you want for user-facing APIs and exactly what you do
    not want in front of a fragile downstream.
    """

    __slots__ = ("_capacity", "_rate", "_tokens", "_updated_at")

    def __init__(self, capacity: int, refill_per_second: float, start: float = 0.0) -> None:
        if capacity <= 0 or refill_per_second <= 0:
            raise InvalidLimitError("capacity and refill rate must both be positive")
        self._capacity = capacity
        self._rate = refill_per_second
        self._tokens = float(capacity)
        self._updated_at = start

    def _refill(self, now: float) -> None:
        # max() guards a clock that moved backwards: never mint tokens from negative elapsed time.
        elapsed = max(0.0, now - self._updated_at)
        self._tokens = min(float(self._capacity), self._tokens + elapsed * self._rate)
        self._updated_at = max(self._updated_at, now)

    def try_acquire(self, now: float, cost: int = 1) -> Decision:
        self._refill(now)
        if self._tokens >= cost:
            self._tokens -= cost
            return Decision(True, self._tokens, limit=self._capacity)
        deficit = cost - self._tokens
        return Decision(False, self._tokens, retry_after=deficit / self._rate, limit=self._capacity)

    def snapshot(self, now: float) -> float:
        self._refill(now)
        return self._capacity - self._tokens

    @property
    def limit(self) -> int:
        return self._capacity


# ---------------------------------------------------------------------------
# 2. Sliding window log — exact, expensive, the reference implementation
# ---------------------------------------------------------------------------


class SlidingWindowLogStrategy(RateLimitStrategy):
    """Keeps a timestamp per admitted request and evicts anything older than the window.

    Exactly correct at every instant, with no boundary artefacts at all. The price is memory
    proportional to the limit, per key — which is why it is the algorithm you reason with and
    rarely the one you deploy at scale.
    """

    __slots__ = ("_limit", "_window", "_hits")

    def __init__(self, limit: int, window_seconds: float) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise InvalidLimitError("limit and window must both be positive")
        self._limit = limit
        self._window = window_seconds
        self._hits: deque[float] = deque()

    def _evict(self, now: float) -> None:
        cutoff = now - self._window
        while self._hits and self._hits[0] <= cutoff:
            self._hits.popleft()

    def try_acquire(self, now: float, cost: int = 1) -> Decision:
        self._evict(now)
        if len(self._hits) + cost <= self._limit:
            for _ in range(cost):
                self._hits.append(now)
            return Decision(True, self._limit - len(self._hits), limit=self._limit)
        # The oldest hit is what has to age out before there is room.
        oldest = self._hits[0]
        return Decision(False, 0.0, retry_after=max(0.0, oldest + self._window - now), limit=self._limit)

    def snapshot(self, now: float) -> float:
        self._evict(now)
        return float(len(self._hits))

    @property
    def limit(self) -> int:
        return self._limit


# ---------------------------------------------------------------------------
# 3. Sliding window counter — two counters approximating the log
# ---------------------------------------------------------------------------


class SlidingWindowCounterStrategy(RateLimitStrategy):
    """Weights the previous fixed window by how much of it still overlaps the sliding window.

    Constant memory (two integers) and no boundary doubling, at the cost of assuming the previous
    window's traffic was uniformly distributed. That assumption is wrong for bursts, so this can
    admit slightly more or slightly less than the true count — the standard production trade.
    """

    __slots__ = ("_limit", "_window", "_current_start", "_current", "_previous")

    def __init__(self, limit: int, window_seconds: float, start: float = 0.0) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise InvalidLimitError("limit and window must both be positive")
        self._limit = limit
        self._window = window_seconds
        self._current_start = start
        self._current = 0
        self._previous = 0

    def _roll(self, now: float) -> None:
        elapsed = now - self._current_start
        if elapsed < self._window:
            return
        if elapsed < 2 * self._window:
            self._previous, self._current = self._current, 0
            self._current_start += self._window
        else:  # idle for more than two windows: everything before is irrelevant
            self._previous, self._current = 0, 0
            self._current_start = now - (now - self._current_start) % self._window

    def _estimate(self, now: float) -> float:
        overlap = 1.0 - (now - self._current_start) / self._window
        return self._previous * max(0.0, overlap) + self._current

    def try_acquire(self, now: float, cost: int = 1) -> Decision:
        self._roll(now)
        estimate = self._estimate(now)
        if estimate + cost <= self._limit:
            self._current += cost
            return Decision(True, self._limit - (estimate + cost), limit=self._limit)
        # Time until enough of the previous window has aged out to make room.
        retry = self._window - (now - self._current_start)
        return Decision(False, max(0.0, self._limit - estimate), retry_after=max(0.0, retry), limit=self._limit)

    def snapshot(self, now: float) -> float:
        self._roll(now)
        return self._estimate(now)

    @property
    def limit(self) -> int:
        return self._limit


# ---------------------------------------------------------------------------
# 4. Fixed window — simplest, and wrong at the boundary
# ---------------------------------------------------------------------------


class FixedWindowStrategy(RateLimitStrategy):
    """One counter per aligned window. Kept as the fourth implementation precisely because its
    failure mode is instructive: 2x the limit can pass across a window boundary."""

    __slots__ = ("_limit", "_window", "_window_index", "_count")

    def __init__(self, limit: int, window_seconds: float) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise InvalidLimitError("limit and window must both be positive")
        self._limit = limit
        self._window = window_seconds
        self._window_index = -1
        self._count = 0

    def _align(self, now: float) -> int:
        return math.floor(now / self._window)

    def try_acquire(self, now: float, cost: int = 1) -> Decision:
        index = self._align(now)
        if index != self._window_index:
            self._window_index, self._count = index, 0
        if self._count + cost <= self._limit:
            self._count += cost
            return Decision(True, self._limit - self._count, limit=self._limit)
        reset_at = (index + 1) * self._window
        return Decision(False, 0.0, retry_after=max(0.0, reset_at - now), limit=self._limit)

    def snapshot(self, now: float) -> float:
        if self._align(now) != self._window_index:
            return 0.0
        return float(self._count)

    @property
    def limit(self) -> int:
        return self._limit


# ---------------------------------------------------------------------------
# Per-key registry
# ---------------------------------------------------------------------------


class StrategyFactory(Protocol):
    """Builds a fresh strategy for a key that has not been seen before."""

    def __call__(self) -> RateLimitStrategy: ...


class _Bucket:
    """One key's strategy plus its lock and last-touch time, for eviction."""

    __slots__ = ("strategy", "lock", "last_seen")

    def __init__(self, strategy: RateLimitStrategy, now: float) -> None:
        self.strategy = strategy
        self.lock = threading.Lock()
        self.last_seen = now


class RateLimiter:
    """Per-key registry over one strategy family.

    Thread safety is two-tier and deliberately so. A registry lock guards only the key -> bucket
    dictionary and is held for the microseconds it takes to look up or create an entry. The
    per-key lock guards the strategy's mutable state during `try_acquire`. Requests for different
    keys therefore never block each other, which matters because a rate limiter sits in front of
    everything and a global lock would make it the bottleneck it exists to prevent.
    """

    def __init__(self, factory: StrategyFactory, clock: Callable[[], float] = time.monotonic) -> None:
        self._factory = factory
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._registry_lock = threading.Lock()

    def _bucket_for(self, key: str, now: float) -> _Bucket:
        with self._registry_lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = self._buckets[key] = _Bucket(self._factory(), now)
            bucket.last_seen = now
            return bucket

    def try_acquire(self, key: str, cost: int = 1) -> Decision:
        """Non-throwing form: returns a Decision so the caller can shape its own response."""
        now = self._clock()
        bucket = self._bucket_for(key, now)
        with bucket.lock:
            return bucket.strategy.try_acquire(now, cost)

    def acquire(self, key: str, cost: int = 1) -> Decision:
        """Enforcing form: raises so a decorator or middleware can just let it propagate."""
        decision = self.try_acquire(key, cost)
        if not decision.allowed:
            raise RateLimitExceeded(key, decision.retry_after)
        return decision

    def usage(self, key: str) -> float:
        now = self._clock()
        bucket = self._bucket_for(key, now)
        with bucket.lock:
            return bucket.strategy.snapshot(now)

    def evict_idle(self, idle_for: float) -> int:
        """Unbounded key growth is the memory leak in every rate limiter. Sweep cold keys."""
        now = self._clock()
        with self._registry_lock:
            stale = [k for k, b in self._buckets.items() if now - b.last_seen >= idle_for]
            for key in stale:
                del self._buckets[key]
            return len(stale)

    @property
    def tracked_keys(self) -> int:
        with self._registry_lock:
            return len(self._buckets)


class TieredRateLimiter:
    """Composes several limiters so one request must clear every tier.

    Real APIs limit per second *and* per hour, and often per user *and* per IP. Composition beats
    a strategy that knows about multiple windows, because each tier keeps its own algorithm.
    """

    def __init__(self, tiers: dict[str, RateLimiter]) -> None:
        self._tiers = dict(tiers)

    def try_acquire(self, key: str, cost: int = 1) -> tuple[str | None, Decision]:
        """Returns the first tier that denied, or (None, decision) if every tier allowed.

        Note the deliberate asymmetry: a denial at tier two has already consumed budget at tier
        one. Exact multi-tier accounting needs a two-phase check-then-commit, which is a real
        cost and rarely worth paying.
        """
        last = ALLOWED_ZERO
        for name, limiter in self._tiers.items():
            decision = limiter.try_acquire(key, cost)
            if not decision.allowed:
                return name, decision
            last = decision
        return None, last


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """The whole reason `now` is a parameter: exact time control, zero sleeping."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    clock = FakeClock()

    # --- 1. token bucket: burst then smooth --------------------------------
    limiter = RateLimiter(lambda: TokenBucketStrategy(capacity=5, refill_per_second=1.0), clock)
    allowed = sum(1 for _ in range(8) if limiter.try_acquire("alice").allowed)
    assert allowed == 5, allowed
    denied = limiter.try_acquire("alice")
    assert not denied.allowed and math.isclose(denied.retry_after, 1.0), denied
    print(f"token bucket: 8 requests, {allowed} allowed (burst = capacity), retry_after "
          f"{denied.retry_after:.2f}s")
    print(f"  429 headers: {denied.headers()}")

    clock.advance(3.0)
    refilled = sum(1 for _ in range(4) if limiter.try_acquire("alice").allowed)
    assert refilled == 3, f"3s at 1 token/s should buy exactly 3, got {refilled}"
    print(f"after 3s idle, {refilled} more allowed (lazy refill, no background timer)")

    # --- 2. keys are isolated ---------------------------------------------
    assert limiter.try_acquire("bob").allowed, "bob has his own bucket"
    assert limiter.tracked_keys == 2, limiter.tracked_keys
    print(f"per-key registry: {limiter.tracked_keys} keys, alice throttled while bob is not")

    # --- 3. sliding window log: exact, no boundary artefact ----------------
    clock2 = FakeClock()
    log = RateLimiter(lambda: SlidingWindowLogStrategy(limit=3, window_seconds=10.0), clock2)
    for _ in range(3):
        assert log.try_acquire("carol").allowed
    blocked = log.try_acquire("carol")
    assert not blocked.allowed and math.isclose(blocked.retry_after, 10.0), blocked
    print(f"sliding log: 3/3 used at t=0, 4th denied, retry_after {blocked.retry_after:.1f}s")

    clock2.advance(10.001)  # the three original hits have now aged out
    assert log.try_acquire("carol").allowed, "window slid, room again"
    assert log.usage("carol") == 1.0, log.usage("carol")
    print(f"at t=10.001 the window slid: usage back to {log.usage('carol'):.0f}/3")

    # --- 4. fixed window boundary burst, and the counter that fixes it -----
    clock3 = FakeClock()
    fixed = RateLimiter(lambda: FixedWindowStrategy(limit=5, window_seconds=10.0), clock3)
    clock3.advance(9.0)
    first = sum(1 for _ in range(5) if fixed.try_acquire("dan").allowed)
    clock3.advance(1.0)  # crosses into the next aligned window
    second = sum(1 for _ in range(5) if fixed.try_acquire("dan").allowed)
    assert first + second == 10, (first, second)
    print(f"fixed window flaw: {first + second} requests in a 2s span against a limit of 5/10s")

    clock4 = FakeClock()
    counter = RateLimiter(lambda: SlidingWindowCounterStrategy(limit=5, window_seconds=10.0), clock4)
    clock4.advance(9.0)
    first_c = sum(1 for _ in range(5) if counter.try_acquire("dan").allowed)
    clock4.advance(1.0)
    second_c = sum(1 for _ in range(5) if counter.try_acquire("dan").allowed)
    assert first_c + second_c < 10, (first_c, second_c)
    print(f"sliding counter closes it: {first_c + second_c} allowed over the same boundary")

    # --- 5. one interface, four algorithms, identical driver ---------------
    clock5 = FakeClock()
    families: list[RateLimitStrategy] = [
        TokenBucketStrategy(capacity=4, refill_per_second=0.5),
        SlidingWindowLogStrategy(limit=4, window_seconds=8.0),
        SlidingWindowCounterStrategy(limit=4, window_seconds=8.0),
        FixedWindowStrategy(limit=4, window_seconds=8.0),
    ]
    for strategy in families:
        rl = RateLimiter(lambda s=strategy: s, clock5)
        taken = sum(1 for _ in range(6) if rl.try_acquire("eve").allowed)
        assert taken == 4, (strategy.name, taken)
        print(f"  {strategy.name:<32} admitted {taken}/6 against a limit of {strategy.limit}")

    # --- 6. cost > 1: a heavy endpoint spends more of the budget -----------
    clock6 = FakeClock()
    weighted = RateLimiter(lambda: TokenBucketStrategy(capacity=10, refill_per_second=1.0), clock6)
    assert weighted.try_acquire("frank", cost=7).allowed
    heavy = weighted.try_acquire("frank", cost=7)
    assert not heavy.allowed and math.isclose(heavy.retry_after, 4.0), heavy
    print(f"weighted cost: 7 units allowed, second 7 denied with retry_after {heavy.retry_after:.1f}s")

    # --- 7. enforcing form raises -----------------------------------------
    try:
        weighted.acquire("frank", cost=7)
        raise AssertionError("acquire should have raised")
    except RateLimitExceeded as exc:
        print(f"enforcing form raised: {exc}")

    # --- 8. tiered limits: per-second and per-minute together --------------
    clock7 = FakeClock()
    tiered = TieredRateLimiter({
        "per-second": RateLimiter(lambda: TokenBucketStrategy(capacity=3, refill_per_second=3.0), clock7),
        "per-minute": RateLimiter(lambda: SlidingWindowLogStrategy(limit=5, window_seconds=60.0), clock7),
    })
    outcomes: list[tuple[str | None, Decision]] = []
    for _ in range(4):
        clock7.advance(1.0)
        outcomes.append(tiered.try_acquire("gita"))
    assert all(tier is None for tier, _ in outcomes), "one request per second clears both tiers"
    assert tiered.try_acquire("gita")[0] is None, "the fifth request still fits the minute budget"
    tier, decision = tiered.try_acquire("gita")  # sixth: per-second is fine, per-minute is not
    assert tier == "per-minute", f"the minute tier should bind first, got {tier}"
    print(f"tiered: per-second passed but {tier!r} denied, retry_after {decision.retry_after:.1f}s")

    # --- 9. edge case: clock moving backwards must not mint tokens ---------
    clock8 = FakeClock(start=100.0)
    guarded = RateLimiter(lambda: TokenBucketStrategy(capacity=2, refill_per_second=1.0, start=100.0), clock8)
    assert guarded.try_acquire("h").allowed and guarded.try_acquire("h").allowed
    clock8.now = 90.0  # NTP step backwards
    assert not guarded.try_acquire("h").allowed, "backwards clock must not refill the bucket"
    print("clock skew: a 10s backwards jump minted no tokens")

    # --- 10. edge case: invalid configuration -----------------------------
    try:
        TokenBucketStrategy(capacity=0, refill_per_second=1.0)
        raise AssertionError("zero capacity should be rejected")
    except InvalidLimitError as exc:
        print(f"config validated: {exc}")

    # --- 11. edge case: idle keys are swept so the registry cannot grow ----
    clock8.advance(3600.0)
    swept = guarded.evict_idle(idle_for=600.0)
    assert swept == 1 and guarded.tracked_keys == 0, (swept, guarded.tracked_keys)
    print(f"evicted {swept} idle key(s); registry now holds {guarded.tracked_keys}")

    # --- 12. the point of the locks: eight threads may not oversubscribe ---
    frozen = FakeClock()  # frozen, so no refill can mask a lost update
    contended = RateLimiter(lambda: TokenBucketStrategy(capacity=50, refill_per_second=1.0), frozen)
    grants: list[int] = []
    grant_lock = threading.Lock()

    def hammer() -> None:
        won = sum(1 for _ in range(30) if contended.try_acquire("shared").allowed)
        with grant_lock:
            grants.append(won)

    threads = [threading.Thread(target=hammer) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(grants) == 50, f"240 concurrent attempts must yield exactly 50 grants, got {sum(grants)}"
    print(f"8 threads x 30 attempts against a 50-token bucket -> exactly {sum(grants)} grants")

    print("all rate limiter invariants hold")


if __name__ == "__main__":
    demo()
