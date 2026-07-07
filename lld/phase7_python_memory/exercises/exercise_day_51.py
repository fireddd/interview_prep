"""
Exercise — Module 3: Generational Garbage Collection
=====================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_module_3.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: Why does Python need a garbage collector in addition to reference counting?
    A) Reference counting is too slow
    B) Reference counting cannot detect circular references
    C) Reference counting doesn't work for large objects
    D) Reference counting is not thread-safe

Q2: How many generations does Python's GC have?
    A) 1 (all objects in one pool)
    B) 2 (young and old)
    C) 3 (Gen 0, Gen 1, Gen 2)
    D) 4 (Eden, Survivor, Old, Permanent)

Q3: What are the default GC thresholds?
    A) (100, 5, 5)
    B) (700, 10, 10)
    C) (1000, 100, 100)
    D) (256, 10, 10)

Q4: Which types of objects does the cycle GC track?
    A) All objects
    B) Only container objects (list, dict, class instances)
    C) Only objects larger than 256 bytes
    D) Only objects in Gen 2

Q5: What does gc.collect() return?
    A) The total number of objects in memory
    B) The number of unreachable objects found and freed
    C) A boolean (True if any objects were collected)
    D) The time taken for collection in milliseconds

Q6: Why did Instagram disable Python's GC?
    A) It was causing crashes
    B) It was touching shared memory pages, causing copy-on-write in
       forked worker processes, wasting memory
    C) The GC was too slow for their traffic
    D) They didn't use any circular references

Q7: What did PEP 442 (Python 3.4) fix?
    A) Added a fourth generation
    B) Made objects with __del__ in cycles safely collectable
    C) Removed reference counting entirely
    D) Added concurrent GC support

ANSWERS: Q1=B, Q2=C, Q3=B, Q4=B, Q5=B, Q6=B, Q7=B
"""

import gc
import sys
import weakref
import time


# =============================================================================
# EXERCISE 1: GC Generation Explorer
# =============================================================================
# Write a function that shows which generation an object is in and tracks
# its promotion through generations.

def exercise_1_generation_explorer():
    """
    TODO: Demonstrate generational promotion:
    1. Create a container object (e.g., a dict)
    2. Show that it starts in Gen 0
    3. Trigger a Gen 0 collection → object moves to Gen 1
    4. Trigger enough collections to promote to Gen 2
    5. Print the object's generation at each step

    Hint: gc.get_objects(generation) (Python 3.8+) returns objects in a
    specific generation. If not available, use gc.get_count() to observe
    changes before/after collection.
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 2: Cycle Creator and Collector
# =============================================================================
# Create various types of circular references and observe GC collecting them.

def exercise_2_cycle_patterns():
    """
    TODO: Create these cycle patterns and verify GC can collect them:

    1. Simple pair: A ↔ B
    2. Triangle: A → B → C → A
    3. Self-reference: A → A (object references itself)
    4. List cycle: list contains itself
    5. Dict cycle: dict value references the dict

    For each pattern:
    - Create the cycle
    - Use weakref to track if objects are alive
    - Delete all strong references
    - Call gc.collect()
    - Verify objects were freed
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 3: GC Performance Benchmark
# =============================================================================
# Measure the performance impact of GC on object-heavy operations.

def exercise_3_gc_benchmark():
    """
    TODO: Benchmark these scenarios and compare times:

    1. Create/delete 100,000 dicts WITH GC enabled
    2. Create/delete 100,000 dicts WITH GC disabled (+ manual collect at end)
    3. Create 10,000 circular pairs WITH GC enabled
    4. Create 10,000 circular pairs WITH GC disabled (+ manual collect)

    Print a comparison table showing elapsed time for each scenario.
    Remember to re-enable GC after each test!
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 4: Custom GC Monitor
# =============================================================================
# Build a GC monitoring system using gc.callbacks.

def exercise_4_gc_monitor():
    """
    TODO: Create a class `GCMonitor` that:
    - Registers itself as a gc.callbacks listener
    - Tracks: number of collections per generation, total objects collected,
      total time spent in GC
    - Has a report() method that prints a formatted summary
    - Has an unregister() method to remove the callback

    Demo it by creating cycles and triggering collections.
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 5: Memory Leak Detector
# =============================================================================
# Write a utility that detects potential memory leaks from circular references.

def exercise_5_leak_detector():
    """
    TODO: Create a function `detect_leaks(func)` that:
    1. Runs gc.collect() to start clean
    2. Records gc.get_count() before
    3. Calls func()
    4. Runs gc.collect() and records objects collected
    5. Returns a report: {"cycles_collected": int, "potential_leak": bool}

    A potential leak exists if gc.collect() finds unreachable objects
    that wouldn't have been freed by reference counting alone.

    Test with:
    - A clean function (no cycles)
    - A function that creates cycles
    - A function that creates cycles with __del__
    """
    pass  # TODO: implement


# =============================================================================
#                           SOLUTIONS
# =============================================================================


def solution_1_generation_explorer():
    gc.collect()

    if sys.version_info >= (3, 8):
        tracker = {"data": list(range(10))}
        tracker_id = id(tracker)

        def find_generation(obj_id):
            for gen in range(3):
                for obj in gc.get_objects(gen):
                    if id(obj) == obj_id:
                        return gen
            return -1

        gen = find_generation(tracker_id)
        print(f"  After creation:      generation = {gen}")

        gc.collect(0)
        gen = find_generation(tracker_id)
        print(f"  After Gen 0 collect: generation = {gen}")

        gc.collect(0)
        gc.collect(1)
        gen = find_generation(tracker_id)
        print(f"  After Gen 1 collect: generation = {gen}")

        del tracker
    else:
        print("  Tracking via gc.get_count() (Python < 3.8):")
        gc.collect()
        before = gc.get_count()
        print(f"  Before: {before}")

        tracker = {"data": list(range(10))}
        after_create = gc.get_count()
        print(f"  After creating dict: {after_create}")
        print(f"  Gen 0 increased by: {after_create[0] - before[0]}")

        gc.collect(0)
        after_gen0 = gc.get_count()
        print(f"  After Gen 0 collect: {after_gen0}")

        gc.collect(1)
        after_gen1 = gc.get_count()
        print(f"  After Gen 1 collect: {after_gen1}")

        del tracker


def solution_2_cycle_patterns():
    gc.collect()
    gc.disable()

    print("  Pattern 1: Simple pair A ↔ B")
    class PairNode:
        def __init__(self, name):
            self.name = name
            self.partner = None
    a = PairNode("A")
    b = PairNode("B")
    a.partner = b
    b.partner = a
    wa, wb = weakref.ref(a), weakref.ref(b)
    del a, b
    gc.enable()
    gc.collect()
    print(f"    Freed: {wa() is None and wb() is None}")
    gc.disable()

    print("\n  Pattern 2: Triangle A → B → C → A")
    class TriNode:
        def __init__(self, name):
            self.name = name
            self.next = None
    a = TriNode("A")
    b = TriNode("B")
    c = TriNode("C")
    a.next = b
    b.next = c
    c.next = a
    wa, wb, wc = weakref.ref(a), weakref.ref(b), weakref.ref(c)
    del a, b, c
    gc.enable()
    gc.collect()
    print(f"    Freed: {wa() is None and wb() is None and wc() is None}")
    gc.disable()

    print("\n  Pattern 3: Self-reference A → A")
    class SelfRef:
        def __init__(self):
            self.me = None
    a = SelfRef()
    a.me = a
    wa = weakref.ref(a)
    del a
    gc.enable()
    gc.collect()
    print(f"    Freed: {wa() is None}")
    gc.disable()

    print("\n  Pattern 4: Container that references itself")
    class Container:
        def __init__(self):
            self.items = []
    c = Container()
    c.items.append(c)
    wc = weakref.ref(c)
    del c
    gc.enable()
    gc.collect()
    print(f"    Freed: {wc() is None}")
    gc.disable()

    print("\n  Pattern 5: Object with dict-like self-cycle")
    class DictNode:
        def __init__(self, name):
            self.name = name
            self.refs = {}
    d1 = DictNode("cyclic")
    d1.refs["self"] = d1
    wd = weakref.ref(d1)
    del d1
    gc.enable()
    gc.collect()
    print(f"    Freed: {wd() is None}")

    gc.enable()


def solution_3_gc_benchmark():
    results = {}

    gc.collect()
    gc.enable()
    start = time.perf_counter()
    for _ in range(100_000):
        d = {"a": 1, "b": 2}
        del d
    elapsed = time.perf_counter() - start
    results["100k dicts, GC ON"] = elapsed

    gc.collect()
    gc.disable()
    start = time.perf_counter()
    for _ in range(100_000):
        d = {"a": 1, "b": 2}
        del d
    elapsed = time.perf_counter() - start
    gc.enable()
    gc.collect()
    results["100k dicts, GC OFF"] = elapsed

    gc.collect()
    gc.enable()
    start = time.perf_counter()
    for _ in range(10_000):
        a = {"name": "a"}
        b = {"name": "b"}
        a["ref"] = b
        b["ref"] = a
        del a, b
    elapsed = time.perf_counter() - start
    results["10k cycles, GC ON"] = elapsed

    gc.collect()
    gc.disable()
    start = time.perf_counter()
    for _ in range(10_000):
        a = {"name": "a"}
        b = {"name": "b"}
        a["ref"] = b
        b["ref"] = a
        del a, b
    elapsed = time.perf_counter() - start
    gc.enable()
    gc.collect()
    results["10k cycles, GC OFF"] = elapsed

    print(f"  {'Scenario':<30s} {'Time (ms)':>12s}")
    print(f"  {'-'*30} {'-'*12}")
    for name, t in results.items():
        print(f"  {name:<30s} {t*1000:>11.2f}")

    gc_on_dicts = results["100k dicts, GC ON"]
    gc_off_dicts = results["100k dicts, GC OFF"]
    if gc_off_dicts > 0:
        overhead = ((gc_on_dicts - gc_off_dicts) / gc_off_dicts) * 100
        print(f"\n  GC overhead for dicts: {overhead:+.1f}%")


class SolutionGCMonitor:
    def __init__(self):
        self.collections = {0: 0, 1: 0, 2: 0}
        self.total_collected = 0
        self.total_uncollectable = 0
        self.total_time_ms = 0.0
        self._start_time = None
        gc.callbacks.append(self._callback)

    def _callback(self, phase, info):
        gen = info.get("generation", -1)
        if phase == "start":
            self._start_time = time.perf_counter()
        elif phase == "stop":
            if self._start_time is not None:
                elapsed = (time.perf_counter() - self._start_time) * 1000
                self.total_time_ms += elapsed
                self._start_time = None
            if gen in self.collections:
                self.collections[gen] += 1
            self.total_collected += info.get("collected", 0)
            self.total_uncollectable += info.get("uncollectable", 0)

    def report(self):
        print(f"  ┌─────────────────────────────────────────┐")
        print(f"  │         GC Monitor Report                │")
        print(f"  ├─────────────────────────────────────────┤")
        print(f"  │  Gen 0 collections: {self.collections[0]:>18d} │")
        print(f"  │  Gen 1 collections: {self.collections[1]:>18d} │")
        print(f"  │  Gen 2 collections: {self.collections[2]:>18d} │")
        print(f"  │  Total collected:   {self.total_collected:>18d} │")
        print(f"  │  Uncollectable:     {self.total_uncollectable:>18d} │")
        print(f"  │  Total GC time:     {self.total_time_ms:>15.2f} ms │")
        print(f"  └─────────────────────────────────────────┘")

    def unregister(self):
        if self._callback in gc.callbacks:
            gc.callbacks.remove(self._callback)


def solution_4_gc_monitor():
    gc.collect()

    monitor = SolutionGCMonitor()

    for _ in range(100):
        a = {"name": "a"}
        b = {"name": "b"}
        a["ref"] = b
        b["ref"] = a
        del a, b

    gc.collect()

    monitor.report()
    monitor.unregister()


def solution_5_leak_detector(func):
    gc.collect()
    gc.collect()
    gc.collect()

    before_count = gc.get_count()

    func()

    after_count = gc.get_count()
    collected = gc.collect()

    return {
        "cycles_collected": collected,
        "potential_leak": collected > 0,
        "gen0_before": before_count[0],
        "gen0_after": after_count[0],
    }


def solution_5_demo():
    def clean_function():
        data = [1, 2, 3, 4, 5]
        total = sum(data)
        return total

    def cyclic_function():
        a = {"name": "a"}
        b = {"name": "b"}
        a["ref"] = b
        b["ref"] = a

    def cyclic_with_del():
        class FinalizerNode:
            def __init__(self, name):
                self.name = name
                self.ref = None
            def __del__(self):
                pass

        a = FinalizerNode("A")
        b = FinalizerNode("B")
        a.ref = b
        b.ref = a

    print("  Test 1: Clean function (no cycles)")
    result = solution_5_leak_detector(clean_function)
    print(f"    cycles_collected = {result['cycles_collected']}")
    print(f"    potential_leak   = {result['potential_leak']}")

    print("\n  Test 2: Function creating circular references")
    result = solution_5_leak_detector(cyclic_function)
    print(f"    cycles_collected = {result['cycles_collected']}")
    print(f"    potential_leak   = {result['potential_leak']}")

    print("\n  Test 3: Circular references with __del__")
    result = solution_5_leak_detector(cyclic_with_del)
    print(f"    cycles_collected = {result['cycles_collected']}")
    print(f"    potential_leak   = {result['potential_leak']}")
    print(f"    (PEP 442 makes these collectable in Python 3.4+)")


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Cycle GC frees an unreachable cycle that refcounting cannot ---
    gc.collect()

    class Cyc:
        pass

    a, b = Cyc(), Cyc()
    a.ref = b
    b.ref = a
    wa, wb = weakref.ref(a), weakref.ref(b)
    del a, b  # refcount stays > 0 due to the cycle; only cycle GC can free it
    gc.collect()
    assert wa() is None and wb() is None, "gc.collect must break the cycle"

    # --- Exercise 5: leak detector distinguishes cyclic garbage ---
    def cyclic():
        x, y = {}, {}
        x["r"] = y
        y["r"] = x  # unreachable cycle after return

    report = solution_5_leak_detector(cyclic)
    assert report["cycles_collected"] > 0, "cyclic garbage must be collected"
    assert report["potential_leak"] is True

    # --- Exercise 4: GC monitor observes at least one collection ---
    monitor = SolutionGCMonitor()
    try:
        for _ in range(50):
            p, q = {}, {}
            p["r"] = q
            q["r"] = p
            del p, q
        gc.collect()
        assert sum(monitor.collections.values()) >= 1
        assert monitor.total_uncollectable == 0
    finally:
        monitor.unregister()


if __name__ == "__main__":
    print("=" * 70)
    print("EXERCISE MODULE 3: Generational Garbage Collection — Solutions")
    print("=" * 70)

    print(f"\n{'='*70}")
    print("SOLUTION 1: GC Generation Explorer")
    print(f"{'='*70}")
    solution_1_generation_explorer()

    print(f"\n{'='*70}")
    print("SOLUTION 2: Cycle Creator and Collector")
    print(f"{'='*70}")
    solution_2_cycle_patterns()

    print(f"\n{'='*70}")
    print("SOLUTION 3: GC Performance Benchmark")
    print(f"{'='*70}")
    solution_3_gc_benchmark()

    print(f"\n{'='*70}")
    print("SOLUTION 4: Custom GC Monitor")
    print(f"{'='*70}")
    solution_4_gc_monitor()

    print(f"\n{'='*70}")
    print("SOLUTION 5: Memory Leak Detector")
    print(f"{'='*70}")
    solution_5_demo()

    print(f"\n{'='*70}")
    print("ALL EXERCISES COMPLETE")
    print(f"{'='*70}")

    _verify()
    print("[OK] exercise_day_51.py verification passed")
