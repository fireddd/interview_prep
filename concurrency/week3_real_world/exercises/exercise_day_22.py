"""
Exercise -- Day 22: Thread-Safe Singleton
==========================================

A Singleton ensures only one instance of a class exists. In a multithreaded
program, naive implementations break because two threads can pass the
"if instance is None" check simultaneously, each creating a separate object.
This exercise explores how to make singletons thread-safe using locks.

================================================================================
QUIZ -- 5 Multiple Choice Questions
================================================================================

Q1: What is the core problem with a naive singleton in a multithreaded program?

    A) Python does not allow class-level attributes
    B) Two threads can both see _instance as None and each create an object
    C) The GIL prevents any singleton from working
    D) Threads cannot access class methods

Q2: What does acquiring a Lock before creating the instance guarantee?

    A) The instance is created faster
    B) Only one thread executes the creation block at a time
    C) The instance is automatically cached in every thread
    D) No other thread can ever read the instance

Q3: In double-checked locking, why do we check _instance twice?

    A) The first check is always wrong
    B) To avoid acquiring the lock when the instance already exists
    C) Python requires two checks for any conditional
    D) The second check runs in a different process

Q4: What happens if you do NOT use a lock and 10 threads call get_instance()
    at the same time on a fresh singleton class?

    A) Exactly one instance is always created thanks to the GIL
    B) A deadlock occurs
    C) Multiple instances may be created, violating the singleton guarantee
    D) Python raises a RuntimeError

Q5: Which threading primitive is most appropriate for protecting singleton
    creation?

    A) threading.Event
    B) threading.Barrier
    C) threading.Lock (or RLock)
    D) threading.Timer

Answers: Q1=B, Q2=B, Q3=B, Q4=C, Q5=C
(Q4 note: the GIL does NOT guarantee atomicity of check-then-create.)

================================================================================
EXERCISES
================================================================================
"""

import threading


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Singleton with Lock
# ---------------------------------------------------------------------------
# Implement a class DatabaseConnection that guarantees only one instance is
# ever created, even when multiple threads call get_instance() concurrently.
# Use a threading.Lock to protect the critical section.
#
# Requirements:
#   - A class-level _instance attribute (initially None)
#   - A class-level _lock (threading.Lock)
#   - A classmethod get_instance(cls) that acquires the lock, checks if
#     _instance is None, creates it if needed, and returns _instance
#   - The __init__ should store a fake connection id using id(self)
# ---------------------------------------------------------------------------

class DatabaseConnection:
    """TODO: Implement a thread-safe singleton using a Lock."""
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Double-Checked Locking Singleton
# ---------------------------------------------------------------------------
# Implement a class AppConfig using the double-checked locking pattern.
# The first check happens WITHOUT the lock (fast path). Only if _instance is
# None do we acquire the lock and check again before creating.
#
# Requirements:
#   - Class-level _instance = None and _lock = threading.Lock()
#   - classmethod get_instance(cls) with two checks on _instance:
#       1) if _instance is None  (no lock held -- fast path)
#       2) acquire lock, then if _instance is None again, create it
#   - __init__ stores a settings dict: {"theme": "dark", "lang": "en"}
# ---------------------------------------------------------------------------

class AppConfig:
    """TODO: Implement a singleton with double-checked locking."""
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Test Single Instance with 10 Threads
# ---------------------------------------------------------------------------
# Write a function test_singleton_thread_safety that:
#   1) Resets DatabaseConnection._instance to None (fresh start)
#   2) Spawns 10 threads, each calling DatabaseConnection.get_instance()
#      and appending the returned object to a shared results list
#   3) Joins all threads
#   4) Asserts that every entry in results is the exact same object
#   5) Prints "PASS" if the assertion holds, "FAIL" otherwise
# ---------------------------------------------------------------------------

def test_singleton_thread_safety():
    """TODO: Verify that DatabaseConnection produces one instance across
    10 concurrent threads."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
#
#
#
#
#
#
#

# ---------------------------------------------------------------------------
# Solution 1: Singleton with Lock
# ---------------------------------------------------------------------------

class DatabaseConnectionSolution:
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.connection_id = id(self)

    @classmethod
    def get_instance(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
        return cls._instance


# ---------------------------------------------------------------------------
# Solution 2: Double-Checked Locking Singleton
# ---------------------------------------------------------------------------

class AppConfigSolution:
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.settings = {"theme": "dark", "lang": "en"}

    @classmethod
    def get_instance(cls):
        if cls._instance is None:              # fast path -- no lock
            with cls._lock:
                if cls._instance is None:      # second check under lock
                    cls._instance = cls()
        return cls._instance


# ---------------------------------------------------------------------------
# Solution 3: Test Single Instance with 10 Threads
# ---------------------------------------------------------------------------

def test_singleton_thread_safety_solution():
    DatabaseConnectionSolution._instance = None
    results = []
    lock = threading.Lock()

    def worker():
        instance = DatabaseConnectionSolution.get_instance()
        with lock:
            results.append(instance)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    first = results[0]
    if all(obj is first for obj in results):
        print("PASS -- all 10 threads received the same instance")
        print(f"  connection_id: {first.connection_id}")
    else:
        unique = len(set(id(o) for o in results))
        print(f"FAIL -- got {unique} distinct instances instead of 1")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 18: Thread-Safe Singleton -- Solution Verification")
    print("=" * 60)

    print("\n[Exercise 1] DatabaseConnectionSolution with Lock:")
    a = DatabaseConnectionSolution.get_instance()
    b = DatabaseConnectionSolution.get_instance()
    print(f"  a is b? {a is b}  (expected True)")

    print("\n[Exercise 2] AppConfigSolution with double-checked locking:")
    AppConfigSolution._instance = None
    c = AppConfigSolution.get_instance()
    d = AppConfigSolution.get_instance()
    print(f"  c is d? {c is d}  (expected True)")
    print(f"  settings: {c.settings}")

    print("\n[Exercise 3] Thread-safety test with 10 threads:")
    test_singleton_thread_safety_solution()

    print("\nAll checks complete.")
