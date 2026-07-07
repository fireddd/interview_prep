"""
Exercise: Module 8 — Memory Profiling
======================================

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What does sys.getsizeof([1, 2, 3]) measure?
    a) Total memory of the list AND all three integers
    b) Only the list container (pointer array + overhead), NOT the integers
    c) The size of the list in elements
    d) The size of the list on disk

Q2: What is the purpose of tracemalloc.take_snapshot()?
    a) Takes a screenshot of the heap
    b) Freezes the current allocation state for later analysis
    c) Forces garbage collection
    d) Saves memory usage to a file

Q3: What does snapshot2.compare_to(snapshot1, "lineno") return?
    a) True if they are equal
    b) A list of StatisticDiff showing changes per source line
    c) The total memory difference
    d) A list of leaked objects

Q4: On macOS, resource.getrusage(RUSAGE_SELF).ru_maxrss returns:
    a) Bytes
    b) Kilobytes
    c) Megabytes
    d) Pages

Q5: Which data structure uses the LEAST memory per element for storing
    100,000 integers?
    a) list
    b) tuple
    c) array.array('l', ...)
    d) dict with int keys

Q6: What is the overhead of tracemalloc while active?
    a) Zero — it's free
    b) ~30% memory overhead and ~5% CPU
    c) 100% memory overhead
    d) Only CPU overhead, no memory overhead

Q7: What is the Java equivalent of tracemalloc?
    a) System.gc()
    b) jmap
    c) JFR (Java Flight Recorder) + JMX
    d) javap

Answers: Q1=b, Q2=b, Q3=b, Q4=a, Q5=c, Q6=b, Q7=c

=============================================================================
EXERCISES
=============================================================================
"""

import sys
import gc
import tracemalloc
import array
import functools
from collections import deque


# ---------------------------------------------------------------------------
# Exercise 1: Implement a recursive total_size function
# ---------------------------------------------------------------------------
# sys.getsizeof only measures the shallow size of an object.
# Implement a function that recursively measures the TOTAL (deep) size
# by walking the object graph via gc.get_referents().
#
# Requirements:
# - Track visited objects by id() to avoid double-counting
# - For primitive types (str, bytes, int, float, bool, None), return
#   just getsizeof — don't recurse into them
# - Handle nested structures: lists of dicts of lists, etc.

def total_size(obj, seen=None):
    """TODO: Return the total (deep) memory size of obj in bytes."""
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Memory comparison of data structures
# ---------------------------------------------------------------------------
# Write a function that creates N elements in each of these structures
# and returns a dict mapping structure name to its total memory usage:
#   - list of ints
#   - tuple of ints
#   - array.array('l', ...)
#   - set of ints
#   - deque of ints
#
# Use your total_size from Exercise 1 (or the solution version).

def compare_structures(n):
    """TODO: Return dict like {"list": bytes, "tuple": bytes, ...}."""
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Write a memory profiler decorator
# ---------------------------------------------------------------------------
# Create a decorator @profile_memory that:
# 1. Starts tracemalloc before the function runs
# 2. Runs the function
# 3. Gets (current, peak) memory usage
# 4. Takes a snapshot and prints top `top_n` allocations
# 5. Stops tracemalloc
# 6. Returns the function's result
#
# The decorator should accept a `top_n` parameter (default 5).

def profile_memory(top_n=5):
    """TODO: Return a decorator that profiles memory usage."""
    pass


# ---------------------------------------------------------------------------
# Exercise 4: Leak detection with snapshot comparison
# ---------------------------------------------------------------------------
# Write a function that:
# 1. Starts tracemalloc
# 2. Takes an initial snapshot
# 3. Calls a provided `work_fn()` in a loop for `iterations` times
# 4. Takes a snapshot after each iteration
# 5. Compares consecutive snapshots
# 6. Returns a list of (iteration, total_growth_bytes) tuples
# 7. Stops tracemalloc
#
# This is the core pattern for detecting memory leaks.

def detect_leak(work_fn, iterations=5):
    """TODO: Return list of (iteration, growth_bytes) tuples."""
    pass


# ---------------------------------------------------------------------------
# Exercise 5: Process-level memory monitor
# ---------------------------------------------------------------------------
# Write a context manager class `MemoryMonitor` that:
# 1. On __enter__: records current traced memory (via tracemalloc)
# 2. On __exit__: records final traced memory
# 3. Exposes: .current_delta, .peak attributes after exit
#
# Usage:
#   with MemoryMonitor() as mon:
#       data = list(range(1_000_000))
#   print(mon.current_delta, mon.peak)

class MemoryMonitor:
    """TODO: Implement context manager for memory monitoring."""
    pass


"""
=============================================================================
SOLUTIONS
=============================================================================
"""


# ---------------------------------------------------------------------------
# Solution 1: Recursive total_size
# ---------------------------------------------------------------------------

def total_size_solution(obj, seen=None):
    if seen is None:
        seen = set()
    obj_id = id(obj)
    if obj_id in seen:
        return 0
    seen.add(obj_id)

    size = sys.getsizeof(obj)
    if isinstance(obj, (str, bytes, bytearray, int, float, bool, type(None))):
        return size

    for referent in gc.get_referents(obj):
        size += total_size_solution(referent, seen)
    return size


# ---------------------------------------------------------------------------
# Solution 2: Memory comparison
# ---------------------------------------------------------------------------

def compare_structures_solution(n):
    results = {}

    lst = list(range(n))
    results["list"] = total_size_solution(lst)

    tup = tuple(range(n))
    results["tuple"] = total_size_solution(tup)

    arr = array.array("l", range(n))
    results["array.array"] = total_size_solution(arr)

    s = set(range(n))
    results["set"] = total_size_solution(s)

    dq = deque(range(n))
    results["deque"] = total_size_solution(dq)

    return results


# ---------------------------------------------------------------------------
# Solution 3: Memory profiler decorator
# ---------------------------------------------------------------------------

def profile_memory_solution(top_n=5):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            tracemalloc.start()
            tracemalloc.reset_peak()

            result = func(*args, **kwargs)

            current, peak = tracemalloc.get_traced_memory()
            snapshot = tracemalloc.take_snapshot()
            tracemalloc.stop()

            stats = snapshot.statistics("lineno")
            print(f"\n┌─ Memory Profile: {func.__name__}()")
            print(f"│  Current: {current:>12,} B ({current / 1024:.1f} KB)")
            print(f"│  Peak:    {peak:>12,} B ({peak / 1024:.1f} KB)")
            print(f"│  Top {top_n} allocations:")
            for stat in stats[:top_n]:
                frame = stat.traceback[0]
                fname = frame.filename.split("/")[-1]
                print(f"│    {fname}:{frame.lineno:<6} {stat.size:>10,} B")
            print(f"└─ End Profile\n")
            return result
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Solution 4: Leak detection
# ---------------------------------------------------------------------------

def detect_leak_solution(work_fn, iterations=5):
    tracemalloc.start()
    results = []

    prev_snapshot = tracemalloc.take_snapshot()

    for i in range(iterations):
        work_fn()
        curr_snapshot = tracemalloc.take_snapshot()

        diffs = curr_snapshot.compare_to(prev_snapshot, "lineno")
        growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
        results.append((i, growth))
        prev_snapshot = curr_snapshot

    tracemalloc.stop()
    return results


# ---------------------------------------------------------------------------
# Solution 5: MemoryMonitor context manager
# ---------------------------------------------------------------------------

class MemoryMonitorSolution:
    def __init__(self):
        self._start_current = 0
        self._start_peak = 0
        self.current_delta = 0
        self.peak = 0

    def __enter__(self):
        tracemalloc.start()
        tracemalloc.reset_peak()
        self._start_current, self._start_peak = tracemalloc.get_traced_memory()
        return self

    def __exit__(self, *exc_info):
        end_current, end_peak = tracemalloc.get_traced_memory()
        self.current_delta = end_current - self._start_current
        self.peak = end_peak
        tracemalloc.stop()
        return False


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: deep size exceeds shallow, and shared objects dedup ---
    data = {"key": [1, 2, 3], "nested": {"inner": [4, 5, 6]}}
    assert total_size_solution(data) > sys.getsizeof(data)
    shared = ["x" * 50]
    both = [shared, shared]                 # shared counted once
    distinct = [["x" * 50], ["y" * 50]]     # two separate inner structures
    assert total_size_solution(both) < total_size_solution(distinct), \
        "id()-based dedup must not double-count a shared object"

    # --- Exercise 2: all structures measured; set carries more overhead ---
    res = compare_structures_solution(1000)
    assert set(res.keys()) == {"list", "tuple", "array.array", "set", "deque"}
    assert all(v > 0 for v in res.values())
    assert res["set"] > res["list"], "hash-set overhead exceeds a plain list"
    # The real compactness win: array.array's packed buffer is far smaller than
    # a list once its individual PyObject ints are counted.
    raw_arr = array.array("l", range(1000))
    assert sys.getsizeof(raw_arr) < total_size_solution(list(range(1000)))

    # --- Exercise 3: profiling decorator returns the wrapped result ---
    @profile_memory_solution(top_n=2)
    def make():
        return list(range(1000))

    out = make()
    assert out == list(range(1000))
    assert not tracemalloc.is_tracing(), "decorator must stop tracemalloc"

    # --- Exercise 4: leak detector returns one (iter, growth) tuple per pass ---
    box = []

    def work():
        box.extend(range(1000))

    leak = detect_leak_solution(work, iterations=3)
    assert len(leak) == 3
    assert all(isinstance(t, tuple) and len(t) == 2 for t in leak)
    assert [i for i, _ in leak] == [0, 1, 2]

    # --- Exercise 5: MemoryMonitor records positive growth for a big alloc ---
    with MemoryMonitorSolution() as mon:
        big = list(range(100_000))
    assert len(big) == 100_000
    assert mon.current_delta > 0
    assert mon.peak > 0
    assert not tracemalloc.is_tracing(), "monitor must stop tracemalloc on exit"


if __name__ == "__main__":
    print("=" * 70)
    print("Exercise Module 8 — Solutions")
    print("=" * 70)

    # Solution 1 demo
    print("\n--- Solution 1: total_size ---")
    data = {"key": [1, 2, 3], "nested": {"inner": [4, 5, 6]}}
    shallow = sys.getsizeof(data)
    deep = total_size_solution(data)
    print(f"  Nested dict: shallow={shallow} B, deep={deep} B, ratio={deep/shallow:.1f}x")

    # Solution 2 demo
    print("\n--- Solution 2: compare_structures ---")
    for n in [1_000, 10_000]:
        results = compare_structures_solution(n)
        print(f"\n  N = {n:,}:")
        for name, size in sorted(results.items(), key=lambda x: x[1]):
            print(f"    {name:<15} {size:>12,} B ({size/1024:.1f} KB)")

    # Solution 3 demo
    print("\n--- Solution 3: profile_memory decorator ---")

    @profile_memory_solution(top_n=3)
    def build_large_dict():
        return {i: f"value_{i}" * 10 for i in range(50_000)}

    result = build_large_dict()
    print(f"  Built dict with {len(result):,} entries")

    del result
    gc.collect()

    # Solution 4 demo
    print("\n--- Solution 4: detect_leak ---")
    leaked_items = []

    def leaky_work():
        leaked_items.extend([f"item_{i}" for i in range(10_000)])

    growth_data = detect_leak_solution(leaky_work, iterations=5)
    print(f"  Leak detection results:")
    for iteration, growth in growth_data:
        print(f"    Iteration {iteration}: growth = {growth:>10,} B")
    print(f"  Consistent growth → memory leak detected!")
    del leaked_items

    # Solution 5 demo
    print("\n--- Solution 5: MemoryMonitor ---")
    with MemoryMonitorSolution() as mon:
        big_list = list(range(500_000))
    print(f"  Memory delta: {mon.current_delta:,} B")
    print(f"  Peak usage:   {mon.peak:,} B")
    del big_list

    print("\n" + "=" * 70)
    print("All exercises complete!")
    print("=" * 70)

    _verify()
    print("[OK] exercise_day_56.py verification passed")
