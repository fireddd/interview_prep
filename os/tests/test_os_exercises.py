"""Pytest test harness for critical OS exercises."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase4_cache_and_cpu.exercises.exercise_day_29 import solution_1 as false_sharing_solution_1
from phase5_synchronization.exercises.exercise_day_41 import (
    solution_cas_atomic_counter,
)


# =========================================================================
# Day 29: False Sharing -- Struct Layout Analysis
# =========================================================================

def test_false_sharing_fields_on_line_0():
    """All 8 fields fit within a single 64-byte cache line (offsets 0-56)."""
    result = false_sharing_solution_1()
    assert len(result["fields_on_line_0"]) == 8
    # Verify known field names are present
    assert "orders_processed_0" in result["fields_on_line_0"]
    assert "total_latency_ns_3" in result["fields_on_line_0"]


def test_false_sharing_line_1_empty():
    """No fields land on a second cache line (struct is exactly 64 bytes)."""
    result = false_sharing_solution_1()
    assert result["fields_on_line_1"] == []


def test_false_sharing_pairs():
    """Every distinct pair of threads (0-3) shares the same cache line."""
    result = false_sharing_solution_1()
    pairs = result["false_sharing_pairs"]
    # 4 threads -> C(4,2) = 6 false sharing pairs
    assert len(pairs) == 6
    # Verify ordering: each pair has thread_a < thread_b
    for a, b in pairs:
        assert a < b
    # Specific pairs present
    assert (0, 1) in pairs
    assert (0, 3) in pairs
    assert (2, 3) in pairs


def test_false_sharing_fix_description():
    """Fix description recommends padding to separate cache lines."""
    result = false_sharing_solution_1()
    fix = result["fix_description"].lower()
    # Should mention padding and cache line separation
    assert "pad" in fix


# =========================================================================
# Day 41: Lock-Free CAS Atomic Counter
# =========================================================================

def test_cas_counter_correct_value():
    """CAS counter reaches the exact expected value (no lost increments)."""
    result = solution_cas_atomic_counter(num_threads=4, increments_per_thread=500)
    assert result["final_value"] == 2000
    assert result["expected"] == 2000
    assert result["correct"] is True


def test_cas_counter_single_thread():
    """Single thread: no contention, no CAS failures."""
    result = solution_cas_atomic_counter(num_threads=1, increments_per_thread=1000)
    assert result["final_value"] == 1000
    assert result["correct"] is True
    assert result["total_cas_failures"] == 0


def test_cas_counter_contention_ratio():
    """Contention ratio is between 0 and 1 (failures / attempts)."""
    result = solution_cas_atomic_counter(num_threads=4, increments_per_thread=500)
    assert 0.0 <= result["contention_ratio"] <= 1.0


def test_cas_counter_attempts_at_least_increments():
    """Total CAS attempts >= total increments (each increment needs at least one)."""
    result = solution_cas_atomic_counter(num_threads=4, increments_per_thread=500)
    assert result["total_cas_attempts"] >= 2000
