"""
Exercise — Day 10: Consul (service discovery, health checks, gossip)

Asked (in various forms) at: HashiCorp-style infra roles, Uber, Stripe,
Cloudflare, Datadog.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Extend the in-process Consul MODEL (service catalog + health + gossip) with
WEIGHTED, HEALTH-AWARE LOAD BALANCING over discovered instances — the thing a
real client library or DNS SRV weighting does on top of discovery.

You will implement `pick_instance`, a deterministic weighted round-robin selector
that:
  - only ever returns instances that are PASSING (never a critical/warning one),
  - respects a per-instance integer WEIGHT (an instance with weight 3 is returned
    3x as often as weight 1), and
  - is deterministic given a call counter (no randomness), so it's testable.

This mirrors how you'd route across healthy backends: discovery gives you the
passing set, weights bias toward bigger/closer nodes, and unhealthy nodes are
simply never selected.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. How does Consul's gossip (Serf/SWIM) decide a node has FAILED, and why is
    that more scalable than every node heartbeating the servers?
Q2. Distinguish DISCOVERY, COORDINATION, and CONFIG. Which layer of Consul serves
    each, and what consistency does each get?
Q3. Why does health-aware discovery return only PASSING instances, and what is the
    role of deregister_critical_service_after?
Q4. WHEN WOULD YOU NOT reach for Consul, and WHAT WOULD YOU MONITOR to catch its
    worst failure mode? (name the alternative + the metric)
Q5. A healthy instance briefly vanished from discovery during a network blip.
    What most likely happened in the gossip/health layer, and how do you tune it?

--- ANSWERS ---
A1. SWIM: each agent periodically pings a random peer; on no ack it asks K other
    peers to ping that node INDIRECTLY (ruling out a local network blip); if still
    unreachable it marks the node SUSPECT and gossips the suspicion, and if
    unrefuted, FAILED. The verdict spreads epidemically (each round roughly doubles
    who knows) in O(log N) rounds. It's more scalable than central heartbeating
    because no single server collects N heartbeats — detection load is spread
    across the mesh, so it handles thousands of nodes.
A2. DISCOVERY = "where is a healthy instance of service X?" -> catalog + health,
    served over DNS/HTTP, EVENTUALLY consistent (gossip-scaled, health-filtered).
    COORDINATION = "who is leader / who holds the lock?" -> KV + sessions on RAFT,
    LINEARIZABLE. CONFIG = "current value of flag Y?" -> the watchable Raft KV,
    read consistently. Consul spans all three; discovery is the gossip layer,
    coordination/config is the Raft layer.
A3. Routing a client to a critical backend causes failed requests; returning only
    passing instances keeps traffic off known-bad nodes. deregister_critical_
    service_after is the grace period: an instance stuck critical that long is
    fully removed from the catalog (not just filtered), cleaning up crashed nodes
    that will never come back — while tolerating brief blips.
A4. NOT for: plain Kubernetes (Service + CoreDNS + etcd already do discovery), a
    real database / high-throughput KV (Raft-backed, same quota/latency caveats as
    etcd), or when you only need locks/leader election (etcd or ZooKeeper are
    lighter). MONITOR server Raft leader health (no leader => registrations stall,
    the 3am page) and Serf member.failed / memberlist health score — a flapping
    failure detector causes FALSE deregistrations that pull healthy instances out
    of discovery.
A5. A transient partition made gossip miss direct+indirect acks and flip the node
    to suspect/failed, or a flaky health check briefly went critical, so discovery
    excluded it. Tune the check interval/timeout and the deregister grace period,
    rely on indirect probes (SWIM already does this), and prefer 'warning' over a
    hard 'critical' for brief blips so you don't yank a node on one missed probe.

=============================================================================
YOUR IMPLEMENTATION (fill in the stub)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ---- Provided: a trimmed catalog (same model as the content file) ------------

@dataclass
class HealthCheck:
    check_id: str
    status: str = "passing"          # passing | warning | critical


@dataclass
class ServiceInstance:
    service: str
    instance_id: str
    address: str
    port: int
    weight: int = 1
    checks: list[HealthCheck] = field(default_factory=list)

    def aggregate_status(self) -> str:
        statuses = [c.status for c in self.checks] or ["passing"]
        if "critical" in statuses:
            return "critical"
        if "warning" in statuses:
            return "warning"
        return "passing"


class ServiceCatalog:
    def __init__(self) -> None:
        self._instances: dict[str, ServiceInstance] = {}

    def register(self, inst: ServiceInstance) -> None:
        self._instances[inst.instance_id] = inst

    def set_check(self, instance_id: str, check_id: str, status: str) -> None:
        for c in self._instances[instance_id].checks:
            if c.check_id == check_id:
                c.status = status
                return
        raise KeyError(check_id)

    def discover(self, service: str, only_passing: bool = True) -> list[ServiceInstance]:
        out = [i for i in self._instances.values()
               if i.service == service
               and (not only_passing or i.aggregate_status() == "passing")]
        return sorted(out, key=lambda i: i.instance_id)


# ---- YOUR TASK ---------------------------------------------------------------

def pick_instance(catalog: ServiceCatalog, service: str,
                  call_n: int) -> Optional[ServiceInstance]:
    """Deterministic weighted round-robin over the PASSING instances of `service`.

    Build a selection sequence in which each passing instance appears `weight`
    times (in stable instance_id order), then return the element at
    call_n % len(sequence). Return None if no passing instance exists.

    Example: instances A(weight 2), B(weight 1) -> sequence [A, A, B]; call_n
    0,1,2,3 -> A, A, B, A ...
    """
    # TODO(you): discover passing instances, expand by weight, index by call_n.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_pick_instance(catalog, service, call_n):
    passing = catalog.discover(service, only_passing=True)
    sequence: list[ServiceInstance] = []
    for inst in passing:                       # stable id order from discover()
        sequence.extend([inst] * max(1, inst.weight))
    if not sequence:
        return None
    return sequence[call_n % len(sequence)]


# =============================================================================
# TESTS
# =============================================================================

def _mk(service, iid, weight=1):
    return ServiceInstance(service, iid, f"10.0.0.{iid[-1]}", 8080, weight=weight,
                           checks=[HealthCheck(check_id=f"{iid}:http")])


def tests() -> None:
    cat = ServiceCatalog()
    cat.register(_mk("web", "web-0", weight=2))
    cat.register(_mk("web", "web-1", weight=1))

    # weighted RR: sequence is [web-0, web-0, web-1]
    picks = [_ref_pick_instance(cat, "web", n).instance_id for n in range(6)]
    assert picks == ["web-0", "web-0", "web-1", "web-0", "web-0", "web-1"], picks

    # weight ratio holds over a full cycle: web-0 twice as often as web-1
    over = [_ref_pick_instance(cat, "web", n).instance_id for n in range(30)]
    assert over.count("web-0") == 20 and over.count("web-1") == 10

    # unhealthy instance is NEVER selected
    cat.set_check("web-0", "web-0:http", "critical")
    picks2 = {_ref_pick_instance(cat, "web", n).instance_id for n in range(10)}
    assert picks2 == {"web-1"}, "critical web-0 must not be picked"

    # all unhealthy -> None (nothing safe to route to)
    cat.set_check("web-1", "web-1:http", "critical")
    assert _ref_pick_instance(cat, "web", 0) is None

    # unknown service -> None
    assert _ref_pick_instance(cat, "db", 0) is None

    print("All tests passed.")


if __name__ == "__main__":
    tests()
