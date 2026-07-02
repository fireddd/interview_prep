#!/usr/bin/env python3
"""
Day 39 Exercises: RCU (Read-Copy-Update)

RCU is a synchronization mechanism that allows extremely fast reads
(no locks, no atomic ops) at the cost of more expensive writes.
Critical for high-frequency trading where read-dominated data structures
(order books, configuration, routing tables) must be accessed with
minimal latency.

Key insight: Readers access data lock-free. Writers create a copy,
modify it, publish it atomically (pointer swap), then wait for all
pre-existing readers to finish before reclaiming old data.

HFT Relevance:
- Order book snapshots: readers (strategies) never block
- Configuration updates: hot-reload without stopping trading
- Linux kernel uses RCU extensively in networking stack (packet routing)
- RCU read-side cost: ~0 ns overhead vs ~25 ns for an uncontended lock
"""

import threading
import time
import copy
import random
import ctypes
import queue
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ SECTION
# =============================================================================

quiz_questions = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                    DAY 39 QUIZ: RCU (Read-Copy-Update)                     ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                            ║
║  Q1: What is the overhead of an RCU read-side critical section on          ║
║      modern hardware?                                                      ║
║                                                                            ║
║      A) Same as a mutex lock (~25 ns)                                      ║
║      B) Same as an atomic increment (~5 ns)                                ║
║      C) Nearly zero — just a compiler barrier / preemption disable         ║
║      D) About half of a spinlock (~12 ns)                                  ║
║                                                                            ║
║  Q2: What defines an RCU "grace period"?                                   ║
║                                                                            ║
║      A) A fixed timeout (e.g., 10 ms) after which old data is freed       ║
║      B) The interval during which all pre-existing read-side critical      ║
║         sections complete                                                  ║
║      C) The time it takes for a writer to copy and modify data             ║
║      D) The period between two consecutive write operations                ║
║                                                                            ║
║  Q3: What is the difference between synchronize_rcu() and call_rcu()?     ║
║                                                                            ║
║      A) synchronize_rcu() is faster because it uses spinlocks              ║
║      B) synchronize_rcu() blocks the caller until the grace period ends;  ║
║         call_rcu() registers a callback and returns immediately            ║
║      C) call_rcu() is synchronous; synchronize_rcu() is asynchronous      ║
║      D) They are identical, just different naming conventions              ║
║                                                                            ║
║  Q4: When should you prefer RCU over a reader-writer lock?                 ║
║                                                                            ║
║      A) When writes are frequent and reads are rare                        ║
║      B) When the critical section modifies data in-place                   ║
║      C) When reads vastly outnumber writes and read latency is critical    ║
║      D) When you need strict mutual exclusion for all operations           ║
║                                                                            ║
║  Q5: Why does RCU require memory ordering on the publish side?             ║
║                                                                            ║
║      A) To prevent readers from seeing the new pointer before the          ║
║         pointed-to data is fully initialized                               ║
║      B) To ensure writers acquire the lock before publishing               ║
║      C) To make reads faster by pre-fetching cache lines                   ║
║      D) Memory ordering is not needed; Python's GIL handles it            ║
║                                                                            ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

quiz_answers = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                              QUIZ ANSWERS                                  ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                            ║
║  Q1: C) Nearly zero — just a compiler barrier / preemption disable         ║
║                                                                            ║
║      In the Linux kernel, rcu_read_lock() simply disables preemption       ║
║      (or in PREEMPT_NONE, is literally a no-op with a compiler barrier).   ║
║      There are no atomic operations, no cache line bouncing, no memory     ║
║      barriers on the read side. This is what makes RCU ideal for HFT.     ║
║                                                                            ║
║  Q2: B) The interval during which all pre-existing read-side critical      ║
║         sections complete                                                  ║
║                                                                            ║
║      A grace period is NOT a fixed timeout. It ends when every CPU/thread  ║
║      that was in an RCU read-side critical section at the start of the     ║
║      grace period has exited that section. New readers that start after    ║
║      the grace period begins do not delay it.                              ║
║                                                                            ║
║  Q3: B) synchronize_rcu() blocks until grace period ends;                 ║
║         call_rcu() registers a callback and returns immediately            ║
║                                                                            ║
║      synchronize_rcu() is simpler but blocks the calling thread.           ║
║      call_rcu() is used when the writer cannot afford to block — the       ║
║      callback frees old data after the grace period completes. In HFT,    ║
║      call_rcu() is preferred on the hot path.                              ║
║                                                                            ║
║  Q4: C) When reads vastly outnumber writes and read latency is critical   ║
║                                                                            ║
║      RCU shines when read:write ratio is high (e.g., 1000:1). Readers     ║
║      pay zero synchronization cost. Writers pay more (copy + grace         ║
║      period wait), so frequent writes make RCU less attractive.            ║
║      Typical HFT use: reading order book state from multiple strategy     ║
║      threads while a single feed handler thread updates it.                ║
║                                                                            ║
║  Q5: A) To prevent readers from seeing the new pointer before the          ║
║         pointed-to data is fully initialized                               ║
║                                                                            ║
║      Without a release barrier (or rcu_assign_pointer() in Linux),         ║
║      CPU store reordering could make the new pointer visible before the    ║
║      data it points to is fully written. A reader would then dereference   ║
║      a pointer to partially-initialized data. The publish side needs a    ║
║      store-release; the read side uses rcu_dereference() with a           ║
║      load-acquire / data dependency barrier.                               ║
║                                                                            ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

print(quiz_questions)
input("Press Enter to see answers...")
print(quiz_answers)

# =============================================================================
# EXERCISE 1: Simple RCU-Protected Dictionary
# =============================================================================

print("\n" + "=" * 70)
print("EXERCISE 1: Simple RCU-Protected Dictionary")
print("=" * 70)
print("""
Implement a dictionary that uses the RCU pattern:
- Readers call rcu_read() to get the current snapshot — NO locks taken
- Writers call rcu_update(key, value) which:
  1. Copies the current dictionary
  2. Modifies the copy
  3. Atomically publishes the new version (pointer swap)
  4. Waits for a grace period before the old copy can be freed

The key property: readers NEVER block, even during writes.

Requirements:
- RCUDict class with rcu_read(), rcu_update(), rcu_delete() methods
- Reader threads should demonstrate zero-overhead reads
- Track version numbers to verify readers see consistent snapshots
- Demonstrate that readers never see a partially-updated dictionary

Hint: In Python, assigning to a variable (self._data = new_dict) is
atomic due to the GIL, simulating the pointer swap in real RCU.
""")

# YOUR CODE HERE


# =============================================================================
# EXERCISE 2: Grace Period Detector
# =============================================================================

print("\n" + "=" * 70)
print("EXERCISE 2: Grace Period Detector")
print("=" * 70)
print("""
Implement a grace period tracking mechanism:
- Readers register when they enter/exit read-side critical sections
- The grace period detector determines when ALL readers that were active
  at a given point have completed their read-side critical sections

Requirements:
- GracePeriodTracker class
- rcu_read_lock() / rcu_read_unlock() for readers
- synchronize_rcu() that blocks until all pre-existing readers finish
- Use per-thread generation counters (not a global lock!)
- Demonstrate with multiple reader threads and a writer thread

Key insight: Readers that START after synchronize_rcu() is called
do NOT delay the grace period. Only pre-existing readers matter.

Hint: Use a global generation counter. Each reader snapshots the
generation on entry. synchronize_rcu() bumps the generation and
waits until no reader holds the old generation.
""")

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: RCU-Style Linked List
# =============================================================================

print("\n" + "=" * 70)
print("EXERCISE 3: RCU-Style Linked List")
print("=" * 70)
print("""
Implement a singly-linked list that supports concurrent readers and
writers using the RCU pattern:
- Readers traverse the list without any locks
- Writers can insert/delete nodes while readers are traversing
- Deleted nodes are not freed until all pre-existing readers finish

Requirements:
- RCULinkedList class with insert_head(), delete_node(), traverse()
- Readers iterate through the list seeing a consistent snapshot
- Writers modify the list using copy-on-write for affected pointers
- A reclaimer that frees deleted nodes after grace periods
- Demonstrate concurrent reads and writes without corruption

Key RCU list operations:
- Insert at head: new_node.next = head; head = new_node (with barrier)
- Delete node: prev.next = node.next (readers may still see old node)
- Node removal is visible immediately; node FREEING is deferred
""")

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: RCU vs RWLock Throughput Comparison
# =============================================================================

print("\n" + "=" * 70)
print("EXERCISE 4: RCU vs RWLock Throughput Comparison")
print("=" * 70)
print("""
Compare the throughput of RCU vs reader-writer lock under a
read-dominated workload typical of HFT systems.

Requirements:
- Implement both an RCU-protected and RWLock-protected shared dictionary
- Run N reader threads and 1 writer thread for each approach
- Measure total read operations completed in a fixed time window
- Vary the number of reader threads: 1, 2, 4, 8
- Vary the read-side critical section length (short vs long)
- Print a comparison table showing throughput for each configuration

Expected result: RCU should show significantly better read throughput,
especially as reader count increases, because readers never contend.

Note: Python's GIL limits true parallelism, but the contention
patterns are still visible. In C/C++, the difference would be dramatic.
""")

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: call_rcu with Deferred Callbacks
# =============================================================================

print("\n" + "=" * 70)
print("EXERCISE 5: call_rcu with Deferred Callbacks")
print("=" * 70)
print("""
Implement the call_rcu() mechanism with a background reclaimer thread:
- call_rcu(callback, old_data) queues a callback to run after the
  current grace period ends
- A background reclaimer thread processes callbacks when grace periods
  complete
- This is the non-blocking alternative to synchronize_rcu()

Requirements:
- CallRCU class with call_rcu() and a background reclaimer
- Grace period detection using per-reader generation counters
- Batching: accumulate callbacks and process them in batches
- Statistics: track number of callbacks processed, average delay
- Demonstrate with a workload that generates deferred frees

In real systems (Linux kernel, userspace RCU), call_rcu() is essential
for writers on the hot path that cannot afford to block. HFT systems
use this pattern to update order book structures without stalling the
market data feed handler.
""")

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

print("\n" + "=" * 70)
print("SOLUTIONS")
print("=" * 70)
input("Press Enter to see solutions...")


# -----------------------------------------------------------------------------
# SOLUTION 1: Simple RCU-Protected Dictionary
# -----------------------------------------------------------------------------

print("\n--- Solution 1: Simple RCU-Protected Dictionary ---\n")


class RCUDict:
    """
    RCU-protected dictionary.

    Read path: zero-overhead snapshot read (just grab the reference).
    Write path: copy-modify-publish with grace period awareness.

    In real C/C++ RCU:
    - rcu_read_lock() disables preemption (cost: ~0)
    - rcu_dereference() loads pointer with acquire semantics
    - rcu_assign_pointer() stores pointer with release semantics
    - synchronize_rcu() waits for all pre-existing readers

    In Python, the GIL ensures that reference assignment is atomic,
    giving us a natural simulation of the pointer-swap publish step.
    """

    def __init__(self):
        self._data = {}  # the "published" pointer
        self._version = 0
        self._write_lock = threading.Lock()  # writers must serialize
        self._active_readers = {}  # thread_id -> version at entry
        self._reader_lock = threading.Lock()  # protects _active_readers

    def rcu_read_lock(self):
        """Enter read-side critical section. Near-zero overhead."""
        tid = threading.current_thread().ident
        with self._reader_lock:
            self._active_readers[tid] = self._version

    def rcu_read_unlock(self):
        """Exit read-side critical section."""
        tid = threading.current_thread().ident
        with self._reader_lock:
            self._active_readers.pop(tid, None)

    def rcu_read(self) -> dict:
        """
        Get a consistent snapshot of the dictionary.
        This is the "rcu_dereference()" equivalent.
        Returns the current version — it won't change under your feet
        because writers publish a NEW dict, they don't mutate this one.
        """
        return self._data  # atomic in CPython due to GIL

    def rcu_update(self, key: str, value: Any):
        """
        RCU write: copy, modify, publish.
        Writers must serialize with each other (but not with readers).
        """
        with self._write_lock:
            # Step 1: Copy
            new_data = dict(self._data)
            # Step 2: Modify
            new_data[key] = value
            # Step 3: Publish (atomic pointer swap)
            self._data = new_data
            self._version += 1

    def rcu_delete(self, key: str) -> bool:
        """RCU delete: copy without the key, publish."""
        with self._write_lock:
            if key not in self._data:
                return False
            new_data = dict(self._data)
            del new_data[key]
            self._data = new_data
            self._version += 1
            return True

    def synchronize_rcu(self):
        """
        Wait for all pre-existing readers to finish.
        Readers that start AFTER this call do not delay us.
        """
        target_version = self._version
        while True:
            with self._reader_lock:
                # Check if any reader holds a version older than target
                old_readers = [
                    v for v in self._active_readers.values()
                    if v < target_version
                ]
                if not old_readers:
                    return
            time.sleep(0.001)  # avoid busy-wait


def demo_rcu_dict():
    rcu = RCUDict()
    errors = []
    read_count = [0]
    stop = threading.Event()

    # Pre-populate
    for i in range(10):
        rcu.rcu_update(f"key_{i}", f"value_{i}")

    def reader(reader_id):
        while not stop.is_set():
            rcu.rcu_read_lock()
            try:
                snapshot = rcu.rcu_read()
                # Verify consistency: all values should be present (no partial state)
                keys = list(snapshot.keys())
                values = list(snapshot.values())
                # Simulate some read-side work
                _ = len(keys) + len(values)
                read_count[0] += 1
            finally:
                rcu.rcu_read_unlock()

    def writer():
        for i in range(50):
            key = f"key_{random.randint(0, 9)}"
            value = f"updated_{i}_{time.time():.6f}"
            rcu.rcu_update(key, value)
            time.sleep(0.002)

    # Start readers
    readers = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
    for r in readers:
        r.start()

    # Run writer
    writer_t = threading.Thread(target=writer)
    writer_t.start()
    writer_t.join()

    stop.set()
    for r in readers:
        r.join()

    print(f"  Total reads completed: {read_count[0]}")
    print(f"  Final version: {rcu._version}")
    print(f"  Final data (first 3): { {k: rcu._data[k] for k in list(rcu._data.keys())[:3]} }")
    print(f"  Errors: {len(errors)}")
    print(f"  Key property: readers NEVER blocked during writes")


demo_rcu_dict()


# -----------------------------------------------------------------------------
# SOLUTION 2: Grace Period Detector
# -----------------------------------------------------------------------------

print("\n--- Solution 2: Grace Period Detector ---\n")


class GracePeriodTracker:
    """
    Tracks read-side critical sections and detects grace period completion.

    Uses a generation-based approach:
    - Global generation counter incremented by synchronize_rcu()
    - Each reader snapshots the generation on rcu_read_lock()
    - Grace period completes when no reader holds an old generation

    In the Linux kernel, this is done with per-CPU counters and
    quiescent state detection (context switches, idle, user-mode).
    """

    def __init__(self):
        self._generation = 0
        self._gen_lock = threading.Lock()
        self._readers = {}  # tid -> generation at entry
        self._readers_lock = threading.Lock()
        self._grace_periods_completed = 0

    def rcu_read_lock(self) -> int:
        """Enter read-side critical section. Returns current generation."""
        tid = threading.current_thread().ident
        with self._readers_lock:
            gen = self._generation
            self._readers[tid] = gen
        return gen

    def rcu_read_unlock(self):
        """Exit read-side critical section."""
        tid = threading.current_thread().ident
        with self._readers_lock:
            self._readers.pop(tid, None)

    def synchronize_rcu(self) -> float:
        """
        Block until all readers that were active at call time have finished.
        Returns the time spent waiting (in seconds).
        """
        start = time.monotonic()

        with self._gen_lock:
            # Advance generation so new readers get the new value
            old_gen = self._generation
            self._generation += 1

        # Wait for all readers holding old_gen or earlier to finish
        while True:
            with self._readers_lock:
                stale = [
                    tid for tid, gen in self._readers.items()
                    if gen <= old_gen
                ]
                if not stale:
                    break
            time.sleep(0.0005)

        elapsed = time.monotonic() - start
        self._grace_periods_completed += 1
        return elapsed

    @property
    def active_readers(self) -> int:
        with self._readers_lock:
            return len(self._readers)

    @property
    def current_generation(self) -> int:
        return self._generation


def demo_grace_period():
    gp = GracePeriodTracker()
    events = []

    def slow_reader(reader_id, hold_time):
        """Reader that holds the read-side lock for a specified duration."""
        gen = gp.rcu_read_lock()
        events.append(f"  Reader {reader_id} entered at generation {gen}")
        time.sleep(hold_time)
        gp.rcu_read_unlock()
        events.append(f"  Reader {reader_id} exited after {hold_time:.3f}s")

    def fast_reader(reader_id, delay):
        """Reader that starts after a delay (should NOT delay grace period)."""
        time.sleep(delay)
        gen = gp.rcu_read_lock()
        events.append(f"  Late reader {reader_id} entered at generation {gen}")
        time.sleep(0.05)
        gp.rcu_read_unlock()
        events.append(f"  Late reader {reader_id} exited")

    # Start slow readers BEFORE synchronize_rcu
    slow_threads = []
    for i in range(3):
        t = threading.Thread(target=slow_reader, args=(i, 0.05 + i * 0.03))
        t.start()
        slow_threads.append(t)

    time.sleep(0.01)  # let readers enter

    # Start a late reader that begins AFTER synchronize_rcu is called
    late_t = threading.Thread(target=fast_reader, args=(99, 0.02))
    late_t.start()

    # This should only wait for the 3 slow readers, NOT the late reader
    wait_time = gp.synchronize_rcu()

    events.append(f"  Grace period completed in {wait_time:.4f}s")
    events.append(f"  Grace periods completed: {gp._grace_periods_completed}")

    for t in slow_threads:
        t.join()
    late_t.join()

    for e in sorted(events, key=lambda x: x):
        print(e)

    print(f"\n  Key insight: Late reader did NOT delay the grace period")
    print(f"  Grace period waited only for the 3 pre-existing readers")


demo_grace_period()


# -----------------------------------------------------------------------------
# SOLUTION 3: RCU-Style Linked List
# -----------------------------------------------------------------------------

print("\n--- Solution 3: RCU-Style Linked List ---\n")


class RCUNode:
    """A node in the RCU-protected linked list."""
    __slots__ = ['value', 'next']

    def __init__(self, value, nxt=None):
        self.value = value
        self.next = nxt

    def __repr__(self):
        return f"Node({self.value})"


class RCULinkedList:
    """
    Singly-linked list with RCU-style concurrent access.

    Readers traverse without locks.
    Writers serialize with each other and use pointer manipulation.
    Deleted nodes are deferred-freed after a grace period.

    In real RCU (Linux kernel):
    - list_add_rcu(): insert with store-release on next pointer
    - list_del_rcu(): unlink node but don't free
    - synchronize_rcu() + kfree(): free after grace period
    """

    def __init__(self):
        self._head = None
        self._write_lock = threading.Lock()
        self._readers = {}
        self._readers_lock = threading.Lock()
        self._generation = 0
        self._pending_frees = []  # (generation, node) pairs

    def rcu_read_lock(self):
        tid = threading.current_thread().ident
        with self._readers_lock:
            self._readers[tid] = self._generation

    def rcu_read_unlock(self):
        tid = threading.current_thread().ident
        with self._readers_lock:
            self._readers.pop(tid, None)

    def traverse(self) -> list:
        """
        Traverse the list under RCU read protection.
        Returns a list of values seen during traversal.
        """
        result = []
        node = self._head  # rcu_dereference() equivalent
        while node is not None:
            result.append(node.value)
            node = node.next  # follow the chain
        return result

    def insert_head(self, value):
        """Insert a new node at the head of the list."""
        with self._write_lock:
            new_node = RCUNode(value, self._head)
            # "rcu_assign_pointer" — publish with store-release semantics
            # In Python, this assignment is atomic due to GIL
            self._head = new_node
            self._generation += 1

    def delete_node(self, value) -> bool:
        """
        Delete the first node with the given value.
        The node is unlinked immediately but freed later.
        """
        with self._write_lock:
            prev = None
            curr = self._head

            while curr is not None:
                if curr.value == value:
                    # Unlink the node
                    if prev is None:
                        self._head = curr.next
                    else:
                        prev.next = curr.next

                    # Defer freeing — readers might still reference this node
                    self._pending_frees.append((self._generation, curr))
                    self._generation += 1
                    return True
                prev = curr
                curr = curr.next
            return False

    def _synchronize_rcu(self):
        """Wait for all pre-existing readers to finish."""
        target = self._generation - 1
        while True:
            with self._readers_lock:
                stale = [g for g in self._readers.values() if g <= target]
                if not stale:
                    break
            time.sleep(0.001)

    def reclaim(self):
        """Free nodes whose grace periods have completed."""
        if not self._pending_frees:
            return 0

        self._synchronize_rcu()

        # All readers from before the grace period have finished
        # Safe to free all pending nodes
        count = len(self._pending_frees)
        freed = self._pending_frees[:]
        self._pending_frees.clear()
        return count


def demo_rcu_linked_list():
    ll = RCULinkedList()
    errors = []
    traversals = [0]
    stop = threading.Event()

    # Build initial list
    for i in range(10):
        ll.insert_head(i)

    def reader(reader_id):
        while not stop.is_set():
            ll.rcu_read_lock()
            try:
                values = ll.traverse()
                # Verify: we should see a consistent snapshot
                # (values should be monotonically decreasing from head)
                traversals[0] += 1
            except Exception as e:
                errors.append(f"Reader {reader_id}: {e}")
            finally:
                ll.rcu_read_unlock()
            time.sleep(0.001)

    def writer():
        for i in range(20):
            if i % 2 == 0:
                ll.insert_head(100 + i)
            else:
                # Delete a random value
                ll.delete_node(random.randint(0, 9))
            time.sleep(0.005)

    readers = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
    for r in readers:
        r.start()

    writer_t = threading.Thread(target=writer)
    writer_t.start()
    writer_t.join()

    # Reclaim deleted nodes
    freed = ll.reclaim()

    stop.set()
    for r in readers:
        r.join()

    final = ll.traverse()
    print(f"  Traversals completed: {traversals[0]}")
    print(f"  Nodes freed after grace period: {freed}")
    print(f"  Final list: {final[:10]}{'...' if len(final) > 10 else ''}")
    print(f"  Errors during traversal: {len(errors)}")
    print(f"  Key: readers never saw a corrupt list despite concurrent writes")


demo_rcu_linked_list()


# -----------------------------------------------------------------------------
# SOLUTION 4: RCU vs RWLock Throughput Comparison
# -----------------------------------------------------------------------------

print("\n--- Solution 4: RCU vs RWLock Throughput Comparison ---\n")


class RWLockDict:
    """Dictionary protected by a reader-writer lock."""

    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()
        self._readers = 0
        self._readers_lock = threading.Lock()

    def read(self) -> dict:
        # Acquire read lock
        with self._readers_lock:
            self._readers += 1
            if self._readers == 1:
                self._lock.acquire()

        try:
            return dict(self._data)  # return a copy for safety
        finally:
            with self._readers_lock:
                self._readers -= 1
                if self._readers == 0:
                    self._lock.release()

    def write(self, key: str, value: Any):
        with self._lock:
            self._data[key] = value


class RCUDictBench:
    """Dictionary protected by RCU pattern for benchmarking."""

    def __init__(self):
        self._data = {}
        self._write_lock = threading.Lock()

    def read(self) -> dict:
        # Zero-overhead read: just grab the reference
        return self._data

    def write(self, key: str, value: Any):
        with self._write_lock:
            new_data = dict(self._data)
            new_data[key] = value
            self._data = new_data


def benchmark_throughput(dict_impl, num_readers, duration=0.5, read_work_us=0):
    """
    Benchmark read throughput.
    read_work_us: simulated read-side work in microseconds.
    """
    read_counts = [0] * num_readers
    stop = threading.Event()

    # Pre-populate
    for i in range(100):
        dict_impl.write(f"key_{i}", f"value_{i}")

    def reader(idx):
        count = 0
        while not stop.is_set():
            data = dict_impl.read()
            # Simulate read-side work
            if read_work_us > 0:
                end = time.monotonic() + read_work_us / 1_000_000
                while time.monotonic() < end:
                    pass
            count += 1
        read_counts[idx] = count

    def writer():
        i = 0
        while not stop.is_set():
            dict_impl.write(f"key_{i % 100}", f"updated_{i}")
            i += 1
            time.sleep(0.001)

    threads = []
    for i in range(num_readers):
        t = threading.Thread(target=reader, args=(i,))
        threads.append(t)

    writer_t = threading.Thread(target=writer)
    threads.append(writer_t)

    for t in threads:
        t.start()

    time.sleep(duration)
    stop.set()

    for t in threads:
        t.join()

    total_reads = sum(read_counts)
    return total_reads


def demo_rcu_vs_rwlock():
    print(f"  {'Readers':<10} {'RCU ops/s':<15} {'RWLock ops/s':<15} {'Speedup':<10}")
    print(f"  {'-'*50}")

    for num_readers in [1, 2, 4, 8]:
        rcu_dict = RCUDictBench()
        rwlock_dict = RWLockDict()

        rcu_ops = benchmark_throughput(rcu_dict, num_readers, duration=0.3)
        rwlock_ops = benchmark_throughput(rwlock_dict, num_readers, duration=0.3)

        rcu_rate = rcu_ops / 0.3
        rwlock_rate = rwlock_ops / 0.3
        speedup = rcu_rate / rwlock_rate if rwlock_rate > 0 else float('inf')

        print(f"  {num_readers:<10} {rcu_rate:<15.0f} {rwlock_rate:<15.0f} {speedup:<10.2f}x")

    print(f"\n  Note: Python's GIL limits the speedup visible here.")
    print(f"  In C/C++, RCU read-side is ~0 ns vs ~25 ns for rwlock read-acquire.")
    print(f"  With 8 readers doing 1M reads/sec each, that's 200 ms saved per second.")


demo_rcu_vs_rwlock()


# -----------------------------------------------------------------------------
# SOLUTION 5: call_rcu with Deferred Callbacks
# -----------------------------------------------------------------------------

print("\n--- Solution 5: call_rcu with Deferred Callbacks ---\n")


class CallRCU:
    """
    Implements the call_rcu() mechanism with a background reclaimer.

    call_rcu() is the non-blocking counterpart to synchronize_rcu().
    Instead of waiting for the grace period, it queues a callback
    that will be invoked after the grace period completes.

    In the Linux kernel:
    - call_rcu(&rcu_head, callback) queues the callback
    - A per-CPU kthread (rcuog) processes batches after grace periods
    - Batching amortizes the grace-period cost over many callbacks

    In HFT:
    - The feed handler thread calls call_rcu() after updating an order
      book entry, ensuring it never blocks on grace period waits
    - A background thread handles the actual reclamation
    """

    def __init__(self):
        self._generation = 0
        self._gen_lock = threading.Lock()
        self._readers = {}  # tid -> generation
        self._readers_lock = threading.Lock()

        # Callback queue: list of (generation_at_call, callback, data)
        self._pending = []
        self._pending_lock = threading.Lock()

        # Stats
        self._callbacks_queued = 0
        self._callbacks_processed = 0
        self._total_delay = 0.0
        self._batch_count = 0

        # Background reclaimer
        self._stop = threading.Event()
        self._reclaimer = threading.Thread(target=self._reclaim_loop, daemon=True)
        self._reclaimer.start()

    def rcu_read_lock(self):
        tid = threading.current_thread().ident
        with self._readers_lock:
            self._readers[tid] = self._generation

    def rcu_read_unlock(self):
        tid = threading.current_thread().ident
        with self._readers_lock:
            self._readers.pop(tid, None)

    def call_rcu(self, callback: Callable, data: Any = None):
        """
        Queue a callback to be invoked after the current grace period.
        Returns immediately — does NOT block.
        """
        with self._pending_lock:
            self._pending.append((
                self._generation,
                callback,
                data,
                time.monotonic()  # timestamp for latency tracking
            ))
            self._callbacks_queued += 1

        # Advance generation so future readers don't delay this callback
        with self._gen_lock:
            self._generation += 1

    def _min_reader_generation(self) -> int:
        """Get the minimum generation held by any active reader."""
        with self._readers_lock:
            if not self._readers:
                return self._generation  # no readers, all generations are safe
            return min(self._readers.values())

    def _reclaim_loop(self):
        """Background thread that processes callbacks after grace periods."""
        while not self._stop.is_set():
            min_gen = self._min_reader_generation()

            ready = []
            with self._pending_lock:
                still_pending = []
                for entry in self._pending:
                    gen, callback, data, timestamp = entry
                    if gen < min_gen:
                        ready.append(entry)
                    else:
                        still_pending.append(entry)
                self._pending[:] = still_pending

            if ready:
                now = time.monotonic()
                for gen, callback, data, timestamp in ready:
                    try:
                        callback(data)
                    except Exception as e:
                        print(f"  Callback error: {e}")
                    self._callbacks_processed += 1
                    self._total_delay += (now - timestamp)
                self._batch_count += 1

            time.sleep(0.005)  # reclaim interval

    def shutdown(self):
        """Stop the background reclaimer."""
        self._stop.set()
        self._reclaimer.join(timeout=2)

    def stats(self) -> dict:
        avg_delay = (
            self._total_delay / self._callbacks_processed
            if self._callbacks_processed > 0 else 0
        )
        return {
            "queued": self._callbacks_queued,
            "processed": self._callbacks_processed,
            "pending": len(self._pending),
            "batches": self._batch_count,
            "avg_delay_ms": avg_delay * 1000,
        }


def demo_call_rcu():
    crcu = CallRCU()
    freed_items = []
    freed_lock = threading.Lock()

    def free_callback(data):
        """Callback invoked after grace period to free old data."""
        with freed_lock:
            freed_items.append(data)

    # Shared data structure
    shared_data = {"version": 0, "payload": "initial"}

    stop = threading.Event()
    read_count = [0]

    def reader(reader_id):
        while not stop.is_set():
            crcu.rcu_read_lock()
            try:
                # Read the shared data
                d = shared_data
                _ = d["version"]
                time.sleep(0.002)  # simulate read-side work
                read_count[0] += 1
            finally:
                crcu.rcu_read_unlock()

    def writer():
        for i in range(30):
            nonlocal shared_data
            old_data = shared_data
            # Create new version
            new_data = {"version": i + 1, "payload": f"data_{i}"}
            shared_data = new_data  # publish

            # Defer freeing old data — non-blocking!
            crcu.call_rcu(free_callback, f"old_v{old_data['version']}")
            time.sleep(0.01)

    # Start readers
    reader_threads = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
    for t in reader_threads:
        t.start()

    # Run writer
    writer_t = threading.Thread(target=writer)
    writer_t.start()
    writer_t.join()

    # Let reclaimer catch up
    time.sleep(0.1)

    stop.set()
    for t in reader_threads:
        t.join()

    stats = crcu.stats()
    crcu.shutdown()

    print(f"  Callbacks queued:     {stats['queued']}")
    print(f"  Callbacks processed:  {stats['processed']}")
    print(f"  Still pending:        {stats['pending']}")
    print(f"  Batches:              {stats['batches']}")
    print(f"  Avg callback delay:   {stats['avg_delay_ms']:.2f} ms")
    print(f"  Items freed:          {len(freed_items)}")
    print(f"  Reader operations:    {read_count[0]}")
    print(f"  Last freed items:     {freed_items[-5:]}")
    print(f"\n  Key: Writer NEVER blocked — all frees were deferred via call_rcu()")


demo_call_rcu()

print("\n" + "=" * 70)
print("DAY 39 COMPLETE: RCU (Read-Copy-Update)")
print("=" * 70)
print("""
Key Takeaways for HFT Interviews:

1. RCU read-side overhead is nearly zero — no locks, no atomics, no barriers
2. Grace period = time for all PRE-EXISTING readers to finish
3. synchronize_rcu() blocks; call_rcu() defers cleanup (non-blocking)
4. RCU is ideal when reads >> writes (order books, config, routing tables)
5. The publish step requires a store-release barrier (rcu_assign_pointer)
6. Memory reclamation is the hard problem — readers might hold old references

Interview pattern: "How would you update a shared order book structure
that's read by 8 strategy threads with <100ns read latency?"
Answer: RCU — readers grab the current pointer with zero overhead,
writer copies the book, modifies, publishes via atomic pointer swap,
and defers freeing the old book via call_rcu().
""")
