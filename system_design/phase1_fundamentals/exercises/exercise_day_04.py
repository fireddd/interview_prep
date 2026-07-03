"""
Exercise — Day 4: Availability, Latency & Throughput

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two parts:

(A) TOPOLOGY AVAILABILITY. Given a service that depends on three subsystems in
    SERIES, compute the end-to-end availability. Then show how adding a redundant
    replica of the weakest subsystem (making that stage PARALLEL) buys back
    nines. Compute downtime-per-year for each.

(B) CAPACITY via LITTLE'S LAW. Given a target throughput and a measured latency,
    compute the concurrency you must provision; then, given a fixed pool size,
    compute the throughput ceiling.

Fill the stubs; the reference solution and `tests()` follow.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Three services, each 99.9% available, sit in series on the request path.
    Is the end-to-end availability higher or lower than 99.9%, and why?
Q2. You put two 99% replicas behind a load balancer (either can serve). What is
    the combined availability, and what's the general formula?
Q3. What's the difference between an SLI, an SLO, and an SLA, and what invariant
    must hold between the SLA and the SLO?
Q4. A page issues 50 backend calls, each with a 1% chance of hitting its slow
    p99 tail. Roughly what fraction of page loads hit at least one slow call?
Q5. State Little's Law and use it to explain why cutting p99 latency lets you
    serve the same QPS with a smaller thread/connection pool.

--- ANSWERS ---
A1. LOWER: serial availabilities MULTIPLY (0.999^3 ~= 99.7%). Every hop the
    request depends on can independently take you down, so more hops = less
    uptime.
A2. 1 - (1-0.99)^2 = 99.99% (four nines). General: A = 1 - prod(1 - A_i) — the
    UNavailabilities multiply, so redundancy adds nines.
A3. SLI = the measured indicator (e.g. % of fast requests). SLO = your internal
    target for it. SLA = the customer contract + penalty. Invariant: SLA < SLO,
    so you have headroom before you owe refunds.
A4. 1 - 0.99^50 ~= 39%. Under fan-out, even a rare per-call tail becomes a common
    per-page event — why tail latency dominates at scale.
A5. L = lambda * W (concurrency = arrival rate * time in system). For a fixed
    QPS, smaller W means smaller L, so fewer requests are in flight at once and
    you need fewer threads/connections to hold them.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

SECONDS_PER_YEAR = 365 * 24 * 3600


def serial_availability(components: list[float]) -> float:
    """End-to-end availability of components in SERIES. TODO(you)."""
    raise NotImplementedError


def redundant_availability(components: list[float]) -> float:
    """Availability when ANY ONE of the components can serve. TODO(you)."""
    raise NotImplementedError


def downtime_minutes_per_year(availability: float) -> float:
    """Downtime per year in MINUTES for a given availability. TODO(you)."""
    raise NotImplementedError


def concurrency_needed(qps: float, latency_seconds: float) -> float:
    """Little's Law: in-flight requests L = lambda * W. TODO(you)."""
    raise NotImplementedError


def throughput_ceiling(pool_size: int, latency_seconds: float) -> float:
    """Little's Law inverse: max QPS = L / W for a fixed pool. TODO(you)."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_serial_availability(components: list[float]) -> float:
    total = 1.0
    for a in components:
        total *= a
    return total


def _ref_redundant_availability(components: list[float]) -> float:
    fail = 1.0
    for a in components:
        fail *= (1.0 - a)
    return 1.0 - fail


def _ref_downtime_minutes_per_year(availability: float) -> float:
    return (1.0 - availability) * SECONDS_PER_YEAR / 60.0


def _ref_concurrency_needed(qps: float, latency_seconds: float) -> float:
    return qps * latency_seconds


def _ref_throughput_ceiling(pool_size: int, latency_seconds: float) -> float:
    if latency_seconds <= 0:
        raise ValueError("latency must be positive")
    return pool_size / latency_seconds


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # (A) Three 99.9% services in series -> ~99.7%, worse than any single one.
    stack = [0.999, 0.999, 0.999]
    serial = _ref_serial_availability(stack)
    assert abs(serial - 0.999 ** 3) < 1e-12
    assert serial < 0.999
    serial_dt = _ref_downtime_minutes_per_year(serial)      # ~1576 min/yr

    # Make the weakest stage redundant: two 99.9% in parallel -> ~99.9999%.
    stage = _ref_redundant_availability([0.999, 0.999])
    assert stage >= 0.999999 - 1e-12        # 1 - 0.001^2 = six nines
    # Replace that stage in the series; end-to-end climbs back up.
    improved = _ref_serial_availability([stage, 0.999, 0.999])
    assert improved > serial
    improved_dt = _ref_downtime_minutes_per_year(improved)
    # Redundancy cut the downtime meaningfully.
    assert improved_dt < serial_dt
    print(f"    serial 3x99.9%   -> {serial*100:.4f}%  ({serial_dt:,.0f} min/yr)")
    print(f"    redundant weakest-> {improved*100:.4f}%  ({improved_dt:,.0f} min/yr)")

    # Two 99% replicas in parallel is exactly four nines.
    assert abs(_ref_redundant_availability([0.99, 0.99]) - 0.9999) < 1e-9

    # (B) Little's Law: 10K QPS * 100 ms = 1,000 in flight.
    L = _ref_concurrency_needed(10_000, 0.100)
    assert L == 1000
    # Halving latency halves the concurrency needed.
    assert _ref_concurrency_needed(10_000, 0.050) == 500
    # A 500-slot pool at 50 ms tops out at 10K QPS.
    assert _ref_throughput_ceiling(500, 0.050) == 10_000
    print(f"    Little's Law: 10K QPS * 100 ms = {L:,.0f} in flight")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
