"""
Exercise -- Day 41: Profiling and Debugging Concurrent Code
============================================================

QUIZ (5 MCQs)
===============
Q1: Why does cProfile only profile the main thread by default?
    a) Python threads can't be profiled
    b) cProfile instruments the thread it's started on; each thread
       needs its own Profile instance
    c) The GIL prevents profiling multiple threads
    d) cProfile is only for single-threaded programs

Q2: What does threading.settrace(func) do?
    a) Sets a trace function for the main thread only
    b) Installs a trace function for all FUTURE threads (not the main thread)
    c) Replaces sys.settrace for all threads
    d) Logs thread creation events

Q3: What does asyncio debug mode warn about?
    a) Coroutines that run too fast
    b) Callbacks that block the event loop for too long
    c) Too many tasks being created
    d) Memory allocation in coroutines

Q4: What command produces a flame graph with py-spy?
    a) py-spy top --pid <PID>
    b) py-spy dump --pid <PID>
    c) py-spy record -o profile.svg --pid <PID>
    d) py-spy flame --pid <PID>

Q5: How do you track which source line allocated memory with tracemalloc?
    a) tracemalloc.start(), then take_snapshot().statistics('lineno')
    b) tracemalloc.trace() returns a dict
    c) import gc; gc.get_stats()
    d) sys.getsizeof() on each object

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=c, Q5=a
"""

import threading
import cProfile
import pstats
import io
import time
import tracemalloc


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Profile a Worker Thread
# ---------------------------------------------------------------------------
# Write a function that runs `target_fn` inside a cProfile.Profile.
# Return a dict with keys: "ncalls" (total function calls) and
# "top_function" (name of the function with the highest cumtime).

def profile_function(target_fn, *args, **kwargs):
    """Run target_fn under cProfile, return {"ncalls": ..., "top_function": ...}."""
    # YOUR CODE HERE
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Thread Activity Logger with settrace
# ---------------------------------------------------------------------------
# Implement a context manager that installs a trace function via
# threading.settrace. The trace function should record (thread_name,
# function_name) pairs for every "call" event. After exiting the context,
# the log should be accessible via .events attribute.

class ThreadTracer:
    """Context manager that traces function calls in new threads."""
    def __init__(self):
        self.events = []
        # YOUR CODE HERE

    def __enter__(self):
        # YOUR CODE HERE
        pass

    def __exit__(self, *args):
        # YOUR CODE HERE
        pass


# ---------------------------------------------------------------------------
# Exercise 3: Memory Leak Detector
# ---------------------------------------------------------------------------
# Write a function that runs target_fn twice, taking a tracemalloc snapshot
# after each run. Return the top 3 lines where memory GREW between the two
# snapshots, as a list of (filename, lineno, size_diff_bytes) tuples.

def detect_memory_growth(target_fn):
    """Run target_fn twice, return top 3 memory growth sites."""
    # YOUR CODE HERE
    pass


# ---------------------------------------------------------------------------
# Exercise 4: Thread-Aware Logger
# ---------------------------------------------------------------------------
# Create a logger that formats messages with thread name and timestamp.
# Implement log(level, msg) and get_logs() -> list of formatted strings.
# Must be thread-safe.

class ThreadLogger:
    """Thread-safe logger that includes thread names in output."""
    def __init__(self):
        # YOUR CODE HERE
        pass

    def log(self, level, msg):
        # YOUR CODE HERE
        pass

    def get_logs(self):
        # YOUR CODE HERE
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def profile_function_sol(target_fn, *args, **kwargs):
    pr = cProfile.Profile()
    pr.enable()
    target_fn(*args, **kwargs)
    pr.disable()
    stats = pstats.Stats(pr)
    stats.sort_stats("cumulative")
    total_calls = stats.total_calls
    top_func = stats.stats
    top_name = "unknown"
    max_cum = 0
    for (_, _, name), (_, nc, tt, ct, _) in top_func.items():
        if ct > max_cum:
            max_cum = ct
            top_name = name
    return {"ncalls": total_calls, "top_function": top_name}


class ThreadTracerSol:
    def __init__(self):
        self.events = []
        self._lock = threading.Lock()

    def _trace(self, frame, event, arg):
        if event == "call":
            name = frame.f_code.co_name
            thread = threading.current_thread().name
            with self._lock:
                self.events.append((thread, name))
        return self._trace

    def __enter__(self):
        threading.settrace(self._trace)
        return self

    def __exit__(self, *args):
        threading.settrace(None)


def detect_memory_growth_sol(target_fn):
    tracemalloc.start()
    target_fn()
    snap1 = tracemalloc.take_snapshot()
    target_fn()
    snap2 = tracemalloc.take_snapshot()
    diffs = snap2.compare_to(snap1, "lineno")
    result = []
    for stat in diffs[:3]:
        frame = stat.traceback[0]
        result.append((frame.filename, frame.lineno, stat.size_diff))
    tracemalloc.stop()
    return result


class ThreadLoggerSol:
    def __init__(self):
        self._logs = []
        self._lock = threading.Lock()

    def log(self, level, msg):
        entry = (f"{time.strftime('%H:%M:%S')} "
                 f"[{threading.current_thread().name:12s}] "
                 f"{level.upper():5s} {msg}")
        with self._lock:
            self._logs.append(entry)

    def get_logs(self):
        with self._lock:
            return list(self._logs)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("Day 52: Profiling and Debugging Exercises")
    print("=" * 60)

    # -- Exercise 1: Profile a function --
    print("\n--- Exercise 1: Profile a Worker ---")
    def sample_work():
        total = sum(i * i for i in range(100_000))
        time.sleep(0.05)
        return total

    result = profile_function_sol(sample_work)
    print(f"  Total calls: {result['ncalls']}")
    print(f"  Top function: {result['top_function']}")
    print("  PASSED")

    # -- Exercise 2: Thread tracer --
    print("\n--- Exercise 2: Thread Activity Tracer ---")
    def traced_worker():
        def helper():
            time.sleep(0.01)
        helper()

    with ThreadTracerSol() as tracer:
        threads = [threading.Thread(target=traced_worker, name=f"Traced-{i}")
                   for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    print(f"  Captured {len(tracer.events)} events")
    for tname, fname in tracer.events[:6]:
        print(f"    [{tname}] called {fname}")
    if len(tracer.events) > 6:
        print(f"    ... and {len(tracer.events) - 6} more")
    print("  PASSED")

    # -- Exercise 3: Memory growth detector --
    print("\n--- Exercise 3: Memory Leak Detector ---")
    leaked_data = []
    def leaky_function():
        leaked_data.extend([bytearray(1024) for _ in range(100)])

    growth = detect_memory_growth_sol(leaky_function)
    print(f"  Top 3 memory growth sites:")
    for fname, lineno, diff in growth:
        fname_short = fname.split("/")[-1] if "/" in fname else fname
        print(f"    {fname_short}:{lineno}  +{diff:,} bytes")
    print("  PASSED")
    leaked_data.clear()

    # -- Exercise 4: Thread logger --
    print("\n--- Exercise 4: Thread-Aware Logger ---")
    logger = ThreadLoggerSol()

    def logging_worker(wid):
        logger.log("info", f"worker {wid} started")
        time.sleep(0.02)
        logger.log("debug", f"worker {wid} finished")

    threads = [threading.Thread(target=logging_worker, args=(i,),
                                 name=f"Logger-{i}") for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    logs = logger.get_logs()
    print(f"  Captured {len(logs)} log entries:")
    for entry in logs:
        print(f"    {entry}")
    assert len(logs) == 6, f"Expected 6 logs, got {len(logs)}"
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All exercises complete.")
    print("=" * 60)
