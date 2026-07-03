"""
Exercise — Day 25: Cassandra/Aerospike — Quorum Consistency & LSM Reads

Asked (in various forms) at: Uber, Discord, Netflix, Apple.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement (1) a quorum decision helper that decides whether a given (N, R, W)
gives strong consistency, and (2) an LSM merge-read that resolves a key across a
memtable and immutable SSTables newest-first (with tombstone handling).
In-process, deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the strong-consistency condition for tunable quorums and why it works.
Q2. For N=3, which (R,W) pairs are strongly consistent? Which are fastest but
    eventually consistent?
Q3. Why are LSM writes fast, and what do you pay for it on reads?
Q4. What is a tombstone and when is the space actually reclaimed?
Q5. What is Aerospike's hybrid memory model in one sentence?

--- ANSWERS ---
A1. R + W > N. Then the set of replicas a read touches must overlap the set the
    last write acknowledged by at least one replica, so a quorum read is
    guaranteed to see the latest quorum-acked write.
A2. N=3: strong needs R+W>3, e.g. W=2/R=2 (QUORUM/QUORUM), W=3/R=1, W=1/R=3.
    Fastest/eventual: W=1/R=1 (sum 2, not >3) — may read a replica that missed
    the write.
A3. Writes only append to a commit log + an in-memory sorted memtable (sequential,
    no in-place page update), which flushes to immutable SSTables. You pay READ
    amplification: a read may check the memtable plus several SSTables (Bloom
    filters help skip), and background compaction must merge them.
A4. A tombstone is a marker written to represent a delete (LSM data is immutable,
    so you can't erase in place). Space is reclaimed later during COMPACTION,
    when the tombstone and the superseded values are dropped.
A5. Primary index in RAM, data on SSD, so a get is exactly one device read to a
    known location — single-digit-ms predictable latency at massive scale.

=============================================================================
YOUR TASK
=============================================================================
1. is_strongly_consistent(n, r, w) -> bool
2. lsm_read(memtable, sstables, key) -> value or None
   - memtable: dict[key,(value,ts)]; sstables: list newest-first of the same.
   - resolve to the NEWEST cell by ts across all layers; a value of TOMBSTONE
     (the provided sentinel) means the key is deleted -> return None.
"""

from __future__ import annotations

from typing import Any, Optional


TOMBSTONE = object()


def is_strongly_consistent(n: int, r: int, w: int) -> bool:
    # TODO(you): the one-line quorum condition
    raise NotImplementedError


def lsm_read(memtable: dict, sstables: list[dict], key: str) -> Optional[Any]:
    # TODO(you): newest cell by ts across memtable + sstables; tombstone -> None
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_strong(n: int, r: int, w: int) -> bool:
    return r + w > n


def _ref_lsm_read(memtable: dict, sstables: list[dict], key: str) -> Optional[Any]:
    best_val = None
    best_ts = None
    layers = [memtable] + list(sstables)     # any order works if we compare ts
    for layer in layers:
        if key in layer:
            val, ts = layer[key]
            if best_ts is None or ts > best_ts:
                best_ts, best_val = ts, val
    if best_val is None or best_val is TOMBSTONE:
        return None
    return best_val


# =============================================================================
# TESTS
# =============================================================================

def _run(strong_fn, read_fn) -> None:
    # Quorum consistency
    assert strong_fn(3, 2, 2) is True          # QUORUM/QUORUM: 4 > 3
    assert strong_fn(3, 1, 1) is False         # 2 !> 3 -> eventual
    assert strong_fn(3, 3, 1) is True          # 4 > 3
    assert strong_fn(5, 3, 3) is True          # 6 > 5
    assert strong_fn(5, 2, 2) is False         # 4 !> 5

    # LSM merge-read: newest ts wins across layers
    memtable = {"a": ("a3", 3)}
    sstables = [{"a": ("a2", 2), "b": ("b1", 1)},   # newer SSTable
                {"a": ("a0", 0)}]                    # older SSTable
    assert read_fn(memtable, sstables, "a") == "a3"    # memtable newest
    assert read_fn(memtable, sstables, "b") == "b1"    # only in an SSTable
    assert read_fn(memtable, sstables, "missing") is None

    # Tombstone hides an older value
    mt = {"x": (TOMBSTONE, 5)}
    ss = [{"x": ("old", 1)}]
    assert read_fn(mt, ss, "x") is None                # deleted


def tests() -> None:
    _run(_ref_strong, _ref_lsm_read)
    try:
        _run(is_strongly_consistent, lsm_read)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
