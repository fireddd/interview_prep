"""
Exercise — Day 25: Job Scheduler / Web Crawler (at-least-once + dedup)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a crawl frontier / work queue with DEDUP and AT-LEAST-
ONCE leasing via a visibility timeout. lease() hands out a unit and hides it;
ack() completes it; if a worker crashes (no ack), the lease expires and the unit
becomes visible again. A bounded frontier gives backpressure. Time is injected.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. How does a visibility timeout give at-least-once execution across crashes?
Q2. Why does dedup make repeated discovery (and at-least-once retries) safe?
Q3. What is politeness / crawl-delay and why do you need it?
Q4. What is backpressure and how does a bounded frontier provide it?
Q5. A crawl graph has cycles. What stops the crawler from looping forever?

--- ANSWERS ---
A1. lease() moves a unit to in-flight and hides it for a timeout. On ack() it's
    deleted. If the worker dies before ack, the timeout expires and the unit
    returns to the visible queue for another worker — so it runs at least once,
    never zero times.
A2. A unit is enqueued only if not already in the `seen` set. So the same URL
    discovered from many pages, or a unit re-delivered by the at-least-once
    mechanism, is processed once in the common case — idempotent.
A3. A per-domain rate limit (from robots.txt crawl-delay). Without it you hammer
    a single site, get blocked, and behave abusively; it paces requests per host.
A4. Backpressure caps how much work is buffered/in-flight so a producer can't
    overwhelm consumers. A bounded frontier rejects (or blocks) new enqueues when
    full, rather than growing memory unboundedly during a link explosion.
A5. The `seen` dedup set: once a URL is enqueued it's never enqueued again, so a
    cycle back to an already-seen page adds nothing and the frontier drains.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Set


class FakeClock:
    def __init__(self, start: float = 0.0):
        raise NotImplementedError

    def now(self) -> float:
        raise NotImplementedError

    def advance(self, s: float) -> None:
        raise NotImplementedError


@dataclass
class Lease:
    url: str
    receipt: int
    expiry: float


class CrawlFrontier:
    def __init__(self, clock: "FakeClock", visibility_timeout: float = 30.0,
                 max_frontier: int = 10_000):
        # TODO(you): ready deque, seen set, in-flight map, receipt counter.
        raise NotImplementedError

    def enqueue(self, url: str) -> bool:
        # TODO(you): dedup + backpressure; return True if enqueued.
        raise NotImplementedError

    def lease(self) -> Optional["Lease"]:
        # TODO(you): reclaim expired; pop a visible url; hide with timeout.
        raise NotImplementedError

    def ack(self, receipt: int) -> None:
        # TODO(you): remove from in-flight (completed).
        raise NotImplementedError

    def reclaim_expired(self) -> List[str]:
        # TODO(you): return timed-out leases to the visible queue.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


class _RefFrontier:
    def __init__(self, clock, visibility_timeout=30.0, max_frontier=10_000):
        self._clock = clock
        self._timeout = visibility_timeout
        self._max = max_frontier
        self._ready: Deque[str] = deque()
        self._seen: Set[str] = set()
        self._in_flight: Dict[int, Lease] = {}
        self._next = 0
        self.completed: List[str] = []

    def enqueue(self, url: str) -> bool:
        if url in self._seen:
            return False
        if len(self._ready) + len(self._in_flight) >= self._max:
            return False
        self._seen.add(url)
        self._ready.append(url)
        return True

    def reclaim_expired(self) -> List[str]:
        now = self._clock.now()
        expired = [r for r, l in self._in_flight.items() if l.expiry <= now]
        out = []
        for r in expired:
            lease = self._in_flight.pop(r)
            self._ready.append(lease.url)
            out.append(lease.url)
        return out

    def lease(self) -> Optional[Lease]:
        self.reclaim_expired()
        if not self._ready:
            return None
        url = self._ready.popleft()
        receipt = self._next
        self._next += 1
        lease = Lease(url, receipt, self._clock.now() + self._timeout)
        self._in_flight[receipt] = lease
        return lease

    def ack(self, receipt: int) -> None:
        lease = self._in_flight.pop(receipt, None)
        if lease is not None:
            self.completed.append(lease.url)

    def pending(self) -> int:
        return len(self._ready) + len(self._in_flight)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = _RefClock()
    f = _RefFrontier(clock, visibility_timeout=30.0)

    # dedup
    assert f.enqueue("u1") is True
    assert f.enqueue("u1") is False
    assert f.enqueue("u2") is True

    # at-least-once on crash
    l1 = f.lease()
    assert l1.url == "u1"
    assert f.lease().url == "u2"     # u2 next
    assert f.lease() is None         # both in-flight now
    clock.advance(31.0)              # both leases expire
    reclaimed = set()
    while True:
        lease = f.lease()
        if lease is None:
            break
        reclaimed.add(lease.url)
        f.ack(lease.receipt)
    assert reclaimed == {"u1", "u2"}
    assert set(f.completed) == {"u1", "u2"}

    # ack removes from flight: no re-delivery
    f2 = _RefFrontier(_RefClock(), visibility_timeout=10.0)
    f2.enqueue("x")
    lx = f2.lease()
    f2.ack(lx.receipt)
    f2._clock.advance(100.0)
    assert f2.reclaim_expired() == []
    assert f2.lease() is None

    # backpressure: bounded frontier rejects excess
    f3 = _RefFrontier(_RefClock(), max_frontier=3)
    accepted = sum(1 for i in range(10) if f3.enqueue(f"n{i}"))
    assert accepted == 3
    assert f3.pending() == 3


if __name__ == "__main__":
    tests()
    print("All tests passed.")
