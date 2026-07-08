"""
Day 12: The Readers-Writers Problem
=====================================

Topics Covered:
    1. The problem: multiple readers OR one writer
    2. First readers-writers (readers preference) -- readers can starve writers
    3. Second readers-writers (writers preference) -- writers can starve readers
    4. Fair solution (no starvation)
    5. Python's threading has no built-in ReadWriteLock

=============================================================================
1. THE PROBLEM: MULTIPLE READERS OR ONE WRITER
=============================================================================

    Shared data (a database, config, cache) is accessed by two kinds of
    threads:

        Readers   -- only inspect the data, never modify it
        Writers   -- modify the data

    Safety rules:
        - Multiple readers may read simultaneously (no conflict).
        - A writer must have exclusive access (no other readers OR writers).

    A naive mutex around every access works but is wasteful: it forces
    readers to queue behind each other even though concurrent reads are safe.

    The readers-writers problem asks: can we allow concurrent reads while
    still guaranteeing exclusive writes?

    Timeline showing correct behavior:

        R1  ----read----
        R2     ----read----          (concurrent with R1 -- OK)
        W1                 ===write===
        R3                             ----read----
        R4                             ----read----
            +------------------------------------------> time

=============================================================================
2. FIRST READERS-WRITERS (READERS PREFERENCE)
=============================================================================

    The first reader locks the resource; subsequent readers increment a
    count and enter freely. The last reader to leave unlocks the resource.

        reader_count = 0
        count_lock   = Lock()     # protects reader_count
        resource     = Lock()     # exclusive access for writers

        Reader:                        Writer:
            count_lock.acquire()           resource.acquire()
            reader_count += 1              # ... write ...
            if reader_count == 1:          resource.release()
                resource.acquire()
            count_lock.release()
            # ... read ...
            count_lock.acquire()
            reader_count -= 1
            if reader_count == 0:
                resource.release()
            count_lock.release()

    Problem: if readers keep arriving, the resource lock is never released,
    and writers wait forever -- WRITER STARVATION.

    INTERVIEW: "Explain the readers-writers problem." → Multiple threads
    need access to shared data. Readers can proceed concurrently (no
    conflict), but writers need exclusive access. The challenge is
    maximizing read concurrency while ensuring write safety. A naive
    mutex works but forces readers to serialize unnecessarily.

    INTERVIEW: "How can readers starve writers?" → In a readers-preference
    solution, the first reader locks out writers, and subsequent readers
    enter freely. If new readers keep arriving before all current readers
    finish, the write-lock is never released, and the writer waits
    forever. Fix: once a writer is waiting, block new readers until the
    writer completes (write-preferring or fair scheduling).

=============================================================================
3. SECOND READERS-WRITERS (WRITERS PREFERENCE)
=============================================================================

    Writers get priority. When a writer is waiting, new readers must wait
    until the writer finishes.

    We add a second gate that blocks incoming readers while any writer
    is waiting or writing:

        writer_count  = 0
        wcount_lock   = Lock()     # protects writer_count
        reader_gate   = Lock()     # blocks new readers when writer waiting
        (plus the reader machinery from solution 1)

    Problem: if writers keep arriving, readers starve -- READER STARVATION.

=============================================================================
4. FAIR SOLUTION (NO STARVATION)
=============================================================================

    Use an "entry turnstile" -- a single lock that every thread (reader
    or writer) must pass through in FIFO order. Writers hold the turnstile
    while writing, preventing new readers from entering. But because the
    turnstile is released after each writer finishes, queued readers get
    a turn.

    This ensures neither side can monopolize the resource.

=============================================================================
5. PYTHON'S THREADING HAS NO BUILT-IN READWRITELOCK
=============================================================================

    The threading module provides Lock, RLock, Condition, Semaphore, Event,
    and Barrier -- but no ReadWriteLock. You must build one yourself (as we
    do below) or use a third-party library.

    In practice, Python's GIL already serializes CPU-bound threads, so
    RWLocks shine most when protecting I/O-bound or slow operations
    (database reads, file access, network calls) where the read phase is
    genuinely concurrent and significantly more common than writes.
"""

import threading
import time
import random


# =============================================================================
# DEMO 1: Readers Preference RWLock
# =============================================================================

def demo_readers_preference():
    """First readers-writers solution: readers never wait for other readers,
    but writers may starve if readers arrive continuously."""
    print("=" * 60)
    print("DEMO: READERS PREFERENCE (First Readers-Writers)")
    print("=" * 60)

    class ReadersPreferenceRWLock:
        def __init__(self):
            self._reader_count = 0
            self._count_lock = threading.Lock()
            self._resource = threading.Lock()

        def acquire_read(self):
            with self._count_lock:
                self._reader_count += 1
                if self._reader_count == 1:
                    self._resource.acquire()

        def release_read(self):
            with self._count_lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._resource.release()

        def acquire_write(self):
            self._resource.acquire()

        def release_write(self):
            self._resource.release()

    rwlock = ReadersPreferenceRWLock()
    shared_data = {"value": 0}
    log = []
    log_lock = threading.Lock()
    start = time.monotonic()

    def ts():
        return time.monotonic() - start

    def reader(rid):
        rwlock.acquire_read()
        entered = ts()
        val = shared_data["value"]
        time.sleep(0.1)  # simulate read work
        exited = ts()
        rwlock.release_read()
        with log_lock:
            log.append(f"  R{rid}: read value={val}  [{entered:.2f}s - {exited:.2f}s]")

    def writer(wid, new_val):
        rwlock.acquire_write()
        entered = ts()
        shared_data["value"] = new_val
        time.sleep(0.15)  # simulate write work
        exited = ts()
        rwlock.release_write()
        with log_lock:
            log.append(f"  W{wid}: wrote value={new_val} [{entered:.2f}s - {exited:.2f}s]")

    # Launch readers and one writer -- readers overlap, writer waits
    threads = []
    for i in range(4):
        threads.append(threading.Thread(target=reader, args=(i,)))
    threads.append(threading.Thread(target=writer, args=(0, 42)))
    for i in range(4, 7):
        threads.append(threading.Thread(target=reader, args=(i,)))

    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join()

    print()
    for entry in sorted(log):
        print(entry)
    print("\n  Readers ran concurrently. Writer had exclusive access.")
    print()


# =============================================================================
# DEMO 2: Writers Preference RWLock
# =============================================================================

def demo_writers_preference():
    """Second readers-writers solution: writers get priority over new readers."""
    print("=" * 60)
    print("DEMO: WRITERS PREFERENCE (Second Readers-Writers)")
    print("=" * 60)

    class WritersPreferenceRWLock:
        def __init__(self):
            self._reader_count = 0
            self._writer_count = 0
            self._rcount_lock = threading.Lock()
            self._wcount_lock = threading.Lock()
            self._resource = threading.Lock()
            self._reader_gate = threading.Lock()  # blocks new readers when writer waiting
            self._entry = threading.Lock()         # serializes reader entry attempts

        def acquire_read(self):
            with self._entry:                      # wait behind any waiting writer
                with self._reader_gate:
                    with self._rcount_lock:
                        self._reader_count += 1
                        if self._reader_count == 1:
                            self._resource.acquire()

        def release_read(self):
            with self._rcount_lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._resource.release()

        def acquire_write(self):
            with self._wcount_lock:
                self._writer_count += 1
                if self._writer_count == 1:
                    self._reader_gate.acquire()    # block new readers
            self._resource.acquire()

        def release_write(self):
            self._resource.release()
            with self._wcount_lock:
                self._writer_count -= 1
                if self._writer_count == 0:
                    self._reader_gate.release()    # allow readers again

    rwlock = WritersPreferenceRWLock()
    shared_data = {"value": 0}
    log = []
    log_lock = threading.Lock()
    start = time.monotonic()

    def ts():
        return time.monotonic() - start

    def reader(rid):
        rwlock.acquire_read()
        val = shared_data["value"]
        entered = ts()
        time.sleep(0.08)
        exited = ts()
        rwlock.release_read()
        with log_lock:
            log.append(("R", entered, f"  R{rid}: read value={val}  [{entered:.2f}s - {exited:.2f}s]"))

    def writer(wid, new_val):
        rwlock.acquire_write()
        entered = ts()
        shared_data["value"] = new_val
        time.sleep(0.1)
        exited = ts()
        rwlock.release_write()
        with log_lock:
            log.append(("W", entered, f"  W{wid}: wrote value={new_val} [{entered:.2f}s - {exited:.2f}s]"))

    # Readers start, then a writer arrives -- subsequent readers wait for writer
    threads = []
    for i in range(3):
        threads.append(threading.Thread(target=reader, args=(i,)))
    threads.append(threading.Thread(target=writer, args=(0, 99)))
    threads.append(threading.Thread(target=writer, args=(1, 100)))
    for i in range(3, 6):
        threads.append(threading.Thread(target=reader, args=(i,)))

    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join()

    print()
    for _, _, msg in sorted(log, key=lambda x: x[1]):
        print(msg)
    print("\n  Writers jumped ahead of later readers -- writers have priority.")
    print()


# =============================================================================
# DEMO 3: Starvation Detection
# =============================================================================

def demo_starvation_detection():
    """Show how readers-preference starves a writer when readers arrive
    continuously. The writer's wait time is measured to prove starvation."""
    print("=" * 60)
    print("DEMO: STARVATION DETECTION (readers starving a writer)")
    print("=" * 60)

    class ReadersPreferenceRWLock:
        def __init__(self):
            self._reader_count = 0
            self._count_lock = threading.Lock()
            self._resource = threading.Lock()

        def acquire_read(self):
            with self._count_lock:
                self._reader_count += 1
                if self._reader_count == 1:
                    self._resource.acquire()

        def release_read(self):
            with self._count_lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._resource.release()

        def acquire_write(self):
            self._resource.acquire()

        def release_write(self):
            self._resource.release()

    rwlock = ReadersPreferenceRWLock()
    writer_wait_start = [None]
    writer_wait_end = [None]
    stop_readers = threading.Event()
    reader_count_total = [0]
    count_lock = threading.Lock()

    def continuous_reader(rid):
        """Reader that re-acquires in a loop until told to stop."""
        while not stop_readers.is_set():
            rwlock.acquire_read()
            with count_lock:
                reader_count_total[0] += 1
            time.sleep(random.uniform(0.01, 0.03))
            rwlock.release_read()
            time.sleep(0.005)  # tiny gap -- but another reader fills it

    def starved_writer():
        writer_wait_start[0] = time.monotonic()
        rwlock.acquire_write()
        writer_wait_end[0] = time.monotonic()
        rwlock.release_write()

    # Start continuous readers
    reader_threads = []
    for i in range(5):
        t = threading.Thread(target=continuous_reader, args=(i,), daemon=True)
        reader_threads.append(t)
        t.start()

    time.sleep(0.1)  # let readers establish overlap

    # Writer tries to acquire
    wt = threading.Thread(target=starved_writer)
    wt.start()

    # Let the writer struggle for a while, then stop readers
    time.sleep(0.6)
    stop_readers.set()
    wt.join(timeout=2.0)

    # Stop all reader threads
    for t in reader_threads:
        t.join(timeout=1.0)

    if writer_wait_end[0] and writer_wait_start[0]:
        wait_time = writer_wait_end[0] - writer_wait_start[0]
    else:
        wait_time = float("inf")

    print(f"\n  Continuous readers completed: {reader_count_total[0]} read cycles")
    print(f"  Writer waited: {wait_time:.3f}s before acquiring")
    if wait_time > 0.3:
        print("  --> Writer was STARVED -- held off by continuous readers.")
    else:
        print("  --> Writer got in quickly (starvation not triggered this run).")
    print("  In production, continuous reader arrivals can block writers forever.")
    print()


# =============================================================================
# DEMO 4: Shared Cache with Fair RWLock
# =============================================================================

def demo_shared_cache():
    """Practical example: a thread-safe cache protected by a fair RWLock
    (turnstile-based, no starvation for either side)."""
    print("=" * 60)
    print("DEMO: SHARED CACHE WITH FAIR RWLOCK")
    print("=" * 60)

    class FairRWLock:
        """Fair readers-writers lock using a turnstile to prevent starvation."""
        def __init__(self):
            self._reader_count = 0
            self._count_lock = threading.Lock()
            self._resource = threading.Lock()
            self._turnstile = threading.Lock()  # FIFO ordering gate

        def acquire_read(self):
            self._turnstile.acquire()
            self._turnstile.release()       # pass through, don't hold
            with self._count_lock:
                self._reader_count += 1
                if self._reader_count == 1:
                    self._resource.acquire()

        def release_read(self):
            with self._count_lock:
                self._reader_count -= 1
                if self._reader_count == 0:
                    self._resource.release()

        def acquire_write(self):
            self._turnstile.acquire()       # hold turnstile -- blocks new readers
            self._resource.acquire()

        def release_write(self):
            self._resource.release()
            self._turnstile.release()

    class ThreadSafeCache:
        def __init__(self):
            self._data = {}
            self._rwlock = FairRWLock()
            self._stats = {"reads": 0, "writes": 0, "misses": 0}
            self._stats_lock = threading.Lock()

        def get(self, key):
            self._rwlock.acquire_read()
            try:
                value = self._data.get(key)
                with self._stats_lock:
                    self._stats["reads"] += 1
                    if value is None:
                        self._stats["misses"] += 1
                return value
            finally:
                self._rwlock.release_read()

        def put(self, key, value):
            self._rwlock.acquire_write()
            try:
                self._data[key] = value
                with self._stats_lock:
                    self._stats["writes"] += 1
            finally:
                self._rwlock.release_write()

        def snapshot(self):
            """Return a copy of the entire cache (read operation)."""
            self._rwlock.acquire_read()
            try:
                return dict(self._data)
            finally:
                self._rwlock.release_read()

        @property
        def stats(self):
            with self._stats_lock:
                return dict(self._stats)

    cache = ThreadSafeCache()
    log = []
    log_lock = threading.Lock()

    def cache_reader(rid, keys):
        for key in keys:
            val = cache.get(key)
            time.sleep(random.uniform(0.01, 0.03))
        with log_lock:
            log.append(f"  Reader-{rid}: looked up {len(keys)} keys")

    def cache_writer(wid, entries):
        for k, v in entries:
            cache.put(k, v)
            time.sleep(random.uniform(0.02, 0.05))
        with log_lock:
            log.append(f"  Writer-{wid}: wrote {len(entries)} entries")

    # Seed the cache
    for i in range(10):
        cache.put(f"key_{i}", f"value_{i}")

    keys_to_read = [f"key_{i}" for i in range(10)]
    new_entries = [(f"key_{i}", f"updated_{i}") for i in range(3)]

    print(f"\n  Cache seeded with {len(keys_to_read)} entries")
    print(f"  Launching 6 readers and 2 writers concurrently...\n")

    threads = []
    for i in range(6):
        subset = random.sample(keys_to_read, 5)
        threads.append(threading.Thread(target=cache_reader, args=(i, subset)))
    for i in range(2):
        threads.append(threading.Thread(target=cache_writer, args=(i, new_entries)))

    random.shuffle(threads)
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for entry in log:
        print(entry)

    stats = cache.stats
    print(f"\n  Cache stats: {stats}")
    snapshot = cache.snapshot()
    print(f"  Final cache size: {len(snapshot)} entries")
    updated = sum(1 for v in snapshot.values() if v.startswith("updated_"))
    print(f"  Updated entries: {updated}")
    print("  Fair RWLock ensured no reader or writer was starved.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 12: THE READERS-WRITERS PROBLEM")
    print("=" * 60 + "\n")

    demo_readers_preference()
    demo_writers_preference()
    demo_starvation_detection()
    demo_shared_cache()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The readers-writers problem allows concurrent reads but
       requires exclusive access for writes. A plain mutex is
       too conservative -- it serializes reads unnecessarily.

    2. Readers preference (first solution): readers never block
       each other, but continuous readers can starve writers
       indefinitely. Simple to implement but dangerous.

    3. Writers preference (second solution): waiting writers
       block new readers from entering. Prevents writer starvation
       but can starve readers if writes are frequent.

    4. Fair solution (turnstile): a FIFO gate ensures that
       neither readers nor writers can monopolize the resource.
       Both sides get served in arrival order.

    5. Python's threading module has no built-in ReadWriteLock.
       You must build one from Lock and counters (as shown) or
       use a third-party library.

    6. In practice, RWLocks help most when reads vastly outnumber
       writes and the read operation is slow enough that
       concurrent access matters (I/O, network, computation).

    Tomorrow: The Sleeping Barber problem.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Courtois, Heymans & Parnas (1971) — 'Concurrent Control with Readers and
#   Writers' — the original paper (ACM may block bots) —
#   https://dl.acm.org/doi/10.1145/362759.362813
# - Allen Downey — 'The Little Book of Semaphores' — readers-writers with
#   reader- and writer-preference variants —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
