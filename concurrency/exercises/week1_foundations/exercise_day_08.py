"""
Exercise -- Day 8: Semaphores
==============================

QUIZ (5 MCQs)
--------------
Q1: What does the count inside a counting semaphore represent?
    a) The number of threads waiting
    b) The number of permits available for concurrent access
    c) The total number of threads created
    d) The number of times acquire() has been called

Q2: What happens when acquire() is called on a Semaphore with count 0?
    a) It raises a ValueError
    b) It returns False immediately
    c) It blocks until another thread calls release()
    d) It decrements the count to -1

Q3: How does BoundedSemaphore differ from Semaphore?
    a) BoundedSemaphore cannot be shared across threads
    b) BoundedSemaphore raises ValueError if release() would push
       the count above the initial value
    c) BoundedSemaphore is faster
    d) BoundedSemaphore only allows a count of 1

Q4: A Semaphore(1) behaves most like which primitive?
    a) Condition variable   b) Event
    c) Mutex / Lock         d) Barrier

Q5: Which scenario is the BEST fit for a counting semaphore?
    a) Ensuring only one thread modifies a variable at a time
    b) Limiting concurrent access to a pool of N identical resources
    c) Signalling a one-time event to all waiting threads
    d) Ordering thread execution in a specific sequence

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=c, Q5=b
"""

import threading
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Connection Pool
# ---------------------------------------------------------------------------
def exercise_1_connection_pool():
    """Simulate a DB connection pool with Semaphore(3) and 10 threads.
    Track active connections with a Lock-protected counter.  Each thread
    acquires the semaphore, increments active (records peak), sleeps 0.05s,
    decrements active, and releases.  Assert peak <= 3.  Return peak."""
    pass

# ---------------------------------------------------------------------------
# Exercise 2 -- BoundedSemaphore
# ---------------------------------------------------------------------------
def exercise_2_bounded_semaphore():
    """Create a BoundedSemaphore(2).  Acquire once, release once (normal).
    Then call release() one extra time WITHOUT acquiring first.
    Catch the ValueError.  Return True if caught, False otherwise."""
    pass

# ---------------------------------------------------------------------------
# Exercise 3 -- Rate Limiter
# ---------------------------------------------------------------------------
def exercise_3_rate_limiter():
    """Use Semaphore(5) to cap concurrency.  Launch 20 threads each making
    a fake API call (sleep 0.05s).  Track in-flight count and peak with a
    Lock-protected counter.  Assert peak <= 5.  Return (peak, 20)."""
    pass

# ---------------------------------------------------------------------------
# Exercise 4 -- Generic Resource Pool
# ---------------------------------------------------------------------------
class ResourcePool:
    """Thread-safe pool backed by a semaphore.
    __init__: store resources in a list guarded by a Lock; create a
              Semaphore(len(resources)).
    checkout(): acquire sem, pop from list under lock, return resource.
    checkin(resource): append to list under lock, release sem."""
    def __init__(self, resources):
        pass
    def checkout(self):
        pass
    def checkin(self, resource):
        pass

def exercise_4_resource_pool():
    """Create ResourcePool(["R1","R2","R3"]).  Launch 6 threads that each
    checkout, sleep 0.05s, then checkin.  Verify all 3 resources are back
    in the pool.  Return sorted list of resources in the pool."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_connection_pool():
    sem = threading.Semaphore(3)
    active = 0
    peak = 0
    lock = threading.Lock()

    def worker():
        nonlocal active, peak
        sem.acquire()
        try:
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
        finally:
            with lock:
                active -= 1
            sem.release()

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak <= 3, f"Peak was {peak}, expected <= 3"
    print(f"[Solution 1] peak concurrent connections: {peak}")
    return peak


def solution_2_bounded_semaphore():
    bs = threading.BoundedSemaphore(2)
    bs.acquire()
    bs.release()  # back to 2 -- fine
    caught = False
    try:
        bs.release()  # count would exceed initial value
    except ValueError:
        caught = True
    print(f"[Solution 2] ValueError caught on extra release: {caught}")
    return caught


def solution_3_rate_limiter():
    sem = threading.Semaphore(5)
    in_flight = 0
    peak = 0
    lock = threading.Lock()
    total_calls = 0
    total_lock = threading.Lock()

    def fake_api_call(call_id):
        nonlocal in_flight, peak, total_calls
        sem.acquire()
        try:
            with lock:
                in_flight += 1
                peak = max(peak, in_flight)
            time.sleep(0.05)
        finally:
            with lock:
                in_flight -= 1
            with total_lock:
                total_calls += 1
            sem.release()

    threads = [threading.Thread(target=fake_api_call, args=(i,))
               for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak <= 5, f"Peak was {peak}, expected <= 5"
    print(f"[Solution 3] peak concurrent calls: {peak}, total: {total_calls}")
    return (peak, total_calls)


class SolutionResourcePool:
    """Thread-safe pool of reusable resources backed by a semaphore."""
    def __init__(self, resources):
        self._resources = list(resources)
        self._lock = threading.Lock()
        self._sem = threading.Semaphore(len(resources))

    def checkout(self):
        self._sem.acquire()
        with self._lock:
            return self._resources.pop()

    def checkin(self, resource):
        with self._lock:
            self._resources.append(resource)
        self._sem.release()

    @property
    def available(self):
        with self._lock:
            return list(self._resources)


def solution_4_resource_pool():
    pool = SolutionResourcePool(["R1", "R2", "R3"])
    used_lock = threading.Lock()
    used = []

    def worker():
        res = pool.checkout()
        with used_lock:
            used.append(res)
        time.sleep(0.05)
        pool.checkin(res)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    remaining = sorted(pool.available)
    assert remaining == ["R1", "R2", "R3"], f"Expected all back, got {remaining}"
    print(f"[Solution 4] pool after all threads: {remaining}")
    return remaining


# ===================================================================
# Main
# ===================================================================
if __name__ == "__main__":
    print("=" * 60)
    print("Day 6 Exercises -- Semaphores")
    print("=" * 60)

    print("\n--- Solution 1: Connection Pool ---")
    solution_1_connection_pool()

    print("\n--- Solution 2: BoundedSemaphore ---")
    solution_2_bounded_semaphore()

    print("\n--- Solution 3: Rate Limiter ---")
    solution_3_rate_limiter()

    print("\n--- Solution 4: Resource Pool ---")
    solution_4_resource_pool()

    print("\nAll solutions passed.")
