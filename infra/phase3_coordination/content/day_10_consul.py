"""
=============================================================================
Day 10 — HashiCorp Consul (Service Discovery, Health Checks, Gossip)
=============================================================================

Probed at: HashiCorp-style infra roles, Uber, Stripe, Amazon, Datadog, Cloudflare.

Consul is a service networking stack: SERVICE DISCOVERY + HEALTH CHECKING, a
consistent KV store, a SERF/GOSSIP membership + failure-detection layer, a
DNS/HTTP interface, and a service mesh (Connect) with mTLS. The mental split to
carry into an interview: Consul does DISCOVERY ("where is service X and is it
healthy?") on top of gossip, while its KV/coordination uses Raft — it is BOTH a
discovery tool and a coordination store, which is exactly the contrast question.

Python cannot run real Consul agents, so below is an IN-PROCESS SIMULATION of a
service registry with health-check-driven deregistration and a gossip failure
detector. It is a MODEL — real Consul gossips over UDP/TCP with SWIM and stores
the catalog behind Raft.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
Architecture — AGENTS everywhere, SERVERS for consensus:
  - Every node runs a Consul AGENT. Agents are CLIENTS (most nodes) or SERVERS
    (3 or 5, forming the Raft quorum that holds the catalog + KV).
  - A service instance REGISTERS with its local agent (name, address, port, and
    one or more HEALTH CHECKS). The agent forwards registration to the servers.

  [app]+[consul client agent] --gossip--> ... --gossip--> [consul SERVER x3 (Raft)]
     |  local health checks                                     catalog + KV + ACLs

Health checks & discovery:
  - A check can be an HTTP/TCP/gRPC probe, a script, or a TTL check the service
    self-reports. Status is passing / warning / critical.
  - DISCOVERY returns only instances whose checks are PASSING. Query via DNS
    (web.service.consul) or HTTP (/v1/health/service/web?passing). A critical
    instance is excluded from results; after a grace period Consul can
    DEREGISTER it entirely. This is the core value: clients never get pointed at
    a dead backend.

SERF / GOSSIP membership (the SWIM protocol) — the failure detector:
  - Agents form a cluster via a GOSSIP protocol (Serf, based on SWIM). Each agent
    periodically PINGs a random peer. If no ack, it asks K other peers to ping
    that node indirectly (to rule out a local network blip). Still no ack =>
    mark the node SUSPECT, gossip that suspicion; if unrefuted, mark it FAILED.
  - Membership changes and failures propagate epidemically (each round doubles
    the informed set), so a 1000-node cluster learns of a failure in O(log N)
    rounds without any central heartbeat collector. This is SCALABLE liveness —
    distinct from the Raft health of the servers.
  - Two pools: a LAN gossip pool per datacenter, a WAN gossip pool linking
    datacenters for federation.

KV & coordination:
  - The KV store lives behind Raft on the servers => linearizable, watchable
    (blocking queries), supports CAS and sessions. Sessions + KV give distributed
    LOCKS and LEADER ELECTION (consul lock / leader election), analogous to
    ZooKeeper ephemerals and etcd leases.

Service mesh (Connect):
  - Sidecar proxies (Envoy) get identity-based mTLS certificates from Consul and
    enforce INTENTIONS (service-to-service authz: "web may talk to db"). Traffic
    is encrypted and authorized by service identity, not IP.

DNS/HTTP interface:
  - The killer ergonomics: any app can resolve web.service.consul via plain DNS
    and get only healthy instances — zero client library required.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- SERVICE DISCOVERY across many services/instances where you want health-aware
  routing via DNS or HTTP without baking a client library into every app.
- DYNAMIC INFRASTRUCTURE (autoscaling groups, ephemeral VMs/containers) where
  instances come and go and you need automatic registration + failure removal.
- MULTI-DATACENTER / hybrid-cloud service networking (WAN gossip federation) and
  a SERVICE MESH with mTLS + intentions when you're not all-in on Kubernetes.
- A general CONFIG/KV store with watches and locks alongside discovery, so you
  don't run a separate ZooKeeper/etcd just for coordination.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- On pure KUBERNETES where the built-in Service/Endpoints + kube-dns/CoreDNS
  already do discovery and etcd already holds state. Consul is redundant unless
  you specifically want its mesh or multi-cluster/multi-runtime discovery.
- As a strongly-consistent DATABASE or high-throughput KV. The KV is Raft-backed
  (same quota/latency caveats as etcd); it's for config and coordination, not app
  data. Use a real datastore.
- If you only need LEADER ELECTION / LOCKS for one system: etcd (Day 09) or
  ZooKeeper (Day 08) are lighter to reason about than standing up the whole
  Consul discovery/mesh stack.
- For DISCOVERY, gossip gives you eventually-consistent membership — a just-failed
  node may briefly still appear until suspicion propagates. If you need instant,
  strongly-consistent membership, that's a different (and more expensive) tool.
- The mesh (Connect + Envoy sidecars) is real operational weight; don't adopt it
  for a handful of services where simple DNS discovery suffices.

DISCOVERY vs COORDINATION vs CONFIG (the framing they want):
  - DISCOVERY  = "where is a healthy instance of service X?" -> Consul catalog +
                 health + DNS. Eventually consistent, gossip-scaled, health-aware.
  - COORDINATION = "who is the leader / who holds the lock?" -> strong consensus
                 (Consul KV+sessions on Raft, etcd, or ZooKeeper). Linearizable.
  - CONFIG     = "what is the current value of flag Y?" -> a watchable KV (Consul
                 KV, etcd) read consistently across the fleet.
  Consul spans all three; ZooKeeper/etcd focus on coordination+config, not
  health-checked discovery/DNS.

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- RAFT LEADER health on the servers (consul.raft.leader.lastContact,
  consul.raft.state.leader / .candidate, leader elections): no server leader =>
  no catalog/KV writes, registrations stall. Same 3am page as etcd's has-leader.
- SERF / GOSSIP health (consul.serf.member.failed / .join, memberlist health
  score, consul.serf.queue.*): a rising failed count or degraded health score =>
  the failure detector is flapping (network loss, overloaded agents) and you'll
  get FALSE deregistrations that pull healthy instances out of discovery.
- HEALTH CHECK status distribution (# passing vs warning vs CRITICAL per service):
  a spike in critical checks is the early warning that a service is degrading and
  about to be removed from DNS results. Alert before it's fully deregistered.
- DNS / catalog query latency and rate (consul.dns.domain_query,
  consul.catalog.service.query): discovery is on the hot path of every RPC; slow
  lookups add latency to every request in the mesh.
- KV apply / commit latency and Raft commitTime (consul.raft.commitTime,
  consul.kv.apply): the coordination-store equivalent of etcd's proposal latency.
- AUTOPILOT / server count vs quorum, and (for mesh) Connect cert issuance
  errors + intention denials as security/health signals.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How does Consul detect that a node has failed?"
A: Serf gossip (SWIM). Agents periodically ping a random peer; on no ack they ask
   K peers for an indirect ping (to rule out a local blip); still nothing => mark
   SUSPECT and gossip it; if unrefuted, mark FAILED. Failure info spreads
   epidemically in O(log N) rounds — no central heartbeat collector, so it scales
   to thousands of nodes. Separately, per-service HEALTH CHECKS decide discovery
   eligibility.

Q: "Consul vs etcd vs ZooKeeper — when each?"
A: All three do strong coordination (Raft/Raft/ZAB) with KV, locks, and leader
   election. Consul ADDS health-checked service discovery, DNS/HTTP interface,
   gossip membership, and a service mesh — reach for it when DISCOVERY and multi-
   runtime/multi-DC networking are the problem. etcd for K8s-native/greenfield
   coordination; ZooKeeper if you already run Kafka/HBase/Hadoop.

Q: "Why gossip for membership instead of everyone heartbeating the servers?"
A: Central heartbeating is O(N) load on the servers and a bottleneck at scale.
   Gossip distributes detection: each node checks a few peers, information spreads
   epidemically, and the servers aren't a chokepoint. It trades instant knowledge
   for eventual, scalable knowledge.

Q: "A healthy service briefly disappeared from discovery during a network blip —
   why, and how do you tune it?"
A: A transient partition made gossip miss acks and flip the node to suspect/failed,
   or a flaky health check went critical, so discovery excluded it. Tune the
   check interval/timeout and deregister_critical_service_after grace, use indirect
   probes (SWIM already does), and prefer warning over hard-critical for blips.

Q: "How does the service mesh authorize service-to-service calls?"
A: Connect issues each service an mTLS identity certificate; sidecar proxies
   (Envoy) mutually authenticate, and INTENTIONS (allow/deny by service name)
   authorize the call — identity-based, not IP-based, so it survives IP churn.

=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a MODEL of Consul — not the real agents/SWIM/Raft)
# =============================================================================
#
# Two mechanisms modeled, both asked about:
#   1) A SERVICE CATALOG with per-instance HEALTH CHECKS. Discovery returns only
#      passing instances; a check that stays critical past a grace period gets the
#      instance DEREGISTERED.
#   2) A GOSSIP failure detector (SWIM-ish): direct ping -> indirect ping via K
#      peers -> suspect -> failed, with epidemic spread of the verdict.
# Time is an injected logical clock (no real timers/network/UDP).


HealthStatus = str  # "passing" | "warning" | "critical"


@dataclass
class HealthCheck:
    """A check on one service instance. In real Consul this is an HTTP/TCP/TTL
    probe; here we set the status directly and track how long it's been critical.
    """
    check_id: str
    status: HealthStatus = "passing"
    critical_since: Optional[float] = None    # logical time it went critical


@dataclass
class ServiceInstance:
    service: str
    instance_id: str
    address: str
    port: int
    checks: list[HealthCheck] = field(default_factory=list)

    def aggregate_status(self) -> HealthStatus:
        """Worst check wins — Consul's health-of-instance rollup."""
        statuses = [c.status for c in self.checks] or ["passing"]
        if "critical" in statuses:
            return "critical"
        if "warning" in statuses:
            return "warning"
        return "passing"


class ServiceCatalog:
    """Consul's catalog + health, modeled. Registration, health-aware discovery,
    and grace-period deregistration of instances stuck critical.
    """

    def __init__(self, deregister_after: float = 30.0) -> None:
        self._instances: dict[str, ServiceInstance] = {}      # instance_id -> inst
        self._deregister_after = deregister_after
        self._clock = 0.0

    # -- registration --------------------------------------------------------

    def register(self, inst: ServiceInstance) -> None:
        self._instances[inst.instance_id] = inst

    def deregister(self, instance_id: str) -> None:
        self._instances.pop(instance_id, None)

    # -- health check updates ------------------------------------------------

    def set_check(self, instance_id: str, check_id: str,
                  status: HealthStatus) -> None:
        inst = self._instances[instance_id]
        for c in inst.checks:
            if c.check_id == check_id:
                if status == "critical" and c.status != "critical":
                    c.critical_since = self._clock       # start the grace timer
                elif status != "critical":
                    c.critical_since = None              # recovered -> reset timer
                c.status = status
                return
        raise KeyError(f"no check {check_id} on {instance_id}")

    # -- discovery (health-aware) --------------------------------------------

    def discover(self, service: str, only_passing: bool = True) -> list[ServiceInstance]:
        """Return instances of `service`. With only_passing (the default and the
        common case), critical/warning instances are excluded — clients never get
        pointed at an unhealthy backend."""
        out = []
        for inst in self._instances.values():
            if inst.service != service:
                continue
            if only_passing and inst.aggregate_status() != "passing":
                continue
            out.append(inst)
        return sorted(out, key=lambda i: i.instance_id)

    # -- time / reaping ------------------------------------------------------

    def advance_clock(self, seconds: float) -> list[str]:
        """Advance logical time and DEREGISTER instances whose check has been
        critical longer than the grace period (deregister_critical_service_after).
        Returns the deregistered instance ids."""
        self._clock += seconds
        doomed = []
        for inst in list(self._instances.values()):
            for c in inst.checks:
                if (c.status == "critical" and c.critical_since is not None
                        and self._clock - c.critical_since >= self._deregister_after):
                    doomed.append(inst.instance_id)
                    break
        for iid in doomed:
            self.deregister(iid)
        return doomed


# =============================================================================
# GOSSIP FAILURE DETECTOR  (SWIM-ish)
# =============================================================================

class GossipCluster:
    """A model of Serf/SWIM membership. Nodes are alive/suspect/failed. A ping
    round probes a target directly; on failure, K peers probe it indirectly; a
    node with no successful direct/indirect ack becomes SUSPECT then FAILED, and
    the verdict spreads to all members (epidemic gossip, modeled as immediate
    propagation of the agreed state)."""

    def __init__(self, node_ids: list[str], indirect_k: int = 2) -> None:
        self.state: dict[str, str] = {nid: "alive" for nid in node_ids}
        self._reachable: dict[str, bool] = {nid: True for nid in node_ids}
        self._indirect_k = indirect_k

    def partition(self, node_id: str) -> None:
        """Make a node unreachable to pings (network partition / crash)."""
        self._reachable[node_id] = False

    def heal(self, node_id: str) -> None:
        self._reachable[node_id] = True

    def _direct_ping(self, target: str) -> bool:
        return self._reachable[target]

    def _indirect_ping(self, target: str, helpers: list[str]) -> bool:
        # Any live helper that can reach the target rescues it (rules out a blip
        # local to the prober). Here reachability is global, so this models the
        # protocol shape rather than distinct network paths.
        for h in helpers:
            if self.state[h] == "alive" and self._direct_ping(target):
                return True
        return False

    def probe(self, prober: str, target: str) -> str:
        """One SWIM probe cycle prober->target. Updates and gossips the verdict.
        Returns the target's resulting state."""
        if self._direct_ping(target):
            new = "alive"
        else:
            helpers = [n for n in self.state
                       if n not in (prober, target) and self.state[n] == "alive"]
            helpers = helpers[: self._indirect_k]
            if self._indirect_ping(target, helpers):
                new = "alive"
            elif self.state[target] == "suspect":
                new = "failed"           # already suspected, still unreachable
            else:
                new = "suspect"          # first miss -> suspect, not failed
        self.state[target] = new
        return new                        # gossip: all members now agree (modeled)

    def alive_members(self) -> list[str]:
        return sorted(n for n, s in self.state.items() if s == "alive")


# =============================================================================
# DEMOS
# =============================================================================

def _mk_instance(service: str, iid: str, addr: str, port: int) -> ServiceInstance:
    return ServiceInstance(service, iid, addr, port,
                           checks=[HealthCheck(check_id=f"{iid}:http")])


def demo_register_and_discover() -> None:
    """Register three web instances; discovery returns all healthy ones."""
    cat = ServiceCatalog()
    for i in range(3):
        cat.register(_mk_instance("web", f"web-{i}", f"10.0.0.{i}", 8080))
    found = cat.discover("web")
    assert [i.instance_id for i in found] == ["web-0", "web-1", "web-2"]
    assert cat.discover("db") == []                       # unknown service
    print(f"[ok] discovery: 3 healthy web instances -> "
          f"{[i.instance_id for i in found]}")


def demo_unhealthy_excluded_from_discovery() -> None:
    """A critical instance is immediately dropped from passing-only discovery."""
    cat = ServiceCatalog()
    for i in range(3):
        cat.register(_mk_instance("web", f"web-{i}", f"10.0.0.{i}", 8080))
    cat.set_check("web-1", "web-1:http", "critical")
    healthy = [i.instance_id for i in cat.discover("web")]           # passing only
    assert healthy == ["web-0", "web-2"], healthy
    everything = [i.instance_id for i in cat.discover("web", only_passing=False)]
    assert everything == ["web-0", "web-1", "web-2"]                 # still registered
    print(f"[ok] health-aware discovery: critical web-1 excluded -> {healthy}")


def demo_grace_period_deregistration() -> None:
    """A check stuck critical past the grace period gets the instance deregistered;
    a check that recovers in time is spared."""
    cat = ServiceCatalog(deregister_after=30.0)
    cat.register(_mk_instance("web", "web-0", "10.0.0.0", 8080))
    cat.register(_mk_instance("web", "web-1", "10.0.0.1", 8080))

    cat.set_check("web-0", "web-0:http", "critical")     # both go critical
    cat.set_check("web-1", "web-1:http", "critical")
    cat.advance_clock(20)                                # within grace
    cat.set_check("web-1", "web-1:http", "passing")      # web-1 recovers in time
    reaped = cat.advance_clock(15)                       # web-0 now critical 35s
    assert reaped == ["web-0"], reaped
    assert [i.instance_id for i in cat.discover("web", only_passing=False)] == ["web-1"]
    print("[ok] grace-period reap: web-0 (critical > 30s) deregistered, "
          "web-1 recovered and stayed")


def demo_gossip_failure_detection() -> None:
    """SWIM: first missed ping -> suspect, second -> failed; healthy nodes stay."""
    g = GossipCluster(["a", "b", "c", "d"])
    assert g.alive_members() == ["a", "b", "c", "d"]

    g.partition("c")                                     # c becomes unreachable
    assert g.probe("a", "c") == "suspect"                # first miss: suspect
    assert g.probe("b", "c") == "failed"                 # still gone: failed
    assert g.alive_members() == ["a", "b", "d"]
    # A reachable node is confirmed alive by indirect ping even after a blip.
    assert g.probe("a", "b") == "alive"
    print(f"[ok] gossip: c partitioned -> suspect -> failed; live set "
          f"{g.alive_members()}")


def demo_gossip_recovery() -> None:
    """A failed node that comes back is marked alive on the next successful probe."""
    g = GossipCluster(["a", "b", "c"])
    g.partition("c")
    g.probe("a", "c")                                    # suspect
    g.probe("a", "c")                                    # failed
    assert g.state["c"] == "failed"
    g.heal("c")                                          # network restored
    assert g.probe("b", "c") == "alive"                  # rejoin detected
    assert "c" in g.alive_members()
    print("[ok] gossip recovery: healed node c re-detected as alive (rejoin)")


def demo_discovery_plus_gossip() -> None:
    """End-to-end: gossip failure of a node -> operator marks its check critical
    -> discovery stops returning it. Discovery and membership are separate layers
    that together keep traffic off dead backends."""
    cat = ServiceCatalog()
    g = GossipCluster(["host-0", "host-1"])
    for i in range(2):
        cat.register(_mk_instance("api", f"api-{i}", f"10.1.0.{i}", 9000))

    g.partition("host-1")
    g.probe("host-0", "host-1")                          # suspect
    if g.probe("host-0", "host-1") == "failed":          # gossip says host-1 died
        cat.set_check("api-1", "api-1:http", "critical")  # its service goes critical
    healthy = [i.instance_id for i in cat.discover("api")]
    assert healthy == ["api-0"], healthy
    print(f"[ok] integrated: host-1 failed via gossip -> api-1 removed from "
          f"discovery -> {healthy}")


def main() -> None:
    print("=" * 70)
    print("Consul simulation (in-process MODEL — not real agents/SWIM/Raft)")
    print("=" * 70)
    demo_register_and_discover()
    demo_unhealthy_excluded_from_discovery()
    demo_grace_period_deregistration()
    demo_gossip_failure_detection()
    demo_gossip_recovery()
    demo_discovery_plus_gossip()
    print("\n--- How the real system differs -----------------------------------")
    print("Real Consul runs an AGENT on every node; a 3/5-server Raft quorum holds")
    print("the catalog + KV, while SERF gossip (SWIM over UDP/TCP) does scalable")
    print("membership and failure detection that spreads epidemically. Health")
    print("checks are real HTTP/TCP/TTL probes, discovery is served over DNS and")
    print("HTTP, and Connect adds mTLS + intentions via Envoy sidecars. Here time")
    print("is logical and gossip verdicts propagate instantly — the DISCOVERY,")
    print("HEALTH-REAPING, and SWIM state machine are faithful; transport is not.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Consul is a SERVICE-NETWORKING stack, not just a KV: health-checked service
#   discovery (DNS/HTTP), a Raft-backed KV for config/coordination, Serf/gossip
#   membership, and a Connect service mesh (mTLS + intentions). It spans DISCOVERY,
#   COORDINATION, and CONFIG — that trichotomy is the framing interviewers want.
# - Discovery is HEALTH-AWARE: only passing instances are returned, and instances
#   stuck critical past deregister_critical_service_after are removed — clients are
#   never routed to a dead backend.
# - Failure detection is GOSSIP/SWIM: direct ping -> indirect ping via K peers ->
#   suspect -> failed, spreading epidemically in O(log N) rounds. It scales to
#   thousands of nodes with no central heartbeat collector, at the cost of being
#   eventually consistent (brief stale membership during blips).
# - Coordination (KV, locks, leader election via sessions) is Raft on the SERVERS —
#   linearizable, same disk/latency caveats as etcd. Discovery layer (gossip) and
#   coordination layer (Raft) are deliberately separate.
# - Monitor server Raft leader health (no leader = registrations stall), Serf
#   member.failed / health score (flapping => FALSE deregistrations), the critical-
#   check count (early degradation warning), and DNS/KV latency.
# - When NOT: on plain Kubernetes (Service+CoreDNS+etcd already do it), as a real
#   database, or when you only need locks/election (etcd or ZooKeeper are lighter).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Das, Gupta, Motivala, "SWIM: Scalable Weakly-consistent Infection-
#   style Process Group Membership Protocol" (2002, IEEE DSN) — the
#   direct+indirect ping failure detector behind Consul's Serf gossip —
#   https://www.cs.cornell.edu/projects/Quicksilver/public_pdfs/SWIM.pdf
# - Consul — Gossip Protocol — how Serf/SWIM does LAN+WAN membership and
#   failure detection, separate from the servers' Raft health —
#   https://developer.hashicorp.com/consul/docs/concept/gossip
# - Consul — Consensus Protocol — the Raft layer on the servers holding
#   the catalog + KV (leader, quorum, commit) for linearizable coordination
#   — https://developer.hashicorp.com/consul/docs/concept/consensus
# - Jepsen: etcd and Consul — the analysis showing Consul "consistent"
#   reads could return stale leader state under partition —
#   https://aphyr.com/posts/316-jepsen-etcd-and-consul
# =============================================================================
