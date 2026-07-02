"""
Exercise — Day 1: Concurrency Fundamentals
============================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_01.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the difference between concurrency and parallelism?
    A) They are the same thing
    B) Concurrency is multiple tasks making progress over time;
       parallelism is tasks running at the exact same instant
    C) Parallelism is only for single-core CPUs
    D) Concurrency requires multiple CPU cores

Q2: Why can't Python achieve true CPU parallelism with threads?
    A) Python threads are not real OS threads
    B) The Global Interpreter Lock (GIL) serializes CPU-bound bytecodes
    C) Python doesn't support multi-core CPUs
    D) threading.Thread creates green threads, not OS threads

Q3: What is a race condition?
    A) When threads run too fast
    B) When the program's correctness depends on the timing of threads
    C) When two threads access different variables
    D) When only one thread is running

Q4: Which Coffman condition does "lock ordering" prevent?
    A) Mutual Exclusion
    B) Hold and Wait
    C) No Preemption
    D) Circular Wait

Q5: Why does `counter += 1` cause race conditions even with the GIL?
    A) The GIL doesn't exist in Python 3
    B) += compiles to multiple bytecodes (LOAD, ADD, STORE) and the
       GIL can release between them
    C) Python variables are immutable
    D) The GIL only protects I/O operations

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Concurrency is interleaved progress; parallelism is simultaneous.
Q2 = B  The GIL serializes bytecodes, preventing true CPU parallelism.
Q3 = B  Correctness depends on scheduling order — non-deterministic.
Q4 = D  Lock ordering breaks circular wait, preventing deadlock.
Q5 = B  += is LOAD/ADD/STORE; the GIL can release between them.
"""

import threading
import time
import os
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Identify the race condition
# =============================================================================
# The function below has a race condition. Run it and observe the output.
# Then answer: What is the expected value? What do you actually get?

def exercise_1_observe_race():
    """
    TODO: Run this function and note the difference between expected and actual.
    Then uncomment the print statements at the bottom to record your answer.
    """
    shared = {"balance": 0}
    num_threads = 5
    deposits = 50_000

    def deposit():
        for _ in range(deposits):
            shared["balance"] += 1

    threads = [threading.Thread(target=deposit) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # TODO: Uncomment and fill in:
    # print(f"  Expected: ???")
    # print(f"  Actual:   {shared['balance']}")
    # print(f"  Race condition present: ???")
    pass


# =============================================================================
# EXERCISE 2: Prove threads share memory
# =============================================================================
# Write a function that launches 3 threads. Each thread should append its
# name to a shared list. After all threads complete, print the list to
# show that all threads wrote to the SAME list object.

def exercise_2_shared_memory():
    """
    TODO: Create a shared list. Launch 3 threads, each appending
    f"Thread-{i}" to the list. Print the list after all threads join.
    """
    pass


# =============================================================================
# EXERCISE 3: Identify all 4 Coffman conditions
# =============================================================================
# Given the scenario below, identify which Coffman conditions are present.

def exercise_3_coffman_conditions():
    """
    Scenario:
        Thread A holds Lock1, wants Lock2.
        Thread B holds Lock2, wants Lock1.
        Locks are exclusive (only one thread at a time).
        No thread can take a lock from another thread.

    TODO: For each condition, set True/False:
    """
    # mutual_exclusion = ???
    # hold_and_wait = ???
    # no_preemption = ???
    # circular_wait = ???

    # TODO: Uncomment and fill in:
    # print(f"  Mutual Exclusion: {mutual_exclusion}")
    # print(f"  Hold and Wait:    {hold_and_wait}")
    # print(f"  No Preemption:    {no_preemption}")
    # print(f"  Circular Wait:    {circular_wait}")
    # print(f"  All 4 present → Deadlock: {all([mutual_exclusion, hold_and_wait, no_preemption, circular_wait])}")
    pass


# =============================================================================
# EXERCISE 4: Process vs Thread — Same PID check
# =============================================================================
# Launch 3 threads and have each print os.getpid(). Verify they all share
# the same PID (because threads share the same process).

def exercise_4_same_pid():
    """
    TODO: Launch 3 threads that each record os.getpid() in a shared set.
    After joining, assert the set has exactly 1 unique PID.
    """
    pass


# =============================================================================
# EXERCISE 5: Context switch counter
# =============================================================================
# Two threads alternate printing "A" and "B". Use time.sleep(0.001) between
# prints to encourage context switching. Collect the output in a shared list
# and count how many times the output switches from A→B or B→A.

def exercise_5_context_switches():
    """
    TODO: Two threads append "A" or "B" to a shared list (100 items each).
    Count the number of transitions (A→B or B→A) in the final list.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def solution_1():
    print("  --- Solution 1: Observe Race Condition ---")
    shared = {"balance": 0}
    num_threads = 5
    deposits = 50_000

    def deposit():
        for _ in range(deposits):
            shared["balance"] += 1

    threads = [threading.Thread(target=deposit) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    expected = num_threads * deposits
    print(f"  Expected: {expected:,}")
    print(f"  Actual:   {shared['balance']:,}")
    print(f"  Lost:     {expected - shared['balance']:,}")
    print(f"  Race condition present: {shared['balance'] != expected}")
    print()


def solution_2():
    print("  --- Solution 2: Shared Memory ---")
    shared_list = []

    def append_name(i):
        shared_list.append(f"Thread-{i}")

    threads = [threading.Thread(target=append_name, args=(i,)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Shared list: {shared_list}")
    print(f"  All 3 threads wrote to the SAME list: {len(shared_list) == 3}")
    print()


def solution_3():
    print("  --- Solution 3: Coffman Conditions ---")
    mutual_exclusion = True
    hold_and_wait = True
    no_preemption = True
    circular_wait = True

    print(f"  Mutual Exclusion: {mutual_exclusion} (locks are exclusive)")
    print(f"  Hold and Wait:    {hold_and_wait} (each holds one, wants another)")
    print(f"  No Preemption:    {no_preemption} (can't take lock from other)")
    print(f"  Circular Wait:    {circular_wait} (A→B→A cycle)")
    print(f"  All 4 → Deadlock: {all([mutual_exclusion, hold_and_wait, no_preemption, circular_wait])}")
    print()


def solution_4():
    print("  --- Solution 4: Same PID ---")
    pids = set()
    lock = threading.Lock()

    def record_pid():
        with lock:
            pids.add(os.getpid())

    threads = [threading.Thread(target=record_pid) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Unique PIDs: {pids}")
    print(f"  All threads share same process: {len(pids) == 1}")
    print()


def solution_5():
    print("  --- Solution 5: Context Switch Counter ---")
    output = []
    lock = threading.Lock()

    def writer(label, count):
        for _ in range(count):
            with lock:
                output.append(label)
            time.sleep(0.001)

    t_a = threading.Thread(target=writer, args=("A", 100))
    t_b = threading.Thread(target=writer, args=("B", 100))

    t_a.start()
    t_b.start()
    t_a.join()
    t_b.join()

    transitions = sum(1 for i in range(1, len(output)) if output[i] != output[i-1])
    print(f"  Total items: {len(output)}")
    print(f"  Transitions (A↔B): {transitions}")
    print(f"  First 30: {''.join(output[:30])}")
    print(f"  More transitions = more context switching")
    print()


if __name__ == "__main__":
    print("\n" + "█" * 60)
    print("  EXERCISE DAY 1: CONCURRENCY FUNDAMENTALS")
    print("█" * 60 + "\n")

    print("Running solutions:\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
