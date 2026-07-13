"""
=============================================================================
Day 88 — Thread-Safe Store: Optimistic vs Pessimistic Concurrency Control ✚
=============================================================================

Asked (in various forms) at: Uber, Stripe, Optiver, HRT, Amazon, Google.

This is the IN-MEMORY, real-threads companion to `dbms` Day 16b (which shows the
SAME decision at the DATABASE layer with `SELECT ... FOR UPDATE` vs a version
column). The 90-minute prompt: "design a thread-safe key-value store whose
updates never lose a write under contention — and give me BOTH a pessimistic
(lock-per-key) and an optimistic (version + compare-and-swap + retry) update
path. When would you ship each?"

Unlike Day 16b's DB simulation, here the concurrency is REAL: many Python threads
hammer the store and we assert FINAL INVARIANTS after joining them (never assert
that a race occurred — that flakes). See [[day_16b_optimistic_vs_pessimistic]]
in `dbms/phase4_transactions` for the database-layer version of this exact idea.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build an in-memory Store mapping key -> integer value, with an `add(key, delta)`
operation that is a READ-MODIFY-WRITE. Many threads call add() on the SAME key
concurrently. A naive `value[key] = value[key] + delta` LOSES updates: two
threads read the same value, both add, both write — one overwrite is lost.

Provide two correct strategies:
  1. PESSIMISTIC: one lock PER KEY. add() holds the key's lock across the whole
     read-modify-write, so writers serialize. "Assume a conflict; lock first."
  2. OPTIMISTIC: one version PER KEY. add() reads (value, version) WITHOUT a lock,
     computes, then does an atomic COMPARE-AND-SWAP: install the new value only
     if the version is unchanged; else RETRY. "Assume no conflict; detect at
     write time." (This is the CAS/`@Version` pattern — Treiber-stack-style.)

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS  (the heart of it)
-----------------------------------------------------------------------------
INVARIANT (no lost update): after T threads each call add(key, +1) N times, the
  final value is EXACTLY T*N for both the pessimistic and optimistic paths.
PROGRESS: every add() eventually returns (optimistic retries are bounded in
  practice by contention; here they always converge because each CAS that fails
  means some other thread made progress).

Shared data and the primitive guarding each:
  - PESSIMISTIC: `values[key]` guarded by `locks[key]` (a threading.Lock per key)
    held across the ENTIRE read-modify-write.
  - OPTIMISTIC: `(values[key], versions[key])` — read WITHOUT a lock; the swap is
    an atomic CAS. Python has no lock-free CAS on a dict, so we model the single
    atomic compare-and-swap INSTRUCTION with a tiny lock held ONLY for the
    compare+swap moment (NOT across the compute). That short critical section is
    the honest stand-in for a hardware CAS; the point is the lock is not held
    while you compute, so reads/computes run fully in parallel.

-----------------------------------------------------------------------------
PESSIMISTIC vs OPTIMISTIC — the tradeoff (say this out loud)
-----------------------------------------------------------------------------
  PESSIMISTIC (lock-per-key):            OPTIMISTIC (version + CAS + retry):
  - holds the lock across read-modify-    - holds nothing while computing; only
    write, so contenders BLOCK              the swap is atomic
  - no wasted work; each write applies    - a losing thread REDOES its compute
    once                                    (wasted work on conflict)
  - great under HIGH contention (no       - great under LOW contention (retries
    retry storms)                           rare) and read-heavy workloads
  - risk: lock hold time, deadlock if     - risk: retry storms / starvation when
    you take >1 lock (Day 80)               contention is high; no deadlock
  Rule: hot key / heavy contention -> pessimistic. Mostly-uncontended, read-heavy,
  or you want no held locks -> optimistic CAS. (Same call as dbms Day 16b.)

This mirrors the lock-free work in `concurrency/week7_lock_free` (CAS, the ABA
problem, the optimistic retry loop) and `os` seqlocks — optimistic concurrency is
the same idea from the hardware up to the database.

-----------------------------------------------------------------------------
THE ABA PROBLEM — why we compare a VERSION, not the VALUE (the deep cut)
-----------------------------------------------------------------------------
WHY THIS MATTERS: everything above hangs on one word in the CAS — "unchanged."
The whole optimistic scheme is "read a snapshot, then swap only if nothing
changed under me." So the make-or-break question is: how does CAS DECIDE that
nothing changed? If it decides by comparing the VALUE it read against the
value now, it can be fooled. That failure has a name: the ABA problem.

THE SETUP (a value goes A -> B -> A behind a reader's back):
  A thread reads value = A and prepares to CAS. Before its swap lands, OTHER
  threads mutate the slot A -> B and then back B -> A. Our thread finally runs
  its compare-and-swap:
    - a bare VALUE-comparing CAS asks "is the value still A?" -> YES, so it
      SUCCEEDS and installs its update.
    - but the slot is NOT pristine: it churned through B and back. The reader's
      "nothing changed" is a LIE — it missed the whole A->B->A episode.

WHY THE LIE IS DANGEROUS (it's not always harmless):
  For a plain integer counter, A->B->A landing back on A is often benign — the
  arithmetic still adds up. ABA BITES when the value is a REFERENCE or a slot
  whose identity carries hidden state:
    - Lock-free stack (Treiber): thread reads top -> node X (next -> Y). Others
      pop X, pop Y, then push X back. top is node X AGAIN (address reused), so
      a value/pointer CAS "top == X?" succeeds — and sets top = Y, a node that
      was already popped and freed. The stack is now corrupt. The pointer was
      equal; the WORLD it pointed into was not.
    - Reused memory / recycled IDs / a freed-then-reallocated object at the same
      address are the classic ABA landmines: identity looks unchanged, meaning
      changed.

THE DEFENSE — a MONOTONIC VERSION NUMBER (exactly what this store uses):
  Attach a counter to the slot that ONLY EVER INCREASES, and bump it on EVERY
  successful write. CAS then compares the VERSION, not the value:
    A(v0) -> B(v1) -> A(v2).
  The value returned to A, but the version is now v2, not the v0 the reader
  snapshotted. The stale-version CAS ("still v0?") FAILS, the reader retries on
  fresh state, and the intervening mutation can no longer be missed. A raw
  value comparison literally cannot express "it came back different" because
  the value is byte-for-byte identical — only a monotone tag can, because it
  records that WRITES HAPPENED, independent of what value they left behind.
  (This is the @Version column, the seqlock counter, etcd's mod_revision, and
  the "tagged pointer" / double-word CAS that hardware uses to dodge ABA.)

  In THIS file: `_cas()` checks `self._versions[key] != expected_version` and
  bumps `self._versions[key] += 1` on every commit. That version check — NOT a
  value check — is precisely what makes the store ABA-immune. Demo 4 proves the
  mechanism: an interferer bumps the version, and our CAS at the stale version
  is rejected even though it would have to re-derive the same kind of value.
=============================================================================
"""

from __future__ import annotations

import threading


# =============================================================================
# The store — one class, three add() strategies to contrast.
# =============================================================================

class Store:
    """key -> int, with a naive (broken), a pessimistic, and an optimistic add().

    - naive_add: no synchronization -> loses updates under interleaving.
    - pessimistic_add: per-key lock held across read-modify-write.
    - optimistic_add: per-key version + compare-and-swap + retry.
    """

    def __init__(self):
        self._values: dict[str, int] = {}
        self._versions: dict[str, int] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._registry_lock = threading.Lock()      # guards lazy key creation
        # A single lock modeling the atomic COMPARE-AND-SWAP instruction. Held
        # only for the compare+swap moment, never across a compute.
        self._cas_lock = threading.Lock()
        self.retries = 0                             # observability: CAS failures

    def _ensure_key(self, key: str) -> None:
        with self._registry_lock:
            if key not in self._values:
                self._values[key] = 0
                self._versions[key] = 0
                self._locks[key] = threading.Lock()

    def get(self, key: str) -> int:
        return self._values.get(key, 0)

    # -- 0. NAIVE (broken) — read-modify-write with no synchronization --------

    def naive_read(self, key: str) -> int:
        self._ensure_key(key)
        return self._values[key]

    def naive_write(self, key: str, value: int) -> None:
        self._values[key] = value

    # -- 1. PESSIMISTIC — hold the key's lock across the whole RMW ------------

    def pessimistic_add(self, key: str, delta: int) -> None:
        self._ensure_key(key)
        with self._locks[key]:                       # BLOCKS other writers of key
            self._values[key] = self._values[key] + delta

    # -- 2. OPTIMISTIC — read unlocked, then atomic compare-and-swap + retry --

    def _read_versioned(self, key: str) -> tuple[int, int]:
        """Read (value, version) WITHOUT holding a lock (the optimistic read)."""
        return self._values[key], self._versions[key]

    def _cas(self, key: str, expected_version: int, new_value: int) -> bool:
        """Atomic compare-and-swap: install new_value + bump version IFF the
        version is still expected_version. Returns False on a lost race.

        The _cas_lock models a single hardware CAS instruction — held only for
        this compare+swap, never across the caller's compute."""
        with self._cas_lock:
            if self._versions[key] != expected_version:
                return False                         # someone else won -> caller retries
            self._values[key] = new_value
            self._versions[key] += 1
            return True

    def optimistic_add(self, key: str, delta: int) -> None:
        self._ensure_key(key)
        while True:
            value, version = self._read_versioned(key)   # unlocked read
            if self._cas(key, version, value + delta):    # atomic swap
                return
            with self._registry_lock:                     # count contention
                self.retries += 1
            # loop: re-read the now-newer value and try again


# =============================================================================
# Verification helpers — run threads, join, assert final invariant.
# =============================================================================

def _hammer(add_fn, key: str, n_threads: int, per_thread: int) -> None:
    """Fire n_threads that each call add_fn(key, +1) per_thread times; join all."""
    def worker():
        for _ in range(per_thread):
            add_fn(key, 1)
    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


# --- Demos ------------------------------------------------------------------

def demo_naive_loses_update() -> None:
    print("Demo 1: the NAIVE store loses an update (deterministic forced interleave)")
    store = Store()
    # Force the classic interleaving with events so it's reliable, not flaky:
    # T1 reads 0; T2 reads 0 and writes 1; THEN T1 writes its stale 0+1=1.
    t1_has_read = threading.Event()
    t2_has_written = threading.Event()

    def t1():
        v = store.naive_read("x")          # reads 0
        t1_has_read.set()
        t2_has_written.wait()              # let T2 fully apply its +1 first
        store.naive_write("x", v + 1)      # writes stale 1 (clobbers T2)

    def t2():
        t1_has_read.wait()                 # ensure T1 already read 0
        v = store.naive_read("x")          # reads 0
        store.naive_write("x", v + 1)      # writes 1
        t2_has_written.set()

    a, b = threading.Thread(target=t1), threading.Thread(target=t2)
    a.start(); b.start(); a.join(); b.join()
    print(f"  two +1 adds on 0 -> final={store.get('x')} (should be 2)")
    assert store.get("x") == 1             # one update was lost
    print("  [ok] unsynchronized read-modify-write LOSES a write under interleaving")


def demo_pessimistic_no_lost_update() -> None:
    print("\nDemo 2: PESSIMISTIC (lock-per-key) — no lost updates under real threads")
    store = Store()
    _hammer(store.pessimistic_add, "counter", n_threads=8, per_thread=500)
    print(f"  8 threads x 500 adds -> final={store.get('counter')} (expected 4000)")
    assert store.get("counter") == 8 * 500
    print("  [ok] holding the key's lock across read-modify-write serializes writers")


def demo_optimistic_no_lost_update() -> None:
    print("\nDemo 3: OPTIMISTIC (version + CAS + retry) — also exact under real threads")
    store = Store()
    _hammer(store.optimistic_add, "counter", n_threads=8, per_thread=500)
    print(f"  8 threads x 500 adds -> final={store.get('counter')} (expected 4000)")
    assert store.get("counter") == 8 * 500
    # We REPORT retries but do NOT assert on them — the count depends on scheduling
    # and asserting "a race happened" is exactly what flakes (see the track's rule).
    print(f"  CAS retries observed (scheduling-dependent, not asserted): {store.retries}")
    print("  [ok] final value is exact; a losing CAS re-reads and retries")


def demo_optimistic_cas_retry_is_correct() -> None:
    print("\nDemo 4: the CAS-retry LOGIC, proven deterministically (forced conflict)")
    store = Store()
    store._ensure_key("x")
    # Read a snapshot, then let an interfering writer bump the version.
    value, version = store._read_versioned("x")      # (0, 0)
    store.optimistic_add("x", 5)                      # interferer commits -> version 1
    # Our CAS at the STALE version must fail (no lost update slips through).
    assert store._cas("x", expected_version=version, new_value=value + 1) is False
    assert store.get("x") == 5                         # unchanged by the failed CAS
    # A full optimistic_add re-reads the fresh value and converges.
    store.optimistic_add("x", 1)
    assert store.get("x") == 6
    print("  stale CAS at v0 rejected (value stayed 5); retry re-read v1 -> 6")
    print("  [ok] the retry loop is correct by construction, not by lucky timing")


def demo_disjoint_keys_run_parallel() -> None:
    print("\nDemo 5: disjoint keys don't contend (per-key locks / per-key versions)")
    store = Store()
    # Different keys -> pessimistic path takes different locks; no serialization.
    _hammer(store.pessimistic_add, "a", n_threads=4, per_thread=250)
    _hammer(store.optimistic_add, "b", n_threads=4, per_thread=250)
    assert store.get("a") == 1000 and store.get("b") == 1000
    print(f"  key 'a' (pessimistic)={store.get('a')}, key 'b' (optimistic)={store.get('b')}")
    print("  [ok] fine-grained per-key state lets independent keys proceed in parallel")


def main() -> None:
    demo_naive_loses_update()
    demo_pessimistic_no_lost_update()
    demo_optimistic_no_lost_update()
    demo_optimistic_cas_retry_is_correct()
    demo_disjoint_keys_run_parallel()
    print("\nAll demos passed (real threads; final-invariant assertions, no flakiness).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A read-modify-write on shared state LOSES updates without synchronization:
#   two threads read the same value, both add, both write, one overwrite is lost.
#   (Demonstrated deterministically via a forced interleave — never by hoping a
#   race shows up.)
# - PESSIMISTIC fix: one lock PER KEY, held across the ENTIRE read-modify-write, so
#   writers of the same key serialize. No wasted work; best under HIGH contention.
#   Cost: lock hold time, and deadlock risk once you hold >1 lock (Day 80).
# - OPTIMISTIC fix: one VERSION per key; read unlocked, compute, then an atomic
#   COMPARE-AND-SWAP that installs the new value only if the version is unchanged,
#   else RETRY. No lock held while computing -> best under LOW contention and
#   read-heavy load. Cost: wasted recompute on conflict; retry storms when hot.
# - Choose by contention (same call as `dbms` Day 16b): hot key -> pessimistic;
#   mostly-uncontended / read-heavy / want no held locks -> optimistic CAS.
# - ABA: a bare VALUE-comparing CAS can be fooled when a slot goes A->B->A behind
#   the reader — the value matches so CAS wrongly "succeeds," missing the churn
#   (deadly for reused pointers/nodes, e.g. a Treiber stack). Defense: compare a
#   MONOTONIC VERSION that bumps on every write (what this store's _cas does), so
#   the stale-version CAS fails where a value check could not tell it apart.
# - Fine-grained per-key state (a lock or a version per key) lets DISJOINT keys run
#   in parallel; a single global lock would be correct but serialize everything.
# - This is the same optimistic idea as `concurrency/week7_lock_free` (CAS + retry,
#   ABA), `os` seqlocks, etcd/ZooKeeper version writes, and `dbms` Day 16b — from
#   the hardware instruction up to the database row.
# - TEST by asserting FINAL INVARIANTS after joining threads (final == T*N, money
#   conserved), never by asserting a specific interleaving happened.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Optimistic concurrency control — version-check-and-retry —
#   the optimistic half of this store —
#   https://en.wikipedia.org/wiki/Optimistic_concurrency_control
# - Wikipedia: Compare-and-swap — the CAS primitive that makes optimistic
#   updates atomic —
#   https://en.wikipedia.org/wiki/Compare-and-swap
# - Python docs: Lock objects — the pessimistic alternative — locking the
#   key for the update —
#   https://docs.python.org/3/library/threading.html#lock-objects
# =============================================================================
