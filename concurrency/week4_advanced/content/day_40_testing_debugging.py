"""
Day 40: Testing and Debugging Concurrent Code
===============================================

Concurrent code is hard to test because the OS scheduler controls
thread interleaving. A program can pass a thousand runs and fail on
the next. This lesson covers four practical techniques:

1) NON-DETERMINISM -- A passing test does NOT prove correctness.
   A failing test you cannot reproduce is still a real bug. You need
   strategies that INCREASE the probability of exposing races.

    INTERVIEW: "How do you test concurrent code?" → Three strategies: (1) stress testing -- run the operation thousands of times with many threads to increase the probability of exposing races, (2) deterministic testing -- use Barrier and Event to force threads into the exact interleaving that triggers a bug, (3) runtime monitoring -- use faulthandler.dump_traceback_later() to detect deadlocks and threading.excepthook to catch silent thread crashes.

2) STRESS TESTING -- Run the racy operation many times with many
   threads. More iterations = more scheduling permutations explored.

3) faulthandler -- When threads deadlock, the process freezes silently.
   faulthandler.dump_traceback() dumps every thread's stack to stderr.
   faulthandler.dump_traceback_later(N) auto-dumps after N seconds.

4) threading.excepthook (3.8+) -- Unhandled thread exceptions print to
   stderr and silently kill the thread. Set threading.excepthook to a
   custom function to log, collect, or re-raise them.

5) DETERMINISTIC TESTING -- Use Barrier and Event to force threads into
   a precise execution order, guaranteeing the exact interleaving that
   triggers a bug. Inject sync hooks at dangerous read-write gaps.

    INTERVIEW: "Why is a passing concurrent test not proof of correctness?" → Thread scheduling is non-deterministic -- the OS chooses interleavings. A test may pass 10,000 times and fail on the 10,001st because that run happened to trigger the one dangerous interleaving. This is why stress testing with many iterations and deterministic interleaving tests are both necessary.
"""

import threading
import time
import faulthandler
import sys


# ---------------------------------------------------------------------------
# Demo 1: Stress testing to expose race conditions
# ---------------------------------------------------------------------------

class UnsafeCounter:
    """A deliberately racy counter -- no lock protection."""
    def __init__(self):
        self.value = 0

    def increment(self):
        current = self.value          # read
        self.value = current + 1      # write -- preemption here = lost update


class SafeCounter:
    """A properly synchronized counter."""
    def __init__(self):
        self.value = 0
        self._lock = threading.Lock()

    def increment(self):
        with self._lock:
            self.value += 1


def _run_trial(counter_class, n_threads, n_increments):
    """Spawn threads that all increment the same counter."""
    counter = counter_class()
    threads = []
    for _ in range(n_threads):
        t = threading.Thread(
            target=lambda: [counter.increment() for _ in range(n_increments)]
        )
        threads.append(t)
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return counter.value


def demo_stress_test():
    """Run a racy counter operation 100 times to expose races."""
    print("=" * 60)
    print("DEMO 1: Stress Testing for Race Conditions")
    print("=" * 60)

    trials, n_threads, n_incs = 100, 10, 100
    expected = n_threads * n_incs

    unsafe_fails = 0
    worst = 0
    for _ in range(trials):
        result = _run_trial(UnsafeCounter, n_threads, n_incs)
        if result != expected:
            unsafe_fails += 1
            worst = max(worst, expected - result)

    print(f"\nUnsafeCounter -- {trials} trials, expected {expected}:")
    print(f"  Failures : {unsafe_fails}/{trials}")
    if unsafe_fails:
        print(f"  Worst    : lost {worst} increments")

    safe_fails = sum(
        1 for _ in range(trials)
        if _run_trial(SafeCounter, n_threads, n_incs) != expected
    )
    print(f"\nSafeCounter -- {trials} trials:")
    print(f"  Failures : {safe_fails}/{trials}  ({'PASS' if safe_fails == 0 else 'BUG'})")


# ---------------------------------------------------------------------------
# Demo 2: faulthandler for debugging stuck threads
# ---------------------------------------------------------------------------

def _worker_that_hangs(lock_a, lock_b, ready):
    """Acquire lock_a then sleep -- simulates a thread about to deadlock."""
    lock_a.acquire()
    ready.set()
    time.sleep(0.05)
    lock_b.acquire()
    lock_b.release()
    lock_a.release()


def demo_faulthandler():
    """Use faulthandler.dump_traceback to debug stuck threads."""
    print("\n" + "=" * 60)
    print("DEMO 2: faulthandler -- Dumping Thread Tracebacks")
    print("=" * 60)

    lock_a, lock_b = threading.Lock(), threading.Lock()
    ready = threading.Event()

    t = threading.Thread(target=_worker_that_hangs,
                         args=(lock_a, lock_b, ready), name="HangWorker")
    t.start()
    ready.wait()

    print("\n--- faulthandler.dump_traceback() ---")
    faulthandler.dump_traceback(file=sys.stdout)
    print("--- end ---")
    print("\nEach thread's stack is shown. In a real deadlock you would")
    print("see threads stuck on lock.acquire().")

    t.join()
    print("\nTip: faulthandler.dump_traceback_later(10) auto-dumps after")
    print("10 seconds -- invaluable for CI timeout debugging.")


# ---------------------------------------------------------------------------
# Demo 3: threading.excepthook for exception logging
# ---------------------------------------------------------------------------

def demo_excepthook():
    """Set threading.excepthook for exception logging."""
    print("\n" + "=" * 60)
    print("DEMO 3: threading.excepthook -- Catching Thread Exceptions")
    print("=" * 60)

    caught = []
    original_hook = threading.excepthook

    def custom_hook(args):
        caught.append({
            "thread": args.thread.name if args.thread else "?",
            "error": f"{args.exc_type.__name__}: {args.exc_value}",
        })

    threading.excepthook = custom_hook

    def buggy(wid):
        if wid % 2 == 0:
            raise ValueError(f"Worker {wid} simulated crash")

    threads = [threading.Thread(target=buggy, args=(i,), name=f"W-{i}")
               for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    threading.excepthook = original_hook

    print(f"\nLaunched 6 threads (even ones crash). Caught: {len(caught)}")
    for c in caught:
        print(f"  [{c['thread']}] {c['error']}")
    print("\nWithout excepthook these errors vanish silently.")


# ---------------------------------------------------------------------------
# Demo 4: Deterministic testing with barriers and events
# ---------------------------------------------------------------------------

class BankAccount:
    """Account with an injectable test hook between read and write."""
    def __init__(self, balance):
        self.balance = balance
        self._hook = None

    def withdraw(self, amount):
        current = self.balance
        if self._hook:
            self._hook()           # test hook fires between read and write
        if current >= amount:
            self.balance = current - amount
            return True
        return False


def demo_deterministic_test():
    """Use barriers and events to force specific thread interleavings."""
    print("\n" + "=" * 60)
    print("DEMO 4: Deterministic Testing -- Barriers and Events")
    print("=" * 60)

    # Force both threads to read balance BEFORE either writes.
    barrier = threading.Barrier(2)
    account = BankAccount(balance=100)
    account._hook = lambda: barrier.wait()

    results = [None, None]

    def try_withdraw(idx, amt):
        results[idx] = account.withdraw(amt)

    t1 = threading.Thread(target=try_withdraw, args=(0, 70))
    t2 = threading.Thread(target=try_withdraw, args=(1, 70))
    t1.start(); t2.start()
    t1.join();  t2.join()

    print(f"\n  Balance=100, both withdraw 70:")
    print(f"  T1 success={results[0]}, T2 success={results[1]}")
    print(f"  Final balance: {account.balance}")
    both = results[0] and results[1]
    print(f"  Double-spend reproduced: {both}")
    if both:
        print("  The barrier forced both to read 100 before either wrote.")

    # Now prove the lock-protected version is safe.
    print("\n  --- With lock protection ---")
    lock = threading.Lock()
    account2 = BankAccount(balance=100)
    results2 = [None, None]

    def safe_withdraw(idx, amt):
        with lock:
            results2[idx] = account2.withdraw(amt)

    t3 = threading.Thread(target=safe_withdraw, args=(0, 70))
    t4 = threading.Thread(target=safe_withdraw, args=(1, 70))
    t3.start(); t4.start()
    t3.join();  t4.join()

    print(f"  T1 success={results2[0]}, T2 success={results2[1]}")
    print(f"  Final balance: {account2.balance}")
    print(f"  Exactly one succeeded: {sum(bool(r) for r in results2) == 1}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Day 29: Testing and Debugging Concurrent Code")
    print("=" * 60)

    demo_stress_test()
    demo_faulthandler()
    demo_excepthook()
    demo_deterministic_test()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
1. Non-determinism is the enemy. A test passing 99% of the time still
   has a bug -- you just have not hit the right interleaving yet.

2. Stress testing (many trials, many threads, minimal work) increases
   odds of exposing races. Run these in CI with high iteration counts.

3. faulthandler.dump_traceback() shows every thread's stack instantly.
   Use dump_traceback_later() in CI for automatic timeout diagnostics.

4. threading.excepthook (3.8+) intercepts silent thread deaths. Always
   install one in production so crashed threads do not go unnoticed.

5. Deterministic testing with Barrier/Event removes scheduler randomness.
   Inject sync hooks at dangerous code points to force the exact
   interleaving that triggers a bug -- flaky test becomes reliable.

6. Defense in depth: stress tests find unknown races, deterministic
   tests target known ones, faulthandler catches hangs, excepthook
   catches silent thread deaths. Use all four together.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: faulthandler — auto-dump stacks with dump_traceback_later to
#   catch hangs
#   https://docs.python.org/3/library/faulthandler.html
# - Python docs: threading.excepthook — catch exceptions that silently kill
#   worker threads
#   https://docs.python.org/3/library/threading.html#threading.excepthook
# - Python docs: Barrier objects — force a deterministic interleaving to
#   reproduce a race
#   https://docs.python.org/3/library/threading.html#barrier-objects
# =============================================================================
