"""
Exercise — Day 6: Load Balancing

Asked (in various forms) at: Amazon, Google, Uber, Stripe.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement two load-balancing policies and a health-aware pool, then prove their
behavior with distributions. Weighted round robin must send traffic in
proportion to server weight; least-connections must route to the least-busy
server. Down servers must receive ZERO traffic.

-----------------------------------------------------------------------------
TASK
-----------------------------------------------------------------------------
1. Pool: holds Servers, exposes healthy() and mark_down/mark_up.
2. WeightedRR.pick(): rotate over healthy servers expanded by weight.
3. LeastConn.pick(): return the healthy server with the fewest inflight (break
   ties by name for determinism). route() increments inflight; done() decrements.
4. A down server is never picked.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. When does plain round robin distribute UNEVENLY despite handing out servers
    in strict rotation?
Q2. What does least-connections adapt to that round robin ignores?
Q3. L4 vs L7: which can route by URL path or cookie, and why can't the other?
Q4. Why is IP-hash affinity fragile when the server pool changes size, and what
    fixes it?
Q5. Give one reason the load balancer itself must be made redundant, and one way
    to do it.

--- ANSWERS ---
A1. When request COST/DURATION varies. Round robin assumes uniform work per
    request; a box that draws several slow requests piles up load while its
    turn keeps coming around anyway.
A2. In-flight load: it sends the next request to whichever box currently has the
    fewest outstanding requests, so a box stuck on slow requests is skipped.
A3. L7 terminates and parses HTTP, so it can route by path/host/header/cookie.
    L4 only sees IP:port and forwards packets without reading the payload, so it
    cannot make content-based decisions.
A4. `hash(key) % poolSize` changes target for almost every key when poolSize
    changes (mass remap / affinity loss). Consistent hashing (a ring with vnodes)
    bounds the churn to ~1/N.
A5. The LB is a single point of failure on the request path; if it dies,
    everything behind it is unreachable. Run it active-passive with a floating
    VIP (or active-active behind anycast/DNS) so a standby takes over.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Server:
    name: str
    weight: int = 1
    healthy: bool = True
    inflight: int = 0


class Pool:
    def __init__(self, servers: list[Server]):
        # TODO(you): store servers
        raise NotImplementedError

    def healthy(self) -> list[Server]:
        # TODO(you): return only healthy servers
        raise NotImplementedError

    def mark_down(self, name: str) -> None:
        raise NotImplementedError

    def mark_up(self, name: str) -> None:
        raise NotImplementedError


class WeightedRR:
    def __init__(self, pool: Pool):
        raise NotImplementedError

    def pick(self) -> Server:
        # TODO(you): rotate over healthy servers expanded by weight
        raise NotImplementedError


class LeastConn:
    def __init__(self, pool: Pool):
        raise NotImplementedError

    def pick(self) -> Server:
        # TODO(you): healthy server with fewest inflight; tie-break by name
        raise NotImplementedError

    def route(self) -> Server:
        # TODO(you): pick, increment inflight, return
        raise NotImplementedError

    def done(self, server: Server) -> None:
        # TODO(you): decrement inflight (floor 0)
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefPool:
    def __init__(self, servers: list[Server]):
        self._servers = servers

    def healthy(self) -> list[Server]:
        return [s for s in self._servers if s.healthy]

    def _get(self, name: str) -> Server:
        return next(s for s in self._servers if s.name == name)

    def mark_down(self, name: str) -> None:
        self._get(name).healthy = False

    def mark_up(self, name: str) -> None:
        self._get(name).healthy = True


class _RefWeightedRR:
    def __init__(self, pool: _RefPool):
        self._pool = pool
        self._i = 0

    def pick(self) -> Server:
        slots: list[Server] = []
        for s in self._pool.healthy():
            slots.extend([s] * s.weight)
        if not slots:
            raise RuntimeError("no healthy servers")
        s = slots[self._i % len(slots)]
        self._i += 1
        return s


class _RefLeastConn:
    def __init__(self, pool: _RefPool):
        self._pool = pool

    def pick(self) -> Server:
        pool = self._pool.healthy()
        if not pool:
            raise RuntimeError("no healthy servers")
        return min(pool, key=lambda s: (s.inflight, s.name))

    def route(self) -> Server:
        s = self.pick()
        s.inflight += 1
        return s

    def done(self, server: Server) -> None:
        server.inflight = max(0, server.inflight - 1)


# =============================================================================
# TESTS
# =============================================================================

def _dist(counts: dict[str, int], picks) -> dict[str, int]:
    for s in picks:
        counts[s.name] = counts.get(s.name, 0) + 1
    return counts


def tests() -> None:
    # Weighted RR: big:small = 3:1 => big gets ~3x the traffic.
    pool = _RefPool([Server("big", weight=3), Server("small", weight=1)])
    wrr = _RefWeightedRR(pool)
    counts = _dist({}, [wrr.pick() for _ in range(4000)])
    assert counts["big"] == 3000 and counts["small"] == 1000, counts

    # Down server gets zero traffic; recovers on mark_up.
    pool.mark_down("small")
    counts = _dist({}, [wrr.pick() for _ in range(1000)])
    assert "small" not in counts and counts["big"] == 1000
    pool.mark_up("small")

    # Least-connections routes to the least-busy box.
    lc_pool = _RefPool([Server("a"), Server("b")])
    lc = _RefLeastConn(lc_pool)
    s1 = lc.route()                 # a (tie -> name) : a.inflight=1
    s2 = lc.route()                 # b (a busy)      : b.inflight=1
    assert {s1.name, s2.name} == {"a", "b"}
    s3 = lc.route()                 # tie again -> a
    assert s3.name == "a" and s3.inflight == 2
    lc.done(s3); lc.done(s1)        # a back to 0
    s4 = lc.route()                 # a is now least-busy
    assert s4.name == "a"

    # Least-conn balances a skewed slow-request pattern better than RR would:
    # send 10 requests, never finishing the odd ones; the gap stays small.
    lc_pool2 = _RefPool([Server("x"), Server("y")])
    lc2 = _RefLeastConn(lc_pool2)
    for i in range(10):
        s = lc2.route()
        if i % 2 == 1:
            lc2.done(s)
    gap = abs(lc_pool2.healthy()[0].inflight - lc_pool2.healthy()[1].inflight)
    assert gap <= 1, gap


if __name__ == "__main__":
    tests()
    print("All tests passed.")
