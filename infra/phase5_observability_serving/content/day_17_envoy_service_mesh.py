"""
=============================================================================
Day 17 — Envoy & the Service Mesh: Sidecars, Resilience, mTLS
=============================================================================

Probed at: Uber, Lyft (Envoy's birthplace), Google (Istio), Stripe, Airbnb,
Netflix, DoorDash, Databricks.

Envoy is a high-performance L7 proxy. A SERVICE MESH (Istio, Linkerd, Consul
Connect) deploys an Envoy as a SIDECAR next to every service instance and routes
all service-to-service traffic through those proxies — so retries, timeouts,
circuit breaking, mTLS, and observability live in the mesh, not in every app in
every language. This file is an IN-PROCESS SIMULATION: Python can't run real
Envoy, but it models the resilience mechanisms interviewers actually test.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
Every service instance gets a co-located proxy (the sidecar). The app talks to
localhost; the sidecar handles the network:

    ┌─ pod / host ──────────┐        ┌─ pod / host ──────────┐
    │  app  ->  Envoy(side) │  mTLS  │  Envoy(side)  ->  app │
    └───────────┬───────────┘  ====> └───────────┬───────────┘
                │  DATA PLANE (the Envoys carry traffic)      │
          ┌─────┴─────────────────────────────────────┴─────┐
          │  CONTROL PLANE (Istio/pilot): pushes config —    │
          │  routes, LB policy, retries, certs — to sidecars │
          └──────────────────────────────────────────────────┘

- DATA PLANE = the fleet of Envoys moving bytes.
- CONTROL PLANE = the brain (e.g. Istiod) that configures them via xDS APIs; it
  carries NO request traffic. Separating them is the core mesh idea.

Envoy applies, per upstream cluster:
  - TIMEOUTS and RETRIES (with budgets, so retries can't amplify a storm).
  - CIRCUIT BREAKING: cap concurrent connections/requests/pending; trip when
    exceeded (fail fast instead of queueing to death).
  - OUTLIER DETECTION: eject an individual upstream host from the load-balancing
    pool after N consecutive 5xx/timeouts, for a cooldown (passive health check).
  - LOAD BALANCING across healthy hosts (round-robin, least-request, ring-hash).
  - mTLS: sidecars mutually authenticate + encrypt every hop; the app stays
    plaintext on localhost. Identity, not network location, is the trust unit.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Polyglot microservices where you want UNIFORM retries/timeouts/mTLS/telemetry
  without re-implementing them in every language and service.
- Zero-trust networking: mTLS + identity-based authz between services.
- Progressive delivery: traffic splitting for canary/blue-green at the mesh.
- You need L7 observability (per-route metrics, traces) for free at the proxy.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Small systems (a handful of services): the mesh's operational complexity and
  the per-hop latency/resource cost of sidecars outweigh the benefit. A library
  (or an API gateway at the edge) is simpler.
- Ultra-low-latency paths: two extra proxy hops per call add latency and CPU;
  HFT-style paths bypass this entirely.
- When your team can't operate it. A mesh is a distributed system you now also
  run; misconfigured mTLS/routing causes outages. Start with an API GATEWAY at
  the edge (north-south) before adding a mesh for east-west traffic.
  Gateway = edge/ingress (client↔system); mesh = internal (service↔service).

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- Per-route/-upstream: request rate, error rate (5xx), p50/p99 latency (RED) —
  emitted by the sidecar for every hop.
- Circuit-breaker trips & pending/overflow counts (cx_open, rq_pending_overflow).
- Outlier-detection ejections (which hosts, how often — a flapping host).
- Retry rate & retry-budget exhaustion (retries hiding a sick upstream).
- Sidecar overhead: added p99 latency and CPU/memory per proxy.
- Control-plane health: config push (xDS) latency & staleness, cert issuance/
  expiry (an expired mTLS cert silently blackholes traffic — a classic 3am page).

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
- "Data plane vs control plane?" Envoys carry traffic (data); Istiod configures
  them (control) and touches no request bytes.
- "Circuit breaking vs outlier detection?" CB caps in-flight load to a cluster
  and fails fast; outlier detection ejects a SPECIFIC bad host from the pool.
- "API gateway vs service mesh?" Gateway = north-south edge; mesh = east-west
  internal. Many shops run both.
- "Why sidecar over a library?" Language-agnostic, upgrade independently of the
  app, uniform policy — at the cost of extra hops and operational weight.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- Upstream hosts (the real servers behind the sidecar) -------------------

@dataclass
class Upstream:
    """One backend host. `fail_plan` is a deterministic queue of ok/fail per call."""
    name: str
    fail_plan: list[bool] = field(default_factory=list)  # True = this call fails
    _i: int = 0

    def call(self) -> bool:
        """Return True on success, False on failure (deterministic, no network)."""
        fail = self.fail_plan[self._i] if self._i < len(self.fail_plan) else False
        self._i += 1
        return not fail


# --- The sidecar proxy: retries + circuit breaker + outlier ejection --------

class Sidecar:
    """Models Envoy's upstream cluster policy over a set of hosts.

    - retries: up to `max_retries` extra attempts across HEALTHY hosts.
    - circuit breaker: at most `max_pending` concurrent requests admitted.
    - outlier detection: eject a host after `eject_after` consecutive failures
      for `eject_cooldown` logical ticks.
    """

    def __init__(self, hosts: list[Upstream], *, max_retries: int = 2,
                 max_pending: int = 100, eject_after: int = 3,
                 eject_cooldown: int = 5):
        self._hosts = hosts
        self._max_retries = max_retries
        self._max_pending = max_pending
        self._eject_after = eject_after
        self._eject_cooldown = eject_cooldown
        self._consec_fail: dict[str, int] = {h.name: 0 for h in hosts}
        self._ejected_until: dict[str, int] = {}   # name -> tick it rejoins
        self._pending = 0
        self.tick = 0
        self.ejections = 0

    def _healthy_hosts(self) -> list[Upstream]:
        return [h for h in self._hosts
                if self._ejected_until.get(h.name, 0) <= self.tick]

    def _record(self, host: Upstream, ok: bool) -> None:
        if ok:
            self._consec_fail[host.name] = 0
            return
        self._consec_fail[host.name] += 1
        if self._consec_fail[host.name] >= self._eject_after:
            # Passive health check: pull the bad host from the pool temporarily.
            self._ejected_until[host.name] = self.tick + self._eject_cooldown
            self._consec_fail[host.name] = 0
            self.ejections += 1

    def request(self) -> bool:
        """Send one logical request; returns True if it ultimately succeeded."""
        self.tick += 1
        # Circuit breaker: fail fast if we're over the concurrency budget.
        if self._pending >= self._max_pending:
            return False
        self._pending += 1
        try:
            attempts = self._max_retries + 1
            for i in range(attempts):
                pool = self._healthy_hosts()
                if not pool:
                    return False  # every host ejected -> fail fast
                host = pool[i % len(pool)]   # round-robin across healthy hosts
                ok = host.call()
                self._record(host, ok)
                if ok:
                    return True
            return False
        finally:
            self._pending -= 1


# --- Demos ------------------------------------------------------------------

def demo_retry_masks_transient_failure() -> None:
    print("Demo 1: a retry across hosts masks a single transient failure")
    a = Upstream("a", fail_plan=[True])   # a fails its first call
    b = Upstream("b", fail_plan=[])        # b is healthy
    mesh = Sidecar([a, b], max_retries=1)
    assert mesh.request() is True          # retry lands on b, succeeds
    print("  host a failed once; retry on host b succeeded -> request OK")


def demo_outlier_ejection() -> None:
    print("Demo 2: outlier detection ejects a consistently-failing host")
    bad = Upstream("bad", fail_plan=[True] * 50)   # always fails
    good = Upstream("good", fail_plan=[])
    mesh = Sidecar([bad, good], max_retries=1, eject_after=3, eject_cooldown=4)
    for _ in range(6):
        mesh.request()
    assert mesh.ejections >= 1, "bad host should have been ejected"
    assert mesh._ejected_until.get("bad", 0) > mesh.tick
    print(f"  'bad' ejected after {mesh._eject_after} consecutive fails "
          f"(ejections={mesh.ejections}); pool now serves from 'good'")


def demo_circuit_breaker_fails_fast() -> None:
    print("Demo 3: circuit breaker fails fast when concurrency budget is full")
    h = Upstream("h", fail_plan=[])
    mesh = Sidecar([h], max_pending=0)   # admit nothing -> trip immediately
    assert mesh.request() is False
    print("  max_pending=0 -> request rejected immediately (no queueing to death)")


def main() -> None:
    print("Day 17 — Envoy & the Service Mesh (in-process simulation)")
    print("=" * 74)
    demo_retry_masks_transient_failure(); print()
    demo_outlier_ejection(); print()
    demo_circuit_breaker_fails_fast()
    print("\nHow the real system differs: real Envoy is a C++ L7 proxy configured")
    print("live via xDS from a control plane (Istiod), doing mTLS, tracing, and")
    print("weighted routing at line rate — here we model only the resilience math.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A service mesh puts an Envoy SIDECAR beside every service; the DATA PLANE
#   (Envoys) carries traffic, the CONTROL PLANE (Istiod) configures it and carries
#   none. Resilience/mTLS/telemetry move out of the app into the mesh.
# - Circuit breaking caps in-flight load to a cluster and fails fast; OUTLIER
#   DETECTION ejects a single bad host from the LB pool (passive health check).
#   Retries need budgets so they don't amplify an outage.
# - mTLS makes identity (not network location) the trust unit; an expired cert
#   silently blackholes traffic — monitor cert expiry and xDS push staleness.
# - API GATEWAY (north-south, edge) vs SERVICE MESH (east-west, internal): often
#   both. Don't add a mesh to a handful of services or a low-latency path — the
#   sidecar hops and operational weight aren't worth it.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Istio docs, "Architecture" — data plane (Envoy sidecars) vs
#   control plane (istiod pushing config over xDS), the core mesh
#   split — https://istio.io/latest/docs/ops/deployment/architecture/
# - Envoy arch overview, "Circuit breaking" — capping concurrent
#   connections/requests/pending to fail fast —
#   https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking
# - Envoy arch overview, "Outlier detection" — passive health checks
#   that eject a bad host after N consecutive 5xx —
#   https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier
# - Envoy arch overview, "Threading model" — the single-process,
#   event-loop worker-thread design that makes a sidecar cheap —
#   https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/intro/threading_model
# =============================================================================
