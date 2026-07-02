"""
Exercise -- Day 14: Print In Order
====================================

Three threads are given functions first(), second(), and third() that
print "first", "second", and "third" respectively.  The threads may be
scheduled in any order, but the output must always be:

    first
    second
    third

This is LeetCode 1114 -- a classic thread-ordering problem that teaches
how Events and Barriers enforce a happens-before relationship.

QUIZ (5 MCQs)
--------------

Q1: What does threading.Event.wait() do when the internal flag is False?
    a) Returns False immediately
    b) Blocks the calling thread until the flag becomes True
    c) Raises a RuntimeError
    d) Sets the flag to True automatically

Q2: After calling event.set(), what happens to threads that later call
    event.wait()?
    a) They block until event.clear() is called
    b) They return immediately because the flag is already True
    c) They raise an EventAlreadySetError
    d) They reset the flag and then block

Q3: A threading.Barrier(n) blocks each thread that calls wait() until
    exactly how many threads have called wait()?
    a) 1
    b) n - 1
    c) n
    d) 2 * n

Q4: Which statement best describes a "happens-before" relationship?
    a) Thread A finishes before Thread B is created
    b) Operation A is guaranteed to be visible and ordered before
       operation B from any observer's perspective
    c) Thread A has a lower thread ID than Thread B
    d) The operating system always schedules A before B

Q5: You have three threads that must run in strict order T1 -> T2 -> T3.
    What is the MINIMUM number of threading.Event objects needed to
    enforce this ordering?
    a) 1
    b) 2
    c) 3
    d) 4

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=b


EXERCISES
---------
1. exercise_1_event_solution()
   Solve Print In Order using two threading.Event objects.  Thread 1
   sets event_1 after printing "first"; thread 2 waits on event_1
   before printing "second" and then sets event_2; thread 3 waits on
   event_2 before printing "third".

2. exercise_2_barrier_solution()
   Solve Print In Order using two threading.Barrier objects (each with
   parties=2).  Thread 1 prints, then waits on barrier_1.  Thread 2
   waits on barrier_1, prints, then waits on barrier_2.  Thread 3
   waits on barrier_2, then prints.

3. exercise_3_n_threads_ordered()
   Generalise the Event approach to N threads.  Given an integer n,
   launch n threads so that thread i prints str(i+1).  The output must
   be "1\\n2\\n...\\nN" regardless of scheduling.  Return the collected
   output list ["1", "2", ..., "N"].
"""

import threading
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Print In Order with Events
# ---------------------------------------------------------------------------
def exercise_1_event_solution():
    """
    TODO:
    - Create two threading.Event objects: event_1 and event_2.
    - Define three callables -- first(), second(), third() -- that each
      append their word ("first", "second", "third") to a shared output
      list.
    - first() prints, then sets event_1.
    - second() waits on event_1, then prints, then sets event_2.
    - third() waits on event_2, then prints.
    - Launch three threads targeting these callables.  Start them in
      REVERSE order (third, second, first) to prove ordering works.
    - Join all threads and return the output list.
    - Assert the list equals ["first", "second", "third"].
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Print In Order with Barriers
# ---------------------------------------------------------------------------
def exercise_2_barrier_solution():
    """
    TODO:
    - Create two threading.Barrier objects, each with parties=2.
    - Define first(), second(), third() that each append their word to
      a shared output list.
    - first() prints, then calls barrier_1.wait().
    - second() calls barrier_1.wait(), then prints, then calls
      barrier_2.wait().
    - third() calls barrier_2.wait(), then prints.
    - Launch three threads in REVERSE order, join all, return the
      output list.
    - Assert the list equals ["first", "second", "third"].
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- N Threads Ordered
# ---------------------------------------------------------------------------
def exercise_3_n_threads_ordered(n=6):
    """
    TODO:
    - Create a list of (n-1) threading.Event objects.
    - For thread i (0-indexed):
        * If i > 0, wait on events[i-1] before printing.
        * Append str(i+1) to a shared output list.
        * If i < n-1, set events[i] to unblock the next thread.
    - Launch all n threads in SHUFFLED order (use random.sample) to
      prove correctness regardless of start order.
    - Join all threads and return the output list.
    - Assert the list equals ["1", "2", ..., "N"].
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_event_solution():
    event_1 = threading.Event()
    event_2 = threading.Event()
    output = []
    lock = threading.Lock()

    def first():
        with lock:
            output.append("first")
        event_1.set()

    def second():
        event_1.wait()
        with lock:
            output.append("second")
        event_2.set()

    def third():
        event_2.wait()
        with lock:
            output.append("third")

    # Start in reverse order to prove ordering is enforced.
    t3 = threading.Thread(target=third, name="Thread-third")
    t2 = threading.Thread(target=second, name="Thread-second")
    t1 = threading.Thread(target=first, name="Thread-first")

    t3.start()
    t2.start()
    # Small delay so t3 and t2 are definitely waiting before t1 starts.
    time.sleep(0.02)
    t1.start()

    for t in (t1, t2, t3):
        t.join()

    assert output == ["first", "second", "third"], f"Got {output}"
    print(f"[Solution 1] output: {output}")
    return output


def solution_2_barrier_solution():
    barrier_1 = threading.Barrier(2)
    barrier_2 = threading.Barrier(2)
    output = []
    lock = threading.Lock()

    def first():
        with lock:
            output.append("first")
        barrier_1.wait()

    def second():
        barrier_1.wait()
        with lock:
            output.append("second")
        barrier_2.wait()

    def third():
        barrier_2.wait()
        with lock:
            output.append("third")

    t3 = threading.Thread(target=third, name="Thread-third")
    t2 = threading.Thread(target=second, name="Thread-second")
    t1 = threading.Thread(target=first, name="Thread-first")

    t3.start()
    t2.start()
    time.sleep(0.02)
    t1.start()

    for t in (t1, t2, t3):
        t.join()

    assert output == ["first", "second", "third"], f"Got {output}"
    print(f"[Solution 2] output: {output}")
    return output


def solution_3_n_threads_ordered(n=6):
    import random

    events = [threading.Event() for _ in range(n - 1)]
    output = []
    lock = threading.Lock()

    def worker(i):
        # Wait for predecessor to finish.
        if i > 0:
            events[i - 1].wait()
        # Append this thread's value.
        with lock:
            output.append(str(i + 1))
        # Signal the successor.
        if i < n - 1:
            events[i].set()

    # Shuffle thread creation order to prove correctness.
    indices = list(range(n))
    random.shuffle(indices)

    threads = []
    for i in indices:
        t = threading.Thread(target=worker, args=(i,),
                             name=f"Thread-{i+1}")
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    expected = [str(i + 1) for i in range(n)]
    assert output == expected, f"Expected {expected}, got {output}"
    print(f"[Solution 3] output (n={n}): {output}")
    return output


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 12 Exercises -- Print In Order")
    print("=" * 60)

    print("\n--- Solution 1: Event-based ordering ---")
    solution_1_event_solution()

    print("\n--- Solution 2: Barrier-based ordering ---")
    solution_2_barrier_solution()

    print("\n--- Solution 3: N threads ordered (n=6) ---")
    solution_3_n_threads_ordered(6)

    print("\n--- Solution 3: N threads ordered (n=12) ---")
    solution_3_n_threads_ordered(12)

    print("\n" + "=" * 60)
    print("All solutions passed.")
    print("=" * 60)
