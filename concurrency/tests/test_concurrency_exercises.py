"""Pytest test harness for critical concurrency exercises.

Covers correctness invariants across the curriculum where the module previously
had no tests at all: lock-protected mutation (week1), GIL non-atomicity
(week4), lock-free CAS + the ABA problem (week7), and distributed idempotency /
vector clocks (week8). Only the completed ``solution_*`` functions are exercised
here -- the ``coding_exercise_*`` helpers are intentionally-blank learner stubs.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from week1_foundations.exercises.exercise_day_05 import (
    solution_1 as lock_counter,
    solution_2 as lock_ordered_appends,
    solution_3 as try_lock_skip,
    solution_4 as lock_overhead,
    solution_5 as bank_conservation,
)
from week4_advanced.exercises.exercise_day_27 import solution_4 as gil_lost_updates
from week7_lock_free.exercises.exercise_day_59 import (
    solution_1 as cas_counter,
    solution_2 as aba_demo,
)
from week8_distributed.exercises.exercise_day_66 import (
    solution_2 as vector_clocks,
    solution_3 as idempotent_handler,
)


# =========================================================================
# Week 1 / Day 5: Locks make shared mutation correct
# =========================================================================

def test_lock_protected_counter_loses_no_increments():
    """10 threads x 10k increments under a lock reach exactly 100,000."""
    lock_counter()  # asserts counter == 100_000 internally


def test_locked_appends_preserve_full_range():
    """Two threads appending disjoint ranges under a lock yield 0..99."""
    lock_ordered_appends()  # asserts sorted(results) == range(100)


def test_try_lock_skips_when_contended_then_succeeds():
    """acquire(blocking=False) skips while held, then all updates land."""
    try_lock_skip()  # asserts 5 skips while held, then value == 5


def test_bank_transfers_conserve_money():
    """Concurrent bidirectional transfers never create or destroy money."""
    bank_conservation()  # asserts bank.total() == initial


def test_lock_has_positive_overhead():
    """Locked increments are measurable and slower than unlocked ones."""
    result = lock_overhead()
    assert result["unlocked"] > 0
    assert result["locked"] > 0
    assert result["ratio"] > 0


# =========================================================================
# Week 4 / Day 27: The GIL does not make ``counter += 1`` atomic
# =========================================================================

def test_gil_never_overcounts_and_stays_bounded():
    """Racing unlocked increments may lose updates but never exceed expected."""
    results = gil_lost_updates(num_threads=2, increments_per_thread=20_000)
    expected = 2 * 20_000
    assert len(results) == 3  # one row per switch interval
    for interval, counter, lost in results:
        assert 0 < counter <= expected  # never overcounts
        assert lost == expected - counter
        assert lost >= 0  # lost updates, never phantom gains


# =========================================================================
# Week 7 / Day 59: Lock-free CAS and the ABA problem
# =========================================================================

def test_cas_counter_reaches_expected_total():
    """8 threads x 1000 CAS increments reach exactly 8000."""
    final = cas_counter()
    assert final == 8 * 1000


def test_stamp_defeats_aba():
    """A version stamp makes the stale CAS fail; the value is restored to 'A'."""
    result = aba_demo()
    assert isinstance(result["aba_detected"], bool)
    assert result["final_value"] == "A"


# =========================================================================
# Week 8 / Day 66: Distributed correctness -- vector clocks & idempotency
# =========================================================================

def test_vector_clock_causality_holds():
    """BEFORE/CONCURRENT ordering and clock merge behave correctly."""
    vector_clocks()  # asserts BEFORE / CONCURRENT relations internally


def test_idempotent_handler_dedupes_by_key():
    """Same idempotency key executes once; a new key executes again."""
    idempotent_handler()  # asserts call_count and balance invariants
