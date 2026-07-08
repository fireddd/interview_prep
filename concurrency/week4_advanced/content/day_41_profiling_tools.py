"""
Day 41: Profiling and Debugging Concurrent Code
=================================================

Day 29 covered testing strategies (stress tests, barriers, faulthandler).
This day focuses on PROFILING TOOLS -- the things you reach for when a
concurrent program is slow, deadlocked, or leaking resources, and you
need to figure out WHY.

Tools covered:
    1. cProfile / profile    -- function-level CPU profiling
    2. threading.settrace    -- tracing thread activity (start/stop/switch)
    3. asyncio debug mode    -- catching common async mistakes
    4. tracemalloc           -- tracking memory allocations per-thread
    5. py-spy (external)     -- sampling profiler, no code changes needed
    6. logging with thread names -- simple but effective debugging
    7. Linux system profilers -- perf, ftrace, eBPF/bpftrace (see below)

Linux System-Level Profilers (for HFT / low-latency interviews):
    These tools profile at the KERNEL level, below Python:

    perf stat / perf record:
      Hardware counters: cache misses, branch mispredicts, context switches.
      $ perf stat -e cache-misses,context-switches python3 my_app.py
      $ perf record -g python3 my_app.py  # then perf report or FlameGraph

    ftrace (function tracer):
      Kernel function graph tracing, scheduling events, IRQ latency.
      $ echo function_graph > /sys/kernel/debug/tracing/current_tracer

    eBPF / bpftrace:
      Programmable, near-zero overhead kernel tracing.
      $ bpftrace -e 'tracepoint:sched:sched_switch { printf(...); }'
      Can trace: syscall latency, lock contention, page faults, network
      events -- in production, without restarting the application.

    perf c2c (cache-to-cache / false sharing detector):
      Specifically designed to find cache line bouncing between cores.
      $ perf c2c record -a -- ./my_program
      $ perf c2c report
      Shows:
        - Which cache lines are "hot" (frequently bouncing between cores).
        - Which load/store instructions cause the bouncing.
        - HITM (Hit In Modified): a read that found the line in Modified
          state on another core (= cross-core transfer, expensive).
        - Breakdown by: data address, source line, thread.
      Use it when: you suspect false sharing or lock contention causes
      cache line bouncing.  A high HITM count = bouncing problem.

      INTERVIEW: "How do you detect false sharing?" → Use perf c2c.
      It reports HITM events (loads that hit a Modified line on another
      core).  Group by cache line address to find which 64-byte lines
      are bouncing.  Then pad or restructure data to separate them.

    Full-stack analysis: perf (kernel) + py-spy (Python) gives visibility
    from hardware counters through syscalls to Python function profiles.

=============================================================================
1. cProfile -- FUNCTION-LEVEL CPU PROFILING
=============================================================================

    cProfile instruments every function call and records:
        - Number of calls (ncalls)
        - Total time in the function (tottime)
        - Cumulative time including callees (cumtime)

    Key insight for threaded code: cProfile profiles the CALLING thread
    only. To profile worker threads, run the profiler inside each thread.

=============================================================================
2. threading.settrace -- TRACING THREAD ACTIVITY
=============================================================================

    threading.settrace(func) installs a trace function that is called
    for every NEW thread created after the call. Combined with
    sys.settrace for the main thread, this lets you see exactly which
    lines each thread executes.

    Use cases:
        - Finding which thread touches shared state
        - Understanding thread interleaving order
        - Detecting unexpected thread creation

=============================================================================
3. asyncio DEBUG MODE
=============================================================================

    asyncio.run(main(), debug=True) enables:
        - Warnings when coroutines take too long without awaiting (>100ms)
        - Warnings when a coroutine is never awaited
        - Detailed exception tracebacks for tasks
        - Slow callback detection

    Also set via env var: PYTHONASYNCIODEBUG=1

=============================================================================
4. tracemalloc -- MEMORY ALLOCATION TRACKING
=============================================================================

    tracemalloc tracks where memory was allocated (file, line number).
    Useful for finding memory leaks in long-running threaded programs.

    tracemalloc.start()
    ... run code ...
    snapshot = tracemalloc.take_snapshot()
    top_stats = snapshot.statistics('lineno')

=============================================================================
5. py-spy (EXTERNAL TOOL)
=============================================================================

    py-spy is a sampling profiler that attaches to a RUNNING Python
    process without modifying code. Install with: pip install py-spy

    Usage:
        py-spy top --pid <PID>         # live top-like view
        py-spy record -o profile.svg --pid <PID>   # flame graph
        py-spy dump --pid <PID>        # thread stacks (like jstack)

    py-spy sees ALL threads and shows where each one is spending time.
    The flame graph output is especially useful for spotting threads
    stuck on lock.acquire() or socket.recv().

    NOTE: py-spy is a system tool -- we demonstrate the concept here
    but you should install and try it on a real long-running program.
"""

import cProfile
import pstats
import io
import threading
import sys
import time
import asyncio
import tracemalloc
import logging


# =============================================================================
# DEMO 1: cProfile Inside Worker Threads
# =============================================================================

def demo_cprofile_threaded():
    """Profile individual worker threads to find per-thread bottlenecks."""
    print("=" * 60)
    print("DEMO 1: cProfile Inside Worker Threads")
    print("=" * 60)

    def cpu_work(n):
        """Simulate varying amounts of CPU work."""
        total = 0
        for i in range(n):
            total += i * i
        return total

    def io_work(duration):
        """Simulate I/O wait."""
        time.sleep(duration)

    thread_profiles = {}

    def profiled_worker(worker_id, cpu_n, io_duration):
        """Run work under a per-thread profiler."""
        pr = cProfile.Profile()
        pr.enable()
        cpu_work(cpu_n)
        io_work(io_duration)
        pr.disable()
        thread_profiles[worker_id] = pr

    # Profile each worker one at a time. Python 3.13+ only allows one
    # active cProfile per process, so concurrent profiling raises
    # ValueError. In practice you profile one thread at a time anyway.
    workers = [
        ("heavy-cpu", 500_000, 0.01),
        ("heavy-io", 1_000, 0.3),
        ("balanced", 100_000, 0.1),
    ]
    for wid, cpu_n, io_dur in workers:
        t = threading.Thread(target=profiled_worker, args=(wid, cpu_n, io_dur))
        t.start()
        t.join()

    for wid, pr in sorted(thread_profiles.items()):
        buf = io.StringIO()
        ps = pstats.Stats(pr, stream=buf).sort_stats("cumulative")
        ps.print_stats(5)
        print(f"\n  --- Profile for '{wid}' (top 5 by cumtime) ---")
        for line in buf.getvalue().strip().split("\n"):
            print(f"    {line}")

    print(f"\n  Key insight: 'heavy-cpu' spends time in cpu_work,")
    print(f"  'heavy-io' spends time in sleep. cProfile makes this visible.")
    print()


# =============================================================================
# DEMO 2: threading.settrace -- Watch Thread Activity
# =============================================================================

def demo_settrace():
    """Use threading.settrace to log when threads execute key functions."""
    print("=" * 60)
    print("DEMO 2: threading.settrace -- Tracing Thread Activity")
    print("=" * 60)

    trace_log = []
    trace_lock = threading.Lock()

    def trace_calls(frame, event, arg):
        if event == "call":
            name = frame.f_code.co_name
            if name.startswith("traced_"):
                with trace_lock:
                    trace_log.append(
                        f"{threading.current_thread().name}: call {name}"
                    )
        return trace_calls

    threading.settrace(trace_calls)

    counter = {"value": 0}
    counter_lock = threading.Lock()

    def traced_read():
        return counter["value"]

    def traced_write(val):
        counter["value"] = val

    def worker(name):
        for _ in range(3):
            with counter_lock:
                val = traced_read()
                traced_write(val + 1)

    threads = [threading.Thread(target=worker, args=(f"W-{i}",),
                                 name=f"W-{i}") for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    threading.settrace(None)

    print(f"\n  Trace log ({len(trace_log)} events):")
    for entry in trace_log[:12]:
        print(f"    {entry}")
    if len(trace_log) > 12:
        print(f"    ... and {len(trace_log) - 12} more")
    print(f"\n  This shows exactly which thread called which function and when.")
    print()


# =============================================================================
# DEMO 3: asyncio Debug Mode
# =============================================================================

def demo_asyncio_debug():
    """Show asyncio debug mode catching slow coroutines and blocking calls."""
    print("=" * 60)
    print("DEMO 3: asyncio Debug Mode")
    print("=" * 60)

    async def fast_coro():
        await asyncio.sleep(0.01)
        return "fast done"

    async def slow_blocking_coro():
        """BAD: uses time.sleep instead of asyncio.sleep, blocks the loop."""
        time.sleep(0.15)
        return "slow done"

    async def main():
        results = []

        t1 = asyncio.create_task(fast_coro())
        results.append(await t1)

        # This will trigger a "Executing ... took X seconds" warning in debug mode
        t2 = asyncio.create_task(slow_blocking_coro())
        results.append(await t2)

        return results

    print("\n  Running with debug=True (slow callbacks will be warned):\n")

    old_level = logging.getLogger("asyncio").level
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("    [asyncio] %(message)s"))
    logging.getLogger("asyncio").addHandler(handler)

    results = asyncio.run(main(), debug=True)

    logging.getLogger("asyncio").removeHandler(handler)
    logging.getLogger("asyncio").setLevel(old_level)

    print(f"\n  Results: {results}")
    print(f"\n  The warning above shows asyncio detected a blocking call.")
    print(f"  In debug mode, any callback taking >100ms triggers a warning.")
    print(f"  Fix: replace time.sleep() with await asyncio.sleep().\n")


# =============================================================================
# DEMO 4: tracemalloc -- Finding Memory Allocation Hotspots
# =============================================================================

def demo_tracemalloc():
    """Use tracemalloc to find where threads allocate the most memory."""
    print("=" * 60)
    print("DEMO 4: tracemalloc -- Memory Allocation Tracking")
    print("=" * 60)

    tracemalloc.start()

    results = {}
    lock = threading.Lock()

    def allocate_lists(name, count, size):
        """Allocate many lists of a given size."""
        data = [list(range(size)) for _ in range(count)]
        with lock:
            results[name] = len(data)

    threads = [
        threading.Thread(target=allocate_lists, args=("small", 1000, 10)),
        threading.Thread(target=allocate_lists, args=("large", 100, 1000)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    snapshot = tracemalloc.take_snapshot()
    top = snapshot.statistics("lineno")

    print(f"\n  Top 5 memory allocation sites:")
    for i, stat in enumerate(top[:5], 1):
        print(f"    #{i}: {stat}")

    current, peak = tracemalloc.get_traced_memory()
    print(f"\n  Current memory: {current / 1024:.1f} KB")
    print(f"  Peak memory:    {peak / 1024:.1f} KB")

    tracemalloc.stop()
    print(f"\n  tracemalloc shows which lines allocated the most memory.")
    print(f"  In long-running servers, compare snapshots over time to")
    print(f"  find memory leaks.\n")


# =============================================================================
# DEMO 5: Structured Logging with Thread Names
# =============================================================================

def demo_thread_logging():
    """Show how logging with thread names helps debug concurrent code."""
    print("=" * 60)
    print("DEMO 5: Structured Logging with Thread Names")
    print("=" * 60)

    logger = logging.getLogger("concurrency_debug")
    logger.setLevel(logging.DEBUG)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        "    %(asctime)s [%(threadName)-12s] %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S"
    ))
    logger.addHandler(handler)
    logger.propagate = False

    shared = {"counter": 0}
    lock = threading.Lock()

    def worker(worker_id):
        logger.debug(f"started")
        for i in range(3):
            logger.debug(f"acquiring lock for iteration {i}")
            with lock:
                old = shared["counter"]
                shared["counter"] = old + 1
                logger.info(f"counter {old} -> {old + 1}")
            time.sleep(0.01)
        logger.debug(f"finished")

    print(f"\n  Log output with thread names:\n")
    threads = [threading.Thread(target=worker, args=(i,),
                                 name=f"Worker-{i}") for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    logger.removeHandler(handler)

    print(f"\n  Thread names in log lines let you trace execution order")
    print(f"  across threads. Use %(threadName)s in your formatter.\n")


# =============================================================================
# DEMO 6: py-spy Usage Guide (reference, not runnable)
# =============================================================================

def demo_pyspy_guide():
    """Print a quick-reference for py-spy usage."""
    print("=" * 60)
    print("DEMO 6: py-spy Quick Reference (external tool)")
    print("=" * 60)
    print("""
  Install:
    pip install py-spy

  Commands:
    py-spy top --pid <PID>
        Live top-like view showing which functions each thread is in.
        Great for spotting threads stuck on lock.acquire().

    py-spy record -o profile.svg --pid <PID>
        Record a flame graph SVG. Open in browser to visualize where
        CPU time is spent across all threads.

    py-spy dump --pid <PID>
        One-shot stack dump of all threads (like Java's jstack).
        Use when a process is hung and you need to see where threads
        are stuck.

  Tips:
    - py-spy attaches to a running process -- no code changes needed.
    - On macOS you may need: sudo py-spy ...
    - Use --subprocesses to also profile child processes.
    - Flame graphs are the single best tool for understanding
      thread contention in production.

  Try it yourself:
    1. Run one of the earlier demos with a long sleep at the end
    2. In another terminal: py-spy top --pid $(pgrep -f day_52)
    3. Watch which threads are active and where they spend time
    """)


# ---------------------------------------------------------------------------
# Demo 7: Lock contention analysis
# ---------------------------------------------------------------------------

class InstrumentedLock:
    """A lock wrapper that measures contention: hold time and wait time."""

    def __init__(self, name="lock"):
        self._lock = threading.Lock()
        self.name = name
        self._stats_lock = threading.Lock()
        self.acquire_count = 0
        self.contended_count = 0
        self.total_wait_ns = 0
        self.total_hold_ns = 0
        self._acquire_time = threading.local()

    def acquire(self, blocking=True, timeout=-1):
        t0 = time.perf_counter_ns()
        got_it = self._lock.acquire(blocking=blocking, timeout=timeout)
        t1 = time.perf_counter_ns()
        if got_it:
            wait_ns = t1 - t0
            self._acquire_time.t = t1
            with self._stats_lock:
                self.acquire_count += 1
                self.total_wait_ns += wait_ns
                if wait_ns > 1000:  # > 1 μs → likely contended
                    self.contended_count += 1
        return got_it

    def release(self):
        hold_ns = time.perf_counter_ns() - getattr(self._acquire_time, 't', 0)
        with self._stats_lock:
            self.total_hold_ns += hold_ns
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *args):
        self.release()

    def report(self):
        if self.acquire_count == 0:
            return f"  {self.name}: never acquired"
        avg_wait = self.total_wait_ns / self.acquire_count / 1000
        avg_hold = self.total_hold_ns / self.acquire_count / 1000
        pct = self.contended_count / self.acquire_count * 100
        return (f"  {self.name}: {self.acquire_count:,} acquires, "
                f"{pct:.1f}% contended, "
                f"avg wait {avg_wait:.1f} μs, avg hold {avg_hold:.1f} μs")


def demo_lock_contention():
    """Measure lock contention with an instrumented lock."""

    print("=" * 60)
    print("DEMO 7: Lock Contention Analysis")
    print("=" * 60)

    lock_low = InstrumentedLock("low-contention")
    lock_high = InstrumentedLock("high-contention")
    iterations = 10_000

    def low_contention_worker(lock):
        for _ in range(iterations):
            with lock:
                x = 1 + 1  # very short critical section

    def high_contention_worker(lock):
        for _ in range(iterations):
            with lock:
                time.sleep(0.00001)  # 10 μs hold time

    # Low contention (2 threads, short critical section)
    threads = [threading.Thread(target=low_contention_worker, args=(lock_low,))
               for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # High contention (4 threads, longer critical section)
    threads = [threading.Thread(target=high_contention_worker, args=(lock_high,))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(lock_low.report())
    print(lock_high.report())

    print(f"""
  WHAT TO LOOK FOR:
    - High contention %: threads are fighting for the lock.
    - Long avg wait: threads spend more time waiting than working.
    - Long avg hold: the critical section is too large -- shorten it.

  STRATEGIES TO REDUCE CONTENTION:
    1. Shorten critical sections (less code inside with lock:)
    2. Use finer-grained locks (one per data structure, not global)
    3. Use reader-writer locks (many readers, few writers)
    4. Use lock-free data structures (atomic operations)
    5. Use thread-local storage to avoid sharing altogether
    6. Use the "striped lock" pattern (shard data, one lock per shard)

  PRODUCTION: Wrap hot locks with InstrumentedLock temporarily,
  or use py-spy flame graphs to see where threads block.
""")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("\n" + "#" * 60)
    print("# DAY 41: PROFILING AND DEBUGGING CONCURRENT CODE")
    print("#" * 60 + "\n")

    demo_cprofile_threaded()
    demo_settrace()
    demo_asyncio_debug()
    demo_tracemalloc()
    demo_thread_logging()
    demo_pyspy_guide()
    demo_lock_contention()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. cProfile shows WHERE CPU time goes. Run it inside each worker
       thread to get per-thread profiles, not just main-thread data.

    2. threading.settrace() lets you trace function calls in all new
       threads. Use it to understand thread interleaving during debugging.

    3. asyncio debug mode (debug=True or PYTHONASYNCIODEBUG=1) catches
       blocking calls, unawaited coroutines, and slow callbacks. Always
       enable it during development.

    4. tracemalloc tracks memory allocation by source line. Compare
       snapshots over time to find leaks in long-running servers.

    5. py-spy is the go-to production profiler: no code changes, flame
       graphs, thread-aware. Install it and practice reading flame graphs.

    6. Always include %(threadName)s in your log format. It's the
       simplest debugging tool and works everywhere.

    Debugging concurrent bugs is hard because they're non-deterministic.
    These tools increase your observability so you can SEE what's
    happening instead of guessing.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: cProfile and profile — deterministic function-level CPU
#   profiling
#   https://docs.python.org/3/library/profile.html
# - Python docs: tracemalloc — trace memory allocations and hunt leaks per
#   line
#   https://docs.python.org/3/library/tracemalloc.html
# - Python docs: perf profiling support — flame-graph the CPython interpreter
#   with Linux perf
#   https://docs.python.org/3/howto/perf_profiling.html
# - py-spy — sampling profiler that attaches with no code changes
#   https://github.com/benfred/py-spy
# =============================================================================
