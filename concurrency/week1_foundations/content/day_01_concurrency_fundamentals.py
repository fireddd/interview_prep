"""
Day 1: Concurrency Fundamentals
================================

Topics Covered:
    1. Concurrency vs Parallelism
    2. Process vs Thread (memory sharing, overhead)
    3. Context Switching (what happens, cost)
    4. Race Condition (definition + simple example)
    5. Critical Section (definition)
    6. Deadlock basics (4 Coffman conditions)
    7. Python's GIL — first look
    8. Shared counter example WITHOUT locks showing race conditions

=============================================================================
1. CONCURRENCY vs PARALLELISM
=============================================================================

Concurrency: Multiple tasks making progress within overlapping time periods.
             Tasks may not run at the same instant — they interleave.

Parallelism: Multiple tasks executing at the exact same instant on
             different CPU cores.

    Concurrency (single core, interleaved):

        Thread A: ──▓▓▓░░░▓▓▓░░░▓▓▓──►
        Thread B: ──░░░▓▓▓░░░▓▓▓░░░──►
                   ──────── time ────────►

    Parallelism (multi-core, simultaneous):

        Core 1 / Thread A: ──▓▓▓▓▓▓▓▓▓──►
        Core 2 / Thread B: ──▓▓▓▓▓▓▓▓▓──►
                            ──── time ────►

    Key insight:
      - Python's Global Interpreter Lock (GIL) prevents true parallelism
        for CPU-bound threads. Python threads ARE concurrent but NOT truly
        parallel for CPU work.
      - For I/O-bound work, Python threads ARE effectively parallel because
        the GIL is released during I/O operations (network, disk, sleep).
      - For true CPU parallelism in Python, use multiprocessing (separate
        processes, each with its own GIL).

    INTERVIEW: "What's the difference between concurrency and parallelism?"
    → Concurrency is about managing multiple tasks that make progress in
    overlapping time periods (interleaving on one core). Parallelism is
    about executing multiple tasks at the exact same instant on different
    cores. A system can be concurrent without being parallel (e.g., Python
    threads under the GIL for CPU work).

=============================================================================
2. PROCESS vs THREAD
=============================================================================

    Process:
      - Independent memory space (heap, stack, code, data).
      - Heavy to create (~MBs of memory, OS-level overhead).
      - Communication via IPC (pipes, sockets, shared memory).
      - A crash in one process does NOT kill another.

    Thread:
      - Shares memory space within the same process (heap, code, data).
      - Each thread has its own stack and program counter.
      - Lightweight to create (~KBs).
      - Communication is simple: shared variables.
      - A crash in one thread can kill the entire process.

    INTERVIEW: "When would you use threads vs processes?" → Use threads
    for I/O-bound work (network calls, disk reads) where shared memory
    makes communication cheap. Use processes for CPU-bound work to bypass
    the GIL and achieve true parallelism, accepting the cost of IPC and
    heavier memory usage.

    ┌────────────────── Process ──────────────────┐
    │  ┌────────┐  ┌────────┐  ┌────────┐        │
    │  │Thread 1│  │Thread 2│  │Thread 3│        │
    │  │ Stack  │  │ Stack  │  │ Stack  │        │
    │  └────┬───┘  └────┬───┘  └────┬───┘        │
    │       │            │            │            │
    │       ▼            ▼            ▼            │
    │  ┌─────────── Shared Heap ──────────────┐   │
    │  │  Global variables, objects, data      │   │
    │  └──────────────────────────────────────┘   │
    └─────────────────────────────────────────────┘

=============================================================================
3. CONTEXT SWITCHING
=============================================================================

    What happens during a context switch:
      1. OS saves the current thread's registers, program counter, stack pointer.
      2. OS loads the next thread's saved state.
      3. Execution resumes from where the next thread left off.

    Cost:
      - Direct cost: saving/restoring registers (~microseconds).
      - Indirect cost: CPU cache invalidation, TLB flushes.
      - Thread context switches are cheaper than process context switches
        because threads share the same address space (no TLB flush needed).

    In Python:
      - The GIL adds another layer: Python forces context switches every
        sys.getswitchinterval() seconds (default 5ms) for CPU-bound threads.

=============================================================================
4. RACE CONDITION
=============================================================================

    A race condition occurs when the program's correctness depends on the
    relative timing/ordering of thread execution.

    Classic example — incrementing a shared counter:

        counter = 0    (shared variable)

        Thread A reads counter   → 0
        Thread B reads counter   → 0
        Thread A writes counter  → 1 (0 + 1)
        Thread B writes counter  → 1 (0 + 1)  ← LOST UPDATE!

    Expected: 2. Actual: 1.

    Even though `counter += 1` looks atomic in Python, it's actually:
        1. LOAD_FAST counter     (read from memory into register)
        2. LOAD_CONST 1
        3. BINARY_ADD            (compute new value)
        4. STORE_FAST counter    (write back to memory)
    The GIL can release between any of these bytecodes.

=============================================================================
5. CRITICAL SECTION
=============================================================================

    A critical section is a region of code that accesses shared resources
    and must not be executed by more than one thread at a time.

    Protecting a critical section:
      - Locks (mutexes)       → only one thread enters at a time
      - Semaphores            → up to N threads enter at a time
      - Condition variables   → threads wait for a condition to be true

=============================================================================
6. DEADLOCK — THE 4 COFFMAN CONDITIONS
=============================================================================

    Deadlock occurs when two or more threads are blocked forever, each
    waiting for a resource held by another.

    ALL four conditions must hold simultaneously for deadlock:

    1. Mutual Exclusion    — a resource is held exclusively by one thread
    2. Hold and Wait       — thread holds resources while waiting for more
    3. No Preemption       — resources can't be forcibly taken from a thread
    4. Circular Wait       — A waits for B, B waits for A (or longer cycle)

    Break ANY one condition to prevent deadlock.
    Most common strategy: impose a global ordering on lock acquisition
    (breaks circular wait).

=============================================================================
7. PYTHON'S GIL — FIRST LOOK
=============================================================================

    The Global Interpreter Lock (GIL) is a mutex that protects access to
    Python objects, preventing multiple native threads from executing
    Python bytecodes at once.

    ┌─────────────────────────────────────────┐
    │            CPython Process              │
    │  ┌──────────┐  ┌──────────┐            │
    │  │ Thread 1 │  │ Thread 2 │   GIL      │
    │  │ (active) │  │ (waiting)│ ◄─────┐    │
    │  └──────────┘  └──────────┘       │    │
    │       ▲                           │    │
    │       └── Only ONE thread holds ──┘    │
    │           the GIL at a time            │
    └─────────────────────────────────────────┘

    What the GIL does NOT do:
      - It does NOT prevent race conditions in your code.
      - It does NOT make your code thread-safe.
      - `counter += 1` is still a race condition because the GIL can
        release between the LOAD and STORE bytecodes.

    What the GIL DOES do:
      - Prevents CPython's internal data structures from corruption.
      - Makes single-threaded code fast (no locking overhead).
      - Releases during I/O operations (allowing I/O parallelism).
"""

import threading
import time
import os
import sys


# =============================================================================
# DEMO 1: Process vs Thread — Same PID
# =============================================================================

def demonstrate_process_vs_thread_info():
    """All threads share the same process ID — they live in one process."""
    def show_thread_info(name):
        print(f"    [{name}] Thread ID: {threading.get_ident()}, "
              f"Process ID: {os.getpid()}, "
              f"Thread Name: {threading.current_thread().name}")

    print("=" * 60)
    print("DEMO: PROCESS vs THREAD INFO")
    print("=" * 60)
    print("  All threads share the same Process ID:\n")

    show_thread_info("Main")

    threads = []
    for i in range(3):
        t = threading.Thread(target=show_thread_info, args=(f"Worker-{i}",),
                             name=f"Worker-{i}")
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    print(f"\n  Active threads: {threading.active_count()}")
    print()


# =============================================================================
# DEMO 2: Context Switch Interleaving
# =============================================================================

def demonstrate_context_switch_interleaving():
    """Watch how output from different threads interleaves."""
    def print_numbers(name, count):
        for i in range(count):
            print(f"    {name}: {i}")
            time.sleep(0.001)

    print("=" * 60)
    print("DEMO: CONTEXT SWITCH INTERLEAVING")
    print("=" * 60)
    print("  Watch how output from different threads interleaves:\n")

    threads = [
        threading.Thread(target=print_numbers, args=("Alpha", 5)),
        threading.Thread(target=print_numbers, args=("Beta", 5)),
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("\n  Threads finished — notice the interleaved ordering above.")
    print()


# =============================================================================
# DEMO 3: Race Condition — Shared Counter
# =============================================================================

def shared_counter_race_condition_demo():
    """Demonstrates race conditions with a shared counter."""
    counter = {"value": 0}  # shared mutable state
    NUM_THREADS = 5
    INCREMENTS = 100_000

    def increment():
        for _ in range(INCREMENTS):
            counter["value"] += 1

    print("=" * 60)
    print("DEMO: RACE CONDITION — SHARED COUNTER (NO LOCK)")
    print("=" * 60)

    threads = [threading.Thread(target=increment) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    expected = NUM_THREADS * INCREMENTS
    actual = counter["value"]
    print(f"\n  Expected: {expected:,}")
    print(f"  Actual:   {actual:,}")
    print(f"  Lost:     {expected - actual:,} updates")
    print(f"  Race condition present: {actual != expected}")
    print()


# =============================================================================
# DEMO 4: GIL Switch Interval
# =============================================================================

def demonstrate_gil_switch_interval():
    """Shows the GIL switch interval setting."""
    print("=" * 60)
    print("DEMO: GIL SWITCH INTERVAL")
    print("=" * 60)
    interval = sys.getswitchinterval()
    print(f"\n  Current GIL switch interval: {interval}s ({interval*1000}ms)")
    print("  This is how often the GIL gives other threads a chance to run")
    print("  for CPU-bound work.\n")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 1: CONCURRENCY FUNDAMENTALS")
    print("=" * 60 + "\n")

    demonstrate_process_vs_thread_info()
    demonstrate_context_switch_interleaving()
    shared_counter_race_condition_demo()
    demonstrate_gil_switch_interval()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Concurrency != Parallelism
       - Concurrency = managing multiple tasks (interleaving)
       - Parallelism = executing multiple tasks simultaneously

    2. Threads share memory -> fast communication but race conditions
       Processes have isolated memory -> safe but expensive IPC

    3. Context switching has cost (register save/restore, cache misses)

    4. Race conditions happen when shared state is accessed without
       synchronization — even in Python with the GIL!

    5. Critical sections must be protected (locks, semaphores, etc.)

    6. Deadlock requires all 4 Coffman conditions — break any one to prevent.

    Tomorrow: Python's threading module in detail.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Raymond Hettinger — keynote 'Thinking about Concurrency' — how to reason
#   about threads, races, and shared state —
#   https://www.youtube.com/watch?v=Bv25Dwe84g0
# - Python docs — Thread objects — creating threads and the model of shared
#   memory that makes races possible —
#   https://docs.python.org/3/library/threading.html#thread-objects
# - David Beazley — 'Understanding the Python GIL' — why one lock still lets
#   race conditions happen — https://www.dabeaz.com/GIL/
# =============================================================================
