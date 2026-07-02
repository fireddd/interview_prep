"""
Exercise -- Day 12: Readers-Writers
====================================

QUIZ (5 MCQs)
--------------

Q1: In the readers-writers problem, what kind of access do readers
    require?
    a) Exclusive access -- only one reader at a time
    b) Shared access -- multiple readers may proceed concurrently
    c) Write access disguised as read access
    d) No synchronization at all

Q2: What is "writer starvation" in the readers-preference variant?
    a) Writers consume too much memory
    b) Writers finish too quickly to be observed
    c) A steady stream of readers can postpone writers indefinitely
    d) Writers are killed by the OS scheduler

Q3: Which of the following best describes an RWLock (ReadWriteLock)?
    a) A lock that only supports read operations
    b) A lock that allows either multiple concurrent readers OR a
       single exclusive writer, but not both at the same time
    c) Two independent mutexes, one for reads and one for writes
    d) A lock that converts reads into writes automatically

Q4: In the writers-preference variant, what happens when a writer is
    waiting?
    a) All current readers are forcibly interrupted
    b) New readers are blocked until the waiting writer finishes
    c) Readers and writers proceed in FIFO order
    d) The writer is demoted to a reader

Q5: Why can't a simple mutex replace an RWLock in a read-heavy
    workload?
    a) A mutex does not support reentrancy
    b) A mutex serialises all readers, eliminating the concurrency
       benefit when reads vastly outnumber writes
    c) A mutex cannot protect shared data
    d) A mutex is slower than an RWLock in all cases

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. exercise_1_basic_rwlock()
   Implement a ReadWriteLock class from scratch using threading
   primitives. It must support acquire_read / release_read and
   acquire_write / release_write. Multiple readers may hold the
   lock concurrently, but a writer must have exclusive access.

2. exercise_2_concurrent_dictionary()
   Build a thread-safe ConcurrentDict that uses a ReadWriteLock so
   that get() operations run concurrently while set() and delete()
   operations hold exclusive access.

3. exercise_3_starvation_test()
   Demonstrate writer starvation under readers-preference: launch
   a continuous stream of readers and a single writer, and show that
   the writer waits an unreasonably long time compared to readers.
"""

import threading
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Basic ReadWriteLock
# ---------------------------------------------------------------------------
class ReadWriteLock:
    """
    TODO:
    Implement a readers-preference ReadWriteLock.

    __init__(self):
        - Initialise internal state: a reader count, a Lock to guard
          the count, and a Lock (or Event/Condition) for writer
          exclusion.

    acquire_read(self):
        - Increment the reader count.
        - If this is the first reader, acquire the writer-exclusion
          lock so that writers are blocked.

    release_read(self):
        - Decrement the reader count.
        - If no readers remain, release the writer-exclusion lock.

    acquire_write(self):
        - Acquire the writer-exclusion lock (blocks until all readers
          and other writers are done).

    release_write(self):
        - Release the writer-exclusion lock.
    """

    def __init__(self):
        pass

    def acquire_read(self):
        pass

    def release_read(self):
        pass

    def acquire_write(self):
        pass

    def release_write(self):
        pass


def exercise_1_basic_rwlock():
    """
    TODO:
    - Instantiate your ReadWriteLock.
    - Launch 5 reader threads and 2 writer threads.
    - Readers: acquire_read, sleep briefly, record that they were
      active (use a shared list + Lock), release_read.
    - Writers: acquire_write, sleep briefly, record that they were
      active, release_write.
    - Track peak concurrent readers (should be > 1 if readers truly
      overlap) and verify that writers never overlap with anyone.
    - Return (peak_readers, total_readers, total_writers).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Concurrent Dictionary
# ---------------------------------------------------------------------------
class ConcurrentDict:
    """
    TODO:
    A thread-safe dictionary backed by a ReadWriteLock.

    __init__(self):
        - Create an internal dict and a ReadWriteLock.

    get(self, key, default=None):
        - Acquire a read lock, look up the key, release, return value.

    set(self, key, value):
        - Acquire a write lock, set the key, release.

    delete(self, key):
        - Acquire a write lock, delete the key (ignore if missing),
          release.

    keys(self):
        - Acquire a read lock, return a list of current keys, release.
    """

    def __init__(self):
        pass

    def get(self, key, default=None):
        pass

    def set(self, key, value):
        pass

    def delete(self, key):
        pass

    def keys(self):
        pass


def exercise_2_concurrent_dictionary():
    """
    TODO:
    - Create a ConcurrentDict.
    - Launch 5 writer threads that each set("key_<id>", <id>).
    - Launch 10 reader threads that each call get("key_0") and
      keys(), recording results.
    - Join all threads.
    - Verify final keys() contains "key_0" .. "key_4".
    - Return sorted(final_keys).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Writer Starvation Demonstration
# ---------------------------------------------------------------------------
def exercise_3_starvation_test():
    """
    TODO:
    Demonstrate writer starvation under readers-preference.

    - Use a readers-preference ReadWriteLock (the one you built).
    - Create a stop event (threading.Event) to coordinate shutdown.
    - Launch 4 reader threads.  Each reader loops continuously:
        acquire_read, sleep(0.005), release_read, repeat -- until the
        stop event is set.
    - After readers are running, record start_time and launch 1 writer
      thread that does: acquire_write, record the wait duration,
      release_write.
    - Set the stop event after a timeout (e.g. 0.5 s) so readers
      eventually stop, allowing the writer through.
    - Join all threads.
    - The writer's wait time should be close to the timeout value,
      showing it was starved while readers kept cycling.
    - Return writer_wait_time (a float in seconds).
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolutionReadWriteLock:
    """Readers-preference ReadWriteLock."""

    def __init__(self):
        self._readers = 0
        self._readers_lock = threading.Lock()
        self._writers_lock = threading.Lock()

    def acquire_read(self):
        with self._readers_lock:
            self._readers += 1
            if self._readers == 1:
                self._writers_lock.acquire()

    def release_read(self):
        with self._readers_lock:
            self._readers -= 1
            if self._readers == 0:
                self._writers_lock.release()

    def acquire_write(self):
        self._writers_lock.acquire()

    def release_write(self):
        self._writers_lock.release()


def solution_1_basic_rwlock():
    rwlock = SolutionReadWriteLock()
    lock = threading.Lock()
    active_readers = 0
    peak_readers = 0
    reader_count = 0
    writer_count = 0

    def reader(reader_id):
        nonlocal active_readers, peak_readers, reader_count
        rwlock.acquire_read()
        try:
            with lock:
                active_readers += 1
                if active_readers > peak_readers:
                    peak_readers = active_readers
                reader_count += 1
            time.sleep(0.05)
        finally:
            with lock:
                active_readers -= 1
            rwlock.release_read()

    def writer(writer_id):
        nonlocal writer_count
        rwlock.acquire_write()
        try:
            with lock:
                writer_count += 1
                assert active_readers == 0, "Writer active while readers present!"
            time.sleep(0.03)
        finally:
            rwlock.release_write()

    threads = []
    for i in range(5):
        threads.append(threading.Thread(target=reader, args=(i,)))
    for i in range(2):
        threads.append(threading.Thread(target=writer, args=(i,)))

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert peak_readers > 1, f"Expected concurrent readers, peak was {peak_readers}"
    assert reader_count == 5
    assert writer_count == 2
    print(f"[Solution 1] peak_readers={peak_readers}, "
          f"total_readers={reader_count}, total_writers={writer_count}")
    return (peak_readers, reader_count, writer_count)


class SolutionConcurrentDict:
    """Thread-safe dictionary backed by an RWLock."""

    def __init__(self):
        self._data = {}
        self._rwlock = SolutionReadWriteLock()

    def get(self, key, default=None):
        self._rwlock.acquire_read()
        try:
            return self._data.get(key, default)
        finally:
            self._rwlock.release_read()

    def set(self, key, value):
        self._rwlock.acquire_write()
        try:
            self._data[key] = value
        finally:
            self._rwlock.release_write()

    def delete(self, key):
        self._rwlock.acquire_write()
        try:
            self._data.pop(key, None)
        finally:
            self._rwlock.release_write()

    def keys(self):
        self._rwlock.acquire_read()
        try:
            return list(self._data.keys())
        finally:
            self._rwlock.release_read()


def solution_2_concurrent_dictionary():
    cd = SolutionConcurrentDict()
    read_results = []
    results_lock = threading.Lock()

    def writer_fn(wid):
        cd.set(f"key_{wid}", wid)

    def reader_fn(rid):
        val = cd.get("key_0")
        keys = cd.keys()
        with results_lock:
            read_results.append((rid, val, keys))

    writers = [threading.Thread(target=writer_fn, args=(i,)) for i in range(5)]
    for w in writers:
        w.start()
    for w in writers:
        w.join()

    readers = [threading.Thread(target=reader_fn, args=(i,)) for i in range(10)]
    for r in readers:
        r.start()
    for r in readers:
        r.join()

    final_keys = sorted(cd.keys())
    expected = [f"key_{i}" for i in range(5)]
    assert final_keys == expected, f"Expected {expected}, got {final_keys}"
    print(f"[Solution 2] final keys: {final_keys}")
    return final_keys


def solution_3_starvation_test():
    rwlock = SolutionReadWriteLock()
    stop = threading.Event()
    writer_wait = None
    writer_done = threading.Event()

    def reader_loop(rid):
        while not stop.is_set():
            rwlock.acquire_read()
            try:
                time.sleep(0.005)
            finally:
                rwlock.release_read()

    def writer_fn():
        nonlocal writer_wait
        start = time.monotonic()
        rwlock.acquire_write()
        writer_wait = time.monotonic() - start
        rwlock.release_write()
        writer_done.set()

    readers = [threading.Thread(target=reader_loop, args=(i,), daemon=True)
               for i in range(4)]
    for r in readers:
        r.start()

    time.sleep(0.02)  # let readers establish a steady stream

    w = threading.Thread(target=writer_fn)
    w.start()

    # Give the writer a chance -- it will be starved
    timeout = 0.5
    writer_done.wait(timeout=timeout)

    if not writer_done.is_set():
        # Writer is still blocked -- starvation confirmed. Signal stop.
        stop.set()
        w.join(timeout=2.0)
    else:
        stop.set()

    for r in readers:
        r.join(timeout=2.0)

    if writer_wait is None:
        writer_wait = timeout  # writer never got through within timeout

    print(f"[Solution 3] writer wait time: {writer_wait:.4f}s "
          f"(starvation {'demonstrated' if writer_wait >= 0.1 else 'not clear'})")
    return writer_wait


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 10 Exercises -- Readers-Writers")
    print("=" * 60)

    print("\n--- Solution 1: Basic ReadWriteLock ---")
    solution_1_basic_rwlock()

    print("\n--- Solution 2: Concurrent Dictionary ---")
    solution_2_concurrent_dictionary()

    print("\n--- Solution 3: Writer Starvation ---")
    wait = solution_3_starvation_test()
    if wait >= 0.1:
        print("    Writer was starved as expected under readers-preference.")
    else:
        print("    Writer was not noticeably starved (timing dependent).")

    print("\nAll solutions passed.")
