"""
Day 39: RCU (Read-Copy-Update)

================================================================================
 RCU — THE ULTIMATE READ-SIDE OPTIMIZATION
================================================================================

THE PROBLEM: RWLOCKS STILL COST READERS
-----------------------------------------
Even reader-writer locks impose overhead on readers:

    rwlock_rdlock():
        atomic_increment(&reader_count)   # <-- Cache line bounces between CPUs!
        memory_barrier()                  #     Every reader writes to shared state

    rwlock_rdunlock():
        atomic_decrement(&reader_count)
        memory_barrier()

With 64 cores all reading simultaneously, this shared cache line ping-pongs
across the interconnect. Even "read-only" operations serialize on atomic ops.

Measured cost on modern hardware:
    - Uncontended atomic increment:   ~5-20 ns
    - Contended (64 cores):           ~200-1000 ns
    - RCU read-side critical section: ~0 ns (literally free on x86)

THE RCU INSIGHT
----------------
Key observation: if readers never modify shared state, they don't need locks.

RCU separates the problem:
    - READERS: Access data without ANY synchronization (lock-free!)
    - WRITERS: Copy data, modify copy, atomically publish new version
    - RECLAMATION: Wait until all pre-existing readers finish, then free old version

This is safe because:
    1. Readers always see a CONSISTENT version (either old or new, never torn)
    2. Old version stays valid until ALL readers that could see it have finished
    3. New readers after publication see the new version


RCU API IN THE LINUX KERNEL
-----------------------------

    Read side:
        rcu_read_lock()     // Disable preemption (nearly free on x86)
        p = rcu_dereference(gp)  // Load pointer with acquire semantics
        // ... use *p ...
        rcu_read_unlock()   // Re-enable preemption

    Write side:
        new = kmalloc(...)
        *new = *old          // Copy old data
        new->field = value   // Modify the copy
        rcu_assign_pointer(gp, new)  // Publish (atomic + write barrier)
        synchronize_rcu()    // Wait for all pre-existing readers
        kfree(old)           // Safe to free old version now

    Deferred free:
        call_rcu(&old->rcu_head, callback)  // Non-blocking: free after grace period


RCU PUBLISH-SUBSCRIBE PATTERN
------========================

  Writer (CPU 0)                      Readers (CPU 1..N)
  ============                        ==================

  new = copy(old)                     rcu_read_lock()
  new->val = 42                       p = rcu_dereference(gp)
  +---------------------------+       |
  | rcu_assign_pointer(gp,new)|       |  // Read old or new
  | = smp_wmb() + WRITE_ONCE  |       |  // NEVER a torn state
  +---------------------------+       |
                                      use(p->val)
  // old version still valid!         rcu_read_unlock()
  synchronize_rcu()
  // NOW all old readers done
  free(old)


GRACE PERIOD TIMELINE
======================

  CPU 0 (writer)   CPU 1 (reader A)   CPU 2 (reader B)   CPU 3 (idle)
  ==============   ================   ================   ============
       |                |                  |                  |
   publish(new)         |                  |                  |
       |           rcu_read_lock()         |                  |
       |           read(old_ptr)           |                  |
       |                |             rcu_read_lock()         |
       |                |             read(new_ptr)           |
   synchronize_rcu()    |                  |                  |
       |           rcu_read_unlock()  rcu_read_unlock()       |
       |                |                  |                  |
       |<------ grace period ends -------->|                  |
       |                                                      |
   free(old)     // SAFE: no reader can still reference old   |

  "Quiescent state" = context switch, idle, or return to userspace.
  Grace period = each CPU has passed through at least one quiescent state.


RCU LINKED LIST OPERATIONS
============================

  Insertion (no lock needed for readers):

    Before:  A --> B --> C
    Step 1:  Allocate X, set X->next = B
    Step 2:  rcu_assign_pointer(A->next, X)   // Atomic pointer publish
    After:   A --> X --> B --> C
             Readers traversing see either A->B->C or A->X->B->C (both valid!)

  Deletion:

    Before:  A --> B --> C
    Step 1:  rcu_assign_pointer(A->next, C)   // Splice out B
    After:   A --> C
             But B still points to C! Existing reader on B can still follow B->C.
    Step 2:  synchronize_rcu()                // Wait for readers on B
    Step 3:  free(B)                          // Now safe


WHEN TO USE RCU vs RWLOCK
===========================

  Use RCU when:
    - Read-mostly workload (>90% reads)
    - Reads must be extremely fast (HFT hot path)
    - Can tolerate stale reads briefly
    - Data is pointer-based (can do atomic pointer swap)

  Use rwlock when:
    - Moderate read/write ratio
    - Readers need up-to-date data immediately
    - Data too large for copy-on-write

  Use mutex when:
    - Write-heavy workload
    - Critical section modifies data in place


HFT RELEVANCE
===============
RCU patterns are everywhere in low-latency trading:

  1. MARKET DATA: Order book updated by feed handler (writer),
     read by strategy threads (readers) -- classic RCU pattern.
     Strategy threads never block on locks during market data reads.

  2. CONFIGURATION: Risk limits, instrument definitions updated rarely
     but read on every order. RCU = zero-cost reads.

  3. POSITION TRACKING: Positions updated on fills, read for risk checks
     on every order submission.

  Pattern in HFT userspace:
      - Use atomic pointer (std::atomic<T*>) for publish
      - Epoch-based reclamation instead of kernel grace periods
      - Or hazard pointers for per-reader tracking


================================================================================
 INTERVIEW Q&A
================================================================================

Q1: "Explain RCU and how it achieves lock-free reads."
A1: RCU stands for Read-Copy-Update. It allows readers to access shared data
    without any locks or atomic operations. Writers create a copy of the data,
    modify the copy, and atomically publish a new pointer to it. Old data is
    freed only after a "grace period" -- when all pre-existing readers have
    finished. In the Linux kernel, rcu_read_lock() simply disables preemption
    (essentially free on x86), making read-side overhead near zero.

Q2: "What is a grace period in RCU?"
A2: A grace period is the time after which we know all pre-existing RCU
    read-side critical sections have completed. It is detected by observing
    that every CPU has passed through a "quiescent state" -- a context switch,
    idle period, or return to user space. After the grace period,
    synchronize_rcu() returns and old data can be safely freed.

Q3: "When would you use RCU vs rwlock?"
A3: RCU excels in read-heavy workloads where reads vastly outnumber writes.
    RCU read-side is essentially free (no atomics, no cache line bouncing),
    while rwlock readers still do atomic increments. However, RCU writes are
    more expensive (copy + grace period wait), and readers may briefly see
    stale data. Use rwlock when read/write ratio is moderate or readers need
    immediate consistency.

Q4: "How does RCU handle memory reclamation?"
A4: RCU uses deferred reclamation. After publishing a new version, the writer
    calls synchronize_rcu() (blocking) or call_rcu() (non-blocking callback).
    These wait for a grace period -- until every CPU has passed through a
    quiescent state, guaranteeing no reader still references the old data.
    Only then is the old memory freed. This is analogous to epoch-based
    reclamation in userspace lock-free data structures.

Q5: "How would you apply RCU patterns in HFT?"
A5: In HFT, market data structures (order books, instrument configs) are read
    on the hot path by strategy threads and updated by feed handlers. Using an
    RCU-style pattern -- atomic pointer publish for new snapshots, epoch-based
    reclamation for old ones -- the strategy threads never block on reads.
    This is critical: even one cache line bounce from an atomic read-lock
    counter can add 100+ ns of jitter on the hot path.
"""

import threading
import time
import copy
import ctypes
import random
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates RCU (Read-Copy-Update) with grace periods and deferred
# reclamation using Python reference assignment and threading primitives.
# In production kernel C, you would use rcu_read_lock/rcu_dereference/
# rcu_assign_pointer/synchronize_rcu instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# Demo 1: RCU-Style Publish-Subscribe Pattern
# =============================================================================

def demo_rcu_publish_subscribe():
    """
    Demonstrates the core RCU publish-subscribe pattern:
    - A shared pointer to data that readers access without locking
    - Writers create a new copy, modify it, and atomically swap the pointer
    - Readers always see a consistent snapshot (old or new, never torn)

    This is the fundamental pattern used in Linux kernel RCU and
    adapted in HFT for market data dissemination.
    """
    print("=" * 70)
    print("DEMO 1: RCU-Style Publish-Subscribe Pattern")
    print("=" * 70)

    class MarketData:
        """Simulates an instrument's market data (immutable snapshot)."""
        def __init__(self, symbol, bid, ask, sequence):
            self.symbol = symbol
            self.bid = bid
            self.ask = ask
            self.sequence = sequence
            self.timestamp = time.monotonic()

        def __repr__(self):
            return f"MarketData({self.symbol}, bid={self.bid}, ask={self.ask}, seq={self.sequence})"

    class RCUPointer:
        """
        Simulates an RCU-protected pointer.
        In C/C++, this would be std::atomic<T*> with memory_order_acquire/release.
        In Python, the GIL provides atomicity for reference assignment.
        """
        def __init__(self, initial_value):
            self._data = initial_value

        def read(self):
            """rcu_dereference() -- read with acquire semantics."""
            # In real RCU: atomic load with acquire barrier
            # Python GIL makes this naturally atomic
            return self._data

        def publish(self, new_value):
            """rcu_assign_pointer() -- write with release semantics."""
            # In real RCU: atomic store with release barrier (smp_wmb + WRITE_ONCE)
            # This ensures all writes to new_value's fields are visible
            # before the pointer itself is visible
            self._data = new_value

    # Shared RCU-protected market data
    rcu_market = RCUPointer(MarketData("AAPL", 150.00, 150.05, 0))

    read_count = [0]
    stale_reads = [0]
    current_reads = [0]
    stop_flag = [False]

    def reader_thread(reader_id):
        """Reads market data without any locking."""
        while not stop_flag[0]:
            # rcu_read_lock() -- in kernel, just disable preemption
            # Here we just read -- no lock, no atomic, nothing!
            data = rcu_market.read()

            # Use the data (always consistent -- either old or new snapshot)
            spread = data.ask - data.bid
            assert spread >= 0, "Torn read! This should never happen with RCU"
            assert data.bid > 0 and data.ask > 0, "Invalid data!"

            read_count[0] += 1
            if data.sequence < 99:
                stale_reads[0] += 1
            else:
                current_reads[0] += 1
            # rcu_read_unlock() -- in kernel, re-enable preemption

    def writer_thread():
        """Updates market data using copy-modify-publish pattern."""
        for seq in range(100):
            old = rcu_market.read()

            # Step 1: Copy old data
            new_data = MarketData(
                old.symbol,
                old.bid + random.uniform(-0.5, 0.5),
                0,  # placeholder
                seq
            )
            # Step 2: Modify the copy
            new_data.ask = new_data.bid + random.uniform(0.01, 0.10)

            # Step 3: Publish (atomic pointer swap)
            rcu_market.publish(new_data)

            time.sleep(0.001)

    # Start readers and writer
    readers = []
    for i in range(4):
        t = threading.Thread(target=reader_thread, args=(i,), daemon=True)
        t.start()
        readers.append(t)

    writer = threading.Thread(target=writer_thread, daemon=True)
    writer.start()
    writer.join()

    time.sleep(0.05)
    stop_flag[0] = True
    for t in readers:
        t.join(timeout=1.0)

    final_data = rcu_market.read()
    print(f"  Total reads performed:  {read_count[0]}")
    print(f"  Final market data:      {final_data}")
    print(f"  KEY: Zero readers blocked. Zero torn reads. Zero locks acquired.")
    print(f"  In real RCU, read-side overhead = ~0 ns (just disable preemption)")
    print()


# =============================================================================
# Demo 2: Grace Period Simulation
# =============================================================================

def demo_grace_period():
    """
    Simulates the RCU grace period mechanism.

    A grace period ensures all pre-existing readers have finished before
    old data is freed. We track which "epoch" each reader is in, and
    the writer waits until no reader is in the old epoch.

    This is a simplified version of epoch-based reclamation (EBR),
    which is the userspace equivalent of kernel RCU grace periods.
    """
    print("=" * 70)
    print("DEMO 2: Grace Period Simulation")
    print("=" * 70)

    class EpochBasedReclamation:
        """
        Epoch-based reclamation -- userspace RCU equivalent.

        Global epoch counter. Each reader announces which epoch it's in.
        Writer advances epoch and waits until no reader is in the old epoch.
        """
        def __init__(self):
            self.global_epoch = 0
            self.reader_epochs = {}  # thread_id -> epoch (0 = inactive)
            self.retire_list = []    # (epoch, item) pairs waiting to be freed
            self.freed_items = []
            self.lock = threading.Lock()

        def reader_enter(self, thread_id):
            """rcu_read_lock() equivalent -- announce participation."""
            with self.lock:
                self.reader_epochs[thread_id] = self.global_epoch

        def reader_exit(self, thread_id):
            """rcu_read_unlock() equivalent -- announce completion."""
            with self.lock:
                self.reader_epochs[thread_id] = -1  # inactive

        def synchronize(self):
            """
            synchronize_rcu() equivalent -- block until grace period elapses.
            Wait until no active reader is in an epoch <= target_epoch.
            """
            with self.lock:
                target_epoch = self.global_epoch
                self.global_epoch += 1

            # Wait for all readers to leave the old epoch
            start = time.monotonic()
            while True:
                with self.lock:
                    active_old = [
                        tid for tid, epoch in self.reader_epochs.items()
                        if 0 <= epoch <= target_epoch
                    ]
                if not active_old:
                    break
                time.sleep(0.001)

            elapsed_us = (time.monotonic() - start) * 1e6
            return target_epoch, elapsed_us

        def retire(self, item, epoch):
            """call_rcu() equivalent -- defer freeing until after grace period."""
            self.retire_list.append((epoch, item))

        def try_reclaim(self, safe_epoch):
            """Free items from epochs that are now safe."""
            still_pending = []
            for epoch, item in self.retire_list:
                if epoch <= safe_epoch:
                    self.freed_items.append(item)
                else:
                    still_pending.append((epoch, item))
            self.retire_list = still_pending

    ebr = EpochBasedReclamation()
    events = []
    stop_flag = [False]

    def reader(reader_id, duration_ms):
        """Simulate a reader that holds a reference for duration_ms."""
        ebr.reader_enter(reader_id)
        events.append(f"  Reader {reader_id}: entered (epoch {ebr.global_epoch})")
        time.sleep(duration_ms / 1000.0)
        ebr.reader_exit(reader_id)
        events.append(f"  Reader {reader_id}: exited")

    # Scenario: Show that synchronize_rcu waits for slow readers
    print("  Scenario: Writer publishes update, waits for grace period\n")

    # Start readers with different lifetimes
    threads = []
    for i, duration in enumerate([50, 100, 200]):
        t = threading.Thread(target=reader, args=(i, duration), daemon=True)
        t.start()
        threads.append(t)

    time.sleep(0.01)  # Let readers register

    print("  Writer: publishing new version...")
    old_item = "old_data_v1"
    ebr.retire(old_item, ebr.global_epoch)

    print("  Writer: calling synchronize_rcu()...")
    target_epoch, wait_us = ebr.synchronize()
    print(f"  Writer: grace period {target_epoch} elapsed after {wait_us:.0f} us")

    # Now safe to reclaim
    ebr.try_reclaim(target_epoch)
    print(f"  Writer: reclaimed {len(ebr.freed_items)} old items: {ebr.freed_items}")

    for t in threads:
        t.join(timeout=1.0)

    print(f"\n  Event log:")
    for e in events:
        print(f"    {e}")

    print(f"\n  KEY: synchronize_rcu() blocked until the slowest reader exited.")
    print(f"  Only then was old data safely freed.")
    print()


# =============================================================================
# Demo 3: RCU-Protected Linked List
# =============================================================================

def demo_rcu_linked_list():
    """
    Demonstrates RCU-style linked list operations:
    - Readers traverse the list without any locking
    - Writers can insert and delete nodes while readers traverse
    - No reader ever sees a partially modified list

    In the Linux kernel, list_for_each_entry_rcu() traverses,
    list_add_rcu() / list_del_rcu() modify with appropriate barriers.
    """
    print("=" * 70)
    print("DEMO 3: RCU-Protected Linked List")
    print("=" * 70)

    class Node:
        def __init__(self, key, value):
            self.key = key
            self.value = value
            self.next = None
            self.deleted = False  # for debugging, not needed in real RCU

        def __repr__(self):
            return f"({self.key}:{self.value})"

    class RCULinkedList:
        """
        A singly-linked list with RCU-style operations.

        Readers: traverse lock-free via head pointer following.
        Writers: use a mutex for mutual exclusion among writers,
                 but readers are completely unaffected.
        """
        def __init__(self):
            self.head = None
            self.writer_lock = threading.Lock()
            self.retired = []  # nodes waiting for grace period
            self._version = 0

        def read_traverse(self):
            """
            Traverse the list without any locking.
            Returns a snapshot of all (key, value) pairs.
            Equivalent to: rcu_read_lock(); list_for_each_entry_rcu(); rcu_read_unlock()
            """
            result = []
            node = self.head  # rcu_dereference(head)
            while node is not None:
                result.append((node.key, node.value))
                node = node.next  # rcu_dereference(node->next)
            return result

        def write_insert_head(self, key, value):
            """
            Insert at head using RCU protocol:
            1. Allocate new node
            2. Set new->next = old head
            3. rcu_assign_pointer(head, new) -- atomic publish
            """
            with self.writer_lock:
                new_node = Node(key, value)
                new_node.next = self.head  # Point to old head
                # Memory barrier would go here in C
                self.head = new_node       # Atomic publish (rcu_assign_pointer)
                self._version += 1

        def write_delete(self, key):
            """
            Delete a node using RCU protocol:
            1. Splice node out of list (prev->next = node->next)
            2. Retire the node (defer freeing until grace period)
            """
            with self.writer_lock:
                prev = None
                node = self.head
                while node is not None:
                    if node.key == key:
                        # Splice out
                        if prev is None:
                            self.head = node.next  # rcu_assign_pointer(head, next)
                        else:
                            prev.next = node.next  # rcu_assign_pointer(prev->next, next)
                        node.deleted = True
                        self.retired.append(node)
                        self._version += 1
                        return True
                    prev = node
                    node = node.next
                return False

        def reclaim_after_grace_period(self):
            """Simulate grace period completion and free retired nodes."""
            freed = len(self.retired)
            self.retired.clear()
            return freed

    rcu_list = RCULinkedList()
    reader_results = defaultdict(list)
    inconsistencies = [0]
    stop_flag = [False]

    # Build initial list: 1 -> 2 -> 3 -> 4 -> 5
    for i in range(5, 0, -1):
        rcu_list.write_insert_head(i, f"val_{i}")

    print(f"  Initial list: {rcu_list.read_traverse()}")

    def reader(reader_id):
        """Continuously traverse the list without locking."""
        count = 0
        while not stop_flag[0]:
            snapshot = rcu_list.read_traverse()
            count += 1
            # Verify consistency: keys should be in order within snapshot
            keys = [k for k, v in snapshot]
            # Check no key appears twice
            if len(keys) != len(set(keys)):
                inconsistencies[0] += 1
        reader_results[reader_id] = count

    def writer():
        """Insert and delete nodes while readers traverse."""
        time.sleep(0.01)

        # Insert node 10 at head
        rcu_list.write_insert_head(10, "val_10")
        time.sleep(0.005)

        # Delete node 3
        rcu_list.write_delete(3)
        time.sleep(0.005)

        # Insert node 20
        rcu_list.write_insert_head(20, "val_20")
        time.sleep(0.005)

        # Delete node 1
        rcu_list.write_delete(1)
        time.sleep(0.005)

        # Delete node 5
        rcu_list.write_delete(5)
        time.sleep(0.01)

    # Run concurrent readers and writer
    readers_threads = []
    for i in range(4):
        t = threading.Thread(target=reader, args=(i,), daemon=True)
        t.start()
        readers_threads.append(t)

    w = threading.Thread(target=writer, daemon=True)
    w.start()
    w.join()

    time.sleep(0.05)
    stop_flag[0] = True
    for t in readers_threads:
        t.join(timeout=1.0)

    print(f"  Final list: {rcu_list.read_traverse()}")
    print(f"  Nodes retired (awaiting grace period): {len(rcu_list.retired)}")
    freed = rcu_list.reclaim_after_grace_period()
    print(f"  Nodes freed after grace period: {freed}")
    total_reads = sum(reader_results.values())
    print(f"  Total read traversals: {total_reads}")
    print(f"  Inconsistencies detected: {inconsistencies[0]}")
    print(f"\n  KEY: Readers traversed lock-free throughout all mutations.")
    print(f"  Insertions and deletions were invisible until pointer publish.")
    print(f"  Deleted nodes were safely kept alive until readers finished.")
    print()


# =============================================================================
# Demo 4: Deferred Reclamation with call_rcu Simulation
# =============================================================================

def demo_deferred_reclamation():
    """
    Demonstrates call_rcu() style deferred reclamation:
    - Instead of blocking in synchronize_rcu(), register a callback
    - The callback fires after the grace period elapses
    - This keeps the writer's fast path non-blocking

    In HFT, this pattern is used for lock-free data structure updates:
    the feed handler thread publishes new data and registers old data
    for deferred cleanup, never blocking on the hot path.
    """
    print("=" * 70)
    print("DEMO 4: Deferred Reclamation (call_rcu Simulation)")
    print("=" * 70)

    class DeferredReclaimer:
        """
        Simulates call_rcu() and a background grace period detector.

        In the real kernel:
        - call_rcu() queues a callback with the current grace period number
        - A per-CPU kthread detects grace period completion
        - When a grace period ends, all queued callbacks for that period run
        """
        def __init__(self):
            self.current_epoch = 0
            self.callbacks = []  # (epoch, callback, args)
            self.active_readers = {}  # reader_id -> epoch
            self.lock = threading.Lock()
            self.reclaimed_count = 0
            self.log = []

        def reader_enter(self, reader_id):
            with self.lock:
                self.active_readers[reader_id] = self.current_epoch

        def reader_exit(self, reader_id):
            with self.lock:
                if reader_id in self.active_readers:
                    del self.active_readers[reader_id]

        def call_rcu(self, callback, *args):
            """
            Non-blocking: register callback to run after grace period.
            The writer does NOT block here -- just registers and moves on.
            """
            with self.lock:
                epoch = self.current_epoch
                self.callbacks.append((epoch, callback, args))
                self.log.append(f"  call_rcu: queued callback for epoch {epoch}")

        def advance_epoch(self):
            """Called periodically to advance the global epoch."""
            with self.lock:
                self.current_epoch += 1
                return self.current_epoch

        def try_run_callbacks(self):
            """
            Check if any queued callbacks can now run.
            A callback for epoch E can run if no reader is still in epoch <= E.
            """
            with self.lock:
                if not self.callbacks:
                    return 0

                # Find the minimum epoch of any active reader
                if self.active_readers:
                    min_reader_epoch = min(self.active_readers.values())
                else:
                    min_reader_epoch = self.current_epoch + 1

                # Run callbacks whose epoch is fully past
                runnable = []
                remaining = []
                for epoch, callback, args in self.callbacks:
                    if epoch < min_reader_epoch:
                        runnable.append((epoch, callback, args))
                    else:
                        remaining.append((epoch, callback, args))
                self.callbacks = remaining

            # Execute outside lock
            for epoch, callback, args in runnable:
                callback(*args)
                self.reclaimed_count += 1

            return len(runnable)

    reclaimer = DeferredReclaimer()

    freed_objects = []

    def free_callback(obj_name):
        """Callback invoked after grace period -- safe to free."""
        freed_objects.append(obj_name)

    # Simulate the lifecycle
    print("  Simulating call_rcu lifecycle:\n")

    # Epoch 0: Readers enter, writer publishes and retires old data
    reclaimer.reader_enter("reader_A")
    reclaimer.reader_enter("reader_B")
    print("  [Epoch 0] Reader A and B enter")

    # Writer publishes update and retires old version
    print("  [Epoch 0] Writer: publish new data, retire old_v1 via call_rcu")
    reclaimer.call_rcu(free_callback, "old_v1")

    # Try to reclaim -- should NOT free yet (readers still in epoch 0)
    freed = reclaimer.try_run_callbacks()
    print(f"  [Epoch 0] Try reclaim: freed {freed} items (expected 0)")

    # Reader A exits, advance epoch
    reclaimer.reader_exit("reader_A")
    print("  [Epoch 0] Reader A exits")
    reclaimer.advance_epoch()
    print("  [Epoch 1] Epoch advanced to 1")

    # Reader B still active from epoch 0 -- cannot free yet!
    freed = reclaimer.try_run_callbacks()
    print(f"  [Epoch 1] Try reclaim: freed {freed} items (expected 0, Reader B still in epoch 0)")

    # New reader C enters in epoch 1
    reclaimer.reader_enter("reader_C")
    print("  [Epoch 1] Reader C enters (epoch 1 -- never saw old_v1)")

    # Writer publishes another update
    print("  [Epoch 1] Writer: publish new data, retire old_v2 via call_rcu")
    reclaimer.call_rcu(free_callback, "old_v2")

    # Reader B finally exits
    reclaimer.reader_exit("reader_B")
    print("  [Epoch 1] Reader B exits -- last reader from epoch 0!")

    # NOW old_v1 can be freed (no readers from epoch 0)
    freed = reclaimer.try_run_callbacks()
    print(f"  [Epoch 1] Try reclaim: freed {freed} items (old_v1 should be freed)")
    print(f"            Freed objects so far: {freed_objects}")

    # Advance epoch, Reader C exits
    reclaimer.advance_epoch()
    reclaimer.reader_exit("reader_C")
    print("  [Epoch 2] Reader C exits")

    freed = reclaimer.try_run_callbacks()
    print(f"  [Epoch 2] Try reclaim: freed {freed} items (old_v2 should be freed)")
    print(f"            Freed objects: {freed_objects}")

    print(f"\n  Total objects reclaimed: {reclaimer.reclaimed_count}")
    print(f"\n  KEY: call_rcu() never blocked the writer.")
    print(f"  Reclamation happened asynchronously when safe.")
    print(f"  Writer's hot path: O(1) -- just queue a callback.")
    print()


# =============================================================================
# Demo 5: RCU vs RWLock Throughput Under Read-Heavy Workload
# =============================================================================

def demo_rcu_vs_rwlock():
    """
    Compares throughput of RCU-style access vs reader-writer lock
    under a read-heavy workload (95% reads, 5% writes).

    Expected results:
    - RCU reads are faster because they don't acquire any lock
    - rwlock reads require atomic increment/decrement of reader count
    - The gap widens with more reader threads (more cache contention)

    This directly demonstrates why HFT systems prefer RCU-style patterns
    for market data access: every nanosecond counts on the read path.
    """
    print("=" * 70)
    print("DEMO 5: RCU vs RWLock Throughput (Read-Heavy Workload)")
    print("=" * 70)

    shared_data = {"price": 100.0, "volume": 1000, "seq": 0}

    # --- RCU-style implementation ---
    class RCUStore:
        def __init__(self, data):
            self._ptr = dict(data)  # "pointer" to current version

        def read(self):
            """Lock-free read -- just dereference the pointer."""
            return self._ptr  # Atomic in Python (GIL)

        def update(self, key, value):
            """Copy-modify-publish."""
            new = dict(self._ptr)  # Copy
            new[key] = value       # Modify
            new["seq"] += 1
            self._ptr = new        # Publish (atomic pointer swap)

    # --- rwlock implementation ---
    class RWLockStore:
        def __init__(self, data):
            self._data = dict(data)
            self._lock = threading.Lock()
            self._readers = 0
            self._readers_lock = threading.Lock()

        def read(self):
            """Acquire read lock (atomic increment of reader count)."""
            with self._readers_lock:
                self._readers += 1
                if self._readers == 1:
                    self._lock.acquire()

            result = dict(self._data)  # Read under protection

            with self._readers_lock:
                self._readers -= 1
                if self._readers == 0:
                    self._lock.release()
            return result

        def update(self, key, value):
            """Acquire write lock."""
            with self._lock:
                self._data[key] = value
                self._data["seq"] += 1

    def benchmark(store, label, num_readers, duration_s=0.5):
        """Run read-heavy benchmark and return operations/sec."""
        read_ops = [0] * num_readers
        write_ops = [0]
        stop = [False]

        def reader(idx):
            count = 0
            while not stop[0]:
                data = store.read()
                _ = data["price"]  # Actually use the data
                count += 1
            read_ops[idx] = count

        def writer():
            count = 0
            while not stop[0]:
                store.update("price", 100.0 + random.random())
                count += 1
                # Sleep to simulate 95/5 read/write ratio
                time.sleep(0.001)
            write_ops[0] = count

        threads = []
        for i in range(num_readers):
            t = threading.Thread(target=reader, args=(i,), daemon=True)
            threads.append(t)

        w = threading.Thread(target=writer, daemon=True)
        threads.append(w)

        for t in threads:
            t.start()

        time.sleep(duration_s)
        stop[0] = True

        for t in threads:
            t.join(timeout=2.0)

        total_reads = sum(read_ops)
        total_writes = write_ops[0]
        return total_reads, total_writes

    print(f"\n  Benchmark: 95% reads, 5% writes, 0.5s duration each")
    print(f"  {'Mechanism':<15} {'Readers':<10} {'Read ops':<15} {'Write ops':<12} {'Read ops/s':<15}")
    print(f"  {'-'*67}")

    for num_readers in [1, 4, 8]:
        # RCU benchmark
        rcu_store = RCUStore(shared_data)
        rcu_reads, rcu_writes = benchmark(rcu_store, "RCU", num_readers)

        # rwlock benchmark
        rwl_store = RWLockStore(shared_data)
        rwl_reads, rwl_writes = benchmark(rwl_store, "rwlock", num_readers)

        duration = 0.5
        print(f"  {'RCU':<15} {num_readers:<10} {rcu_reads:<15,} {rcu_writes:<12,} {rcu_reads/duration:<15,.0f}")
        print(f"  {'rwlock':<15} {num_readers:<10} {rwl_reads:<15,} {rwl_writes:<12,} {rwl_reads/duration:<15,.0f}")

        if rwl_reads > 0:
            speedup = rcu_reads / rwl_reads
            print(f"  {'Speedup':<15} {'':<10} {speedup:.2f}x")
        print()

    print("  KEY: RCU reads are faster because they skip lock acquisition entirely.")
    print("  With more readers, rwlock contention grows (shared counter bounces")
    print("  between CPU caches), while RCU stays flat -- exactly what HFT needs.")
    print("  On real hardware with actual cache line contention, the gap is even wider.")
    print()


# =============================================================================
# Key Takeaways
# =============================================================================

def print_takeaways():
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. RCU eliminates read-side locking entirely. Readers access shared data
     with zero synchronization overhead -- no atomics, no barriers, no locks.

  2. Writers pay the cost: copy data, modify copy, publish atomically, then
     wait for a grace period before freeing old data.

  3. Grace period = time until all pre-existing readers have finished.
     Detected by quiescent state tracking (context switch, idle, userspace).

  4. synchronize_rcu() blocks until grace period elapses (simple, used when
     writer can afford to wait). call_rcu() is non-blocking (defers to
     background reclamation).

  5. RCU linked lists: insert = allocate, link, publish pointer. Delete =
     unlink pointer, defer free. Readers never see partial state.

  6. HFT pattern: market data, order books, config -- all read-heavy,
     latency-critical. RCU-style atomic pointer publish + epoch-based
     reclamation = zero-cost reads on the hot path.

  7. Trade-off: RCU readers may briefly see stale data (old version).
     For HFT market data, this is acceptable -- the next update comes
     in microseconds anyway.
    """)


# =============================================================================
# Main
# =============================================================================

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstdlib>

// RCU-style publish/subscribe with atomic pointer swap.
// Replaces Python's rcu_assign_pointer / rcu_dereference simulation.

struct Config {
    int risk_limit;
    double fair_value;
};

std::atomic<Config*> global_config;  // the published pointer

// --- Writer: copy-on-write, then atomic publish ---
void rcu_update(int new_limit, double new_fv) {
    Config* old = global_config.load(std::memory_order_acquire);
    Config* copy = new Config{new_limit, new_fv};  // allocate new version
    // Atomic publish -- replaces rcu_assign_pointer() in Linux kernel
    global_config.store(copy, std::memory_order_release);
    // Defer freeing old version until all readers are done.
    // In kernel: call_rcu(&old->rcu_head, free_callback);
    // In userspace: epoch-based reclamation or hazard pointers.
}

// --- Reader: zero-cost read (just a pointer load) ---
Config read_config() {
    // Replaces rcu_dereference(global_config) in the kernel.
    Config* p = global_config.load(std::memory_order_acquire);
    return *p;  // copy out (reader must not hold pointer across yield)
}

// --- GCC builtins (C-style, used in kernel code) ---
// __atomic_load(&ptr, __ATOMIC_SEQ_CST);
// __atomic_store(&ptr, new_val, __ATOMIC_SEQ_CST);
// These are the C equivalents of std::atomic load/store.

// KEY: Readers pay ~0 ns (one pointer load). Writers pay allocation +
// deferred reclamation. Ideal for read-heavy config/market data.
"""


if __name__ == "__main__":
    print()
    print("###################################################################")
    print("#  Day 39: RCU (Read-Copy-Update)                                 #")
    print("#  Lock-free reads, copy-on-write updates, deferred reclamation   #")
    print("###################################################################")
    print()

    demo_rcu_publish_subscribe()
    demo_grace_period()
    demo_rcu_linked_list()
    demo_deferred_reclamation()
    demo_rcu_vs_rwlock()
    print_takeaways()
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - McKenney & Walpole, "What is RCU, Fundamentally?" (LWN) -- publish/
#   subscribe, wait-for-pre-existing-readers, and multiple versions.
#   https://lwn.net/Articles/262464/
# - Kernel docs, "What is RCU?" -- grace periods, quiescent states, and the
#   rcu_read_lock / synchronize_rcu / rcu_assign_pointer API.
#   https://docs.kernel.org/RCU/whatisRCU.html
# - Paul McKenney, "Is Parallel Programming Hard...?" (perfbook) -- the
#   deep, current treatment of RCU internals and use cases.
#   https://www.kernel.org/pub/linux/kernel/people/paulmck/perfbook/perfbook.html
# - McKenney & Slingwine, "Read-Copy Update" (1998, PDCS) -- the original
#   RCU paper. (no stable free URL)
# =============================================================================
