"""Pytest coverage for deterministic OS exercises in phases 4-6.

Covers pure-computation solutions only (cache/memory-layout math, MESI bus
traffic, memory-model reordering analysis, priority-inversion detection,
disk-scheduling seek math, I/O merging, and ext4 layout math). Days 29 and 41
are intentionally left to test_os_exercises.py to avoid duplication.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase4_cache_and_cpu.exercises.exercise_day_27 import (
    solution_2 as day27_direct_mapped_sim,
    solution_5 as day27_cache_params,
)
from phase4_cache_and_cpu.exercises.exercise_day_28 import (
    solution_5 as day28_spatial_locality,
)
from phase4_cache_and_cpu.exercises.exercise_day_30 import (
    solution_2 as day30_bus_traffic,
)
from phase5_synchronization.exercises.exercise_day_40 import (
    solution_reordering_detector as day40_reordering,
)
from phase5_synchronization.exercises.exercise_day_42 import (
    solution_detect_priority_inversion as day42_priority_inversion,
)
from phase6_io_and_filesystems.exercises.exercise_day_44 import (
    solution_1 as day44_disk_scheduling,
    solution_2 as day44_io_merge,
)
from phase6_io_and_filesystems.exercises.exercise_day_48 import (
    solution_5 as day48_ext4_layout,
)


# =========================================================================
# PHASE 4 -- Cache and CPU
# =========================================================================

# --- Day 27: Cache Parameter Calculator ---------------------------------

def test_day27_cache_params_address_breakdown():
    """32KB/64B-line/8-way cache splits a 48-bit address into 6/6/36 bits."""
    result = day27_cache_params(32768, 64, 8)
    assert result["num_blocks"] == 512
    assert result["num_sets"] == 64
    assert result["offset_bits"] == 6
    assert result["index_bits"] == 6
    assert result["tag_bits"] == 36
    # offset + index + tag must reconstitute the full 48-bit address
    assert result["offset_bits"] + result["index_bits"] + result["tag_bits"] == 48


def test_day27_cache_params_overhead():
    """Per-line overhead is 36 tag + 1 valid = 37 bits (7.23% of capacity)."""
    result = day27_cache_params(32768, 64, 8)
    assert result["overhead_bits_per_line"] == 37
    assert result["total_overhead_bits"] == 37 * 512
    assert result["overhead_percent"] == 7.23


# --- Day 27: Direct-Mapped Cache Simulation -----------------------------

def test_day27_direct_mapped_hit_miss_counts():
    """Default access trace yields 4 hits / 9 misses over 13 accesses."""
    result = day27_direct_mapped_sim()
    assert result["total_accesses"] == 13
    assert result["hits"] == 4
    assert result["misses"] == 9
    assert result["hits"] + result["misses"] == result["total_accesses"]


# --- Day 28: Spatial Locality Visualizer --------------------------------

def test_day28_spatial_locality_efficiency():
    """Sequential access is 8 accesses/line; stride-8 wastes 7/8 of each line."""
    patterns = {p["name"]: p for p in day28_spatial_locality()}
    assert patterns["sequential"]["cache_lines_touched"] == 4
    assert patterns["sequential"]["efficiency"] == 8.0
    assert patterns["stride_8"]["efficiency"] == 1.0


def test_day28_spatial_locality_hot_loop_single_line():
    """Hot-loop pattern hammers one cache line (temporal locality)."""
    patterns = {p["name"]: p for p in day28_spatial_locality()}
    hot = patterns["hot_loop"]
    assert hot["cache_lines_touched"] == 1
    assert hot["line_map"] == [True, False, False, False]
    assert hot["efficiency"] == 16.0


# --- Day 30: MESI Bus Traffic -------------------------------------------

def test_day30_bus_traffic_counts():
    """4-core MESI trace generates a fixed count of each coherence message."""
    result = day30_bus_traffic()
    assert result == {"BusRd": 6, "BusRdX": 2, "BusWB": 2, "Flush": 5}


# =========================================================================
# PHASE 5 -- Synchronization
# =========================================================================

# --- Day 40: Memory-Model Reordering Detector ---------------------------

_SB_LITMUS = {
    "thread1": [("store", "x"), ("load", "y")],
    "thread2": [("store", "y"), ("load", "x")],
}


def test_day40_tso_allows_store_buffer_anomaly():
    """TSO permits store->load reordering, exposing the (0,0) SB outcome."""
    result = day40_reordering(_SB_LITMUS, "tso")
    outcomes = result["observable_outcomes"]
    assert len(outcomes) == 4
    assert {"r1(y)": 0, "r2(x)": 0} in outcomes
    # store->load is the only reorderable pair per thread -> 2 allowed, 0 forbidden
    assert len(result["possible_reorderings"]) == 2
    assert result["forbidden_reorderings"] == []


def test_day40_sc_forbids_store_buffer_anomaly():
    """Sequential consistency forbids all reordering; no (0,0) outcome."""
    result = day40_reordering(_SB_LITMUS, "sc")
    outcomes = result["observable_outcomes"]
    assert len(outcomes) == 3
    assert {"r1(y)": 0, "r2(x)": 0} not in outcomes
    assert result["possible_reorderings"] == []
    assert len(result["forbidden_reorderings"]) == 2


# --- Day 42: Priority Inversion Detection -------------------------------

def test_day42_detects_unbounded_priority_inversion():
    """A medium task running while a high task blocks on a low task's mutex
    is flagged as an unbounded inversion."""
    timeline = [
        ("run", 0, "L", 1),
        ("lock", 1, "L", "M"),
        ("run", 2, "H", 3),
        ("block", 3, "H", "M"),
        ("run", 4, "Mid", 2),
        ("unlock", 5, "L", "M"),
    ]
    inversions = day42_priority_inversion(timeline)
    assert len(inversions) == 1
    inv = inversions[0]
    assert inv["high_task"] == "H"
    assert inv["low_task"] == "L"
    assert inv["start_time"] == 3
    assert inv["end_time"] == 5
    assert inv["unbounded"] is True
    assert inv["interfering_tasks"] == ["Mid"]


def test_day42_no_inversion_without_contention():
    """No blocking on a held mutex means no inversion episodes."""
    timeline = [
        ("run", 0, "L", 1),
        ("lock", 1, "L", "M"),
        ("unlock", 2, "L", "M"),
    ]
    assert day42_priority_inversion(timeline) == []


# =========================================================================
# PHASE 6 -- I/O and Filesystems
# =========================================================================

# --- Day 44: Disk Scheduling Seek Distance ------------------------------

def test_day44_disk_scheduling_seek_totals():
    """SCAN and C-SCAN both beat FIFO's total seek distance from sector 53."""
    result = day44_disk_scheduling()
    assert result["start_position"] == 53
    assert result["fifo"]["total_seek"] == 640
    assert result["scan"]["total_seek"] == 299
    assert result["cscan"]["total_seek"] == 322
    # SCAN sorts the queue into an elevator sweep
    assert result["scan"]["order"] == [65, 67, 98, 122, 124, 183, 37, 14]


# --- Day 44: I/O Request Merging ----------------------------------------

def test_day44_io_merge_coalesces_adjacent_requests():
    """9 adjacent requests coalesce into 4 via 5 merges (ratio 2.25)."""
    result = day44_io_merge()
    assert result["original_count"] == 9
    assert result["merged_count"] == 4
    assert result["merges_performed"] == 5
    assert result["merge_ratio"] == 2.25
    assert result["merged_requests"] == [(50, 10), (100, 20), (200, 12), (300, 8)]


# --- Day 48: ext4 Layout Math -------------------------------------------

def test_day48_ext4_layout_block_group_math():
    """ext4 layout math: 100GB / 4KB blocks -> 800 groups, ~1.57% overhead."""
    result = day48_ext4_layout()
    assert result["total_blocks"] == 26214400
    assert result["num_block_groups"] == 800
    assert result["total_inodes"] == 6553600
    assert result["data_blocks_per_group"] == 32252
    assert result["overhead_pct"] == 1.57
    assert result["max_files"] == result["total_inodes"]
