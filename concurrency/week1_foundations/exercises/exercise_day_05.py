"""
Exercise -- Day 5: Locks
=========================

QUIZ
-----
Q1: What happens if a thread calls lock.acquire() on a Lock already held
    by ANOTHER thread?
    A) RuntimeError  B) Returns False  C) Blocks until released  D) Re-entrant
Q2: Correct context-manager usage?
    A) with threading.Lock.acquire():  B) with lock:
    C) with lock.acquire():            D) lock.with_context()
Q3: The GIL serializes bytecodes. Why still use threading.Lock?
    A) GIL removed in 3.10  B) GIL can switch between bytecodes so
    read-modify-write is NOT atomic  C) GIL only protects I/O  D) Lock is faster
Q4: What is "lock contention"?
    A) Two threads locking different locks  B) Re-acquiring own lock
    C) Threads frequently waiting on the same lock, reducing parallelism
    D) A lock never released
Q5: lock.acquire(blocking=False) when already held returns?
    A) None  B) True  C) False  D) TimeoutError

ANSWERS: Q1=C  Q2=B  Q3=B  Q4=C  Q5=C
"""

import threading
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Fix the broken shared counter
# 10 threads x 10,000 increments = 100,000. Add a Lock to guarantee that.
# ---------------------------------------------------------------------------
def exercise_1_fix_counter():
    counter = {"value": 0}
    # TODO: create a Lock
    def worker():
        for _ in range(10_000):
            # TODO: protect this with the lock
            counter["value"] += 1
    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads: t.start()
    for t in threads: t.join()
    print(f"[Ex1] counter={counter['value']}  expected=100000")
    assert counter["value"] == 100_000, "Counter wrong -- add a lock!"

# ---------------------------------------------------------------------------
# Exercise 2 -- Rewrite acquire/release to use "with lock:"
# ---------------------------------------------------------------------------
def exercise_2_context_manager():
    lock = threading.Lock()
    results = []
    def append_range(start, end):
        # REWRITE: replace acquire/try/finally/release with "with lock:"
        lock.acquire()
        try:
            for i in range(start, end):
                results.append(i)
        finally:
            lock.release()
    t1 = threading.Thread(target=append_range, args=(0, 50))
    t2 = threading.Thread(target=append_range, args=(50, 100))
    t1.start(); t2.start(); t1.join(); t2.join()
    print(f"[Ex2] items={len(results)}  expected=100")
    assert sorted(results) == list(range(100))

# ---------------------------------------------------------------------------
# Exercise 3 -- Non-blocking acquire ("try or skip")
# Use lock.acquire(blocking=False). If acquired: increment shared, return
# True. If not: increment skip_count, return False.
# ---------------------------------------------------------------------------
def exercise_3_try_lock():
    lock = threading.Lock()
    shared = {"value": 0}
    skip_count = {"value": 0}
    def try_update():
        # TODO: implement with lock.acquire(blocking=False)
        pass
    # Phase A: lock held by main thread -- workers must skip.
    lock.acquire()
    threads = [threading.Thread(target=try_update) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    lock.release()
    print(f"[Ex3] updated={shared['value']}, skipped={skip_count['value']}")
    assert shared["value"] == 0 and skip_count["value"] == 5
    # Phase B: lock free -- workers should succeed.
    threads = [threading.Thread(target=try_update) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    print(f"[Ex3] after release: updated={shared['value']}")
    assert shared["value"] == 5

# ---------------------------------------------------------------------------
# Exercise 4 -- Lock performance overhead
# Time 500k single-threaded increments with and without a lock.
# Return {"unlocked": secs, "locked": secs, "ratio": locked/unlocked}.
# ---------------------------------------------------------------------------
def exercise_4_lock_performance():
    n = 500_000
    lock = threading.Lock()
    # TODO: time unlocked loop, time locked loop (with lock: each iteration)
    # ratio = locked_time / unlocked_time
    # print(f"[Ex4] unlocked={unlocked_time:.4f}s locked={locked_time:.4f}s "
    #       f"ratio={ratio:.2f}x")
    # return {"unlocked": unlocked_time, "locked": locked_time, "ratio": ratio}
    pass

# ---------------------------------------------------------------------------
# Exercise 5 -- Thread-safe bank transfers
# Implement Bank with deposit, withdraw (-> bool), transfer (-> bool),
# balance, total. Use ONE lock. Concurrent transfers must never lose money.
# ---------------------------------------------------------------------------
class Bank:
    def __init__(self):
        self.accounts = {}
        # TODO: create a lock
    def deposit(self, account, amount):  pass  # TODO
    def withdraw(self, account, amount): pass  # TODO: False if insufficient
    def transfer(self, src, dst, amount): pass  # TODO: atomic w+d
    def balance(self, account): pass  # TODO
    def total(self): pass  # TODO

def exercise_5_bank_transfer():
    bank = Bank()
    bank.deposit("Alice", 1000); bank.deposit("Bob", 1000)
    initial = bank.total()
    def xfer(src, dst):
        for _ in range(200): bank.transfer(src, dst, 1)
    t1 = threading.Thread(target=xfer, args=("Alice", "Bob"))
    t2 = threading.Thread(target=xfer, args=("Bob", "Alice"))
    t1.start(); t2.start(); t1.join(); t2.join()
    print(f"[Ex5] Alice={bank.balance('Alice')} Bob={bank.balance('Bob')} "
          f"total={bank.total()}")
    assert bank.total() == initial, "Money lost or created!"

# ===================================================================== #
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ===================================================================== #

def solution_1():
    counter = {"value": 0}
    lock = threading.Lock()
    def worker():
        for _ in range(10_000):
            with lock: counter["value"] += 1
    ts = [threading.Thread(target=worker) for _ in range(10)]
    for t in ts: t.start()
    for t in ts: t.join()
    print(f"[Sol1] counter={counter['value']}")
    assert counter["value"] == 100_000

def solution_2():
    lock = threading.Lock()
    results = []
    def append_range(s, e):
        with lock:
            for i in range(s, e): results.append(i)
    t1 = threading.Thread(target=append_range, args=(0, 50))
    t2 = threading.Thread(target=append_range, args=(50, 100))
    t1.start(); t2.start(); t1.join(); t2.join()
    print(f"[Sol2] items={len(results)}")
    assert sorted(results) == list(range(100))

def solution_3():
    lock = threading.Lock()
    shared = {"value": 0}
    skip_count = {"value": 0}
    def try_update():
        if lock.acquire(blocking=False):
            try: shared["value"] += 1
            finally: lock.release()
            return True
        skip_count["value"] += 1
        return False
    lock.acquire()
    ts = [threading.Thread(target=try_update) for _ in range(5)]
    for t in ts: t.start()
    for t in ts: t.join()
    lock.release()
    assert shared["value"] == 0 and skip_count["value"] == 5
    ts = [threading.Thread(target=try_update) for _ in range(5)]
    for t in ts: t.start()
    for t in ts: t.join()
    print(f"[Sol3] updated={shared['value']}, skipped={skip_count['value']}")
    assert shared["value"] == 5

def solution_4():
    n = 500_000
    lock = threading.Lock()
    c = 0
    t0 = time.perf_counter()
    for _ in range(n): c += 1
    unlocked = time.perf_counter() - t0
    c = 0
    t0 = time.perf_counter()
    for _ in range(n):
        with lock: c += 1
    locked = time.perf_counter() - t0
    ratio = locked / unlocked
    print(f"[Sol4] unlocked={unlocked:.4f}s locked={locked:.4f}s "
          f"ratio={ratio:.2f}x")
    return {"unlocked": unlocked, "locked": locked, "ratio": ratio}

class SolutionBank:
    def __init__(self):
        self.accounts = {}
        self.lock = threading.Lock()
    def deposit(self, acct, amt):
        with self.lock:
            self.accounts[acct] = self.accounts.get(acct, 0) + amt
    def withdraw(self, acct, amt):
        with self.lock:
            if self.accounts.get(acct, 0) < amt: return False
            self.accounts[acct] -= amt
            return True
    def transfer(self, src, dst, amt):
        with self.lock:
            if self.accounts.get(src, 0) < amt: return False
            self.accounts[src] -= amt
            self.accounts[dst] = self.accounts.get(dst, 0) + amt
            return True
    def balance(self, acct):
        with self.lock: return self.accounts.get(acct, 0)
    def total(self):
        with self.lock: return sum(self.accounts.values())

def solution_5():
    bank = SolutionBank()
    bank.deposit("Alice", 1000); bank.deposit("Bob", 1000)
    initial = bank.total()
    def xfer(src, dst):
        for _ in range(200): bank.transfer(src, dst, 1)
    t1 = threading.Thread(target=xfer, args=("Alice", "Bob"))
    t2 = threading.Thread(target=xfer, args=("Bob", "Alice"))
    t1.start(); t2.start(); t1.join(); t2.join()
    print(f"[Sol5] Alice={bank.balance('Alice')} Bob={bank.balance('Bob')} "
          f"total={bank.total()}")
    assert bank.total() == initial

# ===================================================================== #

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_thread_safe_counter():
    """
    Create a thread-safe counter that 4 threads increment 1000 times each.
    Expected final value: 4000.

    Hint: See Day 5, Section 3 (Lock basics) -- use threading.Lock and
    the "with lock:" context manager to protect the increment.
    """
    import threading

    counter = [0]
    # TODO: Create a lock
    # lock = ???

    def worker():
        for _ in range(1000):
            # TODO: Use the lock to safely increment counter[0]
            pass  # Replace with your implementation

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter[0] == 4000, f"Expected 4000, got {counter[0]}"
    print("PASSED: Thread-safe counter works!")


def coding_exercise_2_race_condition_demo():
    """
    Part A: Demonstrate a race condition.
      - Create a shared counter starting at 0.
      - Spawn 4 threads that each increment it 100,000 times WITHOUT a lock.
      - Show that the final value is less than 400,000 (data was lost).

    Part B: Fix the race condition.
      - Do the same thing but WITH a lock.
      - Assert the final value is exactly 400,000.

    Hint: See Day 5, Section 2 (Why locks are needed despite the GIL) --
    counter += 1 compiles to multiple bytecodes (LOAD, ADD, STORE) and
    the GIL can switch between them.
    """
    import threading

    # --- Part A: Show the race condition ---
    counter_broken = [0]

    def worker_no_lock():
        for _ in range(100_000):
            # This is intentionally UNSAFE -- no lock
            counter_broken[0] += 1

    threads = [threading.Thread(target=worker_no_lock) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"Part A (no lock): counter = {counter_broken[0]}  "
          f"(expected 400000, likely less due to race condition)")

    # --- Part B: Fix it with a lock ---
    counter_fixed = [0]
    # TODO: Create a lock
    # lock = ???

    def worker_with_lock():
        for _ in range(100_000):
            # TODO: Use the lock to safely increment counter_fixed[0]
            pass  # Replace with your implementation

    threads = [threading.Thread(target=worker_with_lock) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter_fixed[0] == 400_000, (
        f"Expected 400000, got {counter_fixed[0]}"
    )
    print(f"Part B (with lock): counter = {counter_fixed[0]}  PASSED!")


# ===================================================================== #
# ╔═══════════════════════════════════════════════════════════════════╗
# ║              STOP — CODING-EXERCISE SOLUTIONS BELOW              ║
# ║   Try the coding exercises above before scrolling past here.     ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ===================================================================== #

def solution_coding_exercise_1_thread_safe_counter():
    counter = [0]
    lock = threading.Lock()

    def worker():
        for _ in range(1000):
            with lock:
                counter[0] += 1

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter[0] == 4000, f"Expected 4000, got {counter[0]}"
    print("PASSED: Thread-safe counter works!")


def solution_coding_exercise_2_race_condition_demo():
    # --- Part A: Show the race condition ---
    counter_broken = [0]

    def worker_no_lock():
        for _ in range(100_000):
            counter_broken[0] += 1

    threads = [threading.Thread(target=worker_no_lock) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"Part A (no lock): counter = {counter_broken[0]}  "
          f"(expected 400000, likely less due to race condition)")

    # --- Part B: Fix it with a lock ---
    counter_fixed = [0]
    lock = threading.Lock()

    def worker_with_lock():
        for _ in range(100_000):
            with lock:
                counter_fixed[0] += 1

    threads = [threading.Thread(target=worker_with_lock) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counter_fixed[0] == 400_000, (
        f"Expected 400000, got {counter_fixed[0]}"
    )
    print(f"Part B (with lock): counter = {counter_fixed[0]}  PASSED!")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 3 Exercises -- Locks")
    print("=" * 60)
    # Uncomment as you solve:
    # exercise_1_fix_counter()
    # exercise_2_context_manager()
    # exercise_3_try_lock()
    # exercise_4_lock_performance()
    # exercise_5_bank_transfer()

    print("\n" + "=" * 60)
    print("Day 3 Solutions")
    print("=" * 60)
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("\n" + "=" * 60)
    print("CODING EXERCISES")
    print("=" * 60)
    print("Uncomment to run:")
    print("  coding_exercise_1_thread_safe_counter()")
    print("  coding_exercise_2_race_condition_demo()")
    # coding_exercise_1_thread_safe_counter()
    # coding_exercise_2_race_condition_demo()
    solution_coding_exercise_1_thread_safe_counter()
    solution_coding_exercise_2_race_condition_demo()

    print("\nAll solutions passed.")
