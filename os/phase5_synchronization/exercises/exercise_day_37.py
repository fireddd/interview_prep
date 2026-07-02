#!/usr/bin/env python3
"""
Day 37 Exercises: Mutexes & Futexes
=====================================
Phase 5: Synchronization Primitives

Focus: Futex fast path, FUTEX_WAIT/WAKE semantics, thundering herd,
adaptive mutexes. Futexes are the foundation of all modern mutex
implementations on Linux -- understanding them is essential for HFT
latency analysis.

Prerequisites: threading, time, ctypes
"""

import threading
import time
import sys
import statistics
import random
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
║                   DAY 37 QUIZ: MUTEXES & FUTEXES                       ║
╠══════════════════════════════════════════════════════════════════════════╣

Q1. What is the "fast path" of a futex-based mutex?

    A) Using a hardware-accelerated lock instruction
    B) The uncontended case where a single atomic CAS in userspace
       acquires the lock without any system call -- the kernel is never
       involved
    C) A path through the kernel that bypasses the scheduler
    D) Using shared memory to avoid IPC overhead

    Answer: B
    Explanation: "Futex" stands for Fast Userspace muTEX. In the
    uncontended case, acquiring the lock is just an atomic CAS on a
    shared integer in userspace -- typically 20-25ns on modern x86.
    The kernel is ONLY involved when there is contention (slow path):
    FUTEX_WAIT puts the thread to sleep, FUTEX_WAKE wakes it up.
    This design gives near-spinlock performance for uncontended locks
    while still allowing efficient sleeping under contention.


Q2. What do FUTEX_WAIT and FUTEX_WAKE do?

    A) FUTEX_WAIT spins on a value; FUTEX_WAKE increments a counter
    B) FUTEX_WAIT atomically checks if *addr == expected and, if so,
       puts the calling thread to sleep on a kernel wait queue;
       FUTEX_WAKE wakes up N threads sleeping on that address
    C) FUTEX_WAIT acquires a kernel mutex; FUTEX_WAKE releases it
    D) Both are busy-wait operations with different priorities

    Answer: B
    Explanation: FUTEX_WAIT(addr, expected): if *addr == expected, sleep
    on the kernel wait queue associated with addr. The check-and-sleep
    is atomic to prevent lost wakeups. If *addr != expected, it returns
    immediately (EAGAIN) -- this prevents sleeping when the lock was
    released between the userspace check and the syscall.
    FUTEX_WAKE(addr, n): wake up to n threads sleeping on addr.
    Typical mutex: FUTEX_WAKE(addr, 1) to wake exactly one waiter.


Q3. What is the "thundering herd" problem with mutexes?

    A) When too many threads are created simultaneously
    B) When all waiting threads are woken up but only one can acquire
       the lock, causing N-1 threads to immediately go back to sleep
       -- wasting CPU and cache resources on futile wakeups
    C) When a mutex is acquired by a thread that doesn't need it
    D) When mutex operations are slower than expected due to cache misses

    Answer: B
    Explanation: If FUTEX_WAKE wakes ALL waiters (wake_all), they all
    contend for the lock, N-1 fail and go back to sleep. Each failed
    thread: (1) wakes up (context switch), (2) attempts CAS (cache line
    bounce), (3) calls FUTEX_WAIT again (syscall). With 100 waiters,
    that is 99 wasted wakeup/sleep cycles. Solution: wake exactly ONE
    thread (FUTEX_WAKE with n=1). This is why pthread_cond_signal()
    (wake one) is preferred over pthread_cond_broadcast() (wake all)
    when only one thread can make progress.


Q4. What is an "adaptive mutex"?

    A) A mutex that changes its implementation based on the OS
    B) A mutex that spins briefly (hoping the lock holder on another
       core releases quickly) before falling back to sleeping, combining
       the low-latency of spinlocks with the CPU-efficiency of blocking
    C) A mutex that adapts to the number of threads
    D) A mutex that uses different algorithms for read vs write

    Answer: B
    Explanation: Adaptive mutexes (used in Solaris, Linux kernel, and
    glibc PTHREAD_MUTEX_ADAPTIVE_NP) spin for a short bounded time
    before calling into the kernel to sleep. The spin phase handles the
    common case where the lock holder is currently running on another
    core and will release soon. If the holder is not running (or the
    spin budget is exhausted), sleeping avoids wasting CPU. The spin
    count is often tuned: Linux uses ~100 iterations; HFT systems may
    tune higher.


Q5. What is the approximate cost of an uncontended mutex lock/unlock
    cycle on modern x86-64?

    A) ~5ns (one clock cycle)
    B) ~15-25ns (one or two atomic operations with memory barriers)
    C) ~500ns-1us (a context switch)
    D) ~10us (a system call)

    Answer: B
    Explanation: An uncontended futex-based mutex costs ~15-25ns: one
    atomic CAS (lock) + one atomic store (unlock), each requiring a
    memory barrier. No syscall is made. For comparison:
      - L1 cache hit: ~1ns
      - Atomic CAS: ~5-15ns
      - Syscall (futex): ~200-500ns
      - Context switch: ~1-15us
    In HFT, the 25ns uncontended mutex cost is often acceptable, but
    under contention (even rare), the tail latency from sleeping can be
    unacceptable -- hence the preference for spinlocks or lock-free.

╚══════════════════════════════════════════════════════════════════════════╝
"""

# =============================================================================
# EXERCISE 1: Measure Mutex Lock/Unlock Latency (Uncontended)
# =============================================================================

"""
Exercise 1: Measure Mutex Lock/Unlock Latency (Uncontended)
-------------------------------------------------------------
Measure the cost of acquiring and releasing a lock when there is zero
contention. This establishes the baseline cost of synchronization.

Requirements:
  - Measure lock/unlock of threading.Lock (uncontended)
  - Perform 1,000,000 iterations for statistical accuracy
  - Report min, median, mean, p99, p99.9, max latencies
  - Compare with the cost of a simple function call (overhead baseline)
  - Measure in nanoseconds using time.perf_counter_ns()
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 2: Contended vs Uncontended Mutex Performance
# =============================================================================

"""
Exercise 2: Contended vs Uncontended Mutex Performance
--------------------------------------------------------
Compare mutex performance as contention increases.

Requirements:
  - Run a shared counter benchmark with 1, 2, 4, 8, 16 threads
  - Each thread performs 100,000 lock/increment/unlock cycles
  - Measure total throughput and per-operation latency
  - Plot how throughput degrades with thread count
  - Measure the contention ratio (time waiting vs working)
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: Futex-Style Mutex
# =============================================================================

"""
Exercise 3: Futex-Style Mutex (CAS Fast Path + Condition Slow Path)
--------------------------------------------------------------------
Implement a mutex that mimics the futex design:
  - State 0: unlocked
  - State 1: locked, no waiters
  - State 2: locked, there are waiters

Fast path (uncontended): CAS 0->1 (no syscall equivalent)
Slow path (contended): set state to 2, wait on Condition (simulates
FUTEX_WAIT)
Unlock: if state was 2, notify one waiter (simulates FUTEX_WAKE)

Requirements:
  - Implement FutexMutex with lock() and unlock()
  - Track fast-path vs slow-path acquisitions
  - Verify correctness with concurrent counter test
  - Compare performance with threading.Lock
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: Thundering Herd Simulation
# =============================================================================

"""
Exercise 4: Thundering Herd - Wake-One vs Wake-All
----------------------------------------------------
Simulate the thundering herd problem using Condition variables.

Requirements:
  - Create a resource protected by a lock
  - N threads wait for the resource to become available
  - Compare two strategies:
      1. notify() -- wake one thread
      2. notify_all() -- wake all threads
  - Measure:
      - Total wakeups (both productive and wasted)
      - Time to complete all operations
      - Number of spurious/wasted wakeups per thread
  - Show that wake-one is more efficient under contention
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: Adaptive Mutex (Spin-Then-Sleep)
# =============================================================================

"""
Exercise 5: Adaptive Mutex (Spin Briefly, Then Sleep)
------------------------------------------------------
Implement a mutex that first spins for a bounded number of iterations,
then falls back to sleeping via a Condition variable.

Requirements:
  - Implement AdaptiveMutex with configurable spin_count
  - Track: spin acquisitions, sleep acquisitions, total spin iterations
  - Test with different spin counts: 0, 10, 100, 1000
  - Test with different critical section lengths: 0ns, 1us, 10us
  - Find the optimal spin count for each critical section length
  - Compare with pure spinlock and pure sleeping mutex
"""

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    """Measure Mutex Lock/Unlock Latency (Uncontended)"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Uncontended Mutex Latency")
    print("=" * 70)

    def measure_latency(func, name, iterations=100000):
        """Measure per-call latency of func."""
        # Warmup
        for _ in range(1000):
            func()

        latencies = []
        for _ in range(iterations):
            start = time.perf_counter_ns()
            func()
            end = time.perf_counter_ns()
            latencies.append(end - start)

        latencies.sort()
        n = len(latencies)
        print(f"\n  {name} ({iterations} iterations):")
        print(f"    Min:    {latencies[0]:>8} ns")
        print(f"    Median: {latencies[n // 2]:>8} ns")
        print(f"    Mean:   {statistics.mean(latencies):>8.1f} ns")
        print(f"    p99:    {latencies[int(n * 0.99)]:>8} ns")
        print(f"    p99.9:  {latencies[int(n * 0.999)]:>8} ns")
        print(f"    Max:    {latencies[-1]:>8} ns")
        return latencies

    # Baseline: empty function call
    def noop():
        pass

    measure_latency(noop, "Baseline (empty function call)")

    # Uncontended mutex lock/unlock
    lock = threading.Lock()

    def lock_unlock():
        lock.acquire()
        lock.release()

    measure_latency(lock_unlock, "threading.Lock acquire+release")

    # Using context manager
    def lock_with():
        with lock:
            pass

    measure_latency(lock_with, "threading.Lock (with statement)")

    # RLock for comparison
    rlock = threading.RLock()

    def rlock_unlock():
        rlock.acquire()
        rlock.release()

    measure_latency(rlock_unlock, "threading.RLock acquire+release")

    # Lock + actual work
    def lock_with_work():
        lock.acquire()
        x = 1 + 1  # noqa: F841 - Minimal work
        lock.release()

    measure_latency(lock_with_work, "Lock + minimal work (x = 1+1)")

    print(f"""
  Key takeaway:
  - Uncontended lock/unlock is very cheap (~100-300ns in Python)
  - Python overhead dominates; in C, futex uncontended is ~15-25ns
  - RLock is slightly more expensive due to ownership tracking
  - The 'with' statement adds minimal overhead vs manual acquire/release
""")


def solution_exercise_2():
    """Contended vs Uncontended Mutex Performance"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Contended vs Uncontended Performance")
    print("=" * 70)

    def benchmark_contention(num_threads, ops_per_thread):
        lock = threading.Lock()
        counter = [0]
        latencies = []
        lat_lock = threading.Lock()
        wait_time = [0]
        work_time = [0]
        time_lock = threading.Lock()

        def worker():
            local_lats = []
            local_wait = 0
            local_work = 0
            for _ in range(ops_per_thread):
                t0 = time.perf_counter_ns()
                lock.acquire()
                t1 = time.perf_counter_ns()
                counter[0] += 1  # Critical section
                lock.release()
                t2 = time.perf_counter_ns()

                local_lats.append(t2 - t0)
                local_wait += (t1 - t0)
                local_work += (t2 - t1)

            with lat_lock:
                latencies.extend(local_lats)
            with time_lock:
                wait_time[0] += local_wait
                work_time[0] += local_work

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_ops = num_threads * ops_per_thread
        sorted_lats = sorted(latencies)
        n = len(sorted_lats)

        total_time = wait_time[0] + work_time[0]
        contention_ratio = wait_time[0] / total_time if total_time > 0 else 0

        return {
            'threads': num_threads,
            'throughput': total_ops / elapsed,
            'p50_ns': sorted_lats[n // 2],
            'p99_ns': sorted_lats[int(n * 0.99)],
            'contention_ratio': contention_ratio,
            'correct': counter[0] == total_ops,
        }

    ops_per_thread = 20000
    thread_counts = [1, 2, 4, 8, 16]

    print(f"\n  Ops per thread: {ops_per_thread}")
    print(f"\n  {'Threads':>8} {'Ops/s':>12} {'p50(ns)':>10} {'p99(ns)':>10} "
          f"{'Contention':>12} {'OK':>4}")
    print("  " + "-" * 58)

    results = []
    for n_threads in thread_counts:
        r = benchmark_contention(n_threads, ops_per_thread)
        results.append(r)
        print(f"  {r['threads']:>8} {r['throughput']:>12.0f} "
              f"{r['p50_ns']:>10} {r['p99_ns']:>10} "
              f"{r['contention_ratio']:>11.1%} "
              f"{'Y' if r['correct'] else 'N':>4}")

    # Scaling analysis
    baseline = results[0]['throughput']
    print(f"\n  Scaling (relative to 1 thread):")
    for r in results:
        scaling = r['throughput'] / baseline
        bar = "#" * int(scaling * 40)
        print(f"    {r['threads']:>2} threads: {scaling:.2f}x  {bar}")

    print(f"""
  Key takeaway:
  - Throughput degrades significantly with contention
  - p99 latency grows much faster than p50 (tail latency)
  - Contention ratio rises toward 100% as threads increase
  - With a trivial critical section, the lock itself is the bottleneck
  - In HFT: minimize lock scope, use lock-free where possible
""")


def solution_exercise_3():
    """Futex-Style Mutex"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Futex-Style Mutex")
    print("=" * 70)

    class FutexMutex:
        """
        Simulates a futex-based mutex:
          State 0: Unlocked
          State 1: Locked, no waiters
          State 2: Locked, there are waiters

        Lock fast path: CAS(0 -> 1) -- no kernel involvement
        Lock slow path: set state to 2, sleep on condition
        Unlock: if state was 2, wake one sleeper
        """
        def __init__(self):
            self._state = 0
            self._internal_lock = threading.Lock()
            self._condition = threading.Condition(self._internal_lock)
            self.fast_path_count = 0
            self.slow_path_count = 0
            self._stats_lock = threading.Lock()

        def _cas(self, expected, desired):
            """Simulate CAS on _state."""
            with self._internal_lock:
                if self._state == expected:
                    self._state = desired
                    return True
                return False

        def lock(self):
            # Fast path: uncontended -- CAS 0 -> 1
            if self._cas(0, 1):
                with self._stats_lock:
                    self.fast_path_count += 1
                return

            # Slow path: contended
            with self._stats_lock:
                self.slow_path_count += 1

            with self._internal_lock:
                # Mark that there are waiters
                while self._state != 0:
                    self._state = 2  # Signal: there are waiters
                    self._condition.wait()  # Sleep (simulates FUTEX_WAIT)
                # Woke up and state is 0 -- acquire
                self._state = 2  # Keep waiter flag if others are waiting

        def unlock(self):
            with self._internal_lock:
                if self._state == 2:
                    # There were waiters -- wake one (simulates FUTEX_WAKE(1))
                    self._state = 0
                    self._condition.notify(1)
                else:
                    # No waiters -- just unlock
                    self._state = 0

    # Correctness test
    print("\n--- Correctness Test ---")
    mutex = FutexMutex()
    counter = [0]
    num_threads = 8
    ops_per_thread = 10000
    expected = num_threads * ops_per_thread

    def worker():
        for _ in range(ops_per_thread):
            mutex.lock()
            counter[0] += 1
            mutex.unlock()

    threads = [threading.Thread(target=worker) for _ in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Threads:        {num_threads}")
    print(f"  Counter:        {counter[0]} (expected {expected})")
    print(f"  Correct:        {counter[0] == expected}")
    print(f"  Time:           {elapsed:.4f}s")
    print(f"  Fast path:      {mutex.fast_path_count}")
    print(f"  Slow path:      {mutex.slow_path_count}")
    fast_pct = mutex.fast_path_count / (mutex.fast_path_count + mutex.slow_path_count) * 100
    print(f"  Fast path %:    {fast_pct:.1f}%")

    # Comparison with threading.Lock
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

    print(f"  threading.Lock: {py_elapsed:.4f}s")
    print(f"  FutexMutex:     {elapsed:.4f}s")
    print(f"  Ratio:          {elapsed / py_elapsed:.2f}x")

    # Uncontended test to show fast path dominance
    print("\n--- Uncontended (Single Thread) ---")
    mutex2 = FutexMutex()
    counter3 = [0]
    single_ops = 50000

    for _ in range(single_ops):
        mutex2.lock()
        counter3[0] += 1
        mutex2.unlock()

    print(f"  Fast path: {mutex2.fast_path_count} / {single_ops} "
          f"({mutex2.fast_path_count / single_ops * 100:.0f}%)")
    print(f"  Slow path: {mutex2.slow_path_count}")
    print(f"  In the uncontended case, 100% of acquisitions use the fast path")
    print()


def solution_exercise_4():
    """Thundering Herd Simulation"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Thundering Herd - Wake-One vs Wake-All")
    print("=" * 70)

    class Resource:
        def __init__(self):
            self.lock = threading.Lock()
            self.condition = threading.Condition(self.lock)
            self.available = False
            self.total_wakeups = 0
            self.wasted_wakeups = 0
            self._wake_lock = threading.Lock()

        def wait_and_consume(self, thread_id):
            """Wait for resource, then consume it."""
            wakeups = 0
            with self.lock:
                while not self.available:
                    self.condition.wait()
                    wakeups += 1
                    if not self.available:
                        # Wasted wakeup: woke up but resource not available
                        with self._wake_lock:
                            self.wasted_wakeups += 1

                # Consume the resource
                self.available = False

            with self._wake_lock:
                self.total_wakeups += wakeups
            return wakeups

        def produce(self, wake_all=False):
            """Make resource available and wake waiters."""
            with self.lock:
                self.available = True
                if wake_all:
                    self.condition.notify_all()
                else:
                    self.condition.notify(1)

    def run_thundering_herd(num_waiters, num_rounds, wake_all, name):
        resource = Resource()
        waiter_wakeups = [0] * num_waiters
        completed = [0]
        completed_lock = threading.Lock()
        all_started = threading.Event()

        def waiter(idx):
            for _ in range(num_rounds):
                wakeups = resource.wait_and_consume(idx)
                waiter_wakeups[idx] += wakeups
                with completed_lock:
                    completed[0] += 1

        # Start all waiters
        threads = [threading.Thread(target=waiter, args=(i,))
                   for i in range(num_waiters)]
        for t in threads:
            t.start()

        time.sleep(0.1)  # Let all threads start waiting

        start = time.perf_counter()

        # Producer: make resource available num_waiters * num_rounds times
        total_productions = num_waiters * num_rounds
        for _ in range(total_productions):
            resource.produce(wake_all=wake_all)
            time.sleep(0.001)  # Small delay to let threads process

        for t in threads:
            t.join(timeout=10)

        elapsed = time.perf_counter() - start

        print(f"\n  {name}:")
        print(f"    Waiters:          {num_waiters}")
        print(f"    Rounds:           {num_rounds}")
        print(f"    Total wakeups:    {resource.total_wakeups}")
        print(f"    Wasted wakeups:   {resource.wasted_wakeups}")
        print(f"    Useful wakeups:   {resource.total_wakeups - resource.wasted_wakeups}")
        if resource.total_wakeups > 0:
            efficiency = (resource.total_wakeups - resource.wasted_wakeups) / resource.total_wakeups * 100
            print(f"    Efficiency:       {efficiency:.1f}%")
        print(f"    Completed:        {completed[0]} / {total_productions}")
        print(f"    Time:             {elapsed:.4f}s")
        print(f"    Per-waiter wakeups: {waiter_wakeups}")

        return resource.wasted_wakeups

    num_waiters = 8
    num_rounds = 5

    wake_one_wasted = run_thundering_herd(
        num_waiters, num_rounds, wake_all=False,
        name="Wake-One (notify)"
    )

    wake_all_wasted = run_thundering_herd(
        num_waiters, num_rounds, wake_all=True,
        name="Wake-All (notify_all) -- THUNDERING HERD"
    )

    print(f"\n  Summary:")
    print(f"    Wake-One wasted wakeups: {wake_one_wasted}")
    print(f"    Wake-All wasted wakeups: {wake_all_wasted}")
    if wake_all_wasted > wake_one_wasted:
        print(f"    Wake-All caused {wake_all_wasted - wake_one_wasted} MORE "
              f"wasted wakeups")
    print(f"""
  Key takeaway:
  - notify_all() wakes ALL waiting threads, but only ONE can acquire the
    resource. The rest do a wasted wake-sleep cycle.
  - With N waiters, wake-all causes O(N) wakeups per event; wake-one
    causes O(1).
  - In HFT: always use wake-one unless ALL threads genuinely need to react
    (e.g., shutdown signal).
  - The Linux kernel FUTEX_WAKE(1) is the default for mutex unlock.
""")


def solution_exercise_5():
    """Adaptive Mutex: Spin Briefly Then Sleep"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Adaptive Mutex (Spin-Then-Sleep)")
    print("=" * 70)

    class AdaptiveMutex:
        """Spin for spin_count iterations, then sleep on a Condition."""
        def __init__(self, spin_count=100):
            self._locked = False
            self._internal_lock = threading.Lock()
            self._condition = threading.Condition(self._internal_lock)
            self.spin_count = spin_count
            self.spin_acquisitions = 0
            self.sleep_acquisitions = 0
            self.total_spin_iters = 0
            self._stats_lock = threading.Lock()

        def acquire(self):
            # Phase 1: Spin (hoping for quick release)
            for i in range(self.spin_count):
                if not self._locked:
                    with self._internal_lock:
                        if not self._locked:
                            self._locked = True
                            with self._stats_lock:
                                self.spin_acquisitions += 1
                                self.total_spin_iters += i + 1
                            return

            # Phase 2: Sleep (contended, spin budget exhausted)
            with self._internal_lock:
                while self._locked:
                    self._condition.wait()
                self._locked = True
                with self._stats_lock:
                    self.sleep_acquisitions += 1
                    self.total_spin_iters += self.spin_count

        def release(self):
            with self._internal_lock:
                self._locked = False
                self._condition.notify(1)

    class PureSpinLock:
        """Spin forever (no sleeping)."""
        def __init__(self):
            self._locked = False
            self._cas_lock = threading.Lock()

        def acquire(self):
            while True:
                if not self._locked:
                    with self._cas_lock:
                        if not self._locked:
                            self._locked = True
                            return

        def release(self):
            self._locked = False

    class PureSleepMutex:
        """Always sleep on contention (spin_count=0)."""
        def __init__(self):
            self._locked = False
            self._internal_lock = threading.Lock()
            self._condition = threading.Condition(self._internal_lock)

        def acquire(self):
            with self._internal_lock:
                while self._locked:
                    self._condition.wait()
                self._locked = True

        def release(self):
            with self._internal_lock:
                self._locked = False
                self._condition.notify(1)

    def busy_wait_ns(ns):
        if ns == 0:
            return
        end = time.perf_counter_ns() + ns
        while time.perf_counter_ns() < end:
            pass

    def benchmark(lock, name, num_threads, ops_per_thread, cs_ns):
        counter = [0]

        def worker():
            for _ in range(ops_per_thread):
                lock.acquire()
                counter[0] += 1
                busy_wait_ns(cs_ns)
                lock.release()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_ops = num_threads * ops_per_thread
        result = {
            'name': name,
            'time': elapsed,
            'ops_per_sec': total_ops / elapsed,
            'correct': counter[0] == total_ops,
        }

        if hasattr(lock, 'spin_acquisitions'):
            total_acq = lock.spin_acquisitions + lock.sleep_acquisitions
            result['spin_pct'] = (lock.spin_acquisitions / total_acq * 100
                                  if total_acq > 0 else 0)
        return result

    num_threads = 4
    ops_per_thread = 2000
    cs_durations = [0, 1000, 10000]  # 0ns, 1us, 10us
    spin_counts = [0, 10, 100, 1000]
    cs_labels = {0: "0ns", 1000: "1us", 10000: "10us"}

    print(f"\n  {num_threads} threads x {ops_per_thread} ops each")

    for cs_ns in cs_durations:
        print(f"\n  --- Critical Section: {cs_labels[cs_ns]} ---")
        print(f"  {'Lock Type':<25} {'Time(s)':>8} {'Ops/s':>10} "
              f"{'Spin%':>7} {'OK':>4}")
        print("  " + "-" * 56)

        # Pure sleep
        lock = PureSleepMutex()
        r = benchmark(lock, "PureSleep", num_threads, ops_per_thread, cs_ns)
        print(f"  {r['name']:<25} {r['time']:>8.4f} {r['ops_per_sec']:>10.0f} "
              f"{'N/A':>7} {'Y' if r['correct'] else 'N':>4}")

        # Adaptive with different spin counts
        for sc in spin_counts:
            if sc == 0:
                continue
            lock = AdaptiveMutex(spin_count=sc)
            name = f"Adaptive(spin={sc})"
            r = benchmark(lock, name, num_threads, ops_per_thread, cs_ns)
            spin_pct = f"{r.get('spin_pct', 0):.0f}%"
            print(f"  {r['name']:<25} {r['time']:>8.4f} "
                  f"{r['ops_per_sec']:>10.0f} {spin_pct:>7} "
                  f"{'Y' if r['correct'] else 'N':>4}")

        # Pure spin
        lock = PureSpinLock()
        r = benchmark(lock, "PureSpin", num_threads, ops_per_thread, cs_ns)
        print(f"  {r['name']:<25} {r['time']:>8.4f} {r['ops_per_sec']:>10.0f} "
              f"{'100%':>7} {'Y' if r['correct'] else 'N':>4}")

        # threading.Lock baseline
        lock = threading.Lock()
        counter = [0]

        def baseline_worker():
            for _ in range(ops_per_thread):
                with lock:
                    counter[0] += 1
                    busy_wait_ns(cs_ns)

        threads = [threading.Thread(target=baseline_worker)
                   for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        bl_elapsed = time.perf_counter() - start
        total_ops = num_threads * ops_per_thread
        print(f"  {'threading.Lock':<25} {bl_elapsed:>8.4f} "
              f"{total_ops / bl_elapsed:>10.0f} {'N/A':>7} "
              f"{'Y' if counter[0] == total_ops else 'N':>4}")

    print(f"""
  Key takeaways:
  - Short CS (0-1us): Higher spin counts help -- acquire during spin phase
  - Long CS (10us+): Spinning wastes CPU; sleeping (low spin count) is better
  - Adaptive mutex balances both: spin for the common case, sleep for outliers
  - Optimal spin count depends on expected lock hold time
  - Real adaptive mutexes (glibc) dynamically adjust spin count based on
    recent lock behavior
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    solutions = [
        ("Exercise 1: Uncontended Mutex Latency", solution_exercise_1),
        ("Exercise 2: Contended vs Uncontended", solution_exercise_2),
        ("Exercise 3: Futex-Style Mutex", solution_exercise_3),
        ("Exercise 4: Thundering Herd", solution_exercise_4),
        ("Exercise 5: Adaptive Mutex", solution_exercise_5),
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
            print("Usage: python exercise_day_37.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
