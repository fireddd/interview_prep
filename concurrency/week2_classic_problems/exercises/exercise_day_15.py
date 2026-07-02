"""
Exercise -- Day 15: Print FooBar Alternately (LeetCode 1115)
=============================================================

Two threads call foo() and bar() respectively.  Output must be
"foobar" repeated n times, regardless of scheduling.

LeetCode 1115: https://leetcode.com/problems/print-foobar-alternately/

QUIZ (5 MCQs)
--------------

Q1: Two threads must strictly alternate.  What is the minimum number
    of synchronization objects needed?
    a) 1 mutex
    b) 2 semaphores (or 2 events)
    c) 3 barriers
    d) 1 condition variable only (no predicate)

Q2: If sem_foo starts at Semaphore(1) and sem_bar at Semaphore(0), what
    happens if Thread B (bar) runs first?
    a) It acquires sem_bar immediately
    b) It blocks on sem_bar.acquire() until Thread A releases it
    c) It raises an error
    d) It skips to the next iteration

Q3: Using events, why must you call event.clear() after event.wait()?
    a) To free memory
    b) To reset the flag so it can block on the next iteration
    c) To wake up other threads
    d) Python requires it or wait() throws

Q4: Why start Thread B before Thread A in testing?
    a) To make the test run faster
    b) To prove the synchronization works even when the "wrong" thread
       starts first
    c) Thread B needs more time to initialize
    d) It doesn't matter

Q5: How would you generalise this to 3 threads printing "foo", "bar",
    "baz" in rotation?
    a) Use 3 semaphores: sem[0]=1, sem[1]=0, sem[2]=0.
       Thread i acquires sem[i], prints, releases sem[(i+1)%3]
    b) Use a single barrier with parties=3
    c) Use a single lock
    d) It cannot be generalised

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=b, Q5=a


EXERCISES
---------
1. Implement FooBar using two Semaphores.
2. Implement FooBar using a Condition variable.
3. Generalise to 4 threads printing "one", "two", "three", "four" in
   strict rotation for n rounds.
"""

import threading
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: FooBar with Semaphores
# ---------------------------------------------------------------------------
def exercise_1_semaphore(n=5):
    """
    TODO:
    - Create sem_foo = Semaphore(1) and sem_bar = Semaphore(0).
    - foo(): for n iterations: acquire sem_foo, append "foo", release sem_bar.
    - bar(): for n iterations: acquire sem_bar, append "bar", release sem_foo.
    - Start bar thread first, then foo.  Join both.
    - Return the output list.
    - Assert output == ["foo","bar","foo","bar",...] (2*n items).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2: FooBar with Condition variable
# ---------------------------------------------------------------------------
def exercise_2_condition(n=5):
    """
    TODO:
    - Use a Condition with a `turn` variable starting at "foo".
    - foo(): wait_for(turn=="foo"), append "foo", set turn="bar", notify.
    - bar(): wait_for(turn=="bar"), append "bar", set turn="foo", notify.
    - Return the output list.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Generalised K-thread rotation
# ---------------------------------------------------------------------------
def exercise_3_k_rotation(n=4):
    """
    TODO:
    - Given strings = ["one", "two", "three", "four"], create 4 threads.
    - Use 4 semaphores.  sem[0] starts at 1, rest at 0.
    - Each thread i: for n rounds: acquire sem[i], append strings[i],
      release sem[(i+1)%4].
    - Start threads in REVERSE order.  Join all.
    - Return the output list.
    - Assert output == ["one","two","three","four"] * n.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_semaphore(n=5):
    sem_foo = threading.Semaphore(1)
    sem_bar = threading.Semaphore(0)
    output = []

    def foo():
        for _ in range(n):
            sem_foo.acquire()
            output.append("foo")
            sem_bar.release()

    def bar():
        for _ in range(n):
            sem_bar.acquire()
            output.append("bar")
            sem_foo.release()

    t2 = threading.Thread(target=bar)
    t1 = threading.Thread(target=foo)
    t2.start()
    time.sleep(0.01)
    t1.start()
    t1.join()
    t2.join()

    expected = []
    for _ in range(n):
        expected.extend(["foo", "bar"])
    assert output == expected, f"Got {output}"
    print(f"[Solution 1] {''.join(output)}")
    return output


def solution_2_condition(n=5):
    cond = threading.Condition()
    state = {"turn": "foo"}
    output = []

    def foo():
        for _ in range(n):
            with cond:
                cond.wait_for(lambda: state["turn"] == "foo")
                output.append("foo")
                state["turn"] = "bar"
                cond.notify()

    def bar():
        for _ in range(n):
            with cond:
                cond.wait_for(lambda: state["turn"] == "bar")
                output.append("bar")
                state["turn"] = "foo"
                cond.notify()

    t2 = threading.Thread(target=bar)
    t1 = threading.Thread(target=foo)
    t2.start()
    time.sleep(0.01)
    t1.start()
    t1.join()
    t2.join()

    expected = []
    for _ in range(n):
        expected.extend(["foo", "bar"])
    assert output == expected, f"Got {output}"
    print(f"[Solution 2] {''.join(output)}")
    return output


def solution_3_k_rotation(n=4):
    strings = ["one", "two", "three", "four"]
    k = len(strings)
    sems = [threading.Semaphore(1 if i == 0 else 0) for i in range(k)]
    output = []
    lock = threading.Lock()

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

    expected = strings * n
    assert output == expected, f"Got {output}"
    print(f"[Solution 3] {' '.join(output)}")
    return output


if __name__ == "__main__":
    print("=" * 60)
    print("Day 57 Exercises -- Print FooBar Alternately (LC 1115)")
    print("=" * 60)

    print("\n--- Solution 1: Semaphore ---")
    solution_1_semaphore()

    print("\n--- Solution 2: Condition ---")
    solution_2_condition()

    print("\n--- Solution 3: K-thread rotation ---")
    solution_3_k_rotation()

    print("\n" + "=" * 60)
    print("All solutions passed.")
    print("=" * 60)
