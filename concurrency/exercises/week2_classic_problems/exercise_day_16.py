"""
Exercise -- Day 16: FizzBuzz Multithreaded
==========================================

QUIZ (5 MCQs)
--------------

Q1: In a multithreaded FizzBuzz with dedicated fizz, buzz, fizzbuzz, and
    number threads, what is the PRIMARY role of a Condition variable?
    a) To sort the output list after all threads finish
    b) To coordinate which thread is allowed to act on the current number
    c) To prevent the GIL from serialising thread execution
    d) To count how many numbers have been processed

Q2: A Condition variable's wait() method does which of the following
    atomically?
    a) Releases the underlying lock, blocks until notified, then
       re-acquires the lock
    b) Acquires the underlying lock and blocks until notified
    c) Releases the underlying lock and terminates the thread
    d) Spawns a new thread and waits for it to finish

Q3: Why should a Condition.wait() call almost always be wrapped in a
    while-loop that rechecks the predicate?
    a) wait() can only be called inside a while-loop syntactically
    b) Spurious wakeups can occur, and another thread may have changed
       the shared state before the awakened thread runs
    c) The Condition raises RuntimeError if wait() returns without
       a while-loop
    d) It guarantees the thread will never be starved

Q4: In a four-thread FizzBuzz (fizz, buzz, fizzbuzz, number), which
    thread should handle the value 15?
    a) The fizz thread, because 15 is divisible by 3
    b) The buzz thread, because 15 is divisible by 5
    c) The fizzbuzz thread, because 15 is divisible by both 3 and 5
    d) The number thread, because 15 is odd

Q5: What does Condition.notify_all() do compared to Condition.notify()?
    a) It releases the underlying lock for all threads
    b) It wakes ALL waiting threads so each can recheck its predicate,
       whereas notify() wakes only one
    c) It terminates all waiting threads
    d) It has identical behaviour; the names are aliases

ANSWERS: Q1=b, Q2=a, Q3=b, Q4=c, Q5=b


EXERCISES
---------
1. exercise_1_fizzbuzz_condition()
   Implement a multithreaded FizzBuzz using threading.Condition.

   Create four threads that collectively produce FizzBuzz output for
   numbers 1 through n (default n=30):
     - fizzbuzz_thread: handles numbers divisible by BOTH 3 and 5
     - fizz_thread:     handles numbers divisible by 3 but NOT 5
     - buzz_thread:     handles numbers divisible by 5 but NOT 3
     - number_thread:   handles numbers divisible by NEITHER 3 nor 5

   Use a shared counter and a Condition variable so that exactly one
   thread acts per number, in order.  Each thread appends its result
   to a shared output list, then advances the counter and wakes the
   other threads via notify_all().

   Return the output list (length n).

2. exercise_2_verify()
   Build a simple single-threaded FizzBuzz for n=30 and compare it
   against the result of exercise_1.  Return True if they match.
"""

import threading


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Multithreaded FizzBuzz with Condition
# ---------------------------------------------------------------------------
def exercise_1_fizzbuzz_condition(n=30):
    """
    TODO:
    - Create a shared list `output` and an integer counter starting at 1.
    - Create a threading.Condition (wrapping a Lock).
    - Define four worker functions, one for each category:
        fizzbuzz_worker: while counter <= n, wait until the current
            counter is divisible by both 3 and 5, then append "FizzBuzz",
            increment counter, and notify_all().
        fizz_worker: same pattern but for divisible by 3 and NOT 5,
            appending "Fizz".
        buzz_worker: same pattern but for divisible by 5 and NOT 3,
            appending "Buzz".
        number_worker: same pattern but for NOT divisible by 3 or 5,
            appending str(counter).
    - Each worker must loop until counter > n, using wait() with a
      predicate check inside a while-loop to avoid spurious wakeups.
    - Start all four threads and join them.
    - Return the output list.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Verify against single-threaded FizzBuzz
# ---------------------------------------------------------------------------
def exercise_2_verify(n=30):
    """
    TODO:
    - Build the expected FizzBuzz list for 1..n using a simple loop:
        if divisible by 15 -> "FizzBuzz"
        elif divisible by 3 -> "Fizz"
        elif divisible by 5 -> "Buzz"
        else -> str(i)
    - Call exercise_1_fizzbuzz_condition(n) to get the multithreaded result.
    - Compare the two lists element by element.
    - Return True if they are identical, False otherwise.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_fizzbuzz_condition(n=30):
    output = []
    counter = 1
    cond = threading.Condition()

    def fizzbuzz_worker():
        nonlocal counter
        with cond:
            while counter <= n:
                while counter <= n and not (counter % 3 == 0 and counter % 5 == 0):
                    cond.wait()
                if counter > n:
                    break
                output.append("FizzBuzz")
                counter += 1
                cond.notify_all()

    def fizz_worker():
        nonlocal counter
        with cond:
            while counter <= n:
                while counter <= n and not (counter % 3 == 0 and counter % 5 != 0):
                    cond.wait()
                if counter > n:
                    break
                output.append("Fizz")
                counter += 1
                cond.notify_all()

    def buzz_worker():
        nonlocal counter
        with cond:
            while counter <= n:
                while counter <= n and not (counter % 5 == 0 and counter % 3 != 0):
                    cond.wait()
                if counter > n:
                    break
                output.append("Buzz")
                counter += 1
                cond.notify_all()

    def number_worker():
        nonlocal counter
        with cond:
            while counter <= n:
                while counter <= n and not (counter % 3 != 0 and counter % 5 != 0):
                    cond.wait()
                if counter > n:
                    break
                output.append(str(counter))
                counter += 1
                cond.notify_all()

    threads = [
        threading.Thread(target=fizzbuzz_worker, name="FizzBuzzThread"),
        threading.Thread(target=fizz_worker, name="FizzThread"),
        threading.Thread(target=buzz_worker, name="BuzzThread"),
        threading.Thread(target=number_worker, name="NumberThread"),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(output) == n, f"Expected {n} items, got {len(output)}"
    print(f"[Solution 1] FizzBuzz output ({n} items):")
    for i, val in enumerate(output, 1):
        print(f"  {i:>3}: {val}")
    return output


def solution_2_verify(n=30):
    expected = []
    for i in range(1, n + 1):
        if i % 15 == 0:
            expected.append("FizzBuzz")
        elif i % 3 == 0:
            expected.append("Fizz")
        elif i % 5 == 0:
            expected.append("Buzz")
        else:
            expected.append(str(i))

    actual = solution_1_fizzbuzz_condition(n)

    match = actual == expected
    if not match:
        for i, (a, e) in enumerate(zip(actual, expected), 1):
            if a != e:
                print(f"  MISMATCH at position {i}: got {a!r}, expected {e!r}")
    print(f"[Solution 2] Multithreaded output matches single-threaded: {match}")
    return match


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 13 Exercises -- FizzBuzz Multithreaded")
    print("=" * 60)

    print("\n--- Solution 1: Multithreaded FizzBuzz with Condition ---")
    solution_1_fizzbuzz_condition()

    print("\n--- Solution 2: Verify against single-threaded ---")
    result = solution_2_verify()
    assert result is True, "Verification failed!"

    print("\nAll solutions passed.")
