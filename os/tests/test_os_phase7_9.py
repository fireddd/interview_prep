"""Pytest test harness for OS phases 7-9 (network stack, low latency, advanced).

Coverage note: phase 7 (network stack) and most of phase 8 (low latency) are
socket / thread / wall-clock *simulations* whose ``solution_*`` functions print
a report and return ``None`` -- they have no deterministic return value to assert
on without capturing stdout or mocking the clock, so they are intentionally not
unit-tested here. This file targets the genuinely pure, deterministic,
value-returning solutions: CPU-topology introspection (phase 8) and the
resource-control / matching-engine simulations of phase 9.

Every asserted value was observed by running the solution first; only
algorithmically-guaranteed invariants and verified exact returns are asserted.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase8_low_latency.exercises.exercise_day_62 import (
    solution_exercise_1 as cpu_topology,
)
from phase9_advanced.exercises.exercise_day_72 import (
    solution_1 as psi_metrics,
    solution_2 as cgroup_allocation,
    solution_3 as memory_tiering,
    solution_4 as io_budget,
    solution_5 as cpu_bandwidth,
)
from phase9_advanced.exercises.exercise_day_73 import solution_2 as order_book
from phase9_advanced.exercises.exercise_day_74 import solution_2 as container_monitor


# =========================================================================
# Phase 8 / Day 62: CPU topology introspection
# =========================================================================

def test_cpu_topology_is_self_consistent():
    """Logical cores >= physical cores >= 1, on >= 1 socket."""
    t = cpu_topology()
    assert t["physical_cores"] >= 1
    assert t["logical_cores"] >= t["physical_cores"]
    assert t["sockets"] >= 1


def test_cpu_topology_reports_platform_and_ht_flag():
    """Platform is a non-empty string; hyperthreading is a boolean."""
    t = cpu_topology()
    assert isinstance(t["platform"], str) and t["platform"]
    assert isinstance(t["hyperthreading"], bool)
    # Hyperthreading is true iff there are more logical than physical cores.
    assert t["hyperthreading"] == (t["logical_cores"] > t["physical_cores"])


# =========================================================================
# Phase 9 / Day 72: Pressure Stall Information (PSI) parsing
# =========================================================================

def test_psi_pressure_classification():
    """avg10 thresholds classify cpu=nominal, memory=moderate, io=critical."""
    r = psi_metrics()
    assert r["cpu"]["classification"] == "nominal"      # avg10 2.50 < 5
    assert r["memory"]["classification"] == "moderate"  # 5 <= 15.30 <= 20
    assert r["io"]["classification"] == "critical"      # 25.60 > 20


def test_psi_line_parsing_preserves_fields():
    """Parsed 'some' line keeps all avg fields and the type tag."""
    some = psi_metrics()["cpu"]["some"]
    assert some["type"] == "some"
    for field in ("avg10", "avg60", "avg300", "total"):
        assert field in some


# =========================================================================
# Phase 9 / Day 72: cgroup CPU distribution + memory-limit enforcement
# =========================================================================

def test_cgroup_cpu_distributed_by_weight():
    """1000ms splits 400:100 -> workload 800 / system 200; children sum to parent."""
    alloc = cgroup_allocation()["cpu_allocations"]
    assert alloc["workload.slice"] == 800.0
    assert alloc["system.slice"] == 200.0
    # app1 + app2 exhaust workload.slice; sshd + logging exhaust system.slice.
    assert alloc["app1"] + alloc["app2"] == alloc["workload.slice"]
    assert round(alloc["sshd"] + alloc["logging"], 1) == alloc["system.slice"]


def test_cgroup_memory_violations_detected():
    """app2 (1200MB > 1024 own limit) and logging (80 > 64) both flagged."""
    violations = cgroup_allocation()["memory_violations"]
    own = {(v["cgroup"], v["source"]) for v in violations}
    assert ("app2", "own limit") in own
    assert ("logging", "own limit") in own
    # An own-limit violation reports usage strictly above the cgroup's own cap.
    # (Parent-sourced rows compare a child's usage to the parent's aggregate cap,
    # so that inequality does not hold per-row and is not asserted here.)
    for v in violations:
        if v["source"] == "own limit":
            assert v["usage_mb"] > v["limit_mb"]


# =========================================================================
# Phase 9 / Day 72: memory tiering, I/O budgets, CPU bandwidth
# =========================================================================

def test_memory_tiering_hot_cold_split_and_speedup():
    """2000 hot / 8000 cold pages; tiering beats naive latency."""
    r = memory_tiering()
    assert r["hot_page_count"] == 2000
    assert r["cold_page_count"] == 8000
    assert r["hot_page_count"] + r["cold_page_count"] == 10000
    assert r["tiered_avg_latency_ns"] < r["naive_avg_latency_ns"]
    assert r["latency_improvement_pct"] > 0


def test_io_budgets_stay_within_limit():
    """Every workload completes within its I/O cost budget (no throttling)."""
    r = io_budget()
    for tier in ("db", "web", "batch"):
        assert r[tier]["exceeded"] is False
        assert r[tier]["total_cost"] <= r[tier]["budget"]
        assert r[tier]["requests_completed_within_budget"] == 100


def test_cpu_bandwidth_quota_utilization():
    """Latency-critical tier never throttles; others report their exact share."""
    r = cpu_bandwidth()
    assert r["latency_critical"]["nr_throttled_periods"] == 0
    assert r["web_servers"]["utilization_pct"] == 50.0
    assert r["batch_jobs"]["utilization_pct"] == 12.5
    # A throttled tier can never be granted more than it demanded.
    for tier in r.values():
        assert tier["granted_per_period_us"] <= tier["demand_per_period_us"]


# =========================================================================
# Phase 9 / Day 73: order-book matching engine
# =========================================================================

def test_order_book_matches_crossing_orders():
    """Two trades execute at the resting (passive) price; volume totals 5."""
    r = order_book()
    trades = r["trades"]
    assert len(trades) == 2
    assert r["total_volume"] == 5
    # A2@99 lifts B2@101 for 3 at the passive price 99.
    assert trades[0] == {"bid_id": "B2", "ask_id": "A2", "price": 99.0, "quantity": 3}
    # A3@101 fills B2's remaining 2 at 101.
    assert trades[1] == {"bid_id": "B2", "ask_id": "A3", "price": 101.0, "quantity": 2}


def test_order_book_final_state_after_cancel():
    """After B1 is cancelled the bid side is empty; asks rest at 101 and 102."""
    book = order_book()["final_book"]
    assert book["bids"] == []
    assert book["asks"] == [(101.0, 5), (102.0, 8)]


# =========================================================================
# Phase 9 / Day 74: container resource monitor (seeded simulation)
# =========================================================================

def test_container_monitor_structure_and_invariants():
    """Monitor tracks 5 containers and reports non-negative event counts."""
    r = container_monitor()
    assert len(r["containers"]) == 5
    assert r["oom_kills"] >= 0
    assert isinstance(r["alerts"], list) and len(r["alerts"]) > 0
    throttle = r["throttle_events"]
    assert (len(throttle) if isinstance(throttle, list) else throttle) >= 0
