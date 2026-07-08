"""
Day 13: The Dining Philosophers Problem (LeetCode 1226)
=========================================================

Topics Covered:
    1. Problem statement (Dijkstra, 1965)
    2. Why the naive approach deadlocks
    3. Solution 1: Lock ordering (break circular wait)
    4. Solution 2: Semaphore limit (max N-1 diners)
    5. Solution 3: Try-lock with timeout (break hold-and-wait)

=============================================================================
1. PROBLEM STATEMENT (DIJKSTRA, 1965)
=============================================================================

    Five philosophers sit around a circular table. Between each pair of
    neighbors lies a single fork. A philosopher alternates between thinking
    and eating. To eat, a philosopher must pick up BOTH the fork on their
    left and the fork on their right. After eating, they put both forks down.

    ASCII diagram:

                      [Phil 0]
                     /         \\
                fork 4        fork 0
                  /               \\
            [Phil 4]             [Phil 1]
                |                   |
             fork 3             fork 1
                |                   |
            [Phil 3]             [Phil 2]
                  \\               /
                   fork 2--------

    Each philosopher i:
      - left fork  = fork[i]
      - right fork = fork[(i + 1) % 5]

    The problem captures the core tension of concurrent resource allocation:
    multiple processes competing for shared resources arranged in a cycle.

=============================================================================
2. WHY THE NAIVE APPROACH DEADLOCKS
=============================================================================

    Naive algorithm for philosopher i:
        1. Pick up left fork  (fork[i])
        2. Pick up right fork (fork[(i+1) % 5])
        3. Eat
        4. Put down right fork
        5. Put down left fork

    Deadlock scenario (all four Coffman conditions met):

        Mutual exclusion:   Each fork can be held by only one philosopher.
        Hold and wait:      A philosopher holds one fork while waiting for another.
        No preemption:      A fork cannot be forcibly taken from a philosopher.
        Circular wait:      Phil 0 holds fork 0, waits for fork 1.
                            Phil 1 holds fork 1, waits for fork 2.
                            Phil 2 holds fork 2, waits for fork 3.
                            Phil 3 holds fork 3, waits for fork 4.
                            Phil 4 holds fork 4, waits for fork 0.  <- cycle!

    If all five philosophers pick up their left fork simultaneously,
    every philosopher is waiting for their right neighbor to release
    a fork that will never be released. The system is frozen forever.

=============================================================================
3. SOLUTION 1: LOCK ORDERING (BREAK CIRCULAR WAIT)
=============================================================================

    Always acquire the lower-numbered fork first, regardless of which
    side it is on. This imposes a total order on resource acquisition
    and breaks the circular wait condition.

    Philosopher 0: forks (0, 1) -- pick up 0 first, then 1
    Philosopher 1: forks (1, 2) -- pick up 1 first, then 2
    Philosopher 2: forks (2, 3) -- pick up 2 first, then 3
    Philosopher 3: forks (3, 4) -- pick up 3 first, then 4
    Philosopher 4: forks (0, 4) -- pick up 0 first, then 4  <- reversed!

    Philosopher 4 now reaches for fork 0 first instead of fork 4. This
    means philosophers 0 and 4 contend for fork 0, breaking the cycle.
    At least one philosopher can always make progress.

=============================================================================
4. SOLUTION 2: SEMAPHORE LIMIT (MAX N-1 DINERS)
=============================================================================

    Allow at most N-1 philosophers to attempt eating simultaneously.
    With only 4 of 5 philosophers contending, at least one can always
    acquire both forks. This breaks the circular wait by preventing
    all N participants from entering the critical section.

    Implementation: a Semaphore(N-1) that each philosopher acquires
    before reaching for any fork.

=============================================================================
5. SOLUTION 3: TRY-LOCK WITH TIMEOUT (BREAK HOLD-AND-WAIT)
=============================================================================

    Instead of blocking forever on the second fork, use acquire(timeout=T).
    If the second fork is not available within T seconds, release the first
    fork and retry. This breaks the hold-and-wait condition: a philosopher
    never holds a resource indefinitely while waiting for another.

    Trade-off: may cause livelock if all philosophers retry in lockstep.
    Adding random jitter to think times mitigates this in practice.

    INTERVIEW: "How do you solve the dining philosophers problem?" →
    Three main approaches: (1) Lock ordering -- always pick up the
    lower-numbered fork first, which breaks the circular wait condition
    and prevents deadlock. (2) Limit concurrency -- allow at most N-1
    philosophers to attempt eating simultaneously via a semaphore, so
    at least one can always acquire both forks. (3) Try-lock with timeout
    -- if the second fork is unavailable, release the first and retry
    with random backoff to avoid livelock.
"""

import threading
import time
import random

NUM_PHILOSOPHERS = 5
MEALS_PER_PHILOSOPHER = 3


# =============================================================================
# Shared logging helper
# =============================================================================

_print_lock = threading.Lock()


def log(phil_id, action, detail=""):
    """Thread-safe timestamped log entry."""
    ts = time.monotonic()
    label = f"Phil-{phil_id}"
    msg = f"    [{ts:8.3f}] {label}: {action}"
    if detail:
        msg += f"  ({detail})"
    with _print_lock:
        print(msg)


# =============================================================================
# DEMO 1: Naive Implementation -- DEADLOCKS
# =============================================================================

def demo_deadlock():
    """Naive dining philosophers that deadlocks.

    Each philosopher picks up left fork then right fork. A watchdog
    thread detects if no philosopher has eaten within a timeout window,
    declares deadlock, and terminates the demo.
    """
    print("=" * 65)
    print("DEMO 1: NAIVE APPROACH -- DEADLOCK DETECTION")
    print("=" * 65)
    print("  Each philosopher picks up left fork, then right fork.")
    print("  If all grab left simultaneously, deadlock occurs.\n")

    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meals_eaten = [0] * NUM_PHILOSOPHERS
    deadlocked = threading.Event()
    last_eat_time = [time.monotonic()]
    eat_lock = threading.Lock()

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        while meals_eaten[pid] < MEALS_PER_PHILOSOPHER and not deadlocked.is_set():
            # Think
            log(pid, "thinking")
            time.sleep(random.uniform(0.001, 0.005))

            if deadlocked.is_set():
                break

            # Pick up left fork
            log(pid, "pickup left fork", f"fork {left}")
            forks[left].acquire()

            if deadlocked.is_set():
                forks[left].release()
                break

            # Small delay to increase deadlock probability
            time.sleep(0.01)

            # Pick up right fork
            log(pid, "pickup right fork", f"fork {right}")
            forks[right].acquire()

            if deadlocked.is_set():
                forks[right].release()
                forks[left].release()
                break

            # Eat
            meals_eaten[pid] += 1
            log(pid, f"EATING meal {meals_eaten[pid]}")
            with eat_lock:
                last_eat_time[0] = time.monotonic()
            time.sleep(random.uniform(0.005, 0.01))

            # Put down forks
            forks[right].release()
            forks[left].release()
            log(pid, "putdown both forks")

    def watchdog():
        """Detect deadlock: if no eating happens for 2 seconds, declare deadlock."""
        while not deadlocked.is_set():
            time.sleep(0.5)
            with eat_lock:
                elapsed = time.monotonic() - last_eat_time[0]
            total = sum(meals_eaten)
            if elapsed > 2.0 and total < NUM_PHILOSOPHERS * MEALS_PER_PHILOSOPHER:
                print(f"\n    *** DEADLOCK DETECTED after {elapsed:.1f}s of no eating ***")
                print(f"    *** Meals completed: {meals_eaten} ***\n")
                deadlocked.set()
                return
            if total >= NUM_PHILOSOPHERS * MEALS_PER_PHILOSOPHER:
                return

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,), daemon=True)
        threads.append(t)
    wd = threading.Thread(target=watchdog, daemon=True)

    for t in threads:
        t.start()
    wd.start()

    wd.join(timeout=5.0)
    deadlocked.set()  # ensure all threads exit
    for t in threads:
        t.join(timeout=1.0)

    if sum(meals_eaten) < NUM_PHILOSOPHERS * MEALS_PER_PHILOSOPHER:
        print("  Result: DEADLOCKED -- not all philosophers finished eating.")
    else:
        print("  Result: Got lucky -- no deadlock this time (rare).")
    print()


# =============================================================================
# DEMO 2: Lock Ordering -- Always Acquire Lower-Numbered Fork First
# =============================================================================

def demo_lock_ordering():
    """Fix deadlock by imposing a total order on fork acquisition.

    Each philosopher always picks up the lower-numbered fork first.
    This breaks the circular wait condition.
    """
    print("=" * 65)
    print("DEMO 2: LOCK ORDERING -- LOWER-NUMBERED FORK FIRST")
    print("=" * 65)
    print("  Philosophers always acquire the lower-numbered fork first.")
    print("  Phil 4 picks up fork 0 before fork 4, breaking the cycle.\n")

    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meals_eaten = [0] * NUM_PHILOSOPHERS

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS
        first = min(left, right)
        second = max(left, right)

        for meal in range(1, MEALS_PER_PHILOSOPHER + 1):
            # Think
            log(pid, "thinking")
            time.sleep(random.uniform(0.01, 0.03))

            # Pick up forks in order
            log(pid, "pickup first fork", f"fork {first}")
            forks[first].acquire()

            log(pid, "pickup second fork", f"fork {second}")
            forks[second].acquire()

            # Eat
            meals_eaten[pid] += 1
            log(pid, f"EATING meal {meal}")
            time.sleep(random.uniform(0.01, 0.02))

            # Put down forks
            forks[second].release()
            forks[first].release()
            log(pid, "putdown both forks")

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)

    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    print(f"\n  Result: All philosophers ate {MEALS_PER_PHILOSOPHER} meals each.")
    print(f"  Meals:  {meals_eaten}")
    print(f"  Time:   {elapsed:.2f}s -- no deadlock!")
    print()


# =============================================================================
# DEMO 3: Semaphore Limit -- Max N-1 Philosophers Eating
# =============================================================================

def demo_semaphore_limit():
    """Fix deadlock by limiting concurrent diners to N-1.

    A Semaphore(4) ensures at most 4 of 5 philosophers attempt to eat
    at once. With one fewer contender, circular wait cannot form.
    """
    print("=" * 65)
    print("DEMO 3: SEMAPHORE LIMIT -- AT MOST N-1 DINERS")
    print("=" * 65)
    print(f"  Semaphore({NUM_PHILOSOPHERS - 1}) limits concurrent diners.")
    print("  With at most 4 contenders, at least one always gets both forks.\n")

    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meals_eaten = [0] * NUM_PHILOSOPHERS
    table_sem = threading.Semaphore(NUM_PHILOSOPHERS - 1)

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS

        for meal in range(1, MEALS_PER_PHILOSOPHER + 1):
            # Think
            log(pid, "thinking")
            time.sleep(random.uniform(0.01, 0.03))

            # Limit table occupancy
            table_sem.acquire()
            log(pid, "seated at table", "semaphore acquired")

            # Pick up left fork, then right (naive order is safe now)
            log(pid, "pickup left fork", f"fork {left}")
            forks[left].acquire()

            log(pid, "pickup right fork", f"fork {right}")
            forks[right].acquire()

            # Eat
            meals_eaten[pid] += 1
            log(pid, f"EATING meal {meal}")
            time.sleep(random.uniform(0.01, 0.02))

            # Put down forks
            forks[right].release()
            forks[left].release()
            log(pid, "putdown both forks")

            # Leave table
            table_sem.release()
            log(pid, "left table", "semaphore released")

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)

    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    print(f"\n  Result: All philosophers ate {MEALS_PER_PHILOSOPHER} meals each.")
    print(f"  Meals:  {meals_eaten}")
    print(f"  Time:   {elapsed:.2f}s -- no deadlock!")
    print()


# =============================================================================
# DEMO 4: Try-Lock with Timeout -- Break Hold-and-Wait
# =============================================================================

def demo_trylock_timeout():
    """Fix deadlock by using acquire(timeout=...) on the second fork.

    If the second fork is not available within the timeout, release the
    first fork, back off briefly, and retry. No philosopher holds a
    resource indefinitely while waiting for another.
    """
    print("=" * 65)
    print("DEMO 4: TRY-LOCK WITH TIMEOUT -- BREAK HOLD-AND-WAIT")
    print("=" * 65)
    print("  Philosopher tries to acquire second fork with a timeout.")
    print("  On failure, releases first fork, backs off, and retries.\n")

    forks = [threading.Lock() for _ in range(NUM_PHILOSOPHERS)]
    meals_eaten = [0] * NUM_PHILOSOPHERS
    retry_counts = [0] * NUM_PHILOSOPHERS

    def philosopher(pid):
        left = pid
        right = (pid + 1) % NUM_PHILOSOPHERS

        for meal in range(1, MEALS_PER_PHILOSOPHER + 1):
            # Think
            log(pid, "thinking")
            time.sleep(random.uniform(0.01, 0.03))

            acquired_both = False
            while not acquired_both:
                # Pick up left fork
                log(pid, "pickup left fork", f"fork {left}")
                forks[left].acquire()

                # Try to pick up right fork with timeout
                got_right = forks[right].acquire(timeout=0.05)

                if got_right:
                    log(pid, "pickup right fork", f"fork {right}")
                    acquired_both = True
                else:
                    # Could not get right fork -- release left and retry
                    forks[left].release()
                    retry_counts[pid] += 1
                    log(pid, "RETRY", f"could not get fork {right}, backed off")
                    time.sleep(random.uniform(0.01, 0.05))  # random backoff

            # Eat
            meals_eaten[pid] += 1
            log(pid, f"EATING meal {meal}")
            time.sleep(random.uniform(0.01, 0.02))

            # Put down forks
            forks[right].release()
            forks[left].release()
            log(pid, "putdown both forks")

    threads = []
    for i in range(NUM_PHILOSOPHERS):
        t = threading.Thread(target=philosopher, args=(i,))
        threads.append(t)

    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    print(f"\n  Result: All philosophers ate {MEALS_PER_PHILOSOPHER} meals each.")
    print(f"  Meals:   {meals_eaten}")
    print(f"  Retries: {retry_counts}")
    print(f"  Time:    {elapsed:.2f}s -- no deadlock!")
    print()


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 13: THE DINING PHILOSOPHERS PROBLEM")
    print("=" * 65 + "\n")

    demo_deadlock()
    demo_lock_ordering()
    demo_semaphore_limit()
    demo_trylock_timeout()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. The Dining Philosophers problem models circular resource
       contention. The naive approach satisfies all four Coffman
       conditions and deadlocks when all threads grab one resource.

    2. Lock ordering (always acquire lower-numbered fork first)
       breaks circular wait. Simple, zero overhead, widely used.
       The go-to solution when resources have a natural ordering.

    3. Semaphore limit (allow at most N-1 diners) breaks circular
       wait by preventing full participation. Easy to implement,
       but reduces maximum concurrency by one slot.

    4. Try-lock with timeout (acquire with timeout, release and
       retry on failure) breaks hold-and-wait. Adds complexity
       and retry overhead, but works when resources lack a
       natural ordering. Random backoff prevents livelock.

    5. In production code, prefer lock ordering when possible.
       It is the simplest, most efficient, and most predictable.
       Reserve try-lock for cases where ordering is impractical.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Dijkstra (EWD310) — the paper that introduced the dining philosophers as a
#   deadlock/starvation illustration —
#   https://www.cs.utexas.edu/users/EWD/transcriptions/EWD03xx/EWD310.html
# - Allen Downey — 'The Little Book of Semaphores' — dining philosophers and
#   the max-N-1 / lock-ordering solutions —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
