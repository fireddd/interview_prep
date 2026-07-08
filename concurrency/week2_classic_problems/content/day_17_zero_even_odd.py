"""
Day 17: Zero Even Odd (LeetCode 1116)
=======================================

Topics Covered:
    1. Problem statement: 3 threads print interleaved sequence 0102030405...
    2. Thread zero prints 0, thread even prints even numbers, thread odd
       prints odd numbers
    3. Solution with Semaphores
    4. Solution with Condition Variable

=============================================================================
1. PROBLEM STATEMENT
=============================================================================

    Given an integer n, three threads run concurrently:

      - Thread ZERO  calls zero()  which prints "0"
      - Thread EVEN  calls even()  which prints even numbers (2, 4, 6, ...)
      - Thread ODD   calls odd()   which prints odd numbers  (1, 3, 5, ...)

    The combined output must be the interleaved sequence:

        0 1 0 2 0 3 0 4 0 5 ... 0 n

    For n=5 the output is: 0 1 0 2 0 3 0 4 0 5

    Observations:
      - Thread ZERO runs n times (once before each number 1..n).
      - Thread ODD  runs ceil(n/2) times  (handles 1, 3, 5, ...).
      - Thread EVEN runs floor(n/2) times (handles 2, 4, 6, ...).
      - The pattern always alternates: zero, number, zero, number, ...
      - After zero prints 0 it must decide whether to wake ODD or EVEN
        based on whether the next number in the sequence is odd or even.

    Diagram for n=5:

        ZERO:  0       0       0       0       0
        ODD:     1         3         5
        EVEN:        2         4
        ----- ----- --- --- --- --- --- --- --- ---> output
               0 1   0 2   0 3   0 4   0 5

    The core difficulty is three-way coordination with alternating
    hand-offs: ZERO always yields to ODD or EVEN, and ODD/EVEN always
    yield back to ZERO.

=============================================================================
2. SOLUTION WITH SEMAPHORES
=============================================================================

    Three semaphores create a signaling chain:

      - sem_zero = Semaphore(1)   -- ZERO starts first
      - sem_odd  = Semaphore(0)   -- ODD  waits until signaled
      - sem_even = Semaphore(0)   -- EVEN waits until signaled

    Thread ZERO (runs n times, i = 1..n):
        sem_zero.acquire()
        print(0)
        if i is odd:  sem_odd.release()
        else:         sem_even.release()

    Thread ODD (runs for each odd i in 1..n):
        sem_odd.acquire()
        print(i)
        sem_zero.release()

    Thread EVEN (runs for each even i in 1..n):
        sem_even.acquire()
        print(i)
        sem_zero.release()

    Each semaphore acts as a one-slot gate. ZERO fires first (initial
    count 1), prints 0, then opens exactly one of the other gates. The
    number thread prints its value and opens the ZERO gate again. This
    ping-pong continues until all numbers are exhausted.

=============================================================================
3. SOLUTION WITH CONDITION VARIABLE
=============================================================================

    A single Condition variable guards shared state:

      - turn:    tracks whose turn it is ("zero", "odd", or "even")
      - current: the next number to print (1..n)

    Thread ZERO waits for turn == "zero", prints 0, sets turn to "odd"
    or "even" based on whether current is odd or even, then notifies.

    Thread ODD waits for turn == "odd", prints current, increments
    current, sets turn back to "zero", then notifies.

    Thread EVEN waits for turn == "even", prints current, increments
    current, sets turn back to "zero", then notifies.

    The Condition variable approach is more verbose but consolidates
    all synchronization into one object. It also makes the state machine
    explicit: you can read the turn variable to understand the protocol.

    INTERVIEW: "How do you implement three-way thread coordination with
    alternating hand-offs?" → Use three semaphores as directed signaling
    channels. The controlling thread (zero) decides which of the other
    two threads to wake based on shared state (odd vs even). Each worker
    thread signals back to the controller after completing its action.
    This creates a state machine where each transition is a semaphore
    release, ensuring deterministic ordering without busy-waiting.
"""

import threading
import random


# =============================================================================
# DEMO 1: Semaphore Solution
# =============================================================================

def demo_semaphore_solution():
    """Use three Semaphores to coordinate zero, even, and odd threads."""
    print("=" * 60)
    print("DEMO: SEMAPHORE SOLUTION")
    print("=" * 60)

    def run_once(n):
        sem_zero = threading.Semaphore(1)
        sem_odd = threading.Semaphore(0)
        sem_even = threading.Semaphore(0)
        output = []
        output_lock = threading.Lock()

        def zero_thread():
            for i in range(1, n + 1):
                sem_zero.acquire()
                with output_lock:
                    output.append(0)
                if i % 2 == 1:
                    sem_odd.release()
                else:
                    sem_even.release()

        def odd_thread():
            for i in range(1, n + 1, 2):
                sem_odd.acquire()
                with output_lock:
                    output.append(i)
                sem_zero.release()

        def even_thread():
            for i in range(2, n + 1, 2):
                sem_even.acquire()
                with output_lock:
                    output.append(i)
                sem_zero.release()

        threads = [
            threading.Thread(target=zero_thread),
            threading.Thread(target=odd_thread),
            threading.Thread(target=even_thread),
        ]
        random.shuffle(threads)
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for n in [1, 2, 5, 8]:
        result = run_once(n)
        expected = []
        for i in range(1, n + 1):
            expected.extend([0, i])
        status = "OK" if result == expected else "FAIL"
        seq = "".join(str(x) for x in result)
        print(f"    n={n:2d}: {seq}  [{status}]")

    print()


# =============================================================================
# DEMO 2: Condition Variable Solution
# =============================================================================

def demo_condition_solution():
    """Use a Condition variable with turn-based state to coordinate threads."""
    print("=" * 60)
    print("DEMO: CONDITION VARIABLE SOLUTION")
    print("=" * 60)

    def run_once(n):
        cv = threading.Condition()
        state = {"turn": "zero", "current": 1}
        output = []
        output_lock = threading.Lock()

        def zero_thread():
            for _ in range(n):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "zero")
                    with output_lock:
                        output.append(0)
                    if state["current"] % 2 == 1:
                        state["turn"] = "odd"
                    else:
                        state["turn"] = "even"
                    cv.notify_all()

        def odd_thread():
            count = (n + 1) // 2  # number of odd values in 1..n
            for _ in range(count):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "odd")
                    with output_lock:
                        output.append(state["current"])
                    state["current"] += 1
                    state["turn"] = "zero"
                    cv.notify_all()

        def even_thread():
            count = n // 2  # number of even values in 1..n
            for _ in range(count):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "even")
                    with output_lock:
                        output.append(state["current"])
                    state["current"] += 1
                    state["turn"] = "zero"
                    cv.notify_all()

        threads = [
            threading.Thread(target=zero_thread),
            threading.Thread(target=odd_thread),
            threading.Thread(target=even_thread),
        ]
        random.shuffle(threads)
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for n in [1, 2, 5, 8]:
        result = run_once(n)
        expected = []
        for i in range(1, n + 1):
            expected.extend([0, i])
        status = "OK" if result == expected else "FAIL"
        seq = "".join(str(x) for x in result)
        print(f"    n={n:2d}: {seq}  [{status}]")

    print()


# =============================================================================
# DEMO 3: Verify Sequence
# =============================================================================

def demo_verify_sequence():
    """Run both solutions across many values of n and verify correctness.

    The expected sequence for a given n is: 0 1 0 2 0 3 ... 0 n
    That is, for each integer i from 1 to n, the output contains [0, i].

    Verification checks:
      - Total length is 2*n (n zeros interleaved with n numbers)
      - Every even-indexed position is 0
      - Every odd-indexed position is the next number in 1..n
    """
    print("=" * 60)
    print("DEMO: VERIFY SEQUENCE ACROSS SOLUTIONS")
    print("=" * 60)

    def build_expected(n):
        """Build the canonical expected output: 0,1,0,2,...,0,n."""
        seq = []
        for i in range(1, n + 1):
            seq.extend([0, i])
        return seq

    def validate(sequence, n):
        """Return (ok, reason) for a candidate output sequence."""
        expected = build_expected(n)
        if len(sequence) != 2 * n:
            return False, f"wrong length {len(sequence)}, expected {2 * n}"
        for idx in range(0, len(sequence), 2):
            if sequence[idx] != 0:
                return False, f"position {idx} is {sequence[idx]}, expected 0"
        for idx in range(1, len(sequence), 2):
            num = (idx // 2) + 1
            if sequence[idx] != num:
                return False, f"position {idx} is {sequence[idx]}, expected {num}"
        if sequence != expected:
            return False, "sequence mismatch with expected"
        return True, "correct"

    # Run the semaphore solution
    def run_semaphore(n):
        sem_zero = threading.Semaphore(1)
        sem_odd = threading.Semaphore(0)
        sem_even = threading.Semaphore(0)
        output = []
        lock = threading.Lock()

        def zero_fn():
            for i in range(1, n + 1):
                sem_zero.acquire()
                with lock:
                    output.append(0)
                if i % 2 == 1:
                    sem_odd.release()
                else:
                    sem_even.release()

        def odd_fn():
            for i in range(1, n + 1, 2):
                sem_odd.acquire()
                with lock:
                    output.append(i)
                sem_zero.release()

        def even_fn():
            for i in range(2, n + 1, 2):
                sem_even.acquire()
                with lock:
                    output.append(i)
                sem_zero.release()

        ts = [threading.Thread(target=f) for f in [zero_fn, odd_fn, even_fn]]
        random.shuffle(ts)
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        return output

    # Run the condition variable solution
    def run_condition(n):
        cv = threading.Condition()
        state = {"turn": "zero", "current": 1}
        output = []
        lock = threading.Lock()

        def zero_fn():
            for _ in range(n):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "zero")
                    with lock:
                        output.append(0)
                    state["turn"] = "odd" if state["current"] % 2 == 1 else "even"
                    cv.notify_all()

        def odd_fn():
            for _ in range((n + 1) // 2):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "odd")
                    with lock:
                        output.append(state["current"])
                    state["current"] += 1
                    state["turn"] = "zero"
                    cv.notify_all()

        def even_fn():
            for _ in range(n // 2):
                with cv:
                    cv.wait_for(lambda: state["turn"] == "even")
                    with lock:
                        output.append(state["current"])
                    state["current"] += 1
                    state["turn"] = "zero"
                    cv.notify_all()

        ts = [threading.Thread(target=f) for f in [zero_fn, odd_fn, even_fn]]
        random.shuffle(ts)
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        return output

    test_values = [1, 2, 3, 4, 5, 10, 15, 20]
    all_pass = True

    for n in test_values:
        sem_result = run_semaphore(n)
        sem_ok, sem_reason = validate(sem_result, n)
        cond_result = run_condition(n)
        cond_ok, cond_reason = validate(cond_result, n)

        sem_status = "OK" if sem_ok else f"FAIL ({sem_reason})"
        cond_status = "OK" if cond_ok else f"FAIL ({cond_reason})"
        print(f"    n={n:2d}  semaphore: [{sem_status}]  condition: [{cond_status}]")

        if not sem_ok or not cond_ok:
            all_pass = False

    print()
    if all_pass:
        print("    All tests passed across both solutions.")
    else:
        print("    Some tests FAILED -- check output above.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 17: ZERO EVEN ODD (LEETCODE 1116)")
    print("=" * 60 + "\n")

    demo_semaphore_solution()
    demo_condition_solution()
    demo_verify_sequence()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The Zero-Even-Odd problem requires three-way coordination
       with an asymmetric hand-off: ZERO always runs between numbers,
       then selects ODD or EVEN based on the next value.

    2. Semaphores make this natural: sem_zero starts at 1 (ZERO goes
       first), sem_odd and sem_even start at 0 (blocked). ZERO
       releases the appropriate semaphore after printing 0, and the
       number thread releases sem_zero when done.

    3. Condition variables consolidate state into a single lock with
       a turn variable. Each thread waits for its turn, does its
       work, advances the state, and notifies. More verbose but the
       state machine is explicit and easy to reason about.

    4. Both solutions handle edge cases: n=1 (only odd), n=2 (one
       odd then one even), and large n. The thread that has no work
       (e.g. even_thread when n=1) simply iterates zero times and
       exits immediately.

    5. The output_lock in the demos protects the shared list from
       concurrent appends. In the real LeetCode problem, the
       print function is called inside the critical section defined
       by the semaphore/condition, so no extra lock is needed.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Semaphore objects — using semaphores as one-shot signals to
#   enforce a strict print order —
#   https://docs.python.org/3/library/threading.html#semaphore-objects
# - Python docs — Condition objects — the wait/notify alternative for the
#   0-even-odd interleaving —
#   https://docs.python.org/3/library/threading.html#condition-objects
# =============================================================================
