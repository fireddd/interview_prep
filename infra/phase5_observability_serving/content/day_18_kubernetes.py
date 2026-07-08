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
You submit DECLARATIVE objects (YAML) to the API server; controllers reconcile.

    Pod         — one or more containers sharing net/storage; the unit scheduled.
    ReplicaSet  — keeps N identical Pods running.
    Deployment  — manages ReplicaSets to do rolling updates/rollbacks.
    Service     — a stable virtual IP + DNS load-balancing across a Pod set.
    (Ingress)   — L7 HTTP routing from outside into Services.

The control plane:
    API server  — the front door; all state read/written here (backed by etcd).
    scheduler   — assigns Pending Pods to nodes by resource requests/constraints.
    controllers — the reconcile loops (Deployment, ReplicaSet, node, ...).
    kubelet     — per-node agent; runs containers, reports status, runs probes.

RECONCILIATION: desired replicas = 5, actual = 3  ->  controller creates 2.
A Pod dies -> actual drops -> controller creates a replacement. There is no
imperative "start 2 servers"; you declare 5 and the loop maintains it.

PROBES (the kubelet runs these):
  - liveness: is it wedged? Fail -> RESTART the container.
  - readiness: can it serve traffic yet? Fail -> remove from Service endpoints
    (no restart). A rolling update only advances as new Pods pass readiness.
  - startup: guards slow-booting apps so liveness doesn't kill them early.

REQUESTS vs LIMITS:
  - request = guaranteed reservation the scheduler uses to place the Pod.
  - limit   = hard cap. Over CPU limit -> throttled. Over MEMORY limit -> OOMKilled.
  Requests too low -> nodes oversubscribed and evictions; too high -> wasted spend.

AUTOSCALING:
  - HPA: scale Pod COUNT on a metric (e.g. target 50% CPU). desired =
    ceil(current_replicas * current_metric / target_metric).
  - VPA: right-size a Pod's requests/limits. Cluster Autoscaler: add/remove NODES.

ROLLING UPDATE: new ReplicaSet scaled up while old scales down, bounded by
maxSurge/maxUnavailable, gated on readiness -> zero-downtime deploy + easy
rollback (just scale the old ReplicaSet back up).

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Many containerized services needing self-healing, rolling deploys, horizontal
  autoscaling, and a uniform deploy/ops substrate across teams and clouds.
- Bin-packing heterogeneous workloads onto shared nodes for utilization.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- A single app or a few services: managed PaaS/serverless (Cloud Run, ECS/Fargate,
  App Runner, Heroku-likes) gives you deploys + scaling without owning a cluster.
- Tiny teams: K8s is a distributed system you now also operate (upgrades, CNI,
  RBAC, etcd). The complexity tax is real; don't pay it for scale you don't have.
- Ultra-low-latency / specialized hardware pinning where the scheduler and
  network overlay add jitter you can't afford.

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- Pod restarts / CrashLoopBackOff (a failing liveness probe or a crashing app).
- Pending Pods (unschedulable -> insufficient CPU/mem requests, or node pressure).
- OOMKilled count & CPU throttling (limits set wrong).
- Node conditions: MemoryPressure/DiskPressure/PIDPressure; node NotReady.
- Deployment rollout status & readiness (a stuck rollout = new Pods never ready).
- HPA activity: current vs desired replicas, and whether it's hitting min/max.
- Control plane: API server latency/errors, etcd health & fsync latency,
  scheduler scheduling latency.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
- "How does K8s keep 5 replicas alive?" A controller reconciles desired vs actual
  in a loop; a dead Pod lowers actual, so it creates a replacement.
- "Liveness vs readiness?" Liveness failure restarts; readiness failure only
  pulls the Pod out of the Service until it's ready (and gates rollouts).
- "requests vs limits / why was my Pod OOMKilled?" It exceeded its memory LIMIT;
  the request is just the scheduling reservation.
- "How does HPA decide?" desired = ceil(replicas * currentMetric / targetMetric),
  clamped to [min,max], with stabilization to avoid flapping.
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


def main() -> None:
    print("Day 18 — Kubernetes Essentials (in-process simulation)")
    print("=" * 74)
    demo_reconciliation_self_heals(); print()
    demo_hpa_scales_on_load(); print()
    demo_readiness_gates_rollout()
    print("\nHow the real system differs: real K8s runs the API server + etcd +")
    print("scheduler + kubelets across nodes, with container runtimes, a CNI network")
    print("overlay, and dozens of controllers — here we model only the core loops.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Kubernetes is RECONCILIATION: controllers loop, driving actual state toward
#   declared desired state. Declare 5 replicas; the loop maintains 5, self-healing
#   dead Pods. This is why K8s is "declarative", not imperative.
# - LIVENESS failure restarts a container; READINESS failure only removes it from
#   the Service (and gates rolling updates) — mixing them up causes outages.
# - request = scheduling reservation; limit = hard cap. Over the MEMORY limit ->
#   OOMKilled; over CPU -> throttled. Getting these wrong shows up as Pending Pods
#   or CrashLoop/OOM in monitoring.
# - HPA: desired = ceil(replicas * current/target), clamped to [min,max]. Watch
#   Pod restarts, Pending Pods, OOMKills, node pressure, and rollout readiness.
# - Don't run K8s for a handful of services — managed PaaS/serverless is simpler;
#   the cluster is one more distributed system you must operate.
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
#   bound to nodes by requests and constraints —
#   https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/
# - Verma et al., "Large-scale cluster management at Google with
#   Borg" (2015, EuroSys) — requests/limits and bin-packing at scale —
#   https://research.google/pubs/pub43438/
# =============================================================================
