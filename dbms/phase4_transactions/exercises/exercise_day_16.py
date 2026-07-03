"""
Exercise — Day 16: Locking, 2PL & Deadlock Detection

Probed at: DE Shaw, Uber, Amazon, Google.

-----------------------------------------------------------------------------
PROBLEM (SIMULATION — SQLite locks the whole DB; we model row locks)
-----------------------------------------------------------------------------
Implement a small lock manager and a deadlock detector:
  1. `compatible(held, requested)` — the S/X lock matrix (S/S is the only compat).
  2. `LockManager.try_acquire(item, tid, mode)` — grant (record) or return the
     set of txns to WAIT for.
  3. `detect_deadlock(waits_for)` — find a cycle in the waits-for graph and
     return it (deterministically), or None.
  4. `resolve(waits_for)` — if a cycle exists, pick a deterministic victim
     (highest tid) to abort; return the victim or None.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the S/X lock compatibility matrix. Which single pair is compatible?
Q2. What are the two phases of TWO-PHASE LOCKING, and what extra does STRICT 2PL
    add (and prevent)?
Q3. Define a deadlock in terms of the waits-for graph.
Q4. Give three ways to handle deadlocks and say which is prevention vs recovery.
Q5. Why does row-level locking allow more concurrency than table-level locking,
    and when would an engine ESCALATE from row to table locks?

--- ANSWERS ---
A1. request-S on held-S = compatible; S/X, X/S, X/X all conflict. Only shared+
    shared coexist ("readers don't block readers; a writer blocks everyone").
A2. Growing phase (only acquire locks) then shrinking phase (only release);
    never acquire after releasing. STRICT 2PL holds ALL locks until commit/abort,
    which additionally prevents cascading aborts (no one reads uncommitted data
    that may roll back). 2PL yields a serializable schedule.
A3. A cycle in the waits-for graph: a set of txns each waiting for a lock held by
    the next, forming a closed loop so none can proceed.
A4. Detection+abort a victim (recovery), lock ordering / acquire in a global order
    (prevention), timeouts (recovery-ish), wait-die / wound-wait (prevention).
A5. Row locks let two txns write DIFFERENT rows of the same table concurrently;
    table locks serialize the whole table. An engine escalates when a single txn
    holds so many row locks that tracking them costs more than one table lock.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from enum import Enum


class Mode(Enum):
    SHARED = "S"
    EXCLUSIVE = "X"


def compatible(held: Mode, requested: Mode) -> bool:
    # TODO(you): only S/S is compatible
    raise NotImplementedError


class LockManager:
    def __init__(self) -> None:
        # TODO(you): holders[item] = {tid: Mode}
        raise NotImplementedError

    def try_acquire(self, item: str, tid: int, mode: Mode) -> set[int]:
        # TODO(you): return set of conflicting holders (empty => granted+recorded)
        raise NotImplementedError

    def release_all(self, tid: int) -> None:
        # TODO(you): drop all of tid's locks (strict-2PL release at commit/abort)
        raise NotImplementedError


def detect_deadlock(waits_for: dict[int, set[int]]) -> list[int] | None:
    # TODO(you): DFS for a cycle; return it (e.g. [1,2,1]) or None
    raise NotImplementedError


def resolve(waits_for: dict[int, set[int]]) -> int | None:
    # TODO(you): if a cycle exists, return a deterministic victim tid, else None
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_compatible(held: Mode, requested: Mode) -> bool:
    return held == Mode.SHARED and requested == Mode.SHARED


class _RefLockManager:
    def __init__(self) -> None:
        self.holders: dict[str, dict[int, Mode]] = {}

    def try_acquire(self, item: str, tid: int, mode: Mode) -> set[int]:
        blockers = {
            h for h, m in self.holders.get(item, {}).items()
            if h != tid and not _ref_compatible(m, mode)
        }
        if blockers:
            return blockers
        self.holders.setdefault(item, {})[tid] = mode
        return set()

    def release_all(self, tid: int) -> None:
        for item in list(self.holders):
            self.holders[item].pop(tid, None)
            if not self.holders[item]:
                del self.holders[item]


def _ref_detect(waits_for: dict[int, set[int]]) -> list[int] | None:
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in waits_for}
    stack: list[int] = []

    def dfs(n: int) -> list[int] | None:
        color[n] = GRAY
        stack.append(n)
        for m in sorted(waits_for.get(n, ())):
            if color.get(m, WHITE) == GRAY:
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
            cyc = dfs(node)
            if cyc:
                return cyc
    return None


def _ref_resolve(waits_for: dict[int, set[int]]) -> int | None:
    cycle = _ref_detect(waits_for)
    if cycle is None:
        return None
    return max(set(cycle))  # deterministic victim: highest tid in the cycle


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # lock matrix
    assert _ref_compatible(Mode.SHARED, Mode.SHARED) is True
    assert _ref_compatible(Mode.SHARED, Mode.EXCLUSIVE) is False
    assert _ref_compatible(Mode.EXCLUSIVE, Mode.SHARED) is False
    assert _ref_compatible(Mode.EXCLUSIVE, Mode.EXCLUSIVE) is False

    # shared locks coexist; a writer is blocked by both readers
    lm = _RefLockManager()
    assert lm.try_acquire("A", 1, Mode.SHARED) == set()
    assert lm.try_acquire("A", 2, Mode.SHARED) == set()
    assert lm.try_acquire("A", 3, Mode.EXCLUSIVE) == {1, 2}

    # exclusive excludes everyone
    lm2 = _RefLockManager()
    assert lm2.try_acquire("B", 1, Mode.EXCLUSIVE) == set()
    assert lm2.try_acquire("B", 2, Mode.SHARED) == {1}
    lm2.release_all(1)
    assert lm2.try_acquire("B", 2, Mode.SHARED) == set()  # now free

    # stage a deadlock and detect it
    lm3 = _RefLockManager()
    assert lm3.try_acquire("A", 1, Mode.EXCLUSIVE) == set()
    assert lm3.try_acquire("B", 2, Mode.EXCLUSIVE) == set()
    w1 = lm3.try_acquire("B", 1, Mode.EXCLUSIVE)   # T1 waits for T2
    w2 = lm3.try_acquire("A", 2, Mode.EXCLUSIVE)   # T2 waits for T1
    waits_for = {1: w1, 2: w2}
    cycle = _ref_detect(waits_for)
    assert cycle is not None and set(cycle) == {1, 2}
    assert _ref_resolve(waits_for) == 2            # highest-tid victim

    # acyclic waits-for -> no deadlock, no victim
    assert _ref_detect({2: {1}}) is None
    assert _ref_resolve({2: {1}}) is None

    # aborting the victim breaks the cycle: survivor can proceed
    lm3.release_all(2)
    assert lm3.try_acquire("A", 1, Mode.EXCLUSIVE) == set()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
