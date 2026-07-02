"""
Exercise -- Day 10: Concurrency Failure Modes Beyond Deadlock
===============================================================

QUIZ (5 MCQs)
--------------

Q1: What is the key difference between deadlock and livelock?
    a) Deadlock uses more CPU than livelock
    b) In livelock, threads are actively running but making no
       progress; in deadlock, threads are blocked and idle
    c) Livelock only happens with two threads; deadlock can
       happen with any number
    d) Deadlock can be fixed with randomized backoff; livelock cannot

Q2: In the Mars Pathfinder priority inversion incident, what was
    the root cause of the repeated system resets?
    a) A deadlock between the meteorological and bus management threads
    b) A medium-priority thread preempted the low-priority thread
       that held a mutex needed by the high-priority thread,
       causing the high-priority thread to miss its deadline
    c) The high-priority thread had a bug that caused infinite loops
    d) The rover ran out of memory due to a memory leak

Q3: Which technique solves the thundering herd problem when using
    condition variables?
    a) Using notify_all() instead of notify()
    b) Adding more threads to handle the extra wakeups
    c) Using notify() instead of notify_all() so only one
       waiting thread is woken
    d) Removing the condition variable and using busy-waiting

Q4: A readers-writers lock allows unlimited concurrent readers.
    A writer has been waiting for 30 seconds while readers keep
    arriving and reading. What failure mode is this?
    a) Deadlock -- the writer is blocked
    b) Livelock -- the writer keeps retrying
    c) Starvation -- the writer is perpetually denied access
       because new readers keep acquiring the lock
    d) Thundering herd -- too many readers wake up at once

Q5: Three threads (A, B, C) each hold a resource and detect that
    another thread holds what they need. Each releases its resource,
    waits exactly 100ms, and retries. They all retry in perfect
    lockstep. What failure mode is this, and what is the fix?
    a) Deadlock; fix by using RLock
    b) Starvation; fix by adding more resources
    c) Livelock; fix by introducing randomized backoff so threads
       desynchronize
    d) Thundering herd; fix by using notify() instead of notify_all()

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=c, Q5=c


EXERCISES
---------
1. exercise_1_identify_failure_mode()
   Identify which failure mode a given code scenario exhibits.

2. exercise_2_fix_livelock()
   Fix a livelock by adding randomized backoff.

3. exercise_3_fair_readers_writers()
   Implement a fair readers-writers lock that prevents writer starvation.

4. exercise_4_detect_thundering_herd()
   Detect thundering herd by counting spurious wakeups.
"""

import threading
import time
import random


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Identify the Failure Mode
# ---------------------------------------------------------------------------
def exercise_1_identify_failure_mode():
    """
    Read each scenario below and return a dict mapping each scenario
    name to its failure mode.

    Scenario A:
        Thread-1 holds lock_x, waits for lock_y.
        Thread-2 holds lock_y, waits for lock_x.
        Both threads are blocked indefinitely.

    Scenario B:
        Two threads both try to acquire two locks. When either fails
        to get the second lock, it releases the first and retries
        after a fixed 50ms delay. Both threads retry at the same
        cadence and never succeed.

    Scenario C:
        A web server uses notify_all() to wake 100 worker threads
        when a single new connection arrives. 99 threads wake up,
        find no connection available, and go back to sleep.

    Scenario D:
        A database connection pool has 10 connections. A background
        analytics query always grabs 9 connections. Short user
        queries can only ever get 1 connection, and during peak
        load the analytics queries starve user queries entirely.

    TODO:
    Return a dict:
        {
            "scenario_a": "<failure_mode>",
            "scenario_b": "<failure_mode>",
            "scenario_c": "<failure_mode>",
            "scenario_d": "<failure_mode>",
        }
    where <failure_mode> is one of: "deadlock", "livelock",
    "starvation", "thundering_herd"
    """
    # TODO: fill in the failure modes
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Fix a Livelock with Randomized Backoff
# ---------------------------------------------------------------------------
def exercise_2_fix_livelock():
    """
    The code below demonstrates a livelock: two workers each hold one
    resource and try to acquire the other. When they fail, they release
    their resource and retry with a FIXED delay, causing lockstep.

    TODO:
    - Modify the `worker` function so that on retry it uses a RANDOM
      backoff instead of a fixed delay.
    - Use random.uniform(0.005, 0.05) for the backoff duration.
    - Each worker should try at most `max_attempts` times.
    - Return a dict: {"worker_1": attempts_taken, "worker_2": attempts_taken}
      where attempts_taken is the attempt number on which success occurred,
      or -1 if the worker gave up.

    HINT: The only change needed is replacing time.sleep(0.02) with
    time.sleep(random.uniform(0.005, 0.05)).
    """
    resource_a = threading.Lock()
    resource_b = threading.Lock()
    max_attempts = 15
    results = {"worker_1": -1, "worker_2": -1}

    def worker(name, first, second, result_key):
        for attempt in range(1, max_attempts + 1):
            first.acquire()
            time.sleep(0.005)
            if second.acquire(timeout=0.02):
                # Got both resources -- do work
                time.sleep(0.01)
                second.release()
                first.release()
                results[result_key] = attempt
                return
            else:
                first.release()
                # TODO: Replace the fixed delay below with randomized backoff
                #       using random.uniform(0.005, 0.05)
                time.sleep(0.02)  # FIXED delay -- causes lockstep (LIVELOCK)

        results[result_key] = -1

    # TODO: Launch two threads running `worker` with resources in opposite order
    # worker("Worker-1", resource_a, resource_b, "worker_1")
    # worker("Worker-2", resource_b, resource_a, "worker_2")
    # Start them, join them, then return results.

    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Fair Readers-Writers Lock
# ---------------------------------------------------------------------------
class FairReadWriteLock:
    """
    A readers-writers lock that prevents writer starvation.

    Standard behavior:
      - Multiple readers can hold the lock concurrently.
      - A writer needs exclusive access (no readers, no other writers).

    Fairness rule:
      - Once a writer is WAITING, no NEW readers may acquire the lock.
      - Readers already holding the lock continue until they finish.
      - Then the writer gets its turn.

    TODO: Implement the four methods below.

    HINT: You need:
      - self._readers: int -- count of active readers
      - self._writer_active: bool -- True if a writer holds the lock
      - self._writer_waiting: bool -- True if a writer is waiting
      - self._lock: threading.Lock -- protects internal state
      - self._can_read: threading.Condition -- readers wait here
      - self._can_write: threading.Condition -- writers wait here
    """

    def __init__(self):
        # TODO: initialize internal state
        pass

    def acquire_read(self):
        """Acquire read access. Block if a writer is active OR waiting."""
        # TODO
        pass

    def release_read(self):
        """Release read access. If no readers left and a writer waits, wake it."""
        # TODO
        pass

    def acquire_write(self):
        """Acquire exclusive write access. Block while readers or writers are active."""
        # TODO
        pass

    def release_write(self):
        """Release write access. Wake waiting readers (and possibly a writer)."""
        # TODO
        pass


def exercise_3_fair_readers_writers():
    """
    TODO:
    - Create a FairReadWriteLock.
    - Start 4 reader threads that each read 10 times (short sleep per read).
    - After a small delay, start 1 writer thread.
    - The writer should acquire write access within a reasonable time
      (< 2 seconds), proving it is NOT starved.
    - Return a dict:
        {
            "total_reads": int,     # total reads completed
            "writer_completed": bool,
            "writer_wait_time": float,  # seconds the writer waited
        }
    """
    # TODO
    pass


# ---------------------------------------------------------------------------
# Exercise 4 -- Detect Thundering Herd
# ---------------------------------------------------------------------------
def exercise_4_detect_thundering_herd():
    """
    TODO:
    - Create 10 consumer threads waiting on a Condition variable for
      items in a shared queue.
    - A producer adds 1 item and calls notify_all() to wake everyone.
    - Each consumer that wakes up should increment a shared `wakeup_count`.
    - Each consumer that actually gets an item should increment
      `useful_wakeup_count`.
    - A consumer that wakes up but finds the queue empty has experienced
      a "spurious" wakeup (from the herd's perspective).
    - Return a dict:
        {
            "total_wakeups": int,
            "useful_wakeups": int,
            "spurious_wakeups": int,  # total - useful
            "herd_detected": bool,    # True if spurious > 0
        }

    HINT: Protect the counters with a separate lock (not the Condition's
    lock) to avoid measurement interference.
    """
    # TODO
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_identify_failure_mode():
    result = {
        "scenario_a": "deadlock",
        "scenario_b": "livelock",
        "scenario_c": "thundering_herd",
        "scenario_d": "starvation",
    }
    print("[Solution 1] Failure mode identification:")
    for scenario, mode in result.items():
        print(f"    {scenario}: {mode}")
    return result


def solution_2_fix_livelock():
    resource_a = threading.Lock()
    resource_b = threading.Lock()
    max_attempts = 15
    results = {"worker_1": -1, "worker_2": -1}

    def worker(name, first, second, result_key):
        for attempt in range(1, max_attempts + 1):
            first.acquire()
            time.sleep(0.005)
            if second.acquire(timeout=0.02):
                time.sleep(0.01)
                second.release()
                first.release()
                results[result_key] = attempt
                print(f"    {name}: succeeded on attempt {attempt}")
                return
            else:
                first.release()
                backoff = random.uniform(0.005, 0.05)  # RANDOMIZED backoff
                time.sleep(backoff)
        results[result_key] = -1
        print(f"    {name}: gave up")

    t1 = threading.Thread(target=worker, args=("Worker-1", resource_a, resource_b, "worker_1"))
    t2 = threading.Thread(target=worker, args=("Worker-2", resource_b, resource_a, "worker_2"))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    print(f"[Solution 2] Results: {results}")
    return results


class SolutionFairReadWriteLock:
    """Fair readers-writers lock: once a writer waits, new readers block."""

    def __init__(self):
        self._readers = 0
        self._writer_active = False
        self._writer_waiting = False
        self._lock = threading.Lock()
        self._can_read = threading.Condition(self._lock)
        self._can_write = threading.Condition(self._lock)

    def acquire_read(self):
        with self._can_read:
            while self._writer_active or self._writer_waiting:
                self._can_read.wait()
            self._readers += 1

    def release_read(self):
        with self._can_write:
            self._readers -= 1
            if self._readers == 0:
                self._can_write.notify()

    def acquire_write(self):
        with self._can_write:
            self._writer_waiting = True
            while self._readers > 0 or self._writer_active:
                self._can_write.wait()
            self._writer_waiting = False
            self._writer_active = True

    def release_write(self):
        with self._can_read:
            self._writer_active = False
            self._can_read.notify_all()


def solution_3_fair_readers_writers():
    rw_lock = SolutionFairReadWriteLock()
    total_reads = {"count": 0}
    reads_lock = threading.Lock()
    writer_result = {"completed": False, "wait_time": 0.0}
    stop_readers = threading.Event()

    def reader(reader_id):
        for _ in range(10):
            if stop_readers.is_set():
                break
            rw_lock.acquire_read()
            time.sleep(random.uniform(0.002, 0.008))
            with reads_lock:
                total_reads["count"] += 1
            rw_lock.release_read()
            time.sleep(0.001)

    def writer():
        time.sleep(0.03)  # let readers start
        start = time.monotonic()
        rw_lock.acquire_write()
        wait_time = time.monotonic() - start
        writer_result["wait_time"] = wait_time
        print(f"    Writer: acquired lock after {wait_time:.3f}s")
        time.sleep(0.02)  # simulate write
        rw_lock.release_write()
        writer_result["completed"] = True

    reader_threads = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
    for t in reader_threads:
        t.start()

    writer_thread = threading.Thread(target=writer)
    writer_thread.start()
    writer_thread.join(timeout=5)

    stop_readers.set()
    for t in reader_threads:
        t.join(timeout=3)

    result = {
        "total_reads": total_reads["count"],
        "writer_completed": writer_result["completed"],
        "writer_wait_time": writer_result["wait_time"],
    }
    print(f"[Solution 3] {result}")
    return result


def solution_4_detect_thundering_herd():
    queue = []
    cond = threading.Condition()
    stats_lock = threading.Lock()
    stats = {"wakeups": 0, "useful": 0}
    num_consumers = 10

    def consumer(consumer_id):
        with cond:
            cond.wait()   # wait for notification -- NO while loop so we
                          # count every wakeup, not just the successful one
        # We are now outside the Condition -- count this wakeup
        with stats_lock:
            stats["wakeups"] += 1
        # Try to get an item from the queue (under its own lock)
        with cond:
            if queue:
                queue.pop(0)
                with stats_lock:
                    stats["useful"] += 1

    threads = []
    for i in range(num_consumers):
        t = threading.Thread(target=consumer, args=(i,))
        threads.append(t)
        t.start()

    time.sleep(0.1)  # let all consumers enter cond.wait()

    with cond:
        queue.append("single-item")
        cond.notify_all()  # THUNDERING HERD -- wake all 10

    for t in threads:
        t.join(timeout=3)

    result = {
        "total_wakeups": stats["wakeups"],
        "useful_wakeups": stats["useful"],
        "spurious_wakeups": stats["wakeups"] - stats["useful"],
        "herd_detected": (stats["wakeups"] - stats["useful"]) > 0,
    }
    print(f"[Solution 4] {result}")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 66 EXERCISES: FAILURE MODES BEYOND DEADLOCK")
    print("=" * 60)

    # Exercise 1
    print("\n--- Exercise 1: Identify the Failure Mode ---")
    r1 = solution_1_identify_failure_mode()
    assert r1["scenario_a"] == "deadlock"
    assert r1["scenario_b"] == "livelock"
    assert r1["scenario_c"] == "thundering_herd"
    assert r1["scenario_d"] == "starvation"
    print("  PASSED")

    # Exercise 2
    print("\n--- Exercise 2: Fix Livelock with Randomized Backoff ---")
    r2 = solution_2_fix_livelock()
    assert r2["worker_1"] > 0 or r2["worker_2"] > 0, (
        "At least one worker should succeed with randomized backoff"
    )
    print("  PASSED")

    # Exercise 3
    print("\n--- Exercise 3: Fair Readers-Writers Lock ---")
    r3 = solution_3_fair_readers_writers()
    assert r3["writer_completed"], "Writer should have completed (not starved)"
    assert r3["writer_wait_time"] < 2.0, (
        f"Writer waited too long: {r3['writer_wait_time']:.3f}s"
    )
    print("  PASSED")

    # Exercise 4
    print("\n--- Exercise 4: Detect Thundering Herd ---")
    r4 = solution_4_detect_thundering_herd()
    assert r4["useful_wakeups"] == 1, (
        f"Only 1 useful wakeup expected, got {r4['useful_wakeups']}"
    )
    assert r4["herd_detected"], "Thundering herd should be detected"
    print("  PASSED")

    print("\n" + "=" * 60)
    print("  ALL EXERCISES PASSED")
    print("=" * 60 + "\n")
