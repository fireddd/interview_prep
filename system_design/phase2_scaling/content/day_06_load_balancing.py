"""
=============================================================================
Day 6 — Load Balancing
=============================================================================

Probed at: Amazon, Google, Uber, Stripe, and every distributed-systems loop.

A load balancer (LB) spreads incoming requests across a pool of backend
servers so no single box is overwhelmed and a dead box is bypassed. The
interview probes two axes: (1) WHICH LAYER it operates at (L4 vs L7) and
(2) WHICH ALGORITHM it uses to pick a server — and the tradeoffs of each.

We build a small in-process LB. Servers are objects; "requests" are just
dispatched through the chosen algorithm and we print the resulting DISTRIBUTION
so you can watch a policy's behavior appear in the numbers. No sockets; the
routing LOGIC is the real thing, the transport is simulated.

-----------------------------------------------------------------------------
L4 vs L7 — the layer question
-----------------------------------------------------------------------------
L4 (transport): routes by IP:port. It forwards TCP/UDP without looking inside
  the payload — fast, cheap, protocol-agnostic. Cannot route by URL/cookie/
  header. Think: a fast packet switch. (AWS NLB, LVS, IPVS.)
L7 (application): terminates the connection, parses HTTP, and can route by
  path, host, header, or cookie (`/api/*` -> service A). Enables TLS
  termination, sticky sessions by cookie, request rewriting, and smarter
  health. Costs CPU (it's a full proxy). (AWS ALB, Nginx, Envoy, HAProxy.)

    Client --> [ L4 LB ]  --(just forwards packets)-->  server
    Client --> [ L7 LB ]  --(reads HTTP, routes by path/cookie)-->  service

-----------------------------------------------------------------------------
ALGORITHMS
-----------------------------------------------------------------------------
- ROUND ROBIN: hand out servers in rotation. Simple, even under uniform cost;
  ignores that server load and request cost vary.
- WEIGHTED ROUND ROBIN: bigger boxes get more slots (weight). Handles a
  heterogeneous fleet.
- LEAST CONNECTIONS: send to the server with the fewest in-flight requests.
  Adapts to uneven request durations (a slow request "sticks" load to a box
  and least-conn routes around it). The workhorse for variable-cost traffic.
- IP HASH / CONSISTENT HASH: hash a key (client IP, user id) to a server so
  the same client lands on the same server (cheap session affinity without a
  shared store). Consistent hashing (Day 8) keeps most mappings stable when
  the pool changes; plain modulo remaps almost everything.

-----------------------------------------------------------------------------
HEALTH CHECKS & STICKY SESSIONS
-----------------------------------------------------------------------------
- HEALTH CHECKS: the LB probes each backend (TCP connect, or an L7 GET /health)
  and removes failing ones from rotation, re-adding them when they recover.
  This is how the LB delivers availability — a dead box gets zero traffic.
  Passive checks (notice failed requests) complement active probes.
- STICKY SESSIONS (affinity): pin a client to one server, usually via a cookie
  (L7) or client-IP hash (L4). Needed only if the app keeps LOCAL session
  state — which Day 5 says to avoid. Prefer a stateless app tier + shared
  session store; sticky sessions hurt even load and complicate failover
  (a server dying drops its pinned sessions).

-----------------------------------------------------------------------------
THE GOTCHA THEY'RE TESTING
-----------------------------------------------------------------------------
Round robin looks fair but assumes uniform request cost. Under a mix of cheap
and expensive requests, least-connections (or latency-aware / EWMA) balances
far better. And "sticky sessions" is often a smell: it trades even load and
easy failover for avoiding the real fix (externalizing session state).
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass
class Server:
    """A backend in the pool. Tracks in-flight connections and health."""
    name: str
    weight: int = 1
    healthy: bool = True
    inflight: int = 0
    served: int = 0

    def start(self) -> None:
        self.inflight += 1
        self.served += 1

    def finish(self) -> None:
        self.inflight = max(0, self.inflight - 1)


# --- Balancers (Strategy): each picks the next server from the healthy pool ---

class LoadBalancer:
    """Base LB: owns the pool + health, defers server SELECTION to subclasses."""

    def __init__(self, servers: list[Server]):
        self._servers = servers

    def healthy(self) -> list[Server]:
        return [s for s in self._servers if s.healthy]

    def mark_down(self, name: str) -> None:
        self._server(name).healthy = False

    def mark_up(self, name: str) -> None:
        self._server(name).healthy = True

    def _server(self, name: str) -> Server:
        for s in self._servers:
            if s.name == name:
                return s
        raise KeyError(name)

    def pick(self, key: str | None = None) -> Server:
        raise NotImplementedError

    def route(self, key: str | None = None) -> Server:
        """Select a healthy server and record a served request (fire-and-forget)."""
        server = self.pick(key)
        server.start()
        return server


class RoundRobin(LoadBalancer):
    """Rotate through healthy servers in order."""

    def __init__(self, servers: list[Server]):
        super().__init__(servers)
        self._i = 0

    def pick(self, key: str | None = None) -> Server:
        pool = self.healthy()
        if not pool:
            raise RuntimeError("no healthy servers")
        server = pool[self._i % len(pool)]
        self._i += 1
        return server


class WeightedRoundRobin(LoadBalancer):
    """Expand each server into `weight` virtual slots, then rotate."""

    def __init__(self, servers: list[Server]):
        super().__init__(servers)
        self._i = 0

    def pick(self, key: str | None = None) -> Server:
        # Rebuild the slot list each pick so health changes take effect immediately.
        slots: list[Server] = []
        for s in self.healthy():
            slots.extend([s] * s.weight)
        if not slots:
            raise RuntimeError("no healthy servers")
        server = slots[self._i % len(slots)]
        self._i += 1
        return server


class LeastConnections(LoadBalancer):
    """Pick the healthy server with the fewest in-flight requests."""

    def pick(self, key: str | None = None) -> Server:
        pool = self.healthy()
        if not pool:
            raise RuntimeError("no healthy servers")
        # Tie-break by name for determinism.
        return min(pool, key=lambda s: (s.inflight, s.name))


class IPHash(LoadBalancer):
    """Hash the routing key (e.g. client IP) modulo the healthy pool size.

    Same key -> same server => cheap affinity. NOTE the modulo pitfall: when
    the pool size changes, almost every key remaps (Day 8 fixes this with a
    consistent-hashing ring).
    """

    def pick(self, key: str | None = None) -> Server:
        pool = self.healthy()
        if not pool:
            raise RuntimeError("no healthy servers")
        if key is None:
            raise ValueError("IPHash requires a routing key")
        h = int.from_bytes(hashlib.sha1(key.encode()).digest()[:8], "big")
        return pool[h % len(pool)]


def distribution(lb: LoadBalancer, keys: list[str]) -> dict[str, int]:
    """Importable helper: route every key and return {server_name: count}.

    Pure w.r.t. the LB's own state (deterministic given inputs). Used by the
    demos and by tests to assert each policy's shape.
    """
    counts: dict[str, int] = {}
    for k in keys:
        server = lb.route(k)
        counts[server.name] = counts.get(server.name, 0) + 1
    return counts


def _print_dist(title: str, counts: dict[str, int]) -> None:
    total = sum(counts.values())
    print(f"  {title}")
    for name in sorted(counts):
        c = counts[name]
        bar = "#" * (c * 30 // total) if total else ""
        print(f"    {name}: {c:>4}  {bar}")


def demo_round_robin_even() -> None:
    """Round robin over an equal fleet spreads requests within 1 of perfect."""
    lb = RoundRobin([Server("s1"), Server("s2"), Server("s3")])
    counts = distribution(lb, [f"req{i}" for i in range(3000)])
    _print_dist("round robin (3 equal servers, 3000 reqs)", counts)
    spread = max(counts.values()) - min(counts.values())
    assert spread <= 1, counts            # essentially perfectly even
    print("[ok] round robin: even to within 1 request")


def demo_weighted() -> None:
    """Weighted RR sends load in proportion to weight (2:1 here)."""
    lb = WeightedRoundRobin([Server("big", weight=2), Server("small", weight=1)])
    counts = distribution(lb, [f"req{i}" for i in range(3000)])
    _print_dist("weighted RR (big:small = 2:1, 3000 reqs)", counts)
    # big should get ~2x small's share.
    ratio = counts["big"] / counts["small"]
    assert 1.9 <= ratio <= 2.1, ratio
    print(f"[ok] weighted: big/small ratio = {ratio:.2f} (~2x as intended)")


def demo_least_connections_beats_rr() -> None:
    """With uneven request DURATIONS, least-conn balances; round robin doesn't.

    We simulate: some requests are 'slow' (stay in-flight). Round robin ignores
    this and keeps piling onto a busy box; least-connections routes around it.
    """
    # Round robin: server that gets the slow requests just accumulates inflight.
    rr = RoundRobin([Server("a"), Server("b")])
    lc = LeastConnections([Server("a"), Server("b")])

    # Pattern: every 1st request is 'slow' (never finishes during the test),
    # the rest finish immediately. 40 requests total.
    def run(lb: LoadBalancer) -> dict[str, int]:
        for i in range(40):
            s = lb.route(f"r{i}")
            if i % 2 == 1:            # odd requests finish right away
                s.finish()
            # even requests stay in-flight ("slow"), loading their server
        return {s.name: s.inflight for s in lb.healthy()}

    rr_inflight = run(rr)
    lc_inflight = run(lc)
    _print_dist("round robin — leftover in-flight (slow reqs)", rr_inflight)
    _print_dist("least-conn  — leftover in-flight (slow reqs)", lc_inflight)

    # Least-connections keeps the two servers' in-flight load closer together
    # than round robin does under this skewed pattern.
    rr_gap = max(rr_inflight.values()) - min(rr_inflight.values())
    lc_gap = max(lc_inflight.values()) - min(lc_inflight.values())
    assert lc_gap <= rr_gap, (lc_gap, rr_gap)
    print(f"[ok] least-conn imbalance {lc_gap} <= round-robin imbalance {rr_gap}")


def demo_ip_hash_affinity() -> None:
    """IP hash pins each client to a stable server (cheap session affinity)."""
    lb = IPHash([Server("s1"), Server("s2"), Server("s3")])
    # Same client key always resolves to the same server.
    first = lb.pick("10.0.0.7")
    for _ in range(5):
        assert lb.pick("10.0.0.7").name == first.name
    print(f"[ok] ip hash: client 10.0.0.7 always -> {first.name} (affinity)")

    # But different clients spread across the pool.
    counts = distribution(lb, [f"10.0.0.{i}" for i in range(300)])
    _print_dist("ip hash (300 distinct clients)", counts)
    assert len(counts) == 3          # all three servers used
    print("[ok] ip hash: distinct clients spread across all servers")


def demo_health_check_removes_dead() -> None:
    """A downed server receives ZERO traffic until it recovers."""
    lb = RoundRobin([Server("s1"), Server("s2"), Server("s3")])
    lb.mark_down("s2")               # health check failed for s2
    counts = distribution(lb, [f"req{i}" for i in range(300)])
    _print_dist("round robin with s2 DOWN (300 reqs)", counts)
    assert "s2" not in counts        # dead box got nothing
    assert set(counts) == {"s1", "s3"}
    print("[ok] health check: s2 down => 0 traffic; recovers on mark_up")


def main() -> None:
    print("=== Day 6: Load balancing — algorithms & their distributions ===\n")
    demo_round_robin_even();            print()
    demo_weighted();                    print()
    demo_least_connections_beats_rr();  print()
    demo_ip_hash_affinity();            print()
    demo_health_check_removes_dead()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - L4 routes by IP:port (fast, payload-blind); L7 terminates HTTP and routes by
#   path/host/header/cookie (smarter, pricier). Choose L7 when you need
#   content-based routing, TLS termination, or cookie stickiness.
# - Round robin is even ONLY under uniform request cost. Weighted RR handles a
#   heterogeneous fleet; least-connections (or latency-aware EWMA) is the
#   workhorse when request durations vary — it routes around a busy box.
# - IP/consistent hashing gives cheap session affinity (same client -> same box)
#   without a shared store, but plain modulo remaps almost everything when the
#   pool changes — use consistent hashing (Day 8) to bound the churn.
# - Health checks are how an LB delivers availability: probe each backend, pull
#   failing ones from rotation, re-add on recovery. A dead box gets zero traffic.
# - Sticky sessions are usually a smell: they trade even load and easy failover
#   for avoiding the real fix — a stateless app tier + shared session store (Day 5).
# - The LB itself must not be a single point of failure: run it redundantly
#   (active-passive with a floating VIP, or active-active behind anycast/DNS).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - NGINX — HTTP load balancing: the L7 algorithms (round-robin, least-conn,
#   hash) as configured in a real proxy —
#   http://nginx.org/en/docs/http/load_balancing.html
# - Google SRE Book, ch.19 "Load Balancing at the Frontend" — DNS / VIP /
#   anycast balancing before the connection even starts —
#   https://sre.google/sre-book/load-balancing-frontend/
# - Michael Mitzenmacher, "The Power of Two Choices in Randomized Load
#   Balancing" (2001, IEEE TPDS) — why sampling two servers and picking the
#   lighter beats pure random/round-robin —
#   https://www.eecs.harvard.edu/~michaelm/postscripts/tpds2001.pdf
# =============================================================================
