"""
=============================================================================
Day 25 — Design a Distributed Job Scheduler / Web Crawler
=============================================================================

Probed at: Google (crawler), Amazon, Databricks, Uber, DE Shaw.

Two systems, one shared hard core. A distributed job scheduler and a web crawler
both hand out UNITS OF WORK to a pool of workers and must guarantee: every unit
runs (AT-LEAST-ONCE), no unit is done twice needlessly (DEDUP), and the system
paces itself so it doesn't overwhelm workers or targets (POLITENESS /
BACKPRESSURE). We use a crawler frontier as the concrete model.

We walk the 7-step frame, then build the HARD PART: a crawl FRONTIER with URL
dedup, a visibility-timeout lease (at-least-once execution with re-delivery on
worker crash), per-domain politeness (rate limiting), and bounded backpressure.
Deterministic — time injected, no real network.

=============================================================================
THE 7-STEP FRAME  (framed as a web crawler)
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - Seed a set of URLs; fetch each, extract links, enqueue NEW links (BFS).
   - Each URL fetched AT LEAST ONCE; never crawl the same URL repeatedly (dedup).
   - POLITENESS: cap requests per domain (respect robots.txt / crawl-delay).
   - Survive worker crashes: an in-flight URL a dead worker didn't finish must be
     retried by another worker.
   - (Scheduler variant: run jobs on a schedule/priority instead of link BFS.)

2) NON-FUNCTIONAL REQUIREMENTS
   - Scalable to billions of URLs across a worker fleet.
   - At-least-once execution + idempotent processing (dedup) => effectively-once.
   - Fault-tolerant: no work lost if a worker dies mid-task.
   - Fair / polite: don't hammer one domain; don't starve others; backpressure
     when the frontier grows faster than workers drain it.

3) CAPACITY ESTIMATION
   - Crawl 10B pages/month => ~3900 pages/sec. Fleet of ~1000 workers => ~4
     pages/sec/worker. Frontier can hold billions of URLs => a partitioned
     queue + a big dedup set (a Bloom filter fronting a KV store).
   - Dedup set: 10B URLs; a Bloom filter (~10 bits/URL => ~12 GB) answers "seen?"
     cheaply with a tunable false-positive rate; back it with a KV store for
     certainty.

4) API (internal work queue)
   - enqueue(url)                 # add to frontier if not seen (dedup)
   - lease() -> (url, receipt)    # claim a URL with a visibility timeout
   - ack(receipt)                 # mark done; remove from in-flight
   - (timeout) -> url re-becomes visible for another worker (at-least-once)

5) DATA MODEL
   - frontier: a priority/FIFO queue of URLs to crawl (partitioned by domain).
   - seen: dedup set (Bloom filter + KV) of URLs ever enqueued.
   - in_flight: url -> lease_expiry (visibility timeout) for crash recovery.
   - per-domain rate state: last_fetch_time / token bucket for politeness.

6) HIGH-LEVEL DESIGN
   seeds ─▶ [Frontier] ◀── enqueue(new links, if not in `seen`)
              │  lease (visibility timeout)          ▲
              ▼                                       │ extracted links
        [Worker pool] ── fetch (respect per-domain ── [Parser] ── ack(done)
              │           politeness / rate limit)
              └── crash before ack? lease expires => URL re-queued (at-least-once)

7) DEEP DIVE & BOTTLENECKS — the HARD PART: at-least-once + dedup + politeness
   - AT-LEAST-ONCE via VISIBILITY TIMEOUT (SQS-style): lease() hands a URL to a
     worker and hides it for a timeout. On ack() it's deleted; if the worker
     crashes (no ack), the lease expires and the URL becomes visible again for
     another worker. Never lost, possibly retried — hence "at least once".
   - DEDUP: a URL is enqueued only if not in the `seen` set. This makes repeated
     discovery of the same link (and at-least-once retries) idempotent — the
     page is fetched once in the common case.
   - POLITENESS / BACKPRESSURE: a per-domain rate limit prevents hammering one
     site; a bounded frontier + lease concurrency caps in-flight work so the
     system doesn't run away. Crawl-delay from robots.txt maps to the limiter.
   - The scheduler variant swaps BFS-link-discovery for time/priority triggers,
     but the lease + dedup + backpressure core is identical.

Below: a runnable frontier proving dedup, at-least-once re-delivery on lease
expiry, per-domain politeness, and a full crash-and-recover crawl.
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


def domain_of(url: str) -> str:
    """Extract the host for per-domain politeness. Pure helper."""
    netloc = urlparse(url).netloc
    return netloc or url


# --- Per-domain politeness (token-bucket rate limit) -------------------------

class PolitenessLimiter:
    """One request per domain per `min_interval` seconds (crawl-delay). Returns
    whether a fetch is allowed now; workers defer a domain that's not ready."""

    def __init__(self, min_interval: float, clock: FakeClock):
        self._interval = min_interval
        self._clock = clock
        self._last: Dict[str, float] = {}

    def allow(self, domain: str) -> bool:
        now = self._clock.now()
        last = self._last.get(domain)
        if last is None or now - last >= self._interval:
            self._last[domain] = now
            return True
        return False


# --- The frontier: dedup + visibility-timeout lease + backpressure ------------

@dataclass
class Lease:
    url: str
    receipt: int
    expiry: float


class CrawlFrontier:
    """A work queue with DEDUP and AT-LEAST-ONCE leasing.

    enqueue: add a URL only if unseen (dedup). lease: hand out a URL, hide it for
    `visibility_timeout`. ack: delete a completed URL. reclaim_expired: return
    timed-out (crashed-worker) leases to the visible queue. A `max_frontier`
    bound provides BACKPRESSURE."""

    def __init__(self, clock: FakeClock, visibility_timeout: float = 30.0,
                 max_frontier: int = 10_000):
        self._clock = clock
        self._timeout = visibility_timeout
        self._max = max_frontier
        self._ready: Deque[str] = deque()            # visible URLs
        self._seen: Set[str] = set()                 # dedup set (Bloom+KV IRL)
        self._in_flight: Dict[int, Lease] = {}       # receipt -> lease
        self._next_receipt = 0
        self.completed: List[str] = []

    def enqueue(self, url: str) -> bool:
        """Add a URL if unseen and there's room. Returns True if enqueued.

        Dedup on `seen` makes rediscovery idempotent; the `max_frontier` bound is
        BACKPRESSURE — a full frontier rejects new work rather than exploding."""
        if url in self._seen:
            return False                             # dedup: already known
        if len(self._ready) + len(self._in_flight) >= self._max:
            return False                             # backpressure: frontier full
        self._seen.add(url)
        self._ready.append(url)
        return True

    def lease(self) -> Optional[Lease]:
        """Claim the next visible URL with a visibility timeout. None if empty.

        The URL is hidden (moved to in-flight) until ack or timeout — this is the
        at-least-once mechanism."""
        self.reclaim_expired()                       # surface any crashed work
        if not self._ready:
            return None
        url = self._ready.popleft()
        receipt = self._next_receipt
        self._next_receipt += 1
        lease = Lease(url, receipt, self._clock.now() + self._timeout)
        self._in_flight[receipt] = lease
        return lease

    def ack(self, receipt: int) -> None:
        """Mark a leased URL done (successful fetch). Removes it from in-flight."""
        lease = self._in_flight.pop(receipt, None)
        if lease is not None:
            self.completed.append(lease.url)

    def reclaim_expired(self) -> List[str]:
        """Return timed-out leases (crashed workers) to the visible queue.

        This is what guarantees AT-LEAST-ONCE: an unacked URL reappears."""
        now = self._clock.now()
        expired = [r for r, l in self._in_flight.items() if l.expiry <= now]
        reclaimed = []
        for r in expired:
            lease = self._in_flight.pop(r)
            self._ready.append(lease.url)            # visible again for a retry
            reclaimed.append(lease.url)
        return reclaimed

    def pending(self) -> int:
        return len(self._ready) + len(self._in_flight)


# --- A tiny deterministic "web" + a crawl loop -------------------------------

def crawl(frontier: CrawlFrontier, web: Dict[str, List[str]],
          politeness: PolitenessLimiter, clock: FakeClock,
          max_steps: int = 1000) -> List[str]:
    """Drive workers over the frontier until it drains. Fetches each URL, extracts
    links from `web`, enqueues new ones. Respects per-domain politeness by
    advancing the clock when a domain isn't ready. Returns crawl order."""
    order: List[str] = []
    steps = 0
    while frontier.pending() > 0 and steps < max_steps:
        steps += 1
        lease = frontier.lease()
        if lease is None:
            # nothing visible yet (all in-flight); advance time to expire leases
            clock.advance(frontier._timeout)
            continue
        domain = domain_of(lease.url)
        if not politeness.allow(domain):
            # domain not ready: defer this URL (re-enqueue politely) + wait
            frontier.ack(lease.receipt)              # release the lease
            frontier._seen.discard(lease.url)        # allow re-enqueue
            frontier.enqueue(lease.url)
            clock.advance(1.0)
            continue
        # "fetch" the page and extract links
        order.append(lease.url)
        for link in web.get(lease.url, []):
            frontier.enqueue(link)
        frontier.ack(lease.receipt)                  # done
    return order


# --- Demos -------------------------------------------------------------------

def demo_dedup() -> None:
    clock = FakeClock()
    f = CrawlFrontier(clock)
    assert f.enqueue("http://a.com/1") is True
    assert f.enqueue("http://a.com/1") is False      # duplicate rejected
    assert f.enqueue("http://a.com/2") is True
    assert f.pending() == 2
    print("[ok] dedup: same URL enqueued once")


def demo_at_least_once_on_crash() -> None:
    # A worker leases a URL then CRASHES (never acks). The lease expires and the
    # URL is re-delivered — at-least-once.
    clock = FakeClock()
    f = CrawlFrontier(clock, visibility_timeout=30.0)
    f.enqueue("http://a.com/1")
    lease1 = f.lease()
    assert lease1 is not None and lease1.url == "http://a.com/1"
    # worker crashes: no ack. URL is invisible for now.
    assert f.lease() is None                          # nothing else visible
    clock.advance(31.0)                               # lease times out
    lease2 = f.lease()                                # reclaimed + re-leased
    assert lease2 is not None and lease2.url == "http://a.com/1"
    f.ack(lease2.receipt)                             # second worker finishes
    assert f.completed == ["http://a.com/1"]
    print("[ok] at-least-once: crashed lease re-delivered after timeout")


def demo_ack_removes_from_flight() -> None:
    clock = FakeClock()
    f = CrawlFrontier(clock, visibility_timeout=30.0)
    f.enqueue("http://a.com/1")
    lease = f.lease()
    f.ack(lease.receipt)
    clock.advance(100.0)                              # long after timeout
    # An ACKed URL must NOT reappear (that would be a duplicate crawl).
    assert f.reclaim_expired() == []
    assert f.lease() is None
    print("[ok] ack: completed URL never re-delivered")


def demo_politeness_rate_limit() -> None:
    clock = FakeClock()
    pol = PolitenessLimiter(min_interval=5.0, clock=clock)
    assert pol.allow("a.com") is True                # first hit ok
    assert pol.allow("a.com") is False               # too soon => defer
    assert pol.allow("b.com") is True                # different domain ok
    clock.advance(5.0)
    assert pol.allow("a.com") is True                # crawl-delay elapsed
    print("[ok] politeness: per-domain crawl-delay enforced")


def demo_backpressure_bound() -> None:
    clock = FakeClock()
    f = CrawlFrontier(clock, max_frontier=3)
    accepted = [f.enqueue(f"http://a.com/{i}") for i in range(10)]
    # Only 3 accepted; the rest are rejected (backpressure), not buffered forever.
    assert sum(accepted) == 3
    assert f.pending() == 3
    print(f"[ok] backpressure: frontier bounded at {f.pending()} (rejected excess)")


def demo_full_crawl_no_dupes() -> None:
    # A small graph with a CYCLE; the crawl must terminate and visit each once.
    clock = FakeClock()
    web = {
        "http://a.com/": ["http://a.com/x", "http://b.com/"],
        "http://a.com/x": ["http://a.com/", "http://a.com/y"],  # cycle back
        "http://a.com/y": [],
        "http://b.com/": ["http://a.com/"],                     # cross + cycle
    }
    f = CrawlFrontier(clock, visibility_timeout=30.0)
    pol = PolitenessLimiter(min_interval=0.0, clock=clock)      # no delay for test
    f.enqueue("http://a.com/")
    order = crawl(f, web, pol, clock)
    # Every reachable page crawled exactly once despite cycles.
    assert sorted(set(order)) == sorted(web.keys())
    assert len(order) == len(set(order))              # no duplicates
    assert f.pending() == 0                           # frontier drained
    print(f"[ok] full crawl: {len(order)} pages, no dupes, terminated on cycle")


def demo_domain_helper() -> None:
    assert domain_of("http://a.com/path?q=1") == "a.com"
    assert domain_of("https://sub.b.org/x") == "sub.b.org"
    print("[ok] domain_of extracts host for politeness")


def main() -> None:
    demo_dedup()
    demo_at_least_once_on_crash()
    demo_ack_removes_from_flight()
    demo_politeness_rate_limit()
    demo_backpressure_bound()
    demo_full_crawl_no_dupes()
    demo_domain_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Scheduler and crawler share one core: hand out work units with AT-LEAST-ONCE
#   semantics, DEDUP so repeats are idempotent, and BACKPRESSURE so the system
#   paces itself. Learn the core once.
# - AT-LEAST-ONCE = VISIBILITY TIMEOUT (SQS-style): lease() hides a unit; ack()
#   deletes it; if the worker crashes, the lease expires and the unit reappears
#   for another worker (demo: crashed lease re-delivered). Never lost.
# - DEDUP (a `seen` set — a Bloom filter fronting a KV store at scale) makes
#   rediscovery and at-least-once retries idempotent, so the common case is
#   exactly-once processing despite at-least-once delivery.
# - POLITENESS is a per-domain rate limit (crawl-delay / robots.txt); it prevents
#   hammering one site while keeping other domains flowing.
# - BACKPRESSURE: bound the frontier and in-flight concurrency so a link
#   explosion (or job burst) rejects/queues rather than blowing up memory.
# - Cycles are handled by dedup, not by the fetch: the demo crawls a cyclic graph
#   to completion with no duplicate fetches. Same idea protects a job DAG from
#   re-running completed nodes.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Heydon & Najork, "Mercator: A Scalable, Extensible Web Crawler" (1999) —
#   the canonical crawler design: URL frontier, dedup (seen set), and
#   per-host politeness —
#   https://courses.cs.washington.edu/courses/cse454/15wi/papers/mercator.pdf
# - Cadence (Uber) — "Periodic Execution / Distributed Cron": how a durable
#   workflow engine guarantees a scheduled job runs, with retries and history —
#   https://cadenceworkflow.io/docs/use-cases/periodic-execution
# =============================================================================
