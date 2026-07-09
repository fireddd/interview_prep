"""
=============================================================================
MODULE 8: Memory Profiling in Python
=============================================================================

GOAL: Master every built-in tool Python provides for measuring, tracking,
      and profiling memory usage — from single-object sizes to full
      allocation tracing. This is your toolbox for diagnosing real
      production memory issues.

TARGET AUDIENCE: Java developers who know jmap/jstat/VisualVM and need the
                 Python equivalents.

=============================================================================
TABLE OF CONTENTS
=============================================================================
1. sys.getsizeof — Measuring a Single Object
2. Recursive sizeof — Walking the Object Graph
3. tracemalloc — Built-in Allocation Tracer (Python 3.4+)
4. resource Module — Process-Level Memory (Unix/macOS)
5. /proc/self/status — Linux RSS/VMS (reference only)
6. Comparing Data Structure Memory Usage
7. Memory Profiling Patterns
8. Memory Profiler Decorator
9. Java vs Python Profiling Tools Comparison

=============================================================================
1. sys.getsizeof — Measuring a Single Object
=============================================================================

sys.getsizeof(obj) returns the memory (in BYTES) consumed by the object
itself — the C struct that CPython uses internally.

CRITICAL CAVEAT:
  It does NOT follow references.  For a list [1, 2, 3]:
    - getsizeof returns the size of the list *container* (pointer array +
      overhead), which is ~88 bytes on 64-bit Python.
    - It does NOT count the three int objects the list points to.

  This is analogous to Java's Instrumentation.getObjectSize() — it gives
  the "shallow size", not the "retained size".

FORMULA (64-bit CPython 3.11+):
  list   : 56 + 8 * len           (56 bytes base + 8 per pointer)
  tuple  : 40 + 8 * len           (40 bytes base + 8 per pointer)
  dict   : ~64 bytes empty, grows with hash table
  set    : ~216 bytes empty, grows with hash table
  int    : 28 bytes (small), grows for big ints
  str    : 49+ bytes (depends on encoding: Latin-1, UCS-2, UCS-4)
  float  : 24 bytes (always — it's a C double)

Java comparison:
  Java Object header = 12-16 bytes (mark word + klass pointer)
  Python object header = 16 bytes (refcount + type pointer)
"""

import sys


def demo_getsizeof():
    print("=" * 70)
    print("1. sys.getsizeof — Shallow Object Sizes")
    print("=" * 70)

    objects = {
        "int(0)": 0,
        "int(1)": 1,
        "int(2**30)": 2**30,
        "int(2**100)": 2**100,
        "float(3.14)": 3.14,
        "True": True,
        "None": None,
        "''": "",
        "'hello'": "hello",
        "'a' * 1000": "a" * 1000,
        "b''": b"",
        "b'hello'": b"hello",
        "[]": [],
        "[1,2,3]": [1, 2, 3],
        "list(range(100))": list(range(100)),
        "()": (),
        "(1,2,3)": (1, 2, 3),
        "{}": {},
        "{1:1, 2:2, 3:3}": {1: 1, 2: 2, 3: 3},
        "set()": set(),
        "{1,2,3}": {1, 2, 3},
    }

    print(f"{'Expression':<25} {'Type':<15} {'getsizeof (bytes)':>20}")
    print("-" * 62)
    for label, obj in objects.items():
        print(f"{label:<25} {type(obj).__name__:<15} {sys.getsizeof(obj):>20}")

    print("\n⚠ CAVEAT DEMO:")
    big_list = [1, 2, 3, 4, 5]
    print(f"  sys.getsizeof([1,2,3,4,5])    = {sys.getsizeof(big_list)} bytes")
    print(f"  sys.getsizeof(1)              = {sys.getsizeof(1)} bytes")
    print(f"  Shallow size misses 5 × {sys.getsizeof(1)} = {5 * sys.getsizeof(1)} bytes of ints!")
    print(f"  True total ≈ {sys.getsizeof(big_list) + 5 * sys.getsizeof(1)} bytes\n")


"""
=============================================================================
2. Recursive sizeof — Walking the Object Graph
=============================================================================

To get the TOTAL (deep/retained) size of an object including everything
it references, you must walk the object graph manually.

This is the Python equivalent of Java's "retained heap size" in MAT
(Memory Analyzer Tool) or the "deep size" in VisualVM.

Algorithm:
  1. Start with the root object.
  2. Add sys.getsizeof(root) to total.
  3. For each referent (gc.get_referents(root)):
     - If not already visited, recurse.
  4. Return total.

We track visited objects by id() to avoid double-counting shared refs.
"""

import gc


def total_size(obj, seen=None):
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
        size += total_size(referent, seen)
    return size


def demo_total_size():
    print("=" * 70)
    print("2. Recursive total_size — Deep Object Measurement")
    print("=" * 70)

    simple_list = [1, 2, 3, 4, 5]
    nested = {"key": [1, 2, 3], "other": {"nested": [4, 5, 6]}}
    large = list(range(1000))

    examples = [
        ("int(42)", 42),
        ("[1,2,3,4,5]", simple_list),
        ("nested dict", nested),
        ("list(range(1000))", large),
    ]

    print(f"\n{'Object':<25} {'Shallow (bytes)':>18} {'Deep (bytes)':>15} {'Ratio':>8}")
    print("-" * 70)
    for label, obj in examples:
        shallow = sys.getsizeof(obj)
        deep = total_size(obj)
        ratio = deep / shallow if shallow else 0
        print(f"{label:<25} {shallow:>18,} {deep:>15,} {ratio:>8.1f}x")
    print()


"""
=============================================================================
3. tracemalloc — Built-in Allocation Tracer (Python 3.4+)
=============================================================================

tracemalloc is Python's built-in memory allocation tracer.  It hooks into
the CPython allocator and records WHERE (file + line) each malloc happened.

Java equivalent: JFR (Java Flight Recorder) memory events, or
                 -XX:NativeMemoryTracking=summary

KEY API:
  tracemalloc.start(nframe=1)
    → Start tracing.  nframe = how many stack frames to capture per alloc.
    → nframe=1 is cheap; nframe=25 gives full stacks but costs more.

  tracemalloc.get_traced_memory() → (current_bytes, peak_bytes)
    → current = bytes currently allocated (and traced)
    → peak    = high-water mark since start() or reset_peak()

  tracemalloc.take_snapshot() → Snapshot object
    → Freezes the current allocation state for analysis.

  snapshot.statistics("lineno") → list of StatisticDiff by file:line
  snapshot.statistics("filename") → aggregated by file
  snapshot.statistics("traceback") → by full traceback (needs nframe > 1)

  snapshot2.compare_to(snapshot1, "lineno") → list of StatisticDiff
    → Shows what CHANGED between two snapshots: size_diff, count_diff
    → This is THE tool for finding memory leaks.

IMPORTANT: tracemalloc adds ~30% memory overhead and ~5% CPU overhead.
           Use it for debugging, not production.
"""

import tracemalloc
import linecache


def demo_tracemalloc_basic():
    print("=" * 70)
    print("3a. tracemalloc — Basic Usage")
    print("=" * 70)

    tracemalloc.start()

    current, peak = tracemalloc.get_traced_memory()
    print(f"\nBefore allocations: current={current:,} B, peak={peak:,} B")

    data = [i ** 2 for i in range(100_000)]

    current, peak = tracemalloc.get_traced_memory()
    print(f"After list comp:    current={current:,} B, peak={peak:,} B")

    snapshot = tracemalloc.take_snapshot()
    stats = snapshot.statistics("lineno")

    print(f"\nTop 5 allocations by line:")
    print(f"{'File:Line':<55} {'Size':>12}")
    print("-" * 69)
    for stat in stats[:5]:
        frame = stat.traceback[0]
        print(f"{frame.filename}:{frame.lineno:<5} {stat.size:>12,} B")

    del data
    tracemalloc.stop()
    print()


def demo_tracemalloc_snapshot_comparison():
    print("=" * 70)
    print("3b. tracemalloc — Snapshot Comparison (Leak Detection)")
    print("=" * 70)

    tracemalloc.start()

    snapshot1 = tracemalloc.take_snapshot()

    leaky_cache = {}
    for i in range(10_000):
        leaky_cache[f"key_{i}"] = f"value_{i}" * 10

    snapshot2 = tracemalloc.take_snapshot()

    diffs = snapshot2.compare_to(snapshot1, "lineno")

    print(f"\nTop 5 memory changes between snapshots:")
    print(f"{'File:Line':<55} {'Size Diff':>12} {'Count Diff':>12}")
    print("-" * 81)
    for diff in diffs[:5]:
        frame = diff.traceback[0]
        print(
            f"{frame.filename}:{frame.lineno:<5}"
            f" {diff.size_diff:>+12,} B"
            f" {diff.count_diff:>+12,}"
        )

    del leaky_cache
    tracemalloc.stop()
    print()


def demo_tracemalloc_by_filename():
    print("=" * 70)
    print("3c. tracemalloc — Aggregation by Filename")
    print("=" * 70)

    tracemalloc.start()

    _ = [x * 2 for x in range(50_000)]
    _ = {str(k): k for k in range(5_000)}

    snapshot = tracemalloc.take_snapshot()
    stats = snapshot.statistics("filename")

    print(f"\nTop 5 allocations by filename:")
    print(f"{'Filename':<55} {'Size':>12}")
    print("-" * 69)
    for stat in stats[:5]:
        print(f"{stat.traceback[0].filename:<55} {stat.size:>12,} B")

    tracemalloc.stop()
    print()


def find_top_allocator():
    print("=" * 70)
    print("3d. Practical: Finding Which Function Allocates Most")
    print("=" * 70)

    tracemalloc.start(10)

    def allocate_strings():
        return ["string_" * 100 for _ in range(10_000)]

    def allocate_dicts():
        return [{"key": i, "val": i * 2} for i in range(5_000)]

    def allocate_small():
        return list(range(1_000))

    snapshot_before = tracemalloc.take_snapshot()

    strings = allocate_strings()
    dicts = allocate_dicts()
    smalls = allocate_small()

    snapshot_after = tracemalloc.take_snapshot()
    diffs = snapshot_after.compare_to(snapshot_before, "lineno")

    print(f"\nTop 10 allocation changes:")
    print(f"{'Location':<60} {'Δ Size':>12}")
    print("-" * 74)
    for diff in diffs[:10]:
        frame = diff.traceback[0]
        filename = frame.filename.split("/")[-1]
        print(f"{filename}:{frame.lineno:<5} {diff.size_diff:>+12,} B")

    del strings, dicts, smalls
    tracemalloc.stop()
    print()


"""
=============================================================================
4. resource Module — Process-Level Memory (Unix/macOS)
=============================================================================

resource.getrusage() returns OS-level stats about the process.

ru_maxrss = peak resident set size (RSS):
  - Linux:  reported in KILOBYTES
  - macOS:  reported in BYTES (not KB!)

This measures the ACTUAL physical memory the OS gave your process,
including Python overhead, C libraries, mmap'd files, etc.

Java equivalent: Runtime.getRuntime().totalMemory() / maxMemory(), or
                 ManagementFactory.getMemoryMXBean()
"""

import platform


def get_peak_rss_mb():
    try:
        import resource as res
        usage = res.getrusage(res.RUSAGE_SELF)
        if platform.system() == "Darwin":
            return usage.ru_maxrss / (1024 * 1024)
        else:
            return usage.ru_maxrss / 1024
    except ImportError:
        return -1


def demo_resource_module():
    print("=" * 70)
    print("4. resource Module — Process-Level Memory")
    print("=" * 70)

    try:
        import resource as res
        usage = res.getrusage(res.RUSAGE_SELF)
        print(f"\n  ru_maxrss (raw)  = {usage.ru_maxrss:,}")
        print(f"  Platform         = {platform.system()}")
        peak_mb = get_peak_rss_mb()
        print(f"  Peak RSS         = {peak_mb:.2f} MB")

        print(f"\n  ru_utime  (user CPU time)   = {usage.ru_utime:.4f} s")
        print(f"  ru_stime  (system CPU time) = {usage.ru_stime:.4f} s")
        print(f"  ru_minflt (minor faults)    = {usage.ru_minflt:,}")
        print(f"  ru_majflt (major faults)    = {usage.ru_majflt:,}")

    except ImportError:
        print("\n  resource module not available (Windows)")
    print()


"""
=============================================================================
5. /proc/self/status — Linux RSS/VMS
=============================================================================

On Linux, /proc/self/status provides detailed process memory info:
  - VmSize: Virtual memory size (total address space)
  - VmRSS:  Resident Set Size (physical memory in use)
  - VmPeak: Peak virtual memory
  - VmHWM:  High Water Mark for RSS

This is the most accurate way to measure real memory on Linux.
Not available on macOS — use resource module instead.
"""

import os


def get_proc_memory():
    try:
        with open(f"/proc/{os.getpid()}/status") as f:
            info = {}
            for line in f:
                if line.startswith(("VmSize:", "VmRSS:", "VmPeak:", "VmHWM:")):
                    parts = line.split()
                    info[parts[0].rstrip(":")] = int(parts[1])
            return info
    except FileNotFoundError:
        return None


def demo_proc_memory():
    print("=" * 70)
    print("5. /proc/self/status — Linux-Only Memory Info")
    print("=" * 70)

    info = get_proc_memory()
    if info:
        print(f"\n  VmSize (virtual)  = {info.get('VmSize', 0):>10,} kB")
        print(f"  VmRSS  (physical) = {info.get('VmRSS', 0):>10,} kB")
        print(f"  VmPeak (peak virt)= {info.get('VmPeak', 0):>10,} kB")
        print(f"  VmHWM  (peak RSS) = {info.get('VmHWM', 0):>10,} kB")
    else:
        print(f"\n  /proc/self/status not available (not Linux).")
        print(f"  PID: {os.getpid()}")
        peak_mb = get_peak_rss_mb()
        if peak_mb >= 0:
            print(f"  Using resource module: Peak RSS = {peak_mb:.2f} MB")
    print()


"""
=============================================================================
6. Comparing Data Structure Memory Usage
=============================================================================

For interviews, you should know the relative memory costs of Python's
built-in containers.  Here we measure empirically.

Key insights:
  - tuple < list (no over-allocation, smaller header)
  - array.array < list for numeric data (stores raw C values, not pointers)
  - set ≈ dict in memory (both use hash tables)
  - dict has been heavily optimized since Python 3.6 (compact dict)
"""

import array
from collections import deque


def measure_structure_memory(n):
    tracemalloc.start()

    structures = {}

    tracemalloc.reset_peak()
    baseline = tracemalloc.get_traced_memory()[0]

    lst = list(range(n))
    structures["list"] = tracemalloc.get_traced_memory()[0] - baseline

    tup = tuple(range(n))
    structures["tuple"] = total_size(tup)

    arr = array.array("l", range(n))
    structures["array.array('l')"] = total_size(arr)

    d = {i: None for i in range(n)}
    structures["dict"] = total_size(d) - total_size(None) * n

    s = set(range(n))
    structures["set"] = total_size(s)

    dq = deque(range(n))
    structures["deque"] = total_size(dq)

    tracemalloc.stop()
    del lst, tup, arr, d, s, dq
    return structures


def demo_structure_comparison():
    print("=" * 70)
    print("6. Data Structure Memory Comparison")
    print("=" * 70)

    sizes = [1_000, 10_000, 100_000]

    print(f"\n{'Structure':<22}", end="")
    for n in sizes:
        print(f" {n:>12,} els", end="")
    print()
    print("-" * 62)

    all_results = {}
    for n in sizes:
        results = measure_structure_memory(n)
        for name, mem in results.items():
            if name not in all_results:
                all_results[name] = {}
            all_results[name][n] = mem

    for name in ["list", "tuple", "array.array('l')", "dict", "set", "deque"]:
        if name in all_results:
            print(f"{name:<22}", end="")
            for n in sizes:
                mem = all_results[name].get(n, 0)
                if mem >= 1_048_576:
                    print(f" {mem / 1_048_576:>10.1f} MB", end="")
                elif mem >= 1024:
                    print(f" {mem / 1024:>10.1f} KB", end="")
                else:
                    print(f" {mem:>10,}  B", end="")
            print()

    print(f"\nKey takeaways:")
    print(f"  • tuple is ~20% smaller than list (no over-allocation)")
    print(f"  • array.array stores raw C longs — ~8x smaller than list for ints")
    print(f"  • dict/set use hash tables — significant per-element overhead")
    print(f"  • deque uses fixed-size blocks — similar to list in total memory\n")


"""
=============================================================================
7. Memory Profiling Patterns
=============================================================================

Pattern 1: Before/After — Take snapshot before and after an operation.
Pattern 2: Peak Tracking — Monitor peak memory during processing.
Pattern 3: Leak Detection — Compare snapshots over multiple iterations.

These patterns map directly to Java profiling workflows:
  Before/After  ↔  JFR event markers
  Peak Tracking ↔  JMX MemoryMXBean
  Leak Detection ↔ Heap dump comparison in MAT
"""


def demo_before_after_pattern():
    print("=" * 70)
    print("7a. Pattern: Before/After Snapshot")
    print("=" * 70)

    tracemalloc.start()
    before = tracemalloc.take_snapshot()

    data = {}
    for i in range(50_000):
        data[f"user_{i}"] = {"name": f"User {i}", "score": i * 1.5}

    after = tracemalloc.take_snapshot()
    diffs = after.compare_to(before, "lineno")

    total_new = sum(d.size_diff for d in diffs if d.size_diff > 0)
    print(f"\n  Total new allocations: {total_new:,} bytes ({total_new / 1024 / 1024:.1f} MB)")
    print(f"  Top 3 allocation sites:")
    for d in diffs[:3]:
        frame = d.traceback[0]
        fname = frame.filename.split("/")[-1]
        print(f"    {fname}:{frame.lineno} → {d.size_diff:+,} B ({d.count_diff:+,} blocks)")

    del data
    tracemalloc.stop()
    print()


def demo_peak_tracking_pattern():
    print("=" * 70)
    print("7b. Pattern: Peak Memory Tracking")
    print("=" * 70)

    tracemalloc.start()
    tracemalloc.reset_peak()

    results = []
    for batch in range(5):
        chunk = list(range(100_000))
        results.extend(chunk[:100])
        del chunk

        current, peak = tracemalloc.get_traced_memory()
        print(f"  Batch {batch}: current={current:>10,} B, peak={peak:>10,} B")

    current, peak = tracemalloc.get_traced_memory()
    print(f"\n  Final:   current={current:>10,} B, peak={peak:>10,} B")
    print(f"  The peak shows maximum memory used during processing,")
    print(f"  even though intermediate data was deleted.\n")

    tracemalloc.stop()


def demo_leak_detection_pattern():
    print("=" * 70)
    print("7c. Pattern: Leak Detection via Repeated Snapshots")
    print("=" * 70)

    tracemalloc.start()

    leaked_data = []

    snapshots = []
    for iteration in range(4):
        leaked_data.extend([f"item_{i}" for i in range(10_000)])
        snapshots.append(tracemalloc.take_snapshot())

    print(f"\n  Comparing consecutive snapshots:")
    for i in range(1, len(snapshots)):
        diffs = snapshots[i].compare_to(snapshots[i - 1], "lineno")
        growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
        print(f"  Snapshot {i} vs {i-1}: growth = {growth:>10,} B")

    print(f"\n  Steady growth across iterations → likely a leak!")
    print(f"  (Each iteration adds ~10K strings that are never freed)\n")

    del leaked_data
    tracemalloc.stop()


"""
=============================================================================
8. Memory Profiler Decorator
=============================================================================

A reusable decorator that wraps any function with tracemalloc measurement.
Reports current, peak, and per-line top allocations.

WHY THIS MATTERS —
The sections above showed the raw tracemalloc calls, but wiring start /
reset_peak / take_snapshot / statistics / stop by hand around every suspect
function is tedious and easy to get wrong — forgetting stop() leaves tracing
overhead running for the rest of the process. When you're hunting a leak across
a dozen functions you want to profile any one of them by dropping a single
@memory_profile line on top: no boilerplate, no tracer state to manage. That is
exactly what packaging the pattern as a decorator buys you.
"""

import functools


def memory_profile(top_n=5):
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


def demo_profiler_decorator():
    print("=" * 70)
    print("8. Memory Profiler Decorator")
    print("=" * 70)

    @memory_profile(top_n=3)
    def process_data():
        words = ["hello" * 100 for _ in range(50_000)]
        lookup = {i: w for i, w in enumerate(words)}
        return len(lookup)

    count = process_data()
    print(f"  Processed {count:,} items\n")


"""
=============================================================================
9. Java vs Python Profiling Tools Comparison
=============================================================================

┌──────────────────────┬──────────────────────┬──────────────────────────┐
│ Task                 │ Java                 │ Python                   │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Object shallow size  │ Instrumentation      │ sys.getsizeof()          │
│                      │ .getObjectSize()     │                          │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Object deep size     │ ObjectGraphMeasurer  │ total_size() recursive   │
│                      │ (Guava)              │ via gc.get_referents()   │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Allocation tracing   │ JFR (Java Flight     │ tracemalloc              │
│                      │ Recorder)            │                          │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Heap dump            │ jmap -dump           │ tracemalloc.take_        │
│                      │                      │ snapshot()               │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Heap analysis        │ MAT (Eclipse Memory  │ snapshot.statistics()    │
│                      │ Analyzer)            │                          │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Live monitoring      │ VisualVM, JConsole   │ tracemalloc.get_traced_  │
│                      │                      │ memory(), resource       │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ GC statistics        │ -verbose:gc          │ gc.get_stats(),          │
│                      │ -XX:+PrintGC         │ gc.get_count()           │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Process RSS          │ jstat, /proc         │ resource.getrusage(),    │
│                      │                      │ /proc/self/status        │
├──────────────────────┼──────────────────────┼──────────────────────────┤
│ Leak detection       │ MAT dominator tree,  │ snapshot.compare_to()    │
│                      │ GC roots analysis    │                          │
└──────────────────────┴──────────────────────┴──────────────────────────┘

Key differences:
  - Java gives you heap dumps (binary, analysed offline with MAT)
  - Python gives you line-level allocation tracking (tracemalloc)
  - Java's JFR is low-overhead, always-on
  - Python's tracemalloc has ~30% overhead, use only for debugging
  - Java has JMX for remote monitoring
  - Python uses os/resource for process-level info
"""


if __name__ == "__main__":
    demo_getsizeof()
    demo_total_size()
    demo_tracemalloc_basic()
    demo_tracemalloc_snapshot_comparison()
    demo_tracemalloc_by_filename()
    find_top_allocator()
    demo_resource_module()
    demo_proc_memory()
    demo_structure_comparison()
    demo_before_after_pattern()
    demo_peak_tracking_pattern()
    demo_leak_detection_pattern()
    demo_profiler_decorator()

    print("=" * 70)
    print("Module 8 Complete — You now have the full Python profiling toolkit!")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: tracemalloc — tracing allocation sources and diffing
#   snapshots to find growth —
#   https://docs.python.org/3/library/tracemalloc.html
# - Python docs: gc.get_objects — enumerating all tracked objects to hunt
#   for what is retained —
#   https://docs.python.org/3/library/gc.html#gc.get_objects
# - Python docs: sys.getsizeof — spot-measuring object sizes while profiling
#   —
#   https://docs.python.org/3/library/sys.html#sys.getsizeof
# =============================================================================
