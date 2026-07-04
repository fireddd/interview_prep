"""
Machine Coding Exercise — Day 88: Thread-Safe Store — Optimistic vs Pessimistic
Time limit: 60 minutes

Asked (in various forms) at: Uber, Stripe, Optiver, HRT, Amazon, Google.
Companion to dbms Day 16b (same decision at the database layer).

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a thread-safe in-memory Store mapping key -> int, with add(key, delta) as a
READ-MODIFY-WRITE. Many threads call add() on the SAME key. Provide BOTH:
  - pessimistic_add: one lock PER KEY, held across the whole read-modify-write.
  - optimistic_add: one VERSION per key; read unlocked, compute, then an atomic
    COMPARE-AND-SWAP that installs the new value only if the version is unchanged,
    else RETRY. (Python has no lock-free CAS on a dict, so model the single
    atomic compare-and-swap with a short lock held ONLY for the swap.)

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. add via either strategy; get(key) reads the current value.
2. Per-key lock (pessimistic) / per-key version (optimistic) so DISJOINT keys
   never contend.
3. INVARIANT: after T threads each call add(key,+1) N times, get(key) == T*N for
   BOTH strategies (no lost updates).
4. Test by asserting FINAL INVARIANTS after joining threads — never by asserting a
   particular interleaving or retry count happened (that flakes).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What anomaly does synchronization here prevent, and how does it arise?
Q2. Pessimistic vs optimistic: what does each hold, and for how long?
Q3. Why report but NOT assert the retry count in a threaded test?
Q4. Which strategy wins under HIGH contention, and which under LOW?
Q5. Why do per-key locks/versions let disjoint keys run in parallel?

--- ANSWERS ---
A1. The LOST UPDATE: two threads read the same value, both add, both write, so one
    overwrite is lost. It arises because read-modify-write is three steps that can
    interleave.
A2. Pessimistic holds the key's lock across the ENTIRE read-modify-write (writers
    block). Optimistic holds nothing while computing; only the compare-and-swap is
    atomic (a short critical section), so it retries instead of blocking.
A3. The retry count depends on the scheduler; asserting it means asserting a race
    occurred, which is flaky. Assert the deterministic invariant (final == T*N)
    instead, and prove the retry LOGIC with a forced (non-threaded) conflict.
A4. High contention -> pessimistic (no retry storms). Low contention / read-heavy
    -> optimistic (no held locks, conflicts rare).
A5. Each key has its own lock/version, so operations on different keys touch
    disjoint state and never serialize against each other.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading


class Store:
    def __init__(self):
        # TODO(you): values dict, versions dict, per-key locks, a registry lock,
        # and a lock modeling the atomic compare-and-swap.
        raise NotImplementedError

    def get(self, key: str) -> int:
        raise NotImplementedError

    def pessimistic_add(self, key: str, delta: int) -> None:
        # TODO(you): hold the key's lock across read-modify-write.
        raise NotImplementedError

    def optimistic_add(self, key: str, delta: int) -> None:
        # TODO(you): read (value, version) unlocked; loop compare-and-swap + retry.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefStore:
    def __init__(self):
        self._values: dict[str, int] = {}
        self._versions: dict[str, int] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._registry = threading.Lock()
        self._cas_lock = threading.Lock()      # models one atomic CAS instruction
        self.retries = 0

    def _ensure(self, key):
        with self._registry:
            if key not in self._values:
                self._values[key] = 0
                self._versions[key] = 0
                self._locks[key] = threading.Lock()

    def get(self, key):
        return self._values.get(key, 0)

    def pessimistic_add(self, key, delta):
        self._ensure(key)
        with self._locks[key]:                 # held across read-modify-write
            self._values[key] += delta

    def _cas(self, key, expected_version, new_value):
        with self._cas_lock:
            if self._versions[key] != expected_version:
                return False
            self._values[key] = new_value
            self._versions[key] += 1
            return True

    def optimistic_add(self, key, delta):
        self._ensure(key)
        while True:
            value = self._values[key]          # unlocked read...
            version = self._versions[key]      # ...of value + version
            if self._cas(key, version, value + delta):
                return
            with self._registry:
                self.retries += 1


# =============================================================================
# TESTS  (real threads; assert FINAL INVARIANTS only)
# =============================================================================

def _hammer(add_fn, key, n_threads, per_thread):
    def worker():
        for _ in range(per_thread):
            add_fn(key, 1)
    ts = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()


def tests() -> None:
    # Pessimistic: no lost updates under contention.
    s = _RefStore()
    _hammer(s.pessimistic_add, "c", 8, 500)
    assert s.get("c") == 8 * 500

    # Optimistic: also exact. Report retries; do NOT assert on them.
    s = _RefStore()
    _hammer(s.optimistic_add, "c", 8, 500)
    assert s.get("c") == 8 * 500

    # Disjoint keys don't contend -> both correct.
    s = _RefStore()
    _hammer(s.pessimistic_add, "a", 4, 250)
    _hammer(s.optimistic_add, "b", 4, 250)
    assert s.get("a") == 1000 and s.get("b") == 1000

    # CAS-retry LOGIC proven deterministically (forced conflict, no threads).
    s = _RefStore()
    s._ensure("x")
    value, version = s._values["x"], s._versions["x"]   # (0, 0)
    s.optimistic_add("x", 5)                             # interferer -> version 1
    assert s._cas("x", version, value + 1) is False     # stale CAS rejected
    assert s.get("x") == 5
    s.optimistic_add("x", 1)                             # retry converges
    assert s.get("x") == 6


if __name__ == "__main__":
    tests()
    print("All tests passed.")
