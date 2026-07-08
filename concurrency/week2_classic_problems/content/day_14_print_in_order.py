"""
Day 14: Print In Order (LeetCode 1114)
========================================

Topics Covered:
    1. Problem statement: 3 threads must print "first", "second", "third" in order
    2. Solution with Events
    3. Solution with Condition Variable
    4. Solution with Barriers
    5. Solution with Semaphores
    6. Generalization to N threads printing in order

=============================================================================
1. PROBLEM STATEMENT
=============================================================================

    Three threads are given functions that print "first", "second", "third".
    The threads may start in ANY order, but the output must always be:

        first second third

    Timeline with correct synchronization:

        Thread A:  |==first==|
        Thread B:             |==second==|
        Thread C:                         |==third==|
                   +---------+-----------+------------> time

=============================================================================
2. SOLUTION WITH EVENTS
=============================================================================

    threading.Event -- a one-shot flag: wait() blocks, set() unblocks all.
    Create two events: first_done and second_done.
      - Thread A prints "first", sets first_done
      - Thread B waits on first_done, prints "second", sets second_done
      - Thread C waits on second_done, prints "third"

=============================================================================
3. SOLUTION WITH CONDITION VARIABLE
=============================================================================

    Condition variable with a shared step counter:
      - Each thread calls wait_for(lambda: step == my_turn)
      - After printing, increments step and calls notify_all()

=============================================================================
4. SOLUTION WITH BARRIERS
=============================================================================

    threading.Barrier(2) blocks until 2 threads call wait().
    Chain two barriers: A and B meet at barrier_1, B and C at barrier_2.

=============================================================================
5. SOLUTION WITH SEMAPHORES
=============================================================================

    Semaphore(0) blocks on acquire() until another thread calls release().
      - Thread A prints "first", releases sem_1
      - Thread B acquires sem_1, prints "second", releases sem_2
      - Thread C acquires sem_2, prints "third"

=============================================================================
6. GENERALIZATION TO N THREADS
=============================================================================

    For N threads in order 0..N-1, create N-1 Events. Thread i waits on
    event[i-1], then sets event[i]. Thread 0 runs immediately.

    INTERVIEW: "How would you ensure three threads print in order?" →
    Use N-1 synchronization gates (Events or Semaphores initialized to
    0). Thread 1 runs immediately and signals gate_1. Thread 2 waits on
    gate_1, prints, then signals gate_2. Thread 3 waits on gate_2 and
    prints. Each gate enforces a happens-before relationship, creating a
    chain of dependencies regardless of thread scheduling order.
"""

import threading
import time
import random


# =============================================================================
# DEMO 1: Event Solution
# =============================================================================

def demo_event_solution():
    """Use threading.Event to enforce first -> second -> third ordering."""
    print("=" * 60)
    print("DEMO: EVENT SOLUTION")
    print("=" * 60)

    def run_once(trial):
        first_done = threading.Event()
        second_done = threading.Event()
        output = []

        def print_first():
            output.append("first")
            first_done.set()

        def print_second():
            first_done.wait()
            output.append("second")
            second_done.set()

        def print_third():
            second_done.wait()
            output.append("third")

        funcs = [print_first, print_second, print_third]
        random.shuffle(funcs)
        threads = [threading.Thread(target=f) for f in funcs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for trial in range(5):
        result = run_once(trial)
        status = "OK" if result == ["first", "second", "third"] else "FAIL"
        print(f"    Trial {trial + 1}: {' '.join(result)}  [{status}]")

    print()


# =============================================================================
# DEMO 2: Condition Variable Solution
# =============================================================================

def demo_condition_solution():
    """Use a Condition variable with a shared counter for ordering."""
    print("=" * 60)
    print("DEMO: CONDITION VARIABLE SOLUTION")
    print("=" * 60)

    def run_once(trial):
        cv = threading.Condition()
        step = [0]  # mutable counter: 0 = first, 1 = second, 2 = third
        output = []

        def print_first():
            with cv:
                cv.wait_for(lambda: step[0] == 0)
                output.append("first")
                step[0] = 1
                cv.notify_all()

        def print_second():
            with cv:
                cv.wait_for(lambda: step[0] == 1)
                output.append("second")
                step[0] = 2
                cv.notify_all()

        def print_third():
            with cv:
                cv.wait_for(lambda: step[0] == 2)
                output.append("third")
                step[0] = 3
                cv.notify_all()

        funcs = [print_first, print_second, print_third]
        random.shuffle(funcs)
        threads = [threading.Thread(target=f) for f in funcs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for trial in range(5):
        result = run_once(trial)
        status = "OK" if result == ["first", "second", "third"] else "FAIL"
        print(f"    Trial {trial + 1}: {' '.join(result)}  [{status}]")

    print()


# =============================================================================
# DEMO 3: Barrier Solution
# =============================================================================

def demo_barrier_solution():
    """Use threading.Barrier to create rendezvous points between threads."""
    print("=" * 60)
    print("DEMO: BARRIER SOLUTION")
    print("=" * 60)

    def run_once(trial):
        barrier_1 = threading.Barrier(2)  # sync point between A and B
        barrier_2 = threading.Barrier(2)  # sync point between B and C
        output = []

        def print_first():
            output.append("first")
            barrier_1.wait()  # signal B that first is done

        def print_second():
            barrier_1.wait()  # wait for A to finish
            output.append("second")
            barrier_2.wait()  # signal C that second is done

        def print_third():
            barrier_2.wait()  # wait for B to finish
            output.append("third")

        funcs = [print_first, print_second, print_third]
        random.shuffle(funcs)
        threads = [threading.Thread(target=f) for f in funcs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for trial in range(5):
        result = run_once(trial)
        status = "OK" if result == ["first", "second", "third"] else "FAIL"
        print(f"    Trial {trial + 1}: {' '.join(result)}  [{status}]")

    print()


# =============================================================================
# DEMO 4: Semaphore Solution
# =============================================================================

def demo_semaphore_solution():
    """Use Semaphore(0) as a signaling mechanism for ordering."""
    print("=" * 60)
    print("DEMO: SEMAPHORE SOLUTION")
    print("=" * 60)

    def run_once(trial):
        sem_1 = threading.Semaphore(0)  # blocks until first is done
        sem_2 = threading.Semaphore(0)  # blocks until second is done
        output = []

        def print_first():
            output.append("first")
            sem_1.release()

        def print_second():
            sem_1.acquire()
            output.append("second")
            sem_2.release()

        def print_third():
            sem_2.acquire()
            output.append("third")

        funcs = [print_first, print_second, print_third]
        random.shuffle(funcs)
        threads = [threading.Thread(target=f) for f in funcs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    for trial in range(5):
        result = run_once(trial)
        status = "OK" if result == ["first", "second", "third"] else "FAIL"
        print(f"    Trial {trial + 1}: {' '.join(result)}  [{status}]")

    print()


# =============================================================================
# DEMO 5: Generalized N-Thread Solution
# =============================================================================

def demo_generalized_n_threads():
    """Generalize to N threads, each printing its ordinal in sequence."""
    print("=" * 60)
    print("DEMO: GENERALIZED N-THREAD SOLUTION")
    print("=" * 60)

    N = 6

    def run_once(trial):
        # N-1 events: gates[i] is set when thread i finishes, unblocking i+1
        gates = [threading.Event() for _ in range(N)]
        output = []
        output_lock = threading.Lock()

        def worker(index):
            if index > 0:
                gates[index - 1].wait()  # wait for predecessor
            with output_lock:
                output.append(index)
            gates[index].set()  # unblock successor

        # Create threads and shuffle to randomize start order
        indexed_workers = list(range(N))
        random.shuffle(indexed_workers)
        threads = []
        for i in indexed_workers:
            t = threading.Thread(target=worker, args=(i,))
            threads.append(t)
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return output

    expected = list(range(N))
    for trial in range(5):
        result = run_once(trial)
        status = "OK" if result == expected else "FAIL"
        labels = " ".join(str(x) for x in result)
        print(f"    Trial {trial + 1} (N={N}): [{labels}]  [{status}]")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 14: PRINT IN ORDER (LEETCODE 1114)")
    print("=" * 60 + "\n")

    demo_event_solution()
    demo_condition_solution()
    demo_barrier_solution()
    demo_semaphore_solution()
    demo_generalized_n_threads()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Event is the simplest tool for one-shot sequencing. Each
       predecessor sets an event; the successor waits on it.

    2. Condition variables work when ordering depends on a shared
       predicate (e.g. step counter). More flexible, more ceremony.

    3. Barriers enforce rendezvous points between pairs of threads.
       Good for phased computation, slightly awkward for pure ordering.

    4. Semaphore(0) acts as a gate: acquire blocks until another
       thread calls release. Minimal overhead, widely portable.

    5. For N threads in order, create N-1 synchronization objects
       (Events or Semaphores). Thread i waits on gate[i-1], then
       sets gate[i]. Thread 0 runs immediately. O(N) objects, O(1)
       sync work per thread.

    6. All four solutions were verified across multiple randomized
       trials. Shuffling thread start order confirms correctness
       regardless of scheduling.

    Tomorrow: Building Bounded Buffer (Producer-Consumer) patterns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Event objects — a set/wait flag for one thread to signal
#   another that a stage is done —
#   https://docs.python.org/3/library/threading.html#event-objects
# - Python docs — Barrier objects — releasing a fixed number of threads only
#   once all have arrived —
#   https://docs.python.org/3/library/threading.html#barrier-objects
# =============================================================================
