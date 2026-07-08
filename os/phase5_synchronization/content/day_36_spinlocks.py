"""
===============================================================================
 DAY 36: SPINLOCKS — When Spinning Beats Sleeping
===============================================================================

A spinlock is a lock where the waiting thread busy-waits (spins) instead of
sleeping. This sounds wasteful, but when the critical section is shorter than
a context switch (~1-10 us), spinning is FASTER.

In HFT, critical sections protecting order book updates, position counters,
and risk limits are often 50-200 ns. A mutex would add 1-5 us of context
switch overhead — 10-100x the critical section itself. Spinlocks are the
standard choice for these ultra-short critical sections.

===============================================================================
 1. TEST-AND-SET (TAS) — Simplest Spinlock
===============================================================================

    bool test_and_set(addr):
        atomically:
            old = *addr
            *addr = 1
            return old

    Lock:    while test_and_set(&lock) == 1: spin
    Unlock:  lock = 0

    ┌──────────────────────────────────────────────────────┐
    │  Core 0              Memory Bus          Core 1      │
    │                                                      │
    │  TAS(lock)  ─────► [BUS LOCKED] ◄────── TAS(lock)   │
    │  got 0 (success)                        got 1 (fail) │
    │                                         TAS(lock)    │
    │                     [BUS LOCKED] ◄────── TAS(lock)   │
    │                                         got 1 (fail) │
    │                                         TAS(lock)    │
    │                     [BUS LOCKED] ◄──────  ...        │
    │                                                      │
    │  PROBLEM: Every spin iteration issues a WRITE to the │
    │  bus, even when the lock is held. This saturates the  │
    │  memory bus and slows down the lock holder!           │
    └──────────────────────────────────────────────────────┘

Problem: Every TAS issues a write (to set lock=1), which requires exclusive
cache line ownership. Under contention, N cores all issue writes to the same
cache line, causing an invalidation storm. The lock holder itself gets slowed
because its cache line keeps getting invalidated.

===============================================================================
 2. TEST-AND-TEST-AND-SET (TTAS) — Reduces Bus Traffic
===============================================================================

    Lock:
        while true:
            while *lock == 1:    # Test: spin on READ (cached!)
                spin
            if !test_and_set(&lock):  # Test-and-set: only when looks free
                break

    ┌──────────────────────────────────────────────────────┐
    │  Core 0 (holder)     Core 1 (waiting)                │
    │                                                      │
    │  [lock=1, M state]   read lock → 1 (from cache, S)  │
    │                      read lock → 1 (from cache, S)  │
    │                      read lock → 1 (from cache, S)  │
    │                      (no bus traffic! spinning in    │
    │                       local L1 cache)                │
    │                                                      │
    │  unlock: lock=0      read lock → 0 (invalidation)   │
    │                      TAS(lock) → got 0! (locked)     │
    │                                                      │
    │  KEY: While lock is held, waiters spin on LOCAL      │
    │  cached copy — ZERO bus traffic. Only when lock is   │
    │  released do they all race to acquire.               │
    └──────────────────────────────────────────────────────┘

TTAS is dramatically better than TAS under contention because:
  - While the lock is held, spinning threads read from their local L1 cache
  - Only when the lock is released does an invalidation trigger a bus event
  - Still causes a "thundering herd" when released (all waiters TAS at once)

===============================================================================
 3. TICKET LOCK — FIFO Fairness
===============================================================================

Uses two counters: 'next_ticket' and 'now_serving'

    Lock:
        my_ticket = fetch_and_add(&next_ticket, 1)
        while now_serving != my_ticket:
            spin

    Unlock:
        now_serving += 1   # (can be a simple store, doesn't need atomic)

    ┌─────────────────────────────────────────────────────────┐
    │  Thread A       Thread B       Thread C                 │
    │                                                         │
    │  ticket=0       ticket=1       ticket=2                 │
    │  serving=0 ✓    serving=0 ✗    serving=0 ✗              │
    │  (in CS)        (spin)         (spin)                   │
    │                                                         │
    │  unlock:                                                │
    │  serving=1      serving=1 ✓    serving=1 ✗              │
    │                 (in CS)        (spin)                    │
    │                                                         │
    │                 unlock:                                  │
    │                 serving=2      serving=2 ✓              │
    │                                (in CS)                  │
    │                                                         │
    │  FIFO ORDER GUARANTEED: threads enter CS in the order   │
    │  they arrived. No starvation possible.                  │
    └─────────────────────────────────────────────────────────┘

Advantages:
  - FIFO fairness: no starvation, bounded wait
  - Simple implementation
  - Only one atomic operation (fetch_and_add) per lock acquisition

Disadvantage:
  - All waiters spin on the SAME cache line (now_serving), causing
    invalidation storm when it changes — O(N) bus traffic per unlock

===============================================================================
 4. MCS LOCK — Scalable Spinlock
===============================================================================

Each thread spins on its OWN cache line (a queue node), not a shared variable.
The lock maintains a linked list of waiting threads.

    struct MCSNode {
        bool locked;    // spin on this (own cache line!)
        MCSNode* next;
    }

    Lock:
        node.next = NULL
        node.locked = true
        pred = swap(&tail, &node)     // atomic swap, append to queue
        if pred != NULL:
            pred.next = &node         // link predecessor to us
            while node.locked: spin   // spin on OWN node

    Unlock:
        if node.next == NULL:
            if CAS(&tail, &node, NULL):  // last in queue, set tail=NULL
                return
            while node.next == NULL: spin  // wait for next to link
        node.next.locked = false      // wake up next thread

    ┌─────────────────────────────────────────────────────────┐
    │  MCS Lock Queue                                         │
    │                                                         │
    │  tail ──────────────────────────────┐                   │
    │                                     ▼                   │
    │  ┌──────────┐    ┌──────────┐    ┌──────────┐          │
    │  │ Thread A │───►│ Thread B │───►│ Thread C │          │
    │  │locked: F │    │locked: T │    │locked: T │          │
    │  │ (in CS)  │    │(spinning)│    │(spinning)│          │
    │  └──────────┘    └──────────┘    └──────────┘          │
    │       │               │               │                 │
    │   own cache       own cache       own cache             │
    │     line            line            line                 │
    │                                                         │
    │  When A unlocks: sets B.locked = false                  │
    │  Only B's cache line is invalidated — O(1) bus traffic! │
    │                                                         │
    │  Comparison:                                            │
    │  TAS:         O(N) bus traffic per unlock               │
    │  Ticket:      O(N) bus traffic per unlock               │
    │  MCS:         O(1) bus traffic per unlock ← SCALABLE    │
    └─────────────────────────────────────────────────────────┘

===============================================================================
 5. WHEN TO SPIN vs SLEEP
===============================================================================

    ┌─────────────────────────────────────────────────────────┐
    │                                                         │
    │  Critical Section Duration vs Context Switch Cost       │
    │                                                         │
    │  Time ──►                                               │
    │  ├─────────┤ Critical Section                           │
    │  ├───────────────────────────────┤ Context Switch (~5us)│
    │                                                         │
    │  If CS < context_switch_cost: SPIN (spinlock)           │
    │  If CS > context_switch_cost: SLEEP (mutex)             │
    │                                                         │
    │  Rule of thumb:                                         │
    │    CS < 1 us:   definitely spin                         │
    │    1-10 us:     spin if few cores contend               │
    │    > 10 us:     probably sleep                          │
    │                                                         │
    │  Also consider:                                         │
    │    - Number of contending threads vs available cores    │
    │    - If threads > cores, spinning wastes CPU time       │
    │    - Preemption: if lock holder is preempted while      │
    │      holding spinlock, all waiters burn CPU for nothing │
    │    - Priority inversion: low-priority holder, high-     │
    │      priority spinner — spinner prevents holder from    │
    │      running on its core!                               │
    └─────────────────────────────────────────────────────────┘

===============================================================================
 6. BACKOFF STRATEGIES
===============================================================================

When CAS/TAS fails, don't retry immediately — back off to reduce contention:

  - Fixed backoff:        sleep(constant)
  - Exponential backoff:  sleep(min(base * 2^attempts, max_delay))
  - Proportional backoff: sleep(f(num_waiters))
  - Randomized:           sleep(random(0, max_delay))

    Contention ──────────────────────────────────────►

    No backoff:     ████████████████████ bus saturated
    Fixed:          ██  ██  ██  ██  ██   still bursty
    Exponential:    ██    ████        ████████  adapts
    Proportional:   ██  ████  ██████  ████████ smooth

===============================================================================
 INTERVIEW Q&A — HFT FOCUS
===============================================================================

Q: "Why is test-and-test-and-set better than test-and-set?"
A: TAS issues a write (requesting exclusive cache line ownership) on every
   spin iteration, causing continuous bus traffic even while the lock is held.
   TTAS first reads the lock (which can be served from L1 cache in Shared
   state — zero bus traffic), and only attempts TAS when the lock appears
   free. This dramatically reduces bus contention. However, TTAS still
   causes a thundering herd on unlock — all waiters see the lock free and
   simultaneously issue TAS, briefly saturating the bus.

Q: "How does a ticket lock guarantee fairness?"
A: Each thread atomically increments a 'next_ticket' counter (using
   fetch-and-add) to get a unique ticket number, then spins until the
   'now_serving' counter matches its ticket. Since ticket numbers are
   sequential and now_serving only increments, threads enter the critical
   section in strict FIFO order. No starvation is possible.

Q: "Describe MCS lock and why it scales."
A: MCS is a queue-based spinlock where each thread allocates a node and
   appends it to a linked list via an atomic swap on the tail pointer.
   Each thread then spins on a flag in its OWN node, not on a shared
   variable. When a thread unlocks, it sets the next node's flag — only
   ONE cache line is invalidated, giving O(1) bus traffic regardless of
   the number of waiters. This scales to hundreds of cores, while TAS
   and ticket locks degrade due to O(N) invalidations per unlock.

Q: "When should you use a spinlock vs mutex?"
A: Use spinlocks when:
   1. The critical section is shorter than a context switch (~1-5 us)
   2. You have enough cores that spinning threads don't starve the holder
   3. The lock holder cannot be preempted (kernel code, or pinned threads)
   4. You need predictable, low-latency acquisition
   In HFT, this means spinlocks for order book updates, position updates,
   and any per-symbol lock. Use mutexes for long operations (I/O, logging)
   or when threads outnumber cores.

Q: "What is priority inversion with spinlocks?"
A: If a low-priority thread holds a spinlock and a high-priority thread
   spins waiting for it, the high-priority thread consumes the CPU,
   potentially preventing the low-priority holder from being scheduled
   to release the lock. This is worse than with mutexes (where the OS
   can do priority inheritance). Solution: disable preemption while
   holding spinlocks (common in kernel code).

===============================================================================
 LOCK-PRIMITIVE TRADEOFF MATRIX
===============================================================================

The spinlock is one of five workhorse synchronization primitives. They trade
CPU vs. latency vs. reader/writer skew differently. Split into two tables so
each stays within an 80-column terminal.

(A) MECHANICS — how each waits, and what a reader/writer pays:

  +-----------+---------------------+--------------------------------------+
  | Primitive | Wait behaviour      | Reader / writer cost                 |
  +-----------+---------------------+--------------------------------------+
  | Spinlock  | Busy-wait, spins    | Both: 1 atomic RMW; O(N) bus         |
  +-----------+---------------------+--------------------------------------+
  |           |                     |   storm under contention             |
  +-----------+---------------------+--------------------------------------+
  | Mutex     | Sleeps in kernel    | Fast path = 1 atomic; futex          |
  +-----------+---------------------+--------------------------------------+
  | (futex)   | only if contended   |   syscall ONLY when contended        |
  +-----------+---------------------+--------------------------------------+
  | Rwlock    | Sleeps (blocks)     | Many readers OR one writer;          |
  +-----------+---------------------+--------------------------------------+
  |           |                     |   more state to update               |
  +-----------+---------------------+--------------------------------------+
  | RCU       | Readers NEVER       | Read = near-zero, lock-free;         |
  +-----------+---------------------+--------------------------------------+
  |           | block or spin       |   writer copies + defers free        |
  +-----------+---------------------+--------------------------------------+
  | Seqlock   | Readers retry;      | Writer bumps seq counter;            |
  +-----------+---------------------+--------------------------------------+
  |           | writers block       |   reader reads 2x, retries           |
  +-----------+---------------------+--------------------------------------+

(B) POLICY — when to reach for each, and the footgun that bites you:

  +-----------+------------------------+----------------------------+
  | Primitive | Best when              | Footgun / kernel use       |
  +-----------+------------------------+----------------------------+
  | Spinlock  | CS < a context switch  | Never hold across sleep/   |
  +-----------+------------------------+----------------------------+
  |           | (50ns-1us), on SMP     |   I/O. Linux spin_lock()   |
  +-----------+------------------------+----------------------------+
  | Mutex     | CS is long, may sleep, | Ctx-switch cost if CS is   |
  +-----------+------------------------+----------------------------+
  | (futex)   | threads > cores        |   tiny. pthread_mutex      |
  +-----------+------------------------+----------------------------+
  | Rwlock    | Reads >> writes, reads | Writer STARVATION under    |
  +-----------+------------------------+----------------------------+
  |           | are non-trivial        |   heavy read load. rwsem   |
  +-----------+------------------------+----------------------------+
  | RCU       | Read-mostly, readers   | Readers see stale-but-     |
  +-----------+------------------------+----------------------------+
  |           | hot; rare writers      |   consistent. Linux RCU    |
  +-----------+------------------------+----------------------------+
  | Seqlock   | Tiny read-mostly data, | Readers may spin-retry;    |
  +-----------+------------------------+----------------------------+
  |           | writers must not block |   no pointers. jiffies     |
  +-----------+------------------------+----------------------------+

Reading the matrix as a decision path:
  - Very short CS, holder can't sleep      -> Spinlock (or MCS at scale)
  - General mutual exclusion, may block    -> Mutex (futex-backed)
  - Read-heavy, non-trivial reads          -> Rwlock (watch writer starvation)
  - Read-mostly, reads must be ~free       -> RCU (accept deferred reclaim)
  - Read-mostly, tiny data, writers rare   -> Seqlock (readers retry on write)

===============================================================================
"""

import threading
import time
import random
import sys

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates spinlock variants (TAS, TTAS, ticket lock, MCS lock)
# using threading.Lock to simulate atomic test-and-set.
# In production C/C++, you would use __atomic_test_and_set, LOCK XCHG,
# or std::atomic_flag instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: Test-and-Set (TAS) Spinlock
# =============================================================================

def demo_tas_spinlock():
    """
    Implements a test-and-set spinlock — the simplest possible spinlock.

    test_and_set atomically sets the lock to 1 and returns the old value.
    If old value was 0, we acquired the lock. If 1, someone else holds it.

    This implementation shows the core spinning behavior and measures
    how many spin iterations threads waste under contention.
    """
    print("=" * 70)
    print("DEMO 1: Test-and-Set (TAS) Spinlock")
    print("=" * 70)

    class TASSpinlock:
        """
        Test-and-set spinlock.
        Every spin attempt does an atomic write — high bus traffic.
        """
        def __init__(self):
            self._lock_word = 0
            self._sim_lock = threading.Lock()  # Simulates hardware atomicity
            self.total_spins = 0
            self._spin_lock = threading.Lock()

        def _test_and_set(self):
            """Atomically: old = lock; lock = 1; return old."""
            with self._sim_lock:
                old = self._lock_word
                self._lock_word = 1
                return old

        def acquire(self):
            spins = 0
            while self._test_and_set() == 1:
                spins += 1
                # Each iteration: atomic WRITE to lock (bus traffic!)
            with self._spin_lock:
                self.total_spins += spins

        def release(self):
            self._lock_word = 0  # Simple store to release

    lock = TASSpinlock()
    shared_counter = [0]
    num_threads = 8
    increments = 2000

    def worker(spinlock, counter, count):
        for _ in range(count):
            spinlock.acquire()
            counter[0] += 1
            spinlock.release()

    threads = []
    start = time.perf_counter()
    for _ in range(num_threads):
        t = threading.Thread(target=worker, args=(lock, shared_counter, increments))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * increments
    print(f"  Threads: {num_threads}, Increments/thread: {increments}")
    print(f"  Expected: {expected}, Actual: {shared_counter[0]}, "
          f"Correct: {shared_counter[0] == expected}")
    print(f"  Total spin iterations (wasted): {lock.total_spins:,}")
    print(f"  Time: {elapsed:.4f}s")
    print(f"  Problem: every spin iteration issues an atomic WRITE,")
    print(f"  saturating the memory bus even when lock is held.")
    print()
    return lock.total_spins, elapsed


# =============================================================================
# DEMO 2: Test-and-Test-and-Set (TTAS) Spinlock
# =============================================================================

def demo_ttas_spinlock():
    """
    Test-and-test-and-set: first READ the lock (can be served from cache),
    only attempt TAS when the lock appears free.

    This dramatically reduces bus traffic because spinning threads read
    from their local L1 cache (Shared state) instead of issuing writes.
    """
    print("=" * 70)
    print("DEMO 2: Test-and-Test-and-Set (TTAS) Spinlock")
    print("=" * 70)

    class TTASSpinlock:
        """
        TTAS spinlock — spin on read first, then TAS only when looks free.
        Much less bus traffic than pure TAS.
        """
        def __init__(self):
            self._lock_word = 0
            self._sim_lock = threading.Lock()
            self.total_spins = 0
            self.read_spins = 0
            self.tas_attempts = 0
            self._spin_lock = threading.Lock()

        def _test_and_set(self):
            with self._sim_lock:
                old = self._lock_word
                self._lock_word = 1
                return old

        def _read(self):
            """Read lock value — in real hardware, served from L1 cache."""
            with self._sim_lock:
                return self._lock_word

        def acquire(self):
            spins = 0
            reads = 0
            tas = 0
            while True:
                # Phase 1: TEST — spin on read (cached, no bus traffic)
                while self._read() == 1:
                    reads += 1
                    spins += 1

                # Phase 2: TEST-AND-SET — lock looks free, try to grab it
                tas += 1
                if self._test_and_set() == 0:
                    break  # Got the lock!
                spins += 1
                # TAS failed — another thread beat us, go back to reading

            with self._spin_lock:
                self.total_spins += spins
                self.read_spins += reads
                self.tas_attempts += tas

        def release(self):
            with self._sim_lock:
                self._lock_word = 0

    lock = TTASSpinlock()
    shared_counter = [0]
    num_threads = 8
    increments = 2000

    def worker(spinlock, counter, count):
        for _ in range(count):
            spinlock.acquire()
            counter[0] += 1
            spinlock.release()

    threads = []
    start = time.perf_counter()
    for _ in range(num_threads):
        t = threading.Thread(target=worker, args=(lock, shared_counter, increments))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * increments
    print(f"  Threads: {num_threads}, Increments/thread: {increments}")
    print(f"  Expected: {expected}, Actual: {shared_counter[0]}, "
          f"Correct: {shared_counter[0] == expected}")
    print(f"  Total spin iterations: {lock.total_spins:,}")
    print(f"    Read spins (cached, no bus traffic): {lock.read_spins:,}")
    print(f"    TAS attempts (bus write): {lock.tas_attempts:,}")
    print(f"  Time: {elapsed:.4f}s")
    print(f"  Improvement: most spins are reads (local cache), not writes.")
    print(f"  TAS only fires when lock looks free — much less bus traffic.")
    print()
    return lock.total_spins, elapsed


# =============================================================================
# DEMO 3: Ticket Lock
# =============================================================================

def demo_ticket_lock():
    """
    Implements a ticket lock using fetch-and-add.

    Each thread takes a ticket number, then spins until now_serving matches.
    This guarantees strict FIFO ordering — no starvation.

    Ticket locks are used in the Linux kernel (before MCS was adopted)
    and are popular in HFT for fairness-sensitive paths.
    """
    print("=" * 70)
    print("DEMO 3: Ticket Lock — FIFO Fairness")
    print("=" * 70)

    class TicketLock:
        """
        Ticket lock: FIFO fair spinlock.
        Uses fetch-and-add for ticket, spins on now_serving.
        """
        def __init__(self):
            self.next_ticket = 0
            self.now_serving = 0
            self._ticket_lock = threading.Lock()  # For atomic fetch-and-add
            self._serving_lock = threading.Lock()  # For atomic read of serving
            self.total_spins = 0
            self.acquisition_order = []
            self._order_lock = threading.Lock()

        def _fetch_and_add_ticket(self):
            with self._ticket_lock:
                ticket = self.next_ticket
                self.next_ticket += 1
                return ticket

        def acquire(self, thread_id=None):
            my_ticket = self._fetch_and_add_ticket()
            spins = 0
            while True:
                with self._serving_lock:
                    if self.now_serving == my_ticket:
                        break
                spins += 1

            with self._order_lock:
                self.total_spins += spins
                if thread_id is not None:
                    self.acquisition_order.append(thread_id)

        def release(self):
            with self._serving_lock:
                self.now_serving += 1

    lock = TicketLock()
    shared_counter = [0]
    num_threads = 8
    increments = 1000

    def worker(spinlock, counter, count, tid):
        for _ in range(count):
            spinlock.acquire(thread_id=tid)
            counter[0] += 1
            spinlock.release()

    threads = []
    start = time.perf_counter()
    for i in range(num_threads):
        t = threading.Thread(target=worker, args=(lock, shared_counter, increments, i))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * increments
    print(f"  Threads: {num_threads}, Increments/thread: {increments}")
    print(f"  Expected: {expected}, Actual: {shared_counter[0]}, "
          f"Correct: {shared_counter[0] == expected}")
    print(f"  Total spin iterations: {lock.total_spins:,}")
    print(f"  Time: {elapsed:.4f}s")

    # Show fairness: count acquisitions per thread
    from collections import Counter
    order_counts = Counter(lock.acquisition_order)
    print(f"  Acquisitions per thread: {dict(sorted(order_counts.items()))}")

    # Show FIFO property: check that ordering is fair
    if lock.acquisition_order:
        # Check last 20 entries to show interleaving
        sample = lock.acquisition_order[:20]
        print(f"  First 20 acquisitions (FIFO order): {sample}")

    print(f"  Fairness: each thread gets ~{increments} acquisitions (equal share).")
    print(f"  No starvation possible — guaranteed by FIFO ticket ordering.")
    print()
    return lock.total_spins, elapsed


# =============================================================================
# DEMO 4: MCS Lock
# =============================================================================

def demo_mcs_lock():
    """
    Implements the MCS (Mellor-Crummey and Scott) lock.

    Each thread spins on its OWN node, not a shared variable. When a thread
    unlocks, it only invalidates the next waiter's cache line — O(1) bus
    traffic regardless of the number of waiters.

    MCS is the gold standard for scalable spinlocks. Linux adopted it for
    its qspinlock implementation. In HFT, MCS locks are used on NUMA systems
    where cache line bouncing is particularly expensive.
    """
    print("=" * 70)
    print("DEMO 4: MCS Lock — O(1) Bus Traffic Per Unlock")
    print("=" * 70)

    class MCSNode:
        """Per-thread queue node. Each thread spins on its own node."""
        def __init__(self):
            self.locked = False   # True = must spin, False = your turn
            self.next = None      # Next waiter in queue

    class MCSLock:
        """
        MCS queue lock. Threads form a linked list; each spins on
        its own node. Unlock notifies only the immediate successor.
        """
        def __init__(self):
            self.tail = None       # Tail of the queue
            self._tail_lock = threading.Lock()  # Simulates atomic swap/CAS
            self.total_spins = 0
            self._stats_lock = threading.Lock()

        def acquire(self, node):
            """
            Append our node to the queue tail (atomic swap).
            If there was a predecessor, link ourselves and spin.
            """
            node.next = None
            node.locked = True

            with self._tail_lock:
                pred = self.tail
                self.tail = node

            if pred is not None:
                # Link predecessor to us
                pred.next = node
                # Spin on OUR OWN node (own cache line!)
                spins = 0
                while node.locked:
                    spins += 1
                with self._stats_lock:
                    self.total_spins += spins

        def release(self, node):
            """
            If we are the last in queue, set tail to None.
            Otherwise, wake up the next waiter.
            """
            if node.next is None:
                with self._tail_lock:
                    if self.tail is node:
                        self.tail = None
                        return
                # Someone is appending; wait for them to link
                while node.next is None:
                    pass

            # Wake up next waiter by setting their locked = False
            # Only THIS cache line gets invalidated — O(1)!
            node.next.locked = False

    lock = MCSLock()
    shared_counter = [0]
    num_threads = 8
    increments = 1000

    def worker(mcs_lock, counter, count):
        for _ in range(count):
            node = MCSNode()  # Per-acquisition node (could reuse per-thread)
            mcs_lock.acquire(node)
            counter[0] += 1
            mcs_lock.release(node)

    threads = []
    start = time.perf_counter()
    for _ in range(num_threads):
        t = threading.Thread(target=worker, args=(lock, shared_counter, increments))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * increments
    print(f"  Threads: {num_threads}, Increments/thread: {increments}")
    print(f"  Expected: {expected}, Actual: {shared_counter[0]}, "
          f"Correct: {shared_counter[0] == expected}")
    print(f"  Total spin iterations: {lock.total_spins:,}")
    print(f"  Time: {elapsed:.4f}s")
    print()
    print(f"  Why MCS scales:")
    print(f"    TAS/TTAS: unlock invalidates ALL waiters' cache lines → O(N)")
    print(f"    Ticket:   unlock changes now_serving → O(N) invalidations")
    print(f"    MCS:      unlock sets ONE node's flag → O(1) invalidation")
    print(f"  On a 64-core system, that's the difference between 64 cache")
    print(f"  line invalidations and 1.")
    print()
    return lock.total_spins, elapsed


# =============================================================================
# DEMO 5: Benchmark Comparison Under Contention
# =============================================================================

def demo_benchmark_comparison():
    """
    Runs all four spinlock variants under identical conditions and compares:
    - Total spin iterations (wasted work)
    - Wall-clock time
    - Correctness

    This shows the tradeoff between simplicity and scalability.
    In real hardware, the differences are much more dramatic — MCS locks
    can be 10-100x faster than TAS under high contention on many cores.
    """
    print("=" * 70)
    print("DEMO 5: Benchmark Comparison — All Spinlock Variants")
    print("=" * 70)
    print()

    num_threads_list = [2, 4, 8]
    increments = 500

    # We need self-contained lock classes for the benchmark
    class TASLock:
        def __init__(self):
            self._lock_word = 0
            self._sim = threading.Lock()
            self.spins = 0
            self._sl = threading.Lock()
        def acquire(self):
            s = 0
            while True:
                with self._sim:
                    old = self._lock_word
                    self._lock_word = 1
                if old == 0:
                    break
                s += 1
            with self._sl:
                self.spins += s
        def release(self):
            with self._sim:
                self._lock_word = 0

    class TTASLock:
        def __init__(self):
            self._lock_word = 0
            self._sim = threading.Lock()
            self.spins = 0
            self._sl = threading.Lock()
        def acquire(self):
            s = 0
            while True:
                while True:
                    with self._sim:
                        val = self._lock_word
                    if val == 0:
                        break
                    s += 1
                with self._sim:
                    old = self._lock_word
                    self._lock_word = 1
                if old == 0:
                    break
                s += 1
            with self._sl:
                self.spins += s
        def release(self):
            with self._sim:
                self._lock_word = 0

    class TicketLockB:
        def __init__(self):
            self.next_ticket = 0
            self.now_serving = 0
            self._tl = threading.Lock()
            self._sl2 = threading.Lock()
            self.spins = 0
            self._sl = threading.Lock()
        def acquire(self):
            with self._tl:
                my = self.next_ticket
                self.next_ticket += 1
            s = 0
            while True:
                with self._sl2:
                    if self.now_serving == my:
                        break
                s += 1
            with self._sl:
                self.spins += s
        def release(self):
            with self._sl2:
                self.now_serving += 1

    class MCSNodeB:
        def __init__(self):
            self.locked = False
            self.next = None

    class MCSLockB:
        def __init__(self):
            self.tail = None
            self._tl = threading.Lock()
            self.spins = 0
            self._sl = threading.Lock()
        def acquire(self, node):
            node.next = None
            node.locked = True
            with self._tl:
                pred = self.tail
                self.tail = node
            if pred is not None:
                pred.next = node
                s = 0
                while node.locked:
                    s += 1
                with self._sl:
                    self.spins += s
        def release(self, node):
            if node.next is None:
                with self._tl:
                    if self.tail is node:
                        self.tail = None
                        return
                while node.next is None:
                    pass
            node.next.locked = False

    def run_benchmark(lock_class, num_threads, increments, is_mcs=False):
        lock = lock_class()
        counter = [0]

        def work(lk, ctr, n):
            for _ in range(n):
                if is_mcs:
                    nd = MCSNodeB()
                    lk.acquire(nd)
                    ctr[0] += 1
                    lk.release(nd)
                else:
                    lk.acquire()
                    ctr[0] += 1
                    lk.release()

        threads = []
        start = time.perf_counter()
        for _ in range(num_threads):
            t = threading.Thread(target=work, args=(lock, counter, increments))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start
        correct = counter[0] == num_threads * increments
        return lock.spins, elapsed, correct

    # Header
    print(f"  {'Threads':<10} {'Lock Type':<16} {'Spins':>10} {'Time (s)':>10} {'Correct':>8}")
    print(f"  {'─'*10} {'─'*16} {'─'*10} {'─'*10} {'─'*8}")

    for nt in num_threads_list:
        results = []
        for name, cls, is_mcs in [
            ("TAS", TASLock, False),
            ("TTAS", TTASLock, False),
            ("Ticket", TicketLockB, False),
            ("MCS", MCSLockB, True),
        ]:
            spins, elapsed, correct = run_benchmark(cls, nt, increments, is_mcs)
            results.append((name, spins, elapsed, correct))
            print(f"  {nt:<10} {name:<16} {spins:>10,} {elapsed:>10.4f} {'YES' if correct else 'NO':>8}")
        print()

    print(f"  Note: In Python (with GIL), the performance differences are")
    print(f"  muted. On real hardware with true parallelism:")
    print(f"    - TAS degrades severely >4 cores (bus saturation)")
    print(f"    - TTAS is 2-5x better than TAS")
    print(f"    - Ticket lock matches TTAS but adds FIFO fairness")
    print(f"    - MCS scales near-linearly — O(1) bus traffic per unlock")
    print(f"    - On 64+ cores, MCS can be 50-100x faster than TAS")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("=" * 70)
    print("KEY TAKEAWAYS — DAY 36: SPINLOCKS")
    print("=" * 70)
    print("""
  1. SPIN WHEN SHORT: If your critical section is shorter than a context
     switch (~1-5 us), spinning wastes less time than sleeping. HFT
     critical sections are often 50-200 ns — spinlocks are mandatory.

  2. TAS IS TERRIBLE AT SCALE: Every spin iteration writes to the lock,
     requiring exclusive cache line ownership. N threads = N writes/spin
     = memory bus saturation. Never use plain TAS in production.

  3. TTAS IS THE MINIMUM: Read first (local cache), TAS only when free.
     Reduces bus traffic by orders of magnitude. Add exponential backoff
     for even better behavior under contention.

  4. TICKET LOCKS ADD FAIRNESS: fetch-and-add gives unique tickets, FIFO
     order is guaranteed. No starvation. Used in Linux kernel (before MCS).
     Weakness: all waiters spin on the same now_serving cache line.

  5. MCS IS THE GOLD STANDARD: O(1) bus traffic per unlock because each
     thread spins on its own cache line. Scales to hundreds of cores.
     Linux's qspinlock is MCS-based. Use MCS on NUMA systems.

  6. BACKOFF MATTERS: Exponential backoff between retries reduces
     contention. Without backoff, contending threads create an
     invalidation storm on every lock release.

  7. KNOW YOUR TRADEOFFS:
     - TAS:    simple, terrible scaling, no fairness
     - TTAS:   simple, good scaling, no fairness
     - Ticket: simple, moderate scaling, FIFO fair
     - MCS:    complex, excellent scaling, FIFO fair

  HFT RELEVANCE: On a modern market data path, the order book lock is
  acquired millions of times per second. The difference between TAS and
  MCS can be 10 us vs 100 ns of lock acquisition time. At 100,000
  messages/second, that's 1 second vs 10 ms of total lock overhead —
  the difference between a competitive and a non-competitive system.
""")


CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstdint>

// --- TAS spinlock (GCC builtins) ---
// Replaces Python's TASSpinlock simulation.
struct TASLock {
    volatile int lock_ = 0;
    void acquire() {
        while (__atomic_test_and_set(&lock_, __ATOMIC_ACQUIRE))
            ;  // spin -- every iteration issues a write (bus traffic)
    }
    void release() {
        __atomic_clear(&lock_, __ATOMIC_RELEASE);
    }
};

// --- TTAS: read first (cached), TAS only when looks free ---
struct TTASLock {
    std::atomic<int> lock_{0};
    void acquire() {
        for (;;) {
            while (lock_.load(std::memory_order_relaxed) != 0)
                ;  // spin on read -- local L1 cache, zero bus traffic
            if (lock_.exchange(1, std::memory_order_acquire) == 0)
                return;  // got it
        }
    }
    void release() { lock_.store(0, std::memory_order_release); }
};

// --- Ticket lock with __atomic_fetch_add ---
// Replaces Python's TicketLock. FIFO fair, no starvation.
struct TicketLock {
    alignas(64) std::atomic<uint32_t> next_ticket{0};
    alignas(64) std::atomic<uint32_t> now_serving{0};

    void acquire() {
        uint32_t my = next_ticket.fetch_add(1, std::memory_order_relaxed);
        while (now_serving.load(std::memory_order_acquire) != my)
            ;  // spin on own ticket -- FIFO order guaranteed
    }
    void release() {
        now_serving.fetch_add(1, std::memory_order_release);
    }
};

// KEY: TAS = simple but terrible scaling. TTAS = read-spin in cache.
// Ticket = FIFO fair. MCS = O(1) bus traffic (spin on own cache line).
"""


if __name__ == "__main__":
    demo_tas_spinlock()
    demo_ttas_spinlock()
    demo_ticket_lock()
    demo_mcs_lock()
    demo_benchmark_comparison()
    print_takeaways()
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - LWN, "Ticket spinlocks" -- the FIFO-fair ticket lock that replaced the
#   unfair test-and-set spinlock in the Linux kernel.
#   https://lwn.net/Articles/267968/
# - LWN, "MCS locks and qspinlocks" -- cache-friendly queued spinlocks
#   where each waiter spins on its own local flag (no cache-line bounce).
#   https://lwn.net/Articles/590243/
# - Herlihy & Shavit, "The Art of Multiprocessor Programming" (2012) --
#   spin locks, TTAS, exponential backoff, and MCS/CLH queue locks.
#   (no URL)
# =============================================================================
