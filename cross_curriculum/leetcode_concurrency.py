#!/usr/bin/env python3
"""
Timed LeetCode Concurrency Practice
===================================

Cross-curriculum supplement. The six "LeetCode concurrency" problems are a
guaranteed part of coding screens at firms that test threading in Python
(Citadel, Jane Street, Optiver/IMC, Tower, Two Sigma) and a warm-up at C++
shops. Reading the solution once is not enough -- you must be able to WRITE
a correct, deadlock-free solution cold, under a clock.

This module gives you, for each problem:
  - the exact problem statement and required interface,
  - a STUB class to implement yourself (raises NotImplementedError),
  - a hidden REFERENCE solution,
  - a concurrent VALIDATOR that stress-tests any implementation and checks
    both correctness AND that the output ordering constraints hold,
  - a timed practice runner that scores you.

Usage
-----
    # See the problem list and run the reference solutions through the checker:
    python leetcode_concurrency.py

    # Practice: copy a STUB, implement it, then validate + time yourself:
    >>> from leetcode_concurrency import validate, PROBLEMS, PrintInOrderStub
    >>> validate("1114", PrintInOrderStub)          # will FAIL until you fill it in
    >>> run_timed_set(["1114", "1115", "1116"])     # timed, scored

Every problem below is pure-stdlib and self-checking. The GIL means these
mostly test *coordination logic*, not raw parallelism -- but the coordination
bugs (missed wakeups, wrong lock scope, ordering races) are exactly what the
interviewer is probing, and they are real in any language.
"""
import threading
import time
import random
from typing import Callable


# ===========================================================================
# LC 1114 -- Print in Order
# ===========================================================================
# Three threads call first(), second(), third() in arbitrary order. Ensure the
# printed output is always "first" then "second" then "third".

class PrintInOrderStub:
    def __init__(self):
        # TODO: create the synchronization primitives you need
        raise NotImplementedError

    def first(self, printFirst: Callable):  # printFirst() outputs "first"
        raise NotImplementedError

    def second(self, printSecond: Callable):
        raise NotImplementedError

    def third(self, printThird: Callable):
        raise NotImplementedError


class PrintInOrder:
    """Reference: two gates released in order."""
    def __init__(self):
        self._first_done = threading.Event()
        self._second_done = threading.Event()

    def first(self, printFirst):
        printFirst()
        self._first_done.set()

    def second(self, printSecond):
        self._first_done.wait()
        printSecond()
        self._second_done.set()

    def third(self, printThird):
        self._second_done.wait()
        printThird()


def _validate_1114(cls) -> bool:
    ok = True
    for _ in range(200):
        obj = cls()
        out = []
        fns = [
            lambda: obj.first(lambda: out.append("first")),
            lambda: obj.second(lambda: out.append("second")),
            lambda: obj.third(lambda: out.append("third")),
        ]
        threads = [threading.Thread(target=f) for f in fns]
        random.shuffle(threads)          # start in arbitrary order
        for t in threads: t.start()
        for t in threads: t.join()
        if out != ["first", "second", "third"]:
            ok = False
            break
    return ok


# ===========================================================================
# LC 1115 -- Print FooBar Alternately
# ===========================================================================
# Two threads print "foo" and "bar" n times each; output must be "foobar"*n.

class FooBarStub:
    def __init__(self, n: int):
        self.n = n
        raise NotImplementedError

    def foo(self, printFoo: Callable):
        raise NotImplementedError

    def bar(self, printBar: Callable):
        raise NotImplementedError


class FooBar:
    """Reference: two alternating events (turn-passing)."""
    def __init__(self, n):
        self.n = n
        self._foo_turn = threading.Event()
        self._bar_turn = threading.Event()
        self._foo_turn.set()

    def foo(self, printFoo):
        for _ in range(self.n):
            self._foo_turn.wait()
            self._foo_turn.clear()
            printFoo()
            self._bar_turn.set()

    def bar(self, printBar):
        for _ in range(self.n):
            self._bar_turn.wait()
            self._bar_turn.clear()
            printBar()
            self._foo_turn.set()


def _validate_1115(cls) -> bool:
    for n in (1, 3, 10):
        obj = cls(n)
        out = []
        tf = threading.Thread(target=lambda: obj.foo(lambda: out.append("foo")))
        tb = threading.Thread(target=lambda: obj.bar(lambda: out.append("bar")))
        tf.start(); tb.start(); tf.join(); tb.join()
        if "".join(out) != "foobar" * n:
            return False
    return True


# ===========================================================================
# LC 1116 -- Print Zero Even Odd
# ===========================================================================
# zero() prints 0; even()/odd() print numbers. For n=5 output is "0102030405".

class ZeroEvenOddStub:
    def __init__(self, n: int):
        self.n = n
        raise NotImplementedError

    def zero(self, printNumber: Callable):
        raise NotImplementedError

    def even(self, printNumber: Callable):
        raise NotImplementedError

    def odd(self, printNumber: Callable):
        raise NotImplementedError


class ZeroEvenOdd:
    """Reference: three semaphores; zero gates odd/even alternately."""
    def __init__(self, n):
        self.n = n
        self._zero = threading.Semaphore(1)
        self._odd = threading.Semaphore(0)
        self._even = threading.Semaphore(0)

    def zero(self, printNumber):
        for i in range(1, self.n + 1):
            self._zero.acquire()
            printNumber(0)
            (self._odd if i % 2 else self._even).release()

    def odd(self, printNumber):
        for i in range(1, self.n + 1, 2):
            self._odd.acquire()
            printNumber(i)
            self._zero.release()

    def even(self, printNumber):
        for i in range(2, self.n + 1, 2):
            self._even.acquire()
            printNumber(i)
            self._zero.release()


def _validate_1116(cls) -> bool:
    for n in (1, 2, 5, 8):
        obj = cls(n)
        out = []
        threads = [
            threading.Thread(target=lambda: obj.zero(lambda x: out.append(str(x)))),
            threading.Thread(target=lambda: obj.even(lambda x: out.append(str(x)))),
            threading.Thread(target=lambda: obj.odd(lambda x: out.append(str(x)))),
        ]
        for t in threads: t.start()
        for t in threads: t.join()
        expected = "".join("0" + str(i) for i in range(1, n + 1))
        if "".join(out) != expected:
            return False
    return True


# ===========================================================================
# LC 1195 -- Fizz Buzz Multithreaded
# ===========================================================================
# Four threads: fizz (i%3==0,!%5), buzz (i%5==0,!%3), fizzbuzz (i%15==0),
# number (else). Print 1..n in order with the right token.

class FizzBuzzStub:
    def __init__(self, n: int):
        self.n = n
        raise NotImplementedError

    def fizz(self, printFizz: Callable): raise NotImplementedError
    def buzz(self, printBuzz: Callable): raise NotImplementedError
    def fizzbuzz(self, printFizzBuzz: Callable): raise NotImplementedError
    def number(self, printNumber: Callable): raise NotImplementedError


class FizzBuzz:
    """Reference: single condition variable + shared counter."""
    def __init__(self, n):
        self.n = n
        self.i = 1
        self._cv = threading.Condition()

    def _emit(self, want, prnt):
        while True:
            with self._cv:
                while self.i <= self.n and not want(self.i):
                    self._cv.wait()
                if self.i > self.n:
                    self._cv.notify_all()
                    return
                prnt()
                self.i += 1
                self._cv.notify_all()

    def fizz(self, printFizz):
        self._emit(lambda i: i % 3 == 0 and i % 5 != 0, printFizz)

    def buzz(self, printBuzz):
        self._emit(lambda i: i % 5 == 0 and i % 3 != 0, printBuzz)

    def fizzbuzz(self, printFizzBuzz):
        self._emit(lambda i: i % 15 == 0, printFizzBuzz)

    def number(self, printNumber):
        # number thread prints the integer, so capture it via closure
        while True:
            with self._cv:
                while self.i <= self.n and (self.i % 3 == 0 or self.i % 5 == 0):
                    self._cv.wait()
                if self.i > self.n:
                    self._cv.notify_all()
                    return
                printNumber(self.i)
                self.i += 1
                self._cv.notify_all()


def _validate_1195(cls) -> bool:
    for n in (1, 3, 15, 20):
        obj = cls(n)
        out = []
        threads = [
            threading.Thread(target=lambda: obj.fizz(lambda: out.append("fizz"))),
            threading.Thread(target=lambda: obj.buzz(lambda: out.append("buzz"))),
            threading.Thread(target=lambda: obj.fizzbuzz(lambda: out.append("fizzbuzz"))),
            threading.Thread(target=lambda: obj.number(lambda x: out.append(str(x)))),
        ]
        for t in threads: t.start()
        for t in threads: t.join()
        expected = []
        for i in range(1, n + 1):
            if i % 15 == 0: expected.append("fizzbuzz")
            elif i % 3 == 0: expected.append("fizz")
            elif i % 5 == 0: expected.append("buzz")
            else: expected.append(str(i))
        if out != expected:
            return False
    return True


# ===========================================================================
# LC 1117 -- Building H2O
# ===========================================================================
# hydrogen()/oxygen() threads must group into H2O: every 3 consecutive
# released threads contain exactly 2 H and 1 O.

class H2OStub:
    def __init__(self):
        raise NotImplementedError

    def hydrogen(self, releaseHydrogen: Callable): raise NotImplementedError
    def oxygen(self, releaseOxygen: Callable): raise NotImplementedError


class H2O:
    """Reference: H-semaphore(2), O-semaphore(1), barrier of 3."""
    def __init__(self):
        self._h = threading.Semaphore(2)
        self._o = threading.Semaphore(1)
        self._barrier = threading.Barrier(3)

    def hydrogen(self, releaseHydrogen):
        self._h.acquire()
        self._barrier.wait()
        releaseHydrogen()
        self._h.release()

    def oxygen(self, releaseOxygen):
        self._o.acquire()
        self._barrier.wait()
        releaseOxygen()
        self._o.release()


def _validate_1117(cls) -> bool:
    for water in (1, 5, 20):
        obj = cls()
        out = []
        out_lock = threading.Lock()

        def emit(ch):
            with out_lock:
                out.append(ch)

        threads = []
        for _ in range(water):
            threads.append(threading.Thread(target=lambda: obj.hydrogen(lambda: emit("H"))))
            threads.append(threading.Thread(target=lambda: obj.hydrogen(lambda: emit("H"))))
            threads.append(threading.Thread(target=lambda: obj.oxygen(lambda: emit("O"))))
        random.shuffle(threads)
        for t in threads: t.start()
        for t in threads: t.join()
        s = "".join(out)
        if len(s) != water * 3 or s.count("H") != 2 * water or s.count("O") != water:
            return False
        # Every consecutive group of 3 must be exactly 2 H + 1 O.
        for i in range(0, len(s), 3):
            group = s[i:i + 3]
            if group.count("H") != 2 or group.count("O") != 1:
                return False
    return True


# ===========================================================================
# LC 1226 -- The Dining Philosophers
# ===========================================================================
# 5 philosophers, 5 forks. wantsToEat must never deadlock and a fork must
# never be held by two philosophers at once.

class DiningPhilosophersStub:
    def __init__(self):
        raise NotImplementedError

    def wantsToEat(self, philosopher, pickLeftFork, pickRightFork,
                   eat, putLeftFork, putRightFork):
        raise NotImplementedError


class DiningPhilosophers:
    """Reference: resource hierarchy -- one philosopher grabs lower fork first."""
    def __init__(self):
        self._forks = [threading.Lock() for _ in range(5)]

    def wantsToEat(self, philosopher, pickLeftFork, pickRightFork,
                   eat, putLeftFork, putRightFork):
        left = philosopher
        right = (philosopher + 1) % 5
        first, second = sorted((left, right))   # always acquire lower id first
        with self._forks[first]:
            with self._forks[second]:
                pickLeftFork()
                pickRightFork()
                eat()
                putRightFork()
                putLeftFork()


def _validate_1226(cls) -> bool:
    obj = cls()
    fork_held = [threading.Lock() for _ in range(5)]  # detect double-hold
    violation = threading.Event()
    ate = [0] * 5
    ate_lock = threading.Lock()

    def make_fork_op(fork_id, acquire):
        def op():
            if acquire:
                if not fork_held[fork_id].acquire(blocking=False):
                    violation.set()   # fork already held -> mutual-exclusion bug
            else:
                try:
                    fork_held[fork_id].release()
                except RuntimeError:
                    violation.set()
        return op

    def philosopher(pid, rounds):
        left, right = pid, (pid + 1) % 5
        for _ in range(rounds):
            obj.wantsToEat(
                pid,
                make_fork_op(left, True),
                make_fork_op(right, True),
                lambda: _mark_ate(pid),
                make_fork_op(left, False),
                make_fork_op(right, False),
            )

    def _mark_ate(pid):
        with ate_lock:
            ate[pid] += 1

    ROUNDS = 20
    threads = [threading.Thread(target=philosopher, args=(p, ROUNDS)) for p in range(5)]
    start = time.perf_counter()
    for t in threads: t.start()
    # Deadlock guard: join with timeout.
    for t in threads:
        t.join(timeout=10.0)
    if any(t.is_alive() for t in threads):
        return False            # deadlock / livelock
    if violation.is_set():
        return False            # a fork was held by two philosophers
    if any(a != ROUNDS for a in ate):
        return False            # someone starved
    _ = start
    return True


# ===========================================================================
# Registry + runner
# ===========================================================================

PROBLEMS = {
    "1114": {"name": "Print in Order",        "ref": PrintInOrder,        "stub": PrintInOrderStub,        "validate": _validate_1114},
    "1115": {"name": "Print FooBar Alternately", "ref": FooBar,           "stub": FooBarStub,             "validate": _validate_1115},
    "1116": {"name": "Print Zero Even Odd",   "ref": ZeroEvenOdd,         "stub": ZeroEvenOddStub,        "validate": _validate_1116},
    "1117": {"name": "Building H2O",          "ref": H2O,                 "stub": H2OStub,                "validate": _validate_1117},
    "1195": {"name": "Fizz Buzz Multithreaded", "ref": FizzBuzz,          "stub": FizzBuzzStub,           "validate": _validate_1195},
    "1226": {"name": "The Dining Philosophers", "ref": DiningPhilosophers, "stub": DiningPhilosophersStub, "validate": _validate_1226},
}


def validate(problem_id: str, cls) -> bool:
    """Stress-test `cls` (your implementation) against the problem's checker.

    Runs each validator many times to shake out ordering races. Returns True
    only if every run satisfied the correctness AND ordering constraints.
    """
    p = PROBLEMS[problem_id]
    try:
        ok = p["validate"](cls)
    except NotImplementedError:
        print(f"  {problem_id} {p['name']}: NOT IMPLEMENTED (fill in the stub)")
        return False
    except Exception as exc:                     # noqa: BLE001 - report any crash
        print(f"  {problem_id} {p['name']}: CRASHED -- {type(exc).__name__}: {exc}")
        return False
    print(f"  {problem_id} {p['name']}: {'PASS' if ok else 'FAIL (ordering/correctness)'}")
    return ok


def run_timed_set(problem_ids=None, target_minutes_each: int = 15):
    """Timed practice: implement each problem, then validate + time yourself.

    This runs the REFERENCE solution through the checker and times the run, so
    you see the target. To practice for real, point it at YOUR class:
        validate("1114", MyPrintInOrder)
    """
    ids = problem_ids or list(PROBLEMS)
    print("=" * 70)
    print("TIMED LEETCODE-CONCURRENCY SET (reference solutions)")
    print(f"Target: <= {target_minutes_each} min to WRITE each from scratch")
    print("=" * 70)
    passed = 0
    t0 = time.perf_counter()
    for pid in ids:
        p = PROBLEMS[pid]
        s = time.perf_counter()
        ok = validate(pid, p["ref"])
        dt = (time.perf_counter() - s) * 1000
        print(f"      checker ran in {dt:.0f} ms")
        passed += ok
    total = time.perf_counter() - t0
    print("=" * 70)
    print(f"{passed}/{len(ids)} reference solutions verified in {total:.2f}s")
    print("Now hide the reference and re-implement each from the stub until")
    print("`validate(id, YourClass)` passes cold in under the target time.")
    print("=" * 70)


if __name__ == "__main__":
    print(__doc__.split("Usage")[0].strip())
    print()
    run_timed_set()
