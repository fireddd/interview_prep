#!/usr/bin/env python3
"""
Day 38 Exercises: Read-Write Locks
====================================
Phase 5: Synchronization Primitives

Focus: rwlock semantics, writer starvation, reader starvation, seqlocks,
       read-heavy workloads. Read-write locks are essential in HFT for
       market data dissemination where many readers consume quotes while
       a single writer updates the order book.

Prerequisites: threading, time
"""

import threading
import time
import sys
import random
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
║                  DAY 38 QUIZ: READ-WRITE LOCKS                         ║
╠══════════════════════════════════════════════════════════════════════════╣

Q1. What are the core semantics of a read-write lock?

    A) Readers and writers can both access simultaneously
    B) Multiple readers can hold the lock concurrently, but a writer
       requires exclusive access -- no other readers or writers may hold
       the lock while a writer holds it
    C) Only one reader at a time, but multiple writers
    D) Readers have priority over writers always

    Answer: B
    Explanation: A read-write lock (rwlock) allows concurrent reads
    because reads don't modify shared data. Writers need exclusive access
    because they modify data. The states are:
      - No lock held: anyone can acquire read or write lock
      - Read lock(s) held: more readers can acquire; writers must wait
      - Write lock held: everyone (readers and writers) must wait
    This is ideal for read-heavy workloads like HFT market data: many
    threads read the order book, but only the feed handler writes to it.


Q2. What is "writer starvation" in a read-write lock?

    A) Writers consume too much memory
    B) When a continuous stream of readers keeps acquiring read locks,
       a waiting writer is perpetually blocked because the reader count
       never drops to zero
    C) Writers are slower than readers
    D) Writers cannot acquire the lock on the first attempt

    Answer: B
    Explanation: With a reader-preference rwlock, new readers are admitted
    even while a writer is waiting. If readers arrive faster than they
    leave, the reader count stays > 0 forever, and the writer starves.
    Fix: writer-preference (block new readers when a writer is waiting),
    or fair (FIFO) ordering. In HFT, writer starvation on market data
    means stale quotes -- a direct path to trading on wrong prices.


Q3. What is "reader starvation" and when does it occur?

    A) Readers run out of memory
    B) When a writer-preference rwlock blocks all new readers while any
       writer is waiting, and writers arrive frequently enough that
       readers are perpetually blocked
    C) Readers are slower than writers
    D) Reader starvation is impossible with rwlocks

    Answer: B
    Explanation: Writer-preference rwlocks solve writer starvation but
    can cause reader starvation: if writers arrive continuously, readers
    are blocked indefinitely. The fix is a fair (FIFO) rwlock that
    processes requests in arrival order. Linux pthread_rwlock with
    PTHREAD_RWLOCK_PREFER_WRITER_NONRECURSIVE_NP uses writer preference;
    the default is reader preference.


Q4. How does a seqlock work?

    A) It is a regular lock with a sequence number for debugging
    B) Writers increment a sequence counter before and after writing
       (odd = write in progress). Readers read the counter before AND
       after reading data; if the counter changed or is odd, the read
       was inconsistent and must be retried
    C) A lock that enforces sequential access
    D) A queue-based lock similar to MCS

    Answer: B
    Explanation: Seqlock (sequence lock) is a Linux kernel primitive:
      Writer: seq++ (now odd); write data; seq++ (now even)
      Reader: do { s = seq; read data; } while (s != seq || s & 1)
    Key properties:
      - Writers never block (no reader can prevent a write)
      - Readers never block writers (they just retry on inconsistency)
      - Readers may retry multiple times under heavy writes
      - Zero overhead for writers -- ideal when writes are rare
    Used in Linux for jiffies (time), vDSO clock, and HFT for lockless
    market data snapshots.


Q5. When should you use a rwlock vs a regular mutex for read-heavy
    workloads?

    A) Always use rwlock -- it is strictly better
    B) Use rwlock when reads significantly outnumber writes AND the
       read-side critical section is long enough that concurrent reader
       throughput outweighs the rwlock's higher per-operation overhead
       compared to a simple mutex
    C) Use mutex when reads outnumber writes
    D) Use rwlock only on single-threaded systems

    Answer: B
    Explanation: A rwlock has higher per-operation overhead than a mutex
    (it must atomically manage a reader count, not just a single bit).
    If the critical section is very short, the overhead of the rwlock
    can exceed the benefit of concurrent reads. Rule of thumb: rwlock
    wins when read CS > ~1us and read:write ratio > ~10:1. For very
    short reads, a seqlock or RCU (Read-Copy-Update) is often better.
    In HFT order books: rwlock for the full book, seqlock for individual
    price levels, RCU for rarely-changing reference data.

╚══════════════════════════════════════════════════════════════════════════╝
"""

# =============================================================================
# EXERCISE 1: Basic Read-Write Lock from Scratch
# =============================================================================

"""
Exercise 1: Implement a Basic Read-Write Lock from Scratch
------------------------------------------------------------
Build a read-write lock using only a mutex and condition variables.

Requirements:
  - Implement ReadWriteLock with:
      acquire_read() / release_read()
      acquire_write() / release_write()
  - Multiple readers can hold the lock simultaneously
  - Writers get exclusive access
  - Test with concurrent readers and writers
  - Verify: no reader sees a partially-written state
  - Track active readers, active writers, waiting readers, waiting writers
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 2: Writer Starvation and Fix
# =============================================================================

"""
Exercise 2: Demonstrate Writer Starvation and Fix It
------------------------------------------------------
Show that a reader-preference rwlock can starve writers, then fix it.

Requirements:
  - Implement ReaderPreferenceRWLock (new readers admitted while writer waits)
  - Implement WriterPreferenceRWLock (new readers blocked when writer waits)
  - Demonstrate starvation:
      - Launch continuous readers (arriving faster than they leave)
      - Launch a writer and show it never acquires the lock (reader pref)
      - Show the writer acquires within bounded time (writer pref)
  - Measure writer wait time under both policies
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: Seqlock
# =============================================================================

"""
Exercise 3: Implement a Seqlock
---------------------------------
Build a sequence lock for lock-free reads with retry.

Requirements:
  - Implement SeqLock with:
      write_begin() -> increments seq (makes it odd)
      write_end() -> increments seq (makes it even)
      read_begin() -> returns current seq (spins while odd)
      read_retry(seq) -> returns True if seq changed (must retry)
  - Protect a multi-field data structure (e.g., 3D point: x, y, z)
  - Writer updates all fields; reader reads all fields consistently
  - Test: readers should never see a partially-updated point
  - Measure retry rate under various write frequencies
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: Benchmark rwlock vs mutex
# =============================================================================

"""
Exercise 4: Benchmark rwlock vs mutex Under 90/10 Read/Write Workload
-----------------------------------------------------------------------
Compare performance of rwlock and mutex when 90% of operations are reads
and 10% are writes.

Requirements:
  - Implement a shared data structure protected by each lock type
  - Run with 1, 2, 4, 8 threads
  - Each thread: 90% reads, 10% writes (randomly distributed)
  - Vary critical section length: 0, 1us, 10us
  - Measure total throughput and per-operation latency
  - Show when rwlock outperforms mutex
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: Downgradeable Lock
# =============================================================================

"""
Exercise 5: Downgradeable Lock (Write -> Read Without Releasing)
-----------------------------------------------------------------
Implement a lock that allows downgrading from write mode to read mode
without releasing the lock (and thus without allowing other writers in).

Use case: update a data structure (write lock), then continue reading
it without allowing another writer to modify it (downgrade to read lock).

Requirements:
  - Implement DowngradeableRWLock with:
      acquire_read() / release_read()
      acquire_write() / release_write()
      downgrade() -- atomically convert write lock to read lock
  - After downgrade: other readers can enter, but no writers
  - Test scenario: writer updates, downgrades, verifies update while
    other readers also verify
  - Verify no writer can slip in during the downgrade
"""

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    """Basic Read-Write Lock from Scratch"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Read-Write Lock from Scratch")
    print("=" * 70)

    class ReadWriteLock:
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._active_readers = 0
            self._active_writers = 0
            self._waiting_readers = 0
            self._waiting_writers = 0

        def acquire_read(self):
            with self._lock:
                self._waiting_readers += 1
                while self._active_writers > 0:
                    self._readers_ok.wait()
                self._waiting_readers -= 1
                self._active_readers += 1

        def release_read(self):
            with self._lock:
                self._active_readers -= 1
                if self._active_readers == 0 and self._waiting_writers > 0:
                    self._writers_ok.notify(1)

        def acquire_write(self):
            with self._lock:
                self._waiting_writers += 1
                while self._active_readers > 0 or self._active_writers > 0:
                    self._writers_ok.wait()
                self._waiting_writers -= 1
                self._active_writers += 1

        def release_write(self):
            with self._lock:
                self._active_writers -= 1
                # Wake all waiting readers, or one waiting writer
                if self._waiting_readers > 0:
                    self._readers_ok.notify_all()
                elif self._waiting_writers > 0:
                    self._writers_ok.notify(1)

        def stats(self):
            return (f"active_r={self._active_readers}, "
                    f"active_w={self._active_writers}, "
                    f"waiting_r={self._waiting_readers}, "
                    f"waiting_w={self._waiting_writers}")

    # Test concurrent readers and writers
    print("\n--- Concurrent Readers/Writers Test ---")
    rwlock = ReadWriteLock()
    shared_data = {'value': 0, 'consistent': True}
    errors = []
    errors_lock = threading.Lock()
    read_count = [0]
    write_count = [0]
    count_lock = threading.Lock()

    def reader(tid, iterations):
        for _ in range(iterations):
            rwlock.acquire_read()
            # Read and verify consistency
            val = shared_data['value']
            # Simulate read work
            time.sleep(0.0001)
            # Value should not change during read
            if shared_data['value'] != val:
                with errors_lock:
                    errors.append(f"Reader {tid}: value changed during read!")
            rwlock.release_read()
            with count_lock:
                read_count[0] += 1

    def writer(tid, iterations):
        for i in range(iterations):
            rwlock.acquire_write()
            # Write: update value
            shared_data['value'] = tid * 1000 + i
            time.sleep(0.0002)  # Simulate write work
            rwlock.release_write()
            with count_lock:
                write_count[0] += 1

    num_readers = 6
    num_writers = 2
    reader_iters = 50
    writer_iters = 20

    threads = []
    for i in range(num_readers):
        threads.append(threading.Thread(target=reader, args=(i, reader_iters)))
    for i in range(num_writers):
        threads.append(threading.Thread(target=writer, args=(i, writer_iters)))

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Readers: {num_readers}, Writers: {num_writers}")
    print(f"  Total reads:  {read_count[0]}")
    print(f"  Total writes: {write_count[0]}")
    print(f"  Errors: {len(errors)}")
    print(f"  Time: {elapsed:.4f}s")
    if errors:
        for e in errors[:5]:
            print(f"    ERROR: {e}")
    else:
        print(f"  All reads were consistent (no partial writes observed)")

    # Demonstrate concurrent readers
    print("\n--- Concurrent Reader Verification ---")
    rwlock2 = ReadWriteLock()
    max_concurrent = [0]
    current_readers = [0]
    cr_lock = threading.Lock()

    def counting_reader():
        rwlock2.acquire_read()
        with cr_lock:
            current_readers[0] += 1
            if current_readers[0] > max_concurrent[0]:
                max_concurrent[0] = current_readers[0]
        time.sleep(0.05)  # Hold read lock
        with cr_lock:
            current_readers[0] -= 1
        rwlock2.release_read()

    threads = [threading.Thread(target=counting_reader) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Max concurrent readers: {max_concurrent[0]} (should be > 1)")
    print(f"  This proves readers run in parallel, not serialized")
    print()


def solution_exercise_2():
    """Writer Starvation and Fix"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Writer Starvation")
    print("=" * 70)

    class ReaderPreferenceRWLock:
        """New readers are admitted even when writers are waiting."""
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._active_readers = 0
            self._active_writers = 0

        def acquire_read(self):
            with self._lock:
                # Readers wait ONLY for active writers (not waiting writers)
                while self._active_writers > 0:
                    self._readers_ok.wait()
                self._active_readers += 1

        def release_read(self):
            with self._lock:
                self._active_readers -= 1
                if self._active_readers == 0:
                    self._writers_ok.notify(1)

        def acquire_write(self):
            with self._lock:
                while self._active_readers > 0 or self._active_writers > 0:
                    self._writers_ok.wait()
                self._active_writers += 1

        def release_write(self):
            with self._lock:
                self._active_writers -= 1
                self._readers_ok.notify_all()
                self._writers_ok.notify(1)

    class WriterPreferenceRWLock:
        """New readers are blocked when any writer is waiting."""
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._active_readers = 0
            self._active_writers = 0
            self._waiting_writers = 0

        def acquire_read(self):
            with self._lock:
                # Block if ANY writer is active OR waiting
                while self._active_writers > 0 or self._waiting_writers > 0:
                    self._readers_ok.wait()
                self._active_readers += 1

        def release_read(self):
            with self._lock:
                self._active_readers -= 1
                if self._active_readers == 0 and self._waiting_writers > 0:
                    self._writers_ok.notify(1)

        def acquire_write(self):
            with self._lock:
                self._waiting_writers += 1
                while self._active_readers > 0 or self._active_writers > 0:
                    self._writers_ok.wait()
                self._waiting_writers -= 1
                self._active_writers += 1

        def release_write(self):
            with self._lock:
                self._active_writers -= 1
                if self._waiting_writers > 0:
                    self._writers_ok.notify(1)
                else:
                    self._readers_ok.notify_all()

    def test_starvation(rwlock_class, name, timeout=3.0):
        rwlock = rwlock_class()
        stop = threading.Event()
        writer_acquired = threading.Event()
        writer_wait_time = [0.0]
        reader_ops = [0]

        def continuous_reader(idx):
            """Readers that keep acquiring and releasing."""
            while not stop.is_set():
                rwlock.acquire_read()
                time.sleep(0.001)  # Hold read lock briefly
                rwlock.release_read()
                reader_ops[0] += 1
                time.sleep(0.0005)  # Brief gap between reads

        def writer():
            """Writer that tries to acquire the lock."""
            time.sleep(0.1)  # Let readers establish themselves
            start = time.perf_counter()
            rwlock.acquire_write()
            writer_wait_time[0] = time.perf_counter() - start
            writer_acquired.set()
            rwlock.release_write()

        print(f"\n  --- {name} ---")

        # Start many continuous readers
        num_readers = 6
        reader_threads = [threading.Thread(target=continuous_reader, args=(i,))
                          for i in range(num_readers)]
        for t in reader_threads:
            t.daemon = True
            t.start()

        # Start writer
        writer_thread = threading.Thread(target=writer)
        writer_thread.start()

        # Wait for writer or timeout
        acquired = writer_acquired.wait(timeout=timeout)
        stop.set()

        writer_thread.join(timeout=2)
        for t in reader_threads:
            t.join(timeout=2)

        if acquired:
            print(f"  Writer acquired lock after {writer_wait_time[0]:.4f}s")
            print(f"  Reader ops completed: {reader_ops[0]}")
        else:
            print(f"  Writer STARVED -- did not acquire lock within {timeout}s")
            print(f"  Reader ops completed: {reader_ops[0]}")
            print(f"  This demonstrates writer starvation!")

        return acquired, writer_wait_time[0]

    rp_acquired, rp_wait = test_starvation(
        ReaderPreferenceRWLock, "Reader Preference (writer may starve)"
    )
    wp_acquired, wp_wait = test_starvation(
        WriterPreferenceRWLock, "Writer Preference (writer should succeed)"
    )

    print(f"\n  Summary:")
    print(f"    Reader-preference: writer {'acquired' if rp_acquired else 'STARVED'} "
          f"(wait: {rp_wait:.4f}s)")
    print(f"    Writer-preference: writer {'acquired' if wp_acquired else 'STARVED'} "
          f"(wait: {wp_wait:.4f}s)")
    print(f"""
  Key takeaway:
  - Reader preference: high read throughput but writers can starve
  - Writer preference: writers are guaranteed progress but may delay readers
  - In HFT: writer preference is usually preferred for market data because
    stale data (starved writer) is worse than slightly delayed reads
""")


def solution_exercise_3():
    """Seqlock Implementation"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Seqlock")
    print("=" * 70)

    class SeqLock:
        def __init__(self):
            self._seq = 0
            self._write_lock = threading.Lock()  # Serializes writers

        def write_begin(self):
            """Acquire write lock and increment seq to odd."""
            self._write_lock.acquire()
            self._seq += 1  # Now odd = write in progress

        def write_end(self):
            """Increment seq to even and release write lock."""
            self._seq += 1  # Now even = write complete
            self._write_lock.release()

        def read_begin(self):
            """Return current sequence number, spin while odd."""
            while True:
                seq = self._seq
                if seq % 2 == 0:  # Even = no write in progress
                    return seq
                # Odd = write in progress, spin

        def read_retry(self, start_seq):
            """Return True if read must be retried (seq changed)."""
            return self._seq != start_seq

    # Protect a 3D point
    class Point3D:
        def __init__(self):
            self.x = 0.0
            self.y = 0.0
            self.z = 0.0
            self.seqlock = SeqLock()

        def write(self, x, y, z):
            self.seqlock.write_begin()
            self.x = x
            # Simulate slow write (increases chance of reader seeing
            # inconsistency without seqlock protection)
            time.sleep(0.0001)
            self.y = y
            time.sleep(0.0001)
            self.z = z
            self.seqlock.write_end()

        def read(self):
            """Read consistently using seqlock retry loop."""
            retries = 0
            while True:
                seq = self.seqlock.read_begin()
                # Read all fields
                x = self.x
                y = self.y
                z = self.z
                if not self.seqlock.read_retry(seq):
                    return (x, y, z), retries
                retries += 1

    print("\n--- Seqlock Consistency Test ---")
    point = Point3D()
    stop = threading.Event()
    inconsistencies = [0]
    total_reads = [0]
    total_retries = [0]
    stats_lock = threading.Lock()

    # Writers update point to known consistent values
    # If x=a, then y=a*2, z=a*3 (invariant)
    def writer():
        i = 0
        while not stop.is_set():
            i += 1
            point.write(float(i), float(i * 2), float(i * 3))
            time.sleep(0.001)

    def reader(tid):
        local_reads = 0
        local_retries = 0
        local_inconsistencies = 0
        while not stop.is_set():
            (x, y, z), retries = point.read()
            local_reads += 1
            local_retries += retries

            # Check invariant: y == x*2 and z == x*3
            if x != 0 and (y != x * 2 or z != x * 3):
                local_inconsistencies += 1

        with stats_lock:
            total_reads[0] += local_reads
            total_retries[0] += local_retries
            inconsistencies[0] += local_inconsistencies

    # Start threads
    num_readers = 4
    writer_thread = threading.Thread(target=writer)
    reader_threads = [threading.Thread(target=reader, args=(i,))
                      for i in range(num_readers)]

    writer_thread.start()
    for t in reader_threads:
        t.start()

    time.sleep(1.0)
    stop.set()

    writer_thread.join()
    for t in reader_threads:
        t.join()

    print(f"  Readers: {num_readers}")
    print(f"  Total reads:        {total_reads[0]}")
    print(f"  Total retries:      {total_retries[0]}")
    print(f"  Inconsistencies:    {inconsistencies[0]} (should be 0)")
    if total_reads[0] > 0:
        retry_rate = total_retries[0] / total_reads[0] * 100
        print(f"  Retry rate:         {retry_rate:.2f}%")

    # Test retry rate under different write frequencies
    print("\n--- Retry Rate vs Write Frequency ---")

    def measure_retry_rate(write_interval_ms):
        pt = Point3D()
        stop2 = threading.Event()
        retries = [0]
        reads = [0]

        def w():
            i = 0
            while not stop2.is_set():
                i += 1
                pt.write(float(i), float(i * 2), float(i * 3))
                time.sleep(write_interval_ms / 1000)

        def r():
            while not stop2.is_set():
                _, retry_count = pt.read()
                reads[0] += 1
                retries[0] += retry_count

        wt = threading.Thread(target=w)
        rts = [threading.Thread(target=r) for _ in range(4)]

        wt.start()
        for t in rts:
            t.start()
        time.sleep(0.5)
        stop2.set()
        wt.join()
        for t in rts:
            t.join()

        rate = retries[0] / reads[0] * 100 if reads[0] > 0 else 0
        return reads[0], retries[0], rate

    intervals = [10, 5, 2, 1, 0.5]
    print(f"  {'Write Interval':>15} {'Reads':>10} {'Retries':>10} {'Rate':>8}")
    print("  " + "-" * 45)
    for interval in intervals:
        reads, retries, rate = measure_retry_rate(interval)
        print(f"  {interval:>13.1f}ms {reads:>10} {retries:>10} {rate:>7.2f}%")

    print(f"""
  Key takeaway:
  - Seqlock guarantees readers NEVER see inconsistent data
  - Readers may retry, but they never block writers
  - Retry rate increases with write frequency
  - Ideal when writes are rare and reads must be non-blocking
  - In HFT: used for lockless market data snapshots (price/size pairs)
""")


def solution_exercise_4():
    """Benchmark rwlock vs mutex"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: RWLock vs Mutex Benchmark (90/10)")
    print("=" * 70)

    class SimpleRWLock:
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._active_readers = 0
            self._active_writers = 0
            self._waiting_writers = 0

        def acquire_read(self):
            with self._lock:
                while self._active_writers > 0 or self._waiting_writers > 0:
                    self._readers_ok.wait()
                self._active_readers += 1

        def release_read(self):
            with self._lock:
                self._active_readers -= 1
                if self._active_readers == 0 and self._waiting_writers > 0:
                    self._writers_ok.notify(1)

        def acquire_write(self):
            with self._lock:
                self._waiting_writers += 1
                while self._active_readers > 0 or self._active_writers > 0:
                    self._writers_ok.wait()
                self._waiting_writers -= 1
                self._active_writers += 1

        def release_write(self):
            with self._lock:
                self._active_writers -= 1
                if self._waiting_writers > 0:
                    self._writers_ok.notify(1)
                else:
                    self._readers_ok.notify_all()

    def busy_wait_ns(ns):
        if ns == 0:
            return
        end = time.perf_counter_ns() + ns
        while time.perf_counter_ns() < end:
            pass

    def benchmark_mutex(num_threads, ops_per_thread, cs_ns, read_pct=0.9):
        lock = threading.Lock()
        shared = [0]
        total_ops = num_threads * ops_per_thread

        def worker():
            for _ in range(ops_per_thread):
                with lock:
                    if random.random() < read_pct:
                        _ = shared[0]  # Read
                    else:
                        shared[0] += 1  # Write
                    busy_wait_ns(cs_ns)

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        return total_ops / elapsed

    def benchmark_rwlock(num_threads, ops_per_thread, cs_ns, read_pct=0.9):
        rwlock = SimpleRWLock()
        shared = [0]
        total_ops = num_threads * ops_per_thread

        def worker():
            for _ in range(ops_per_thread):
                if random.random() < read_pct:
                    rwlock.acquire_read()
                    _ = shared[0]  # Read
                    busy_wait_ns(cs_ns)
                    rwlock.release_read()
                else:
                    rwlock.acquire_write()
                    shared[0] += 1  # Write
                    busy_wait_ns(cs_ns)
                    rwlock.release_write()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        return total_ops / elapsed

    ops_per_thread = 2000
    thread_counts = [1, 2, 4, 8]
    cs_durations = [0, 1000, 10000]  # 0ns, 1us, 10us
    cs_labels = {0: "0ns", 1000: "1us", 10000: "10us"}

    print(f"\n  Workload: 90% reads / 10% writes")
    print(f"  Ops per thread: {ops_per_thread}")

    for cs_ns in cs_durations:
        print(f"\n  --- Critical Section: {cs_labels[cs_ns]} ---")
        print(f"  {'Threads':>8} {'Mutex ops/s':>14} {'RWLock ops/s':>14} "
              f"{'RWLock/Mutex':>13}")
        print("  " + "-" * 51)

        for n_threads in thread_counts:
            mutex_ops = benchmark_mutex(n_threads, ops_per_thread, cs_ns)
            rwlock_ops = benchmark_rwlock(n_threads, ops_per_thread, cs_ns)
            ratio = rwlock_ops / mutex_ops if mutex_ops > 0 else 0

            indicator = ""
            if ratio > 1.1:
                indicator = " << RWLock wins"
            elif ratio < 0.9:
                indicator = " << Mutex wins"

            print(f"  {n_threads:>8} {mutex_ops:>14.0f} {rwlock_ops:>14.0f} "
                  f"{ratio:>12.2f}x{indicator}")

    print(f"""
  Analysis:
  - 1 thread: Mutex wins (rwlock overhead, no concurrency benefit)
  - Short CS (0-1us): Mutex often wins (rwlock overhead exceeds CS length)
  - Long CS + many threads: RWLock wins (concurrent reads amortize overhead)
  - RWLock shines when: many threads, long read CS, high read:write ratio
  - Note: Python GIL limits true parallelism; in native code, rwlock
    advantages are much more pronounced with many cores
""")


def solution_exercise_5():
    """Downgradeable Lock"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Downgradeable Lock (Write -> Read)")
    print("=" * 70)

    class DowngradeableRWLock:
        """
        Read-write lock supporting atomic write->read downgrade.

        Downgrade: atomically converts write lock to read lock.
        The holder retains read access throughout -- no window where
        another writer can slip in.
        """
        def __init__(self):
            self._lock = threading.Lock()
            self._readers_ok = threading.Condition(self._lock)
            self._writers_ok = threading.Condition(self._lock)
            self._active_readers = 0
            self._active_writers = 0
            self._waiting_writers = 0

        def acquire_read(self):
            with self._lock:
                while self._active_writers > 0 or self._waiting_writers > 0:
                    self._readers_ok.wait()
                self._active_readers += 1

        def release_read(self):
            with self._lock:
                self._active_readers -= 1
                if self._active_readers == 0 and self._waiting_writers > 0:
                    self._writers_ok.notify(1)

        def acquire_write(self):
            with self._lock:
                self._waiting_writers += 1
                while self._active_readers > 0 or self._active_writers > 0:
                    self._writers_ok.wait()
                self._waiting_writers -= 1
                self._active_writers += 1

        def release_write(self):
            with self._lock:
                self._active_writers -= 1
                if self._waiting_writers > 0:
                    self._writers_ok.notify(1)
                else:
                    self._readers_ok.notify_all()

        def downgrade(self):
            """Atomically convert write lock to read lock.

            After this call:
              - The caller holds a read lock
              - Other readers may enter
              - No writer can enter (because reader count > 0)
              - No gap where another writer could have modified data
            """
            with self._lock:
                assert self._active_writers == 1, "Must hold write lock to downgrade"
                self._active_writers -= 1
                self._active_readers += 1
                # Wake waiting readers (they can now enter)
                self._readers_ok.notify_all()

    # Test downgrade correctness
    print("\n--- Downgrade Correctness Test ---")
    lock = DowngradeableRWLock()
    shared_data = {'value': 0, 'updated_by': None}
    verification_log = []
    log_lock = threading.Lock()

    def updater():
        """Acquire write lock, update, downgrade to read, verify."""
        lock.acquire_write()

        # Write phase
        shared_data['value'] = 42
        shared_data['updated_by'] = 'updater'
        with log_lock:
            verification_log.append(('write', 42))

        # Downgrade to read (atomic -- no writer can slip in)
        lock.downgrade()

        # Read phase (still holding read lock)
        # Verify our write is intact -- no writer could have changed it
        time.sleep(0.05)  # Give other threads a chance to try writing
        val = shared_data['value']
        with log_lock:
            verification_log.append(('verify_after_downgrade', val))

        assert val == 42, f"Value changed after downgrade! Got {val}"

        lock.release_read()
        with log_lock:
            verification_log.append(('released_read',))

    def concurrent_reader(tid):
        """Try to read during and after downgrade."""
        time.sleep(0.02)  # Let updater start
        lock.acquire_read()
        val = shared_data['value']
        with log_lock:
            verification_log.append(('concurrent_read', tid, val))
        time.sleep(0.01)
        lock.release_read()

    def blocked_writer():
        """Try to write -- should be blocked during downgraded read phase."""
        time.sleep(0.01)  # Let updater acquire write lock
        start = time.perf_counter()
        lock.acquire_write()
        wait_time = time.perf_counter() - start
        with log_lock:
            verification_log.append(('writer_acquired', wait_time))
        # If we got here, the downgraded read lock was released
        shared_data['value'] = 99
        lock.release_write()

    updater_thread = threading.Thread(target=updater)
    reader_threads = [threading.Thread(target=concurrent_reader, args=(i,))
                      for i in range(3)]
    writer_thread = threading.Thread(target=blocked_writer)

    updater_thread.start()
    for t in reader_threads:
        t.start()
    writer_thread.start()

    updater_thread.join()
    for t in reader_threads:
        t.join()
    writer_thread.join()

    print(f"  Event log:")
    for event in verification_log:
        print(f"    {event}")

    # Verify key properties
    downgrade_verify = [e for e in verification_log if e[0] == 'verify_after_downgrade']
    assert len(downgrade_verify) == 1 and downgrade_verify[0][1] == 42, \
        "Data should not change after downgrade"
    print(f"\n  Verification:")
    print(f"    Data unchanged after downgrade: PASS (value=42)")

    concurrent_reads = [e for e in verification_log if e[0] == 'concurrent_read']
    print(f"    Concurrent readers during downgrade: {len(concurrent_reads)}")
    for cr in concurrent_reads:
        print(f"      Reader {cr[1]} saw value={cr[2]}")

    writer_events = [e for e in verification_log if e[0] == 'writer_acquired']
    if writer_events:
        print(f"    Blocked writer waited: {writer_events[0][1]:.4f}s (should be > 0)")

    # Stress test: verify no writer can slip in during downgrade
    print("\n--- Stress Test: No Writer Slip During Downgrade ---")
    lock2 = DowngradeableRWLock()
    slip_detected = [False]
    iterations = 100

    shared_val = [0]

    def stress_updater():
        for i in range(iterations):
            lock2.acquire_write()
            shared_val[0] = i + 1
            lock2.downgrade()
            # After downgrade, value must still be i+1
            if shared_val[0] != i + 1:
                slip_detected[0] = True
            lock2.release_read()

    def stress_writer():
        for i in range(iterations):
            lock2.acquire_write()
            shared_val[0] = -(i + 1)
            lock2.release_write()
            time.sleep(0.0001)

    t1 = threading.Thread(target=stress_updater)
    t2 = threading.Thread(target=stress_writer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"  Iterations: {iterations}")
    print(f"  Writer slip detected: {slip_detected[0]} (should be False)")

    print(f"""
  Key takeaway:
  - Downgrade lets you update then verify without releasing the lock
  - Readers can enter after downgrade (improving concurrency)
  - No writer can slip in between write and read phases
  - Use case: update order book (write), then compute derived data (read)
    while allowing other readers to see the update
  - Alternative: upgrade (read->write) is much harder due to deadlock risk
    with multiple readers trying to upgrade simultaneously
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    solutions = [
        ("Exercise 1: Basic Read-Write Lock", solution_exercise_1),
        ("Exercise 2: Writer Starvation", solution_exercise_2),
        ("Exercise 3: Seqlock", solution_exercise_3),
        ("Exercise 4: RWLock vs Mutex Benchmark", solution_exercise_4),
        ("Exercise 5: Downgradeable Lock", solution_exercise_5),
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
            print("Usage: python exercise_day_38.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
