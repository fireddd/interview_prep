"""
Day 16: FizzBuzz Multithreaded (LeetCode 1195)
================================================

Topics Covered:
    1. Problem statement: 4 threads must cooperate to print FizzBuzz
    2. Challenge: ensuring correct ordering with multiple threads
    3. Solution with Condition Variable + shared state
    4. Solution with Events/Barriers

=============================================================================
1. PROBLEM STATEMENT
=============================================================================

    Given n, four threads run concurrently:

        Thread A  -- prints "fizz"      for multiples of 3 (not 15)
        Thread B  -- prints "buzz"      for multiples of 5 (not 15)
        Thread C  -- prints "fizzbuzz"  for multiples of 15
        Thread D  -- prints the number  for everything else

    Together they must produce the standard FizzBuzz sequence in order:
        1, 2, fizz, 4, buzz, fizz, 7, 8, fizz, buzz, 11, fizz, 13, 14,
        fizzbuzz, 16, ...

    Each thread has a callback (e.g., print_fizz) and must call it at the
    right moment. No thread may call its callback out of turn.

=============================================================================
2. THE CHALLENGE: CORRECT ORDERING
=============================================================================

    Naive approach -- all 4 threads spin in a loop checking a shared counter.
    Problems:
        - Race condition on the counter if unprotected.
        - Even with a lock, threads may execute out of order (thread D could
          run before thread C when i=15).
        - Busy-waiting wastes CPU.

    We need a mechanism where:
        (a) Exactly one thread acts per value of i.
        (b) That thread signals the others to advance.
        (c) No thread skips ahead or falls behind.

=============================================================================
3. SOLUTION: CONDITION VARIABLE + SHARED STATE
=============================================================================

    Shared state:
        current = 1          # the current number in the sequence
        cv = Condition()     # protects current, coordinates threads

    Each thread loops from 1..n:
        with cv:
            while current != i or not my_turn(current):
                cv.wait()
            callback()       # print fizz / buzz / fizzbuzz / number
            current += 1
            cv.notify_all()  # wake all threads to check the next value

    notify_all() is essential: we cannot predict WHICH thread should act
    next, so all must wake, check, and exactly one proceeds.

    This mirrors the classic "turn-based" Condition Variable pattern from
    Day 5: while-loop guards against spurious wakeups AND wrong-turn wakeups.

=============================================================================
4. SOLUTION: EVENTS PER THREAD
=============================================================================

    Alternative: use one threading.Event per thread role. A coordinator (or
    the previous thread itself) sets the correct event for each value of i.

        events = {
            "fizz":     Event(),
            "buzz":     Event(),
            "fizzbuzz": Event(),
            "number":   Event(),
        }

    Each thread waits on its own event, prints, then clears it and sets a
    "done" event so the coordinator can advance. This avoids the thundering
    herd of notify_all() -- only the correct thread wakes per step.

    Trade-off: slightly more objects, but zero spurious wakeups.

    INTERVIEW: "How do you coordinate multiple threads where exactly one
    must act per step?" → Use a Condition variable with a shared counter.
    Each thread waits in a while-loop until the counter indicates it is
    their turn, performs the action, increments the counter, and calls
    notify_all() so all threads re-evaluate. The while-loop guards
    against spurious and wrong-turn wakeups.
"""

import threading
import time


# =============================================================================
# HELPER: single-threaded FizzBuzz reference
# =============================================================================

def fizzbuzz_reference(n):
    """Return the correct FizzBuzz sequence as a list of strings."""
    result = []
    for i in range(1, n + 1):
        if i % 15 == 0:
            result.append("fizzbuzz")
        elif i % 3 == 0:
            result.append("fizz")
        elif i % 5 == 0:
            result.append("buzz")
        else:
            result.append(str(i))
    return result


# =============================================================================
# DEMO 1: FizzBuzz with Condition Variable
# =============================================================================

def demo_fizzbuzz_condition():
    """Solve the multithreaded FizzBuzz problem using a Condition variable.

    Four threads share a single 'current' counter protected by a Condition.
    Each thread loops through 1..n, waiting until 'current' reaches a value
    that belongs to it, prints, increments current, and wakes all others.
    """
    print("=" * 60)
    print("DEMO: FIZZBUZZ WITH CONDITION VARIABLE")
    print("=" * 60)

    n = 30
    current = [1]  # mutable container for shared counter
    cv = threading.Condition()
    output = []    # collect output for verification

    def fizz():
        while True:
            with cv:
                while current[0] <= n and not (current[0] % 3 == 0
                                                and current[0] % 5 != 0):
                    cv.wait()
                if current[0] > n:
                    return
                output.append("fizz")
                print(f"    Thread-Fizz     prints: fizz       (i={current[0]})")
                current[0] += 1
                cv.notify_all()

    def buzz():
        while True:
            with cv:
                while current[0] <= n and not (current[0] % 5 == 0
                                                and current[0] % 3 != 0):
                    cv.wait()
                if current[0] > n:
                    return
                output.append("buzz")
                print(f"    Thread-Buzz     prints: buzz       (i={current[0]})")
                current[0] += 1
                cv.notify_all()

    def fizzbuzz():
        while True:
            with cv:
                while current[0] <= n and not (current[0] % 15 == 0):
                    cv.wait()
                if current[0] > n:
                    return
                output.append("fizzbuzz")
                print(f"    Thread-FizzBuzz prints: fizzbuzz   (i={current[0]})")
                current[0] += 1
                cv.notify_all()

    def number():
        while True:
            with cv:
                while current[0] <= n and not (current[0] % 3 != 0
                                                and current[0] % 5 != 0):
                    cv.wait()
                if current[0] > n:
                    return
                val = str(current[0])
                output.append(val)
                print(f"    Thread-Number   prints: {val:<10s} (i={current[0]})")
                current[0] += 1
                cv.notify_all()

    threads = [
        threading.Thread(target=fizz, name="Fizz"),
        threading.Thread(target=buzz, name="Buzz"),
        threading.Thread(target=fizzbuzz, name="FizzBuzz"),
        threading.Thread(target=number, name="Number"),
    ]

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    # Final wake-up: all threads that are still waiting on current > n
    # need to exit. They already check current[0] > n and return, but
    # we must ensure they see it. One extra notify_all covers edge cases.
    with cv:
        cv.notify_all()

    expected = fizzbuzz_reference(n)
    match = output == expected
    print(f"\n    Completed n={n} in {elapsed:.4f}s")
    print(f"    Output matches reference: {match}")
    print()
    return output


# =============================================================================
# DEMO 2: FizzBuzz with Events
# =============================================================================

def demo_fizzbuzz_event():
    """Solve FizzBuzz using per-thread Events -- no thundering herd.

    A coordinator decides which event to set for each value of i.
    Each worker thread waits only on its own event, so exactly one thread
    wakes per step. A 'done' event signals the coordinator to advance.
    """
    print("=" * 60)
    print("DEMO: FIZZBUZZ WITH EVENTS")
    print("=" * 60)

    n = 30
    output = []

    # One event per role, plus a 'done' event for synchronization
    trigger = {
        "fizz":     threading.Event(),
        "buzz":     threading.Event(),
        "fizzbuzz": threading.Event(),
        "number":   threading.Event(),
    }
    done_event = threading.Event()
    stop_flag = threading.Event()

    current_val = [0]  # the coordinator writes the current i here

    def worker(role, callback):
        """Generic worker: wait for my trigger, call callback, signal done."""
        while not stop_flag.is_set():
            trigger[role].wait()
            trigger[role].clear()
            if stop_flag.is_set():
                return
            callback(current_val[0])
            done_event.set()

    def print_fizz(i):
        output.append("fizz")
        print(f"    Thread-Fizz     prints: fizz       (i={i})")

    def print_buzz(i):
        output.append("buzz")
        print(f"    Thread-Buzz     prints: buzz       (i={i})")

    def print_fizzbuzz(i):
        output.append("fizzbuzz")
        print(f"    Thread-FizzBuzz prints: fizzbuzz   (i={i})")

    def print_number(i):
        output.append(str(i))
        print(f"    Thread-Number   prints: {str(i):<10s} (i={i})")

    threads = [
        threading.Thread(target=worker, args=("fizz", print_fizz)),
        threading.Thread(target=worker, args=("buzz", print_buzz)),
        threading.Thread(target=worker, args=("fizzbuzz", print_fizzbuzz)),
        threading.Thread(target=worker, args=("number", print_number)),
    ]

    start = time.perf_counter()
    for t in threads:
        t.start()

    # Coordinator loop: for each i, decide which thread to wake
    for i in range(1, n + 1):
        current_val[0] = i
        done_event.clear()

        if i % 15 == 0:
            trigger["fizzbuzz"].set()
        elif i % 3 == 0:
            trigger["fizz"].set()
        elif i % 5 == 0:
            trigger["buzz"].set()
        else:
            trigger["number"].set()

        done_event.wait()  # block until the worker finishes this step

    # Signal all workers to stop
    stop_flag.set()
    for evt in trigger.values():
        evt.set()  # unblock any thread stuck in wait()
    for t in threads:
        t.join()

    elapsed = time.perf_counter() - start

    expected = fizzbuzz_reference(n)
    match = output == expected
    print(f"\n    Completed n={n} in {elapsed:.4f}s")
    print(f"    Output matches reference: {match}")
    print()
    return output


# =============================================================================
# DEMO 3: Verify Output Matches Single-Threaded FizzBuzz
# =============================================================================

def demo_verify_output():
    """Run both solutions for several values of n and verify correctness.

    This is the key property: regardless of scheduling order, the
    multithreaded output must exactly match the single-threaded reference.
    """
    print("=" * 60)
    print("DEMO: VERIFY OUTPUT CORRECTNESS")
    print("=" * 60)

    test_values = [1, 5, 15, 30, 50, 100]
    all_passed = True

    for n in test_values:
        expected = fizzbuzz_reference(n)

        # --- Condition variable solution ---
        current = [1]
        cv = threading.Condition()
        cond_output = []

        def make_cond_worker(predicate, label):
            def worker():
                while True:
                    with cv:
                        while current[0] <= n and not predicate(current[0]):
                            cv.wait()
                        if current[0] > n:
                            return
                        cond_output.append(label(current[0]))
                        current[0] += 1
                        cv.notify_all()
            return worker

        cond_threads = [
            threading.Thread(target=make_cond_worker(
                lambda x: x % 3 == 0 and x % 5 != 0,
                lambda _: "fizz")),
            threading.Thread(target=make_cond_worker(
                lambda x: x % 5 == 0 and x % 3 != 0,
                lambda _: "buzz")),
            threading.Thread(target=make_cond_worker(
                lambda x: x % 15 == 0,
                lambda _: "fizzbuzz")),
            threading.Thread(target=make_cond_worker(
                lambda x: x % 3 != 0 and x % 5 != 0,
                lambda x: str(x))),
        ]
        for t in cond_threads:
            t.start()
        for t in cond_threads:
            t.join()
        with cv:
            cv.notify_all()

        cond_ok = cond_output == expected

        # --- Events solution (inline, quiet) ---
        evt_output = []
        trigger = {k: threading.Event() for k in
                   ["fizz", "buzz", "fizzbuzz", "number"]}
        done_evt = threading.Event()
        stop = threading.Event()
        cur = [0]

        def evt_worker(role, fmt):
            while not stop.is_set():
                trigger[role].wait()
                trigger[role].clear()
                if stop.is_set():
                    return
                evt_output.append(fmt(cur[0]))
                done_evt.set()

        evt_threads = [
            threading.Thread(target=evt_worker,
                             args=("fizz", lambda _: "fizz")),
            threading.Thread(target=evt_worker,
                             args=("buzz", lambda _: "buzz")),
            threading.Thread(target=evt_worker,
                             args=("fizzbuzz", lambda _: "fizzbuzz")),
            threading.Thread(target=evt_worker,
                             args=("number", lambda x: str(x))),
        ]
        for t in evt_threads:
            t.start()
        for i in range(1, n + 1):
            cur[0] = i
            done_evt.clear()
            if i % 15 == 0:
                trigger["fizzbuzz"].set()
            elif i % 3 == 0:
                trigger["fizz"].set()
            elif i % 5 == 0:
                trigger["buzz"].set()
            else:
                trigger["number"].set()
            done_evt.wait()
        stop.set()
        for e in trigger.values():
            e.set()
        for t in evt_threads:
            t.join()

        evt_ok = evt_output == expected
        status = "PASS" if (cond_ok and evt_ok) else "FAIL"
        if not (cond_ok and evt_ok):
            all_passed = False
        print(f"    n={n:>3d}  Condition: {'ok' if cond_ok else 'FAIL'}  "
              f"Events: {'ok' if evt_ok else 'FAIL'}  [{status}]")

    print()
    if all_passed:
        print("    All tests passed -- both solutions produce correct output.")
    else:
        print("    SOME TESTS FAILED -- check implementation.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 16: FIZZBUZZ MULTITHREADED (LEETCODE 1195)")
    print("=" * 60 + "\n")

    demo_fizzbuzz_condition()
    demo_fizzbuzz_event()
    demo_verify_output()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The FizzBuzz Multithreaded problem is fundamentally about
       TURN-BASED COORDINATION: exactly one of four threads must
       act for each value of i, and they must go in order.

    2. Condition Variable approach: all threads share one counter
       and one CV. Each thread while-loops until it is its turn,
       then increments and calls notify_all(). Simple but causes
       thundering herd -- all 4 threads wake for every step.

    3. Events approach: a coordinator sets exactly one event per
       step. Each worker waits only on its own event. No spurious
       wakeups, no thundering herd, but requires a coordinator.

    4. Both approaches guarantee the same invariant: the output
       sequence is identical to single-threaded FizzBuzz.

    5. The Condition Variable pattern here is the same while-loop
       guard from Day 5 -- the predicate just encodes "is it my
       turn AND does this number belong to me?"
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Condition objects — coordinating four threads around shared
#   state with wait/notify_all —
#   https://docs.python.org/3/library/threading.html#condition-objects
# - Python docs — Barrier objects — the alternative round-synchronized
#   approach to this problem —
#   https://docs.python.org/3/library/threading.html#barrier-objects
# =============================================================================
