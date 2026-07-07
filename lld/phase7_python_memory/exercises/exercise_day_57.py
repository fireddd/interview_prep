"""
Exercise: Module 9 — Memory Leaks
===================================

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What is a "memory leak" in Python?
    a) Memory that was never allocated
    b) Objects that are reachable (refcount > 0) but no longer logically needed
    c) Memory freed by the garbage collector
    d) A bug in the Python interpreter

Q2: Before Python 3.4, what happened to circular references where objects
    had __del__ methods?
    a) They were collected normally
    b) They were placed in gc.garbage and leaked forever
    c) They caused a segfault
    d) They were collected but __del__ was not called

Q3: What is the fix for a module-level cache that grows without limit?
    a) Use global keyword
    b) Use functools.lru_cache with maxsize, or WeakValueDictionary
    c) Call gc.collect() more often
    d) Increase system RAM

Q4: Why does `def process(cache={})` cause a memory leak?
    a) cache is recreated each call
    b) The default dict is shared across ALL calls and grows forever
    c) It uses too much stack space
    d) It causes circular references

Q5: What does gc.get_referrers(obj) return?
    a) Objects that obj points to
    b) Objects that point to obj (hold a reference to it)
    c) The reference count of obj
    d) A list of weak references to obj

Q6: How do exception tracebacks cause memory issues?
    a) Exceptions use too much CPU
    b) The traceback holds references to ALL local variables in every stack frame
    c) Exceptions disable the garbage collector
    d) Exceptions are never collected

Q7: What is the Python equivalent of Java's try-with-resources?
    a) try/except/finally
    b) The `with` statement (context manager protocol)
    c) The `del` statement
    d) gc.collect()

Answers: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b, Q6=b, Q7=b

=============================================================================
EXERCISES
=============================================================================
"""

import sys
import gc
import weakref
import tracemalloc
import time
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Exercise 1: Fix the circular reference leak
# ---------------------------------------------------------------------------
# The classes below create a circular reference (Parent ↔ Child).
# Fix them using weakref so the cycle can be broken when either object
# is deleted.
#
# Requirements:
# - Parent should hold a STRONG reference to its children
# - Child should hold a WEAK reference to its parent
# - child.parent should return the parent object (or None if collected)

class Parent:
    """TODO: Fix — children should be strong refs, parent->child is fine."""
    def __init__(self, name):
        self.name = name
        self.children = []

    def add_child(self, child):
        self.children.append(child)
        child.parent = self  # TODO: this creates a circular reference


class Child:
    """TODO: Fix — parent reference should be weak."""
    def __init__(self, name):
        self.name = name
        self.parent = None  # TODO: should be a weak reference


# ---------------------------------------------------------------------------
# Exercise 2: Implement a bounded LRU cache
# ---------------------------------------------------------------------------
# Create a cache class that:
# 1. Has a configurable maxsize
# 2. Evicts the least-recently-used entry when full
# 3. Tracks hits and misses
# 4. Has a clear() method
#
# Use collections.OrderedDict for O(1) operations.

class BoundedLRUCache:
    """TODO: Implement LRU cache with maxsize and eviction."""
    def __init__(self, maxsize=100):
        pass

    def get(self, key):
        """TODO: Return cached value or None. Update recency on hit."""
        pass

    def put(self, key, value):
        """TODO: Add to cache. Evict LRU if over maxsize."""
        pass

    def clear(self):
        """TODO: Clear all entries."""
        pass

    def stats(self):
        """TODO: Return dict with size, maxsize, hits, misses."""
        pass


# ---------------------------------------------------------------------------
# Exercise 3: Build a leak detector
# ---------------------------------------------------------------------------
# Create a LeakDetector class that:
# 1. start() — begins tracemalloc tracing
# 2. checkpoint(label) — takes a snapshot with a label
# 3. report() — compares first and last snapshot, prints top growing allocs
# 4. stop() — stops tracemalloc
#
# Usage:
#   detector = LeakDetector()
#   detector.start()
#   for i in range(100):
#       do_work()
#       detector.checkpoint(f"iter_{i}")
#   detector.report()
#   detector.stop()

class LeakDetector:
    """TODO: Implement memory leak detector using tracemalloc snapshots."""
    def start(self):
        pass

    def checkpoint(self, label=""):
        pass

    def report(self, top_n=5):
        pass

    def stop(self):
        pass


# ---------------------------------------------------------------------------
# Exercise 4: Fix the observer pattern leak
# ---------------------------------------------------------------------------
# The EventBus below keeps strong references to all handlers.
# When handlers are deleted externally, they remain in the bus.
#
# Fix it using weakref so that dead handlers are automatically cleaned up.
# Hint: For bound methods, use weakref.WeakMethod instead of weakref.ref.
# For regular functions, use weakref.ref.

class EventBus:
    """TODO: Fix to use weak references for handlers."""
    def __init__(self):
        self._handlers = {}

    def subscribe(self, event_type, handler):
        """TODO: Store handler as a weak reference."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def emit(self, event_type, data=None):
        """TODO: Call live handlers, skip dead ones."""
        for handler in self._handlers.get(event_type, []):
            handler(data)

    def handler_count(self, event_type=None):
        """TODO: Count live handlers."""
        if event_type:
            return len(self._handlers.get(event_type, []))
        return sum(len(h) for h in self._handlers.values())


# ---------------------------------------------------------------------------
# Exercise 5: Fix the exception traceback leak
# ---------------------------------------------------------------------------
# The function below stores exceptions in a list for later analysis.
# Problem: each exception holds a traceback that references all locals
# in the call chain, including large_buffer.
#
# Fix it so that error information is stored without keeping traceback refs.

class ErrorCollector:
    """TODO: Fix to avoid storing traceback references."""
    def __init__(self):
        self.errors = []

    def run_and_collect(self, func):
        """TODO: Call func(), if it raises, store error info WITHOUT traceback."""
        try:
            return func()
        except Exception as e:
            self.errors.append(e)  # TODO: this keeps the traceback alive!
            return None


"""
=============================================================================
SOLUTIONS
=============================================================================
"""


# ---------------------------------------------------------------------------
# Solution 1: Fixed circular reference
# ---------------------------------------------------------------------------

class ParentFixed:
    def __init__(self, name):
        self.name = name
        self.children = []

    def add_child(self, child):
        self.children.append(child)
        child.parent = self

    def __repr__(self):
        return f"Parent({self.name})"


class ChildFixed:
    def __init__(self, name):
        self.name = name
        self._parent_ref = None

    @property
    def parent(self):
        if self._parent_ref is not None:
            return self._parent_ref()
        return None

    @parent.setter
    def parent(self, value):
        if value is not None:
            self._parent_ref = weakref.ref(value)
        else:
            self._parent_ref = None

    def __repr__(self):
        return f"Child({self.name})"


# ---------------------------------------------------------------------------
# Solution 2: Bounded LRU Cache
# ---------------------------------------------------------------------------

class BoundedLRUCacheSolution:
    def __init__(self, maxsize=100):
        self._cache = OrderedDict()
        self._maxsize = maxsize
        self._hits = 0
        self._misses = 0

    def get(self, key):
        if key in self._cache:
            self._cache.move_to_end(key)
            self._hits += 1
            return self._cache[key]
        self._misses += 1
        return None

    def put(self, key, value):
        if key in self._cache:
            self._cache.move_to_end(key)
            self._cache[key] = value
        else:
            if len(self._cache) >= self._maxsize:
                self._cache.popitem(last=False)
            self._cache[key] = value

    def clear(self):
        self._cache.clear()
        self._hits = 0
        self._misses = 0

    def stats(self):
        total = self._hits + self._misses
        return {
            "size": len(self._cache),
            "maxsize": self._maxsize,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": f"{self._hits / max(1, total) * 100:.1f}%",
        }


# ---------------------------------------------------------------------------
# Solution 3: Leak Detector
# ---------------------------------------------------------------------------

class LeakDetectorSolution:
    def __init__(self):
        self._snapshots = []
        self._started = False

    def start(self):
        tracemalloc.start()
        self._started = True
        self._snapshots = [("baseline", tracemalloc.take_snapshot())]

    def checkpoint(self, label=""):
        if not self._started:
            return
        snap = tracemalloc.take_snapshot()
        self._snapshots.append((label, snap))

    def report(self, top_n=5):
        if len(self._snapshots) < 2:
            print("  Not enough snapshots for comparison")
            return

        _, first = self._snapshots[0]
        last_label, last = self._snapshots[-1]

        diffs = last.compare_to(first, "lineno")

        print(f"\n  Leak Detector Report:")
        print(f"  Snapshots: {len(self._snapshots)} ({self._snapshots[0][0]} → {last_label})")
        print(f"  {'Location':<50} {'Δ Size':>12} {'Δ Count':>10}")
        print(f"  {'-' * 74}")
        for diff in diffs[:top_n]:
            if diff.size_diff > 0:
                frame = diff.traceback[0]
                fname = frame.filename.split("/")[-1]
                loc = f"{fname}:{frame.lineno}"
                print(f"  {loc:<50} {diff.size_diff:>+12,} B {diff.count_diff:>+10,}")

        total_growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
        print(f"\n  Total growth: {total_growth:,} B")

    def stop(self):
        if self._started:
            tracemalloc.stop()
            self._started = False


# ---------------------------------------------------------------------------
# Solution 4: Fixed EventBus with weakref
# ---------------------------------------------------------------------------

class EventBusSolution:
    def __init__(self):
        self._handlers = {}

    def _make_ref(self, handler):
        try:
            return weakref.WeakMethod(handler)
        except TypeError:
            return weakref.ref(handler)

    def subscribe(self, event_type, handler):
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        ref = self._make_ref(handler)
        self._handlers[event_type].append(ref)

    def emit(self, event_type, data=None):
        live = []
        for ref in self._handlers.get(event_type, []):
            handler = ref()
            if handler is not None:
                handler(data)
                live.append(ref)
        if event_type in self._handlers:
            self._handlers[event_type] = live

    def handler_count(self, event_type=None):
        count = 0
        types = [event_type] if event_type else list(self._handlers.keys())
        for et in types:
            count += sum(1 for r in self._handlers.get(et, []) if r() is not None)
        return count


# ---------------------------------------------------------------------------
# Solution 5: Fixed ErrorCollector
# ---------------------------------------------------------------------------

class ErrorCollectorSolution:
    def __init__(self):
        self.errors = []

    def run_and_collect(self, func):
        try:
            return func()
        except Exception as e:
            error_info = {
                "type": type(e).__name__,
                "message": str(e),
                "args": e.args,
            }
            self.errors.append(error_info)
            return None


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: weak parent ref breaks the parent<->child cycle ---
    p = ParentFixed("P")
    c = ChildFixed("C")
    p.add_child(c)
    assert c.parent is p
    assert c in p.children
    del p
    gc.collect()
    assert c.parent is None, "weak parent ref clears once parent is freed"

    # --- Exercise 2: bounded LRU evicts the least-recently-used key ---
    cache = BoundedLRUCacheSolution(maxsize=2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1          # "a" is now most-recently-used
    cache.put("c", 3)                   # evicts LRU, which is "b"
    assert cache.get("b") is None, "LRU entry must be evicted"
    assert cache.get("a") == 1
    assert cache.get("c") == 3
    st = cache.stats()
    assert st["size"] == 2 and st["maxsize"] == 2
    assert st["hits"] >= 1 and st["misses"] >= 1
    cache.clear()
    assert cache.stats()["size"] == 0

    # --- Exercise 4: EventBus drops dead weak handlers ---
    bus = EventBusSolution()

    class L:
        def __init__(self):
            self.n = 0

        def on(self, data):
            self.n += 1

    listeners = [L() for _ in range(5)]
    for lis in listeners:
        bus.subscribe("e", lis.on)
    assert bus.handler_count("e") == 5
    bus.emit("e", None)
    assert all(obj.n == 1 for obj in listeners)
    del listeners, lis  # drop the leaked loop var holding the last listener
    gc.collect()
    assert bus.handler_count("e") == 0, "dead bound-method handlers auto-removed"

    # --- Exercise 5: ErrorCollector stores plain info, not exception objects ---
    def boom():
        raise ValueError("bad")

    col = ErrorCollectorSolution()
    col.run_and_collect(boom)
    assert len(col.errors) == 1
    assert col.errors[0]["type"] == "ValueError"
    assert col.errors[0]["message"] == "bad"
    assert not isinstance(col.errors[0], BaseException), \
        "must not retain the exception (and its traceback)"


if __name__ == "__main__":
    print("=" * 70)
    print("Exercise Module 9 — Solutions")
    print("=" * 70)

    # Solution 1 demo
    print("\n--- Solution 1: Fixed Circular Reference ---")
    p = ParentFixed("Alice")
    c1 = ChildFixed("Bob")
    c2 = ChildFixed("Carol")
    p.add_child(c1)
    p.add_child(c2)
    print(f"  Parent: {p.name}, Children: {[c.name for c in p.children]}")
    print(f"  c1.parent: {c1.parent}")
    del p
    gc.collect()
    print(f"  After del parent: c1.parent = {c1.parent} (weak ref auto-cleared)")
    del c1, c2

    # Solution 2 demo
    print("\n--- Solution 2: Bounded LRU Cache ---")
    cache = BoundedLRUCacheSolution(maxsize=5)
    for i in range(20):
        cache.put(f"key_{i}", f"value_{i}")
    for i in range(25):
        cache.get(f"key_{i}")
    print(f"  Stats after 20 puts + 25 gets: {cache.stats()}")
    print(f"  Contents: {list(cache._cache.keys())}")

    # Solution 3 demo
    print("\n--- Solution 3: Leak Detector ---")
    detector = LeakDetectorSolution()
    detector.start()
    leaked = []
    for i in range(5):
        leaked.extend([f"item_{j}" for j in range(5_000)])
        detector.checkpoint(f"iter_{i}")
    detector.report(top_n=3)
    detector.stop()
    del leaked

    # Solution 4 demo
    print("\n--- Solution 4: Fixed EventBus ---")
    bus = EventBusSolution()

    class Listener:
        def __init__(self, name):
            self.name = name
        def on_event(self, data):
            pass

    listeners = [Listener(f"L{i}") for i in range(10)]
    for lst_obj in listeners:
        bus.subscribe("click", lst_obj.on_event)
    print(f"  Handlers (10 listeners alive): {bus.handler_count('click')}")
    del listeners
    gc.collect()
    bus.emit("click")
    print(f"  Handlers (listeners deleted):  {bus.handler_count('click')}")

    # Solution 5 demo
    print("\n--- Solution 5: Fixed ErrorCollector ---")

    def buggy_func():
        large_buffer = bytearray(1_000_000)
        raise ValueError(f"Failed with buffer size {len(large_buffer)}")

    collector = ErrorCollectorSolution()
    for _ in range(5):
        collector.run_and_collect(buggy_func)
    print(f"  Collected {len(collector.errors)} errors")
    print(f"  Error types: {[e['type'] for e in collector.errors]}")
    print(f"  No traceback references held — large_buffer is freed!")

    print("\n" + "=" * 70)
    print("All exercises complete!")
    print("=" * 70)

    _verify()
    print("[OK] exercise_day_57.py verification passed")
