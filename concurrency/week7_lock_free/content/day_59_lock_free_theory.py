"""
Day 59: Lock-Free Programming Theory
========================================

Topics Covered:
    CAS, lock-free vs wait-free, ABA problem, linearizability,
    software transactional memory (STM), Python reality check

IMPORTANT: LOCK-FREE IN PYTHON -- A REALITY CHECK
---------------------------------------------------
The concepts in this phase (Days 41-45, 60, 62) are essential interview
knowledge, but you need to understand their relationship to Python:

    Python does NOT have native CAS or atomic operations.

Every "lock-free" data structure in this phase SIMULATES CAS using a
threading.Lock internally.  This is deliberate: the goal is to learn
the ALGORITHMS and REASONING, not to build production lock-free code
in Python.

    WHY learn lock-free concepts in Python?

    1. INTERVIEWS: HRT, Citadel, Jump, Two Sigma, Jane Street all ask
       lock-free questions.  You need to explain CAS, ABA, memory
       ordering, and linearizability regardless of language.

    2. UNDERSTANDING: Python's queue.Queue, multiprocessing.Queue, and
       collections.deque are implemented in C with fine-grained locking
       (or lock-free techniques at the C level).  Understanding lock-free
       theory helps you reason about their behavior and performance.

    3. FREE-THREADED PYTHON (3.13+, PEP 703): With the GIL removed,
       Python WILL need atomic operations.  The new `_pyatomics` module
       and atomic reference counting are built on exactly these concepts.

    WHAT TO SAY IN AN INTERVIEW:

    "Python's GIL makes most lock-free data structures unnecessary at
    the Python level -- queue.Queue and deque are thread-safe under the
    GIL.  But the concepts matter because: (a) I work with C extensions
    that release the GIL, (b) free-threaded Python is coming, and
    (c) system design discussions about lock-free queues and ring
    buffers are language-agnostic."

    IN PRACTICE in Python, you should use:
      - queue.Queue          (thread-safe, bounded, blocking)
      - collections.deque    (thread-safe append/pop under GIL)
      - multiprocessing.Queue (cross-process, lock-based)
      - asyncio.Queue        (single-threaded async, no locks needed)

1. Compare-And-Swap (CAS) -- The Foundation
---------------------------------------------
CAS atomically reads a memory location, compares it to an expected
value, and writes a new value only if the comparison succeeds.

    Thread A calls CAS(&val, 5, 10):
        +--------+       +--------+
        | val: 5 | ----> | val:10 |   SUCCESS (was 5, now 10)
        +--------+       +--------+

    Thread B calls CAS(&val, 5, 7) but val is now 10:
        +--------+       +--------+
        | val:10 | ----> | val:10 |   FAILURE (expected 5, found 10)
        +--------+       +--------+

    On failure the caller retries -- this "optimistic retry loop"
    is the backbone of lock-free code.

2. Lock-Free vs Wait-Free Guarantees
--------------------------------------
    Blocking:   If lock holder stalls, ALL waiters stall.
    Lock-Free:  At least ONE thread always makes progress.
    Wait-Free:  EVERY thread finishes in bounded steps.

    Hierarchy: wait-free > lock-free > obstruction-free > blocking

3. The ABA Problem
--------------------
CAS can be fooled when a value changes A -> B -> A between
the read and the CAS attempt.

    Time -->
    T1: read A .............. CAS(A->C) SUCCESS (wrong!)
    T2: .... write B . write A ....

    Fix: attach a monotonic version counter so (A,v1) != (A,v2).

4. Linearizability
--------------------
An operation is linearizable if it appears to take effect at a
single instant between its invocation and response.

    Thread A: |----[ enqueue(X) ]-----|
    Thread B:      |---[ dequeue()->X ]---|
    Points:   |--------*--------------|       (enqueue commits)
                   |----------*---------|     (dequeue commits)

    If enqueue's point precedes dequeue's, the history matches
    a valid sequential execution -- it is linearizable.
"""

import threading
import time

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates CAS using lock-protected compare-and-swap.
# In production C/C++, you would use __sync_bool_compare_and_swap or
# std::atomic::compare_exchange_weak instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


class AtomicInt:
    """Integer with compare-and-swap semantics (simulated via lock)."""

    def __init__(self, value=0):
        self._value = value
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            return self._value

    def cas(self, expected, desired):
        """Return (success, actual_value)."""
        with self._lock:
            actual = self._value
            if actual == expected:
                self._value = desired
                return True, actual
            return False, actual

    def set(self, value):
        with self._lock:
            self._value = value


# ===================================================================
def demo_cas_increment():
    """Demonstrate a CAS retry loop to atomically increment a counter."""
    print("=" * 60)
    print("DEMO: CAS-Based Atomic Increment (Lock-Free Counter)")
    print("=" * 60)

    counter = AtomicInt(0)
    NUM_THREADS, INCREMENTS = 4, 5000
    total_retries = AtomicInt(0)

    def worker():
        retries = 0
        for _ in range(INCREMENTS):
            while True:
                cur = counter.get()
                ok, _ = counter.cas(cur, cur + 1)
                if ok:
                    break
                retries += 1
        while True:
            c = total_retries.get()
            ok, _ = total_retries.cas(c, c + retries)
            if ok:
                break

    threads = [threading.Thread(target=worker) for _ in range(NUM_THREADS)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0

    expected = NUM_THREADS * INCREMENTS
    actual = counter.get()
    print(f"  Threads: {NUM_THREADS}, increments each: {INCREMENTS}")
    print(f"  Expected: {expected}  Actual: {actual}  Correct: {actual == expected}")
    print(f"  CAS retries: {total_retries.get()}  Time: {elapsed:.4f}s")
    print()


# ===================================================================
def demo_aba_problem():
    """Demonstrate the ABA problem and tagged-pointer mitigation."""
    print("=" * 60)
    print("DEMO: The ABA Problem and Tagged-Pointer Mitigation")
    print("=" * 60)

    # --- Part A: Naive CAS fooled by ABA ---
    shared = AtomicInt(100)
    barrier = threading.Barrier(2)
    log = []

    def slow_thread():
        old = shared.get()
        log.append(f"  T1: read value = {old}")
        barrier.wait()
        time.sleep(0.05)
        ok, _ = shared.cas(old, 999)
        log.append(f"  T1: CAS({old}->999) = {'SUCCESS' if ok else 'FAIL'}")
        if ok:
            log.append("  T1: CAS succeeded but value was changed underneath!")

    def fast_thread():
        barrier.wait()
        shared.set(200)
        log.append("  T2: changed 100 -> 200")
        shared.set(100)
        log.append("  T2: changed 200 -> 100 (ABA!)")

    t1 = threading.Thread(target=slow_thread)
    t2 = threading.Thread(target=fast_thread)
    t1.start(); t2.start(); t1.join(); t2.join()

    print("  --- Naive CAS (no version tag) ---")
    for e in log:
        print(e)

    # --- Part B: Tagged CAS detects ABA ---
    class TaggedAtomic:
        def __init__(self, val=0):
            self._val, self._ver, self._lock = val, 0, threading.Lock()
        def get(self):
            with self._lock:
                return self._val, self._ver
        def cas(self, exp_val, exp_ver, new_val):
            with self._lock:
                if self._val == exp_val and self._ver == exp_ver:
                    self._val, self._ver = new_val, self._ver + 1
                    return True
                return False
        def set(self, val):
            with self._lock:
                self._val, self._ver = val, self._ver + 1

    tagged = TaggedAtomic(100)
    barrier2 = threading.Barrier(2)
    log2 = []

    def slow_tagged():
        val, ver = tagged.get()
        log2.append(f"  T1: read val={val}, ver={ver}")
        barrier2.wait()
        time.sleep(0.05)
        ok = tagged.cas(val, ver, 999)
        log2.append(f"  T1: CAS(val={val},ver={ver}->999) = {'SUCCESS' if ok else 'FAIL'}")

    def fast_tagged():
        barrier2.wait()
        tagged.set(200)
        log2.append("  T2: set 200 (ver incremented)")
        tagged.set(100)
        log2.append("  T2: set 100 (ver incremented again)")

    t3 = threading.Thread(target=slow_tagged)
    t4 = threading.Thread(target=fast_tagged)
    t3.start(); t4.start(); t3.join(); t4.join()

    print("\n  --- Tagged CAS (with version counter) ---")
    for e in log2:
        print(e)
    print("  Tagged CAS correctly detected the ABA change!")
    print()


# ===================================================================
def demo_progress_guarantees():
    """Compare lock-based blocking vs lock-free progress."""
    print("=" * 60)
    print("DEMO: Lock-Free vs Blocking Progress Guarantees")
    print("=" * 60)

    results = {"lock": [], "cas": []}
    lock = threading.Lock()

    def lock_worker(tid, stall=False):
        with lock:
            if stall:
                time.sleep(0.3)
        results["lock"].append((tid, time.perf_counter()))

    t0_lock = time.perf_counter()
    ts = [threading.Thread(target=lock_worker, args=(0, True))]
    time.sleep(0.01)
    ts += [threading.Thread(target=lock_worker, args=(i,)) for i in range(1, 4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    print("  Lock-based (thread 0 holds lock 300ms):")
    for tid, stamp in sorted(results["lock"]):
        label = "STALLED holder" if tid == 0 else "BLOCKED waiting"
        print(f"    Thread {tid}: {stamp - t0_lock:.3f}s  ({label})")

    counter = AtomicInt(0)

    def cas_worker(tid, stall=False):
        if stall:
            time.sleep(0.3)
        while True:
            c = counter.get()
            ok, _ = counter.cas(c, c + 1)
            if ok:
                break
        results["cas"].append((tid, time.perf_counter()))

    t0_cas = time.perf_counter()
    ts2 = [threading.Thread(target=cas_worker, args=(0, True))]
    ts2 += [threading.Thread(target=cas_worker, args=(i,)) for i in range(1, 4)]
    for t in ts2:
        t.start()
    for t in ts2:
        t.join()

    print("\n  Lock-free CAS (thread 0 slow 300ms):")
    for tid, stamp in sorted(results["cas"]):
        label = "SLOW thread" if tid == 0 else "NOT blocked"
        print(f"    Thread {tid}: {stamp - t0_cas:.3f}s  ({label})")
    print("\n  Lock-free threads 1-3 complete immediately despite thread 0.")
    print()


# ===================================================================
def demo_exponential_backoff():
    """Show how exponential backoff reduces CAS contention."""
    print("=" * 60)
    print("DEMO: Exponential Backoff Under CAS Contention")
    print("=" * 60)

    N_THREADS, INCREMENTS = 8, 2000

    def run_test(use_backoff):
        ctr = AtomicInt(0)
        fails = AtomicInt(0)

        def worker():
            local_f = 0
            for _ in range(INCREMENTS):
                delay = 0.0001
                while True:
                    c = ctr.get()
                    ok, _ = ctr.cas(c, c + 1)
                    if ok:
                        break
                    local_f += 1
                    if use_backoff:
                        time.sleep(delay)
                        delay = min(delay * 2, 0.005)
            while True:
                c = fails.get()
                ok, _ = fails.cas(c, c + local_f)
                if ok:
                    break

        threads = [threading.Thread(target=worker) for _ in range(N_THREADS)]
        t0 = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return ctr.get(), fails.get(), time.perf_counter() - t0

    val1, f1, t1 = run_test(False)
    val2, f2, t2 = run_test(True)
    expected = N_THREADS * INCREMENTS
    print(f"  {N_THREADS} threads x {INCREMENTS} increments = {expected}")
    print(f"  Without backoff: value={val1} retries={f1} time={t1:.4f}s")
    print(f"  With backoff:    value={val2} retries={f2} time={t2:.4f}s")
    print("  Backoff trades wall-clock time for reduced wasted CPU cycles.")
    print()


CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstdint>

// --- compare_exchange_weak vs strong ---
// weak may fail spuriously (on LL/SC architectures like ARM).
// Use weak in retry loops (cheaper per attempt).
// Use strong when a single attempt must be decisive.

std::atomic<int> shared_val{0};

// CAS retry loop -- the universal lock-free pattern.
// Replaces Python's simulated CAS with a real atomic instruction.
void cas_increment(std::atomic<int>& val) {
    int expected = val.load(std::memory_order_relaxed);
    while (!val.compare_exchange_weak(
               expected,                        // updated on failure
               expected + 1,                    // desired value
               std::memory_order_release,       // success ordering
               std::memory_order_relaxed)) {    // failure ordering
        // On failure, 'expected' is reloaded automatically.
        // Loop retries with the fresh value -- no explicit re-read.
    }
}

// --- fetch_add: atomic read-modify-write (no CAS loop needed) ---
std::atomic<uint64_t> counter{0};
// uint64_t old = counter.fetch_add(1, std::memory_order_relaxed);
// Replaces Python's lock-protected counter += 1.

// --- compare_exchange_strong: for conditional updates ---
// bool cas_ok = val.compare_exchange_strong(
//     expected, desired,
//     std::memory_order_acq_rel);     // acquire on load + release on store
// Use when you cannot afford a spurious failure (e.g., one-shot decisions).

// KEY: CAS retry loop + fetch_add cover 90% of lock-free algorithms.
"""

# ===================================================================
if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 59: LOCK-FREE PROGRAMMING THEORY")
    print("*" * 60)
    print()

    demo_cas_increment()
    demo_aba_problem()
    demo_progress_guarantees()
    demo_exponential_backoff()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("  1. CAS is the atomic building block of lock-free algorithms.")
    print("     It reads, compares, and conditionally writes in one step.")
    print("  2. Lock-free guarantees system-wide progress (no deadlock).")
    print("     Wait-free is stronger: every thread finishes in bounded steps.")
    print("  3. The ABA problem fools CAS when a value changes A->B->A.")
    print("     Tagged pointers (value + version counter) defeat it.")
    print("  4. Linearizability means each operation appears to happen at")
    print("     a single instant -- the correctness standard for concurrent")
    print("     data structures.")
    print("  5. Exponential backoff reduces contention in CAS retry loops,")
    print("     preventing thundering-herd CPU waste.")
    print("  6. SOFTWARE TRANSACTIONAL MEMORY (STM): treat memory operations")
    print("     like database transactions -- begin, read/write, commit/abort.")
    print("     Reads and writes are tentative; at commit time, the runtime")
    print("     checks for conflicts and retries if another transaction")
    print("     modified the same location.  Easier to program than CAS")
    print("     (composable, no ABA), but higher overhead per operation.")
    print("     Used in Haskell (GHC STM), Clojure (refs), and research.")
    print("     Not used in HFT (overhead too high) but an interview topic.")
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Herlihy, "Wait-Free Synchronization" (1991, PDF) — the consensus
#   hierarchy proving CAS is universal and why weaker primitives cannot build
#   wait-free objects —
#   https://cs.brown.edu/~mph/Herlihy91/p124-herlihy.pdf
# - Herlihy & Wing, "Linearizability" (1990, PDF) — the formal definition of
#   the correctness condition every lock-free structure must meet —
#   https://cs.brown.edu/~mph/HerlihyW90/p463-herlihy.pdf
# - Shavit & Touitou, "Software Transactional Memory" (1995, PDF) — the
#   original STM paper: memory ops as composable transactions with
#   commit/abort —
#   https://groups.csail.mit.edu/tds/papers/Shavit/ShavitTouitou-podc95.pdf
# - Wikipedia, "ABA problem" — how A->B->A fools a naive CAS and the tagged-
#   pointer and hazard-pointer defenses —
#   https://en.wikipedia.org/wiki/ABA_problem
# =============================================================================
