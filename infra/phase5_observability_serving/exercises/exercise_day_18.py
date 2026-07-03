"""
Exercise — Day 18: Kubernetes essentials

=============================================================================
QUIZ
=============================================================================
Q1. In one sentence, how does Kubernetes keep exactly N replicas running?
Q2. Liveness vs readiness probe — what does each failure DO?
Q3. requests vs limits — which does the scheduler use to place a Pod, and what
    happens if a Pod exceeds its memory limit?
Q4. WHEN NOT to run Kubernetes: name a case and the simpler alternative.
Q5. WHAT TO MONITOR: name two signals that a deploy or the cluster is unhealthy.

--- ANSWERS ---
A1. A controller runs a reconcile loop comparing desired vs actual replica count
    and creates/deletes Pods until they match (self-healing).
A2. Liveness failure RESTARTS the container; readiness failure removes the Pod
    from the Service endpoints (no restart) and pauses a rolling update.
A3. The scheduler places by REQUEST (the reservation). Exceeding the memory LIMIT
    -> the container is OOMKilled; exceeding the CPU limit -> throttled.
A4. A single app or a few services / a small team: use managed PaaS or serverless
    (Cloud Run, ECS/Fargate, App Runner) instead of operating a cluster.
A5. Pod restarts / CrashLoopBackOff, Pending (unschedulable) Pods, OOMKills, node
    MemoryPressure/NotReady, stuck rollouts (new Pods never becoming Ready).

=============================================================================
TASK: implement `hpa_desired` (the real HPA formula, clamped) and `reconcile`
(drive an actual count toward desired). Fill the stubs.
=============================================================================
"""
from __future__ import annotations
import math


def hpa_desired(current_replicas: int, current_metric: float,
                target_metric: float, min_r: int = 1, max_r: int = 10) -> int:
    """desired = ceil(current_replicas * current_metric / target_metric),
    clamped to [min_r, max_r]. Raise ValueError if target_metric <= 0."""
    # TODO(you)
    raise NotImplementedError


def reconcile(actual: int, desired: int) -> int:
    """Return the new actual count after one reconcile pass (moves fully to
    desired in one step for a ReplicaSet)."""
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================
def _hpa_desired(current_replicas, current_metric, target_metric,
                 min_r=1, max_r=10):
    if target_metric <= 0:
        raise ValueError("target must be positive")
    raw = math.ceil(current_replicas * (current_metric / target_metric))
    return max(min_r, min(max_r, raw))


def _reconcile(actual, desired):
    return desired


# =============================================================================
# TESTS
# =============================================================================
def tests() -> None:
    assert _hpa_desired(4, 90.0, 50.0) == 8      # ceil(7.2)
    assert _hpa_desired(4, 20.0, 50.0) == 2      # ceil(1.6)
    assert _hpa_desired(9, 99.0, 50.0, max_r=10) == 10   # clamp high
    assert _hpa_desired(1, 1.0, 50.0, min_r=1) == 1      # clamp low
    try:
        _hpa_desired(3, 1.0, 0.0)
        assert False, "target<=0 must raise"
    except ValueError:
        pass
    assert _reconcile(3, 5) == 5
    assert _reconcile(7, 5) == 5

    for arg in [(4, 90.0, 50.0)]:
        try:
            assert hpa_desired(*arg) == _hpa_desired(*arg)
        except NotImplementedError:
            pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
