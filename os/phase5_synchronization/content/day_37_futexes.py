"""
Day 37: Mutexes & Futexes — The Syscall Behind Every Lock

=============================================================================
FUTEX = Fast Userspace muTEX
=============================================================================

The futex is arguably the most important synchronization primitive in modern
Linux. Every pthread_mutex, every Python Lock, every Go sync.Mutex on Linux
ultimately bottoms out at a futex. Understanding futexes is understanding
how locks ACTUALLY work at the hardware/kernel boundary.

=============================================================================
THE PROBLEM: Why Not Just Spinlocks or Kernel Mutexes?
=============================================================================

Pure Spinlock:
    + Fast when lock is available (one atomic op)
    - Burns CPU while waiting (100% core utilization doing nothing)
    - Priority inversion: spinning low-priority thread wastes cycles
    - On single-core: spinner prevents lock holder from running!

Pure Kernel Mutex (pre-futex, e.g., System V semaphores):
    + Sleeps while waiting (no CPU waste)
    - ALWAYS enters kernel, even when uncontended
    - Syscall overhead: ~1us minimum (save regs, mode switch, restore)
    - 99% of lock acquisitions are UNCONTENDED in typical code

The insight: Can we get the best of both worlds?
    Fast path:  Uncontended -> atomic CAS in userspace, NO kernel entry
    Slow path:  Contended   -> sleep in kernel, wake on release

=============================================================================
FUTEX DESIGN
=============================================================================

A futex is two things:
    1. An atomic integer (32-bit) in USERSPACE memory
    2. A kernel-managed wait queue keyed by that integer's address

The userspace integer is the "futex word." The kernel never modifies it
directly — userspace code uses atomic operations (CAS, XCHG) to manipulate
it. The kernel only manages the wait queue.

    Futex Word Values (typical mutex encoding):
    ┌─────────────────────────────────────────┐
    │  0  = UNLOCKED  (free, no waiters)      │
    │  1  = LOCKED    (held, no waiters)      │
    │  2  = LOCKED    (held, HAS waiters)     │
    └─────────────────────────────────────────┘

=============================================================================
FAST PATH vs SLOW PATH (ASCII DIAGRAM)
=============================================================================

    Thread A: lock()                    Thread B: lock()
    ┌──────────────────────┐            ┌──────────────────────┐
    │ CAS(futex, 0 -> 1)   │            │ CAS(futex, 0 -> 1)   │
    │ Success! (was 0)     │            │ FAIL (was 1)         │
    │                      │            │                      │
    │  *** FAST PATH ***   │            │ Set futex = 2        │
    │  No syscall needed!  │            │ (mark: has waiters)  │
    │  ~5ns on modern CPU  │            │                      │
    │                      │            │  *** SLOW PATH ***   │
    │  Enter critical      │            │  FUTEX_WAIT(addr, 2) │
    │  section...          │            │  ┌─────────────────┐ │
    │                      │            │  │ Kernel:         │ │
    │                      │            │  │ if *addr == 2:  │ │
    │                      │            │  │   add to queue  │ │
    │                      │            │  │   sleep thread  │ │
    │                      │            │  │ else:           │ │
    │                      │            │  │   return (retry)│ │
    │                      │            │  └─────────────────┘ │
    └──────────┬───────────┘            └──────────────────────┘
               │
    Thread A: unlock()
    ┌──────────────────────┐
    │ XCHG(futex, 0)       │
    │ Old value was 2?     │──── Yes ──→ FUTEX_WAKE(addr, 1)
    │ (had waiters)        │             Wake ONE waiter
    │                      │
    │ Old value was 1?     │──── Yes ──→ No syscall needed!
    │ (no waiters)         │             Fast path unlock too
    └──────────────────────┘

=============================================================================
FUTEX OPERATIONS
=============================================================================

    FUTEX_WAIT(addr, expected_val):
        - Atomically: if *addr == expected_val, sleep on wait queue
        - If *addr != expected_val, return EAGAIN (spurious, retry)
        - The check-and-sleep is atomic to avoid lost wakeups

    FUTEX_WAKE(addr, num_waiters):
        - Wake up to num_waiters threads sleeping on addr
        - Typically wake 1 for mutex unlock

    FUTEX_WAKE_OP(addr1, addr2, num1, num2, op):
        - Atomically modify *addr2, wake num1 on addr1, conditionally
          wake num2 on addr2. Used for pthread_cond broadcast.

    FUTEX_REQUEUE(addr1, addr2, num_wake, num_requeue):
        - Wake num_wake on addr1, move remaining to addr2's queue
        - Avoids thundering herd on condvar broadcast

=============================================================================
THUNDERING HERD AVOIDANCE
=============================================================================

Problem: pthread_cond_broadcast wakes ALL waiters, but only one can
acquire the mutex. N-1 threads wake up, fail to acquire, and sleep again.

Without FUTEX_REQUEUE:
    ┌─────────────────────────────────────────────────────────┐
    │ broadcast()                                             │
    │   FUTEX_WAKE(cond_addr, INT_MAX) -- wake ALL threads    │
    │                                                         │
    │   Thread 1: wakes, tries mutex -> GETS IT               │
    │   Thread 2: wakes, tries mutex -> BLOCKS (syscall!)     │
    │   Thread 3: wakes, tries mutex -> BLOCKS (syscall!)     │
    │   Thread 4: wakes, tries mutex -> BLOCKS (syscall!)     │
    │   ...                                                   │
    │   N-1 useless wakeups + N-1 useless sleeps!             │
    └─────────────────────────────────────────────────────────┘

With FUTEX_REQUEUE:
    ┌─────────────────────────────────────────────────────────┐
    │ broadcast()                                             │
    │   FUTEX_REQUEUE(cond_addr, mutex_addr, 1, INT_MAX)      │
    │                                                         │
    │   Thread 1: wakes, tries mutex -> GETS IT               │
    │   Thread 2-N: moved to mutex wait queue (NO wakeup!)    │
    │                                                         │
    │   Only 1 wakeup! Others transferred in-kernel.          │
    └─────────────────────────────────────────────────────────┘

=============================================================================
ADAPTIVE MUTEXES (glibc NPTL)
=============================================================================

glibc's pthread_mutex_lock doesn't immediately call FUTEX_WAIT on
contention. It implements an ADAPTIVE strategy:

    1. Try CAS (fast path)
    2. If fail, check if lock owner is running on another CPU
    3. If owner is running: SPIN briefly (owner likely to release soon)
    4. If owner is NOT running or spin budget exhausted: FUTEX_WAIT

The spin count is typically ~100 iterations. This avoids the syscall
overhead when the critical section is very short (common in HFT).

=============================================================================
PRIORITY INHERITANCE FUTEXES (FUTEX_LOCK_PI)
=============================================================================

Problem: Priority inversion — high-priority thread waits for lock held
by low-priority thread, which is preempted by medium-priority thread.

FUTEX_LOCK_PI:
    - Kernel tracks lock ownership
    - If high-prio thread blocks, kernel temporarily boosts low-prio
      owner to high-prio level
    - Used in real-time systems and latency-critical HFT code

=============================================================================
HFT RELEVANCE
=============================================================================

Latency numbers that matter:
    Uncontended mutex (CAS fast path):     ~5 ns
    Contended mutex (FUTEX_WAIT):          ~1-10 us (context switch)
    Spinlock (contended, short CS):        ~100 ns (spinning)
    Adaptive mutex (spin then sleep):      ~50-500 ns

HFT strategies:
    - Design for uncontended locks (partition data by thread)
    - Use lock-free structures where possible
    - If must lock: keep critical sections < 100ns
    - Pin threads to cores for predictable adaptive spinning
    - Use FUTEX_LOCK_PI for priority-sensitive paths

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: "How does a futex work?"
A: A futex combines a userspace atomic integer with a kernel wait queue.
   On the fast path (uncontended), the thread does a single CAS on the
   atomic word — no kernel entry, ~5ns. On the slow path (contended),
   the thread atomically checks the futex word and sleeps via the
   FUTEX_WAIT syscall. The kernel maintains per-address wait queues.
   On unlock, if no waiters, just set to 0 (fast). If waiters exist,
   call FUTEX_WAKE to wake one. Key: the check-and-sleep in FUTEX_WAIT
   is atomic to prevent lost wakeups.

Q: "What's the fast path of a mutex?"
A: A single compare-and-swap (CAS) instruction on the futex word.
   CAS(futex, 0, 1) — if the word is 0 (unlocked), atomically set to 1.
   No system call, no mode switch, no kernel involvement.
   On x86: this is a LOCK CMPXCHG instruction, ~5ns on modern hardware.
   The fast path also applies to unlock: if the word is 1 (locked, no
   waiters), just set it to 0. No FUTEX_WAKE needed.

Q: "How does the kernel avoid thundering herd with futexes?"
A: FUTEX_REQUEUE. When broadcasting a condition variable, instead of
   waking all N waiters (who would all try to acquire the mutex and
   N-1 would immediately sleep again), FUTEX_REQUEUE wakes just 1
   thread and atomically moves the other N-1 from the condvar's wait
   queue to the mutex's wait queue — no wakeup, no context switch,
   no thundering herd. Additionally, FUTEX_WAKE(addr, 1) wakes only
   one waiter, not all.

Q: "What's the cost of an uncontended vs contended lock?"
A: Uncontended: ~5ns. One CAS instruction, stays entirely in userspace.
   Contended: ~1-10us. Involves FUTEX_WAIT syscall (mode switch to
   kernel), adding to wait queue, context switch to another thread.
   When released: FUTEX_WAKE syscall, scheduler decides which thread
   runs. The 200x-2000x difference is why HFT systems are designed
   to minimize contention — partition data so each thread has its own.
"""

import threading
import time
import sys
import platform
import ctypes
import struct
import multiprocessing
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates futex semantics (wait/wake, adaptive spinning) using
# threading.Condition and threading.Event.
# In production C, you would use syscall(SYS_futex, ...) with
# FUTEX_WAIT/FUTEX_WAKE instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Demo 1: Uncontended Mutex Latency
# ---------------------------------------------------------------------------

def demo_uncontended_mutex_latency():
    """
    Measure the cost of acquiring and releasing a mutex when there is
    NO contention. This exercises the fast path: a single CAS in userspace
    (on Linux with pthreads/futex underneath).

    Expected: ~50-200ns per lock/unlock cycle in Python (the CAS itself is
    ~5ns, but Python overhead dominates). The key insight is that even with
    Python overhead, uncontended is dramatically faster than contended.
    """
    print("=" * 70)
    print("DEMO 1: Uncontended Mutex Lock/Unlock Latency")
    print("=" * 70)

    lock = threading.Lock()
    iterations = 1_000_000

    # Warmup
    for _ in range(10_000):
        lock.acquire()
        lock.release()

    # Measure
    start = time.perf_counter_ns()
    for _ in range(iterations):
        lock.acquire()
        lock.release()
    elapsed_ns = time.perf_counter_ns() - start

    avg_ns = elapsed_ns / iterations
    print(f"  Iterations:        {iterations:,}")
    print(f"  Total time:        {elapsed_ns / 1e6:.2f} ms")
    print(f"  Avg lock/unlock:   {avg_ns:.1f} ns")
    print()
    print("  Interpretation:")
    print(f"    At the C level, uncontended CAS is ~5ns on modern x86.")
    print(f"    Python adds overhead (~{avg_ns:.0f}ns here) but the relative")
    print(f"    cost tells the story: this is the FAST PATH.")
    print(f"    No syscall, no kernel entry, no context switch.")
    print()

    # Also measure with context manager (Pythonic style)
    start = time.perf_counter_ns()
    for _ in range(iterations):
        with lock:
            pass
    elapsed_cm = time.perf_counter_ns() - start
    avg_cm = elapsed_cm / iterations
    print(f"  With 'with' statement: {avg_cm:.1f} ns  (context manager overhead)")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Contended Mutex Latency
# ---------------------------------------------------------------------------

def demo_contended_mutex_latency():
    """
    Measure mutex performance under contention. Multiple threads compete
    for the same lock, forcing the slow path: FUTEX_WAIT/FUTEX_WAKE syscalls,
    context switches, and scheduler involvement.

    We vary the number of contending threads and measure throughput.
    """
    print("=" * 70)
    print("DEMO 2: Contended Mutex Latency (Multiple Threads)")
    print("=" * 70)

    iterations_per_thread = 200_000
    shared_counter = [0]  # Mutable container for closure

    def worker(lock, count):
        for _ in range(count):
            with lock:
                shared_counter[0] += 1

    results = {}

    for num_threads in [1, 2, 4, 8]:
        lock = threading.Lock()
        shared_counter[0] = 0
        threads = []

        start = time.perf_counter_ns()
        for _ in range(num_threads):
            t = threading.Thread(target=worker, args=(lock, iterations_per_thread))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        elapsed_ns = time.perf_counter_ns() - start

        total_ops = iterations_per_thread * num_threads
        avg_ns = elapsed_ns / total_ops
        results[num_threads] = avg_ns

        print(f"  {num_threads} thread(s): {total_ops:>10,} ops in {elapsed_ns/1e6:>8.1f} ms "
              f"  ({avg_ns:>8.1f} ns/op)  counter={shared_counter[0]:,}")

    print()
    if results.get(1, 0) > 0:
        baseline = results[1]
        print("  Contention slowdown vs single thread:")
        for n, ns in sorted(results.items()):
            ratio = ns / baseline
            print(f"    {n} threads: {ratio:.2f}x slower per op")

    print()
    print("  KEY INSIGHT: Under contention, each lock op involves potential")
    print("  FUTEX_WAIT/WAKE syscalls and context switches. The per-op cost")
    print("  rises dramatically with thread count.")
    print("  Note: Python's GIL adds its own serialization here, but the")
    print("  fundamental pattern matches native contended mutexes.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Futex Syscall via ctypes (Linux) / Conceptual on macOS
# ---------------------------------------------------------------------------

def demo_futex_syscall():
    """
    On Linux, directly invoke the futex(2) syscall via ctypes to demonstrate
    the raw interface. On macOS, we show the conceptual equivalent since
    macOS uses different primitives (os_unfair_lock, psynch_*).

    The futex syscall signature:
        long futex(uint32_t *uaddr, int futex_op, uint32_t val,
                   const struct timespec *timeout, uint32_t *uaddr2,
                   uint32_t val3);

    We demonstrate:
        - FUTEX_WAIT: sleep if *addr == expected
        - FUTEX_WAKE: wake waiters
    """
    print("=" * 70)
    print("DEMO 3: Futex Syscall Interface")
    print("=" * 70)

    is_linux = platform.system() == "Linux"

    if is_linux:
        print("  Platform: Linux — using real futex(2) syscall")
        print()

        import ctypes.util

        # Futex operations
        FUTEX_WAIT = 0
        FUTEX_WAKE = 1
        FUTEX_PRIVATE_FLAG = 128
        FUTEX_WAIT_PRIVATE = FUTEX_WAIT | FUTEX_PRIVATE_FLAG
        FUTEX_WAKE_PRIVATE = FUTEX_WAKE | FUTEX_PRIVATE_FLAG

        SYS_futex = 202  # x86_64

        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)

        # Create shared futex word
        futex_word = ctypes.c_uint32(0)  # 0 = unlocked

        def futex_wait(futex_ref, expected, timeout_ns=None):
            """FUTEX_WAIT: sleep if *futex == expected."""
            if timeout_ns is not None:
                class timespec(ctypes.Structure):
                    _fields_ = [("tv_sec", ctypes.c_long),
                                ("tv_nsec", ctypes.c_long)]
                ts = timespec(timeout_ns // 1_000_000_000,
                              timeout_ns % 1_000_000_000)
                ret = libc.syscall(SYS_futex, ctypes.byref(futex_ref),
                                   FUTEX_WAIT_PRIVATE, expected,
                                   ctypes.byref(ts), None, 0)
            else:
                ret = libc.syscall(SYS_futex, ctypes.byref(futex_ref),
                                   FUTEX_WAIT_PRIVATE, expected,
                                   None, None, 0)
            return ret

        def futex_wake(futex_ref, num_waiters=1):
            """FUTEX_WAKE: wake up to num_waiters threads."""
            ret = libc.syscall(SYS_futex, ctypes.byref(futex_ref),
                               FUTEX_WAKE_PRIVATE, num_waiters,
                               None, None, 0)
            return ret

        # Demonstrate: waiter thread + waker
        results = {"wait_start": 0, "woken": 0, "wait_duration_ns": 0}
        ready_event = threading.Event()

        def waiter():
            futex_word.value = 0
            ready_event.set()
            results["wait_start"] = time.perf_counter_ns()
            # Will sleep because futex_word == 0 (our expected value)
            futex_wait(futex_word, 0, timeout_ns=1_000_000_000)  # 1s timeout
            results["woken"] = time.perf_counter_ns()
            results["wait_duration_ns"] = results["woken"] - results["wait_start"]

        t = threading.Thread(target=waiter)
        t.start()
        ready_event.wait()
        time.sleep(0.01)  # Let waiter enter FUTEX_WAIT

        # Wake the waiter
        futex_word.value = 1  # Change the value so waiter knows state changed
        wake_start = time.perf_counter_ns()
        woken_count = futex_wake(futex_word, 1)
        wake_time = time.perf_counter_ns() - wake_start

        t.join(timeout=2)

        print(f"  FUTEX_WAKE returned: {woken_count} (threads woken)")
        print(f"  FUTEX_WAKE syscall time: {wake_time} ns")
        print(f"  Waiter sleep duration: {results['wait_duration_ns']} ns "
              f"({results['wait_duration_ns']/1e6:.2f} ms)")
        print()

        # Demonstrate spurious wakeup prevention
        print("  Demonstrating FUTEX_WAIT spurious check:")
        futex_word.value = 42
        start = time.perf_counter_ns()
        # This returns immediately: *addr (42) != expected (99)
        ret = futex_wait(futex_word, 99, timeout_ns=100_000_000)
        elapsed = time.perf_counter_ns() - start
        err = ctypes.get_errno()
        print(f"    FUTEX_WAIT(addr, expected=99) when *addr=42:")
        print(f"    Returned immediately in {elapsed} ns")
        print(f"    errno = {err} (EAGAIN=11 means value mismatch — spurious check worked)")
        print()

    else:
        print(f"  Platform: {platform.system()} — futex is Linux-specific")
        print()
        print("  macOS equivalents:")
        print("    - os_unfair_lock: similar fast-path CAS design")
        print("    - __ulock_wait / __ulock_wake: private syscalls (similar to futex)")
        print("    - psynch_mutexwait / psynch_mutexdrop: pthread mutex backend")
        print()
        print("  Demonstrating the CONCEPT with Python threading primitives:")
        print()

        # Simulate futex semantics with Python
        class SimulatedFutex:
            """
            Simulates futex behavior to demonstrate the algorithm:
            - Atomic word (simulated with a lock-protected int)
            - Wait: if word matches expected, sleep
            - Wake: wake one sleeping thread
            """
            def __init__(self):
                self.word = 0
                self._lock = threading.Lock()
                self._waiters = threading.Condition(self._lock)
                self._wait_count = 0

            def wait(self, expected, timeout=None):
                """FUTEX_WAIT: sleep if self.word == expected."""
                with self._lock:
                    if self.word != expected:
                        return -1  # EAGAIN: value changed, don't sleep
                    self._wait_count += 1
                    self._waiters.wait(timeout=timeout)
                    self._wait_count -= 1
                    return 0

            def wake(self, count=1):
                """FUTEX_WAKE: wake up to count waiters."""
                with self._lock:
                    woken = min(count, self._wait_count)
                    for _ in range(woken):
                        self._waiters.notify()
                    return woken

        futex = SimulatedFutex()
        results = {"duration_ns": 0}
        ready = threading.Event()

        def sim_waiter():
            futex.word = 0
            ready.set()
            start = time.perf_counter_ns()
            futex.wait(expected=0, timeout=2.0)
            results["duration_ns"] = time.perf_counter_ns() - start

        t = threading.Thread(target=sim_waiter)
        t.start()
        ready.wait()
        time.sleep(0.01)

        futex.word = 1
        woken = futex.wake(1)
        t.join(timeout=2)

        print(f"    Simulated FUTEX_WAKE woke {woken} thread(s)")
        print(f"    Waiter slept for {results['duration_ns']/1e6:.2f} ms")
        print()

        # Show spurious check
        futex.word = 42
        ret = futex.wait(expected=99, timeout=0.1)
        print(f"    Spurious check: wait(expected=99) when word=42 -> returned {ret}")
        print(f"    (Returned immediately, did NOT sleep — value mismatch caught)")
        print()

    print("  THE KEY FUTEX INSIGHT:")
    print("    The FUTEX_WAIT check-and-sleep is ATOMIC in the kernel.")
    print("    Between checking the value and sleeping, no other thread")
    print("    can change the value and call FUTEX_WAKE (which would be lost).")
    print("    This atomicity prevents lost wakeups without holding a lock")
    print("    during the entire operation.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Adaptive Spinning Simulation
# ---------------------------------------------------------------------------

def demo_adaptive_spinning():
    """
    Simulate an adaptive mutex that spins briefly before sleeping.
    This mirrors what glibc NPTL does: if the lock holder is running on
    another CPU, spin (they'll release soon). If not, or spin budget
    exhausted, fall back to sleeping (FUTEX_WAIT).

    We measure the performance difference between:
    - Pure sleep (always FUTEX_WAIT)
    - Pure spin (always busy-wait)
    - Adaptive (spin briefly, then sleep)
    """
    print("=" * 70)
    print("DEMO 4: Adaptive Spinning Simulation")
    print("=" * 70)

    class PureSleepLock:
        """Always sleeps on contention (like a naive futex mutex)."""
        def __init__(self):
            self._lock = threading.Lock()
            self._available = threading.Event()
            self._available.set()
            self.waits = 0

        def acquire(self):
            while not self._lock.acquire(blocking=False):
                self.waits += 1
                self._available.clear()
                self._available.wait(timeout=0.001)  # Simulate sleep
            return True

        def release(self):
            self._lock.release()
            self._available.set()

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    class PureSpinLock:
        """Always spins on contention (CPU-burning)."""
        def __init__(self):
            self._lock = threading.Lock()
            self.spins = 0

        def acquire(self):
            while not self._lock.acquire(blocking=False):
                self.spins += 1
                # Spin: no sleep, no yield
            return True

        def release(self):
            self._lock.release()

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    class AdaptiveLock:
        """Spin briefly, then sleep. Like glibc adaptive mutex."""
        SPIN_LIMIT = 100

        def __init__(self):
            self._lock = threading.Lock()
            self._available = threading.Event()
            self._available.set()
            self.spins = 0
            self.sleeps = 0

        def acquire(self):
            # Try fast path
            if self._lock.acquire(blocking=False):
                return True

            # Adaptive: spin first
            for _ in range(self.SPIN_LIMIT):
                self.spins += 1
                if self._lock.acquire(blocking=False):
                    return True

            # Spin budget exhausted: sleep
            while not self._lock.acquire(blocking=False):
                self.sleeps += 1
                self._available.clear()
                self._available.wait(timeout=0.0005)

            return True

        def release(self):
            self._lock.release()
            self._available.set()

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    iterations = 50_000
    num_threads = 4

    def benchmark_lock(lock_obj, name):
        counter = [0]

        def worker():
            for _ in range(iterations):
                with lock_obj:
                    counter[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter_ns()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed_ns = time.perf_counter_ns() - start

        total_ops = iterations * num_threads
        return elapsed_ns, total_ops, counter[0]

    # Benchmark each strategy
    strategies = [
        ("Pure Sleep Lock", PureSleepLock()),
        ("Pure Spin Lock",  PureSpinLock()),
        ("Adaptive Lock",   AdaptiveLock()),
        ("threading.Lock",  threading.Lock()),  # Native, for comparison
    ]

    print(f"  Config: {num_threads} threads, {iterations:,} ops each")
    print(f"  {'Strategy':<20} {'Time (ms)':>10} {'ns/op':>10} {'Extra Info'}")
    print(f"  {'-'*20} {'-'*10} {'-'*10} {'-'*30}")

    for name, lock_obj in strategies:
        elapsed_ns, total_ops, count = benchmark_lock(lock_obj, name)
        avg_ns = elapsed_ns / total_ops

        extra = ""
        if hasattr(lock_obj, 'spins') and hasattr(lock_obj, 'sleeps'):
            extra = f"spins={lock_obj.spins:,} sleeps={lock_obj.sleeps:,}"
        elif hasattr(lock_obj, 'spins'):
            extra = f"spins={lock_obj.spins:,}"
        elif hasattr(lock_obj, 'waits'):
            extra = f"waits={lock_obj.waits:,}"

        print(f"  {name:<20} {elapsed_ns/1e6:>10.1f} {avg_ns:>10.1f} {extra}")

    print()
    print("  INSIGHT: The adaptive approach tries to avoid the overhead of")
    print("  sleeping (mode switch, context switch) for short critical sections")
    print("  while avoiding the CPU waste of prolonged spinning.")
    print("  glibc NPTL checks if the lock owner is on-CPU before spinning.")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Spinlock vs Mutex Under Varying Contention
# ---------------------------------------------------------------------------

def demo_spinlock_vs_mutex_contention():
    """
    Compare a spinlock and a sleeping mutex (threading.Lock) under
    different contention levels. The critical section length is varied
    to show when spinning wins vs when sleeping wins.

    Short CS: spinlock wins (avoids syscall overhead)
    Long CS:  mutex wins (spinning wastes CPU for too long)
    """
    print("=" * 70)
    print("DEMO 5: Spinlock vs Mutex Under Varying Contention")
    print("=" * 70)

    iterations = 20_000
    num_threads = 4

    class SpinLock:
        def __init__(self):
            self._locked = threading.Lock()

        def acquire(self):
            while not self._locked.acquire(blocking=False):
                pass  # Spin

        def release(self):
            self._locked.release()

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *args):
            self.release()

    def do_work(duration_iters):
        """Simulate critical section work."""
        x = 0
        for i in range(duration_iters):
            x += i
        return x

    print(f"  Config: {num_threads} threads, {iterations:,} ops each")
    print()
    print(f"  {'CS Work':<12} {'Spinlock (ms)':>14} {'Mutex (ms)':>14} {'Winner':>10} {'Ratio':>8}")
    print(f"  {'-'*12} {'-'*14} {'-'*14} {'-'*10} {'-'*8}")

    for cs_work in [0, 1, 5, 20, 100]:
        times = {}
        for name, lock_factory in [("spinlock", SpinLock), ("mutex", threading.Lock)]:
            lock = lock_factory()
            counter = [0]

            def worker(lk=lock, w=cs_work):
                for _ in range(iterations):
                    with lk:
                        do_work(w)
                        counter[0] += 1

            threads = [threading.Thread(target=worker) for _ in range(num_threads)]
            start = time.perf_counter_ns()
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            elapsed = time.perf_counter_ns() - start
            times[name] = elapsed

        spin_ms = times["spinlock"] / 1e6
        mutex_ms = times["mutex"] / 1e6
        winner = "spinlock" if spin_ms < mutex_ms else "mutex"
        ratio = max(spin_ms, mutex_ms) / max(min(spin_ms, mutex_ms), 0.001)

        cs_label = f"{cs_work} iters"
        print(f"  {cs_label:<12} {spin_ms:>14.1f} {mutex_ms:>14.1f} {winner:>10} {ratio:>7.2f}x")

    print()
    print("  INTERPRETATION:")
    print("    - Zero/tiny CS: Overhead is dominated by lock mechanism itself")
    print("    - Small CS (1-5): Spinlock can win by avoiding syscall overhead")
    print("    - Large CS (100+): Mutex wins because spinning wastes CPU")
    print("    - In HFT: critical sections are kept TINY (<100ns), so the")
    print("      uncontended fast path dominates. Design to avoid contention.")
    print()
    print("  HFT BEST PRACTICE:")
    print("    1. Partition data by thread (avoid locks entirely)")
    print("    2. Use lock-free queues for cross-thread communication")
    print("    3. If you must lock: keep CS < 100ns, pin threads to cores")
    print("    4. Profile: check contention rate with perf or eBPF")
    print()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    print()
    print("=" * 70)
    print("KEY TAKEAWAYS — Day 37: Mutexes & Futexes")
    print("=" * 70)
    print("""
    1. FUTEX = userspace atomic int + kernel wait queue.
       Fast path (uncontended): CAS in userspace, ~5ns, no kernel entry.
       Slow path (contended): FUTEX_WAIT syscall, sleep in kernel.

    2. THREE-STATE encoding: 0=unlocked, 1=locked-no-waiters, 2=locked-has-waiters.
       The '2' state is crucial: it tells unlock() to call FUTEX_WAKE.

    3. FUTEX_WAIT atomically checks value AND sleeps.
       This prevents lost wakeups without a separate lock.

    4. THUNDERING HERD: FUTEX_REQUEUE moves waiters between queues
       in-kernel, avoiding mass wakeup on condvar broadcast.

    5. ADAPTIVE MUTEXES: glibc spins ~100 iterations before FUTEX_WAIT.
       Avoids syscall overhead for very short critical sections.

    6. HFT RULE: Design for the fast path. If your locks are contended,
       your architecture is wrong. Partition data by thread.

    7. COST HIERARCHY:
       Uncontended CAS:     ~5 ns
       Spin (short):        ~50-200 ns
       FUTEX_WAIT+WAKE:     ~1-10 us (context switch)
       Worst case:          ~100+ us (scheduler delay)
    """)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <linux/futex.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <stdatomic.h>

// Futex word: 0=unlocked, 1=locked(no waiters), 2=locked(has waiters)
// Replaces Python's threading.Lock with the actual kernel mechanism.

static _Atomic int futex_word = 0;

// --- FUTEX_WAIT: sleep if *addr == expected_val ---
// Kernel checks atomically: if futex_word != val, returns EAGAIN.
// This avoids the lost-wakeup race.
static inline void futex_wait(int *addr, int val) {
    syscall(SYS_futex, addr, FUTEX_WAIT | FUTEX_PRIVATE_FLAG,
            val, NULL, NULL, 0);
}

// --- FUTEX_WAKE: wake up to n waiters ---
static inline void futex_wake(int *addr, int n) {
    syscall(SYS_futex, addr, FUTEX_WAKE | FUTEX_PRIVATE_FLAG,
            n, NULL, NULL, 0);
}

// --- Mutex using futex (simplified glibc pattern) ---
void lock() {
    int c = 0;
    // Fast path: uncontended CAS (no kernel entry)
    if (atomic_compare_exchange_strong(&futex_word, &c, 1))
        return;
    // Slow path: mark as contended (2) and sleep
    if (c != 2)
        c = atomic_exchange(&futex_word, 2);
    while (c != 0) {
        futex_wait(&futex_word, 2);  // sleep until woken
        c = atomic_exchange(&futex_word, 2);
    }
}
void unlock() {
    if (atomic_fetch_sub(&futex_word, 1) != 1) {
        atomic_store(&futex_word, 0);
        futex_wake(&futex_word, 1);  // wake one waiter
    }
}

// KEY: Fast path = userspace CAS (~5 ns). Slow path = kernel sleep (~1-10 us).
// 99% of lock acquisitions are uncontended -> 99% never enter the kernel.
"""


if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  Day 37: Mutexes & Futexes                                        *")
    print("*  The Syscall Behind Every Lock                                     *")
    print("*" * 70)
    print()

    demo_uncontended_mutex_latency()
    demo_contended_mutex_latency()
    demo_futex_syscall()
    demo_adaptive_spinning()
    demo_spinlock_vs_mutex_contention()
    print_takeaways()
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Franke, Russell & Kirkwood, "Fuss, Futexes and Furwocks: Fast
#   Userlevel Locking in Linux" (2002, OLS) -- the original futex design
#   paper: kernel wait queues keyed by a userspace address.
#   https://www.kernel.org/doc/ols/2002/ols2002-pages-479-495.pdf
# - Ulrich Drepper, "Futexes Are Tricky" -- how to correctly build a
#   mutex/condvar from FUTEX_WAIT/FUTEX_WAKE, and the subtle races.
#   https://www.akkadia.org/drepper/futex.pdf
# - futex(2) -- the syscall behind every pthread mutex on Linux, and its
#   FUTEX_WAIT / FUTEX_WAKE / PI operations.
#   https://man7.org/linux/man-pages/man2/futex.2.html
# =============================================================================
