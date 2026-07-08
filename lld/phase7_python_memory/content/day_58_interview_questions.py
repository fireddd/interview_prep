"""
=============================================================================
MODULE 10: Python Memory Management — Interview Questions
=============================================================================

GOAL: 20 interview questions with detailed answers, code demos, and
      "what the interviewer is looking for" notes.  Each question is
      a standalone mini-lesson.

TARGET AUDIENCE: Java developers preparing for Python-focused interviews
                 (backend, infra, ML platform, data engineering roles).

FORMAT FOR EACH QUESTION:
  • Problem statement (as the interviewer would ask it)
  • What the interviewer is looking for
  • Detailed answer with code
  • Common mistakes to avoid
=============================================================================
"""

import sys
import gc
import copy
import weakref
import tracemalloc
import functools
import array
import threading
from collections import OrderedDict

"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q1: "Explain Python's memory management."
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Three-layer answer: (1) reference counting, (2) generational GC,
  (3) pymalloc allocator.  Bonus: mention the GIL's role.

ANSWER:
  Python (CPython) uses a THREE-TIER memory management system:

  Layer 1 — Reference Counting (primary):
    Every object has a refcount (ob_refcnt in the C struct).
    When refcount hits 0, the object is freed IMMEDIATELY.
    Pros: deterministic, low latency.
    Cons: can't handle circular references, thread-unsafe without GIL.

  Layer 2 — Generational Garbage Collector (for cycles):
    Handles objects in circular reference chains where refcount never
    reaches 0.  Three generations (0, 1, 2) — young objects collected
    more often.  Uses a cycle-detection algorithm (not mark-sweep).

  Layer 3 — pymalloc (memory allocator):
    Custom allocator for objects ≤ 512 bytes.
    Hierarchy: Arena (256 KB) → Pool (4 KB) → Block (8-512 bytes).
    Avoids system malloc() overhead for small, frequent allocations.

COMMON MISTAKES:
  - Saying "Python uses garbage collection" without mentioning refcount
  - Confusing Python's GC with Java's (Java is tracing-only, no refcount)
  - Forgetting pymalloc
"""


def demo_q1():
    print("Q1: Explain Python's memory management")
    print("-" * 50)

    x = [1, 2, 3]
    print(f"  sys.getrefcount(x) = {sys.getrefcount(x)}")
    print(f"  (Includes the temporary ref from getrefcount call itself)")

    y = x
    print(f"  y = x → refcount = {sys.getrefcount(x)}")

    del y
    print(f"  del y  → refcount = {sys.getrefcount(x)}")

    print(f"\n  GC generations: {gc.get_count()}")
    print(f"  GC thresholds:  {gc.get_threshold()}")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q2: "What happens when you do `a = 10`?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Understanding that variables are names bound to objects, not boxes
  holding values.  Mention small int caching (-5 to 256).

ANSWER:
  Step 1: CPython checks the small integer cache (-5 to 256).
          Since 10 is in range, it returns the PRE-EXISTING int object.
  Step 2: The name 'a' in the current namespace (locals or globals)
          is bound to that int object.
  Step 3: The int object's refcount is incremented.

  There is NO "variable allocation" — 'a' is just an entry in a dict
  (the namespace), and the value is a pointer to the int object.

  Java comparison: `int a = 10` allocates stack space for a primitive.
                   `Integer a = 10` autoboxes to Integer cache (-128..127).

COMMON MISTAKES:
  - Saying "a is a box that contains 10" (C/Java mental model)
  - Not knowing about small int caching
  - Not understanding that `a = 10; b = 10` makes a and b the SAME object
"""


def demo_q2():
    print("Q2: What happens when you do `a = 10`?")
    print("-" * 50)

    a = 10
    b = 10
    print(f"  a = 10, b = 10")
    print(f"  id(a) = {id(a)}")
    print(f"  id(b) = {id(b)}")
    print(f"  a is b: {a is b}  ← same object! (small int cache)")

    c = 257
    d = 257
    print(f"\n  c = 257, d = 257")
    print(f"  id(c) = {id(c)}")
    print(f"  id(d) = {id(d)}")
    print(f"  c is d: {c is d}  ← may or may not be same (outside cache range)")
    print(f"                       (peephole optimizer may intern in same code block)")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q3: "How does garbage collection work in Python?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Distinguish reference counting (primary) from generational GC (cycle
  collector).  Explain WHY both are needed.

ANSWER:
  PRIMARY: Reference counting
    - Every object tracks how many references point to it
    - When refcount → 0, object is freed immediately (deterministic)
    - Fast for acyclic object graphs (99% of cases)
    - Problem: circular references (A → B → A) keep refcount > 0 forever

  SECONDARY: Generational cycle collector
    - Only triggered when allocation count exceeds threshold
    - Three generations: 0 (young), 1 (middle), 2 (old)
    - Default thresholds: (700, 10, 10)
      = collect gen 0 every 700 allocs, gen 1 every 10 gen-0 collections, etc.
    - Algorithm: find reference cycles by detecting "unreachable" islands
    - Much less frequent than Java's young-gen GC

COMMON MISTAKES:
  - Saying Python "only" uses reference counting
  - Saying Python uses mark-sweep (it uses reference counting + cycle detection)
  - Not knowing the three generations
"""


def demo_q3():
    print("Q3: How does garbage collection work?")
    print("-" * 50)

    print(f"  GC enabled:     {gc.isenabled()}")
    print(f"  Thresholds:     {gc.get_threshold()}")
    print(f"  Current counts: {gc.get_count()}")
    print(f"  GC stats:       {gc.get_stats()}")

    class CyclicA:
        pass

    class CyclicB:
        pass

    a = CyclicA()
    b = CyclicB()
    a.ref = b
    b.ref = a
    a_id = id(a)

    del a, b
    print(f"\n  Created circular reference A ↔ B, then deleted local names")
    collected = gc.collect()
    print(f"  gc.collect() freed {collected} objects (including the cycle)")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q4: "What is the difference between `is` and `==`?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  `is` = identity (same object in memory, compares id())
  `==` = equality (same value, calls __eq__)
  Tricky examples with interning, small ints, and None.

COMMON MISTAKES:
  - Using `is` to compare strings or numbers (works sometimes due to
    interning/caching, fails unpredictably)
  - Not knowing that `is None` is the CORRECT way to check for None
"""


def demo_q4():
    print("Q4: Difference between `is` and `==`")
    print("-" * 50)

    a = [1, 2, 3]
    b = [1, 2, 3]
    print(f"  a = [1,2,3], b = [1,2,3]")
    print(f"  a == b: {a == b}  (equal values)")
    print(f"  a is b: {a is b}  (different objects)")

    c = a
    print(f"\n  c = a")
    print(f"  a is c: {a is c}  (same object)")

    x = 256
    y = 256
    print(f"\n  x=256, y=256: x is y = {x is y}  (small int cache)")

    s1 = "hello"
    s2 = "hello"
    print(f"  s1='hello', s2='hello': s1 is s2 = {s1 is s2}  (string interning)")

    s3 = "hello world!"
    s4 = "hello world!"
    print(f"  s3='hello world!', s4='hello world!': s3 is s4 = {s3 is s4}  (may vary)")

    print(f"\n  ALWAYS use `is` for None: x is None")
    print(f"  NEVER use `is` for value comparisons: a is b")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q5: "What are memory leaks in Python and how do you find them?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Understanding that Python leaks are "logical" (reachable but unneeded),
  not "physical" (lost pointers like C).  Know detection tools.

COMMON MISTAKES:
  - Saying Python can't have memory leaks
  - Not knowing tracemalloc
"""


def demo_q5():
    print("Q5: Memory leaks in Python")
    print("-" * 50)

    tracemalloc.start()
    snap1 = tracemalloc.take_snapshot()

    leak = {}
    for i in range(10_000):
        leak[i] = f"data_{i}" * 10

    snap2 = tracemalloc.take_snapshot()
    diffs = snap2.compare_to(snap1, "lineno")

    print(f"  Top 3 growing allocations:")
    for d in diffs[:3]:
        f = d.traceback[0]
        print(f"    {f.filename.split('/')[-1]}:{f.lineno} → {d.size_diff:+,} B")

    del leak
    tracemalloc.stop()

    print(f"\n  Common causes: unbounded caches, circular refs, closures,")
    print(f"  stored exceptions with tracebacks, forgotten callbacks")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q6: "Explain __slots__ and when to use it"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  __slots__ replaces the per-instance __dict__ with fixed-offset
  attribute storage.  Know the memory savings AND the trade-offs.

ANSWER:
  Without __slots__: each instance has a __dict__ (dict object ~104 bytes)
  With __slots__: attributes stored at fixed offsets in the object struct

  Memory savings: ~40-60% per instance for small objects.
  Trade-offs:
    - No dynamic attribute addition
    - No multiple inheritance with conflicting __slots__
    - Must declare all attributes upfront
    - Subclasses need their own __slots__ or they get __dict__ back

COMMON MISTAKES:
  - Using __slots__ everywhere (premature optimization)
  - Forgetting to add __slots__ = () in subclasses
"""


def demo_q6():
    print("Q6: __slots__")
    print("-" * 50)

    class PointDict:
        def __init__(self, x, y, z):
            self.x = x
            self.y = y
            self.z = z

    class PointSlots:
        __slots__ = ("x", "y", "z")
        def __init__(self, x, y, z):
            self.x = x
            self.y = y
            self.z = z

    pd = PointDict(1.0, 2.0, 3.0)
    ps = PointSlots(1.0, 2.0, 3.0)

    size_dict = sys.getsizeof(pd) + sys.getsizeof(pd.__dict__)
    size_slots = sys.getsizeof(ps)

    print(f"  PointDict instance: {sys.getsizeof(pd)} + __dict__({sys.getsizeof(pd.__dict__)}) = {size_dict} B")
    print(f"  PointSlots instance: {size_slots} B")
    print(f"  Savings: {size_dict - size_slots} bytes ({(1 - size_slots/size_dict)*100:.0f}%)")

    n = 100_000
    tracemalloc.start()
    tracemalloc.reset_peak()

    dict_objs = [PointDict(i, i, i) for i in range(n)]
    _, peak_dict = tracemalloc.get_traced_memory()

    del dict_objs
    gc.collect()
    tracemalloc.reset_peak()

    slot_objs = [PointSlots(i, i, i) for i in range(n)]
    _, peak_slots = tracemalloc.get_traced_memory()

    del slot_objs
    tracemalloc.stop()

    print(f"\n  {n:,} instances:")
    print(f"    With __dict__:  peak ≈ {peak_dict:>12,} B ({peak_dict/1024/1024:.1f} MB)")
    print(f"    With __slots__: peak ≈ {peak_slots:>12,} B ({peak_slots/1024/1024:.1f} MB)")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q7: "What is the difference between shallow and deep copy?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Assignment: just a new name (same object)
  Shallow copy: new container, same element references
  Deep copy: new container AND new copies of all nested objects

COMMON MISTAKES:
  - Thinking list.copy() is a deep copy
  - Not knowing about copy.deepcopy circular reference handling
"""


def demo_q7():
    print("Q7: Shallow vs Deep Copy")
    print("-" * 50)

    original = [[1, 2, 3], [4, 5, 6], {"key": "value"}]

    assigned = original
    shallow = copy.copy(original)
    deep = copy.deepcopy(original)

    print(f"  original = [[1,2,3], [4,5,6], {{'key': 'value'}}]")
    print(f"\n  Assignment (assigned = original):")
    print(f"    assigned is original: {assigned is original}")
    print(f"    assigned[0] is original[0]: {assigned[0] is original[0]}")

    print(f"\n  Shallow copy (copy.copy):")
    print(f"    shallow is original: {shallow is original}")
    print(f"    shallow[0] is original[0]: {shallow[0] is original[0]}  ← SAME inner list!")

    print(f"\n  Deep copy (copy.deepcopy):")
    print(f"    deep is original: {deep is original}")
    print(f"    deep[0] is original[0]: {deep[0] is original[0]}  ← DIFFERENT inner list!")

    original[0].append(999)
    print(f"\n  After original[0].append(999):")
    print(f"    original: {original}")
    print(f"    shallow:  {shallow}   ← affected!")
    print(f"    deep:     {deep}   ← NOT affected!")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q8: "Why are strings immutable in Python?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Four reasons: hashability, interning, thread safety, security.

ANSWER:
  1. HASHABILITY: Strings can be dict keys and set members because their
     hash is computed once and cached. Mutable strings would break dicts.

  2. INTERNING: CPython caches frequently-used strings (identifiers,
     small strings). This saves memory when the same string appears
     many times. Only possible because strings can't change.

  3. THREAD SAFETY: Immutable objects are inherently thread-safe —
     no locking needed for concurrent reads.

  4. SECURITY: Strings used as file paths, URLs, SQL queries, etc.
     If they were mutable, a reference could be changed after validation.

  Java comparison: Java String is also immutable, for the same reasons.
                   Java added String Pool (intern()) for the same benefit.
"""


def demo_q8():
    print("Q8: Why are strings immutable?")
    print("-" * 50)

    s1 = "hello"
    s2 = "hello"
    print(f"  Interning: s1='hello', s2='hello'")
    print(f"  s1 is s2: {s1 is s2}  (same object reused)")
    print(f"  hash(s1): {hash(s1)}")
    print(f"  hash(s2): {hash(s2)}  (computed once, cached)")

    d = {"name": "Alice", "role": "admin"}
    print(f"\n  Dict keys work because strings are hashable:")
    print(f"  {d}")

    print(f"\n  Benefits: hashability, interning, thread safety, security")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q9: "How does Python handle memory for small objects?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  pymalloc architecture: Arena → Pool → Block.
  Small object threshold, free lists.

ANSWER:
  Objects ≤ 512 bytes use pymalloc (not system malloc):

  ARENA: 256 KB chunk of memory from the OS
    └─ POOL: 4 KB page within an arena (one size class per pool)
        └─ BLOCK: 8 to 512 bytes (in 8-byte increments = 64 size classes)

  Free lists: For frequently-used types (int, float, tuple, list, dict),
  CPython maintains "free lists" — pre-allocated pools of deallocated
  objects that can be reused without calling malloc.

  Example: When you delete a float, it goes onto the float free list.
  Next time you create a float, CPython grabs one from the list.

  Java comparison: Java's TLAB (Thread-Local Allocation Buffer) is
                   conceptually similar — fast allocation from a pool.
"""


def demo_q9():
    print("Q9: pymalloc and small objects")
    print("-" * 50)

    print(f"  Size of common small objects:")
    smalls = [0, 1, 3.14, True, None, "", "a", b"", (), (1,)]
    for obj in smalls:
        print(f"    {repr(obj):<12} → {sys.getsizeof(obj):>4} bytes")

    print(f"\n  All these are ≤ 512 bytes → managed by pymalloc")
    print(f"  pymalloc: Arena(256KB) → Pool(4KB) → Block(8-512B)")

    print(f"\n  Free list demo (float reuse):")
    a = 3.14
    a_id = id(a)
    del a
    b = 2.71
    b_id = id(b)
    print(f"    id(3.14) = {a_id}")
    print(f"    id(2.71) = {b_id} (after del 3.14)")
    print(f"    Same memory reused: {a_id == b_id}")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q10: "What happens when you delete an object with del?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  `del x` removes the NAME 'x' from the namespace and decrements the
  refcount of the object it pointed to.  It does NOT directly free memory.
  The object is freed only when refcount reaches 0.

COMMON MISTAKES:
  - Thinking `del` is like C's free() — it's not
  - Thinking `del` always frees memory immediately
  - Forgetting that other references keep the object alive
"""


def demo_q10():
    print("Q10: What does `del` do?")
    print("-" * 50)

    a = [1, 2, 3]
    b = a
    print(f"  a = [1,2,3]; b = a")
    print(f"  refcount = {sys.getrefcount(a) - 1}")

    del a
    print(f"  del a → name 'a' removed, refcount decremented")
    print(f"  b still works: {b}")
    print(f"  The list is NOT freed — b still references it")

    del b
    print(f"  del b → refcount hits 0, list is freed immediately")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q11: "Explain circular references and how Python handles them"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Understand why refcount fails for cycles, and how the generational
  GC detects and breaks them.
"""


def demo_q11():
    print("Q11: Circular references")
    print("-" * 50)

    class Node:
        def __init__(self, name):
            self.name = name
            self.peer = None

    a = Node("A")
    b = Node("B")
    a.peer = b
    b.peer = a

    print(f"  A.peer → B, B.peer → A")
    print(f"  Refcount of A: {sys.getrefcount(a) - 1} (a + b.peer)")
    print(f"  Refcount of B: {sys.getrefcount(b) - 1} (b + a.peer)")

    del a, b
    print(f"\n  After del a, b:")
    print(f"  Each object's refcount is 1 (from the other's .peer)")
    print(f"  Reference counting CANNOT free them!")

    collected = gc.collect()
    print(f"\n  gc.collect() → freed {collected} objects")
    print(f"  The cycle collector found the unreachable island and freed it")

    print(f"\n  Algorithm: subtract internal refs, find objects with 0 external refs")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q12: "What is a weak reference?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  A reference that does NOT increment refcount, so it doesn't prevent
  GC.  Know the weakref module and use cases (caches, observers).

  Java comparison: java.lang.ref.WeakReference, WeakHashMap.
"""


def demo_q12():
    print("Q12: Weak references")
    print("-" * 50)

    class HeavyObject:
        def __init__(self, name):
            self.name = name
            self._data = bytearray(1_000_000)

    obj = HeavyObject("important")
    weak = weakref.ref(obj)

    print(f"  Strong ref: obj.name = {obj.name}")
    print(f"  Weak ref:   weak() = {weak()}")
    print(f"  weak() is obj: {weak() is obj}")

    del obj
    gc.collect()
    print(f"\n  After del obj:")
    print(f"  weak() = {weak()}  (object was collected!)")

    print(f"\n  WeakValueDictionary for caches:")
    cache = weakref.WeakValueDictionary()
    item = HeavyObject("cached")
    cache["key"] = item
    print(f"  cache['key'] = {cache['key'].name}")
    del item
    gc.collect()
    print(f"  After del item: 'key' in cache = {'key' in cache}")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q13: "How would you optimize memory usage in a Python program?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Practical techniques with trade-offs.

ANSWER (ranked by impact):
  1. __slots__ for classes with many instances
  2. Generators instead of lists (lazy evaluation)
  3. array.array instead of list for numeric data
  4. Bounded caches (LRU) instead of unbounded dicts
  5. String interning for repeated strings (sys.intern)
  6. Delete large intermediates explicitly
  7. Use memoryview for zero-copy slicing
  8. Process data in chunks (streaming)
"""


def demo_q13():
    print("Q13: Optimizing memory usage")
    print("-" * 50)

    print(f"\n  1. Generators vs Lists:")
    list_size = sys.getsizeof(list(range(100_000)))
    gen = (x for x in range(100_000))
    gen_size = sys.getsizeof(gen)
    print(f"    list(range(100K)): {list_size:,} B")
    print(f"    generator:         {gen_size:,} B")

    print(f"\n  2. array.array vs list for ints:")
    lst = list(range(10_000))
    arr = array.array("l", range(10_000))
    print(f"    list:  {sys.getsizeof(lst):>10,} B (pointers to int objects)")
    print(f"    array: {sys.getsizeof(arr):>10,} B (raw C longs)")

    print(f"\n  3. String interning:")
    strings = [sys.intern(f"user_{i % 100}") for i in range(10_000)]
    unique_ids = len(set(id(s) for s in strings))
    print(f"    10,000 strings with 100 unique values: {unique_ids} unique objects")

    print(f"\n  4. memoryview (zero-copy slicing):")
    data = bytearray(1_000_000)
    view = memoryview(data)[100:200]
    print(f"    bytearray:  {sys.getsizeof(data):>10,} B")
    print(f"    memoryview: {sys.getsizeof(view):>10,} B (no copy!)")

    del strings, data, view, lst, arr
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q14: "What is the GIL and how does it relate to memory management?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  The GIL protects refcount updates from race conditions.
  Without the GIL, every INCREF/DECREF would need atomic operations.

ANSWER:
  GIL = Global Interpreter Lock.  Only one thread executes Python
  bytecode at a time.

  WHY it relates to memory:
    - Reference counting requires incrementing/decrementing ob_refcnt
    - Without GIL, two threads could INCREF simultaneously, causing
      a race condition (count could be wrong → premature free or leak)
    - The GIL makes refcount updates thread-safe without per-object locks
    - This is THE reason CPython has a GIL

  Trade-off: CPU-bound threads can't run in parallel.
  Fix: multiprocessing (separate processes), or C extensions that
       release the GIL (numpy, I/O operations).

  Java comparison: Java has no GIL — it uses atomic operations and
                   per-object locking for GC safety, at higher cost.
"""


def demo_q14():
    print("Q14: GIL and memory management")
    print("-" * 50)

    shared = [0]

    def increment(n):
        for _ in range(n):
            shared[0] += 1

    shared[0] = 0
    n = 100_000
    t1 = threading.Thread(target=increment, args=(n,))
    t2 = threading.Thread(target=increment, args=(n,))
    t1.start(); t2.start()
    t1.join(); t2.join()

    print(f"\n  Two threads incrementing shared counter {n:,} times each")
    print(f"  Expected: {2 * n:,}")
    print(f"  Actual:   {shared[0]:,}")
    print(f"  GIL ensures refcount operations are atomic,")
    print(f"  but NOT that compound operations (read-modify-write) are atomic")
    print(f"\n  The GIL exists primarily to protect reference counting.")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q15: "Explain Python's memory allocation for lists/dicts"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  Lists: over-allocation strategy (growth factor ~1.125x).
  Dicts: hash table with open addressing, resize at 2/3 load.

ANSWER:
  LIST:
    - Internally a C array of PyObject* pointers
    - When appending beyond capacity, Python over-allocates:
      new_size = old_size + (old_size >> 3) + 6  (roughly 12.5% growth)
    - This gives amortized O(1) append
    - Java ArrayList grows by 50% (1.5x factor)

  DICT (Python 3.6+):
    - Compact dict: separate indices array and entries array
    - Indices array: hash table (open addressing)
    - Entries array: insertion-ordered, stores (hash, key, value)
    - Resizes when 2/3 full (load factor = 0.67)
    - Java HashMap resizes at load factor 0.75
"""


def demo_q15():
    print("Q15: List/Dict allocation strategy")
    print("-" * 50)

    print(f"\n  List over-allocation (append growth):")
    lst = []
    prev_size = sys.getsizeof(lst)
    print(f"  {'len':>6} {'getsizeof':>12} {'change':>10}")
    for i in range(30):
        lst.append(i)
        curr_size = sys.getsizeof(lst)
        if curr_size != prev_size:
            print(f"  {len(lst):>6} {curr_size:>12} B {curr_size - prev_size:>+10} B")
            prev_size = curr_size

    print(f"\n  Dict resize behavior:")
    d = {}
    prev_size = sys.getsizeof(d)
    print(f"  {'len':>6} {'getsizeof':>12} {'change':>10}")
    for i in range(50):
        d[i] = i
        curr_size = sys.getsizeof(d)
        if curr_size != prev_size:
            print(f"  {len(d):>6} {curr_size:>12} B {curr_size - prev_size:>+10} B")
            prev_size = curr_size
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q16: Coding — Write a memory-efficient class
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PROBLEM: Create a Point3D class that is as memory-efficient as possible.
         Compare with and without __slots__.

WHAT INTERVIEWER LOOKS FOR:
  - __slots__ usage
  - Knows to measure with sys.getsizeof
  - Mentions trade-offs
"""


class Point3DRegular:
    def __init__(self, x, y, z):
        self.x = x
        self.y = y
        self.z = z

    def __repr__(self):
        return f"Point3D({self.x}, {self.y}, {self.z})"

    def distance_to(self, other):
        return ((self.x - other.x)**2 + (self.y - other.y)**2 + (self.z - other.z)**2) ** 0.5


class Point3DSlots:
    __slots__ = ("x", "y", "z")

    def __init__(self, x, y, z):
        self.x = x
        self.y = y
        self.z = z

    def __repr__(self):
        return f"Point3D({self.x}, {self.y}, {self.z})"

    def distance_to(self, other):
        return ((self.x - other.x)**2 + (self.y - other.y)**2 + (self.z - other.z)**2) ** 0.5


def demo_q16():
    print("Q16: Coding — Memory-efficient class")
    print("-" * 50)

    r = Point3DRegular(1.0, 2.0, 3.0)
    s = Point3DSlots(1.0, 2.0, 3.0)

    size_r = sys.getsizeof(r) + sys.getsizeof(r.__dict__)
    size_s = sys.getsizeof(s)

    print(f"\n  Regular:  {size_r} bytes (instance + __dict__)")
    print(f"  __slots__: {size_s} bytes")
    print(f"  Savings:   {size_r - size_s} bytes per instance")

    n = 100_000
    tracemalloc.start()
    tracemalloc.reset_peak()
    reg_list = [Point3DRegular(i, i, i) for i in range(n)]
    _, peak_reg = tracemalloc.get_traced_memory()
    del reg_list
    gc.collect()
    tracemalloc.reset_peak()
    slot_list = [Point3DSlots(i, i, i) for i in range(n)]
    _, peak_slot = tracemalloc.get_traced_memory()
    del slot_list
    tracemalloc.stop()

    print(f"\n  {n:,} instances:")
    print(f"    Regular:   {peak_reg:>12,} B")
    print(f"    __slots__: {peak_slot:>12,} B")
    print(f"    Ratio: {peak_reg / peak_slot:.1f}x")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q17: Coding — Implement an LRU Cache That Doesn't Leak
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PROBLEM: Implement an LRU cache with maxsize.  When full, evict the
         least-recently-used entry.

WHAT INTERVIEWER LOOKS FOR:
  - OrderedDict usage (move_to_end on access)
  - Proper eviction with popitem(last=False)
  - Thread safety awareness
  - Understanding why maxsize prevents memory leaks
"""


class LRUCache:
    def __init__(self, maxsize=128):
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

    def cache_info(self):
        return {
            "size": len(self._cache),
            "maxsize": self._maxsize,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self._hits / max(1, self._hits + self._misses),
        }


def demo_q17():
    print("Q17: Coding — LRU Cache")
    print("-" * 50)

    cache = LRUCache(maxsize=5)

    for i in range(10):
        cache.put(f"key_{i}", f"value_{i}")

    print(f"\n  After inserting 10 items into maxsize=5 cache:")
    print(f"  Cache contents: {list(cache._cache.keys())}")
    print(f"  Only last 5 items retained (LRU eviction)")

    for i in range(5, 10):
        cache.get(f"key_{i}")
    for i in range(15):
        cache.get(f"key_{i}")

    info = cache.cache_info()
    print(f"\n  Cache info: {info}")
    print(f"  Memory is BOUNDED — maxsize prevents leaks")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q18: Coding — Find the Memory Leak
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PROBLEM: Given this buggy code, identify and fix the memory leak.

WHAT INTERVIEWER LOOKS FOR:
  - Systematic debugging with tracemalloc
  - Identifying the unbounded list in process_events
  - Applying the fix (bounded history, or clearing after processing)
"""


class BuggyEventProcessor:
    def __init__(self):
        self._all_events = []

    def process_events(self, events):
        self._all_events.extend(events)
        return [e.upper() for e in events]


class FixedEventProcessor:
    def __init__(self, max_history=1000):
        self._recent_events = []
        self._max_history = max_history
        self._total_processed = 0

    def process_events(self, events):
        self._recent_events.extend(events)
        self._total_processed += len(events)
        if len(self._recent_events) > self._max_history:
            self._recent_events = self._recent_events[-self._max_history:]
        return [e.upper() for e in events]


def demo_q18():
    print("Q18: Coding — Find the Memory Leak")
    print("-" * 50)

    print("\n  BUGGY CODE:")
    tracemalloc.start()
    buggy = BuggyEventProcessor()
    snap1 = tracemalloc.take_snapshot()

    for batch in range(100):
        events = [f"event_{batch}_{i}" for i in range(1000)]
        buggy.process_events(events)

    snap2 = tracemalloc.take_snapshot()
    diffs = snap2.compare_to(snap1, "lineno")
    growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
    print(f"  After 100 batches × 1000 events: growth = {growth:,} B")
    print(f"  _all_events has {len(buggy._all_events):,} entries → LEAK!")
    del buggy
    tracemalloc.stop()

    print("\n  FIXED CODE:")
    tracemalloc.start()
    fixed = FixedEventProcessor(max_history=1000)
    snap1 = tracemalloc.take_snapshot()

    for batch in range(100):
        events = [f"event_{batch}_{i}" for i in range(1000)]
        fixed.process_events(events)

    snap2 = tracemalloc.take_snapshot()
    diffs = snap2.compare_to(snap1, "lineno")
    growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
    print(f"  After 100 batches × 1000 events: growth = {growth:,} B")
    print(f"  _recent_events has {len(fixed._recent_events):,} entries → BOUNDED")
    print(f"  Total processed: {fixed._total_processed:,}")
    del fixed
    tracemalloc.stop()
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q19: Coding — Implement a Simple Object Pool
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PROBLEM: Implement an object pool that reuses objects instead of creating
         new ones.  Useful for expensive-to-create objects (connections,
         buffers, compiled regexes).

WHAT INTERVIEWER LOOKS FOR:
  - Pool acquire/release pattern
  - Context manager support (with statement)
  - Thread safety if asked
  - Understanding WHY pooling saves memory (avoids GC pressure)

Java equivalent: Apache Commons Pool, HikariCP connection pool.
"""


class ObjectPool:
    def __init__(self, factory, max_size=10):
        self._factory = factory
        self._max_size = max_size
        self._available = []
        self._in_use = set()
        self._total_created = 0

    def acquire(self):
        if self._available:
            obj = self._available.pop()
        else:
            obj = self._factory()
            self._total_created += 1
        self._in_use.add(id(obj))
        return obj

    def release(self, obj):
        self._in_use.discard(id(obj))
        if len(self._available) < self._max_size:
            self._available.append(obj)

    class _PoolContext:
        def __init__(self, pool):
            self._pool = pool
            self._obj = None

        def __enter__(self):
            self._obj = self._pool.acquire()
            return self._obj

        def __exit__(self, *args):
            if self._obj is not None:
                self._pool.release(self._obj)

    def managed(self):
        return self._PoolContext(self)

    def stats(self):
        return {
            "available": len(self._available),
            "in_use": len(self._in_use),
            "total_created": self._total_created,
        }


def demo_q19():
    print("Q19: Coding — Object Pool")
    print("-" * 50)

    def create_buffer():
        return bytearray(1024 * 1024)

    pool = ObjectPool(factory=create_buffer, max_size=3)

    print(f"\n  Without pool (create new each time):")
    tracemalloc.start()
    tracemalloc.reset_peak()
    for i in range(10):
        buf = create_buffer()
        _ = len(buf)
    _, peak_no_pool = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"    Peak: {peak_no_pool:,} B")

    print(f"\n  With pool (reuse):")
    tracemalloc.start()
    tracemalloc.reset_peak()
    for i in range(10):
        with pool.managed() as buf:
            _ = len(buf)
    _, peak_pool = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(f"    Peak:  {peak_pool:,} B")
    print(f"    Stats: {pool.stats()}")
    print(f"    Only {pool.stats()['total_created']} buffers created instead of 10")
    print()


"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Q20: "What is the difference between stack and heap in Python?"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT INTERVIEWER WANTS:
  In Python, ALL objects live on the heap.  The "stack" only stores
  frames (local variable names → pointers to heap objects).

ANSWER:
  HEAP: All Python objects (ints, strings, lists, class instances, etc.)
        are allocated on the heap via pymalloc or system malloc.

  STACK (call stack): Stores execution frames. Each frame contains:
    - Local variable names (as a dict or optimized C array)
    - These names POINT TO objects on the heap
    - The frame itself is also a heap object in CPython!

  There is NO stack allocation of values like in Java/C:
    Java:  `int x = 5` → x is on the stack (primitive)
    Python: `x = 5`   → int(5) is on the heap, x is a name in the frame

COMMON MISTAKES:
  - Applying C/Java stack vs heap distinction directly to Python
  - Thinking local variables are "on the stack" (the NAMES are in frames,
    the VALUES are always on the heap)
"""


def demo_q20():
    print("Q20: Stack vs Heap in Python")
    print("-" * 50)

    import inspect

    def inner():
        local_var = [1, 2, 3]
        frame = inspect.currentframe()
        print(f"\n  Inside inner():")
        print(f"    frame is a {type(frame).__name__} at id={id(frame)}")
        print(f"    frame.f_locals keys: {list(frame.f_locals.keys())}")
        print(f"    local_var points to list at id={id(local_var)}")
        print(f"    The list is on the HEAP (size={sys.getsizeof(local_var)} B)")
        print(f"    'local_var' is just a name in the frame's local namespace")
        del frame

    inner()

    print(f"\n  Key insight: In Python, EVERYTHING is on the heap.")
    print(f"  Even the frame objects themselves are heap-allocated.")
    print(f"  The C call stack exists, but Python objects are never on it.")
    print()


if __name__ == "__main__":
    demos = [
        demo_q1, demo_q2, demo_q3, demo_q4, demo_q5,
        demo_q6, demo_q7, demo_q8, demo_q9, demo_q10,
        demo_q11, demo_q12, demo_q13, demo_q14, demo_q15,
        demo_q16, demo_q17, demo_q18, demo_q19, demo_q20,
    ]

    print("=" * 70)
    print("MODULE 10: Python Memory Management — Interview Questions")
    print("=" * 70)
    print()

    for demo in demos:
        demo()

    print("=" * 70)
    print("Module 10 Complete — You're ready for memory management interviews!")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: gc module — authoritative reference for the collector
#   questions you'll be asked —
#   https://docs.python.org/3/library/gc.html
# - Python devguide: Garbage collector internals — the deep 'how does
#   CPython GC actually work' answer —
#   https://devguide.python.org/internals/garbage-collector/
# - Python docs: weakref module — the standard answer to 'how do you break a
#   reference cycle' —
#   https://docs.python.org/3/library/weakref.html
# =============================================================================
