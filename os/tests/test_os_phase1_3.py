"""Pytest coverage for deterministic pure-computation exercises in
os/phase1_foundations, os/phase2_scheduling, and os/phase3_memory.

Every asserted value was observed by running the solution function directly.
Only algorithmically-guaranteed invariants and observed exact outputs are
checked -- no threads, IO, sleeps, or wall-clock timings are involved.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# --- Phase 1: foundations -------------------------------------------------
from phase1_foundations.exercises.exercise_day_02 import (
    solution_calculate_cache_hit_rate,
    solution_branch_prediction_sim,
)

# --- Phase 2: scheduling --------------------------------------------------
from phase2_scheduling.exercises.exercise_day_09 import (
    solution_calculate_scheduling_metrics,
)
from phase2_scheduling.exercises.exercise_day_15 import (
    solution_per_cpu_run_queue,
)

# --- Phase 3: memory ------------------------------------------------------
from phase3_memory.exercises.exercise_day_17 import solution_1 as translate_addr
from phase3_memory.exercises.exercise_day_18 import solution_2 as x86_page_walk
from phase3_memory.exercises.exercise_day_20 import (
    solution_page_fault_handler,
    solution_demand_paging_simulator,
)


# =========================================================================
# Phase 1 -- Day 02: Cache hit rate + branch prediction
# =========================================================================

def test_cache_hit_rate_counts_partition_accesses():
    """Every access is either a hit or a miss; rates sum to 1.0."""
    accesses = [0, 4, 8, 12, 0, 4, 8, 12, 64, 128]
    r = solution_calculate_cache_hit_rate(
        accesses, cache_size=256, line_size=64, associativity=1
    )
    assert r["hits"] + r["misses"] == len(accesses)
    assert r["hit_rate"] + r["miss_rate"] == 1.0
    # Observed exact result for this direct-mapped configuration.
    assert r["hits"] == 7
    assert r["misses"] == 3
    assert r["hit_rate"] == 0.7


def test_branch_predictor_perfect_on_all_taken():
    """A stable all-taken stream is predicted with 100% accuracy by both predictors."""
    outcomes = [True] * 8
    for kind in ("1bit", "2bit"):
        r = solution_branch_prediction_sim(outcomes, kind)
        assert r["correct"] == 8
        assert r["mispredictions"] == 0
        assert r["accuracy"] == 1.0


def test_2bit_beats_1bit_on_alternating_pattern():
    """A 2-bit saturating counter tolerates alternation better than a 1-bit predictor."""
    alt = [True, False] * 4
    one = solution_branch_prediction_sim(alt, "1bit")
    two = solution_branch_prediction_sim(alt, "2bit")
    # 1-bit flips every time and is almost always wrong; 2-bit hysteresis wins.
    assert two["correct"] > one["correct"]
    assert one["correct"] == 1
    assert two["correct"] == 4


# =========================================================================
# Phase 2 -- Day 09: FCFS scheduling metrics
# =========================================================================

def test_fcfs_turnaround_equals_waiting_plus_burst():
    """For every process, turnaround time == waiting time + CPU burst."""
    procs = [(1, 0, 5), (2, 1, 3), (3, 2, 8)]
    r = solution_calculate_scheduling_metrics(procs)
    for p in r["per_process"]:
        assert p["turnaround"] == p["waiting"] + p["burst"]
        # Response time never exceeds turnaround time.
        assert p["response"] <= p["turnaround"]


def test_fcfs_first_arrival_has_no_wait_and_exact_averages():
    """Earliest arrival runs immediately (zero wait); averages match observed values."""
    procs = [(1, 0, 5), (2, 1, 3), (3, 2, 8)]
    r = solution_calculate_scheduling_metrics(procs)
    first = r["per_process"][0]
    assert first["pid"] == 1
    assert first["waiting"] == 0
    assert first["response"] == 0
    # Observed exact FCFS averages.
    assert r["averages"]["avg_turnaround"] == 8.67
    assert r["averages"]["avg_waiting"] == 3.33
    assert r["averages"]["avg_response"] == 3.33


# =========================================================================
# Phase 2 -- Day 15: Per-CPU run-queue assignment (shortest-queue)
# =========================================================================

def test_per_cpu_queue_conserves_total_load():
    """Sum of per-CPU loads equals the total burst of all assigned tasks."""
    tasks = [
        {"name": "a", "burst_ms": 10},
        {"name": "b", "burst_ms": 20},
        {"name": "c", "burst_ms": 5},
        {"name": "d", "burst_ms": 15},
    ]
    r = solution_per_cpu_run_queue(tasks, num_cpus=2)
    total = sum(t["burst_ms"] for t in tasks)
    assert sum(r["loads"].values()) == total
    # Each task lands on exactly one queue.
    assigned = sum(len(q) for q in r["queues"].values())
    assert assigned == len(tasks)


def test_per_cpu_queue_imbalance_bounds():
    """max_load >= min_load and imbalance percentage is within [0, 100]."""
    tasks = [
        {"name": "a", "burst_ms": 10},
        {"name": "b", "burst_ms": 20},
        {"name": "c", "burst_ms": 5},
        {"name": "d", "burst_ms": 15},
    ]
    r = solution_per_cpu_run_queue(tasks, num_cpus=2)
    assert r["max_load"] >= r["min_load"]
    assert 0.0 <= r["imbalance_pct"] <= 100.0
    # Observed exact split for this greedy shortest-queue assignment.
    assert r["max_load"] == 30.0
    assert r["min_load"] == 20.0


# =========================================================================
# Phase 3 -- Day 17: Virtual address -> (page number, offset)
# =========================================================================

def test_address_translation_reconstructs_address():
    """page_number * page_size + offset reconstructs the original virtual address."""
    page_size = 4096
    for addr in (0x12345, 0x1000, 0xDEADBEEF):
        r = translate_addr(addr, page_size=page_size)
        assert r["page_number"] * page_size + r["offset"] == addr
        assert 0 <= r["offset"] < page_size
    # Observed exact decomposition of 0x12345 with 4 KiB pages.
    r = translate_addr(0x12345, page_size=4096)
    assert r["page_number"] == 18
    assert r["offset"] == 837


# =========================================================================
# Phase 3 -- Day 18: x86-64 four-level page-table walk
# =========================================================================

def test_x86_page_walk_indices_reconstruct_address():
    """The five extracted fields recombine into the original 48-bit virtual address."""
    addr = 0xABCDEF
    r = x86_page_walk(addr)
    rebuilt = (
        (r["pml4_index"] << 39)
        | (r["pdpt_index"] << 30)
        | (r["pd_index"] << 21)
        | (r["pt_index"] << 12)
        | r["offset"]
    )
    assert rebuilt == addr
    # Each 9-bit table index is in range and the offset is a 12-bit value.
    for key in ("pml4_index", "pdpt_index", "pd_index", "pt_index"):
        assert 0 <= r[key] < 512
    assert 0 <= r["offset"] < 4096
    # Observed exact indices for 0xABCDEF.
    assert r["pd_index"] == 5
    assert r["pt_index"] == 188
    assert r["offset"] == 3567


# =========================================================================
# Phase 3 -- Day 20: Page fault handler + demand paging
# =========================================================================

def test_page_fault_handler_classifies_hit_minor_major():
    """Resident page -> hit; page in swap -> major fault; never-seen page -> minor fault."""
    results = solution_page_fault_handler(
        page_accesses=[1, 2, 1, 3, 9],
        physical_pages=[1, 2],
        swap_pages=[3],
    )
    classified = [(r["page"], r["result"]) for r in results]
    assert classified == [
        (1, "hit"),
        (2, "hit"),
        (1, "hit"),
        (3, "major_fault"),   # was swapped out -> disk fetch
        (9, "minor_fault"),   # brand new page -> zero-fill/alloc
    ]


def test_demand_paging_faults_once_per_unique_page():
    """First touch of each unique page faults; total faults == number of distinct pages."""
    seq = [1, 2, 1, 3, 1, 2]
    r = solution_demand_paging_simulator(virtual_pages=[0, 1, 2, 3], access_sequence=seq)
    assert r["total_faults"] == len(set(seq))
    assert r["final_resident"] == sorted(set(seq))
    assert r["fault_rate"] == r["total_faults"] / len(seq)
