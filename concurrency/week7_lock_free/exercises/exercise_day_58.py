"""
Exercise -- Day 58: Memory Ordering and Barriers
==================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_60.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What does "acquire" semantics on a load guarantee?
    A) The load is performed before any stores
    B) No memory operation AFTER this load can be reordered BEFORE it
    C) All previous stores become visible to other threads
    D) The variable is atomically incremented

Q2: What does "release" semantics on a store guarantee?
    A) The store frees the associated memory
    B) No memory operation BEFORE this store can be reordered AFTER it
    C) The store is immediately visible to all threads
    D) No other thread can read the variable until the store completes

Q3: Under the x86 Total Store Order (TSO) memory model, which type of
    reordering CAN still occur?
    A) Load-Load reordering
    B) Store-Store reordering
    C) Store-Load reordering (a later load can pass an earlier store)
    D) All reorderings are prevented by TSO

Q4: In the happens-before relationship, which Python operation establishes
    that all writes by thread A are visible to thread B?
    A) Both threads import the same module
    B) Thread A calls t.start() or thread B calls t.join()
    C) Both threads access the same global variable
    D) Thread A prints before thread B prints

Q5: How does Python's GIL relate to memory ordering?
    A) The GIL prevents all memory reordering
    B) GIL acquire/release act as implicit memory barriers, ensuring
       visibility of writes made while the GIL was held
    C) The GIL has no effect on memory ordering
    D) The GIL only orders writes to integers, not other objects

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Acquire = one-way barrier: later ops cannot move before the load.
Q2 = B  Release = one-way barrier: earlier ops cannot move after the store.
Q3 = C  TSO prevents most reorderings but a load can still pass a
        preceding store to a DIFFERENT address (store buffer effect).
Q4 = B  thread.start() and thread.join() are happens-before edges in
        Python's memory model (and in POSIX threads / Java / C++).
Q5 = B  The GIL is a mutex; acquiring/releasing it issues memory barriers
        that flush the store buffer, making writes visible.
"""

import threading
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement Dekker's algorithm with Python threads
# =============================================================================
def exercise_1_dekkers_algorithm():
    """
    TODO:
    Implement Dekker's mutual exclusion algorithm for 2 threads:
    - Use two flags: flag[0] and flag[1] (both initially False)
    - Use a turn variable (initially 0)
    - Each thread i sets flag[i] = True, then checks if flag[j] is True.
      If so, if it's not thread i's turn, it backs off (sets flag[i] = False,
      waits until turn == i, then retries).
    - Critical section: increment a shared counter.
    - After critical section: set turn = j, set flag[i] = False.

    Run 2 threads, each entering the critical section 100_000 times.
    Verify the counter == 200_000 (mutual exclusion held).

    Note: In Python, the GIL makes this "work" even without real barriers.
    The point is to understand the algorithm's structure.

    Return: dict {"counter": int, "correct": bool}
    """
    pass


# =============================================================================
# EXERCISE 2: Show happens-before via thread.join()
# =============================================================================
def exercise_2_happens_before_join():
    """
    TODO:
    Demonstrate the happens-before guarantee of thread.join():
    - Create a mutable container (e.g., a dict) in the main thread.
    - Spawn a thread that writes several key-value pairs to the dict,
      then writes a "done" flag.
    - In the main thread, call t.join().
    - After join returns, read the dict and verify ALL writes are visible
      WITHOUT any explicit lock.
    - This works because join() provides a happens-before edge.

    Also show the contrast: start a thread that writes to a dict, but
    check the dict BEFORE join (using a small sleep). Note that the
    values might or might not be visible (no guarantee without join).

    Return: dict {"after_join_visible": bool, "entries_count": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Simulate acquire-release flag-based handoff
# =============================================================================
def exercise_3_acquire_release_handoff():
    """
    TODO:
    Simulate an acquire-release pattern for data handoff between 2 threads:
    - Thread A (producer):
        1. Write data into a shared list (e.g., payload = [1, 2, 3, 4, 5])
        2. Set a "ready" flag to True (this is the RELEASE store)
    - Thread B (consumer):
        1. Spin-wait until "ready" is True (this is the ACQUIRE load)
        2. Read the shared list and verify it matches the expected payload

    The idea: if the flag store has release semantics and the flag load
    has acquire semantics, all writes before the release are visible
    after the acquire.

    In Python, use threading.Event (which uses a lock internally and thus
    provides proper barriers) as the "flag".  Also implement a version
    using a plain boolean to show it works under the GIL.

    Return: dict {"event_based": list, "flag_based": list, "both_correct": bool}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_dekkers_algorithm():
    flag = [False, False]
    turn = [0]  # mutable container so inner functions can modify
    counter = [0]
    ITERS = 100_000

    def dekker_thread(tid):
        other = 1 - tid
        for _ in range(ITERS):
            # Entry protocol
            flag[tid] = True
            while flag[other]:
                if turn[0] != tid:
                    flag[tid] = False
                    while turn[0] != tid:
                        pass  # busy wait
                    flag[tid] = True

            # Critical section
            counter[0] += 1

            # Exit protocol
            turn[0] = other
            flag[tid] = False

    t0_thread = threading.Thread(target=dekker_thread, args=(0,))
    t1_thread = threading.Thread(target=dekker_thread, args=(1,))

    start = time.perf_counter()
    t0_thread.start()
    t1_thread.start()
    t0_thread.join()
    t1_thread.join()
    elapsed_ms = (time.perf_counter() - start) * 1000

    correct = counter[0] == 2 * ITERS

    result = {"counter": counter[0], "correct": correct}
    print(f"[Solution 1] Dekker's Algorithm:")
    print(f"  Counter: {counter[0]} (expected {2 * ITERS})")
    print(f"  Correct (mutual exclusion held): {correct}")
    print(f"  Time: {elapsed_ms:.1f} ms")
    print(f"  Note: Works in CPython because GIL serializes flag reads/writes.")
    print(f"  On a real CPU without barriers, flag checks could be reordered.")
    return result


def solution_2_happens_before_join():
    shared_data = {}

    def writer():
        shared_data["alpha"] = 100
        shared_data["beta"] = 200
        shared_data["gamma"] = 300
        shared_data["delta"] = 400
        shared_data["done"] = True

    # --- With join (guaranteed visibility) ---
    t = threading.Thread(target=writer)
    t.start()
    t.join()  # happens-before edge

    after_join_visible = (
        shared_data.get("done") is True
        and shared_data.get("alpha") == 100
        and shared_data.get("beta") == 200
        and shared_data.get("gamma") == 300
        and shared_data.get("delta") == 400
    )

    entries_count = len(shared_data)

    # --- Without join (no guarantee) ---
    no_join_data = {}

    def writer2():
        time.sleep(0.01)  # small delay
        for i in range(100):
            no_join_data[f"key-{i}"] = i

    t2 = threading.Thread(target=writer2)
    t2.start()
    # Check immediately -- might see partial results
    immediate_count = len(no_join_data)
    t2.join()  # still join to clean up
    final_count = len(no_join_data)

    result = {"after_join_visible": after_join_visible,
              "entries_count": entries_count}
    print(f"[Solution 2] Happens-before via join():")
    print(f"  After join, all writes visible: {after_join_visible}")
    print(f"  Entries found after join: {entries_count}")
    print(f"  Without join, immediately saw: {immediate_count}/{final_count} entries")
    print(f"  --> join() guarantees all writes by the thread are visible.")
    print(f"  --> Without join, you have a data race (even if GIL makes it")
    print(f"      'work' in practice, the memory model gives no guarantee).")
    return result


def solution_3_acquire_release_handoff():
    # --- Version 1: Event-based (proper synchronization) ---
    event = threading.Event()
    shared_payload_event = []

    def producer_event():
        shared_payload_event.extend([10, 20, 30, 40, 50])
        event.set()  # release semantics (internally uses lock)

    def consumer_event(result_holder):
        event.wait()  # acquire semantics
        result_holder.extend(shared_payload_event)

    event_result = []
    tp = threading.Thread(target=producer_event)
    tc = threading.Thread(target=consumer_event, args=(event_result,))
    tc.start()
    tp.start()
    tp.join()
    tc.join()

    # --- Version 2: Plain boolean flag (works under GIL) ---
    ready = [False]
    shared_payload_flag = []

    def producer_flag():
        shared_payload_flag.extend([10, 20, 30, 40, 50])
        ready[0] = True  # "release store"

    def consumer_flag(result_holder):
        while not ready[0]:  # "acquire load" spin
            pass
        result_holder.extend(shared_payload_flag)

    flag_result = []
    tp2 = threading.Thread(target=producer_flag)
    tc2 = threading.Thread(target=consumer_flag, args=(flag_result,))
    tc2.start()
    tp2.start()
    tp2.join()
    tc2.join()

    expected = [10, 20, 30, 40, 50]
    both_correct = (event_result == expected and flag_result == expected)

    result = {
        "event_based": event_result,
        "flag_based": flag_result,
        "both_correct": both_correct,
    }
    print(f"[Solution 3] Acquire-Release handoff:")
    print(f"  Event-based result: {event_result}  (correct: {event_result == expected})")
    print(f"  Flag-based result:  {flag_result}  (correct: {flag_result == expected})")
    print(f"  Both correct: {both_correct}")
    print(f"  --> Event.set()/wait() provides proper acquire-release semantics.")
    print(f"  --> Plain flag works under CPython's GIL because GIL release")
    print(f"      acts as a memory barrier. Without GIL (free-threaded Python,")
    print(f"      C/C++), the flag approach would need explicit atomics.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 60 Exercises -- Memory Ordering and Barriers")
    print("=" * 60)

    print("\n--- Solution 1: Dekker's Algorithm ---")
    solution_1_dekkers_algorithm()

    print("\n--- Solution 2: Happens-Before via join() ---")
    solution_2_happens_before_join()

    print("\n--- Solution 3: Acquire-Release Handoff ---")
    solution_3_acquire_release_handoff()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
