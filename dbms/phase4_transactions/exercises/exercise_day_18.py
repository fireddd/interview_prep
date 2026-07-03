"""
Exercise — Day 18: The Anomaly Grid, Write Skew & Picking a Level

Probed at: DE Shaw (signature question), Amazon, Stripe, Google.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
1. Build the anomaly grid as a DATA STRUCTURE (level -> {anomaly -> permitted?})
   and a `permits(level, anomaly)` accessor.
2. Implement `strongest_needed(*forbidden)` — the WEAKEST level that prevents all
   the given anomalies (the real "which level do I pick?" decision).
3. Implement `simulate_on_call(serializable)` — the two-doctors write-skew demo:
   under snapshot isolation both go off call (invariant violated -> returns 0);
   under serializable the second is refused (returns 1).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Define WRITE SKEW and give the canonical example.
Q2. Which is the ONLY isolation level that prevents write skew, and why do
    snapshot isolation / repeatable read miss it?
Q3. Define LOST UPDATE and give two ways to prevent it.
Q4. Order the five anomalies (dirty, lost update, non-repeatable, phantom, write
    skew) by the strength required to prevent each.
Q5. You have a multi-row invariant (e.g. "at least one doctor on call"). What is
    the correct isolation choice, and what cheaper alternative exists at READ
    COMMITTED?

--- ANSWERS ---
A1. Two txns read an overlapping data set, each then writes a DIFFERENT row; each
    write is valid given what that txn read, but together they break an invariant.
    Canonical: two on-call doctors each read "2 on call", each goes off duty ->
    zero on call.
A2. Only SERIALIZABLE. Snapshot isolation detects only write-WRITE conflicts
    (same row); write skew is a read-write conflict across DIFFERENT rows, so no
    write-write conflict fires and both commit.
A3. Two txns read the same row, each computes a new value from what it read, both
    write back; one silently overwrites the other. Prevent with an atomic
    read-modify-write (`SET x = x + 1`), `SELECT ... FOR UPDATE`, or REPEATABLE
    READ (first-committer-wins).
A4. dirty (READ COMMITTED) < lost update / non-repeatable (REPEATABLE READ) <
    phantom (SNAPSHOT) < write skew (SERIALIZABLE). Each needs a strictly stronger
    level than the one before.
A5. Use SERIALIZABLE (or explicit locking). At READ COMMITTED you can materialize
    the conflict with `SELECT ... FOR UPDATE` on the rows the invariant depends on
    (take a lock so the two txns serialize on that read).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

ANOMALIES = ["dirty_read", "lost_update", "non_repeatable_read",
             "phantom_read", "write_skew"]
LEVELS = ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ",
          "SNAPSHOT", "SERIALIZABLE"]


def build_grid() -> dict[str, dict[str, bool]]:
    """Return level -> {anomaly -> True(permitted)/False(prevented)}."""
    # TODO(you): fill in the standard grid (see Day 18 content).
    raise NotImplementedError


def permits(grid: dict[str, dict[str, bool]], level: str, anomaly: str) -> bool:
    # TODO(you): look up whether `level` permits `anomaly`
    raise NotImplementedError


def strongest_needed(grid: dict[str, dict[str, bool]], *forbidden: str) -> str:
    # TODO(you): weakest level (scan LEVELS) that prevents all `forbidden`
    raise NotImplementedError


def simulate_on_call(serializable: bool) -> int:
    # TODO(you): two doctors both try to go off-call from the same snapshot;
    # return how many remain on call afterward.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_grid() -> dict[str, dict[str, bool]]:
    P, x = True, False   # P = permitted, x = prevented
    return {
        "READ UNCOMMITTED": dict(zip(ANOMALIES, [P, P, P, P, P])),
        "READ COMMITTED":   dict(zip(ANOMALIES, [x, P, P, P, P])),
        "REPEATABLE READ":  dict(zip(ANOMALIES, [x, x, x, P, P])),
        "SNAPSHOT":         dict(zip(ANOMALIES, [x, x, x, x, P])),
        "SERIALIZABLE":     dict(zip(ANOMALIES, [x, x, x, x, x])),
    }


def _ref_permits(grid, level, anomaly) -> bool:
    return grid[level][anomaly]


def _ref_strongest_needed(grid, *forbidden) -> str:
    for level in LEVELS:
        if all(not _ref_permits(grid, level, a) for a in forbidden):
            return level
    raise ValueError(f"no level prevents all of {forbidden}")


def _ref_simulate_on_call(serializable: bool) -> int:
    on_call = {"alice": True, "bob": True}
    count = lambda view: sum(1 for v in view.values() if v)
    snap_t2 = dict(on_call)

    # T1 leaves if its snapshot shows >= 2 on call (commits first).
    if count(on_call) >= 2:
        on_call["alice"] = False

    # T2: SI still sees its old snapshot (2 on call); SERIALIZABLE re-validates
    # against current state and is refused.
    view_for_t2 = on_call if serializable else snap_t2
    if count(view_for_t2) >= 2:
        on_call["bob"] = False

    return count(on_call)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    grid = _ref_build_grid()

    # spot-check key cells
    assert _ref_permits(grid, "READ UNCOMMITTED", "dirty_read") is True
    assert _ref_permits(grid, "READ COMMITTED", "dirty_read") is False
    assert _ref_permits(grid, "SNAPSHOT", "phantom_read") is False
    assert _ref_permits(grid, "SNAPSHOT", "write_skew") is True     # SI misses it
    assert _ref_permits(grid, "SERIALIZABLE", "write_skew") is False

    # monotonic: once prevented, never re-permitted at a stronger level
    for anomaly in ANOMALIES:
        prevented = False
        for level in LEVELS:
            if not _ref_permits(grid, level, anomaly):
                prevented = True
            else:
                assert not prevented, f"{level} re-permits {anomaly}"

    # picking the weakest safe level
    assert _ref_strongest_needed(grid, "dirty_read") == "READ COMMITTED"
    assert _ref_strongest_needed(grid, "lost_update") == "REPEATABLE READ"
    assert _ref_strongest_needed(grid, "non_repeatable_read") == "REPEATABLE READ"
    assert _ref_strongest_needed(grid, "phantom_read") == "SNAPSHOT"
    assert _ref_strongest_needed(grid, "write_skew") == "SERIALIZABLE"
    # combined requirements pick the max
    assert _ref_strongest_needed(grid, "dirty_read", "write_skew") == "SERIALIZABLE"

    # write skew: SI violates the invariant, serializable preserves it
    assert _ref_simulate_on_call(serializable=False) == 0
    assert _ref_simulate_on_call(serializable=True) == 1


if __name__ == "__main__":
    tests()
    print("All tests passed.")
