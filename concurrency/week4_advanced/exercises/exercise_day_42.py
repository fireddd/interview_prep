"""
Exercise --- Day 42: Comprehensive Review
==========================================
Final review covering all 4 weeks: threads, locks, processes,
pools, asyncio, queues, patterns, and choosing the right model.

INSTRUCTIONS:
  1. Answer the 10 multiple-choice questions (QUIZ).
  2. Complete the three exercises.
  3. Check your work against the solutions at the bottom.
"""

import threading
import asyncio
import time
import queue
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ --- 10 Multiple-Choice Questions (all 4 weeks)
# ============================================================
QUIZ = """
Q1: Which statement about the GIL is correct?
    a) It prevents all parallelism   b) Only one thread runs bytecode at a time
    c) It is released for CPU work   d) It does not exist in CPython       -> b

Q2: Primary risk of a bare lock (no context manager)?
    a) Lock never acquired   b) Program runs slower
    c) Lock not released on exception   d) Other threads cannot see it     -> c

Q3: Best model for CPU-bound number crunching?
    a) threading   b) asyncio   c) multiprocessing   d) threading.Timer   -> c

Q4: What does 'await asyncio.gather(*coros)' do?
    a) Runs sequentially   b) Runs concurrently, waits for all
    c) Cancels all          d) Starts OS threads                          -> b

Q5: A threading.Event is useful for?
    a) Sorting data   b) Signaling threads that a condition occurred
    c) Replacing locks d) Running timers                                  -> b

Q6: TRUE about multiprocessing.Queue?
    a) Shares memory directly   b) Uses pickle to serialize
    c) Holds only integers      d) Not process-safe                       -> b

Q7: Daemon thread still running when main exits?
    a) Main waits forever   b) Daemon is killed at exit
    c) RuntimeError raised  d) Becomes non-daemon                         -> b

Q8: What prevents consumer busy-waiting on empty queue?
    a) time.sleep(0) loop   b) Blocking queue.Queue.get()
    c) Daemon flag           d) Global boolean flag                       -> b

Q9: asyncio.wait(FIRST_COMPLETED) vs gather?
    a) gather is slower   b) wait returns when any one task finishes
    c) wait rejects coros d) Identical behavior                           -> b

Q10: Which approach avoids shared mutable state in a pipeline?
     a) Global vars + one lock   b) Immutable data through queues
     c) All threads write one list d) Disabling the GIL                   -> b
"""

# ============================================================
# EXERCISE 1 --- Choose the Right Concurrency Model
# ============================================================
# For each scenario, pick: "threading", "multiprocessing", or "asyncio".
#   A) Downloading 100 web pages from different URLs.
#   B) Computing SHA-256 hashes for 10,000 large files in parallel.
#   C) A chat server handling 5,000 simultaneous WebSocket connections.
#   D) Resizing 500 high-resolution images using Pillow.
#   E) Reading sensor data from 20 serial ports with idle waits.

def exercise_1_choose_model():
    """Return a dict mapping scenario letter to chosen model string."""
    return {"A": "___", "B": "___", "C": "___", "D": "___", "E": "___"}

# ============================================================
# EXERCISE 2 --- Fix Three Buggy Concurrent Code Snippets
# ============================================================

# Bug 2a: Counter should reach 200000 but often does not (race condition).
counter_2a = 0
def buggy_increment_2a():
    global counter_2a
    for _ in range(100_000):
        counter_2a += 1  # BUG: no lock

def exercise_2a_fixed():
    """Fix the race condition. Return final counter value (should be 200000)."""
    pass

# Bug 2b: Deadlocks because locks acquired in opposite order.
lock_x, lock_y = threading.Lock(), threading.Lock()

def buggy_worker_1():
    with lock_x:
        time.sleep(0.01)
        with lock_y:
            return "worker1 done"

def buggy_worker_2():
    with lock_y:          # BUG: opposite order from worker_1
        time.sleep(0.01)
        with lock_x:
            return "worker2 done"

def exercise_2b_fixed():
    """Fix the deadlock. Return True when both workers complete."""
    pass

# Bug 2c: Async function blocks the event loop with time.sleep.
async def buggy_fetch(url, delay):
    time.sleep(delay)  # BUG: blocks event loop
    return f"fetched {url}"

async def exercise_2c_fixed():
    """Fix so three fetches run concurrently. Return list of results."""
    pass

# ============================================================
# EXERCISE 3 --- Design a Concurrent Log Processor
# ============================================================
# Build a system with:
#   - 2 producer threads generating log entries (strings)
#   - 1 queue connecting producers to the consumer
#   - 1 consumer thread counting ERROR vs INFO entries
#   - A shared results dict protected by a lock
# Each producer generates 'count' entries, alternating INFO/ERROR.

def exercise_3_log_processor(entries_per_producer=50):
    """Return a dict like {"INFO": <int>, "ERROR": <int>}."""
    pass

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    return {
        "A": "asyncio",          # I/O-bound, many connections
        "B": "multiprocessing",  # CPU-bound hashing
        "C": "asyncio",          # high-connection-count I/O server
        "D": "multiprocessing",  # CPU-bound image processing
        "E": "threading",        # I/O-bound with blocking serial reads
    }

def solution_exercise_2a():
    lock = threading.Lock()
    counter = 0
    def safe_increment():
        nonlocal counter
        for _ in range(100_000):
            with lock:
                counter += 1
    t1 = threading.Thread(target=safe_increment)
    t2 = threading.Thread(target=safe_increment)
    t1.start(); t2.start()
    t1.join(); t2.join()
    return counter  # always 200000

def solution_exercise_2b():
    lx, ly = threading.Lock(), threading.Lock()
    results = []
    def worker_1():
        with lx:
            time.sleep(0.01)
            with ly:
                results.append("worker1 done")
    def worker_2():
        with lx:  # FIXED: same order as worker_1 (lx then ly)
            time.sleep(0.01)
            with ly:
                results.append("worker2 done")
    t1 = threading.Thread(target=worker_1)
    t2 = threading.Thread(target=worker_2)
    t1.start(); t2.start()
    t1.join(timeout=5); t2.join(timeout=5)
    return len(results) == 2

async def solution_exercise_2c():
    async def fixed_fetch(url, delay):
        await asyncio.sleep(delay)  # FIXED: non-blocking
        return f"fetched {url}"
    results = await asyncio.gather(
        fixed_fetch("site-a.com", 0.1),
        fixed_fetch("site-b.com", 0.1),
        fixed_fetch("site-c.com", 0.1),
    )
    return list(results)

def solution_exercise_3(entries_per_producer=50):
    log_queue = queue.Queue()
    results = {"INFO": 0, "ERROR": 0}
    results_lock = threading.Lock()
    SENTINEL = None

    def producer(pid, count):
        for i in range(count):
            level = "ERROR" if i % 3 == 0 else "INFO"
            log_queue.put(f"{level}: producer-{pid} entry-{i}")
        log_queue.put(SENTINEL)

    def consumer(num_producers):
        finished = 0
        while finished < num_producers:
            entry = log_queue.get()
            if entry is SENTINEL:
                finished += 1
                continue
            level = entry.split(":")[0]
            with results_lock:
                results[level] += 1

    p1 = threading.Thread(target=producer, args=(1, entries_per_producer))
    p2 = threading.Thread(target=producer, args=(2, entries_per_producer))
    c = threading.Thread(target=consumer, args=(2,))
    p1.start(); p2.start(); c.start()
    p1.join(); p2.join(); c.join()
    return results

# ============================================================
# MAIN --- Run and verify solutions
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 30: Comprehensive Review")
    print("=" * 60)

    print("\nQUIZ: Review the 10 questions above and check your answers.\n")

    print("--- Exercise 1: Choose the Right Model ---")
    for s, m in sorted(solution_exercise_1().items()):
        print(f"  Scenario {s}: {m}")

    print("\n--- Exercise 2a: Race Condition Fix ---")
    val = solution_exercise_2a()
    print(f"  Counter = {val}  ({'PASS' if val == 200000 else 'FAIL'})")

    print("\n--- Exercise 2b: Deadlock Fix ---")
    ok = solution_exercise_2b()
    print(f"  Both workers completed: {ok}  ({'PASS' if ok else 'FAIL'})")

    print("\n--- Exercise 2c: Async Blocking Fix ---")
    start = time.time()
    async_results = asyncio.run(solution_exercise_2c())
    elapsed = time.time() - start
    print(f"  Results: {async_results}")
    print(f"  Elapsed: {elapsed:.3f}s  ({'PASS' if elapsed < 0.25 else 'FAIL'})")

    print("\n--- Exercise 3: Log Processor ---")
    counts = solution_exercise_3(entries_per_producer=50)
    total = counts["INFO"] + counts["ERROR"]
    print(f"  INFO={counts['INFO']}, ERROR={counts['ERROR']}, total={total}")
    print(f"  Expected total=100: {'PASS' if total == 100 else 'FAIL'}")

    print("\n" + "=" * 60)
    print("Review complete. Congratulations on finishing all 4 weeks!")
    print("=" * 60)
