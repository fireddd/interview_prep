"""
Exercise -- Day 17: Zero Even Odd
===================================

Three threads share a ZeroEvenOdd object initialised with n.  Thread A
prints only 0s, thread B prints only even numbers, and thread C prints
only odd numbers.  They must coordinate so the combined output is the
interleaved sequence  0 1 0 2 0 3 0 4 ... 0 n.

This is a classic semaphore-coordination problem that tests your ability
to enforce a strict ordering across concurrent threads.

QUIZ (5 MCQs)
--------------

Q1: In the Zero-Even-Odd problem, how many 0s appear in the final
    output for a given n?
    a) n / 2
    b) n - 1
    c) n
    d) n + 1

Q2: If you use three semaphores (sem_zero, sem_even, sem_odd), which
    semaphore should start with an initial count of 1?
    a) sem_even, because 2 is the first even number
    b) sem_odd, because 1 is the first number printed after the first 0
    c) sem_zero, because the sequence always begins with 0
    d) All three should start at 1

Q3: What happens if the zero-thread signals sem_even when it should
    have signalled sem_odd?
    a) The program deadlocks -- odd-thread waits forever
    b) The output is still correct but slower
    c) The sequence skips the next number
    d) A ValueError is raised automatically

Q4: Why is a Condition variable a valid alternative to semaphores for
    this problem?
    a) Condition variables are always faster than semaphores
    b) A Condition can use wait_for() with a predicate to enforce
       the same turn-based ordering
    c) Condition variables automatically order threads by creation time
    d) Conditions do not require a Lock

Q5: Which assertion confirms the output is correct for n = 5?
    a) output == "12345"
    b) output == "0102030405"
    c) output == "0 1 0 2 0 3 0 4 0 5"
    d) output == "01020304050"

ANSWERS: Q1=c, Q2=c, Q3=a, Q4=b, Q5=b


EXERCISES
---------
1. exercise_1_semaphore_solution()
   Implement ZeroEvenOdd using three Semaphores.  The zero-thread
   prints 0 then signals either sem_odd or sem_even depending on
   whether the next number is odd or even.

2. exercise_2_condition_solution()
   Implement ZeroEvenOdd using a single Condition variable and a
   shared turn counter.  Each thread waits until it is its turn.

3. exercise_3_verify()
   Run either implementation for several values of n and assert
   that the concatenated output equals "0102030405...0n".
"""

import threading


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- ZeroEvenOdd with Semaphores
# ---------------------------------------------------------------------------
class ZeroEvenOddSemaphore:
    """
    TODO:
    __init__(self, n):
        - Store n.
        - Create three semaphores:
            sem_zero  -- starts at 1 (zero-thread goes first)
            sem_even  -- starts at 0
            sem_odd   -- starts at 0

    zero(self, print_number):
        Called by the zero-thread.  For i in 1..n:
            - Acquire sem_zero.
            - Call print_number(0).
            - If i is odd, release sem_odd; otherwise release sem_even.

    even(self, print_number):
        Called by the even-thread.  For even numbers 2, 4, ... up to n:
            - Acquire sem_even.
            - Call print_number(i).
            - Release sem_zero.

    odd(self, print_number):
        Called by the odd-thread.  For odd numbers 1, 3, ... up to n:
            - Acquire sem_odd.
            - Call print_number(i).
            - Release sem_zero.
    """

    def __init__(self, n):
        pass

    def zero(self, print_number):
        pass

    def even(self, print_number):
        pass

    def odd(self, print_number):
        pass


def exercise_1_semaphore_solution(n=5):
    """
    TODO:
    - Create a ZeroEvenOddSemaphore(n).
    - Collect output into a shared list (append each printed number).
    - Launch three threads targeting zero(), even(), odd(), each
      receiving a lambda that appends to the shared list.
    - Join all threads.
    - Return the concatenated string of all printed numbers.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- ZeroEvenOdd with Condition
# ---------------------------------------------------------------------------
class ZeroEvenOddCondition:
    """
    TODO:
    __init__(self, n):
        - Store n.
        - Create a threading.Condition().
        - Maintain a shared 'turn' counter starting at 0.
          turn 0 -> zero-thread prints 0 for the next odd number
          turn 1 -> odd-thread prints the odd number
          turn 2 -> zero-thread prints 0 for the next even number
          turn 3 -> even-thread prints the even number
          (The pattern cycles 0,1,2,3,0,1,2,3,... with each cycle
          covering two numbers in the sequence.)

    zero(self, print_number):
        Called by the zero-thread.  Runs n times.
        - Wait until turn is 0 or 2 (it is the zero-thread's turn).
        - Call print_number(0).
        - Advance turn by 1.
        - Notify all.

    even(self, print_number):
        Called by the even-thread.  Prints n//2 even numbers.
        - Wait until turn == 3.
        - Call print_number(current_even).
        - Reset turn to 0 and notify all.

    odd(self, print_number):
        Called by the odd-thread.  Prints (n+1)//2 odd numbers.
        - Wait until turn == 1.
        - Call print_number(current_odd).
        - Set turn to 2 and notify all.
    """

    def __init__(self, n):
        pass

    def zero(self, print_number):
        pass

    def even(self, print_number):
        pass

    def odd(self, print_number):
        pass


def exercise_2_condition_solution(n=5):
    """
    TODO:
    - Create a ZeroEvenOddCondition(n).
    - Collect output into a shared list.
    - Launch three threads, join them.
    - Return the concatenated output string.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Verification
# ---------------------------------------------------------------------------
def exercise_3_verify():
    """
    TODO:
    - Build the expected string for a given n:
        For n=5 -> "0102030405"
        For n=1 -> "01"
        For n=8 -> "0102030405060708"
    - Run exercise_1_semaphore_solution(n) for n in [1, 2, 5, 8, 10].
    - Run exercise_2_condition_solution(n) for the same values.
    - Assert each result matches the expected string.
    - Return True if all assertions pass.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolZeroEvenOddSemaphore:
    """Semaphore-based solution."""

    def __init__(self, n):
        self.n = n
        self.sem_zero = threading.Semaphore(1)
        self.sem_even = threading.Semaphore(0)
        self.sem_odd = threading.Semaphore(0)

    def zero(self, print_number):
        for i in range(1, self.n + 1):
            self.sem_zero.acquire()
            print_number(0)
            if i % 2 == 1:
                self.sem_odd.release()
            else:
                self.sem_even.release()

    def even(self, print_number):
        for i in range(2, self.n + 1, 2):
            self.sem_even.acquire()
            print_number(i)
            self.sem_zero.release()

    def odd(self, print_number):
        for i in range(1, self.n + 1, 2):
            self.sem_odd.acquire()
            print_number(i)
            self.sem_zero.release()


def solution_1_semaphore(n=5):
    zeo = SolZeroEvenOddSemaphore(n)
    output = []

    def printer(x):
        output.append(str(x))

    t_zero = threading.Thread(target=zeo.zero, args=(printer,))
    t_even = threading.Thread(target=zeo.even, args=(printer,))
    t_odd = threading.Thread(target=zeo.odd, args=(printer,))

    t_zero.start()
    t_even.start()
    t_odd.start()

    t_zero.join()
    t_even.join()
    t_odd.join()

    result = "".join(output)
    print(f"  [Semaphore n={n}] output: {result}")
    return result


class SolZeroEvenOddCondition:
    """Condition-variable-based solution."""

    def __init__(self, n):
        self.n = n
        self.cond = threading.Condition()
        self.turn = 0  # 0->zero(odd), 1->odd, 2->zero(even), 3->even

    def zero(self, print_number):
        for i in range(1, self.n + 1):
            with self.cond:
                # zero-thread acts on turn 0 (before odd) and turn 2 (before even)
                expected = 0 if i % 2 == 1 else 2
                self.cond.wait_for(lambda e=expected: self.turn == e)
                print_number(0)
                self.turn += 1
                self.cond.notify_all()

    def even(self, print_number):
        for i in range(2, self.n + 1, 2):
            with self.cond:
                self.cond.wait_for(lambda: self.turn == 3)
                print_number(i)
                self.turn = 0
                self.cond.notify_all()

    def odd(self, print_number):
        for i in range(1, self.n + 1, 2):
            with self.cond:
                self.cond.wait_for(lambda: self.turn == 1)
                print_number(i)
                self.turn = 2
                self.cond.notify_all()


def solution_2_condition(n=5):
    zeo = SolZeroEvenOddCondition(n)
    output = []

    def printer(x):
        output.append(str(x))

    t_zero = threading.Thread(target=zeo.zero, args=(printer,))
    t_even = threading.Thread(target=zeo.even, args=(printer,))
    t_odd = threading.Thread(target=zeo.odd, args=(printer,))

    t_zero.start()
    t_even.start()
    t_odd.start()

    t_zero.join()
    t_even.join()
    t_odd.join()

    result = "".join(output)
    print(f"  [Condition n={n}] output: {result}")
    return result


def _expected_output(n):
    """Build the expected interleaved string for a given n."""
    return "".join(f"0{i}" for i in range(1, n + 1))


def solution_3_verify():
    test_values = [1, 2, 5, 8, 10]
    for n in test_values:
        expected = _expected_output(n)

        sem_result = solution_1_semaphore(n)
        assert sem_result == expected, (
            f"Semaphore n={n}: expected {expected!r}, got {sem_result!r}"
        )

        cond_result = solution_2_condition(n)
        assert cond_result == expected, (
            f"Condition n={n}: expected {expected!r}, got {cond_result!r}"
        )

    print("  All verifications passed.")
    return True


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 14 Exercises -- Zero Even Odd")
    print("=" * 60)

    print("\n--- Solution 1: Semaphore-based ZeroEvenOdd ---")
    solution_1_semaphore(5)

    print("\n--- Solution 2: Condition-based ZeroEvenOdd ---")
    solution_2_condition(5)

    print("\n--- Solution 3: Verification across multiple n ---")
    solution_3_verify()

    print("\n" + "=" * 60)
    print("All solutions passed.")
    print("=" * 60)
