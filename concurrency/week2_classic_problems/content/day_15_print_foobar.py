"""
Day 15: Print FooBar Alternately (LeetCode 1115)
==================================================

Two threads are given functions foo() and bar() respectively.  Thread A
calls foo() and Thread B calls bar().  They must alternate output so the
result is always "foobar" repeated n times:

    foobarfoobarfoobar...

This teaches TURN-BASED SYNCHRONIZATION: two threads must take strict
turns, where each thread waits for the other to finish before proceeding.

=============================================================================
APPROACHES
=============================================================================

1) TWO EVENTS (explicit turn passing)
   - event_foo starts SET (Thread A goes first).
   - event_bar starts CLEAR.
   - Thread A: wait(event_foo) → print "foo" → set(event_bar) → clear(event_foo)
   - Thread B: wait(event_bar) → print "bar" → set(event_foo) → clear(event_bar)

2) LOCK + CONDITION (wait/notify)
   - A shared variable `turn` tracks whose turn it is.
   - Each thread waits on a condition until turn == its turn.
   - After printing, it flips `turn` and notifies the other.

3) SEMAPHORES (counting signals)
   - sem_foo starts at 1 (Thread A can go).
   - sem_bar starts at 0 (Thread B must wait).
   - Thread A: acquire(sem_foo) → print "foo" → release(sem_bar)
   - Thread B: acquire(sem_bar) → print "bar" → release(sem_foo)

4) BARRIER (parties=2)
   - Thread A: print "foo" → barrier.wait()
   - Thread B: barrier.wait() → print "bar"
   - After both hit the barrier, the cycle repeats.
   - Requires careful ordering: foo must print BEFORE the barrier.

All four approaches enforce the same invariant: "foo" always precedes
"bar" in each cycle.

=============================================================================
GENERALIZATION
=============================================================================

This pattern generalizes to K threads printing K different strings in a
fixed round-robin order.  Use K semaphores (or K-1 events), where
semaphore[i] starts at 1 for i=0 and 0 for all others.  Thread i
acquires semaphore[i], prints, then releases semaphore[(i+1) % K].

    INTERVIEW: "How do you implement turn-based synchronization between
    two threads?" → Use two semaphores (or events) as a ping-pong gate.
    Semaphore A starts at 1, semaphore B starts at 0. Thread 1 acquires
    A, does its work, releases B. Thread 2 acquires B, does its work,
    releases A. This creates strict alternation with zero busy-waiting.
    The pattern generalizes to K threads with K semaphores in a ring.
"""

import threading
import time


# ---------------------------------------------------------------------------
# Solution 1: Two Events
# ---------------------------------------------------------------------------

class FooBarEvents:
    """LeetCode 1115 solution using two threading.Events."""

    def __init__(self, n: int):
        self.n = n
        self.event_foo = threading.Event()
        self.event_bar = threading.Event()
        self.event_foo.set()  # foo goes first
        self.output = []

    def foo(self):
        for _ in range(self.n):
            self.event_foo.wait()
            self.event_foo.clear()
            self.output.append("foo")
            self.event_bar.set()

    def bar(self):
        for _ in range(self.n):
            self.event_bar.wait()
            self.event_bar.clear()
            self.output.append("bar")
            self.event_foo.set()


# ---------------------------------------------------------------------------
# Solution 2: Condition Variable
# ---------------------------------------------------------------------------

class FooBarCondition:
    """LeetCode 1115 solution using a Condition variable."""

    def __init__(self, n: int):
        self.n = n
        self.turn = "foo"
        self.cond = threading.Condition()
        self.output = []

    def foo(self):
        for _ in range(self.n):
            with self.cond:
                self.cond.wait_for(lambda: self.turn == "foo")
                self.output.append("foo")
                self.turn = "bar"
                self.cond.notify()

    def bar(self):
        for _ in range(self.n):
            with self.cond:
                self.cond.wait_for(lambda: self.turn == "bar")
                self.output.append("bar")
                self.turn = "foo"
                self.cond.notify()


# ---------------------------------------------------------------------------
# Solution 3: Semaphores
# ---------------------------------------------------------------------------

class FooBarSemaphore:
    """LeetCode 1115 solution using two Semaphores."""

    def __init__(self, n: int):
        self.n = n
        self.sem_foo = threading.Semaphore(1)  # foo goes first
        self.sem_bar = threading.Semaphore(0)  # bar waits
        self.output = []

    def foo(self):
        for _ in range(self.n):
            self.sem_foo.acquire()
            self.output.append("foo")
            self.sem_bar.release()

    def bar(self):
        for _ in range(self.n):
            self.sem_bar.acquire()
            self.output.append("bar")
            self.sem_foo.release()


# ---------------------------------------------------------------------------
# Solution 4: Barrier
# ---------------------------------------------------------------------------

class FooBarBarrier:
    """LeetCode 1115 solution using a Barrier."""

    def __init__(self, n: int):
        self.n = n
        self.barrier = threading.Barrier(2)
        self.output = []
        self.lock = threading.Lock()

    def foo(self):
        for _ in range(self.n):
            with self.lock:
                self.output.append("foo")
            self.barrier.wait()

    def bar(self):
        for _ in range(self.n):
            self.barrier.wait()
            with self.lock:
                self.output.append("bar")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

def demo_all_solutions():
    """Run all 4 solutions and verify correctness."""

    solutions = [
        ("Events", FooBarEvents),
        ("Condition", FooBarCondition),
        ("Semaphore", FooBarSemaphore),
        ("Barrier", FooBarBarrier),
    ]

    n = 5
    expected = []
    for _ in range(n):
        expected.extend(["foo", "bar"])

    print("=" * 60)
    print(f"Print FooBar Alternately -- n={n}")
    print(f"Expected: {''.join(expected)}")
    print("=" * 60)

    for name, cls in solutions:
        fb = cls(n)
        t1 = threading.Thread(target=fb.foo)
        t2 = threading.Thread(target=fb.bar)

        # Start bar first to prove synchronization works
        t2.start()
        time.sleep(0.01)
        t1.start()

        t1.join()
        t2.join()

        result = "".join(fb.output)
        status = "✓" if fb.output == expected else "✗"
        print(f"  {status} {name:12s}: {result}")
        assert fb.output == expected, f"{name} failed: {fb.output}"

    print()


def demo_generalized_k_threads():
    """Generalize to K threads printing K different strings in order."""

    print("=" * 60)
    print("Generalized: K threads, round-robin printing")
    print("=" * 60)

    strings = ["fizz", "buzz", "woof"]
    k = len(strings)
    n = 4  # rounds
    output = []
    lock = threading.Lock()

    sems = [threading.Semaphore(1 if i == 0 else 0) for i in range(k)]

    def worker(idx):
        for _ in range(n):
            sems[idx].acquire()
            with lock:
                output.append(strings[idx])
            sems[(idx + 1) % k].release()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(k)]
    for t in reversed(threads):
        t.start()
    for t in threads:
        t.join()

    expected = []
    for _ in range(n):
        expected.extend(strings)

    result = "".join(output)
    print(f"  Output:   {result}")
    print(f"  Expected: {''.join(expected)}")
    assert output == expected
    print(f"  ✓ {k} threads, {n} rounds, strict round-robin order\n")


if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  DAY 15: PRINT FOOBAR ALTERNATELY (LeetCode 1115)")
    print("*" * 60)
    print()

    demo_all_solutions()
    demo_generalized_k_threads()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. TURN-BASED SYNC = TWO SEMAPHORES (simplest)
       sem_a(1), sem_b(0).  A acquires sem_a, releases sem_b.
       B acquires sem_b, releases sem_a.  Clean ping-pong.

    2. EVENTS WORK BUT NEED clear()
       Unlike semaphores, events must be explicitly cleared after each
       use to reset for the next cycle.

    3. CONDITION VARIABLES ARE MORE FLEXIBLE
       Use wait_for(predicate) to express complex turn logic.  Better
       when the ordering rule is more than simple alternation.

    4. BARRIERS SYNCHRONIZE BUT DON'T ORDER
       A barrier ensures both threads reach a point, but you need extra
       logic (lock + ordering) to guarantee who prints first.

    5. GENERALIZES TO K THREADS WITH K SEMAPHORES
       Thread i: acquire(sem[i]) → work → release(sem[(i+1)%K]).
       Start with sem[0]=1, all others=0.  Works for any fixed rotation.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Event objects — the primitive behind explicit turn-passing
#   between two threads —
#   https://docs.python.org/3/library/threading.html#event-objects
# - Python docs — Condition objects — turn-based alternation via a shared
#   predicate plus notify —
#   https://docs.python.org/3/library/threading.html#condition-objects
# =============================================================================
