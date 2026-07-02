"""
Exercise -- Day 13: Dining Philosophers
=========================================

QUIZ (5 MCQs)
--------------

Q1: Which of the following is NOT one of the four Coffman conditions
    required for deadlock?
    a) Mutual exclusion
    b) Hold and wait
    c) Starvation
    d) Circular wait

Q2: In the lock-ordering solution to the dining philosophers problem,
    each philosopher picks up forks in what order?
    a) Always left fork first, then right fork
    b) Always right fork first, then left fork
    c) Always the lower-numbered fork first, then the higher-numbered
    d) Randomly choose which fork to pick up first

Q3: How does limiting philosophers at the table with a Semaphore(N-1)
    prevent deadlock?
    a) It prevents mutual exclusion on the forks
    b) It ensures at least one philosopher can always acquire both forks
    c) It eliminates the need for locks entirely
    d) It forces philosophers to eat in a fixed sequence

Q4: What does acquire(timeout=...) (try-lock) return when the lock
    cannot be obtained within the timeout period?
    a) It raises a TimeoutError
    b) It returns None
    c) It returns False
    d) It returns True but the lock is not held

Q5: A philosopher who repeatedly fails to acquire both forks while
    others eat successfully is experiencing:
    a) Deadlock
    b) Livelock
    c) Starvation
    d) A race condition

ANSWERS: Q1=c, Q2=c, Q3=b, Q4=c, Q5=c


EXERCISES
---------
1. exercise_1_lock_ordering()
   Implement dining philosophers with lock ordering.  Each philosopher
   always picks up the lower-numbered fork first.  This breaks the
   circular-wait condition and prevents deadlock.

2. exercise_2_semaphore_solution()
   Implement dining philosophers using a Semaphore(N-1) to limit
   how many philosophers may attempt to eat simultaneously.  At most
   N-1 philosophers sit down at once, guaranteeing at least one can
   always get both forks.

3. exercise_3_trylock_solution()
   Implement dining philosophers using acquire(timeout=...).  A
   philosopher picks up the left fork, attempts the right fork with a
   timeout, and if it fails, puts the left fork back and retries.

4. exercise_4_track_starvation()
   Add per-philosopher meal counting.  Run the simulation and detect
   whether any philosopher eats significantly fewer meals than the
   average (starvation detection).
"""

import threading
import time
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



NUM_PHILOSOPHERS = 5
MEALS_PER_PHILOSOPHER = 5


# ---------------------------------------------------------------------------
# Exercise 1 -- Lock Ordering
# ---------------------------------------------------------------------------
def exercise_1_lock_ordering():
    """
    TODO:
    - Create a list of 5 Lock objects (the forks).
    - Define a philosopher(pid, forks, meal_count) function:
        1. Determine left = pid, right = (pid + 1) % N.
        2. Pick the lower-numbered fork first, higher second.
        3. Acquire first fork, then second fork.
        4. "Eat" -- sleep briefly (e.g. 0.01s), increment meal_count[pid].
        5. Release both forks.
        6. "Think" -- sleep briefly (e.g. 0.01s).
        7. Repeat for MEALS_PER_PHILOSOPHER meals.
    - Launch 5 threads, one per philosopher.
    - Join all threads (with a reasonable timeout to prove no deadlock).
    - Assert every philosopher ate exactly MEALS_PER_PHILOSOPHER meals.
    - Return meal_count (list of ints).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Semaphore(N-1) Solution
# ---------------------------------------------------------------------------
def exercise_2_semaphore_solution():
    """
    TODO:
    - Create 5 Lock objects (forks) and a Semaphore(4) (seats).
    - Define a philosopher(pid, forks, seats, meal_count) function:
        1. Acquire the seats semaphore (limits concurrency to N-1).
        2. Acquire left fork (pid), then right fork ((pid+1) % N).
        3. Eat -- sleep briefly, increment meal_count[pid].
        4. Release right fork, then left fork.
        5. Release the seats semaphore.
        6. Think -- sleep briefly.
        7. Repeat for MEALS_PER_PHILOSOPHER meals.
    - Launch 5 threads, join all.
    - Assert every philosopher ate exactly MEALS_PER_PHILOSOPHER meals.
    - Return meal_count.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Try-Lock Solution
# ---------------------------------------------------------------------------
def exercise_3_trylock_solution():
    """
    TODO:
    - Create 5 Lock objects (forks).
    - Define a philosopher(pid, forks, meal_count) function:
        1. Acquire left fork (pid).
        2. Attempt to acquire right fork with acquire(timeout=0.01).
        3. If the right fork was acquired:
             - Eat, increment meal_count[pid], release both forks.
        4. If the right fork was NOT acquired:
             - Release the left fork (back off).
             - Sleep a small random time before retrying.
        5. Repeat until philosopher has eaten MEALS_PER_PHILOSOPHER meals.
    - Launch 5 threads, join all.
    - Assert every philosopher ate exactly MEALS_PER_PHILOSOPHER meals.
    - Return meal_count.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 4 -- Track Starvation
# ---------------------------------------------------------------------------
def exercise_4_track_starvation():
    """
    TODO:
    - Run a dining-philosophers simulation (use any deadlock-free
      strategy) where each philosopher tries to eat as many meals as
      possible within a fixed time window (e.g. 0.5 seconds).
    - Record how many meals each philosopher completes.
    - Compute the average meals across all philosophers.
    - A philosopher is "starved" if their meal count is less than
      half the average.
    - Return (meal_counts: list[int], starved: list[int]) where
      starved contains the pids of any starved philosophers.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_lock_ordering():
    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meal_count = [0] * NUM_PHILOSOPHERS

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        first = min(left, right)
        second = max(left, right)
        for _ in range(MEALS_PER_PHILOSOPHER):
            forks[first].acquire()
            forks[second].acquire()
            # eat
            time.sleep(0.005)
            meal_count[pid] += 1
            forks[second].release()
            forks[first].release()
            # think
            time.sleep(0.005)

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join(timeout=10)

    for i in range(NUM_PHILOSOPHERS):
        assert meal_count[i] == MEALS_PER_PHILOSOPHER, (
            f"Philosopher {i} ate {meal_count[i]}, expected {MEALS_PER_PHILOSOPHER}"
        )
    print(f"  [Solution 1] meal_count: {meal_count}")
    return meal_count


def solution_2_semaphore_solution():
    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    seats = threading.Semaphore(NUM_PHILOSOPHERS - 1)
    meal_count = [0] * NUM_PHILOSOPHERS

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        for _ in range(MEALS_PER_PHILOSOPHER):
            seats.acquire()
            forks[left].acquire()
            forks[right].acquire()
            # eat
            time.sleep(0.005)
            meal_count[pid] += 1
            forks[right].release()
            forks[left].release()
            seats.release()
            # think
            time.sleep(0.005)

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join(timeout=10)

    for i in range(NUM_PHILOSOPHERS):
        assert meal_count[i] == MEALS_PER_PHILOSOPHER, (
            f"Philosopher {i} ate {meal_count[i]}, expected {MEALS_PER_PHILOSOPHER}"
        )
    print(f"  [Solution 2] meal_count: {meal_count}")
    return meal_count


def solution_3_trylock_solution():
    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meal_count = [0] * NUM_PHILOSOPHERS

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        while meal_count[pid] < MEALS_PER_PHILOSOPHER:
            forks[left].acquire()
            got_right = forks[right].acquire(timeout=0.01)
            if got_right:
                # eat
                time.sleep(0.005)
                meal_count[pid] += 1
                forks[right].release()
                forks[left].release()
                # think
                time.sleep(0.005)
            else:
                # back off
                forks[left].release()
                time.sleep(random.uniform(0.001, 0.01))

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join(timeout=10)

    for i in range(NUM_PHILOSOPHERS):
        assert meal_count[i] == MEALS_PER_PHILOSOPHER, (
            f"Philosopher {i} ate {meal_count[i]}, expected {MEALS_PER_PHILOSOPHER}"
        )
    print(f"  [Solution 3] meal_count: {meal_count}")
    return meal_count


def solution_4_track_starvation():
    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meal_count = [0] * NUM_PHILOSOPHERS
    stop_event = threading.Event()
    duration = 0.5  # seconds

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        first = min(left, right)
        second = max(left, right)
        while not stop_event.is_set():
            forks[first].acquire()
            forks[second].acquire()
            if stop_event.is_set():
                forks[second].release()
                forks[first].release()
                break
            # eat
            time.sleep(0.002)
            meal_count[pid] += 1
            forks[second].release()
            forks[first].release()
            # think
            time.sleep(0.002)

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)
        t.start()

    time.sleep(duration)
    stop_event.set()

    for t in threads:
        t.join(timeout=5)

    avg = sum(meal_count) / NUM_PHILOSOPHERS if NUM_PHILOSOPHERS > 0 else 0
    starved = [i for i in range(NUM_PHILOSOPHERS) if meal_count[i] < avg / 2]

    print(f"  [Solution 4] meal_count: {meal_count}")
    print(f"  [Solution 4] average: {avg:.1f}, starved philosophers: {starved}")
    return meal_count, starved


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  EXERCISE -- DAY 11: DINING PHILOSOPHERS")
    print("=" * 60)

    print("\n--- Solution 1: Lock Ordering ---")
    solution_1_lock_ordering()

    print("\n--- Solution 2: Semaphore(N-1) ---")
    solution_2_semaphore_solution()

    print("\n--- Solution 3: Try-Lock ---")
    solution_3_trylock_solution()

    print("\n--- Solution 4: Track Starvation ---")
    solution_4_track_starvation()

    print("\n" + "=" * 60)
    print("  ALL SOLUTIONS PASSED")
    print("=" * 60)
