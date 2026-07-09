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
Envoy is an L4/L7 proxy. Its configuration is a small set of named objects, and
knowing them by name is the tell that you have actually run it:
  - LISTENER: a bound port plus a FILTER CHAIN. A request enters here.
  - FILTER CHAIN: network (L4) filters, then — for HTTP — the HTTP CONNECTION
    MANAGER, which runs a chain of HTTP (L7) filters (auth, rate limit, router).
  - ROUTE: a match (path / header / method) that selects a CLUSTER.
  - CLUSTER: a logical upstream SERVICE (e.g. "payments"), with its LB policy,
    circuit-breaker limits, outlier-detection config, and health checks.
  - ENDPOINT: one actual host (IP:port) that belongs to a cluster.

The reason Envoy became THE mesh data plane is the xDS APIs: a control plane can
push each of those object types dynamically, with NO restart:
    LDS (listeners), RDS (routes), CDS (clusters), EDS (endpoints) — or ADS,
    which multiplexes all of them onto ONE ordered gRPC stream so updates apply
    in a consistent order (you never route to a cluster that hasn't arrived yet).

SIDECAR MESH: every Pod gets its own Envoy; iptables (or eBPF) transparently
redirects the app's inbound and outbound traffic INTO the local Envoy. The app
talks plaintext to localhost and is unaware. A CONTROL PLANE (Istio's istiod)
turns high-level intent (VirtualService, DestinationRule) into xDS and pushes it
to every sidecar.

    ┌─ pod / host ──────────┐        ┌─ pod / host ──────────┐
    │  app  ->  Envoy(side) │  mTLS  │  Envoy(side)  ->  app │
    └───────────┬───────────┘  ====> └───────────┬───────────┘
                │  DATA PLANE (the Envoys carry traffic)      │
          ┌─────┴─────────────────────────────────────┴─────┐
          │  CONTROL PLANE (istiod): compiles intent to xDS  │
          │  and pushes routes / clusters / endpoints / certs│
          └──────────────────────────────────────────────────┘

- DATA PLANE = the fleet of Envoys moving bytes.
- CONTROL PLANE = istiod; it carries NO request traffic. Separating them is the
  core mesh idea. THE PITCH: because every hop goes through an identical Envoy,
  mTLS, retries, timeouts, circuit breaking, and telemetry become uniform and
  language-independent — you implement them once in the mesh, not in every app in
  every language.

THE RESILIENCE PRIMITIVES, precisely (people wave at these; be exact):
  - TIMEOUTS: the per-ROUTE request timeout (total budget for the whole request,
    including all retries) is a DIFFERENT knob from the PER-TRY timeout (budget
    for one attempt). Set the per-try timeout below the request timeout or your
    "retries" never actually fire.
  - RETRIES: configured with retry_on (which conditions — e.g. 5xx,
    gateway-error, reset), a per-try timeout, and a RETRY BUDGET. The warning:
    naive retries AMPLIFY an overload. A retry budget caps retries at a
    percentage of active requests so a struggling upstream isn't buried under
    retries. Only retry idempotent requests on specific conditions.
  - CIRCUIT BREAKING in Envoy is really CONNECTION / REQUEST LIMITS, not a
    trip-and-cool breaker: max_connections, max_pending_requests, max_requests,
    max_retries per cluster. When a limit is exceeded Envoy sheds load
    immediately (fails fast) rather than queueing to death.
  - OUTLIER DETECTION is the thing that actually EJECTS a bad host: after N
    consecutive 5xx (or gateway errors), Envoy removes that endpoint from the LB
    set for a cooldown (a passive health check). This, not circuit breaking, is
    what routes around one sick replica.

LOAD BALANCING — why ROUND ROBIN is often the wrong default:
  - ROUND_ROBIN sends an equal share to every host, including a slow one, so a
    single high-latency host piles up queued requests.
  - LEAST_REQUEST with P2C (power of two choices — sample two hosts, pick the one
    with fewer outstanding requests) naturally steers away from slow/overloaded
    hosts under heterogeneous latency.
  - RING_HASH / MAGLEV give consistent hashing for session affinity and cache
    locality (the same key lands on the same host, with minimal reshuffling when
    the host set changes).

THE NAMED PATHOLOGIES (classic interview material):
  * RETRY STORMS / RETRY AMPLIFICATION. A slow upstream triggers retries at every
    hop. With 3 hops each retrying 3x, load multiplies by 3^3 = 27x precisely when
    the system is already failing. Fixes: retry budgets (cap retries as a % of
    active requests), retry only on idempotent requests and specific conditions,
    and NEVER retry at multiple layers of the call graph.
  * THE SIDECAR TAX. Every request now crosses userspace in and out of an extra
    proxy on each side, adding latency (tens to hundreds of microseconds, plus
    TLS handshake/termination cost) and a CPU/memory footprint PER Pod. At high
    RPS the mesh can be a meaningful fraction of your compute bill. Ambient / eBPF
    modes exist to shrink it by removing the per-Pod sidecar.
  * ENVOY IS NOT RESTARTED, IT IS DRAINED. On a config change or a binary upgrade
    Envoy does a HOT RESTART / connection DRAIN: existing in-flight requests
    finish on the old config while new connections go to the new one, so a config
    push does not simply drop live requests.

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
- A SMALL NUMBER OF SERVICES: a client library or a plain load balancer is
  cheaper than a mesh. The operational complexity and per-hop cost of sidecars
  outweigh the benefit until you have many services in many languages.
- EXTREME LATENCY SENSITIVITY: two extra proxy hops per call add latency and CPU;
  HFT-style paths bypass this entirely.
- TEAMS THAT WON'T OWN THE CONTROL PLANE. A mesh is a distributed system you now
  also run; misconfigured mTLS/routing causes outages. If nobody will operate
  istiod, don't adopt a mesh.
- WHEN YOU ONLY NEED INGRESS, not service-to-service. Use an API GATEWAY /
  ingress gateway at the edge alone. Start there (north-south) before adding a
  mesh for east-west traffic.
  Gateway = edge/ingress (client↔system); mesh = internal (service↔service).

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- Upstream 5xx and per-cluster SUCCESS RATE (upstream_rq_xx) — the headline
  health of each dependency, emitted by the sidecar for every hop.
- upstream_rq_pending_overflow and upstream_cx_overflow — the circuit breaker
  (request/connection LIMITS) actually tripping; rising = you are shedding load.
- upstream_rq_retry and RETRY BUDGET exhaustion — retries hiding a sick upstream;
  a spike here is the leading indicator of a retry storm.
- OUTLIER-DETECTION EJECTIONS (which hosts, how often) — a flapping host, or a
  bad deploy on one replica.
- p99 ADDED LATENCY of the sidecar itself — the sidecar tax; watch it as a % of
  total request latency.
- xDS CONFIG STALENESS / REJECTED CONFIG. This is the 3am page: a rejected config
  means the mesh keeps running the LAST GOOD state, so your change silently did
  NOTHING and the proxy won't tell you unless you watch update_rejected /
  config staleness. A "my change had no effect" incident is almost always this.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
- "Data plane vs control plane?" Envoys carry traffic (data); istiod configures
  them via xDS (control) and touches no request bytes.
- "What does 'circuit breaking' mean in Envoy SPECIFICALLY?" Connection/request
  LIMITS (max_connections, max_pending_requests, max_requests) that fail fast
  when exceeded — NOT a trip-and-cool breaker. The thing that ejects a bad host
  is OUTLIER DETECTION, a separate mechanism.
- "How do retries make an outage WORSE?" Retry amplification: retries at every
  hop multiply load as retries^hops (3 hops × 3 retries = 27x) exactly when the
  system is failing. Retry budgets and single-layer retries bound it.
- "What does the sidecar actually COST?" An extra userspace hop each way: tens to
  hundreds of microseconds plus TLS, and CPU/memory per Pod — a real fraction of
  the bill at high RPS. Ambient/eBPF modes reduce it.
- "API gateway vs service mesh?" Gateway = north-south edge; mesh = east-west
  internal. Many shops run both.
- (Misconception) "A service mesh gives you reliability for free." No — it gives
  you the KNOBS (retries, timeouts, outlier detection) uniformly. Set them wrong
  (naive retries, per-try timeout above the request timeout) and the mesh makes
  outages worse, not better. It also adds latency and an operational surface.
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


# --- Retry amplification across hops ----------------------------------------
# The most important resilience anti-pattern: retries at EVERY hop multiply load
# multiplicatively, so a struggling system gets buried precisely when it's weak.

def amplified_load(base_requests: int, retries_per_hop: int, hops: int) -> int:
    """Total upstream load when every hop retries naively. Each hop reissues a
    failed call (1 + retries_per_hop) times, and that fans out at every one of
    `hops` layers, so load = base * (1 + retries_per_hop) ** hops."""
    return base_requests * (1 + retries_per_hop) ** hops


def budgeted_load(base_requests: int, retry_budget_ratio: float, hops: int) -> int:
    """With a RETRY BUDGET, each hop may only add retries up to a fraction of its
    active requests, so per-hop fan-out is (1 + budget) instead of (1 + retries).
    A 0.2 budget caps growth at 1.2x per hop, not 3x — the storm is bounded."""
    load = base_requests
    for _ in range(hops):
        load = int(round(load * (1 + retry_budget_ratio)))
    return load


def demo_retry_amplification_across_hops() -> None:
    print("Demo 4: naive retries amplify load as retries^hops; a budget caps it")
    # 3 hops, each retrying 2 extra times (3 attempts) -> 3^3 = 27x the base load.
    naive = amplified_load(base_requests=1, retries_per_hop=2, hops=3)
    assert naive == 27, naive
    # A 20% retry budget across the same 3 hops multiplies load by only ~1.7x.
    bounded = budgeted_load(base_requests=100, retry_budget_ratio=0.2, hops=3)
    assert bounded == 173, bounded            # 100 -> 120 -> 144 -> 173
    assert bounded < amplified_load(100, 2, 3)  # 2700 without a budget
    print(f"  naive 3 hops x3 attempts = {naive}x; with a 20% budget: 100 -> {bounded} "
          f"(vs {amplified_load(100, 2, 3)} unbounded)")


# --- Outlier detection ejects a bad host ------------------------------------

def demo_outlier_detection_ejects_a_bad_host() -> None:
    print("Demo 5: outlier detection ejects a bad host from the LB pool")
    bad = Upstream("bad", fail_plan=[True] * 50)   # this replica is broken
    good = Upstream("good", fail_plan=[])
    mesh = Sidecar([bad, good], max_retries=1, eject_after=3, eject_cooldown=4)
    for _ in range(6):
        mesh.request()
    # After eject_after consecutive 5xx, 'bad' is removed from the pool for a
    # cooldown; this (not circuit breaking) is what routes around a sick replica.
    assert mesh.ejections >= 1, "bad host should have been ejected"
    assert mesh._ejected_until.get("bad", 0) > mesh.tick
    assert "bad" not in {h.name for h in mesh._healthy_hosts()}
    print(f"  'bad' ejected after {mesh._eject_after} consecutive 5xx "
          f"(ejections={mesh.ejections}); LB pool now excludes it")


# --- LEAST_REQUEST vs ROUND_ROBIN under heterogeneous latency ---------------
# Round-robin sends an equal share to a slow host, so its queue backs up.
# Least-request (P2C) steers away from the slow host, lowering the makespan.

def round_robin_makespan(n_requests: int, service_ms: dict[str, float]) -> float:
    """Assign requests strictly round-robin, then return the busiest host's total
    time. A slow host gets the same COUNT as fast ones, so its queue dominates."""
    hosts = list(service_ms)
    load_ms = {h: 0.0 for h in hosts}
    for i in range(n_requests):
        h = hosts[i % len(hosts)]
        load_ms[h] += service_ms[h]
    return max(load_ms.values())


def least_request_makespan(n_requests: int, service_ms: dict[str, float]) -> float:
    """Assign each request to the host that will free up soonest (least
    outstanding TIME) — the effect of LEAST_REQUEST with P2C. A slow host gets
    fewer requests, so no single queue dominates."""
    load_ms = {h: 0.0 for h in service_ms}
    for _ in range(n_requests):
        h = min(load_ms, key=lambda k: load_ms[k] + service_ms[k])
        load_ms[h] += service_ms[h]
    return max(load_ms.values())


def demo_least_request_beats_round_robin_under_heterogeneous_latency() -> None:
    print("Demo 6: least-request beats round-robin when hosts have uneven latency")
    # One slow host (100ms) among fast ones (10ms).
    service_ms = {"fast-1": 10.0, "fast-2": 10.0, "slow": 100.0}
    rr = round_robin_makespan(30, service_ms)
    lr = least_request_makespan(30, service_ms)
    assert lr < rr, (lr, rr)
    # Round-robin puts 10 requests on the 100ms host -> ~1000ms; least-request
    # sends it far fewer, so the busiest host finishes much sooner.
    print(f"  round-robin makespan={rr:.0f}ms vs least-request={lr:.0f}ms "
          f"(RR overloads the slow host)")


# --- A rejected xDS config keeps the last good state ------------------------
# The silent-failure 3am page: push an invalid config and the mesh does NOT
# error out to you — it keeps serving the LAST GOOD config, so your change does
# nothing and the only signal is a rejected-config counter / staleness metric.

class XdsProxy:
    """Models Envoy validating a pushed xDS config. A VALID config becomes the
    active one; an INVALID config is REJECTED and the proxy keeps running the
    last good state (traffic is never dropped for a bad push)."""

    def __init__(self, initial_config: str):
        self.active_config = initial_config
        self.rejected = 0

    def push(self, new_config: str, *, valid: bool) -> str:
        if valid:
            self.active_config = new_config
        else:
            self.rejected += 1   # update_rejected — the metric you must watch
        return self.active_config


def demo_rejected_xds_config_keeps_last_good_state() -> None:
    print("Demo 7: a rejected xDS config silently keeps the last good state")
    proxy = XdsProxy("routes-v1")
    assert proxy.push("routes-v2", valid=True) == "routes-v2"   # good push applies
    # A malformed push is rejected; the proxy keeps serving routes-v2, not v3.
    active = proxy.push("routes-v3-broken", valid=False)
    assert active == "routes-v2", active
    assert proxy.rejected == 1
    print("  bad push rejected -> still serving 'routes-v2'; your change did NOTHING")
    print("     -> watch update_rejected / config staleness or you won't notice")


def main() -> None:
    print("Day 17 — Envoy & the Service Mesh (in-process simulation)")
    print("=" * 74)
    demo_retry_masks_transient_failure(); print()
    demo_outlier_ejection(); print()
    demo_circuit_breaker_fails_fast(); print()
    demo_retry_amplification_across_hops(); print()
    demo_outlier_detection_ejects_a_bad_host(); print()
    demo_least_request_beats_round_robin_under_heterogeneous_latency(); print()
    demo_rejected_xds_config_keeps_last_good_state()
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
#   (Envoys) carries traffic, the CONTROL PLANE (istiod) compiles intent to xDS
#   (LDS/RDS/CDS/EDS, or ADS on one stream) and carries none. Envoy's named
#   objects are LISTENER -> FILTER CHAIN -> ROUTE -> CLUSTER -> ENDPOINT.
# - "Circuit breaking" in Envoy is really connection/request LIMITS
#   (max_connections, max_pending_requests, max_requests) that fail fast; the
#   thing that EJECTS a bad host is OUTLIER DETECTION, a separate mechanism.
# - Retries amplify outages: load grows as retries^hops (3 hops x 3 attempts =
#   27x). Use retry BUDGETS, retry only idempotent requests on specific
#   conditions, and never retry at multiple layers.
# - ROUND_ROBIN overloads a slow host; LEAST_REQUEST with P2C steers around it;
#   RING_HASH/MAGLEV give session affinity and cache locality.
# - The sidecar TAX is real: an extra userspace hop each way (tens-hundreds of us
#   plus TLS) and CPU/memory per Pod — a meaningful bill fraction at high RPS.
#   Ambient/eBPF modes reduce it. A rejected xDS config silently keeps the LAST
#   GOOD state, so watch update_rejected / config staleness — that's the 3am page.
# - API GATEWAY (north-south, edge) vs SERVICE MESH (east-west, internal): often
#   both. Don't add a mesh to a handful of services or a low-latency path, and
#   don't expect reliability "for free" — the mesh only gives you the knobs.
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
# - Envoy docs, "xDS REST and gRPC protocol" — LDS/RDS/CDS/EDS and ADS,
#   how a control plane pushes config dynamically with no restart —
#   https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol
# - Google SRE Book, "Addressing Cascading Failures" — retry amplification,
#   retry budgets, and why naive retries deepen an outage —
#   https://sre.google/sre-book/addressing-cascading-failures/
# =============================================================================
