"""
Day 33: Lock-Free Concepts
===========================

Lock-free programming lets threads make progress without mutual-exclusion locks.
Pure lock-free structures are hard in Python (no hardware CAS), but the ideas
appear in queue.SimpleQueue, the GIL internals, and C extensions.

Theory
------

1) Compare-And-Swap (CAS)
   - Atomically: read a location; if it holds the expected value, write a new
     value; otherwise report failure.  CAS(addr, expected, desired) -> bool.
   - Hardware provides this as a single instruction (x86 CMPXCHG, ARM LDREX).

    INTERVIEW: "What is lock-free programming?" → Lock-free algorithms
    guarantee that at least one thread makes progress in finite steps, even
    if other threads are suspended. They use atomic compare-and-swap (CAS)
    instructions instead of locks. A CAS retry loop is lock-free because a
    CAS failure means another thread succeeded. Lock-free structures avoid
    deadlock and priority inversion but are harder to implement correctly.

2) Lock-Free vs Wait-Free
   - Lock-free: at least ONE thread makes progress in finite steps, even if
     others stall.  A CAS retry loop is lock-free.
   - Wait-free: EVERY thread finishes in bounded steps.  Strictly stronger.
   - Lock-based: NEITHER -- a suspended lock holder blocks everyone.

3) Atomic Operations in CPython
   - The GIL makes single-bytecode ops effectively atomic (implementation
     detail, NOT a language guarantee).
   - Atomic: list.append, dict[k]=v, simple variable read/write, deque.append.
   - NOT atomic: i += 1, list slicing, check-then-act (multiple bytecodes).

4) queue.SimpleQueue
   - Unbounded FIFO added in 3.7 with reentrant put() (safe in signal
     handlers).  put() relies on GIL-atomic deque.append; only get() locks.
   - No maxsize, no task_done/join, no put-side blocking.

5) The ABA Problem
   - CAS succeeds erroneously when value goes A -> B -> A.  CAS sees A and
     believes nothing changed, but underlying state may differ.
   - Fix: attach a monotonic version tag -- (A,1) -> (B,2) -> (A,3).

    INTERVIEW: "What is the ABA problem?" → In a CAS loop, the value
    changes from A to B and back to A. CAS sees A and succeeds, but the
    underlying state may have changed (e.g., a node was freed and
    reallocated). The fix is to attach a monotonic version counter: (A,1)
    differs from (A,3) even though the value is the same.
"""

import threading
import time
import queue
import dis


# ---------------------------------------------------------------------------
# CAS Register (used by multiple demos)
# ---------------------------------------------------------------------------

class CASRegister:
    """Compare-and-swap register implemented with a lock (NOT truly lock-free).
    Emulates the CAS interface for teaching the retry-loop pattern."""

    def __init__(self, initial=0):
        self._value = initial
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            return self._value

    def compare_and_swap(self, expected, desired):
        """Return True if swap succeeded."""
        with self._lock:
            if self._value == expected:
                self._value = desired
                return True
            return False


# ---------------------------------------------------------------------------
# Demo 1: CAS simulation -- retry loop
# ---------------------------------------------------------------------------

def demo_cas_simulation():
    """Threads increment a shared counter via CAS retry loops."""
    print("=" * 60)
    print("DEMO 1: CAS Simulation (Compare-And-Swap Retry Loop)")
    print("=" * 60)

    register = CASRegister(initial=0)
    per_thread = 5_000
    num_threads = 4
    cas_attempts = [0] * num_threads

    def cas_increment(tid):
        for _ in range(per_thread):
            while True:
                cas_attempts[tid] += 1
                old = register.get()
                if register.compare_and_swap(old, old + 1):
                    break

    threads = []
    start = time.perf_counter()
    for tid in range(num_threads):
        t = threading.Thread(target=cas_increment, args=(tid,))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = per_thread * num_threads
    actual = register.get()
    retries = sum(cas_attempts) - expected
    print(f"  Expected: {expected}  Actual: {actual}  "
          f"({'CORRECT' if actual == expected else 'WRONG'})")
    print(f"  CAS retries: {retries}  Elapsed: {elapsed:.3f}s")
    print()


# ---------------------------------------------------------------------------
# Demo 2: CAS counter vs Lock counter
# ---------------------------------------------------------------------------

def demo_cas_counter():
    """Compare CAS-based counter against a Lock-based counter."""
    print("=" * 60)
    print("DEMO 2: CAS Counter vs Lock Counter")
    print("=" * 60)

    increments = 10_000
    num_threads = 4
    total = increments * num_threads

    # Lock-based
    lock_counter = [0]
    lock = threading.Lock()

    def lock_inc():
        for _ in range(increments):
            with lock:
                lock_counter[0] += 1

    start = time.perf_counter()
    threads = [threading.Thread(target=lock_inc) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lock_time = time.perf_counter() - start

    # CAS-based
    cas_reg = CASRegister(0)

    def cas_inc():
        for _ in range(increments):
            while True:
                old = cas_reg.get()
                if cas_reg.compare_and_swap(old, old + 1):
                    break

    start = time.perf_counter()
    threads = [threading.Thread(target=cas_inc) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    cas_time = time.perf_counter() - start

    print(f"  Lock counter: {lock_counter[0]} in {lock_time:.3f}s")
    print(f"  CAS  counter: {cas_reg.get()} in {cas_time:.3f}s")
    print(f"  Both correct: {lock_counter[0] == total and cas_reg.get() == total}")
    print()
    print("  NOTE: Simulated CAS is slower here because it acquires a lock")
    print("  internally.  Real hardware CAS shines under low contention by")
    print("  avoiding context-switch overhead.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: queue.SimpleQueue benchmark
# ---------------------------------------------------------------------------

def demo_simple_queue():
    """Benchmark SimpleQueue vs Queue under producer-consumer workload."""
    print("=" * 60)
    print("DEMO 3: queue.SimpleQueue vs queue.Queue Benchmark")
    print("=" * 60)

    num_items = 50_000
    num_producers = 2
    num_consumers = 2
    items_per_role = num_items // num_producers

    def run_benchmark(q, label):
        barrier = threading.Barrier(num_producers + num_consumers)

        def producer():
            barrier.wait()
            for i in range(items_per_role):
                q.put(i)

        def consumer():
            barrier.wait()
            for _ in range(items_per_role):
                try:
                    q.get(timeout=1.0)
                except Exception:
                    pass

        threads = []
        for _ in range(num_producers):
            threads.append(threading.Thread(target=producer))
        for _ in range(num_consumers):
            threads.append(threading.Thread(target=consumer))

        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start
        print(f"  {label:>15s}: {elapsed:.3f}s  ({num_items / elapsed:,.0f} items/s)")

    run_benchmark(queue.Queue(), "Queue")
    run_benchmark(queue.SimpleQueue(), "SimpleQueue")
    print()
    print("  SimpleQueue is typically faster because put() skips lock")
    print("  acquisition, relying on GIL-atomic deque.append instead.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Atomic operations and the ABA problem
# ---------------------------------------------------------------------------

def demo_atomic_ops():
    """Show which CPython operations are atomic and demonstrate the ABA problem."""
    print("=" * 60)
    print("DEMO 4: Atomic vs Non-Atomic Operations + ABA Problem")
    print("=" * 60)

    print("\n  ATOMIC under CPython GIL (single bytecode):")
    print("  - x = value           (STORE_FAST)")
    print("  - L.append(item)      (C-level list_append)")
    print("  - D[key] = value      (STORE_SUBSCR)")
    print("  - deque.append(item)  (C-level, used by SimpleQueue)")

    print("\n  NOT ATOMIC (multiple bytecodes):")
    print("  - x += 1              (LOAD + ADD + STORE)")

    def increment():
        x = 0
        x += 1

    print("\n  Bytecode for 'x += 1':")
    dis.dis(increment)

    # Prove non-atomicity with a race
    print("  Race condition with += (no lock):")
    shared = [0]

    def racy_inc():
        for _ in range(50_000):
            shared[0] += 1

    threads = [threading.Thread(target=racy_inc) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    expected = 200_000
    actual = shared[0]
    print(f"  Expected: {expected}")
    print(f"  Actual:   {actual}  (lost {expected - actual} increments)")

    # --- ABA Problem ---
    print()
    print("-" * 60)
    print("  THE ABA PROBLEM")
    print("-" * 60)
    print("  Thread reads A, sleeps.  Another thread does A->B->A.")
    print("  Original thread wakes, CAS(A, new) succeeds incorrectly.")
    print()

    reg = CASRegister(initial=100)
    log = []

    def aba_modifier():
        time.sleep(0.01)
        reg.compare_and_swap(100, 999)   # A -> B
        log.append("  Modifier: 100 -> 999")
        reg.compare_and_swap(999, 100)   # B -> A
        log.append("  Modifier: 999 -> 100 (ABA!)")

    def aba_victim():
        old = reg.get()
        log.append(f"  Victim reads: {old}")
        time.sleep(0.05)
        ok = reg.compare_and_swap(old, old + 1)
        log.append(f"  Victim CAS({old}, {old+1}): "
                   f"{'succeeded (WRONG!)' if ok else 'failed'}")

    t1 = threading.Thread(target=aba_victim)
    t2 = threading.Thread(target=aba_modifier)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    for entry in log:
        print(entry)
    print()
    print("  FIX: use versioned pair (value, version) so CAS detects")
    print("  the version changed even when the value looks the same.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("Day 26: Lock-Free Concepts")
    print("*" * 60)
    print()

    demo_cas_simulation()
    demo_cas_counter()
    demo_simple_queue()
    demo_atomic_ops()

    print("=" * 60)
    print("All demos complete.")
    print("=" * 60)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Maurice Herlihy — "Wait-Free Synchronization" -- the CAS/consensus
#   foundation
#   https://cs.brown.edu/~mph/Herlihy91/p124-herlihy.pdf
# - Python docs: queue.SimpleQueue — an unbounded FIFO with a simpler, C-level
#   fast path
#   https://docs.python.org/3/library/queue.html#queue.SimpleQueue
# - PEP 703 — biased reference counting and atomic ops without the GIL
#   https://peps.python.org/pep-0703/
# =============================================================================
