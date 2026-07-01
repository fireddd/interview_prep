"""
Exercise -- Day 40: Testing Concurrent Code
=============================================
Concurrent code is hard to test because race conditions are non-deterministic.
This exercise covers three techniques: stress testing, barrier-based deterministic
testing, and building a reusable ConcurrencyTestRunner.

QUIZ (5 MCQs)
===============
Q1: Why is a single-run test often insufficient for concurrent code?
    a) Python threads are too slow
    b) Race conditions are non-deterministic and may not manifest every run
    c) The GIL prevents any real concurrency
    d) unittest does not support threads

Q2: What does a threading.Barrier do?
    a) Prevents threads from being created
    b) Blocks each thread until a specified number of threads have called wait()
    c) Locks a resource permanently
    d) Terminates threads that take too long

Q3: In stress testing, why use hundreds or thousands of iterations?
    a) To make the test slower    b) To increase the probability of exposing bugs
    c) To test benchmarks         d) To satisfy coverage tools

Q4: Which is a sign of a race condition in a concurrent counter?
    a) It always produces the correct result
    b) The final count after N increments is consistently N
    c) The final count after N increments is sometimes less than N
    d) Threads finish in the order they were started

Q5: Why run a test function multiple "trials" in a ConcurrencyTestRunner?
    a) To warm up the CPU cache
    b) To catch intermittent failures under specific thread schedules
    c) To measure average execution time
    d) To test different Python versions

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=c, Q5=b
"""

import threading

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Stress Test for a Thread-Safe Counter
# ---------------------------------------------------------------------------
# BuggyCounter increments without a lock (intentionally racy).
# SafeCounter uses a lock. Implement stress_test_counter that spawns
# num_threads threads, each incrementing increments_per_thread times.
# Return the final counter value.

class BuggyCounter:
    """Counter WITHOUT lock -- will show race conditions under stress."""
    def __init__(self):
        self.value = 0

    def increment(self):
        current = self.value
        current += 1
        self.value = current

class SafeCounter:
    """Counter WITH lock -- always produces the correct total."""
    def __init__(self):
        self.value = 0
        self._lock = threading.Lock()

    def increment(self):
        with self._lock:
            current = self.value
            current += 1
            self.value = current

def stress_test_counter(counter, num_threads=10, increments_per_thread=1000):
    """Spawn threads that all increment counter. Return final value."""
    # YOUR CODE HERE
    pass

# ---------------------------------------------------------------------------
# Exercise 2: Barrier-Based Deterministic Testing
# ---------------------------------------------------------------------------
# Write barrier_writer: each thread waits at the barrier, then appends its
# value to a shared list under a lock. Implement test_with_barrier that
# creates N threads and returns the shared list (length must equal N).

def barrier_writer(shared_list, barrier, value, lock):
    """Wait at barrier, then append value to shared_list under lock."""
    # YOUR CODE HERE
    pass

def test_with_barrier(num_threads=8):
    """Run barrier-synchronized writers and return the shared list."""
    # YOUR CODE HERE
    pass

# ---------------------------------------------------------------------------
# Exercise 3: Build a ConcurrencyTestRunner
# ---------------------------------------------------------------------------
# Accepts test_fn (callable returning bool). run(trials) executes it that
# many times, tracking passes, failures, exceptions. report() returns a
# dict with keys: total, passed, failed, exceptions.

class ConcurrencyTestRunner:
    """Runs a concurrency test multiple times to catch flaky failures."""
    def __init__(self, test_fn):
        # YOUR CODE HERE
        pass

    def run(self, trials=100):
        # YOUR CODE HERE
        pass

    def report(self):
        # YOUR CODE HERE
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def stress_test_counter_sol(counter, num_threads=10, increments_per_thread=1000):
    def worker():
        for _ in range(increments_per_thread):
            counter.increment()
    threads = [threading.Thread(target=worker) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return counter.value

def barrier_writer_sol(shared_list, barrier, value, lock):
    barrier.wait()
    with lock:
        shared_list.append(value)

def test_with_barrier_sol(num_threads=8):
    shared_list, barrier, lock = [], threading.Barrier(num_threads), threading.Lock()
    threads = [
        threading.Thread(target=barrier_writer_sol, args=(shared_list, barrier, i, lock))
        for i in range(num_threads)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return shared_list

class ConcurrencyTestRunnerSol:
    def __init__(self, test_fn):
        self.test_fn = test_fn
        self.passed = self.failed = 0
        self.exceptions = []

    def run(self, trials=100):
        self.passed = self.failed = 0
        self.exceptions = []
        for trial in range(trials):
            try:
                if self.test_fn():
                    self.passed += 1
                else:
                    self.failed += 1
            except Exception as exc:
                self.failed += 1
                self.exceptions.append((trial, exc))

    def report(self):
        return {
            "total": self.passed + self.failed, "passed": self.passed,
            "failed": self.failed, "exceptions": self.exceptions,
        }


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("Day 29: Testing Concurrent Code")
    print("=" * 60)

    # -- Exercise 1: stress test both counters --
    print("\n--- Exercise 1: Stress Test ---")
    expected = 10 * 1000
    buggy = BuggyCounter()
    br = stress_test_counter_sol(buggy, 10, 1000)
    print(f"BuggyCounter  -> {br:>6} / {expected}  "
          f"[{'PASS' if br == expected else 'RACE DETECTED'}]")
    safe = SafeCounter()
    sr = stress_test_counter_sol(safe, 10, 1000)
    print(f"SafeCounter   -> {sr:>6} / {expected}  "
          f"[{'PASS' if sr == expected else 'FAIL'}]")

    # -- Exercise 2: barrier-based testing --
    print("\n--- Exercise 2: Barrier-Based Deterministic Testing ---")
    result_list = test_with_barrier_sol(8)
    print(f"Shared list length: {len(result_list)} (expected 8)")
    print(f"Values present: {sorted(result_list)}")
    assert len(result_list) == 8, "Barrier test failed!"
    print("Barrier test PASSED.")

    # -- Exercise 3: ConcurrencyTestRunner --
    print("\n--- Exercise 3: ConcurrencyTestRunner ---")

    def safe_test():
        c = SafeCounter()
        stress_test_counter_sol(c, num_threads=5, increments_per_thread=200)
        return c.value == 1000

    def buggy_test():
        c = BuggyCounter()
        stress_test_counter_sol(c, num_threads=5, increments_per_thread=200)
        return c.value == 1000

    for label, fn in [("SafeCounter", safe_test), ("BuggyCounter", buggy_test)]:
        runner = ConcurrencyTestRunnerSol(fn)
        runner.run(trials=20)
        r = runner.report()
        print(f"{label:13s} trials={r['total']}, passed={r['passed']}, "
              f"failed={r['failed']}")
        if r["failed"] > 0:
            print(f"  -> {label} race condition caught by the runner!")

    print("\n" + "=" * 60)
    print("All demonstrations complete.")
    print("=" * 60)
