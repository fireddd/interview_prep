#!/usr/bin/env python3
"""
Day 36 Exercises: Spinlocks
============================
Phase 5: Synchronization Primitives

Focus: TAS vs TTAS, ticket locks, MCS locks, backoff strategies.
Spinlocks are critical in HFT where the cost of a context switch
(1-15us) exceeds the expected wait time for a lock.

Prerequisites: threading, time, ctypes
"""

import threading
import time
import random
import sys
import statistics
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
╔══════════════════════════════════════════════════════════════════════════╗
║                       DAY 36 QUIZ: SPINLOCKS                          ║
╠══════════════════════════════════════════════════════════════════════════╣

Q1. Why does Test-and-Test-and-Set (TTAS) perform better than
    Test-and-Set (TAS) under contention?

    A) TTAS uses fewer CPU cycles per iteration
    B) TAS always acquires the lock faster
    C) TTAS spins on a local cached copy (read-only), avoiding cache line
       invalidation storms; TAS does an atomic write on every spin
       iteration, causing the cache line to bounce between cores
    D) TTAS uses a different hardware instruction that is faster

    Answer: C
    Explanation: With TAS, every spin iteration executes an atomic RMW
    (xchg/lock cmpxchg), which requires exclusive ownership of the cache
    line. This causes the cache line to bounce (MESI Invalid->Exclusive)
    between all spinning cores on every iteration -- an O(N^2) bus traffic
    storm. TTAS first reads (test) in shared mode; only when the lock
    appears free does it attempt the atomic RMW (test-and-set). This
    dramatically reduces interconnect traffic because shared reads can be
    served from local cache.


Q2. What property does a ticket lock guarantee that a simple TAS spinlock
    does not?

    A) Lower latency in the uncontended case
    B) Fairness -- threads acquire the lock in FIFO order
    C) Better cache utilization
    D) Immunity to priority inversion

    Answer: B
    Explanation: A ticket lock uses two counters: 'next_ticket' (atomically
    incremented to get a position) and 'now_serving'. A thread spins until
    now_serving == my_ticket. This guarantees FIFO ordering -- no thread
    can be starved. Simple TAS/TTAS spinlocks have no fairness guarantee;
    a thread can be unlucky and never win the race for the lock.


Q3. What is the key advantage of MCS locks over ticket locks regarding
    cache behavior?

    A) MCS locks don't use atomic operations
    B) Each thread spins on its OWN cache-local node rather than a shared
       variable, so releasing the lock only invalidates the next waiter's
       cache line (O(1) traffic) instead of all waiters (O(N) traffic)
    C) MCS locks are always faster than ticket locks
    D) MCS locks don't need memory barriers

    Answer: B
    Explanation: In a ticket lock, all waiters spin on the same
    'now_serving' variable. When it's updated, ALL waiters' cache lines
    are invalidated, causing O(N) bus traffic. In an MCS lock, each
    waiter spins on its own node's 'locked' flag. The unlocker only
    writes to the NEXT waiter's node, invalidating one cache line. This
    makes MCS locks scale to many cores.


Q4. When should you prefer spinning over sleeping (blocking)?

    A) Always -- spinning is always faster
    B) When the expected hold time of the lock is less than the cost of
       two context switches (sleep + wake), typically a few microseconds
    C) Only on single-core systems
    D) When the critical section performs I/O

    Answer: B
    Explanation: A context switch costs ~1-15 microseconds (TLB flush,
    cache cold, scheduler overhead). If the lock is held for less time
    than this, spinning wastes less total time than sleeping. In HFT,
    critical sections are often < 1us, making spinlocks ideal. If the
    critical section is long or the thread might block (I/O), sleeping
    is better to avoid wasting CPU cycles.


Q5. What is exponential backoff and why is it used with spinlocks?

    A) A technique to increase the critical section size exponentially
    B) A strategy where each failed lock attempt increases the delay
       before retrying, reducing contention on the cache line and
       interconnect by spacing out atomic operations
    C) A way to decrease lock hold time exponentially
    D) A method to increase thread priority after each failed attempt

    Answer: B
    Explanation: Without backoff, all spinning threads hammer the lock
    simultaneously when it's released, causing a "thundering herd" on
    the cache line. Exponential backoff (delay = min(delay * 2, max_delay)
    after each failure) spreads retries over time, reducing bus traffic.
    The tradeoff: too much backoff adds latency in the uncontended case.
    Randomized backoff (like Ethernet CSMA/CD) further reduces collisions.

╚══════════════════════════════════════════════════════════════════════════╝
"""

# =============================================================================
# EXERCISE 1: Test-and-Set Spinlock with Contention Measurement
# =============================================================================

"""
Exercise 1: Test-and-Set Spinlock with Contention Measurement
--------------------------------------------------------------
Implement both TAS and TTAS spinlocks and measure contention.

Requirements:
  - Implement TASLock with acquire() and release()
  - Implement TTASLock with acquire() and release()
  - Count spin iterations (contention metric) in each
  - Run a shared counter benchmark with N threads
  - Compare spin counts between TAS and TTAS
  - Measure throughput (ops/sec) for each
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 2: Exponential Backoff Spinlock
# =============================================================================

"""
Exercise 2: Exponential Backoff Spinlock
-----------------------------------------
Add exponential backoff to the TTAS spinlock.

Requirements:
  - Implement BackoffLock that extends TTAS with exponential backoff
  - Parameters: min_delay, max_delay (in microseconds)
  - After each failed CAS attempt, sleep for a random duration in
    [0, current_delay], then double current_delay up to max_delay
  - Compare performance against plain TTAS under high contention
  - Test with different backoff parameters to find optimal values
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: Ticket Lock with Fairness Verification
# =============================================================================

"""
Exercise 3: Ticket Lock with Fairness Verification
----------------------------------------------------
Implement a ticket lock and verify FIFO ordering.

Requirements:
  - Implement TicketLock with acquire() and release()
  - Use atomic fetch-and-add for ticket acquisition
  - Record the order threads acquire the lock
  - Verify threads acquire in ticket order (FIFO)
  - Compare fairness vs TAS lock (measure variance in wait times)
  - Handle potential overflow of ticket counters
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: MCS Lock
# =============================================================================

"""
Exercise 4: MCS Lock (Mellor-Crummey and Scott)
-------------------------------------------------
Implement an MCS queue-based spinlock.

Requirements:
  - Implement MCSNode with (locked, next) fields
  - Implement MCSLock with acquire(node) and release(node)
  - Each thread spins on its OWN node's locked flag
  - acquire: append node to queue via CAS on tail, spin on own node
  - release: if no successor, CAS tail to None; else unlock successor
  - Benchmark against ticket lock and TAS lock
  - Verify correctness with concurrent counter increment
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: Benchmark - Spinlock vs threading.Lock
# =============================================================================

"""
Exercise 5: Benchmark - Spinlock vs threading.Lock
----------------------------------------------------
Compare spinlock and threading.Lock performance under varying critical
section lengths.

Requirements:
  - Test with critical section durations: 0, 100ns, 1us, 10us, 100us
  - Test with thread counts: 1, 2, 4, 8
  - Measure total throughput (operations/second)
  - Measure per-operation latency (p50, p99)
  - Display results in a formatted table
  - Explain when each lock type is preferred
"""

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    """Test-and-Set Spinlock with Contention Measurement"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: TAS vs TTAS Spinlock")
    print("=" * 70)

    class TASLock:
        """Test-And-Set spinlock: atomic swap on every iteration."""
        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()  # Simulates atomic CAS
            self.total_spins = 0
            self._stats_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            """Simulate XCHG instruction: atomically set and return old."""
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            spins = 0
            # TAS: every spin does an atomic write
            while self._atomic_exchange(1) == 1:
                spins += 1
            if spins > 0:
                with self._stats_lock:
                    self.total_spins += spins

        def release(self):
            self._locked = 0

    class TTASLock:
        """Test-And-Test-And-Set spinlock: read-only spin, then CAS."""
        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()
            self.total_spins = 0
            self.total_cas_attempts = 0
            self._stats_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            spins = 0
            cas_attempts = 0
            while True:
                # TEST: spin on local cache (read-only, no bus traffic)
                while self._locked == 1:
                    spins += 1

                # TEST-AND-SET: only attempt CAS when lock appears free
                cas_attempts += 1
                if self._atomic_exchange(1) == 0:
                    break
                # CAS failed -- someone else got it, go back to spinning

            if spins > 0 or cas_attempts > 1:
                with self._stats_lock:
                    self.total_spins += spins
                    self.total_cas_attempts += cas_attempts

        def release(self):
            self._locked = 0

    def benchmark_lock(lock_class, name, num_threads, ops_per_thread):
        lock = lock_class()
        counter = [0]

        def worker():
            for _ in range(ops_per_thread):
                lock.acquire()
                counter[0] += 1
                lock.release()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        expected = num_threads * ops_per_thread
        print(f"\n  {name}:")
        print(f"    Threads:     {num_threads}")
        print(f"    Counter:     {counter[0]} (expected {expected}, "
              f"correct: {counter[0] == expected})")
        print(f"    Time:        {elapsed:.4f}s")
        print(f"    Throughput:  {expected / elapsed:.0f} ops/s")
        print(f"    Total spins: {lock.total_spins}")
        if hasattr(lock, 'total_cas_attempts'):
            print(f"    CAS attempts:{lock.total_cas_attempts}")
        return elapsed

    num_threads = 4
    ops = 5000
    print(f"\n  Benchmark: {num_threads} threads x {ops} ops each")

    tas_time = benchmark_lock(TASLock, "TAS Lock", num_threads, ops)
    ttas_time = benchmark_lock(TTASLock, "TTAS Lock", num_threads, ops)

    print(f"\n  TTAS speedup: {tas_time / ttas_time:.2f}x")
    print()


def solution_exercise_2():
    """Exponential Backoff Spinlock"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Exponential Backoff Spinlock")
    print("=" * 70)

    class TTASLock:
        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()
            self.total_spins = 0
            self._stats_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            spins = 0
            while True:
                while self._locked == 1:
                    spins += 1
                if self._atomic_exchange(1) == 0:
                    break
            if spins > 0:
                with self._stats_lock:
                    self.total_spins += spins

        def release(self):
            self._locked = 0

    class BackoffLock:
        """TTAS with exponential backoff."""
        def __init__(self, min_delay_us=1, max_delay_us=1000):
            self._locked = 0
            self._cas_lock = threading.Lock()
            self.min_delay = min_delay_us / 1_000_000  # Convert to seconds
            self.max_delay = max_delay_us / 1_000_000
            self.total_spins = 0
            self.total_backoffs = 0
            self._stats_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            spins = 0
            backoffs = 0
            delay = self.min_delay

            while True:
                # Test phase: spin on cached copy
                while self._locked == 1:
                    spins += 1

                # Test-and-set phase
                if self._atomic_exchange(1) == 0:
                    break

                # Backoff: sleep for random duration, then double delay
                backoffs += 1
                sleep_time = random.uniform(0, delay)
                time.sleep(sleep_time)
                delay = min(delay * 2, self.max_delay)

            if spins > 0 or backoffs > 0:
                with self._stats_lock:
                    self.total_spins += spins
                    self.total_backoffs += backoffs

        def release(self):
            self._locked = 0

    def benchmark(lock, name, num_threads, ops_per_thread):
        counter = [0]

        def worker():
            for _ in range(ops_per_thread):
                lock.acquire()
                counter[0] += 1
                lock.release()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_ops = num_threads * ops_per_thread
        print(f"\n  {name}:")
        print(f"    Correct:  {counter[0] == total_ops}")
        print(f"    Time:     {elapsed:.4f}s")
        print(f"    Ops/s:    {total_ops / elapsed:.0f}")
        print(f"    Spins:    {lock.total_spins}")
        if hasattr(lock, 'total_backoffs'):
            print(f"    Backoffs: {lock.total_backoffs}")
        return elapsed

    num_threads = 8
    ops = 2000
    print(f"\n  High contention: {num_threads} threads x {ops} ops")

    ttas = TTASLock()
    t1 = benchmark(ttas, "TTAS (no backoff)", num_threads, ops)

    # Test different backoff parameters
    configs = [
        (1, 100, "Backoff(1us-100us)"),
        (10, 1000, "Backoff(10us-1ms)"),
        (1, 10000, "Backoff(1us-10ms)"),
    ]

    best_time = float('inf')
    best_name = ""
    for min_d, max_d, name in configs:
        lock = BackoffLock(min_delay_us=min_d, max_delay_us=max_d)
        t = benchmark(lock, name, num_threads, ops)
        if t < best_time:
            best_time = t
            best_name = name

    print(f"\n  Best configuration: {best_name} ({best_time:.4f}s)")
    print(f"  vs TTAS baseline: {t1:.4f}s")
    print()


def solution_exercise_3():
    """Ticket Lock with Fairness Verification"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Ticket Lock with Fairness Verification")
    print("=" * 70)

    class TicketLock:
        def __init__(self):
            self.next_ticket = 0
            self.now_serving = 0
            self._ticket_lock = threading.Lock()  # Simulates atomic FAA
            self.total_spins = 0
            self._stats_lock = threading.Lock()

        def _fetch_and_add_ticket(self):
            """Simulate atomic fetch-and-add for ticket counter."""
            with self._ticket_lock:
                my_ticket = self.next_ticket
                self.next_ticket += 1
                return my_ticket

        def acquire(self):
            my_ticket = self._fetch_and_add_ticket()
            spins = 0
            while self.now_serving != my_ticket:
                spins += 1
                time.sleep(0)  # yield the GIL so the serving thread can
                               # release; a bare busy-spin starves it for a
                               # full ~5ms GIL quantum per handoff (hangs).
            if spins > 0:
                with self._stats_lock:
                    self.total_spins += spins
            return my_ticket  # Return ticket for fairness tracking

        def release(self):
            self.now_serving += 1

    class TASLock:
        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            while self._atomic_exchange(1) == 1:
                pass
            return -1  # No ticket

        def release(self):
            self._locked = 0

    # Fairness test
    print("\n--- Fairness Verification ---")

    ticket_lock = TicketLock()
    acquisition_order = []
    order_lock = threading.Lock()
    num_threads = 8
    acquisitions_per_thread = 100

    def fairness_worker(tid):
        local_acquisitions = []
        for _ in range(acquisitions_per_thread):
            ticket = ticket_lock.acquire()
            with order_lock:
                acquisition_order.append((ticket, tid))
            # Small critical section
            time.sleep(0.00001)
            ticket_lock.release()

    threads = [threading.Thread(target=fairness_worker, args=(i,))
               for i in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Check FIFO ordering
    tickets_in_order = [t for t, _ in acquisition_order]
    is_fifo = all(tickets_in_order[i] <= tickets_in_order[i+1]
                  for i in range(len(tickets_in_order) - 1))
    print(f"  Ticket Lock FIFO ordering: {is_fifo}")
    print(f"  Total acquisitions: {len(acquisition_order)}")

    # Count per-thread acquisitions (should be roughly equal)
    thread_counts = {}
    for _, tid in acquisition_order:
        thread_counts[tid] = thread_counts.get(tid, 0) + 1

    counts = list(thread_counts.values())
    print(f"  Per-thread acquisitions: {dict(sorted(thread_counts.items()))}")
    print(f"  Std deviation: {statistics.stdev(counts):.1f} "
          f"(lower = more fair)")

    # Compare with TAS lock fairness
    print("\n--- TAS Lock Fairness Comparison ---")
    tas_lock = TASLock()
    tas_order = []

    def tas_worker(tid):
        for _ in range(acquisitions_per_thread):
            tas_lock.acquire()
            with order_lock:
                tas_order.append(tid)
            time.sleep(0.00001)
            tas_lock.release()

    threads = [threading.Thread(target=tas_worker, args=(i,))
               for i in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    tas_counts = {}
    for tid in tas_order:
        tas_counts[tid] = tas_counts.get(tid, 0) + 1

    tas_count_vals = list(tas_counts.values())
    print(f"  Per-thread acquisitions: {dict(sorted(tas_counts.items()))}")
    print(f"  Std deviation: {statistics.stdev(tas_count_vals):.1f}")
    print(f"\n  Ticket lock is {'more' if statistics.stdev(counts) < statistics.stdev(tas_count_vals) else 'less'} fair than TAS")
    print()


def solution_exercise_4():
    """MCS Lock"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: MCS Lock")
    print("=" * 70)

    class MCSNode:
        __slots__ = ['locked', 'next']
        def __init__(self):
            self.locked = False
            self.next = None

    class MCSLock:
        def __init__(self):
            self.tail = None
            self._tail_lock = threading.Lock()  # Simulates CAS on tail
            self.total_spins = 0
            self._stats_lock = threading.Lock()

        def _cas_tail(self, expected, desired):
            """CAS on the tail pointer."""
            with self._tail_lock:
                if self.tail is expected:
                    self.tail = desired
                    return True, expected
                return False, self.tail

        def _swap_tail(self, new_node):
            """Atomic swap on tail, returns old tail."""
            with self._tail_lock:
                old = self.tail
                self.tail = new_node
                return old

        def acquire(self, node):
            node.next = None
            node.locked = True

            # Atomically set self as tail, get predecessor
            predecessor = self._swap_tail(node)

            if predecessor is not None:
                # Queue was non-empty: link ourselves and spin on OUR node
                predecessor.next = node
                spins = 0
                while node.locked:
                    spins += 1
                if spins > 0:
                    with self._stats_lock:
                        self.total_spins += spins
            # else: queue was empty, we got the lock immediately

        def release(self, node):
            if node.next is None:
                # No known successor -- try to set tail to None
                success, _ = self._cas_tail(node, None)
                if success:
                    return  # No one waiting, lock released

                # CAS failed: someone is enqueuing, wait for them to link
                while node.next is None:
                    pass

            # Unlock successor (they spin on their own node.locked)
            node.next.locked = False

    # Benchmark
    lock = MCSLock()
    counter = [0]
    num_threads = 8
    ops_per_thread = 5000
    expected = num_threads * ops_per_thread

    # Thread-local storage for MCS nodes
    thread_nodes = {}

    def worker(tid):
        node = MCSNode()
        for _ in range(ops_per_thread):
            lock.acquire(node)
            counter[0] += 1
            lock.release(node)

    print(f"\n  {num_threads} threads x {ops_per_thread} ops each")

    threads = [threading.Thread(target=worker, args=(i,))
               for i in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Counter:     {counter[0]} (expected {expected})")
    print(f"  Correct:     {counter[0] == expected}")
    print(f"  Time:        {elapsed:.4f}s")
    print(f"  Throughput:  {expected / elapsed:.0f} ops/s")
    print(f"  Total spins: {lock.total_spins}")

    # Compare with other lock types
    print("\n--- Comparison with threading.Lock ---")
    py_lock = threading.Lock()
    counter2 = [0]

    def py_worker():
        for _ in range(ops_per_thread):
            with py_lock:
                counter2[0] += 1

    threads = [threading.Thread(target=py_worker) for _ in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    py_elapsed = time.perf_counter() - start

    print(f"  threading.Lock time: {py_elapsed:.4f}s")
    print(f"  MCS Lock time:       {elapsed:.4f}s")
    print(f"  Note: Python's GIL makes threading.Lock very efficient;")
    print(f"  MCS lock advantages show in native code with many cores.")
    print()


def solution_exercise_5():
    """Benchmark: Spinlock vs threading.Lock"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Spinlock vs threading.Lock Benchmark")
    print("=" * 70)

    class SpinLock:
        """Simple TTAS spinlock for benchmarking."""
        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()

        def _atomic_exchange(self, new_val):
            with self._cas_lock:
                old = self._locked
                self._locked = new_val
                return old

        def acquire(self):
            while True:
                while self._locked == 1:
                    pass
                if self._atomic_exchange(1) == 0:
                    return

        def release(self):
            self._locked = 0

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    def busy_wait(duration_ns):
        """Simulate critical section work."""
        if duration_ns == 0:
            return
        end = time.perf_counter_ns() + duration_ns
        while time.perf_counter_ns() < end:
            pass

    def run_benchmark(lock_factory, name, num_threads, cs_duration_ns,
                      num_ops_per_thread):
        lock = lock_factory()
        counter = [0]
        latencies = []
        lat_lock = threading.Lock()

        def worker():
            local_lats = []
            for _ in range(num_ops_per_thread):
                t0 = time.perf_counter_ns()
                if hasattr(lock, 'acquire'):
                    lock.acquire()
                    counter[0] += 1
                    busy_wait(cs_duration_ns)
                    lock.release()
                else:
                    with lock:
                        counter[0] += 1
                        busy_wait(cs_duration_ns)
                t1 = time.perf_counter_ns()
                local_lats.append(t1 - t0)
            with lat_lock:
                latencies.extend(local_lats)

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_ops = num_threads * num_ops_per_thread
        sorted_lats = sorted(latencies)
        p50 = sorted_lats[len(sorted_lats) // 2] if sorted_lats else 0
        p99_idx = int(len(sorted_lats) * 0.99)
        p99 = sorted_lats[p99_idx] if sorted_lats else 0

        return {
            'name': name,
            'threads': num_threads,
            'cs_ns': cs_duration_ns,
            'ops_per_sec': total_ops / elapsed,
            'p50_ns': p50,
            'p99_ns': p99,
            'correct': counter[0] == total_ops,
        }

    # Configuration
    cs_durations = [0, 100, 1000, 10000]  # 0, 100ns, 1us, 10us
    thread_counts = [1, 2, 4]
    ops_per_thread = 1000

    cs_labels = {0: "0ns", 100: "100ns", 1000: "1us", 10000: "10us"}

    print(f"\n  Ops per thread: {ops_per_thread}")
    print(f"\n  {'Lock':<15} {'Threads':>7} {'CS Len':>8} "
          f"{'Ops/s':>12} {'p50(ns)':>10} {'p99(ns)':>10} {'OK':>4}")
    print("  " + "-" * 68)

    for cs_ns in cs_durations:
        for n_threads in thread_counts:
            # threading.Lock
            result = run_benchmark(
                threading.Lock, "threading.Lock",
                n_threads, cs_ns, ops_per_thread
            )
            print(f"  {result['name']:<15} {result['threads']:>7} "
                  f"{cs_labels[cs_ns]:>8} {result['ops_per_sec']:>12.0f} "
                  f"{result['p50_ns']:>10.0f} {result['p99_ns']:>10.0f} "
                  f"{'Y' if result['correct'] else 'N':>4}")

            # SpinLock
            result = run_benchmark(
                SpinLock, "SpinLock",
                n_threads, cs_ns, ops_per_thread
            )
            print(f"  {result['name']:<15} {result['threads']:>7} "
                  f"{cs_labels[cs_ns]:>8} {result['ops_per_sec']:>12.0f} "
                  f"{result['p50_ns']:>10.0f} {result['p99_ns']:>10.0f} "
                  f"{'Y' if result['correct'] else 'N':>4}")

    print(f"""
  Analysis:
  - Uncontended (1 thread): Both perform similarly
  - Short CS + many threads: Spinlock avoids context-switch overhead
  - Long CS + many threads: threading.Lock (which uses futex) wins because
    sleeping threads don't waste CPU cycles
  - In real HFT systems (C/C++), spinlocks dominate for sub-microsecond
    critical sections because context switch cost (~1-15us) dwarfs the wait
  - Python's GIL distorts these benchmarks; the principles apply to native code
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    solutions = [
        ("Exercise 1: TAS vs TTAS", solution_exercise_1),
        ("Exercise 2: Exponential Backoff", solution_exercise_2),
        ("Exercise 3: Ticket Lock", solution_exercise_3),
        ("Exercise 4: MCS Lock", solution_exercise_4),
        ("Exercise 5: Spinlock vs Lock Benchmark", solution_exercise_5),
    ]

    if len(sys.argv) > 1:
        try:
            idx = int(sys.argv[1]) - 1
            if 0 <= idx < len(solutions):
                name, func = solutions[idx]
                print(f"\nRunning {name}...\n")
                func()
            else:
                print(f"Invalid exercise number. Use 1-{len(solutions)}")
        except ValueError:
            print("Usage: python exercise_day_36.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
