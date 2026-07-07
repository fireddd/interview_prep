# NOTE: This exercise covers OS memory model topics (page tables, virtual
# memory, TLB). These are OPTIONAL deep-dive topics useful for HFT interviews
# but NOT required before proceeding to Day 4. Skip if you're just starting
# out and come back after completing Phase 1.

"""
Exercise -- Day 3: OS Memory Model for Concurrency
=====================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_56.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why can two threads in the same process read each other's heap data
    without IPC?
    A) The OS copies data between thread stacks
    B) They share the same page table → same virtual address space
    C) Python automatically synchronizes memory between threads
    D) Threads don't use the heap

Q2: What happens at the OS level during a fork() call?
    A) All physical memory pages are duplicated immediately
    B) A new page table is created pointing to the same physical pages,
       marked read-only, with pages copied only on write
    C) The parent process pauses until the child exits
    D) Shared memory segments are created between parent and child

Q3: Why is a process context switch slower than a thread context switch?
    A) Processes have more registers to save
    B) The TLB must be flushed because the page table changes
    C) The OS must copy all memory to the new process
    D) Threads don't require context switches

Q4: In Python, where does a local variable `x = [1, 2, 3]` inside a
    function actually store the list data?
    A) On the calling thread's stack
    B) In a register
    C) On the heap (shared); the stack holds only the reference/pointer
    D) In the BSS segment

Q5: What is RSS (Resident Set Size)?
    A) The total virtual address space mapped by a process
    B) The amount of physical RAM currently in use by a process
    C) The size of the process's executable file on disk
    D) The amount of swap space used by a process

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Same page table → same virtual→physical mapping → same memory.
Q2 = B  CoW: copy the page table, share physical pages, copy on write.
Q3 = B  TLB flush causes cold-cache misses on subsequent memory accesses.
Q4 = C  Python objects live on the heap; local vars are stack references.
Q5 = B  RSS = physical RAM in use; VSZ = total virtual mapping (larger).
"""

import threading
import sys
import os
import time

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# =============================================================================
# EXERCISE 1: Prove that threads share heap memory
# =============================================================================
def exercise_1_prove_shared_heap():
    """
    TODO:
    Create a dict on the heap in the main thread.  Spawn 4 threads, each
    of which adds a key-value pair to the dict (use a lock for safety).
    After all threads join, verify in the main thread that the dict contains
    all 4 entries.

    Then create a list, give each thread a reference to the SAME list.
    Each thread appends its thread name.  After join, verify all 4 names
    are present.

    Return: (dict_result, list_result)
    This proves that threads see and modify the same heap objects.
    """
    pass


# =============================================================================
# EXERCISE 2: Measure stack size and observe thread stack isolation
# =============================================================================
def exercise_2_stack_isolation():
    """
    TODO:
    - Query the current threading.stack_size().
    - Spawn 3 threads.  In each thread, create a large local variable
      (e.g., a list of 100,000 ints) and record id(the_list).
    - Collect the id values.
    - Verify that all 3 ids are different (each thread allocated its own
      local variable on its own stack/heap area).
    - Report the current stack size setting and the 3 addresses.

    Return: dict {"stack_size": int, "addresses": list_of_3_ints}
    """
    pass


# =============================================================================
# EXERCISE 3: Measure process memory overhead
# =============================================================================
def exercise_3_process_memory_overhead():
    """
    TODO:
    - Read the current process's RSS using resource.getrusage().
    - Spawn 1 child process that sleeps for 1 second.
    - In the child, measure ITS RSS using resource.getrusage() and send
      the value back to the parent via a multiprocessing.Queue.
    - Compare parent RSS vs child RSS.
    - Calculate the memory "overhead" of spawning one child process.

    Return: dict {"parent_rss_mb": float, "child_rss_mb": float,
                  "overhead_mb": float}

    Note: on macOS, ru_maxrss is in bytes; on Linux it's in KB.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_prove_shared_heap():
    shared_dict = {}
    shared_list = []
    lock = threading.Lock()

    def worker(tid):
        with lock:
            shared_dict[f"key-{tid}"] = tid * 10
            shared_list.append(f"thread-{tid}")

    threads = []
    for i in range(4):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    assert len(shared_dict) == 4, f"Expected 4 entries, got {len(shared_dict)}"
    assert len(shared_list) == 4, f"Expected 4 items, got {len(shared_list)}"

    print(f"[Solution 1] Shared dict: {shared_dict}")
    print(f"[Solution 1] Shared list: {shared_list}")
    print(f"  --> Both objects were modified by all 4 threads (heap is shared).")
    return (shared_dict, shared_list)


def solution_2_stack_isolation():
    stack_size = threading.stack_size()
    addresses = {}
    lock = threading.Lock()

    def worker(tid):
        local_data = list(range(100_000))
        addr = id(local_data)
        with lock:
            addresses[tid] = addr

    threads = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    addr_list = list(addresses.values())
    all_different = len(set(addr_list)) == 3

    result = {"stack_size": stack_size, "addresses": addr_list}
    print(f"[Solution 2] Stack size: {stack_size} (0 = OS default)")
    for tid, addr in sorted(addresses.items()):
        print(f"  Thread {tid}: local list at 0x{addr:016x}")
    print(f"  All different: {all_different}")
    print(f"  --> Each thread's local variable is at a different address.")
    return result


# Module-level helpers so multiprocessing works under the "spawn" start method
# (macOS/Windows default): a Process target and anything it calls must be
# importable/picklable, so these cannot be nested inside solution_3.
def _d03_get_rss_mb():
    import resource
    usage = resource.getrusage(resource.RUSAGE_SELF)
    if sys.platform == "darwin":
        return usage.ru_maxrss / (1024 * 1024)  # bytes on macOS
    return usage.ru_maxrss / 1024  # KB on Linux


def _d03_child_func(q):
    time.sleep(0.1)
    q.put(_d03_get_rss_mb())


def solution_3_process_memory_overhead():
    import multiprocessing

    try:
        import resource  # noqa: F401  (probe availability before spawning)
    except ImportError:
        print("[Solution 3] Skipped: resource module not available")
        return {"parent_rss_mb": 0, "child_rss_mb": 0, "overhead_mb": 0}

    parent_rss = _d03_get_rss_mb()

    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_d03_child_func, args=(q,))
    p.start()
    child_rss = q.get(timeout=5)
    p.join()

    overhead = child_rss  # child's own memory footprint

    result = {
        "parent_rss_mb": round(parent_rss, 1),
        "child_rss_mb": round(child_rss, 1),
        "overhead_mb": round(overhead, 1),
    }
    print(f"[Solution 3] Memory overhead:")
    print(f"  Parent RSS: ~{parent_rss:.1f} MB")
    print(f"  Child RSS:  ~{child_rss:.1f} MB")
    print(f"  Each child process uses ~{child_rss:.0f} MB independently.")
    print(f"  Compare with threads: ~0.5 MB per thread (stack only).")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 56 Exercises -- OS Memory Model for Concurrency")
    print("=" * 60)

    print("\n--- Solution 1: Prove Shared Heap ---")
    solution_1_prove_shared_heap()

    print("\n--- Solution 2: Stack Isolation ---")
    solution_2_stack_isolation()

    print("\n--- Solution 3: Process Memory Overhead ---")
    solution_3_process_memory_overhead()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
