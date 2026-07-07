"""
Exercise -- Day 27: GIL Deep Dive
=================================

The Global Interpreter Lock (GIL) is CPython's mutex that protects access
to Python objects, preventing multiple native threads from executing Python
bytecodes simultaneously. Understanding the GIL is essential for writing
performant concurrent Python code.

Key concepts covered:
  - What the GIL protects and why it exists
  - Bytecode atomicity via the dis module
  - sys.getswitchinterval and thread scheduling
  - I/O-bound vs CPU-bound threading behavior
  - Measuring GIL contention with real benchmarks
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ — 5 Multiple Choice Questions
# ============================================================================
#
# Q1: What does the GIL protect in CPython?
#   a) File handles from concurrent writes
#   b) Reference counts and internal interpreter state
#   c) Network sockets from race conditions
#   d) User-defined variables from mutation
#
# Q2: Which scenario benefits from threading despite the GIL?
#   a) Matrix multiplication across threads
#   b) Parallel prime number computation
#   c) Downloading files from multiple URLs concurrently
#   d) Sorting large lists in parallel
#
# Q3: What is the default value of sys.getswitchinterval() in CPython 3.x?
#   a) 0.1 seconds
#   b) 0.005 seconds (5 milliseconds)
#   c) 0.001 seconds (1 millisecond)
#   d) 0.05 seconds (50 milliseconds)
#
# Q4: Which Python bytecode operation is NOT atomic?
#   a) LOAD_FAST
#   b) STORE_FAST
#   c) The compound operation x += 1 (LOAD, ADD, STORE sequence)
#   d) RETURN_VALUE
#
# Q5: When a thread performs a blocking I/O call, what happens to the GIL?
#   a) The GIL is held until I/O completes
#   b) The GIL is released, letting other threads run
#   c) The GIL is destroyed and recreated afterward
#   d) I/O calls bypass the GIL entirely without releasing it
#
# ANSWERS: Q1=b, Q2=c, Q3=b, Q4=c, Q5=b


# ============================================================================
# EXERCISES
# ============================================================================

import dis
import sys
import time
import threading


# ---------------------------------------------------------------------------
# Exercise 1: Use dis to inspect bytecodes
# ---------------------------------------------------------------------------
# Disassemble these two functions and compare their bytecode.
# Explain why increment() is NOT atomic even though it looks like one line.
# Also disassemble safe_append() and explain why list.append is effectively
# atomic in CPython.

def increment():
    global counter
    counter += 1

def safe_append():
    global shared_list
    shared_list.append(1)

def exercise_1():
    """Disassemble increment and safe_append. Print the bytecodes."""
    # TODO: Use dis.dis() to print bytecodes for both functions.
    # TODO: Print a short explanation of atomicity for each.
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Benchmark I/O-bound threads
# ---------------------------------------------------------------------------
# Simulate I/O work with time.sleep(). Run N tasks sequentially, then with
# threads. Show that threads provide a real speedup for I/O-bound work
# because the GIL is released during sleep/IO.

def io_task(task_id, duration=0.1):
    """Simulate an I/O-bound task."""
    time.sleep(duration)

def exercise_2(num_tasks=8, duration=0.1):
    """Compare sequential vs threaded execution of I/O-bound tasks.
    Return a dict with 'sequential' and 'threaded' elapsed times."""
    # TODO: Time sequential execution of num_tasks calls to io_task.
    # TODO: Time threaded execution of the same num_tasks calls.
    # TODO: Print both times and the speedup ratio.
    # TODO: Return {"sequential": ..., "threaded": ..., "speedup": ...}
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Benchmark CPU-bound threads vs sequential
# ---------------------------------------------------------------------------
# Perform heavy CPU work (sum of squares). Show that threading does NOT
# speed up CPU-bound work due to the GIL, and may even slow it down
# because of context-switch overhead.

def cpu_task(n=5_000_000):
    """CPU-bound work: compute sum of squares."""
    total = 0
    for i in range(n):
        total += i * i
    return total

def exercise_3(num_threads=4, n_per_thread=5_000_000):
    """Compare sequential vs threaded CPU-bound work.
    Return a dict with 'sequential' and 'threaded' elapsed times."""
    # TODO: Time sequential: call cpu_task num_threads times.
    # TODO: Time threaded: run cpu_task in num_threads threads.
    # TODO: Print results and note that threaded is NOT faster.
    # TODO: Return {"sequential": ..., "threaded": ..., "ratio": ...}
    pass


# ---------------------------------------------------------------------------
# Exercise 4: Measure GIL contention
# ---------------------------------------------------------------------------
# Run a shared counter increment from multiple threads without locks.
# Show that the final count is wrong due to the non-atomic increment.
# Then measure how sys.setswitchinterval affects contention severity.

def exercise_4(num_threads=4, increments_per_thread=100_000):
    """Demonstrate GIL contention on a shared counter.
    Test with different switch intervals and report lost updates."""
    # TODO: For each interval in [0.005, 0.0001, 0.000001]:
    #   - Set sys.setswitchinterval(interval)
    #   - Reset global counter to 0
    #   - Launch num_threads threads, each calling increment() in a loop
    #   - Compare final counter to expected value
    #   - Record the number of lost updates
    # TODO: Restore the default switch interval afterward.
    # TODO: Print a table of interval vs lost updates.
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Solution for Exercise 1: Bytecode inspection."""
    print("=" * 60)
    print("Bytecodes for increment():")
    print("=" * 60)
    dis.dis(increment)
    print()
    print("increment() compiles to multiple bytecodes:")
    print("  LOAD_GLOBAL counter -> LOAD_CONST 1 -> BINARY_OP ADD")
    print("  -> STORE_GLOBAL counter")
    print("  The GIL can switch between any of these steps,")
    print("  so 'counter += 1' is NOT atomic.\n")

    print("=" * 60)
    print("Bytecodes for safe_append():")
    print("=" * 60)
    dis.dis(safe_append)
    print()
    print("list.append() is a single C-level call (CALL_FUNCTION).")
    print("  CPython does not release the GIL mid-call, so it is")
    print("  effectively atomic for built-in types.\n")


def solution_2(num_tasks=8, duration=0.1):
    """Solution for Exercise 2: I/O-bound benchmark."""
    # Sequential
    start = time.perf_counter()
    for i in range(num_tasks):
        io_task(i, duration)
    sequential = time.perf_counter() - start

    # Threaded
    threads = []
    start = time.perf_counter()
    for i in range(num_tasks):
        t = threading.Thread(target=io_task, args=(i, duration))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    threaded = time.perf_counter() - start

    speedup = sequential / threaded if threaded > 0 else float("inf")
    print(f"I/O-bound benchmark ({num_tasks} tasks, {duration}s each):")
    print(f"  Sequential : {sequential:.4f}s")
    print(f"  Threaded   : {threaded:.4f}s")
    print(f"  Speedup    : {speedup:.2f}x")
    print(f"  Threads help because the GIL is released during I/O.\n")
    return {"sequential": sequential, "threaded": threaded, "speedup": speedup}


def solution_3(num_threads=4, n_per_thread=5_000_000):
    """Solution for Exercise 3: CPU-bound benchmark."""
    # Sequential
    start = time.perf_counter()
    for _ in range(num_threads):
        cpu_task(n_per_thread)
    sequential = time.perf_counter() - start

    # Threaded
    threads = []
    start = time.perf_counter()
    for _ in range(num_threads):
        t = threading.Thread(target=cpu_task, args=(n_per_thread,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    threaded = time.perf_counter() - start

    ratio = threaded / sequential if sequential > 0 else float("inf")
    print(f"CPU-bound benchmark ({num_threads} threads, n={n_per_thread}):")
    print(f"  Sequential : {sequential:.4f}s")
    print(f"  Threaded   : {threaded:.4f}s")
    print(f"  Ratio      : {ratio:.2f}x (>1 means threads are slower)")
    print(f"  GIL prevents true parallelism for CPU-bound work.\n")
    return {"sequential": sequential, "threaded": threaded, "ratio": ratio}


counter = 0
shared_list = []


def solution_4(num_threads=4, increments_per_thread=100_000):
    """Solution for Exercise 4: GIL contention measurement."""
    global counter
    expected = num_threads * increments_per_thread
    original_interval = sys.getswitchinterval()
    intervals = [0.005, 0.0001, 0.000001]
    results = []

    print(f"GIL contention test: {num_threads} threads x "
          f"{increments_per_thread} increments = {expected} expected")
    print(f"{'Interval':<14} {'Final Count':<14} {'Lost Updates':<14}")
    print("-" * 42)

    for interval in intervals:
        sys.setswitchinterval(interval)
        counter = 0

        def worker():
            global counter
            for _ in range(increments_per_thread):
                counter += 1

        threads = []
        for _ in range(num_threads):
            t = threading.Thread(target=worker)
            threads.append(t)
            t.start()
        for t in threads:
            t.join()

        lost = expected - counter
        results.append((interval, counter, lost))
        print(f"{interval:<14.6f} {counter:<14} {lost:<14}")

    sys.setswitchinterval(original_interval)
    print(f"\nRestored switch interval to {original_interval}s")
    print("Smaller intervals cause more context switches and more lost updates.")
    print("This proves counter += 1 is NOT atomic under the GIL.\n")
    return results


# ============================================================================
# MAIN
# ============================================================================

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_gil_impact_threading_vs_multiprocessing():
    """
    Demonstrate the GIL's impact by comparing threading vs multiprocessing
    for CPU-bound work.

    Steps:
      1. Define a CPU-bound function that computes sum(i*i for i in range(N))
         where N = 2_000_000.
      2. Run it 4 times SEQUENTIALLY and measure the total wall-clock time.
      3. Run it in 4 THREADS (threading.Thread) and measure wall-clock time.
         Expect this to be similar to (or slower than) sequential, because
         the GIL prevents true CPU parallelism.
      4. Run it in 4 PROCESSES (multiprocessing.Process) and measure
         wall-clock time. Expect this to be roughly 2-4x faster than
         sequential, because each process has its own GIL.
      5. Print all three times and the speedup ratios.

    Hint: See Day 27, Section 4 (I/O-bound vs CPU-bound) -- threading
    helps for I/O but not for CPU. multiprocessing bypasses the GIL by
    running separate Python interpreters.
    """
    import threading
    import multiprocessing
    import time

    N = 2_000_000

    def cpu_work():
        total = 0
        for i in range(N):
            total += i * i
        return total

    # --- Sequential ---
    # TODO: Time 4 sequential calls to cpu_work()
    # t0 = time.perf_counter()
    # for _ in range(4):
    #     cpu_work()
    # sequential_time = time.perf_counter() - t0

    # --- Threading ---
    # TODO: Time 4 threads each running cpu_work()
    # t0 = time.perf_counter()
    # threads = [threading.Thread(target=cpu_work) for _ in range(4)]
    # for t in threads: t.start()
    # for t in threads: t.join()
    # threaded_time = time.perf_counter() - t0

    # --- Multiprocessing ---
    # TODO: Time 4 processes each running cpu_work()
    # t0 = time.perf_counter()
    # processes = [multiprocessing.Process(target=cpu_work) for _ in range(4)]
    # for p in processes: p.start()
    # for p in processes: p.join()
    # multiproc_time = time.perf_counter() - t0

    # TODO: Uncomment and complete the timing code above, then:
    # print(f"Sequential:       {sequential_time:.3f}s")
    # print(f"Threaded:         {threaded_time:.3f}s  "
    #       f"(ratio: {threaded_time/sequential_time:.2f}x)")
    # print(f"Multiprocessing:  {multiproc_time:.3f}s  "
    #       f"(speedup: {sequential_time/multiproc_time:.2f}x)")
    # print()
    # print("Key insight: threading is ~1x (no speedup) for CPU-bound work")
    # print("because the GIL serializes execution. Multiprocessing gives")
    # print("real parallelism because each process has its own GIL.")

    pass  # Replace with your implementation


# ╔═══════════════════════════════════════════════════════════════════╗
# ║             STOP — CODING-EXERCISE SOLUTIONS BELOW               ║
# ║   Try the coding exercises above before scrolling past here.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Defined at module level so it is picklable by multiprocessing's
# 'spawn' start method (the default on macOS and Windows).
def _cx1_cpu_work(n=2_000_000):
    total = 0
    for i in range(n):
        total += i * i
    return total


def solution_coding_exercise_1_gil_impact_threading_vs_multiprocessing():
    """Reference solution for coding_exercise_1_gil_impact_threading_vs_multiprocessing."""
    import threading
    import multiprocessing
    import time

    N = 2_000_000

    # --- Sequential ---
    t0 = time.perf_counter()
    for _ in range(4):
        _cx1_cpu_work(N)
    sequential_time = time.perf_counter() - t0

    # --- Threading ---
    t0 = time.perf_counter()
    threads = [threading.Thread(target=_cx1_cpu_work, args=(N,)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    threaded_time = time.perf_counter() - t0

    # --- Multiprocessing ---
    t0 = time.perf_counter()
    processes = [multiprocessing.Process(target=_cx1_cpu_work, args=(N,)) for _ in range(4)]
    for p in processes:
        p.start()
    for p in processes:
        p.join()
    multiproc_time = time.perf_counter() - t0

    print(f"Sequential:       {sequential_time:.3f}s")
    print(f"Threaded:         {threaded_time:.3f}s  "
          f"(ratio: {threaded_time/sequential_time:.2f}x)")
    print(f"Multiprocessing:  {multiproc_time:.3f}s  "
          f"(speedup: {sequential_time/multiproc_time:.2f}x)")
    print()
    print("Key insight: threading is ~1x (no speedup) for CPU-bound work")
    print("because the GIL serializes execution. Multiprocessing gives")
    print("real parallelism because each process has its own GIL.")


if __name__ == "__main__":
    print("Day 22: GIL Deep Dive\n")

    print(">>> Solution 1: Bytecode Inspection")
    print("-" * 60)
    solution_1()

    print(">>> Solution 2: I/O-bound Threading Benchmark")
    print("-" * 60)
    solution_2()

    print(">>> Solution 3: CPU-bound Threading Benchmark")
    print("-" * 60)
    solution_3(num_threads=4, n_per_thread=2_000_000)

    print(">>> Solution 4: GIL Contention Measurement")
    print("-" * 60)
    solution_4(num_threads=4, increments_per_thread=50_000)

    print("Current switch interval:", sys.getswitchinterval())

    print("\n" + "=" * 60)
    print("CODING EXERCISES")
    print("=" * 60)
    print("Uncomment to run:")
    print("  coding_exercise_1_gil_impact_threading_vs_multiprocessing()")
    # coding_exercise_1_gil_impact_threading_vs_multiprocessing()
    print("\n--- Coding Exercise 1 Solution ---")
    solution_coding_exercise_1_gil_impact_threading_vs_multiprocessing()

    print("\nAll exercises complete.")
