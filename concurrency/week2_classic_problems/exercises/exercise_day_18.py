"""
Exercise -- Day 18: Building H2O (LeetCode 1117)
==================================================

Multiple threads call hydrogen() or oxygen().  Group them into water
molecules: exactly 2 H + 1 O must synchronize before any can proceed.

LeetCode 1117: https://leetcode.com/problems/building-h2o/

QUIZ (5 MCQs)
--------------

Q1: Why can't a Barrier(3) alone solve the H2O problem?
    a) Barriers don't work with more than 2 threads
    b) A barrier doesn't distinguish thread types -- 3 H threads could
       form a "molecule"
    c) Barriers cause deadlocks
    d) Python doesn't support Barrier(3)

Q2: In the Semaphore+Barrier approach, what are the initial values of
    sem_h and sem_o?
    a) sem_h=1, sem_o=1
    b) sem_h=2, sem_o=1
    c) sem_h=1, sem_o=2
    d) sem_h=3, sem_o=0

Q3: After the barrier releases all 3 threads, why must the semaphores
    be released (not just left acquired)?
    a) To allow the next molecule's threads to enter
    b) To prevent memory leaks
    c) Python requires it
    d) The barrier automatically releases them

Q4: In a stress test with 100 H and 50 O threads, how many molecules
    should form?
    a) 100
    b) 50
    c) 150
    d) 33

Q5: How would you adapt this for H2SO4 (2H + 1S + 4O)?
    a) sem_h=2, sem_s=1, sem_o=4, barrier=Barrier(7)
    b) sem_h=2, sem_s=1, sem_o=4, barrier=Barrier(4)
    c) Use 3 separate barriers
    d) It's impossible with semaphores and barriers

ANSWERS: Q1=b, Q2=b, Q3=a, Q4=b, Q5=a


EXERCISES
---------
1. Implement H2O using Semaphore(2) + Semaphore(1) + Barrier(3).
2. Implement H2O using a Condition variable with counting.
3. Implement H3PO4 (3H + 1P + 4O = 8 threads per molecule).
"""

import threading
import time
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



def validate_molecules(output, formula):
    """Validate output against a chemical formula dict like {"H": 2, "O": 1}."""
    group_size = sum(formula.values())
    if len(output) % group_size != 0:
        return False, f"Output length {len(output)} not divisible by {group_size}"

    for i in range(0, len(output), group_size):
        group = output[i:i+group_size]
        counts = {}
        for c in group:
            counts[c] = counts.get(c, 0) + 1
        if counts != formula:
            return False, f"Invalid molecule at {i}: {counts} (expected {formula})"
    return True, f"{len(output)//group_size} valid molecules"


# ---------------------------------------------------------------------------
# Exercise 1: H2O with Semaphore + Barrier
# ---------------------------------------------------------------------------
def exercise_1_barrier(num_molecules=5):
    """
    TODO:
    - sem_h = Semaphore(2), sem_o = Semaphore(1), barrier = Barrier(3).
    - hydrogen(): acquire sem_h, append "H", barrier.wait(), release sem_h.
    - oxygen():   acquire sem_o, append "O", barrier.wait(), release sem_o.
    - Spawn 2*num_molecules H threads and num_molecules O threads.
    - Shuffle and start them.  Join all.
    - Validate with validate_molecules(output, {"H": 2, "O": 1}).
    - Return output list.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2: H2O with Condition variable
# ---------------------------------------------------------------------------
def exercise_2_condition(num_molecules=5):
    """
    TODO:
    - Use a Condition with h_count and o_count.
    - hydrogen(): wait_for(h_count < 2), increment h_count, append "H".
      If h_count==2 and o_count==1: reset both to 0, notify_all().
    - oxygen(): wait_for(o_count < 1), increment o_count, append "O".
      Same check and reset.
    - Spawn, shuffle, start, join, validate, return.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3: H3PO4 (phosphoric acid)
# ---------------------------------------------------------------------------
def exercise_3_h3po4(num_molecules=3):
    """
    TODO:
    H3PO4 = 3 hydrogen + 1 phosphorus + 4 oxygen = 8 threads per molecule.

    - sem_h = Semaphore(3), sem_p = Semaphore(1), sem_o = Semaphore(4).
    - barrier = Barrier(8).
    - Spawn 3*num H threads, 1*num P threads, 4*num O threads.
    - Validate with validate_molecules(output, {"H": 3, "P": 1, "O": 4}).
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_barrier(num_molecules=5):
    sem_h = threading.Semaphore(2)
    sem_o = threading.Semaphore(1)
    barrier = threading.Barrier(3)
    output = []
    lock = threading.Lock()

    def hydrogen():
        sem_h.acquire()
        with lock:
            output.append("H")
        barrier.wait()
        sem_h.release()

    def oxygen():
        sem_o.acquire()
        with lock:
            output.append("O")
        barrier.wait()
        sem_o.release()

    threads = []
    for _ in range(num_molecules * 2):
        threads.append(threading.Thread(target=hydrogen))
    for _ in range(num_molecules):
        threads.append(threading.Thread(target=oxygen))

    random.shuffle(threads)
    for t in threads:
        t.start()
        time.sleep(random.uniform(0, 0.002))
    for t in threads:
        t.join()

    valid, msg = validate_molecules(output, {"H": 2, "O": 1})
    print(f"[Solution 1] {''.join(output)}")
    print(f"  {msg}")
    assert valid
    return output


def solution_2_condition(num_molecules=5):
    cond = threading.Condition()
    state = {"h": 0, "o": 0}
    output = []
    lock = threading.Lock()

    def hydrogen():
        with cond:
            cond.wait_for(lambda: state["h"] < 2)
            state["h"] += 1
            with lock:
                output.append("H")
            if state["h"] == 2 and state["o"] == 1:
                state["h"] = 0
                state["o"] = 0
                cond.notify_all()

    def oxygen():
        with cond:
            cond.wait_for(lambda: state["o"] < 1)
            state["o"] += 1
            with lock:
                output.append("O")
            if state["h"] == 2 and state["o"] == 1:
                state["h"] = 0
                state["o"] = 0
                cond.notify_all()

    threads = []
    for _ in range(num_molecules * 2):
        threads.append(threading.Thread(target=hydrogen))
    for _ in range(num_molecules):
        threads.append(threading.Thread(target=oxygen))

    random.shuffle(threads)
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    valid, msg = validate_molecules(output, {"H": 2, "O": 1})
    print(f"[Solution 2] {''.join(output)}")
    print(f"  {msg}")
    assert valid
    return output


def solution_3_h3po4(num_molecules=3):
    sem_h = threading.Semaphore(3)
    sem_p = threading.Semaphore(1)
    sem_o = threading.Semaphore(4)
    barrier = threading.Barrier(8)
    output = []
    lock = threading.Lock()

    def hydrogen():
        sem_h.acquire()
        with lock:
            output.append("H")
        barrier.wait()
        sem_h.release()

    def phosphorus():
        sem_p.acquire()
        with lock:
            output.append("P")
        barrier.wait()
        sem_p.release()

    def oxygen():
        sem_o.acquire()
        with lock:
            output.append("O")
        barrier.wait()
        sem_o.release()

    threads = []
    for _ in range(num_molecules * 3):
        threads.append(threading.Thread(target=hydrogen))
    for _ in range(num_molecules):
        threads.append(threading.Thread(target=phosphorus))
    for _ in range(num_molecules * 4):
        threads.append(threading.Thread(target=oxygen))

    random.shuffle(threads)
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    valid, msg = validate_molecules(output, {"H": 3, "P": 1, "O": 4})
    groups = [output[i:i+8] for i in range(0, len(output), 8)]
    print(f"[Solution 3] H3PO4:")
    for i, g in enumerate(groups):
        print(f"  Molecule {i+1}: {''.join(g)}")
    print(f"  {msg}")
    assert valid
    return output


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 58 Exercises -- Building H2O (LC 1117)")
    print("=" * 60)

    print("\n--- Solution 1: Barrier + Semaphore ---")
    solution_1_barrier()

    print("\n--- Solution 2: Condition Variable ---")
    solution_2_condition()

    print("\n--- Solution 3: H3PO4 ---")
    solution_3_h3po4()

    print("\n" + "=" * 60)
    print("All solutions passed.")
    print("=" * 60)
