"""
Exercise — Day 36: Lakehouse Table Formats — atomic commit + optimistic concurrency

Asked (in various forms) at: Netflix (Iceberg), Databricks (Delta), Uber (Hudi).

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the table-format commit protocol as pure functions over a snapshot log:
  1. commit_append(snapshots, current_id, base_id, new_files)
       -> (new_snapshots, new_current_id)  if base_id == current_id,
       else raise ConflictError (optimistic concurrency).
  2. files_at(snapshots, snapshot_id) -> the file set at that version (time travel).
A "snapshot" here is just a frozenset of file names (the data files at that version).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What's wrong with "the table = a directory of files" (Hive)?
Q2. What is the core mechanism that gives ACID/time-travel on object storage?
Q3. How do two concurrent writers stay correct with no locks on S3?
Q4. Why evolve schema by column ID instead of name?
Q5. Copy-on-write vs merge-on-read — which for a write-heavy CDC table?

--- ANSWERS ---
A1. No atomicity (a failed multi-file write leaves a torn table), no isolation
    (readers see partial writes), slow partition listing, unsafe schema changes,
    no time travel/rollback.
A2. The table is a LOG OF SNAPSHOTS; each snapshot lists its exact data files, and
    a commit ATOMICALLY swaps a metadata pointer to a new snapshot.
A3. OPTIMISTIC CONCURRENCY: a writer commits against the base snapshot it read; if
    the current pointer moved, the commit is rejected and the writer retries.
A4. Old data files reference stable column IDs, so rename/drop/reorder can't
    silently mismatch data (the Hive name-based failure mode).
A5. MERGE-ON-READ: cheap writes (append deltas), reads merge base+deltas until a
    background compaction folds them in.

=============================================================================
YOUR TASK
=============================================================================
1. commit_append(snapshots, current_id, base_id, new_files):
   - if base_id != current_id: raise ConflictError.
   - else append a new snapshot = snapshots[base_id] | frozenset(new_files);
     return (new_snapshots_list, index_of_new_snapshot).
   Treat snapshots as immutable (return a NEW list; don't mutate the input).
2. files_at(snapshots, snapshot_id): return snapshots[snapshot_id].
"""

from __future__ import annotations


class ConflictError(Exception):
    """Optimistic commit lost the race — re-read and retry."""


def commit_append(snapshots: list, current_id: int, base_id: int,
                  new_files: set) -> tuple:
    # TODO(you)
    raise NotImplementedError


def files_at(snapshots: list, snapshot_id: int) -> frozenset:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_commit_append(snapshots, current_id, base_id, new_files):
    if base_id != current_id:
        raise ConflictError(
            f"base={base_id} but current={current_id}; re-read and retry")
    new_snap = snapshots[base_id] | frozenset(new_files)
    new_list = snapshots + [new_snap]
    return new_list, len(new_list) - 1


def _ref_files_at(snapshots, snapshot_id):
    return snapshots[snapshot_id]


# =============================================================================
# TESTS
# =============================================================================

def _run(commit_fn, files_fn) -> None:
    snaps = [frozenset()]                            # v0: empty table
    cur = 0
    # Writer A appends f1 -> v1.
    snaps, cur = commit_fn(snaps, cur, base_id=0, new_files={"f1"})
    assert cur == 1 and files_fn(snaps, 1) == frozenset({"f1"})

    # Two writers both read base=1. B commits first.
    snaps, cur = commit_fn(snaps, cur, base_id=1, new_files={"b"})
    assert cur == 2
    # A commits against STALE base=1 -> conflict.
    try:
        commit_fn(snaps, cur, base_id=1, new_files={"a"})
        raise AssertionError("should have conflicted")
    except ConflictError:
        pass
    # A retries against the new current -> succeeds; both files present.
    snaps, cur = commit_fn(snaps, cur, base_id=cur, new_files={"a"})
    assert files_fn(snaps, cur) == frozenset({"f1", "b", "a"})

    # Time travel: earlier snapshots are unchanged.
    assert files_fn(snaps, 0) == frozenset()
    assert files_fn(snaps, 1) == frozenset({"f1"})


def tests() -> None:
    _run(_ref_commit_append, _ref_files_at)
    try:
        _run(commit_append, files_at)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
