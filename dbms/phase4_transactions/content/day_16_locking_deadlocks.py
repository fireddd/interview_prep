"""
=============================================================================
Day 16 — Locking, Two-Phase Locking & Deadlocks
=============================================================================

Probed at: DE Shaw, Uber, Amazon, Google — "walk me through a deadlock".

Isolation (Day 15) has to be IMPLEMENTED. One classic implementation is LOCKING:
a txn acquires locks before touching data and (in 2PL) holds them until it ends.
Locks give serializability but create the risk of DEADLOCK — a circular wait.

SQLite uses coarse database-level locking (essentially serializable, one writer),
so we CANNOT stage a fine-grained row-lock deadlock in real SQLite. This lesson
is a small, clearly-labeled IN-PROCESS SIMULATION of a lock manager — a MODEL of
how Postgres/InnoDB row locking behaves, not the real SQLite engine.

-----------------------------------------------------------------------------
SHARED vs EXCLUSIVE LOCKS (the compatibility matrix you must know)
-----------------------------------------------------------------------------
- SHARED (S) lock  — taken to READ. Many txns may hold S on the same item.
- EXCLUSIVE (X) lock — taken to WRITE. Only one holder; excludes all others.

        held ->  |   S    |   X       (rows = what you REQUEST)
        ---------+--------+--------
           S     |  ok    |  WAIT
           X     |  WAIT  |  WAIT

"Readers don't block readers; a writer blocks everyone; anyone blocks a writer."

-----------------------------------------------------------------------------
GRANULARITY: ROW vs TABLE locks
-----------------------------------------------------------------------------
- ROW locks: maximal concurrency (two txns writing different rows don't conflict)
  but more locks to track. InnoDB/Postgres default to row-level.
- TABLE locks: cheap to manage but serialize the whole table. Used for DDL, or
  when a query touches so many rows that per-row locking is wasteful (lock
  ESCALATION promotes many row locks to one table lock).
- SQLite effectively locks the whole DATABASE for a write — the coarsest end.

-----------------------------------------------------------------------------
TWO-PHASE LOCKING (2PL) — the protocol that guarantees serializability
-----------------------------------------------------------------------------
Each txn has two phases and NEVER re-acquires after releasing:
  1. GROWING phase  — only ACQUIRES locks (never releases).
  2. SHRINKING phase — only RELEASES locks (never acquires).
STRICT 2PL (what real engines use) holds ALL locks until COMMIT/ABORT, which
also prevents cascading aborts (nobody reads your uncommitted, soon-to-be-rolled-
back writes). 2PL yields a serializable schedule — at the cost of deadlocks.

-----------------------------------------------------------------------------
DEADLOCK — a circular wait
-----------------------------------------------------------------------------
    T1 holds X(A), wants X(B)          A <--- held by T1
    T2 holds X(B), wants X(A)          B <--- held by T2
        T1 --waits-for--> T2 --waits-for--> T1   (a cycle => deadlock)

Detection: build a WAITS-FOR graph and look for a cycle; break it by ABORTING a
victim (the "deadlock victim", usually the txn with least work done). Prevention:
  - LOCK ORDERING: every txn locks resources in a global order (A before B) so a
    cycle can't form. The single most reliable fix.
  - TIMEOUTS: give up after waiting T ms (simple; can abort non-deadlocked txns).
  - wait-die / wound-wait: timestamp-based schemes that forbid the cyclic wait.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Mode(Enum):
    SHARED = "S"
    EXCLUSIVE = "X"


def compatible(held: Mode, requested: Mode) -> bool:
    """S/S is the only compatible pair; any X conflicts (the lock matrix)."""
    return held == Mode.SHARED and requested == Mode.SHARED


@dataclass
class LockManager:
    """A tiny simulated lock manager over named items.

    SIMULATION ONLY — models Postgres/InnoDB row locking so we can stage a
    deterministic deadlock. Real SQLite locks the whole database and won't show
    this. `holders[item]` = {tid: mode}; `waits_for` edges are derived on demand.
    """
    holders: dict[str, dict[int, Mode]] = field(default_factory=dict)

    def _conflicts(self, item: str, tid: int, mode: Mode) -> set[int]:
        """Which OTHER txns' held locks block `tid` from taking `mode` on item."""
        blockers = set()
        for holder, held in self.holders.get(item, {}).items():
            if holder != tid and not compatible(held, mode):
                blockers.add(holder)
        return blockers

    def try_acquire(self, item: str, tid: int, mode: Mode) -> set[int]:
        """Try to grab a lock. Returns the set of txns we must WAIT for.

        Empty set => granted (and recorded). Non-empty => blocked by those txns.
        """
        blockers = self._conflicts(item, tid, mode)
        if blockers:
            return blockers
        self.holders.setdefault(item, {})[tid] = mode
        return set()

    def release_all(self, tid: int) -> None:
        """Strict-2PL release: drop all of a txn's locks at commit/abort."""
        for item in list(self.holders):
            self.holders[item].pop(tid, None)
            if not self.holders[item]:
                del self.holders[item]


def detect_deadlock(waits_for: dict[int, set[int]]) -> list[int] | None:
    """Find a cycle in a waits-for graph. Returns the cycle as a txn list, or None.

    Deterministic DFS (sorted neighbors) so the reported victim is reproducible.
    This is exactly what a DBMS's deadlock detector does periodically.
    """
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in waits_for}
    stack: list[int] = []

    def dfs(n: int) -> list[int] | None:
        color[n] = GRAY
        stack.append(n)
        for m in sorted(waits_for.get(n, ())):
            if color.get(m, WHITE) == GRAY:          # back-edge -> cycle
                return stack[stack.index(m):] + [m]
            if color.get(m, WHITE) == WHITE:
                found = dfs(m)
                if found:
                    return found
        color[n] = BLACK
        stack.pop()
        return None

    for node in sorted(waits_for):
        if color[node] == WHITE:
            cycle = dfs(node)
            if cycle:
                return cycle
    return None


def demo_lock_matrix() -> None:
    print("Demo 1: the S/X compatibility matrix")
    lm = LockManager()
    assert lm.try_acquire("A", tid=1, mode=Mode.SHARED) == set()   # T1 reads A
    assert lm.try_acquire("A", tid=2, mode=Mode.SHARED) == set()   # T2 also reads
    blocked = lm.try_acquire("A", tid=3, mode=Mode.EXCLUSIVE)      # writer waits
    print(f"  two S-locks coexist on A; an X request is blocked by {sorted(blocked)}")
    assert blocked == {1, 2}


def demo_write_blocks() -> None:
    print("Demo 2: an X lock excludes everyone else")
    lm = LockManager()
    assert lm.try_acquire("B", tid=1, mode=Mode.EXCLUSIVE) == set()
    assert lm.try_acquire("B", tid=2, mode=Mode.SHARED) == {1}   # reader blocked
    assert lm.try_acquire("B", tid=2, mode=Mode.EXCLUSIVE) == {1}  # writer blocked
    print("  T1 holds X(B); both an S and an X request from T2 must wait on T1")


def demo_deadlock_detection() -> None:
    print("Demo 3: DEADLOCK — stage a circular wait and detect it")
    lm = LockManager()
    # T1 locks A, T2 locks B (both succeed).
    assert lm.try_acquire("A", 1, Mode.EXCLUSIVE) == set()
    assert lm.try_acquire("B", 2, Mode.EXCLUSIVE) == set()
    # Now each wants what the other holds -> they wait on each other.
    w1 = lm.try_acquire("B", 1, Mode.EXCLUSIVE)   # T1 waits for T2
    w2 = lm.try_acquire("A", 2, Mode.EXCLUSIVE)   # T2 waits for T1
    waits_for = {1: w1, 2: w2}
    print(f"  waits-for graph: {{1: {sorted(w1)}, 2: {sorted(w2)}}}")
    cycle = detect_deadlock(waits_for)
    print(f"  detected cycle: {cycle}  -> abort a victim to break it")
    assert cycle is not None and set(cycle[:-1]) == {1, 2}
    # Break it: abort victim T2 (release its locks), then T1 proceeds.
    victim = max(waits_for)  # deterministic victim pick (highest tid here)
    lm.release_all(victim)
    assert lm.try_acquire("A", 1, Mode.EXCLUSIVE) == set()  # T1 now gets A
    print(f"  aborted T{victim}; T1 acquires A and makes progress")


def demo_lock_ordering_prevents_deadlock() -> None:
    print("Demo 4: PREVENTION — global lock ORDERING makes a cycle impossible")
    # Both txns lock items in the SAME order (A before B). No cycle can form.
    lm = LockManager()
    order = ["A", "B"]

    def acquire_in_order(tid: int) -> bool:
        for item in order:               # always A then B
            if lm.try_acquire(item, tid, Mode.EXCLUSIVE):
                return False              # would block, but never in a cycle
        return True

    assert acquire_in_order(1) is True    # T1 grabs A then B
    # T2 tries A first and simply WAITS (no cross-hold), so no circular wait.
    assert lm.try_acquire("A", 2, Mode.EXCLUSIVE) == {1}
    waits_for = {2: {1}}                   # only one edge -> acyclic
    assert detect_deadlock(waits_for) is None
    print("  T1 holds A,B; T2 waits on A only -> waits-for is acyclic, no deadlock")


def main() -> None:
    demo_lock_matrix()
    print()
    demo_write_blocks()
    print()
    demo_deadlock_detection()
    print()
    demo_lock_ordering_prevents_deadlock()
    print("\nAll demos ran (in-process SIMULATION of a lock manager).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Locks come in SHARED (read, many holders) and EXCLUSIVE (write, one holder).
#   Rule: readers don't block readers; a writer blocks everyone; anyone blocks a
#   writer. S/S is the only compatible pair.
# - Granularity trades concurrency for bookkeeping: ROW locks maximize concurrency
#   (InnoDB/Postgres default), TABLE locks are cheap but serialize the table;
#   SQLite locks the whole database for a write (coarsest).
# - TWO-PHASE LOCKING (grow-then-shrink, never re-acquire) yields a serializable
#   schedule; STRICT 2PL holds all locks until commit and also prevents cascading
#   aborts. The price of 2PL is the possibility of deadlock.
# - A DEADLOCK is a cycle in the waits-for graph. Engines DETECT it (find the
#   cycle, abort a victim) — we build the graph and DFS for a cycle here.
# - PREVENT deadlocks with global LOCK ORDERING (lock A before B everywhere so no
#   cycle can form — the most reliable fix), timeouts, or wait-die/wound-wait.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - CMU 15-445 — "Two-Phase Locking" lecture notes — S/X lock compatibility,
#   2PL vs strict 2PL, and deadlock detection/prevention —
#   https://15445.courses.cs.cmu.edu/fall2024/notes/17-twophaselocking.pdf
# - PostgreSQL — Explicit Locking — the lock modes, row vs table locking, and
#   the Deadlocks section (detection + victim abort) —
#   https://www.postgresql.org/docs/current/explicit-locking.html
# - MySQL — InnoDB Locking — shared/exclusive, gap and next-key locks, and how
#   InnoDB reports a deadlock —
#   https://dev.mysql.com/doc/refman/8.0/en/innodb-locking.html
# =============================================================================
