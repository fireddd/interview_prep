"""
Day 30: Python Internals Deep Dive (for Interview Readiness)
==============================================================

HRT explicitly asks: "If you use python lists, do you know the memory
growth characteristic as it expands?"  This day covers what interviewers
expect you to know about CPython internals.

    WHY PYTHON INTERNALS MATTER FOR CONCURRENCY:
      Understanding Python's memory management is critical for concurrent
      programming because:
      1. REFCOUNTING + THREADS = RACE CONDITIONS: Without the GIL, two
         threads decrementing a refcount simultaneously could corrupt memory.
         This is THE reason the GIL exists.
      2. CYCLIC GC = STOP-THE-WORLD PAUSES: Python's cyclic garbage
         collector periodically freezes all threads to trace reference
         cycles. In latency-sensitive code, this creates tail latency
         spikes (p99 regression).
      3. PYMALLOC = NOT THREAD-SAFE: Python's small object allocator
         (pymalloc) uses per-thread arenas but still relies on the GIL.
         Free-threaded Python (PEP 703) replaces this with thread-safe
         mimalloc.
      4. FREE-THREADED PYTHON (3.13+): Understanding these internals
         helps you reason about what changes when the GIL is removed.

=============================================================================
1. PYTHON OBJECT MODEL
=============================================================================

    Every Python object has at minimum:
      ob_refcnt:  8 bytes  (reference count, Py_ssize_t)
      ob_type:    8 bytes  (pointer to type object)
      ─────────────────────
      Total:     16 bytes  minimum overhead per object

    Variable-size objects (list, str, bytes) add:
      ob_size:    8 bytes  (element count)

    So the minimum Python object is 16 bytes.  A simple int is 28 bytes.
    Compare: a C long is 8 bytes.

=============================================================================
2. LIST INTERNALS -- DYNAMIC ARRAY
=============================================================================

    A Python list is a pointer to a C array of PyObject* pointers:

      list object:
        ob_refcnt   (8 bytes)
        ob_type     (8 bytes)
        ob_size     (8 bytes)  -- current number of elements
        ob_item     (8 bytes)  -- pointer to the array of pointers
        allocated   (8 bytes)  -- capacity of the array
        ──────────────────────
        Header:    56 bytes  (sys.getsizeof([]) = 56)
        + 8 bytes per element (pointer to PyObject)

    GROWTH PATTERN:
      When appending to a full list, Python over-allocates:
        new_allocated = (newsize >> 3) + (6 if newsize >= 9 else 3) + newsize

      This gives approximately 12.5% over-allocation:
        Size →  0  4  8  16  24  32  40  52  64  76  ...

      Amortized O(1) append.  But each resize copies all pointers.

=============================================================================
3. DICT INTERNALS -- HASH TABLE
=============================================================================

    Since Python 3.6, dicts use a COMPACT layout:

      hash_table:  [index0, index1, ..., indexN]  (sparse, 1-8 bytes each)
      entries:     [(hash, key, value), ...]       (dense, insertion order)

    The hash table stores indices into the entries array.
    Entries array preserves insertion order (guaranteed since 3.7).

    Load factor: resizes when 2/3 full.
    Hash collision: open addressing with perturbation.

    Key-sharing dict (Python 3.3+):
      All instances of a class share the SAME keys array.
      Each instance only stores its own values array.
      Saves ~50% memory for many instances of the same class.

=============================================================================
4. REFERENCE COUNTING
=============================================================================

    Every assignment, function call, list append, etc. increments
    a reference count.  When it reaches 0, the object is freed
    IMMEDIATELY (no GC needed).

    Increment: assignment, append, function argument, etc.
    Decrement: del, reassignment, function return, etc.

    sys.getrefcount(obj) returns refcount + 1 (the call itself adds 1).

    WHY the GIL exists: two threads doing refcount-- simultaneously
    could corrupt the count.  The GIL serializes all refcount operations.

=============================================================================
5. CYCLIC GARBAGE COLLECTOR
=============================================================================

    Reference counting can't handle cycles:
      a = []; b = []; a.append(b); b.append(a); del a; del b
      Both have refcount 1 (from the other list), so neither is freed.

    Python's cyclic GC uses a GENERATIONAL approach:
      Gen 0: newly created objects.  Collected most frequently.
      Gen 1: survived 1+ Gen 0 collections.
      Gen 2: survived 1+ Gen 1 collections.  Collected rarely.

    gc.get_threshold() → (700, 10, 10)
      Gen 0 runs after 700 allocations - deallocations.
      Gen 1 runs after 10 Gen 0 collections.
      Gen 2 runs after 10 Gen 1 collections.

    gc.freeze(): move all objects to a permanent generation (never
    collected).  Useful before fork() to prevent CoW from GC traversal.

=============================================================================
6. SMALL INTEGER CACHE & STRING INTERNING
=============================================================================

    Python pre-creates integers -5 to 256:
      a = 100; b = 100;  a is b → True   (same object)
      a = 1000; b = 1000; a is b → False (different objects)

    String interning: short strings and identifiers are cached:
      a = "hello"; b = "hello"; a is b → True  (interned)
      a = "hello world!"; b = "hello world!"; a is b → False

    sys.intern(s) forces interning for any string.

=============================================================================
7. FREE-THREADED PYTHON (3.13+)
=============================================================================

    PEP 703 removes the GIL.  Key changes:
      - BIASED REFERENCE COUNTING: objects have two refcounts.
        The owning thread uses a fast, uncontended local count.
        Other threads use a slower shared count.
      - DEFERRED REFERENCE COUNTING: some objects (globals, types)
        skip immediate refcount updates.
      - PER-OBJECT LOCKS: replace the GIL with fine-grained locking.
      - MIMALLOC: replaces pymalloc with a thread-safe allocator.
"""

import sys
import gc
import time
import threading
import struct


# ---------------------------------------------------------------------------
# Demo 1: Python object sizes
# ---------------------------------------------------------------------------

def demo_object_sizes():
    """Show the memory overhead of common Python objects."""

    print("=" * 65)
    print("DEMO 1: Python Object Sizes -- The 28-Byte Int")
    print("=" * 65)

    objects = [
        ("int(0)", 0),
        ("int(1)", 1),
        ("int(2**30)", 2**30),
        ("int(2**62)", 2**62),
        ("int(2**100)", 2**100),
        ("float(0.0)", 0.0),
        ("complex(1,2)", complex(1, 2)),
        ("True", True),
        ("None", None),
        ("''", ""),
        ("'x'", "x"),
        ("'x'*50", "x" * 50),
        ("b''", b""),
        ("b'x'*50", b"x" * 50),
        ("[]", []),
        ("[None]*10", [None] * 10),
        ("[None]*100", [None] * 100),
        ("()", ()),
        ("(1,2,3)", (1, 2, 3)),
        ("{}", {}),
        ("{'a':1}", {"a": 1}),
        ("set()", set()),
        ("frozenset()", frozenset()),
        ("object()", object()),
    ]

    print(f"  {'Expression':<20s}  {'Size':>6s}  {'Breakdown'}")
    print(f"  {'─' * 20}  {'─' * 6}  {'─' * 35}")

    for name, obj in objects:
        size = sys.getsizeof(obj)
        note = ""
        if name == "int(0)":
            note = "refcnt(8) + type(8) + size(8) + digit(4)"
        elif name == "float(0.0)":
            note = "refcnt(8) + type(8) + double(8)"
        elif name == "[]":
            note = "refcnt + type + size + items_ptr + alloc"
        elif name == "[None]*100":
            note = f"56 header + {100*8} ptr = {56 + 800}"
        elif name == "{}":
            note = "compact dict header"
        print(f"  {name:<20s}  {size:>6d}  {note}")

    c_sizes = {"C long": 8, "C double": 8, "C pointer": 8}
    print(f"\n  Compare to C:")
    for name, size in c_sizes.items():
        print(f"    {name}: {size} bytes")

    print(f"""
  A Python int is {sys.getsizeof(0)} bytes vs a C long's 8 bytes ({sys.getsizeof(0)/8:.0f}× overhead).
  A list of 100 ints costs: 56 (header) + 800 (pointers) + 100×28 (ints)
  = {56 + 800 + 2800:,} bytes, vs 800 bytes for a C array of 100 longs.

  INTERVIEW: "Why is a Python int 28 bytes?"
  → ob_refcnt (8) + ob_type (8) + ob_size (8) + ob_digit[1] (4) = 28.
  Python ints are arbitrary-precision; ob_size tracks number of digits.
""")


# ---------------------------------------------------------------------------
# Demo 2: List growth pattern
# ---------------------------------------------------------------------------

def demo_list_growth():
    """Show how Python lists over-allocate during append."""

    print("=" * 65)
    print("DEMO 2: List Growth Pattern -- Over-Allocation")
    print("=" * 65)

    sizes = []
    lst = []
    prev_size = sys.getsizeof(lst)
    prev_cap_growth = 0
    resize_points = []

    for i in range(100):
        lst.append(i)
        size = sys.getsizeof(lst)
        if size != prev_size:
            capacity = (size - 56) // 8  # 56 byte header, 8 bytes per pointer
            resize_points.append((i + 1, capacity, size))
            prev_size = size

    print(f"  {'Length':>8s} {'Capacity':>10s} {'Size (bytes)':>14s} {'Over-alloc %':>14s}")
    print(f"  {'─' * 8} {'─' * 10} {'─' * 14} {'─' * 14}")

    for length, capacity, size in resize_points:
        over_alloc = ((capacity - length) / length) * 100 if length > 0 else 0
        print(f"  {length:>8d} {capacity:>10d} {size:>14d} {over_alloc:>13.1f}%")

    # Show the growth formula
    print(f"""
  GROWTH FORMULA (from CPython source, listobject.c):
    new_allocated = (newsize >> 3) + (6 if newsize >= 9 else 3) + newsize

  This gives ~12.5% over-allocation, ensuring amortized O(1) append.
  Compare: Java ArrayList uses 50% over-allocation (1.5× growth).

  INTERVIEW: "What happens when you append to a full list?"
  → Python allocates a new array ~12.5% larger, copies all pointers,
  frees the old array.  Amortized O(1) because the copy cost is spread
  across the appends that filled the old array.
""")


# ---------------------------------------------------------------------------
# Demo 3: Reference counting in action
# ---------------------------------------------------------------------------

def demo_refcounting():
    """Show reference count changes during common operations."""

    print("=" * 65)
    print("DEMO 3: Reference Counting -- sys.getrefcount()")
    print("=" * 65)

    a = [1, 2, 3]  # create list
    base_rc = sys.getrefcount(a)  # includes +1 for the getrefcount call
    print(f"  a = [1,2,3]")
    print(f"  refcount(a) = {base_rc}  (includes +1 for getrefcount arg)")

    b = a  # alias
    rc_after_alias = sys.getrefcount(a)
    print(f"  b = a  →  refcount(a) = {rc_after_alias}  (+1 for alias)")

    lst = [a]  # append to list
    rc_after_list = sys.getrefcount(a)
    print(f"  lst = [a]  →  refcount(a) = {rc_after_list}  (+1 for list element)")

    del b  # remove alias
    rc_after_del = sys.getrefcount(a)
    print(f"  del b  →  refcount(a) = {rc_after_del}  (-1)")

    lst.clear()
    rc_after_clear = sys.getrefcount(a)
    print(f"  lst.clear()  →  refcount(a) = {rc_after_clear}  (-1)")

    # Show what triggers immediate deallocation
    class Tracked:
        def __del__(self):
            print("  >>> __del__ called! Object freed immediately.")

    print(f"\n  Tracked object lifecycle:")
    print(f"  Creating...")
    obj = Tracked()
    print(f"  refcount = {sys.getrefcount(obj)}")
    print(f"  Deleting...")
    del obj  # __del__ called immediately because refcount → 0
    print(f"  (continued after del)")

    print(f"""
  KEY POINTS:
  - Refcount drops to 0 → object freed IMMEDIATELY (no GC lag).
  - This is WHY the GIL exists: protect refcount from data races.
  - free-threaded Python (3.13+) uses biased refcounting instead:
    the owning thread increments without atomics (fast path),
    other threads use atomic operations (slow path).
""")


# ---------------------------------------------------------------------------
# Demo 4: Cyclic GC demonstration
# ---------------------------------------------------------------------------

def demo_cyclic_gc():
    """Show the cyclic garbage collector in action."""

    print("=" * 65)
    print("DEMO 4: Cyclic Garbage Collector")
    print("=" * 65)

    # Show GC configuration
    threshold = gc.get_threshold()
    print(f"  GC thresholds: gen0={threshold[0]}, gen1={threshold[1]}, "
          f"gen2={threshold[2]}")

    stats_before = gc.get_stats()
    for i, gen in enumerate(stats_before):
        print(f"  Gen {i}: collections={gen['collections']}, "
              f"collected={gen['collected']}, uncollectable={gen['uncollectable']}")

    # Create a reference cycle
    class Node:
        def __init__(self, name):
            self.name = name
            self.other = None

    print(f"\n  Creating reference cycle: A ↔ B")
    a = Node("A")
    b = Node("B")
    a.other = b
    b.other = a

    # Delete external references
    del a
    del b
    # Refcounts are both 1 (from each other), so refcounting can't free them

    print(f"  Deleted external refs (refcount = 1 each, from cycle)")
    print(f"  Running gc.collect()...")

    collected = gc.collect()
    print(f"  Collected {collected} objects")

    # gc.freeze() demo
    print(f"\n  gc.freeze() demo:")
    frozen_before = gc.get_freeze_count()
    gc.freeze()
    frozen_after = gc.get_freeze_count()
    gc.unfreeze()
    print(f"  Objects frozen: {frozen_after} (were {frozen_before})")

    print(f"""
  CYCLIC GC: Generational, runs automatically.
    Gen 0: every ~700 allocations.  Very fast (few objects).
    Gen 1: every ~7000 allocations.
    Gen 2: every ~70000 allocations.  Expensive (all long-lived objects).

  gc.freeze() before fork():
    - Moves all objects to a permanent generation (never scanned).
    - Prevents GC from touching pages → no copy-on-write.
    - Used by Instagram, Discord, etc. for pre-fork optimization.

  gc.disable(): safe IF you have no reference cycles.
    HFT Python systems sometimes disable GC to avoid latency spikes.
    (GC pause can be ~10-100 ms for Gen 2 with millions of objects.)
""")


# ---------------------------------------------------------------------------
# Demo 5: Small integer cache and string interning
# ---------------------------------------------------------------------------

def demo_caching_and_interning():
    """Show Python's object caching strategies."""

    print("=" * 65)
    print("DEMO 5: Small Integer Cache and String Interning")
    print("=" * 65)

    # Small integer cache: -5 to 256
    print("  Small integer cache (-5 to 256):")
    test_ints = [-6, -5, 0, 100, 256, 257, 1000]
    for val in test_ints:
        a = val
        # Force a new object by computing the value
        b = val + 0  # compiler might optimize this; let's be explicit
        b = int(str(val))
        cached = a is b
        print(f"    {val:>6d}:  a is b = {str(cached):<5s}  "
              f"{'(cached)' if cached else '(new object each time)'}")

    # String interning
    print(f"\n  String interning:")
    test_strings = [
        ("hello", "hello", "identifier-like"),
        ("hello world!", "hello world!", "has space/punctuation"),
        ("x" * 20, "x" * 20, "repeated char"),
    ]
    for a, b, desc in test_strings:
        interned = a is b
        print(f"    '{a[:20]}': a is b = {str(interned):<5s}  ({desc})")

    # Manual interning
    a = sys.intern("my_custom_key_12345")
    b = sys.intern("my_custom_key_12345")
    print(f"\n  sys.intern('my_custom_key_12345'): a is b = {a is b}")

    print(f"""
  WHY CACHING MATTERS:
  - Small int cache: avoids allocating ~262 of the most common ints.
  - String interning: dict lookups compare by pointer first (O(1)),
    fall back to string comparison only on collision.
  - sys.intern() is useful for keys used millions of times (e.g.,
    field names in data processing).

  INTERVIEW: "What is id(x) in Python?"
  → The memory address of object x (in CPython).  Two variables with
  the same id() point to the same object.  'is' compares id().
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 30: PYTHON INTERNALS DEEP DIVE")
    print("*" * 65)
    print()

    demo_object_sizes()
    demo_list_growth()
    demo_refcounting()
    demo_cyclic_gc()
    demo_caching_and_interning()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. EVERY PYTHON OBJECT: 16+ bytes overhead (refcnt + type pointer).
       A Python int is 28 bytes vs C's 8 bytes (3.5× overhead).

    2. LIST GROWTH: ~12.5% over-allocation.  Amortized O(1) append.
       new_alloc = (n >> 3) + (6 if n >= 9 else 3) + n

    3. REFERENCE COUNTING: refcount → 0 = immediate deallocation.
       The GIL protects refcounts from concurrent modification.

    4. CYCLIC GC: generational (gen 0, 1, 2).  Only needed for cycles.
       gc.freeze() before fork() to prevent CoW from GC traversal.

    5. SMALL INT CACHE: -5 to 256.  STRING INTERNING: identifiers.
       `a is b` is True for cached objects (same memory address).

    6. pymalloc: objects ≤ 512 bytes.  Arenas → Pools → Blocks.
       Objects > 512 bytes go to raw malloc.

    7. FREE-THREADED PYTHON (3.13+): biased refcounting, deferred
       refcounting, per-object locks, mimalloc replaces pymalloc.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Memory Management (C API) — pymalloc, arenas, pools, and the
#   raw/object allocators
#   https://docs.python.org/3/c-api/memory.html
# - Python docs: gc module — the cyclic garbage collector and stop-the-world
#   pauses
#   https://docs.python.org/3/library/gc.html
# - Python Wiki: TimeComplexity — list/dict/set operation costs and amortized
#   growth
#   https://wiki.python.org/moin/TimeComplexity
# =============================================================================
