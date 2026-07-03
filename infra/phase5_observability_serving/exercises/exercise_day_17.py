"""
Exercise — Day 17: Envoy & the service mesh

=============================================================================
QUIZ
=============================================================================
Q1. Data plane vs control plane in a mesh — which one carries request traffic?
Q2. Circuit breaking vs outlier detection — what does each protect against?
Q3. API gateway vs service mesh — north-south vs east-west; when do you want each?
Q4. WHEN NOT to add a mesh: name a situation where a sidecar mesh is the wrong call
    and what you'd do instead.
Q5. WHAT TO MONITOR: name the mesh signal that silently blackholes traffic if you
    ignore it.

--- ANSWERS ---
A1. The DATA PLANE (the Envoy sidecars) carries traffic; the CONTROL PLANE
    (e.g. Istiod) only configures the proxies via xDS and carries no request bytes.
A2. Circuit breaking caps concurrent load to a cluster and fails fast (protects
    against overload/queue-death); outlier detection ejects a single bad host from
    the LB pool (protects against one sick instance dragging down success rate).
A3. Gateway = edge/ingress, client<->system (north-south); mesh = service<->service
    internal (east-west). Small systems often just need a gateway; add a mesh when
    you have many internal services needing uniform mTLS/retries/telemetry.
A4. A handful of services, a small team, or a latency-critical path: the sidecar
    hops + operational weight aren't worth it. Use a library or just an API gateway.
A5. Expiring mTLS certificates (and stale/failed xDS config pushes) — an expired
    cert silently drops traffic; monitor cert expiry and config push staleness.

=============================================================================
TASK: implement `retry_budget_ok` — enforce that retries can't exceed a budget
(a fraction of total requests), so a sick upstream can't trigger a retry storm.
=============================================================================
"""
from __future__ import annotations


def retry_budget_ok(total_requests: int, retries_so_far: int,
                    budget_ratio: float = 0.2, min_retries: int = 3) -> bool:
    """Return True if issuing ONE more retry stays within budget.

    Allowed retries = max(min_retries, floor(total_requests * budget_ratio)).
    (Envoy's retry budget prevents retries from amplifying an outage.)
    """
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================
import math


def _retry_budget_ok(total_requests, retries_so_far, budget_ratio=0.2,
                     min_retries=3):
    allowed = max(min_retries, math.floor(total_requests * budget_ratio))
    return retries_so_far < allowed


# =============================================================================
# TESTS
# =============================================================================
def tests() -> None:
    # 1000 requests, 20% budget -> 200 retries allowed.
    assert _retry_budget_ok(1000, 199) is True
    assert _retry_budget_ok(1000, 200) is False
    # Tiny traffic: floor(5*0.2)=1, but min_retries=3 floor applies.
    assert _retry_budget_ok(5, 2) is True
    assert _retry_budget_ok(5, 3) is False

    for arg in [(1000, 199), (1000, 200)]:
        try:
            assert retry_budget_ok(*arg) == _retry_budget_ok(*arg)
        except NotImplementedError:
            pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
