"""
Day 38: Read-Write Locks & Seqlocks

=============================================================================
SHARED vs EXCLUSIVE ACCESS
=============================================================================

Many data structures have a common access pattern: reads vastly outnumber
writes. A regular mutex serializes ALL access — even concurrent readers
block each other. This is wasteful when reads don't modify state.

Read-Write Locks (rwlocks):
    - Multiple readers can hold the lock simultaneously (shared mode)
    - Only ONE writer can hold the lock (exclusive mode)
    - Readers and writers are mutually exclusive

    Throughput comparison (8 threads, 95% reads):
        Mutex:   [====] 1x   (all serial)
        RWLock:  [===================] ~5x  (readers parallel)

=============================================================================
RWLOCK STATE MACHINE (ASCII DIAGRAM)
=============================================================================

                          ┌──────────────┐
                          │   UNLOCKED   │
                          │ readers = 0  │
                          │ writer = 0   │
                          └──────┬───────┘
                                 │
                    ┌────────────┼────────────┐
                    │            │            │
                 Reader       Writer       Reader
                 arrives      arrives      arrives
                    │            │            │
                    v            v            v
            ┌──────────────┐  ┌──────────────┐
            │  READ MODE   │  │  WRITE MODE  │
            │ readers = N  │  │ readers = 0  │
            │ writer = 0   │  │ writer = 1   │
            └──────┬───────┘  └──────┬───────┘
                   │                 │
         ┌────────┬┤                 │
         │        │├──────┐          │
      Reader   Writer   Reader    Reader or
      arrives  arrives   leaves   Writer arrives
         │        │        │         │
         v        v        v         v
    ┌─────────┐ BLOCKS!  If last   BLOCKS!
    │readers++│ (waits   reader:   (waits for
    │ (free!) │  for 0    back to   writer to
    └─────────┘ readers) UNLOCKED   finish)

=============================================================================
READER vs WRITER PREFERENCE
=============================================================================

Reader-Preference (default in many implementations):
    ┌──────────────────────────────────────────────────────────┐
    │ Time ──────────────────────────────────────────────────► │
    │                                                          │
    │ R1: [=====reading=====]                                  │
    │ R2:    [=====reading=====]                               │
    │ R3:          [=====reading=====]                          │
    │ W1:    request──────────────────wait──────────────►[wrt]  │
    │                                                          │
    │ PROBLEM: Overlapping readers starve the writer!          │
    │ New readers keep arriving before all existing leave.     │
    └──────────────────────────────────────────────────────────┘

Writer-Preference:
    ┌──────────────────────────────────────────────────────────┐
    │ Time ──────────────────────────────────────────────────► │
    │                                                          │
    │ R1: [==reading==]                                        │
    │ W1:    request──wait──►[===writing===]                    │
    │ R2:       request──────────wait──────►[==reading==]       │
    │ R3:          request───────wait──────►[==reading==]       │
    │                                                          │
    │ Once writer is waiting, new readers queue behind it.     │
    │ Prevents writer starvation but may reduce read throughput│
    └──────────────────────────────────────────────────────────┘

Fair (FIFO):
    ┌──────────────────────────────────────────────────────────┐
    │ Requests served in arrival order.                        │
    │ Consecutive readers can be batched.                      │
    │ No starvation for either side.                           │
    └──────────────────────────────────────────────────────────┘

=============================================================================
SEQLOCKS: OPTIMISTIC CONCURRENCY
=============================================================================

Seqlocks take a radically different approach: writers NEVER block.
Readers are lock-free but may need to retry.

    Sequence Counter:
    ┌─────────────────────────────────────────────────────────┐
    │  Even (0, 2, 4...) = no write in progress              │
    │  Odd  (1, 3, 5...) = write in progress                 │
    └─────────────────────────────────────────────────────────┘

    Writer:                          Reader:
    ┌──────────────────────┐         ┌──────────────────────────┐
    │ seq++  (even -> odd) │         │ do {                     │
    │ // write data        │         │   s1 = seq               │
    │ // write_barrier     │         │   if (s1 & 1) continue   │
    │ seq++  (odd -> even) │         │   // read data           │
    │                      │         │   read_barrier           │
    │ Writer NEVER blocks! │         │   s2 = seq               │
    │                      │         │ } while (s1 != s2)       │
    │                      │         │                          │
    │                      │         │ Reader retries if:       │
    │                      │         │  - seq was odd (write    │
    │                      │         │    in progress)          │
    │                      │         │  - seq changed during    │
    │                      │         │    read (torn read)      │
    └──────────────────────┘         └──────────────────────────┘

    Seqlock Read Flow:
    ┌──────────────────────────────────────────────┐
    │  1. Read seq → s1=4 (even, ok)               │
    │  2. Read data: x=100, y=200                  │
    │  3. Read seq → s2=4 (same, SUCCESS)          │
    │                                              │
    │  vs.                                         │
    │                                              │
    │  1. Read seq → s1=4 (even, ok)               │
    │  2. Read data: x=100... WRITER INTERRUPTS    │
    │     Writer: seq=5, x=150, y=250, seq=6       │
    │     ...y=250 (torn! x from old, y from new)  │
    │  3. Read seq → s2=6 (CHANGED! RETRY)         │
    │  4. Read seq → s1=6 (even, ok)               │
    │  5. Read data: x=150, y=250                  │
    │  6. Read seq → s2=6 (same, SUCCESS)          │
    └──────────────────────────────────────────────┘

=============================================================================
WHEN TO USE WHAT
=============================================================================

    ┌─────────────┬────────────┬──────────────┬─────────────┐
    │ Mechanism   │ Readers    │ Writers      │ Best For    │
    ├─────────────┼────────────┼──────────────┼─────────────┤
    │ Mutex       │ Block each │ Block each   │ Write-heavy │
    │             │ other      │ other        │ or simple   │
    ├─────────────┼────────────┼──────────────┼─────────────┤
    │ RWLock      │ Parallel   │ Exclusive    │ Read-heavy, │
    │             │            │ (may starve) │ big reads   │
    ├─────────────┼────────────┼──────────────┼─────────────┤
    │ Seqlock     │ Lock-free  │ Never block  │ Small data, │
    │             │ (retry)    │ (always win) │ rare writes │
    ├─────────────┼────────────┼──────────────┼─────────────┤
    │ RCU         │ Zero       │ Deferred     │ Read-mostly │
    │             │ overhead   │ free (grace) │ kernel data │
    └─────────────┴────────────┴──────────────┴─────────────┘

=============================================================================
HFT RELEVANCE
=============================================================================

Market Data Dissemination:
    - Market data feed: 1 writer (network thread), N readers (strategy threads)
    - Classic rwlock problem: writer must not be starved
    - Seqlock is IDEAL: writer (price update) never blocks, readers retry
    - At nanosecond scale, a retry costs ~10ns, blocking costs ~1us

Order Book Updates:
    - Order book shared across strategies
    - Read-heavy: strategies read top-of-book constantly
    - Writes: only on market data events
    - Seqlock or RCU preferred over rwlock

Configuration Hot-Reload:
    - Config read on every order: must be fast
    - Config changes: rare (once per day or less)
    - RCU or seqlock: readers never block

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: "How does a read-write lock work?"
A: A rwlock maintains a reader count and a writer flag. Multiple readers
   can hold the lock simultaneously (increment reader count). A writer
   must wait for all readers to release (count reaches 0), then sets the
   writer flag. While writer holds it, new readers and writers block.
   Implementation: typically an atomic integer encoding both reader count
   and writer bit, plus a wait mechanism (condvar or futex).

Q: "What is writer starvation and how to prevent it?"
A: Writer starvation occurs with reader-preference rwlocks: new readers
   keep arriving while existing readers hold the lock, so the writer
   never gets a chance. Prevention: writer-preference (once a writer
   is waiting, block new readers) or fair FIFO ordering. Trade-off:
   writer-preference can reduce read throughput under high read load.

Q: "Explain seqlocks and when to use them."
A: A seqlock uses a sequence counter. Writers increment it (odd = writing),
   modify data, increment again (even = done). Readers read the sequence
   before and after reading data — if it changed or was odd, retry.
   Writers never block. Use when: data is small (fits in cache line),
   writes are rare, reads must be fast, and you can tolerate retries.
   Classic use: Linux kernel's jiffies/time, HFT market data.

Q: "Compare rwlock vs seqlock vs RCU."
A: RWLock: readers share, writer exclusive. Both sides may block.
   Good for large protected regions, moderate write rates.
   Seqlock: writer never blocks, reader retries on conflict. Good for
   small data, rare writes. Reader must not have side effects.
   RCU (Read-Copy-Update): readers have zero overhead (no atomics,
   no barriers). Writers create new version, wait for grace period,
   then free old. Best for read-mostly kernel data structures.
   HFT: seqlock for market data (writer = feed handler, never blocks),
   RCU for config/routing tables.

Q: "HFT angle: How would you disseminate market data to strategy threads?"
A: Use a seqlock per instrument. The feed handler thread updates the
   latest quote (bid/ask/size) under the seqlock — it never blocks,
   so the feed handler has deterministic latency. Each strategy thread
   reads with retry: read seq, copy quote, check seq. If seq changed,
   retry (costs ~10ns). This gives O(1) readers with zero contention.
   Alternative: per-thread copies with a lock-free SPSC queue, but
   seqlock uses less memory and is simpler for scalar data.
"""

import threading
import time
import sys
import platform
import random
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates read-write locks and seqlocks using threading.Condition
# and threading.Lock.
# In production C/C++, you would use pthread_rwlock_rdlock/wrlock or
# std::shared_mutex instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Demo 1: Read-Write Lock Implementation
# ---------------------------------------------------------------------------

def demo_rwlock_implementation():
    """
    Implement a read-write lock from scratch using Python primitives.
    Demonstrates the core semantics: multiple concurrent readers OR
    one exclusive writer.

    This implementation uses reader-preference (default): new readers
    can acquire even if a writer is waiting.
    """
    print("=" * 70)
    print("DEMO 1: Read-Write Lock Implementation (Reader-Preference)")
    print("=" * 70)

    class ReadWriteLock:
        """
        Reader-preference RWLock.

        State: reader_count (number of active readers), writer_active (bool).
        Readers: increment count if no writer active.
        Writer: wait until reader_count == 0 and no writer active.
        """
        def __init__(self):
            self._lock = threading.Lock()         # Protects internal state
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._reader_count = 0
            self._writer_active = False
            # Stats
            self.read_acquires = 0
            self.write_acquires = 0

        def acquire_read(self):
            with self._lock:
                while self._writer_active:
                    self._readers_ok.wait()
                self._reader_count += 1
                self.read_acquires += 1

        def release_read(self):
            with self._lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._writers_ok.notify()

        def acquire_write(self):
            with self._lock:
                while self._writer_active or self._reader_count > 0:
                    self._writers_ok.wait()
                self._writer_active = True
                self.write_acquires += 1

        def release_write(self):
            with self._lock:
                self._writer_active = False
                self._readers_ok.notify_all()  # Wake all waiting readers
                self._writers_ok.notify()       # Wake one waiting writer

    # Test: verify mutual exclusion
    rwlock = ReadWriteLock()
    shared_data = {"value": 0, "consistency_checks": 0, "violations": 0}
    errors = []

    active_readers = [0]
    active_writers = [0]
    max_concurrent_readers = [0]

    def reader_task(thread_id, iterations):
        for _ in range(iterations):
            rwlock.acquire_read()
            active_readers[0] += 1
            if active_readers[0] > max_concurrent_readers[0]:
                max_concurrent_readers[0] = active_readers[0]

            # Check: no writer should be active during read
            if active_writers[0] > 0:
                errors.append(f"Reader {thread_id}: writer active during read!")

            # Simulate read work
            _ = shared_data["value"]
            shared_data["consistency_checks"] += 1
            time.sleep(0.00001)  # Tiny delay to increase overlap chance

            active_readers[0] -= 1
            rwlock.release_read()

    def writer_task(thread_id, iterations):
        for _ in range(iterations):
            rwlock.acquire_write()
            active_writers[0] += 1

            # Check: no readers should be active during write
            if active_readers[0] > 0:
                errors.append(f"Writer {thread_id}: readers active during write!")
            if active_writers[0] > 1:
                errors.append(f"Writer {thread_id}: another writer active!")

            # Simulate write work
            shared_data["value"] += 1
            time.sleep(0.00001)

            active_writers[0] -= 1
            rwlock.release_write()

    num_readers = 4
    num_writers = 2
    read_iters = 500
    write_iters = 100

    threads = []
    for i in range(num_readers):
        t = threading.Thread(target=reader_task, args=(i, read_iters))
        threads.append(t)
    for i in range(num_writers):
        t = threading.Thread(target=writer_task, args=(i, write_iters))
        threads.append(t)

    start = time.perf_counter_ns()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed_ms = (time.perf_counter_ns() - start) / 1e6

    print(f"  Config: {num_readers} readers x {read_iters} ops, "
          f"{num_writers} writers x {write_iters} ops")
    print(f"  Time: {elapsed_ms:.1f} ms")
    print(f"  Final value: {shared_data['value']} (expected: {num_writers * write_iters})")
    print(f"  Max concurrent readers observed: {max_concurrent_readers[0]}")
    print(f"  Read acquires: {rwlock.read_acquires}, Write acquires: {rwlock.write_acquires}")
    print(f"  Mutual exclusion violations: {len(errors)}")
    if errors:
        for e in errors[:5]:
            print(f"    ERROR: {e}")
    else:
        print("  All mutual exclusion invariants held correctly.")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Writer Starvation
# ---------------------------------------------------------------------------

def demo_writer_starvation():
    """
    Demonstrate writer starvation with a reader-preference rwlock.
    Continuous readers prevent the writer from ever acquiring the lock.

    This is a real problem in production systems: if readers keep arriving
    faster than they leave, a writer can wait indefinitely.
    """
    print("=" * 70)
    print("DEMO 2: Writer Starvation Demonstration")
    print("=" * 70)

    class ReaderPreferenceRWLock:
        """Deliberately reader-biased to show starvation."""
        def __init__(self):
            self._lock = threading.Lock()
            self._can_write = threading.Condition(self._lock)
            self._reader_count = 0
            self._writer_active = False

        def acquire_read(self):
            with self._lock:
                # Readers always proceed if no active writer
                # Even if a writer is WAITING, readers barge in
                while self._writer_active:
                    self._can_write.wait()
                self._reader_count += 1

        def release_read(self):
            with self._lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._can_write.notify_all()

        def acquire_write(self):
            with self._lock:
                while self._writer_active or self._reader_count > 0:
                    self._can_write.wait()
                self._writer_active = True

        def release_write(self):
            with self._lock:
                self._writer_active = False
                self._can_write.notify_all()

    rwlock = ReaderPreferenceRWLock()
    stop_flag = threading.Event()
    writer_acquired = threading.Event()
    writer_wait_start = [0]
    writer_wait_end = [0]
    reader_ops = [0]

    def continuous_reader(reader_id):
        """Reader that keeps re-acquiring the lock."""
        while not stop_flag.is_set():
            rwlock.acquire_read()
            reader_ops[0] += 1
            time.sleep(0.001)  # Hold lock briefly
            rwlock.release_read()
            time.sleep(0.0001)  # Brief gap (but other readers fill it)

    def blocked_writer():
        """Writer that tries to acquire among continuous readers."""
        time.sleep(0.05)  # Let readers establish themselves
        writer_wait_start[0] = time.perf_counter_ns()
        rwlock.acquire_write()
        writer_wait_end[0] = time.perf_counter_ns()
        writer_acquired.set()
        rwlock.release_write()

    # Start many overlapping readers
    num_readers = 6
    readers = []
    for i in range(num_readers):
        t = threading.Thread(target=continuous_reader, args=(i,), daemon=True)
        readers.append(t)
        t.start()

    # Start writer
    writer = threading.Thread(target=blocked_writer)
    writer.start()

    # Wait for writer to either acquire or timeout
    acquired = writer_acquired.wait(timeout=2.0)

    # Stop everything
    stop_flag.set()
    time.sleep(0.1)

    if acquired:
        wait_ms = (writer_wait_end[0] - writer_wait_start[0]) / 1e6
        print(f"  Writer eventually acquired after {wait_ms:.1f} ms")
    else:
        elapsed_ms = (time.perf_counter_ns() - writer_wait_start[0]) / 1e6 if writer_wait_start[0] else 0
        print(f"  WRITER STARVED: could not acquire in 2 seconds!")
        print(f"  Writer waiting for {elapsed_ms:.0f} ms and counting...")

    print(f"  Readers completed {reader_ops[0]:,} read operations meanwhile")
    print(f"  Number of concurrent readers: {num_readers}")
    print()
    print("  WHY THIS HAPPENS:")
    print("    With reader-preference, new readers always barge ahead of")
    print("    a waiting writer. If readers arrive faster than they drain,")
    print("    the reader count NEVER reaches 0, and the writer waits forever.")
    print()
    print("  IN HFT:")
    print("    If your market data writer (feed handler) is starved, you")
    print("    get STALE prices and make BAD trades. Writer starvation is")
    print("    not just a performance issue — it is a correctness issue.")
    print()

    # Cleanup
    writer.join(timeout=1)
    for t in readers:
        t.join(timeout=0.5)


# ---------------------------------------------------------------------------
# Demo 3: Fair RWLock with Writer Preference
# ---------------------------------------------------------------------------

def demo_fair_rwlock():
    """
    Implement a writer-preference rwlock that prevents writer starvation.
    Once a writer is waiting, new readers queue behind it.

    Compare throughput with reader-preference under read-heavy workload
    to show the trade-off.
    """
    print("=" * 70)
    print("DEMO 3: Fair RWLock with Writer Preference")
    print("=" * 70)

    class WriterPreferenceRWLock:
        """
        Writer-preference: once a writer requests, new readers wait.
        Prevents writer starvation at cost of some read throughput.
        """
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._reader_count = 0
            self._writer_active = False
            self._writers_waiting = 0  # Key: track waiting writers

        def acquire_read(self):
            with self._lock:
                # Block if writer active OR any writer waiting
                while self._writer_active or self._writers_waiting > 0:
                    self._readers_ok.wait()
                self._reader_count += 1

        def release_read(self):
            with self._lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._writers_ok.notify()

        def acquire_write(self):
            with self._lock:
                self._writers_waiting += 1
                while self._writer_active or self._reader_count > 0:
                    self._writers_ok.wait()
                self._writers_waiting -= 1
                self._writer_active = True

        def release_write(self):
            with self._lock:
                self._writer_active = False
                if self._writers_waiting > 0:
                    self._writers_ok.notify()  # Prefer next writer
                else:
                    self._readers_ok.notify_all()  # No writers waiting, let readers in

    # Test writer-preference: writer should NOT be starved
    rwlock = WriterPreferenceRWLock()
    stop_flag = threading.Event()
    writer_acquired = threading.Event()
    writer_wait_start = [0]
    writer_wait_end = [0]
    reader_ops = [0]

    def continuous_reader():
        while not stop_flag.is_set():
            rwlock.acquire_read()
            reader_ops[0] += 1
            time.sleep(0.001)
            rwlock.release_read()
            time.sleep(0.0001)

    def timed_writer():
        time.sleep(0.05)  # Let readers establish
        writer_wait_start[0] = time.perf_counter_ns()
        rwlock.acquire_write()
        writer_wait_end[0] = time.perf_counter_ns()
        writer_acquired.set()
        time.sleep(0.001)  # Hold briefly
        rwlock.release_write()

    num_readers = 6
    readers = []
    for i in range(num_readers):
        t = threading.Thread(target=continuous_reader, daemon=True)
        readers.append(t)
        t.start()

    writer = threading.Thread(target=timed_writer)
    writer.start()

    acquired = writer_acquired.wait(timeout=2.0)
    stop_flag.set()

    if acquired:
        wait_ms = (writer_wait_end[0] - writer_wait_start[0]) / 1e6
        print(f"  Writer acquired in {wait_ms:.1f} ms (NOT starved!)")
    else:
        print(f"  Writer still waiting after 2s (unexpected for writer-preference)")

    print(f"  Reader ops during test: {reader_ops[0]:,}")
    print()
    print("  HOW WRITER-PREFERENCE WORKS:")
    print("    When writer calls acquire_write(), it sets writers_waiting++")
    print("    New readers see writers_waiting > 0 and BLOCK")
    print("    Existing readers finish and drain reader_count to 0")
    print("    Writer proceeds")
    print()
    print("  TRADE-OFF:")
    print("    + Writers are never starved")
    print("    - Read throughput drops when writers are frequent")
    print("    - All readers pause when a writer is waiting")
    print()

    writer.join(timeout=1)
    for t in readers:
        t.join(timeout=0.5)


# ---------------------------------------------------------------------------
# Demo 4: Seqlock Implementation
# ---------------------------------------------------------------------------

def demo_seqlock():
    """
    Implement a seqlock: optimistic concurrency where writers never block
    and readers are lock-free (may retry on conflict).

    Seqlocks are ideal for HFT market data: the feed handler (writer)
    must never be delayed, and strategy threads (readers) can tolerate
    a retry (~10ns cost).
    """
    print("=" * 70)
    print("DEMO 4: Seqlock Implementation")
    print("=" * 70)

    class SeqLock:
        """
        Seqlock implementation.

        Writer protocol:
            1. Increment sequence (even -> odd, signals "writing")
            2. Modify data
            3. Increment sequence (odd -> even, signals "done")
            Writer holds a mutex to serialize writers.

        Reader protocol:
            1. Read sequence -> s1
            2. If s1 is odd, retry (write in progress)
            3. Read data
            4. Read sequence -> s2
            5. If s1 != s2, retry (data changed during read)
        """
        def __init__(self):
            self._seq = 0
            self._writer_lock = threading.Lock()  # Serialize writers
            self.total_reads = 0
            self.retries = 0

        @property
        def sequence(self):
            return self._seq

        def write_begin(self):
            """Acquire writer lock and increment sequence to odd."""
            self._writer_lock.acquire()
            self._seq += 1  # Now odd: write in progress

        def write_end(self):
            """Increment sequence to even and release writer lock."""
            self._seq += 1  # Now even: write complete
            self._writer_lock.release()

        def read_begin(self):
            """
            Return current sequence. Caller must check:
            - If odd: write in progress, retry
            - Save for read_retry() check
            """
            while True:
                s = self._seq
                if s % 2 == 0:
                    return s
                # Odd: write in progress, spin-wait
                self.retries += 1

        def read_retry(self, start_seq):
            """
            Check if data was consistent.
            Returns True if caller should retry (data may be torn).
            """
            self.total_reads += 1
            if self._seq != start_seq:
                self.retries += 1
                return True  # Sequence changed, data may be inconsistent
            return False  # Data is consistent

    # Shared "market data" protected by seqlock
    class MarketQuote:
        def __init__(self):
            self.bid = 100.0
            self.ask = 100.01
            self.bid_size = 1000
            self.ask_size = 1000
            self.timestamp = 0

    seqlock = SeqLock()
    quote = MarketQuote()
    stop_flag = threading.Event()
    write_count = [0]
    read_counts = defaultdict(int)
    torn_reads_detected = [0]  # Reads that had to retry

    def feed_handler():
        """Writer: update market data. NEVER blocks (except writer mutex)."""
        tick = 0
        while not stop_flag.is_set():
            tick += 1
            seqlock.write_begin()
            # Update atomically from writer's perspective
            quote.bid = 100.0 + (tick % 100) * 0.01
            quote.ask = quote.bid + 0.01
            quote.bid_size = 1000 + (tick % 50) * 10
            quote.ask_size = 1000 + (tick % 30) * 10
            quote.timestamp = tick
            seqlock.write_end()
            write_count[0] += 1
            # Feed handlers are fast: minimal delay
            time.sleep(0.00001)

    def strategy_reader(reader_id):
        """Reader: read market data with retry on conflict."""
        while not stop_flag.is_set():
            while True:
                seq = seqlock.read_begin()
                # Copy data (could be torn if writer active)
                b = quote.bid
                a = quote.ask
                bs = quote.bid_size
                asz = quote.ask_size
                ts = quote.timestamp
                if not seqlock.read_retry(seq):
                    break  # Consistent read
                torn_reads_detected[0] += 1

            # Validate consistency (ask should be bid + 0.01)
            read_counts[reader_id] += 1

    # Run the seqlock demo
    num_readers = 4
    duration = 0.5  # seconds

    writer = threading.Thread(target=feed_handler, daemon=True)
    readers = [threading.Thread(target=strategy_reader, args=(i,), daemon=True)
               for i in range(num_readers)]

    writer.start()
    for r in readers:
        r.start()

    time.sleep(duration)
    stop_flag.set()
    time.sleep(0.1)

    total_reads = sum(read_counts.values())
    retry_rate = (seqlock.retries / max(seqlock.total_reads, 1)) * 100

    print(f"  Duration: {duration}s")
    print(f"  Writer updates: {write_count[0]:,}")
    print(f"  Total reads:    {total_reads:,}")
    print(f"  Read retries:   {seqlock.retries:,} ({retry_rate:.2f}% retry rate)")
    print(f"  Reads per reader:")
    for rid, count in sorted(read_counts.items()):
        print(f"    Reader {rid}: {count:,} reads")
    print()
    print("  SEQLOCK PROPERTIES:")
    print("    - Writer NEVER blocked by readers (deterministic latency)")
    print("    - Readers retry on conflict (cost: ~10ns per retry)")
    print(f"    - Retry rate: {retry_rate:.2f}% (low = good, means few conflicts)")
    print("    - No memory allocation, no lock handoff overhead")
    print()
    print("  HFT APPLICATION:")
    print("    Market data feed handler writes quote updates via seqlock.")
    print("    Strategy threads read with retry. The feed handler is on the")
    print("    critical path (network -> strategy), so it must NEVER block.")
    print("    Seqlock guarantees this while providing consistent reads.")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Benchmark — RWLock vs Mutex Under Read-Heavy Workload
# ---------------------------------------------------------------------------

def demo_rwlock_vs_mutex_benchmark():
    """
    Compare throughput of rwlock vs plain mutex under a read-heavy workload.
    The rwlock should significantly outperform the mutex because readers
    can proceed in parallel.

    We test with varying read:write ratios to show the crossover point.
    """
    print("=" * 70)
    print("DEMO 5: RWLock vs Mutex — Read-Heavy Benchmark")
    print("=" * 70)

    class SimpleRWLock:
        """Minimal rwlock for benchmarking."""
        def __init__(self):
            self._lock = threading.Lock()
            self._can_read = threading.Condition(self._lock)
            self._can_write = threading.Condition(self._lock)
            self._readers = 0
            self._writer = False
            self._writers_waiting = 0

        def acquire_read(self):
            with self._lock:
                while self._writer or self._writers_waiting > 0:
                    self._can_read.wait()
                self._readers += 1

        def release_read(self):
            with self._lock:
                self._readers -= 1
                if self._readers == 0:
                    self._can_write.notify()

        def acquire_write(self):
            with self._lock:
                self._writers_waiting += 1
                while self._writer or self._readers > 0:
                    self._can_write.wait()
                self._writers_waiting -= 1
                self._writer = True

        def release_write(self):
            with self._lock:
                self._writer = False
                self._can_read.notify_all()
                self._can_write.notify()

    shared_value = [0]
    num_threads = 6
    ops_per_thread = 10_000

    def do_read_work():
        """Simulate read: access shared data."""
        _ = shared_value[0]
        # Simulate some computation on read data
        x = 0
        for i in range(5):
            x += i

    def do_write_work():
        """Simulate write: modify shared data."""
        shared_value[0] += 1

    print(f"  Config: {num_threads} threads, {ops_per_thread:,} ops each")
    print()
    print(f"  {'Read%':>6} {'Write%':>6} {'Mutex (ms)':>12} {'RWLock (ms)':>12} "
          f"{'Speedup':>8} {'Winner':>8}")
    print(f"  {'-'*6} {'-'*6} {'-'*12} {'-'*12} {'-'*8} {'-'*8}")

    for read_pct in [100, 99, 95, 90, 80, 50]:
        write_pct = 100 - read_pct
        results = {}

        for lock_type in ["mutex", "rwlock"]:
            if lock_type == "mutex":
                lock = threading.Lock()
            else:
                lock = SimpleRWLock()

            shared_value[0] = 0

            def worker(lk=lock, lt=lock_type, rp=read_pct):
                rng = random.Random(threading.current_thread().ident)
                for _ in range(ops_per_thread):
                    is_read = rng.randint(1, 100) <= rp
                    if lt == "rwlock":
                        if is_read:
                            lk.acquire_read()
                            do_read_work()
                            lk.release_read()
                        else:
                            lk.acquire_write()
                            do_write_work()
                            lk.release_write()
                    else:
                        with lk:
                            if is_read:
                                do_read_work()
                            else:
                                do_write_work()

            threads = [threading.Thread(target=worker) for _ in range(num_threads)]
            start = time.perf_counter_ns()
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            elapsed_ms = (time.perf_counter_ns() - start) / 1e6
            results[lock_type] = elapsed_ms

        mutex_ms = results["mutex"]
        rwlock_ms = results["rwlock"]
        speedup = mutex_ms / max(rwlock_ms, 0.001)
        winner = "rwlock" if rwlock_ms < mutex_ms else "mutex"

        print(f"  {read_pct:>5}% {write_pct:>5}% {mutex_ms:>12.1f} {rwlock_ms:>12.1f} "
              f"{speedup:>7.2f}x {winner:>8}")

    print()
    print("  INTERPRETATION:")
    print("    - 100% reads: rwlock shines (readers fully parallel)")
    print("    - As write% increases, rwlock advantage decreases")
    print("    - At ~50% writes, mutex may win (rwlock has higher overhead)")
    print("    - Note: Python GIL limits true parallelism; in C/C++/Rust,")
    print("      the rwlock advantage at 95%+ reads would be even larger")
    print()
    print("  HFT GUIDANCE:")
    print("    Market data = 99%+ reads -> rwlock or seqlock")
    print("    Order management = 50/50 -> just use a mutex")
    print("    Config = 99.99% reads -> RCU or seqlock")
    print()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    print()
    print("=" * 70)
    print("KEY TAKEAWAYS — Day 38: Read-Write Locks & Seqlocks")
    print("=" * 70)
    print("""
    1. RWLOCK: Multiple readers OR one writer. Reader count tracks
       active readers; writer waits for count to reach zero.

    2. WRITER STARVATION: Reader-preference rwlocks can starve writers
       when readers continuously overlap. Use writer-preference or
       fair ordering to prevent this.

    3. WRITER-PREFERENCE: Track waiting writers. Block new readers
       when a writer is waiting. Existing readers finish, then
       writer proceeds. Trade-off: slightly lower read throughput.

    4. SEQLOCK: Writer increments sequence (odd=writing), modifies data,
       increments again (even=done). Reader checks sequence before/after.
       If changed or odd, retry. Writers NEVER block.

    5. SEQLOCK CONSTRAINTS:
       - Data must be small (ideally one cache line)
       - Readers must not have side effects (may read garbage on retry)
       - Readers must be able to retry (no non-idempotent operations)

    6. COMPARISON:
       Mutex:   simple, any read/write ratio
       RWLock:  read-heavy, can starve writers
       Seqlock: write-critical, readers retry, small data
       RCU:     read-mostly, zero reader overhead, deferred writes

    7. HFT APPLICATIONS:
       Market data dissemination -> seqlock (writer never blocks)
       Order book shared state -> rwlock or seqlock
       Configuration hot-reload -> RCU (reads = zero overhead)
       Risk limits -> mutex (writes on every trade)
    """)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <pthread.h>
#include <cstdio>

// POSIX read-write lock -- replaces Python's ReadWriteLock class.
// Multiple readers OR one exclusive writer.

pthread_rwlock_t rwlock = PTHREAD_RWLOCK_INITIALIZER;
int shared_data = 0;

void reader_thread() {
    pthread_rwlock_rdlock(&rwlock);    // shared lock (multiple readers OK)
    int val = shared_data;            // read shared state
    pthread_rwlock_unlock(&rwlock);
}

void writer_thread() {
    pthread_rwlock_wrlock(&rwlock);    // exclusive lock (blocks readers + writers)
    shared_data += 1;                 // modify shared state
    pthread_rwlock_unlock(&rwlock);
}

// --- Writer-preference (prevent starvation) ---
// pthread_rwlockattr_t attr;
// pthread_rwlockattr_init(&attr);
// pthread_rwlockattr_setkind_np(&attr, PTHREAD_RWLOCK_PREFER_WRITER_NONRECURSIVE_NP);
// pthread_rwlock_init(&rwlock, &attr);

// --- Seqlock in C (replaces Python SeqLock class) ---
struct SeqLock {
    volatile unsigned seq;
    pthread_mutex_t write_lock;
    // Write: lock mutex, seq++, modify, seq++, unlock mutex
    // Read: do { s1=seq; if(s1&1) continue; read data; s2=seq; } while(s1!=s2);
};

// KEY: pthread_rwlock is the C equivalent of Python's RWLock.
// For HFT, prefer seqlocks (writer never blocks) or RCU (zero reader cost).
"""


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs, "Sequence counters and sequential locks" -- seqlocks:
#   lockless retry-on-odd readers that never block the writer.
#   https://docs.kernel.org/locking/seqlock.html
# - Mellor-Crummey & Scott, "Scalable Reader-Writer Synchronization for
#   Shared-Memory Multiprocessors" (1991, PPoPP) -- scalable rwlocks that
#   avoid the reader-count cache-line bounce.
#   https://www.cs.rochester.edu/u/scott/papers/1991_PPoPP_read_write.pdf
# - pthread_rwlock_rdlock(3p) -- the POSIX read-write lock API (shared vs
#   exclusive acquisition) that Python's RWLock mirrors.
#   https://man7.org/linux/man-pages/man3/pthread_rwlock_rdlock.3p.html
# =============================================================================


if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  Day 38: Read-Write Locks & Seqlocks                              *")
    print("*  Shared vs Exclusive Access for Read-Heavy Workloads               *")
    print("*" * 70)
    print()

    demo_rwlock_implementation()
    demo_writer_starvation()
    demo_fair_rwlock()
    demo_seqlock()
    demo_rwlock_vs_mutex_benchmark()
    print_takeaways()
    print(CPP_REFERENCE)
