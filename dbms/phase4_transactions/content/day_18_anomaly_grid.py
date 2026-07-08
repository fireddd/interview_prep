"""
=============================================================================
Day 18 — The Anomaly Grid, Write Skew & Picking an Isolation Level
=============================================================================

Probed at: DE Shaw (this grid is a signature question), Amazon, Stripe, Google.

This ties Days 15-17 together into the one table every interviewer draws, adds
the two anomalies the basic grid leaves out (LOST UPDATE, WRITE SKEW), and gives
you a decision procedure for choosing a level. The grid is exposed as a DATA
STRUCTURE so it is testable, not just printed.

-----------------------------------------------------------------------------
THE FULL ANOMALY GRID  (P = permitted, prevented = blocked)
-----------------------------------------------------------------------------
    level             | dirty | lost   | non-repeat | phantom | write
                      | read  | update | read       | read    | skew
    ------------------+-------+--------+------------+---------+-------
    READ UNCOMMITTED  |  P    |  P     |   P        |  P      |  P
    READ COMMITTED    | prev  |  P     |   P        |  P      |  P
    REPEATABLE READ   | prev  | prev   |  prev      |  P      |  P
    SNAPSHOT (SI)     | prev  | prev   |  prev      | prev    |  P   <-- SI!
    SERIALIZABLE      | prev  | prev   |  prev      | prev    | prev

Note the two-part story on the strong end:
- SNAPSHOT ISOLATION (Postgres RR, InnoDB default) prevents phantoms too but
  STILL permits WRITE SKEW — the anomaly that only true SERIALIZABLE kills.
- The bare SQL-standard REPEATABLE READ permits phantoms (lock-based, gaps open);
  MVCC engines close that gap. We show both rows so you can speak to either.

-----------------------------------------------------------------------------
THE TWO ANOMALIES THE BASIC GRID OMITS
-----------------------------------------------------------------------------
- LOST UPDATE: two txns read the same row, each computes a new value from what it
  read, both write back; one write silently overwrites the other. Classic
  read-modify-write race on a counter/balance. Fixed by REPEATABLE READ (first-
  committer-wins / SELECT ... FOR UPDATE / atomic `SET x = x + 1`).
- WRITE SKEW: two txns read an OVERLAPPING set, each writes a DIFFERENT row, each
  write is legal given what THAT txn read, but together they break an invariant.
  The canonical case: SI lets both pass; only SERIALIZABLE stops it.

-----------------------------------------------------------------------------
WRITE SKEW — THE CANONICAL "TWO DOCTORS ON CALL" EXAMPLE
-----------------------------------------------------------------------------
Invariant: AT LEAST ONE doctor must remain on call.
Start: Alice = on_call, Bob = on_call.
  T1 (Alice): reads "2 on call" -> safe to go off -> sets Alice = off.
  T2 (Bob):   reads "2 on call" -> safe to go off -> sets Bob   = off.
Under SNAPSHOT ISOLATION both read the same snapshot (2 on call), both writes
touch DIFFERENT rows (no write-write conflict), both commit -> ZERO on call.
Invariant violated, yet neither txn did anything wrong in isolation.

Why SI misses it: SI only detects write-WRITE conflicts (same row). Write skew is
a read-write dependency cycle across DIFFERENT rows. SERIALIZABLE (Postgres SSI,
or `SELECT ... FOR UPDATE` to take a lock, or a materialized conflict) catches it.

-----------------------------------------------------------------------------
HOW TO PICK A LEVEL (say this, not "always serializable")
-----------------------------------------------------------------------------
- Default to your engine's default (Postgres READ COMMITTED / InnoDB RR) and go
  UP only where an invariant demands it — stronger levels cost concurrency and
  add serialization-failure retries.
- Read-modify-write on one row (counter, balance)? Prevent LOST UPDATE: atomic
  `SET x = x + 1`, or `SELECT ... FOR UPDATE`, or REPEATABLE READ.
- Invariant spanning MULTIPLE rows (on-call count, double-booking, overdraft
  across accounts)? You need SERIALIZABLE or an explicit lock — SI is not enough.
- Analytics/reporting needing a stable point-in-time? SNAPSHOT/REPEATABLE READ.
=============================================================================
"""

from __future__ import annotations

# Anomalies in standard strength order (left = weakest to trip).
ANOMALIES = ["dirty_read", "lost_update", "non_repeatable_read",
             "phantom_read", "write_skew"]

# Isolation levels in strength order. "SNAPSHOT" is listed explicitly because it
# is where SI sits: it blocks phantoms but permits write skew.
LEVELS = ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ",
          "SNAPSHOT", "SERIALIZABLE"]

# The grid: level -> {anomaly -> True(permitted) / False(prevented)}.
# This is the single source of truth; the printer and tests both read it.
ANOMALY_GRID: dict[str, dict[str, bool]] = {
    "READ UNCOMMITTED": {
        "dirty_read": True, "lost_update": True, "non_repeatable_read": True,
        "phantom_read": True, "write_skew": True},
    "READ COMMITTED": {
        "dirty_read": False, "lost_update": True, "non_repeatable_read": True,
        "phantom_read": True, "write_skew": True},
    "REPEATABLE READ": {
        "dirty_read": False, "lost_update": False, "non_repeatable_read": False,
        "phantom_read": True, "write_skew": True},
    "SNAPSHOT": {
        "dirty_read": False, "lost_update": False, "non_repeatable_read": False,
        "phantom_read": False, "write_skew": True},
    "SERIALIZABLE": {
        "dirty_read": False, "lost_update": False, "non_repeatable_read": False,
        "phantom_read": False, "write_skew": False},
}


def permits(level: str, anomaly: str) -> bool:
    """True if `level` still PERMITS `anomaly`. The importable, testable helper."""
    return ANOMALY_GRID[level][anomaly]


def strongest_needed(*forbidden: str) -> str:
    """Weakest level that PREVENTS all `forbidden` anomalies (a real design call).

    Walk from the weakest level up; return the first that blocks every anomaly
    the caller cannot tolerate.
    """
    for level in LEVELS:
        if all(not permits(level, a) for a in forbidden):
            return level
    raise ValueError(f"no level prevents all of {forbidden}")


def render_grid() -> str:
    """Render ANOMALY_GRID as an aligned text table (P / prevented)."""
    short = {"dirty_read": "dirty", "lost_update": "lost",
             "non_repeatable_read": "non-rep", "phantom_read": "phantom",
             "write_skew": "w-skew"}
    lines = []
    header = f"{'level':<18}" + "".join(f"{short[a]:>10}" for a in ANOMALIES)
    lines.append(header)
    lines.append("-" * len(header))
    for level in LEVELS:
        cells = "".join(
            f"{'P' if permits(level, a) else 'prev':>10}" for a in ANOMALIES
        )
        lines.append(f"{level:<18}{cells}")
    return "\n".join(lines)


# --- Write skew simulation ---------------------------------------------------

def simulate_on_call(serializable: bool) -> int:
    """Two doctors both try to go off-call from the same snapshot.

    Returns the number left on call AFTER both txns. Under snapshot isolation
    (serializable=False) both read "2 on call" and both go off -> 0 (write skew).
    Under serializable=True the second txn re-checks against the first's commit
    (predicate/lock conflict) and is refused -> 1 remains. SIMULATION of SI vs
    SSI, not the real SQLite engine.
    """
    on_call = {"alice": True, "bob": True}

    def count_on_call(view: dict[str, bool]) -> int:
        return sum(1 for v in view.values() if v)

    # T1 and T2 each take a snapshot of the shared state.
    snap_t1 = dict(on_call)
    snap_t2 = dict(on_call)

    # T1: safe to leave iff >= 2 on call in ITS snapshot.
    if count_on_call(snap_t1) >= 2:
        on_call["alice"] = False   # T1 commits first

    # T2: under SI it still sees its OLD snapshot (2 on call) -> also leaves.
    #     under SERIALIZABLE it must validate against the CURRENT state, sees the
    #     read-write conflict with T1's commit, and is aborted (no write).
    view_for_t2 = on_call if serializable else snap_t2
    if count_on_call(view_for_t2) >= 2:
        on_call["bob"] = False

    return count_on_call(on_call)


def demo_print_grid() -> None:
    print("Demo 1: the full anomaly grid (single source of truth = ANOMALY_GRID)")
    print(render_grid())
    # Structural invariant: each level is monotonically >= as strong as the prior
    # (once an anomaly is prevented, no stronger level re-permits it).
    for anomaly in ANOMALIES:
        seen_prevented = False
        for level in LEVELS:
            if not permits(level, anomaly):
                seen_prevented = True
            elif seen_prevented:
                raise AssertionError(f"{level} re-permits {anomaly} (non-monotonic)")
    print("  [ok] grid is monotonic: strength only ever ADDS prevention")


def demo_write_skew() -> None:
    print("Demo 2: WRITE SKEW — SI lets both doctors leave; SERIALIZABLE stops it")
    si_result = simulate_on_call(serializable=False)
    ser_result = simulate_on_call(serializable=True)
    print(f"  snapshot isolation -> {si_result} on call (INVARIANT VIOLATED)")
    print(f"  serializable       -> {ser_result} on call (safe)")
    assert si_result == 0        # write skew: nobody on call
    assert ser_result == 1       # serializable preserves the invariant
    # This is precisely why SI != serializable.
    assert permits("SNAPSHOT", "write_skew") is True
    assert permits("SERIALIZABLE", "write_skew") is False


def demo_pick_a_level() -> None:
    print("Demo 3: choosing the weakest level that is still safe")
    # Just need no dirty reads? READ COMMITTED suffices.
    assert strongest_needed("dirty_read") == "READ COMMITTED"
    # Counter race (lost update)? REPEATABLE READ.
    assert strongest_needed("lost_update") == "REPEATABLE READ"
    # Reporting needs a stable predicate (no phantoms)? SNAPSHOT.
    assert strongest_needed("phantom_read") == "SNAPSHOT"
    # Multi-row invariant (write skew)? Only SERIALIZABLE.
    assert strongest_needed("write_skew") == "SERIALIZABLE"
    print("  dirty_read -> READ COMMITTED")
    print("  lost_update -> REPEATABLE READ")
    print("  phantom_read -> SNAPSHOT")
    print("  write_skew -> SERIALIZABLE (nothing weaker prevents it)")


def main() -> None:
    demo_print_grid()
    print()
    demo_write_skew()
    print()
    demo_pick_a_level()
    print("\nAll demos ran (grid as data + write-skew SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Memorize the grid: each stronger level prevents strictly MORE anomalies —
#   dirty < lost update < non-repeatable < phantom < write skew, knocked out in
#   that order as you go READ UNCOMMITTED -> ... -> SERIALIZABLE.
# - LOST UPDATE (two read-modify-writes clobber each other) is fixed at REPEATABLE
#   READ / SELECT ... FOR UPDATE / atomic `SET x = x + 1` — don't do it in app code.
# - WRITE SKEW is the headline: two txns read an overlapping set, each writes a
#   DIFFERENT row, both legal alone, together they break an invariant. SNAPSHOT
#   ISOLATION PERMITS it (only sees write-write conflicts); only SERIALIZABLE
#   (SSI, or an explicit lock) prevents it. This is why SI != serializable.
# - Pick the WEAKEST level that protects your invariant: default engine level,
#   go up only where correctness demands, because stronger = less concurrency +
#   more serialization-failure retries.
# - Multi-row invariants (on-call count, double-booking, cross-account overdraft)
#   need SERIALIZABLE or explicit locking — snapshot isolation is not enough.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Berenson et al. — "A Critique of ANSI SQL Isolation Levels" (SIGMOD 1995)
#   — the phenomena definitions and why Snapshot Isolation needs its own row —
#   https://arxiv.org/pdf/cs/0701157
# - PostgreSQL — Transaction Isolation — Read Committed / Repeatable Read
#   (snapshot) / Serializable, with a worked write-skew example —
#   https://www.postgresql.org/docs/current/transaction-iso.html
# - Ports & Grittner — "Serializable Snapshot Isolation in PostgreSQL" (VLDB
#   2012) — how SSI catches the read-write dependency cycle that IS write skew —
#   https://www.drkp.net/papers/ssi-vldb12.pdf
# =============================================================================
