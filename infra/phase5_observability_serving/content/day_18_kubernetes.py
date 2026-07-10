"""
=============================================================================
Day 18 — Kubernetes Essentials: Reconciliation, Probes, Autoscaling
=============================================================================

Probed at: Google (K8s' origin), Uber, Netflix, Amazon, Stripe, Databricks,
DoorDash, Airbnb.

Kubernetes orchestrates containers across a cluster. The single idea that
explains almost everything: it is a set of CONTROL LOOPS that continuously drive
ACTUAL state toward your DECLARED DESIRED state. This file is an IN-PROCESS
SIMULATION of that reconciliation loop, readiness-gated rollouts, and HPA
autoscaling — the mechanisms interviewers test, not `kubectl` trivia.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
The single idea that explains ALL of Kubernetes: the control plane is a set of
CONTROLLERS running a RECONCILIATION LOOP that continuously compares the DESIRED
state (what you declared, stored in etcd) against the OBSERVED state (what is
actually running) and takes whatever action closes the gap. Nothing is
imperative. You never tell Kubernetes "start two more servers"; you declare "I
want 5" and a controller notices there are only 3 and creates 2. This is
LEVEL-TRIGGERED reconciliation, not EDGE-TRIGGERED commands: the controller acts
on the current diff, not on a stream of events, so a missed event or a duplicate
event cannot corrupt state — the next reconcile pass recomputes from scratch and
converges. Replaying the same desired state is a no-op. Get this one idea and
probes, rollouts, autoscaling, and self-healing all fall out of it.

What `kubectl apply` actually does, step by step:
  1. The client sends your object (YAML/JSON) to the API SERVER over HTTPS.
  2. The API server authenticates you, runs ADMISSION controllers (mutating then
     validating webhooks), validates the schema, and writes the object to etcd.
     The API server is the ONLY component that talks to etcd.
  3. etcd persists it (a Raft-replicated key-value store — the same consensus
     store covered in Day 09; a slow etcd is a slow cluster).
  4. A controller WATCHing that object type sees the new/changed object, compares
     desired vs observed, and acts — e.g. the Deployment controller creates a
     ReplicaSet, the ReplicaSet controller creates Pods.
  5. The SCHEDULER sees a Pod with no node assigned. It picks a node in two
     phases: FILTER (which nodes can fit this Pod: enough allocatable CPU/mem,
     node selectors, taints/tolerations, affinity) then SCORE (rank the
     survivors: spread, least-loaded, image locality), and binds the Pod to the
     winner by writing that binding back through the API server.
  6. The KUBELET on that node sees a Pod bound to it, pulls images, tells the
     container runtime (containerd/CRI-O) to start containers, runs the probes,
     and reports status back up. kube-proxy / the CNI plugin program the network
     so a Service's virtual IP load-balances to the current Pod IPs (via iptables
     or eBPF).

Core objects:
    Pod         — one or more containers sharing net/storage; the unit scheduled.
    ReplicaSet  — keeps N identical Pods running.
    Deployment  — manages ReplicaSets to do rolling updates/rollbacks
                  (Deployment -> ReplicaSet -> Pod is one controller chain).
    Service     — a stable virtual IP + DNS load-balancing across a Pod set.
    (Ingress)   — L7 HTTP routing from outside into Services.

Control-plane components:
    API server        — front door; auth, admission, validation; only writer of etcd.
    etcd              — the Raft key-value store holding all cluster state (Day 09).
    scheduler         — binds Pending Pods to nodes by filter-then-score.
    controller-manager— the reconcile loops (Deployment, ReplicaSet, node, ...).
    kubelet           — per-node agent; starts containers, runs probes, reports status.
    kube-proxy / CNI  — Service VIP -> Pod IPs via iptables or eBPF.

THE THREE PROBES (constantly confused — the confusion causes outages):
  - LIVENESS: "is the process wedged?" Failing it RESTARTS the container. Use it
    ONLY for genuine deadlock. A liveness probe that fails under load creates a
    RESTART STORM — see the cascade pathology below. When in doubt, don't add one.
  - READINESS: "can this Pod serve traffic right now?" Failing it REMOVES the Pod
    from the Service endpoints but does NOT restart it. This is the probe that
    matters for rollouts (a new Pod joins traffic only once it is ready) and for
    SHEDDING LOAD (an overloaded Pod can fail readiness, drop out of rotation,
    recover, and rejoin — no restart).
  - STARTUP: suspends the liveness and readiness probes until the app has booted.
    It is the fix for a slow-starting app (large JVM warmup, cache preload) that
    a liveness probe would otherwise kill before it ever comes up.

REQUESTS vs LIMITS (two different jobs):
  - requests drive SCHEDULING: the scheduler only places a Pod on a node with
    enough UNRESERVED request capacity, and requests set the Pod's QoS class.
  - limits drive ENFORCEMENT at runtime: a CPU limit THROTTLES via the Linux CFS
    quota; a MEMORY limit OOM-KILLS, because memory is incompressible — the
    kernel cannot "throttle" RAM, so it kills the container.
  - QoS classes decide EVICTION ORDER under node pressure:
      Guaranteed  (requests == limits on every resource)  — evicted last.
      Burstable   (has requests, but < limits)             — evicted next.
      BestEffort  (no requests/limits at all)              — evicted first.

AUTOSCALING:
  - HPA: scale Pod COUNT on a metric (e.g. target 50% CPU). desired =
    ceil(current_replicas * current_metric / target_metric), clamped and
    stabilized to avoid flapping.
  - VPA: right-size a Pod's requests/limits. Cluster Autoscaler: add/remove NODES.

ROLLING UPDATE: the new ReplicaSet scales up while the old scales down, bounded
by maxSurge (how many EXTRA Pods above desired during the roll) and
maxUnavailable (how many below desired), and GATED on readiness — a new Pod
counts as "available" only once its readiness probe passes. The trap: if the new
version's readiness probe is wrong (say it always returns 200 even when the app
is broken), the rollout reports SUCCESS while every new Pod is actually dead, and
you have rolled a working service straight into an outage. Rollback is just
scaling the old ReplicaSet back up — the Deployment keeps its revision history.

THE NAMED PATHOLOGIES (classic interview material):
  * CPU LIMITS CAUSE THROTTLING, NOT VISIBLE SLOWNESS. CFS enforces a CPU limit
    as a quota per 100ms period. A Pod that bursts above its quota is paused
    until the next period, so p99 latency explodes while average CPU usage looks
    LOW and nothing appears "at 100%". You cannot see it in CPU% — you have to
    look at container_cpu_cfs_throttled_seconds_total. This is why many shops set
    CPU requests but DELIBERATELY set no CPU limit (throttling latency-sensitive
    services is worse than the noisy-neighbour risk it prevents).
  * OOMKilled (exit code 137). A container that touches more memory than its
    memory limit is killed by the kernel OOM killer. Memory is incompressible, so
    unlike CPU there is no throttling option. `kubectl describe pod` shows
    Reason: OOMKilled.
  * CrashLoopBackOff is a SYMPTOM, not a cause — the container keeps exiting and
    the kubelet restarts it with EXPONENTIAL backoff (10s, 20s, 40s, ... capped
    at 5m), which is why a fix can look slow to take effect: the Pod is sitting
    in a backoff delay, not broken.
  * THE LIVENESS CASCADE. Under load a Pod's liveness probe times out, so the
    kubelet RESTARTS it. While it restarts, its share of traffic lands on the
    remaining Pods, pushing THEM over the edge, so their probes fail too, and the
    whole Deployment restarts itself into a cluster-wide outage. The fix is to
    use a READINESS probe (which sheds load without restarting), not a liveness
    probe, for load-related failures.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Many containerized services needing self-healing, rolling deploys, horizontal
  autoscaling, and a uniform deploy/ops substrate across teams and clouds.
- Bin-packing heterogeneous workloads onto shared nodes for utilization.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- A single app on a single VM, or a few services: managed PaaS/serverless (Cloud
  Run, ECS/Fargate, App Runner, Heroku-likes) gives you deploys + scaling without
  owning a cluster.
- Teams without platform capacity: K8s is a distributed system you now also
  operate (control-plane upgrades, CNI, RBAC, etcd backups). The complexity tax
  is real; don't pay it for scale you don't have.
- Stateful databases without a mature OPERATOR. A StatefulSet is not enough for
  failover, backups, and version upgrades; you need an operator that encodes the
  DB's runbook. Honestly, most production databases still do NOT run on K8s —
  managed RDS/Cloud SQL/Spanner is the common answer.
- Latency-critical workloads sensitive to CPU throttling and noisy neighbours:
  the CFS quota and the network overlay add jitter that HFT-style paths can't
  afford. Pin to dedicated nodes, or don't containerize the hot path.

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- Pod restarts & OOMKill count (kube_pod_container_status_restarts_total,
  Reason=OOMKilled) — CrashLoopBackOff is the lagging symptom.
- container_cpu_cfs_throttled_seconds_total — the UNDERRATED one: it is the only
  place you see CPU-limit throttling, because CPU% will look fine.
- Pending Pods & unschedulable reasons (insufficient CPU/mem, taints, no node
  matches affinity) — the leading indicator that the cluster is out of room.
- Node pressure conditions: MemoryPressure / DiskPressure / PIDPressure, and node
  NotReady — these trigger evictions in QoS order.
- etcd request latency and DB size (Day 09) — a slow or bloated etcd slows every
  API call; this is a classic silent cluster-wide degradation.
- API server request latency and 429s (apiserver_request_total, priority-and-
  fairness rejections) — a client hammering the API server throttles everyone.
- Rollout status stuck (a Deployment that never reaches its updated replica count
  = new Pods never pass readiness). This is the 3am page during a deploy.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
- "What actually happens when I `kubectl apply`?" It writes the object to etcd via
  the API server (after auth + admission + validation); a controller then watches
  it and reconciles desired vs observed. apply itself changes nothing directly.
- "Liveness vs readiness — which one sheds load?" READINESS. Failing readiness
  pulls the Pod out of the Service without restarting it, so an overloaded Pod
  can drop out, recover, and rejoin. Liveness RESTARTS, which under load causes a
  cascade. Reach for a liveness probe only for true deadlock.
- "Your Pod's CPU shows 40% but p99 is terrible — why?" CFS throttling against a
  CPU limit: the Pod bursts over its per-100ms quota and is paused until the next
  period. CPU% looks low; the truth is in container_cpu_cfs_throttled_seconds_total.
- "Why was my Pod OOMKilled?" It exceeded its memory LIMIT. Memory is
  incompressible so the kernel kills it (exit 137); the request is only the
  scheduling reservation, not the cap.
- "Why is my Deployment 'successful' but the service is down?" The new version's
  readiness probe is wrong — it reports ready when the app is broken, so the
  rollout advances and replaces every healthy Pod with a dead one.
- "How does HPA decide?" desired = ceil(replicas * currentMetric / targetMetric),
  clamped to [min,max], with stabilization to avoid flapping.
- (Misconception) "requests reserve CPU the Pod is guaranteed to get." No — the
  request is what the SCHEDULER reserves for placement and QoS; the LIMIT is the
  runtime cap. A Pod can burst above its request up to its limit if the node has
  spare CPU, and is throttled only at the limit.
=============================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass


# --- Reconciliation loop ----------------------------------------------------

class ReplicaSetController:
    """Drives actual Pod count toward the declared desired count."""

    def __init__(self, desired: int):
        self.desired = desired
        self.pods: list[str] = []
        self._seq = 0

    def reconcile(self) -> int:
        """One reconcile pass. Returns the net change in pod count."""
        before = len(self.pods)
        while len(self.pods) < self.desired:           # scale up
            self._seq += 1
            self.pods.append(f"pod-{self._seq}")
        while len(self.pods) > self.desired:           # scale down
            self.pods.pop()
        return len(self.pods) - before

    def kill(self, name: str) -> None:
        """Simulate a Pod dying between reconciles."""
        self.pods.remove(name)


# --- Horizontal Pod Autoscaler ----------------------------------------------

def hpa_desired_replicas(current_replicas: int, current_metric: float,
                         target_metric: float, *, min_r: int = 1,
                         max_r: int = 10) -> int:
    """The real HPA formula: ceil(replicas * current/target), clamped."""
    if target_metric <= 0:
        raise ValueError("target metric must be positive")
    raw = math.ceil(current_replicas * (current_metric / target_metric))
    return max(min_r, min(max_r, raw))


# --- Readiness-gated rolling update -----------------------------------------

@dataclass
class Pod:
    name: str
    ready: bool = False


def rollout_ready_fraction(pods: list[Pod]) -> float:
    if not pods:
        return 0.0
    return sum(p.ready for p in pods) / len(pods)


# --- Demos ------------------------------------------------------------------

def demo_reconciliation_self_heals() -> None:
    print("Demo 1: the reconcile loop self-heals a dead Pod")
    rs = ReplicaSetController(desired=3)
    rs.reconcile()
    assert len(rs.pods) == 3
    rs.kill(rs.pods[0])                 # a Pod dies
    assert len(rs.pods) == 2
    rs.reconcile()                      # loop notices actual < desired
    assert len(rs.pods) == 3
    print("  desired=3; killed one -> next reconcile recreated it (actual=3)")


def demo_hpa_scales_on_load() -> None:
    print("Demo 2: HPA scales Pod count on a CPU target")
    # 4 replicas at 90% CPU, target 50% -> ceil(4 * 90/50) = ceil(7.2) = 8
    out = hpa_desired_replicas(4, 90.0, 50.0, min_r=1, max_r=10)
    assert out == 8, out
    # Load drops to 20% -> ceil(4 * 20/50) = ceil(1.6) = 2 (scale in)
    assert hpa_desired_replicas(4, 20.0, 50.0) == 2
    # Clamped to max
    assert hpa_desired_replicas(9, 99.0, 50.0, max_r=10) == 10
    print("  90% CPU vs 50% target on 4 pods -> desired 8; 20% -> 2; clamped at max 10")


def demo_readiness_gates_rollout() -> None:
    print("Demo 3: a rollout only advances as new Pods pass readiness")
    new = [Pod("new-1"), Pod("new-2"), Pod("new-3")]
    assert rollout_ready_fraction(new) == 0.0    # none ready -> hold traffic
    new[0].ready = True
    new[1].ready = True
    assert abs(rollout_ready_fraction(new) - 2/3) < 1e-9
    print("  2/3 new pods ready -> Service routes to those; rollout waits for the 3rd")


# --- Level-triggered reconciliation ----------------------------------------
# A controller acts on the current DIFF between desired and observed state, not
# on a stream of events. So it converges from ANY observed state, and replaying
# the same desired state changes nothing (idempotent). This is the whole idea.

def reconcile_to_desired(observed: int, desired: int) -> int:
    """Return the new observed count after ONE reconcile pass. The controller
    reads the current diff and closes it in a single step, whether observed is
    above or below desired. Pure function of (observed, desired)."""
    return desired


def demo_reconciliation_is_level_triggered() -> None:
    print("Demo 4: reconciliation is level-triggered (converges from any state)")
    # From below desired, from above desired, and from an already-correct state:
    assert reconcile_to_desired(observed=3, desired=5) == 5   # scale up
    assert reconcile_to_desired(observed=8, desired=5) == 5   # scale down
    assert reconcile_to_desired(observed=5, desired=5) == 5   # already correct

    # The ReplicaSetController converges no matter how the observed state drifted.
    rs = ReplicaSetController(desired=4)
    rs.reconcile()
    assert len(rs.pods) == 4
    # Replaying the SAME desired state is a no-op: net change 0.
    assert rs.reconcile() == 0, "re-applying identical desired state changes nothing"
    # Drift the observed state hard (three Pods vanish), then one pass converges.
    for name in list(rs.pods)[:3]:
        rs.kill(name)
    assert len(rs.pods) == 1
    assert rs.reconcile() == 3, "one pass recreates exactly the missing 3"
    assert len(rs.pods) == 4
    print("  converges up, down, and from drift; re-applying same state = no-op")


# --- Probes: readiness sheds traffic, liveness restarts ---------------------

@dataclass
class ProbedPod:
    """A Pod the kubelet probes. Readiness gates Service membership; liveness
    gates restarts. Kept separate on purpose — conflating them causes outages."""
    name: str
    liveness_ok: bool = True
    readiness_ok: bool = True
    restarts: int = 0
    in_endpoints: bool = True


def apply_readiness(pods: list[ProbedPod]) -> list[str]:
    """Readiness failure REMOVES a Pod from Service endpoints; no restart.
    Returns the names still receiving traffic."""
    for p in pods:
        p.in_endpoints = p.readiness_ok
    return [p.name for p in pods if p.in_endpoints]


def apply_liveness(pods: list[ProbedPod]) -> None:
    """Liveness failure RESTARTS the container (increments the restart counter);
    it does NOT touch Service endpoints. The restart clears the wedge in this
    model."""
    for p in pods:
        if not p.liveness_ok:
            p.restarts += 1
            p.liveness_ok = True  # restart cleared the deadlock (model)


def demo_readiness_sheds_traffic_liveness_restarts() -> None:
    print("Demo 5: readiness pulls a Pod from traffic; liveness restarts it")
    pods = [ProbedPod("p1"), ProbedPod("p2"), ProbedPod("p3")]

    # p2 fails READINESS: it leaves the endpoints but is NOT restarted.
    pods[1].readiness_ok = False
    serving = apply_readiness(pods)
    apply_liveness(pods)
    assert serving == ["p1", "p3"], serving
    assert pods[1].restarts == 0, "readiness failure must NOT restart the Pod"

    # p3 fails LIVENESS: it IS restarted but stays in the endpoints (still ready).
    pods[2].liveness_ok = False
    apply_liveness(pods)
    serving = apply_readiness(pods)
    assert pods[2].restarts == 1, "liveness failure restarts the container"
    assert "p3" in serving, "liveness does not remove a still-ready Pod from traffic"
    print("  readiness=False -> out of endpoints, 0 restarts; liveness=False -> restart")


# --- CPU limits: CFS throttling hurts p99 at low average utilization --------
# CFS enforces a CPU limit as a quota per 100ms period. A burst above the quota
# is paused until the next period, so latency explodes while measured CPU% stays
# low relative to the node. The only signal is throttled-seconds, not CPU%.

@dataclass
class CfsResult:
    avg_node_utilization: float   # cores used / node cores, averaged over the window
    throttled_seconds: float      # container_cpu_cfs_throttled_seconds_total delta
    p99_latency_ms: float


def simulate_cfs_throttling(cpu_limit_cores: float,
                            requests: list[tuple[float, float]],
                            *, node_cores: float = 8.0) -> CfsResult:
    """Model CFS quota throttling. Each request is (want_cores, duration_ms): it
    wants to run at want_cores of parallelism for duration_ms. CFS caps a
    container at cpu_limit_cores, so a request that wants MORE parallelism than
    the limit is STRETCHED — it can only get cpu_limit_cores, so its wall time
    grows to (want_cores / cpu_limit_cores) * duration_ms and the extra is
    throttled time. A request under the limit runs untouched. Returns node
    utilization (looks low, because throttling holds CPU% down), throttled
    seconds (the real signal), and p99 request latency."""
    if cpu_limit_cores <= 0:
        raise ValueError("cpu_limit_cores must be positive")
    latencies: list[float] = []
    throttled_ms = 0.0
    used_cpu_ms = 0.0
    total_wall_ms = 0.0
    for want_cores, duration_ms in requests:
        cpu_ms = want_cores * duration_ms
        effective_cores = min(want_cores, cpu_limit_cores)   # CFS cap
        wall = cpu_ms / effective_cores                      # stretched if capped
        latencies.append(wall)
        throttled_ms += wall - duration_ms                   # 0 if under the limit
        used_cpu_ms += cpu_ms
        total_wall_ms += wall
    avg_util = (used_cpu_ms / total_wall_ms) / node_cores if total_wall_ms else 0.0
    latencies.sort()
    idx = min(len(latencies) - 1, int(len(latencies) * 0.99))
    return CfsResult(avg_node_utilization=avg_util,
                     throttled_seconds=throttled_ms / 1000.0,
                     p99_latency_ms=latencies[idx])


def demo_cpu_throttling_hurts_p99_at_low_average_utilization() -> None:
    print("Demo 6: CPU-limit throttling wrecks p99 while CPU% looks low")
    # Bursty workload: 90 small requests, plus 10 that want to fan out to 4 cores.
    requests = [(0.2, 10.0)] * 90 + [(4.0, 50.0)] * 10   # (want_cores, duration_ms)
    tight = simulate_cfs_throttling(0.5, requests)   # 0.5 core limit: bursts capped
    loose = simulate_cfs_throttling(8.0, requests)   # limit above burst: no throttle

    # The tight limit throttles the bursts: p99 far worse than the unthrottled run...
    assert tight.p99_latency_ms > 2 * loose.p99_latency_ms, (
        tight.p99_latency_ms, loose.p99_latency_ms)
    # ...yet node utilization looks LOW (nothing appears "at 100%")...
    assert tight.avg_node_utilization < 0.15, tight.avg_node_utilization
    # ...and the ONLY signal that catches it is throttled-seconds.
    assert tight.throttled_seconds > 0 and loose.throttled_seconds == 0
    print(f"  tight p99={tight.p99_latency_ms:.0f}ms vs loose {loose.p99_latency_ms:.0f}ms; "
          f"node util={tight.avg_node_utilization:.2%}, throttled={tight.throttled_seconds:.2f}s")


# --- The liveness cascade under load ----------------------------------------
# Under load a Pod's liveness probe times out -> restart -> its traffic lands on
# the survivors -> they exceed capacity too -> whole Deployment restarts into an
# outage. Readiness (shed load, no restart) breaks the loop.

def liveness_cascade(num_pods: int, total_rps: float, capacity_per_pod: float,
                     *, use_liveness_for_overload: bool) -> int:
    """Return how many Pods remain healthy after an overload event. With a
    LIVENESS probe, an overloaded Pod is restarted (removed from rotation),
    concentrating load on the rest and cascading. With READINESS-style load
    shedding, no Pod is restarted, so the fleet stays up (degraded, not dead)."""
    healthy = list(range(num_pods))
    for _ in range(num_pods + 1):
        if not healthy:
            break
        load_per_pod = total_rps / len(healthy)
        overloaded = load_per_pod > capacity_per_pod
        if overloaded and use_liveness_for_overload:
            healthy.pop()   # liveness-killed: restarts, leaves rotation
        else:
            break           # readiness sheds load instead; nobody restarts
    return len(healthy)


def demo_liveness_cascade_under_load() -> None:
    print("Demo 7: a liveness probe under load cascades; readiness does not")
    # 4 Pods, 400 rps, each survives ~90 rps -> initial 100 rps/Pod is over budget.
    dead = liveness_cascade(4, total_rps=400, capacity_per_pod=90,
                            use_liveness_for_overload=True)
    alive = liveness_cascade(4, total_rps=400, capacity_per_pod=90,
                             use_liveness_for_overload=False)
    assert dead == 0, "liveness probe restarts cascade the whole fleet to zero"
    assert alive == 4, "readiness-style shedding keeps all Pods up (degraded)"
    print("  liveness path -> 0 healthy (cascade); readiness path -> 4 (load shed)")


def main() -> None:
    print("Day 18 — Kubernetes Essentials (in-process simulation)")
    print("=" * 74)
    demo_reconciliation_self_heals(); print()
    demo_hpa_scales_on_load(); print()
    demo_readiness_gates_rollout(); print()
    demo_reconciliation_is_level_triggered(); print()
    demo_readiness_sheds_traffic_liveness_restarts(); print()
    demo_cpu_throttling_hurts_p99_at_low_average_utilization(); print()
    demo_liveness_cascade_under_load()
    print("\nHow the real system differs: real K8s runs the API server + etcd +")
    print("scheduler + kubelets across nodes, with container runtimes, a CNI network")
    print("overlay, and dozens of controllers — here we model only the core loops.")
    print("Real CFS throttling, OOM kills, and probe timing happen in the Linux")
    print("kernel and kubelet, not in Python arithmetic.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Kubernetes is LEVEL-TRIGGERED RECONCILIATION: controllers loop over the diff
#   between DESIRED state (etcd) and OBSERVED state, converging from any drift.
#   `kubectl apply` just writes to etcd via the API server; a controller acts.
#   Re-applying the same state is a no-op. This one idea explains everything.
# - LIVENESS failure RESTARTS a container; READINESS failure only removes it from
#   the Service (and gates rollouts). Readiness sheds load; liveness under load
#   CASCADES (restart -> survivors overload -> they restart too). Use liveness
#   only for true deadlock.
# - requests drive SCHEDULING + QoS; limits drive ENFORCEMENT. Over the MEMORY
#   limit -> OOMKilled (exit 137, incompressible, no throttle option); over the
#   CPU limit -> CFS throttling, which wrecks p99 while CPU% looks LOW — the only
#   signal is container_cpu_cfs_throttled_seconds_total. Many shops set no CPU limit.
# - A rollout with a WRONG readiness probe reports SUCCESS while replacing every
#   healthy Pod with a dead one — a "successful" deploy into an outage.
# - HPA: desired = ceil(replicas * current/target), clamped to [min,max]. Watch
#   Pod restarts/OOMKills, throttled-seconds, Pending Pods, node pressure, etcd
#   latency, and stuck rollouts.
# - Don't run K8s for a handful of services, or a stateful DB without a mature
#   operator — managed PaaS/serverless/RDS is simpler; the cluster is one more
#   distributed system you must operate.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Burns, Grant, Oppenheimer, Brewer, Wilkes, "Borg, Omega, and
#   Kubernetes" (2016, ACM Queue) — the lineage and design philosophy
#   behind K8s — https://research.google/pubs/pub44843/
# - Kubernetes docs, "Controllers" — the reconcile control loop
#   (desired vs actual) that is the core idea of this file —
#   https://kubernetes.io/docs/concepts/architecture/controller/
# - Kubernetes docs, "Kubernetes Scheduler" — how Pending Pods get
#   bound to nodes by filter-then-score —
#   https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/
# - Kubernetes docs, "Configure Liveness, Readiness and Startup Probes"
#   — the three probes and why readiness (not liveness) sheds load —
#   https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/
# - Kubernetes docs, "Resource Management / QoS classes" — requests vs
#   limits, CFS throttling, OOMKilled, and eviction order —
#   https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/
# - Verma et al., "Large-scale cluster management at Google with
#   Borg" (2015, EuroSys) — requests/limits and bin-packing at scale —
#   https://research.google/pubs/pub43438/
# =============================================================================
