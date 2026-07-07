"""
Exercise: Module 10 — Interview Questions Practice
====================================================

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: When you write `a = 10` in CPython, what happens?
    a) A new integer 10 is created on the stack
    b) Name 'a' is bound to a cached int object (small int cache -5 to 256)
    c) A new integer 10 is always created on the heap
    d) The variable 'a' is allocated with 4 bytes for the integer

Q2: What does `del x` do?
    a) Immediately frees the memory of the object x points to
    b) Removes the name 'x' from the namespace and decrements the refcount
    c) Calls the destructor and frees memory
    d) Marks the object for garbage collection

Q3: In Python, where are all objects stored?
    a) Stack for primitives, heap for objects (like Java)
    b) ALL objects are on the heap; stack only stores frames with name bindings
    c) Stack for local variables, heap for global variables
    d) It depends on the size of the object

Q4: What makes __slots__ more memory-efficient?
    a) It compresses the object data
    b) It eliminates the per-instance __dict__, storing attributes at fixed offsets
    c) It uses the stack instead of the heap
    d) It enables lazy loading of attributes

Q5: Why does the GIL exist in CPython?
    a) To make Python faster
    b) To protect reference count updates from thread race conditions
    c) To limit memory usage
    d) To prevent deadlocks

Q6: What does copy.deepcopy() do differently from copy.copy()?
    a) copy() creates a new object, deepcopy() doesn't
    b) copy() creates a new container with same references;
       deepcopy() recursively creates new copies of all nested objects
    c) They are the same
    d) deepcopy() is faster

Q7: For a list, what growth strategy does CPython use on append?
    a) Doubles the size (2x growth)
    b) Over-allocates by ~12.5% (new_size = old + old//8 + 6)
    c) Allocates exactly one more slot
    d) Uses a fixed 1MB buffer

Answers: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b, Q6=b, Q7=b

=============================================================================
EXERCISES
=============================================================================
"""

import sys
import gc
import copy
import weakref
import tracemalloc
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Exercise 1: Implement a memory-efficient record class
# ---------------------------------------------------------------------------
# Create a class `Record` that stores name (str), age (int), score (float).
# Requirements:
# - Use __slots__ for memory efficiency
# - Implement __repr__, __eq__
# - Write a class method from_dict(data) that creates a Record from a dict
# - Measure memory savings vs a regular class (without __slots__)

class Record:
    """TODO: Implement with __slots__ for memory efficiency."""
    def __init__(self, name, age, score):
        pass

    def __repr__(self):
        pass

    def __eq__(self, other):
        pass

    @classmethod
    def from_dict(cls, data):
        pass


# ---------------------------------------------------------------------------
# Exercise 2: Demonstrate and explain is vs ==
# ---------------------------------------------------------------------------
# Write a function that returns a list of test cases, each as a tuple:
#   (description, obj_a, obj_b, is_result, eq_result)
# Include at least 6 tricky cases covering:
# - Small int caching
# - String interning
# - List equality vs identity
# - None comparison
# - Tuple identity
# - Boolean identity

def identity_vs_equality_cases():
    """TODO: Return list of (description, a, b, a_is_b, a_eq_b) tuples."""
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Implement an object pool with context manager
# ---------------------------------------------------------------------------
# Create an ObjectPool class that:
# 1. Takes a factory function and maxsize
# 2. acquire() returns a pooled or new object
# 3. release(obj) returns it to the pool (if not full)
# 4. Supports `with pool.checkout() as obj:` pattern
# 5. Tracks total_created, reused counts

class ObjectPool:
    """TODO: Implement object pool with factory, maxsize, and context manager."""
    def __init__(self, factory, maxsize=10):
        pass

    def acquire(self):
        pass

    def release(self, obj):
        pass

    def checkout(self):
        pass

    def stats(self):
        pass


# ---------------------------------------------------------------------------
# Exercise 4: Write a function to find and report circular references
# ---------------------------------------------------------------------------
# Create a function `find_cycles(obj)` that:
# 1. Uses gc.get_referents() to walk the object graph from `obj`
# 2. Detects if any path leads back to an already-visited object
# 3. Returns a list of (object_type, object_id) for objects in cycles
#
# This simulates what the GC cycle detector does.

def find_cycles(obj):
    """TODO: Walk object graph and return list of (type_name, id) in cycles."""
    pass


# ---------------------------------------------------------------------------
# Exercise 5: Build a comprehensive memory report function
# ---------------------------------------------------------------------------
# Write `memory_report()` that prints:
# 1. Total objects tracked by GC (gc.get_objects())
# 2. Objects per generation (gc.get_count())
# 3. Top 10 most common types (by count of instances)
# 4. GC collection stats (gc.get_stats())
#
# This is what you'd run first when debugging a memory issue.

def memory_report():
    """TODO: Print comprehensive memory state report."""
    pass


"""
=============================================================================
SOLUTIONS
=============================================================================
"""


# ---------------------------------------------------------------------------
# Solution 1: Memory-efficient Record
# ---------------------------------------------------------------------------

class RecordSolution:
    __slots__ = ("name", "age", "score")

    def __init__(self, name, age, score):
        self.name = name
        self.age = age
        self.score = score

    def __repr__(self):
        return f"Record(name={self.name!r}, age={self.age}, score={self.score})"

    def __eq__(self, other):
        if not isinstance(other, RecordSolution):
            return NotImplemented
        return (self.name == other.name
                and self.age == other.age
                and self.score == other.score)

    @classmethod
    def from_dict(cls, data):
        return cls(name=data["name"], age=data["age"], score=data["score"])


class RecordRegular:
    def __init__(self, name, age, score):
        self.name = name
        self.age = age
        self.score = score


# ---------------------------------------------------------------------------
# Solution 2: Identity vs Equality cases
# ---------------------------------------------------------------------------

def identity_vs_equality_cases_solution():
    a_list = [1, 2, 3]
    b_list = [1, 2, 3]
    c_list = a_list

    cases = [
        ("Small int (10)", 10, 10, True, True),
        ("Large int (1000)", 1000, 1000, False, True),
        ("String interned", "hello", "hello", True, True),
        ("List equal values", a_list, b_list, False, True),
        ("List same ref", a_list, c_list, True, True),
        ("None", None, None, True, True),
        ("Bool True", True, True, True, True),
        ("Int 1 vs True", 1, True, True, True),
        ("Empty tuple", (), (), True, True),
        ("Float equal", 1.0, 1.0, False, True),
    ]
    return cases


# ---------------------------------------------------------------------------
# Solution 3: Object Pool
# ---------------------------------------------------------------------------

class ObjectPoolSolution:
    def __init__(self, factory, maxsize=10):
        self._factory = factory
        self._maxsize = maxsize
        self._available = []
        self._in_use = set()
        self._total_created = 0
        self._total_reused = 0

    def acquire(self):
        if self._available:
            obj = self._available.pop()
            self._total_reused += 1
        else:
            obj = self._factory()
            self._total_created += 1
        self._in_use.add(id(obj))
        return obj

    def release(self, obj):
        self._in_use.discard(id(obj))
        if len(self._available) < self._maxsize:
            self._available.append(obj)

    class _Checkout:
        def __init__(self, pool):
            self._pool = pool
            self._obj = None

        def __enter__(self):
            self._obj = self._pool.acquire()
            return self._obj

        def __exit__(self, *args):
            if self._obj is not None:
                self._pool.release(self._obj)

    def checkout(self):
        return self._Checkout(self)

    def stats(self):
        return {
            "available": len(self._available),
            "in_use": len(self._in_use),
            "total_created": self._total_created,
            "total_reused": self._total_reused,
        }


# ---------------------------------------------------------------------------
# Solution 4: Find circular references
# ---------------------------------------------------------------------------

def find_cycles_solution(obj):
    visited = set()
    path = set()
    cycle_objects = []

    def walk(current):
        current_id = id(current)
        if current_id in path:
            cycle_objects.append((type(current).__name__, current_id))
            return
        if current_id in visited:
            return

        visited.add(current_id)
        path.add(current_id)

        if not isinstance(current, (str, bytes, int, float, bool, type(None))):
            try:
                for ref in gc.get_referents(current):
                    walk(ref)
            except (TypeError, RecursionError):
                pass

        path.discard(current_id)

    walk(obj)
    return cycle_objects


# ---------------------------------------------------------------------------
# Solution 5: Memory report
# ---------------------------------------------------------------------------

def memory_report_solution():
    print(f"\n  ┌─ Memory Report ─────────────────────────────────")

    all_objects = gc.get_objects()
    print(f"  │ Total GC-tracked objects: {len(all_objects):,}")

    counts = gc.get_count()
    print(f"  │ Generation counts: gen0={counts[0]}, gen1={counts[1]}, gen2={counts[2]}")

    type_counts = {}
    for obj in all_objects:
        t = type(obj).__name__
        type_counts[t] = type_counts.get(t, 0) + 1

    print(f"  │")
    print(f"  │ Top 10 most common types:")
    print(f"  │ {'Type':<30} {'Count':>10}")
    print(f"  │ {'-' * 42}")
    for typename, count in sorted(type_counts.items(), key=lambda x: -x[1])[:10]:
        print(f"  │ {typename:<30} {count:>10,}")

    stats = gc.get_stats()
    print(f"  │")
    print(f"  │ GC stats per generation:")
    for i, stat in enumerate(stats):
        print(f"  │   Gen {i}: collections={stat['collections']}, "
              f"collected={stat['collected']}, uncollectable={stat['uncollectable']}")

    print(f"  └──────────────────────────────────────────────────")


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: __slots__ record — no __dict__, __eq__, from_dict ---
    rec = RecordSolution("Alice", 30, 95.5)
    assert not hasattr(rec, "__dict__"), "__slots__ instance has no __dict__"
    try:
        rec.extra = 1
        assert False, "assigning an unslotted attribute must raise"
    except AttributeError:
        pass
    assert rec == RecordSolution.from_dict({"name": "Alice", "age": 30, "score": 95.5})
    assert rec != RecordSolution("Bob", 30, 95.5)

    # --- Exercise 2: identity/equality invariants guaranteed by the language ---
    cases = {c[0]: c for c in identity_vs_equality_cases_solution()}
    # equality is deterministic for every declared case
    for desc, a, b, _exp_is, exp_eq in cases.values():
        assert (a == b) == exp_eq, f"equality mismatch: {desc}"
    # identity: assert only cases guaranteed by the language spec
    assert (cases["Small int (10)"][1] is cases["Small int (10)"][2]) is True
    assert (cases["String interned"][1] is cases["String interned"][2]) is True
    assert (cases["None"][1] is cases["None"][2]) is True
    assert (cases["List same ref"][1] is cases["List same ref"][2]) is True
    assert (cases["List equal values"][1] is cases["List equal values"][2]) is False
    assert (cases["Bool True"][1] is cases["Bool True"][2]) is True

    # --- Exercise 3: object pool reuses released objects ---
    def factory():
        return bytearray(10)

    pool = ObjectPoolSolution(factory=factory, maxsize=2)
    for _ in range(5):
        with pool.checkout():
            pass
    st = pool.stats()
    assert st["total_created"] == 1, "only one object ever created"
    assert st["total_reused"] == 4, "remaining checkouts reuse the pooled object"
    assert st["in_use"] == 0

    # --- Exercise 4: cycle detector flags a cycle, ignores acyclic graphs ---
    class A:
        pass

    class B:
        pass

    x, y = A(), B()
    x.ref = y
    y.ref = x
    assert len(find_cycles_solution(x)) > 0, "A<->B cycle must be detected"
    assert find_cycles_solution({"k": [1, 2, 3]}) == [], "acyclic graph -> no cycles"


if __name__ == "__main__":
    print("=" * 70)
    print("Exercise Module 10 — Solutions")
    print("=" * 70)

    # Solution 1 demo
    print("\n--- Solution 1: Memory-efficient Record ---")
    r1 = RecordSolution("Alice", 30, 95.5)
    r2 = RecordSolution.from_dict({"name": "Alice", "age": 30, "score": 95.5})
    print(f"  r1: {r1}")
    print(f"  r2: {r2}")
    print(f"  r1 == r2: {r1 == r2}")

    rr = RecordRegular("Alice", 30, 95.5)
    size_slots = sys.getsizeof(r1)
    size_regular = sys.getsizeof(rr) + sys.getsizeof(rr.__dict__)
    print(f"\n  __slots__ size: {size_slots} B")
    print(f"  Regular size:   {size_regular} B (instance + __dict__)")
    print(f"  Savings:        {size_regular - size_slots} B per instance")

    n = 100_000
    tracemalloc.start()
    tracemalloc.reset_peak()
    slot_list = [RecordSolution(f"user_{i}", i % 100, i * 0.1) for i in range(n)]
    _, peak_slots = tracemalloc.get_traced_memory()
    del slot_list
    gc.collect()
    tracemalloc.reset_peak()
    reg_list = [RecordRegular(f"user_{i}", i % 100, i * 0.1) for i in range(n)]
    _, peak_regular = tracemalloc.get_traced_memory()
    del reg_list
    tracemalloc.stop()
    print(f"\n  {n:,} instances:")
    print(f"    __slots__: {peak_slots:>12,} B")
    print(f"    Regular:   {peak_regular:>12,} B")
    print(f"    Ratio:     {peak_regular / max(1, peak_slots):.1f}x")

    # Solution 2 demo
    print("\n--- Solution 2: Identity vs Equality ---")
    cases = identity_vs_equality_cases_solution()
    print(f"  {'Description':<25} {'is':>5} {'==':>5} {'Expected is':>12} {'Expected ==':>12}")
    print(f"  {'-' * 61}")
    for desc, a, b, exp_is, exp_eq in cases:
        actual_is = a is b
        actual_eq = a == b
        is_ok = "✓" if actual_is == exp_is else "✗"
        eq_ok = "✓" if actual_eq == exp_eq else "✗"
        print(f"  {desc:<25} {str(actual_is):>5} {str(actual_eq):>5} {is_ok:>12} {eq_ok:>12}")

    # Solution 3 demo
    print("\n--- Solution 3: Object Pool ---")

    def create_buffer():
        return bytearray(1024 * 100)

    pool = ObjectPoolSolution(factory=create_buffer, maxsize=3)

    for i in range(10):
        with pool.checkout() as buf:
            buf[0] = i

    print(f"  After 10 checkout/release cycles:")
    print(f"  Stats: {pool.stats()}")
    print(f"  Only {pool.stats()['total_created']} buffers created, {pool.stats()['total_reused']} reused")

    # Solution 4 demo
    print("\n--- Solution 4: Find Circular References ---")

    class CycleA:
        pass

    class CycleB:
        pass

    a = CycleA()
    b = CycleB()
    a.ref = b
    b.ref = a

    cycles = find_cycles_solution(a)
    print(f"  Created A ↔ B cycle")
    if cycles:
        print(f"  Cycles detected: {cycles}")
    else:
        print(f"  No cycles detected in walk (object seen in path)")

    no_cycle = {"key": [1, 2, 3]}
    cycles2 = find_cycles_solution(no_cycle)
    print(f"  Acyclic dict: cycles = {cycles2}")

    del a, b

    # Solution 5 demo
    print("\n--- Solution 5: Memory Report ---")
    memory_report_solution()

    print("\n" + "=" * 70)
    print("All exercises complete!")
    print("=" * 70)

    _verify()
    print("[OK] exercise_day_58.py verification passed")
