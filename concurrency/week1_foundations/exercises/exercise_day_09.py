"""
Exercise -- Day 9: Deadlocks
==============================

QUIZ (5 MCQs)
--------------

Q1: Which of the following is NOT one of the four Coffman conditions
    required for deadlock?
    a) Mutual exclusion
    b) Hold and wait
    c) Starvation
    d) Circular wait

Q2: How does imposing a global lock ordering prevent deadlock?
    a) It eliminates mutual exclusion
    b) It breaks the circular-wait condition by ensuring all threads
       acquire locks in the same fixed order
    c) It allows preemption of locks from other threads
    d) It converts all locks into semaphores

Q3: What is a timeout-based approach to deadlock detection?
    a) Killing all threads after a fixed duration
    b) Attempting to acquire a lock with a timeout and retrying or
       backing off if acquisition fails
    c) Using a watchdog thread that holds all locks
    d) Setting the OS scheduler to preempt threads

Q4: Which Coffman condition does a "try-lock with release and retry"
    strategy directly target?
    a) Mutual exclusion
    b) No preemption (it voluntarily releases held locks on failure)
    c) Hold and wait
    d) Circular wait

Q5: Three threads each hold one lock and request the next in a cycle
    (T1: A->B, T2: B->C, T3: C->A).  Which minimal change prevents
    deadlock?
    a) Replace all locks with RLocks
    b) Have every thread acquire locks in alphabetical order (A, B, C)
    c) Add a fourth lock D that every thread also acquires
    d) Use daemon threads so they terminate automatically

ANSWERS: Q1=c, Q2=b, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. exercise_1_identify_deadlock()
   Given code with 3 threads and 3 locks, identify the circular wait.

2. exercise_2_fix_with_ordering()
   Fix a deadlock by imposing consistent lock ordering.

3. exercise_3_timeout_retry()
   Implement acquire-with-timeout and retry logic.

4. exercise_4_lock_hierarchy()
   Implement a LockHierarchy class that enforces ordering.
"""

import threading
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Identify the Deadlock
# ---------------------------------------------------------------------------
def exercise_1_identify_deadlock():
    """
    The code below has 3 threads and 3 locks (lock_a, lock_b, lock_c).
    Each thread acquires two locks in an order that creates a circular
    wait:  T1: A->B,  T2: B->C,  T3: C->A.

    TODO:
    - Do NOT run the deadlocking code (it would hang).
    - Instead, return a dict describing the circular wait:
        {
            "cycle": ["T1", "T2", "T3"],
            "waits_for": {
                "T1": "lock_b",   # T1 holds lock_a, waits for lock_b
                "T2": "lock_c",   # T2 holds lock_b, waits for lock_c
                "T3": "lock_a",   # T3 holds lock_c, waits for lock_a
            }
        }
    """
    # --- Deadlocking code (DO NOT RUN) ---
    # lock_a = threading.Lock()
    # lock_b = threading.Lock()
    # lock_c = threading.Lock()
    #
    # def thread_1():
    #     with lock_a:
    #         time.sleep(0.01)
    #         with lock_b:
    #             pass
    #
    # def thread_2():
    #     with lock_b:
    #         time.sleep(0.01)
    #         with lock_c:
    #             pass
    #
    # def thread_3():
    #     with lock_c:
    #         time.sleep(0.01)
    #         with lock_a:
    #             pass

    # TODO: return the dict describing the cycle
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Fix with Lock Ordering
# ---------------------------------------------------------------------------
def exercise_2_fix_with_ordering():
    """
    The scenario below transfers funds between 3 accounts.  Each
    transfer acquires the locks for both accounts, but uses arbitrary
    order, creating potential deadlock.

    TODO:
    - Implement safe_transfer(accounts, locks, src, dst, amount) so
      that locks are always acquired in ascending account-index order.
    - Launch 6 threads doing pairwise transfers among 3 accounts.
    - After all threads complete, return the total balance across all
      accounts (it must equal the starting total).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Timeout and Retry
# ---------------------------------------------------------------------------
def exercise_3_timeout_retry():
    """
    TODO:
    - Implement try_acquire_both(lock1, lock2, timeout) that:
        1. Tries to acquire lock1 with the given timeout.
        2. If successful, tries to acquire lock2 with the same timeout.
        3. If lock2 acquisition fails, releases lock1 and returns False.
        4. If both acquired, returns True.
    - Create two locks and two threads that attempt to acquire them in
      opposite order using try_acquire_both with retries (max 5).
    - Each thread should record whether it eventually succeeded.
    - Return a dict:  {"t1_success": bool, "t2_success": bool}
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 4 -- Lock Hierarchy
# ---------------------------------------------------------------------------
class LockHierarchy:
    """
    TODO:
    A wrapper that enforces a strict acquisition order.  Each managed
    lock is assigned a numeric level at creation time.  A thread may
    only acquire a lock whose level is strictly greater than the
    highest level it currently holds.  Violating this raises
    RuntimeError.

    Interface:
        __init__(self)
        add_lock(self, name: str, level: int) -> None
        acquire(self, name: str) -> None
        release(self, name: str) -> None
    """

    def __init__(self):
        pass

    def add_lock(self, name: str, level: int) -> None:
        pass

    def acquire(self, name: str) -> None:
        pass

    def release(self, name: str) -> None:
        pass


def exercise_4_lock_hierarchy():
    """
    TODO:
    - Create a LockHierarchy, add locks "db" (level=1), "cache"
      (level=2), "log" (level=3).
    - Acquire in valid order (db -> cache -> log), then release all.
      Record success as True.
    - Attempt invalid order (cache -> db) and catch RuntimeError.
      Record violation_caught as True.
    - Return {"valid_order_ok": bool, "violation_caught": bool}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_identify_deadlock():
    result = {
        "cycle": ["T1", "T2", "T3"],
        "waits_for": {
            "T1": "lock_b",
            "T2": "lock_c",
            "T3": "lock_a",
        },
    }
    print(f"[Solution 1] Circular wait: {result['cycle']}")
    for t, w in result["waits_for"].items():
        print(f"  {t} waits for {w}")
    return result


def solution_2_fix_with_ordering():
    accounts = [1000, 1000, 1000]
    locks = [threading.Lock() for _ in range(3)]

    def safe_transfer(src, dst, amount):
        first, second = min(src, dst), max(src, dst)
        with locks[first]:
            with locks[second]:
                if accounts[src] >= amount:
                    accounts[src] -= amount
                    accounts[dst] += amount

    transfers = [
        (0, 1, 100), (1, 0, 50),
        (1, 2, 200), (2, 1, 75),
        (0, 2, 150), (2, 0, 125),
    ]

    threads = [
        threading.Thread(target=safe_transfer, args=t) for t in transfers
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    total = sum(accounts)
    assert total == 3000, f"Balance mismatch: {total}"
    print(f"[Solution 2] Balances: {accounts}, total: {total}")
    return total


def solution_3_timeout_retry():
    lock1 = threading.Lock()
    lock2 = threading.Lock()
    results = {"t1_success": False, "t2_success": False}

    def try_acquire_both(la, lb, timeout=0.05):
        if la.acquire(timeout=timeout):
            if lb.acquire(timeout=timeout):
                return True
            la.release()
        return False

    def worker(name, la, lb, key):
        for attempt in range(5):
            if try_acquire_both(la, lb, timeout=0.05):
                time.sleep(0.01)  # simulate work
                lb.release()
                la.release()
                results[key] = True
                return
            time.sleep(0.01 * (attempt + 1))  # back off

    t1 = threading.Thread(target=worker, args=("T1", lock1, lock2, "t1_success"))
    t2 = threading.Thread(target=worker, args=("T2", lock2, lock1, "t2_success"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"[Solution 3] {results}")
    return results


class SolutionLockHierarchy:
    """Lock hierarchy that enforces ascending-level acquisition."""

    def __init__(self):
        self._locks = {}       # name -> threading.Lock
        self._levels = {}      # name -> int
        self._held = threading.local()  # per-thread stack of held levels

    def add_lock(self, name: str, level: int) -> None:
        self._locks[name] = threading.Lock()
        self._levels[name] = level

    def _stack(self):
        if not hasattr(self._held, "stack"):
            self._held.stack = []
        return self._held.stack

    def acquire(self, name: str) -> None:
        level = self._levels[name]
        stack = self._stack()
        if stack and level <= stack[-1][1]:
            raise RuntimeError(
                f"Lock order violation: cannot acquire '{name}' "
                f"(level {level}) while holding level {stack[-1][1]}"
            )
        self._locks[name].acquire()
        stack.append((name, level))

    def release(self, name: str) -> None:
        stack = self._stack()
        if not stack or stack[-1][0] != name:
            raise RuntimeError(
                f"Must release locks in reverse order; "
                f"'{name}' is not the most recently acquired"
            )
        stack.pop()
        self._locks[name].release()


def solution_4_lock_hierarchy():
    h = SolutionLockHierarchy()
    h.add_lock("db", level=1)
    h.add_lock("cache", level=2)
    h.add_lock("log", level=3)

    # Valid order: db(1) -> cache(2) -> log(3)
    valid_order_ok = False
    try:
        h.acquire("db")
        h.acquire("cache")
        h.acquire("log")
        valid_order_ok = True
        h.release("log")
        h.release("cache")
        h.release("db")
    except RuntimeError:
        valid_order_ok = False

    # Invalid order: cache(2) -> db(1)
    violation_caught = False
    try:
        h.acquire("cache")
        h.acquire("db")  # should raise
    except RuntimeError:
        violation_caught = True
    finally:
        # release whatever is held
        try:
            h.release("cache")
        except RuntimeError:
            pass

    result = {
        "valid_order_ok": valid_order_ok,
        "violation_caught": violation_caught,
    }
    print(f"[Solution 4] {result}")
    return result


# ===================================================================
# Main
# ===================================================================

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_deadlock_and_fix():
    """
    Part A: Create a deadlock between two locks.
      - Create lock_a and lock_b.
      - Thread 1 acquires lock_a, sleeps briefly, then tries to acquire lock_b.
      - Thread 2 acquires lock_b, sleeps briefly, then tries to acquire lock_a.
      - This creates a circular wait (deadlock!).
      - DO NOT actually run the deadlocking version -- just define it and
        print "Part A: Deadlock scenario defined (not run -- would hang)".

    Part B: Fix the deadlock with lock ordering.
      - Both threads acquire locks in the SAME order: lock_a first, then lock_b.
      - Run 2 threads, each doing: acquire lock_a -> acquire lock_b ->
        increment a shared counter -> release both.
      - Each thread increments the counter 1000 times.
      - Assert the final counter is 2000.

    Hint: See Day 9, Section 3 (Lock ordering) -- breaking the circular-wait
    Coffman condition prevents deadlock. Always acquire locks in a fixed,
    globally consistent order (e.g., alphabetical, by id, by index).
    """
    import threading
    import time

    lock_a = threading.Lock()
    lock_b = threading.Lock()
    counter = [0]

    # --- Part A: Define the deadlock (DO NOT RUN) ---
    def thread_1_deadlock():
        """Would deadlock: acquires lock_a then lock_b."""
        with lock_a:
            time.sleep(0.01)
            with lock_b:
                counter[0] += 1

    def thread_2_deadlock():
        """Would deadlock: acquires lock_b then lock_a (opposite order!)."""
        with lock_b:
            time.sleep(0.01)
            with lock_a:
                counter[0] += 1

    print("Part A: Deadlock scenario defined (not run -- would hang)")
    print("  Thread 1: lock_a -> lock_b")
    print("  Thread 2: lock_b -> lock_a  (circular wait!)")

    # --- Part B: Fix with consistent lock ordering ---
    counter = [0]

    def worker_fixed():
        for _ in range(1000):
            # TODO: Acquire lock_a first, then lock_b (same order in both threads)
            # TODO: Increment counter[0]
            # TODO: Release both locks
            pass  # Replace with your implementation

    threads = [threading.Thread(target=worker_fixed) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter[0] == 2000, f"Expected 2000, got {counter[0]}"
    print(f"Part B: Fixed with lock ordering, counter = {counter[0]}  PASSED!")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║              STOP — CODING-EXERCISE SOLUTIONS BELOW              ║
# ║   Try the coding exercises above before scrolling past here.     ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_deadlock_and_fix():
    lock_a = threading.Lock()
    lock_b = threading.Lock()

    # --- Part A: Define the deadlock (DO NOT RUN) ---
    def thread_1_deadlock():
        """Would deadlock: acquires lock_a then lock_b."""
        with lock_a:
            time.sleep(0.01)
            with lock_b:
                pass

    def thread_2_deadlock():
        """Would deadlock: acquires lock_b then lock_a (opposite order!)."""
        with lock_b:
            time.sleep(0.01)
            with lock_a:
                pass

    print("Part A: Deadlock scenario defined (not run -- would hang)")
    print("  Thread 1: lock_a -> lock_b")
    print("  Thread 2: lock_b -> lock_a  (circular wait!)")

    # --- Part B: Fix with consistent lock ordering ---
    counter = [0]

    def worker_fixed():
        for _ in range(1000):
            # Both threads acquire in the SAME order: lock_a then lock_b.
            with lock_a:
                with lock_b:
                    counter[0] += 1

    threads = [threading.Thread(target=worker_fixed) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter[0] == 2000, f"Expected 2000, got {counter[0]}"
    print(f"Part B: Fixed with lock ordering, counter = {counter[0]}  PASSED!")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 7 EXERCISES: DEADLOCKS")
    print("=" * 60)

    # Exercise 1
    print("\n--- Exercise 1: Identify the Deadlock ---")
    r1 = solution_1_identify_deadlock()
    assert r1["cycle"] == ["T1", "T2", "T3"]
    assert r1["waits_for"]["T1"] == "lock_b"
    assert r1["waits_for"]["T2"] == "lock_c"
    assert r1["waits_for"]["T3"] == "lock_a"
    print("  PASSED")

    # Exercise 2
    print("\n--- Exercise 2: Fix with Lock Ordering ---")
    r2 = solution_2_fix_with_ordering()
    assert r2 == 3000, f"Expected 3000, got {r2}"
    print("  PASSED")

    # Exercise 3
    print("\n--- Exercise 3: Timeout and Retry ---")
    r3 = solution_3_timeout_retry()
    assert r3["t1_success"] or r3["t2_success"], (
        "At least one thread should succeed"
    )
    print("  PASSED")

    # Exercise 4
    print("\n--- Exercise 4: Lock Hierarchy ---")
    r4 = solution_4_lock_hierarchy()
    assert r4["valid_order_ok"], "Valid acquisition order should succeed"
    assert r4["violation_caught"], "Out-of-order acquisition must raise"
    print("  PASSED")

    print("\n" + "=" * 60)
    print("  CODING EXERCISES")
    print("=" * 60)
    print("  Uncomment to run:")
    print("    coding_exercise_1_deadlock_and_fix()")
    # coding_exercise_1_deadlock_and_fix()
    print("\n--- Coding Exercise 1: Deadlock and Fix ---")
    solution_coding_exercise_1_deadlock_and_fix()

    print("\n" + "=" * 60)
    print("  ALL EXERCISES PASSED")
    print("=" * 60 + "\n")
