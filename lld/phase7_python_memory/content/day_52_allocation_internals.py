"""
=============================================================================
MODULE 4: Python Memory Allocation Internals
=============================================================================

GOAL: Understand how CPython allocates, manages, and reclaims memory at every
      layer — from the OS up to per-type free lists.  This knowledge surfaces
      in senior/staff interviews when asked "Why doesn't Python release memory
      back to the OS?" or "How does pymalloc work?"

TARGET AUDIENCE: Java developers who already know JVM heap/GC and want the
                 CPython mental model.

=============================================================================
TABLE OF CONTENTS
=============================================================================
  1. Memory Allocator Hierarchy (4-layer diagram)
  2. pymalloc — Python's Small-Object Allocator
     2a. Arena → Pool → Block
     2b. Size Classes (8-byte increments)
     2c. Allocation Step-by-Step
     2d. Free Lists inside Pools
     2e. Pool States (full / used / empty)
  3. Arena Management & Fragmentation
  4. Large Object Allocation (> 512 bytes)
  5. Object-Specific Allocators & Free Lists
     5a. int (small-int cache)
     5b. float (free list)
     5c. list (over-allocation)
     5d. dict (hash table internals)
     5e. tuple (free list)
  6. Java vs Python Memory Comparison
  7. sys.getsizeof() — Measuring Real Costs
  8. PYTHONMALLOC and Debugging Allocators
  9. Full Working Demos


=============================================================================
1. MEMORY ALLOCATOR HIERARCHY
=============================================================================

CPython's allocators form a strict 4-layer stack.  Every Python object
allocation eventually bottoms out at the OS.

    ┌──────────────────────────────────────────────────────────────┐
    │  LAYER 3 — Object-specific allocators                       │
    │  int, float, list, dict, tuple, …                           │
    │  Each type may maintain its own free-list or cache.          │
    ├──────────────────────────────────────────────────────────────┤
    │  LAYER 2 — Python object allocator  (pymalloc)              │
    │  Handles allocations ≤ 512 bytes.                           │
    │  Arena → Pool → Block hierarchy.                            │
    ├──────────────────────────────────────────────────────────────┤
    │  LAYER 1 — Python raw memory allocator  (PyMem_*)           │
    │  Thin wrapper over Layer 0 that adds bookkeeping /          │
    │  debugging hooks (GIL must be held for PyMem_*).            │
    ├──────────────────────────────────────────────────────────────┤
    │  LAYER 0 — OS / C library allocator                         │
    │  malloc() / free() / realloc()  (or mmap on some OSes)      │
    └──────────────────────────────────────────────────────────────┘

When you do  x = [1, 2, 3]:
  1. Layer 3 (list allocator) decides it needs a list struct + backing array.
  2. Layer 2 (pymalloc) services the small allocation.
  3. If pymalloc doesn't have space, it asks Layer 1 → Layer 0 for a new arena.


=============================================================================
2. pymalloc — Python's Small-Object Allocator
=============================================================================

=== 2a. Arena → Pool → Block ===

Arena (256 KB)
  ├── Pool 0  (4 KB — manages one size class)
  │     ├── Block 0  (e.g. 32 bytes)
  │     ├── Block 1
  │     └── …
  ├── Pool 1  (4 KB — may manage a different size class)
  │     └── …
  └── … up to 64 pools per arena  (256 KB / 4 KB = 64)

ARENA
  - 256 KB chunk obtained from the OS via mmap (Unix) or VirtualAlloc (Win).
  - The fundamental unit of memory that Python asks the OS for.
  - CPython tracks all arenas in a sorted list by "number of free pools."

POOL
  - 4 KB page aligned within an arena.
  - Each pool is dedicated to ONE size class (e.g., all 32-byte blocks).
  - Holds as many blocks as fit: 4096 / block_size.
  - Has a header with: size class index, free-block pointer, next/prev pool.

BLOCK
  - The actual chunk returned to the caller.
  - Size is one of the 64 size classes: 8, 16, 24, 32, … 512 bytes.
  - Free blocks form a singly-linked list inside the pool.

=== 2b. Size Classes (8-byte increments) ===

  Requested size (bytes)  →  Size class index  →  Block size (bytes)
  ─────────────────────────────────────────────────────────────────
        1  -   8                  0                     8
        9  -  16                  1                    16
       17  -  24                  2                    24
       25  -  32                  3                    32
            …                    …                     …
      505  - 512                 63                   512
  ─────────────────────────────────────────────────────────────────

  Formula:  size_class_index = (requested_size - 1) // 8
            block_size       = (size_class_index + 1) * 8

  Total: 64 size classes.  Any allocation over 512 bytes bypasses pymalloc
  and goes directly to the OS malloc (Layer 0).

=== 2c. Allocation Step-by-Step ===

  REQUEST: allocate N bytes (N ≤ 512)

  Step 1 — Determine size class
           idx = (N - 1) // 8
           This maps to block_size = (idx + 1) * 8.

  Step 2 — Look up the "used pools" list for that size class
           pymalloc keeps an array of 64 pool-list heads (one per class).
           The list contains pools that have at least one free block.

  Step 3 — Pop the first free block from the head pool
           The pool's freeblock pointer gives the next available block.
           freeblock is updated to point to the NEXT free block
           (stored inside the free block itself — intrusive linked list).

  Step 4 — If the pool has no more free blocks
           Move the pool from the "used" list to the "full" list.

  Step 5 — If no pool exists for this size class
           a) Take an empty pool from the current arena.
           b) Initialize it for the requested size class.
           c) If no arena has empty pools → allocate a new 256 KB arena.
           d) Add pool to the "used" list, return its first block.

=== 2d. Free Lists inside Pools ===

  When a block is freed (object deallocated):
    1. The block is added to the front of the pool's free-block list.
    2. If the pool was "full", it moves back to "used" (it has a free block).
    3. If the pool is now completely empty (all blocks free):
       → Pool moves to the arena's "empty pools" list.
       → If ALL pools in the arena are empty → arena is freed to OS.

  The free-block list is "intrusive": the pointer to the next free block
  is stored INSIDE the free block's memory.  No extra metadata needed.

  ┌─────────┐     ┌─────────┐     ┌─────────┐
  │ Block A  │────→│ Block D  │────→│ Block G  │────→ NULL
  │ (free)   │     │ (free)   │     │ (free)   │
  └─────────┘     └─────────┘     └─────────┘
  ^ freeblock pointer

=== 2e. Pool States ===

  ┌────────┐   free block   ┌────────┐   all blocks free   ┌────────┐
  │  FULL  │ ─────────────→ │  USED  │ ──────────────────→ │ EMPTY  │
  └────────┘   returned     └────────┘                      └────────┘
       ↑                         │
       └─────────────────────────┘
         all blocks allocated

  FULL  — Every block in the pool is allocated. Pool not on any free list.
  USED  — At least one block free, at least one allocated. On the "usedpools"
           list for its size class.
  EMPTY — All blocks are free.  Pool is available to be reassigned to any
           size class (or the arena may be released if all its pools empty).


=============================================================================
3. ARENA MANAGEMENT & FRAGMENTATION
=============================================================================

- Arenas are kept in a list sorted by ascending number of free pools.
  This heuristic prefers filling up nearly-full arenas first, so that
  nearly-empty arenas have a chance to become fully empty and be freed.

- An arena is freed back to the OS ONLY when every pool in it is empty.
  A single live object in any pool keeps the entire 256 KB arena alive.

  FRAGMENTATION EXAMPLE:
    You create 1 million small objects  → many arenas allocated.
    You delete 999,999 of them.
    If the surviving object is spread across arenas, ALL those arenas stay.
    Python's memory usage stays high even though the objects are gone.

  THIS IS THE #1 REASON "Python doesn't release memory":
    - pymalloc CAN release arenas, but only if they are 100% empty.
    - The OS-level RSS (Resident Set Size) doesn't shrink until arenas free.

  Java comparison: JVM GC compacts the heap (copies live objects together),
  which eliminates fragmentation.  CPython never moves objects (too many
  raw C pointers), so it cannot compact.


=============================================================================
4. LARGE OBJECT ALLOCATION (> 512 BYTES)
=============================================================================

- Anything larger than 512 bytes bypasses pymalloc entirely.
- The request goes directly to PyMem_Malloc → C malloc → OS.
- This includes large strings, large byte arrays, big list backing arrays, etc.
- These ARE released back to the OS when freed (the C free() returns them).
- So memory from large objects DOES shrink — it's the small objects that
  cause the "memory doesn't go down" problem.


=============================================================================
5. OBJECT-SPECIFIC ALLOCATORS & FREE LISTS
=============================================================================

On top of pymalloc, many built-in types maintain their own caches to avoid
hitting the allocator on every create/destroy cycle.
"""

import sys
import gc
import ctypes
import struct
import platform

# ───────────────────────────────────────────────────────────────────────────
# 5a. Small-Integer Cache (-5 to 256)
# ───────────────────────────────────────────────────────────────────────────

def demo_small_int_cache():
    """
    CPython pre-allocates int objects for -5 through 256 at startup.
    Any integer in that range returns the SAME object — no allocation.

    Java parallel: Integer.valueOf() caches -128 to 127 (IntegerCache).
    Python's range is wider: -5 to 256.
    """
    print("=" * 70)
    print("DEMO: Small Integer Cache (-5 to 256)")
    print("=" * 70)

    a = 256
    b = 256
    print(f"a = 256, b = 256")
    print(f"  a is b  → {a is b}   (id(a)={id(a)}, id(b)={id(b)})")

    c = 257
    d = 257
    print(f"c = 257, d = 257")
    print(f"  c is d  → {c is d}   (id(c)={id(c)}, id(d)={id(d)})")

    e = -5
    f = -5
    print(f"e = -5, f = -5")
    print(f"  e is f  → {e is f}   (id(e)={id(e)}, id(f)={id(f)})")

    g = -6
    h = -6
    print(f"g = -6, h = -6")
    print(f"  g is h  → {g is h}   (id(g)={id(g)}, id(h)={id(h)})")

    print("\nSmall-int cache range boundaries:")
    for val in [-6, -5, 0, 256, 257]:
        x = val
        y = val
        result = x is y
        tag = "CACHED" if result else "NOT cached"
        print(f"  {val:>4}  →  is-same-object: {result}  ({tag})")
    print()


# ───────────────────────────────────────────────────────────────────────────
# 5b. Float Free List
# ───────────────────────────────────────────────────────────────────────────

def demo_float_free_list():
    """
    CPython keeps a free list of up to 100 float objects.  When a float
    is deallocated, its memory goes onto this free list instead of being
    returned to pymalloc.  The next float allocation reuses it.

    This makes rapid create/destroy cycles (e.g., numeric loops) fast.
    """
    print("=" * 70)
    print("DEMO: Float Free List Reuse")
    print("=" * 70)

    x = 3.14
    addr_x = id(x)
    print(f"x = 3.14  →  id = {addr_x}")

    del x
    y = 2.72
    addr_y = id(y)
    print(f"del x; y = 2.72  →  id = {addr_y}")
    print(f"  Same memory reused: {addr_x == addr_y}")
    print(f"  (Float went to free list on del, then reused on next alloc)")
    print()


# ───────────────────────────────────────────────────────────────────────────
# 5c. List Over-Allocation Strategy
# ───────────────────────────────────────────────────────────────────────────

def demo_list_over_allocation():
    """
    list.append() doesn't realloc on every call.  Python over-allocates
    the backing array to amortize the cost.

    Growth pattern: 0, 4, 8, 16, 24, 32, 40, 52, 64, 76, …
    Roughly 12.5% extra each time (after the initial jumps).

    Java parallel: ArrayList starts at 10, grows by 50%.
    Python is more conservative (12.5%) but starts at 0.
    """
    print("=" * 70)
    print("DEMO: List Over-Allocation (Growth Pattern)")
    print("=" * 70)

    lst = []
    last_size = sys.getsizeof(lst)
    print(f"{'Length':>8} {'getsizeof':>12} {'Allocated slots (est)':>24}")
    print("-" * 50)
    print(f"{'0':>8} {last_size:>12} {'0':>24}")

    ptr_size = struct.calcsize("P")
    base_size = sys.getsizeof([])

    for i in range(80):
        lst.append(i)
        current_size = sys.getsizeof(lst)
        if current_size != last_size:
            allocated_slots = (current_size - base_size) // ptr_size
            print(f"{len(lst):>8} {current_size:>12} {allocated_slots:>24}")
            last_size = current_size
    print()


# ───────────────────────────────────────────────────────────────────────────
# 5d. Dict Internals — Hash Table with Open Addressing
# ───────────────────────────────────────────────────────────────────────────

def demo_dict_internals():
    """
    Python dict uses a hash table with open addressing (not chaining).
    - Initial capacity: 8 (for non-empty dicts).
    - Load factor threshold: 2/3 (resize when > 66% full).
    - Resize: capacity doubles (for small dicts) or grows by 4x.
    - Since Python 3.6: insertion-ordered (compact dict).

    Memory layout (CPython 3.6+):
      - A "sparse" hash table of indices (1-byte, 2-byte, or 4-byte each).
      - A "dense" array of (hash, key, value) entries.
      This compact layout saves ~25% memory vs the old approach.

    Java parallel: HashMap uses chaining with linked list / red-black tree.
    Python uses open addressing with perturbation-based probing.
    """
    print("=" * 70)
    print("DEMO: Dict Size Growth Pattern")
    print("=" * 70)

    d = {}
    last_size = sys.getsizeof(d)
    print(f"{'# keys':>8} {'getsizeof':>12} {'delta':>10}")
    print("-" * 35)
    print(f"{'0':>8} {last_size:>12} {'—':>10}")

    for i in range(120):
        d[i] = i
        current_size = sys.getsizeof(d)
        if current_size != last_size:
            delta = current_size - last_size
            print(f"{len(d):>8} {current_size:>12} {'+' + str(delta):>10}")
            last_size = current_size
    print()


# ───────────────────────────────────────────────────────────────────────────
# 5e. Tuple Free List
# ───────────────────────────────────────────────────────────────────────────

def demo_tuple_free_list():
    """
    CPython caches tuples of length 0-19 in per-length free lists
    (up to 2000 tuples per length).

    The empty tuple () is a singleton — there is only one in the process.

    This makes common patterns like returning (key, value) pairs very fast.
    """
    print("=" * 70)
    print("DEMO: Tuple Free List & Singleton Empty Tuple")
    print("=" * 70)

    t1 = ()
    t2 = ()
    print(f"() is ()  →  {t1 is t2}  (empty tuple is singleton)")

    a = (1, 2)
    addr_a = id(a)
    del a
    b = (3, 4)
    addr_b = id(b)
    print(f"del (1,2); create (3,4)  →  same id: {addr_a == addr_b}")
    print(f"  (length-2 tuple memory reused from free list)")

    print("\nTuple sizes by length:")
    for n in range(11):
        t = tuple(range(n))
        print(f"  tuple(range({n:>2}))  →  {sys.getsizeof(t):>4} bytes")
    print()


"""
=============================================================================
6. JAVA vs PYTHON MEMORY COMPARISON
=============================================================================

┌─────────────────────┬──────────────────────────┬────────────────────────────┐
│ Aspect              │ Java (JVM)               │ Python (CPython)           │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Heap structure      │ Young Gen (Eden+Survivor)│ Arenas (256KB)             │
│                     │ + Old Gen + Metaspace    │ → Pools (4KB)              │
│                     │                          │ → Blocks (8-512B)          │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Small object alloc  │ Bump pointer in Eden     │ pymalloc free-list lookup  │
│                     │ (extremely fast)         │ (very fast, ~O(1))         │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ GC compaction       │ YES — live objects are   │ NO — objects never move    │
│                     │ copied/compacted         │ (C pointers prevent it)    │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Memory release      │ GC returns pages to OS   │ Only when full arenas are  │
│                     │ (with G1/ZGC)            │ empty (fragmentation!)     │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Object header       │ 12-16 bytes (mark word + │ 16 bytes (refcount +       │
│                     │ klass pointer)           │ type pointer) on 64-bit    │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ int memory          │ 4 bytes (primitive)      │ 28 bytes (PyObject)        │
│                     │ 16 bytes (Integer box)   │                            │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Per-type caches     │ IntegerCache (-128..127) │ Small-int (-5..256),       │
│                     │ String pool              │ float free list,           │
│                     │                          │ tuple free list            │
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Fragmentation       │ Low (compaction)         │ Can be high (no compaction)│
├─────────────────────┼──────────────────────────┼────────────────────────────┤
│ Debug allocator     │ -XX:NativeMemoryTracking │ PYTHONMALLOC=debug         │
│                     │ jcmd VM.native_memory    │ tracemalloc module         │
└─────────────────────┴──────────────────────────┴────────────────────────────┘
"""


# ───────────────────────────────────────────────────────────────────────────
# 7. sys.getsizeof() — Measuring Real Costs
# ───────────────────────────────────────────────────────────────────────────

def demo_getsizeof():
    """
    sys.getsizeof(obj) returns the size of the object in bytes, including
    the object header (refcount + type pointer = 16 bytes on 64-bit).

    IMPORTANT: getsizeof is SHALLOW — for a list, it reports the size of
    the list struct + pointer array, NOT the objects pointed to.

    For deep/recursive size, you need a manual traversal.
    """
    print("=" * 70)
    print("DEMO: sys.getsizeof() for Common Types")
    print("=" * 70)

    objects = {
        "int(0)": 0,
        "int(1)": 1,
        "int(2**30)": 2**30,
        "int(2**60)": 2**60,
        "int(2**120)": 2**120,
        "float(0.0)": 0.0,
        "float(3.14)": 3.14,
        "complex(1,2)": complex(1, 2),
        "True": True,
        "None": None,
        "''": "",
        "'hello'": "hello",
        "'a'*100": "a" * 100,
        "b''": b"",
        "b'hello'": b"hello",
        "()": (),
        "(1,2,3)": (1, 2, 3),
        "[]": [],
        "[1,2,3]": [1, 2, 3],
        "{}": {},
        "{1:1, 2:2, 3:3}": {1: 1, 2: 2, 3: 3},
        "set()": set(),
        "{1,2,3}": {1, 2, 3},
        "frozenset()": frozenset(),
        "object()": object(),
    }

    print(f"{'Expression':>25}  {'type':>15}  {'getsizeof':>10}")
    print("-" * 55)
    for label, obj in objects.items():
        print(f"{label:>25}  {type(obj).__name__:>15}  {sys.getsizeof(obj):>10}")

    print("\n--- Shallow vs Deep example ---")
    inner = [1, 2, 3, 4, 5]
    outer = [inner, inner, inner]
    shallow = sys.getsizeof(outer)
    deep = sys.getsizeof(outer) + sum(sys.getsizeof(item) for item in outer)
    print(f"outer = [inner, inner, inner]  where inner = [1,2,3,4,5]")
    print(f"  Shallow getsizeof(outer): {shallow} bytes (just the 3 pointers)")
    print(f"  Deep (outer + elements):   {deep} bytes  (counts inner 3x!)")
    print(f"  True deep (deduplicated):  {sys.getsizeof(outer) + sys.getsizeof(inner)} bytes")
    print()


# ───────────────────────────────────────────────────────────────────────────
# 8. PYTHONMALLOC and Debug Allocators
# ───────────────────────────────────────────────────────────────────────────

def demo_debug_info():
    """
    PYTHONMALLOC environment variable controls which allocator CPython uses:

      PYTHONMALLOC=debug     → Adds padding + canary bytes around allocations
                                to detect buffer overflows / use-after-free.
      PYTHONMALLOC=malloc    → Bypass pymalloc, use raw C malloc for everything.
                                Useful with Valgrind / AddressSanitizer.
      PYTHONMALLOC=pymalloc  → Default pymalloc (the default in release builds).

    Python also provides sys._debugmallocstats() which dumps pymalloc
    internal statistics (arenas, pools, blocks) to stderr.

    For production profiling, use the `tracemalloc` module instead.
    """
    print("=" * 70)
    print("DEMO: Memory Debug Utilities")
    print("=" * 70)

    print(f"Python version: {sys.version}")
    print(f"Platform:       {platform.platform()}")
    print(f"Pointer size:   {struct.calcsize('P')} bytes")
    print(f"Max int (ssize): {sys.maxsize}")

    print("\n--- Object header sizes ---")
    obj = object()
    print(f"  object():  {sys.getsizeof(obj)} bytes  (refcount + type ptr + ...)")

    print(f"\n--- sys.getallocatedblocks() ---")
    blocks = sys.getallocatedblocks()
    print(f"  Currently allocated blocks: {blocks:,}")
    print()


# ───────────────────────────────────────────────────────────────────────────
# 9. Demonstrating Arena/Pool concepts with memory address analysis
# ───────────────────────────────────────────────────────────────────────────

def demo_allocation_locality():
    """
    Objects allocated together tend to live in the same pool/arena.
    We can observe this by checking how close their memory addresses are.
    """
    print("=" * 70)
    print("DEMO: Allocation Locality (Same Pool / Arena)")
    print("=" * 70)

    ints_batch = [object() for _ in range(20)]
    addresses = [id(obj) for obj in ints_batch]

    print("Memory addresses of 20 consecutive object() allocations:")
    for i, addr in enumerate(addresses):
        delta = addr - addresses[0]
        print(f"  obj[{i:>2}]  addr=0x{addr:016x}  delta={delta:>8} bytes")

    diffs = [addresses[i+1] - addresses[i] for i in range(len(addresses) - 1)]
    print(f"\n  Address deltas (between consecutive): {diffs}")
    print(f"  All same stride: {len(set(diffs)) == 1}")
    if diffs:
        print(f"  Block size used:  {abs(diffs[0])} bytes (= size class for object())")
    print()


def demo_size_class_calculation():
    """
    Replicating the pymalloc size class calculation in pure Python.
    """
    print("=" * 70)
    print("DEMO: pymalloc Size Class Calculation")
    print("=" * 70)

    SMALL_REQUEST_THRESHOLD = 512
    ALIGNMENT = 8

    print(f"{'Requested':>12} {'Class Idx':>12} {'Block Size':>12} {'Blocks/Pool':>14}")
    print("-" * 55)

    for req in [1, 8, 9, 16, 17, 24, 28, 32, 48, 64, 100, 128, 256, 500, 512]:
        if req > SMALL_REQUEST_THRESHOLD:
            print(f"{req:>12} {'→ malloc':>12} {'N/A':>12} {'N/A':>14}")
        else:
            idx = (req - 1) // ALIGNMENT
            block_size = (idx + 1) * ALIGNMENT
            blocks_per_pool = 4096 // block_size
            print(f"{req:>12} {idx:>12} {block_size:>12} {blocks_per_pool:>14}")
    print()


def demo_fragmentation_simulation():
    """
    Simulates memory fragmentation: allocate many objects, free most,
    observe that sys.getallocatedblocks doesn't drop proportionally.
    """
    print("=" * 70)
    print("DEMO: Memory Fragmentation Simulation")
    print("=" * 70)

    gc.collect()
    baseline = sys.getallocatedblocks()
    print(f"  Baseline allocated blocks:     {baseline:>10,}")

    objects = [bytearray(64) for _ in range(50_000)]
    after_alloc = sys.getallocatedblocks()
    print(f"  After creating 50K bytearrays: {after_alloc:>10,}")

    for i in range(0, len(objects), 2):
        objects[i] = None
    gc.collect()
    after_free_half = sys.getallocatedblocks()
    print(f"  After freeing every other one: {after_free_half:>10,}")
    print(f"  Blocks freed:                  {after_alloc - after_free_half:>10,}")

    del objects
    gc.collect()
    after_free_all = sys.getallocatedblocks()
    print(f"  After freeing ALL:             {after_free_all:>10,}")
    print(f"  Blocks back to baseline?       {after_free_all <= baseline + 100}")
    print()
    print("  KEY INSIGHT: Freeing every-other object causes fragmentation.")
    print("  Arenas can't be released because each still has live objects.")
    print("  Only when we delete ALL objects do arenas become fully empty.")
    print()


# ═══════════════════════════════════════════════════════════════════════════
# MAIN — Run all demos
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    demo_small_int_cache()
    demo_float_free_list()
    demo_list_over_allocation()
    demo_dict_internals()
    demo_tuple_free_list()
    demo_getsizeof()
    demo_debug_info()
    demo_allocation_locality()
    demo_size_class_calculation()
    demo_fragmentation_simulation()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python C-API: Memory management — the pymalloc allocator — arenas,
#   pools, and blocks under the hood —
#   https://docs.python.org/3/c-api/memory.html
# - Python C-API: Object structures — the per-object fixed overhead
#   (refcount + type pointer) you pay on the heap —
#   https://docs.python.org/3/c-api/structures.html
# - Python docs: sys.getsizeof — measuring the real allocation footprint of
#   individual objects —
#   https://docs.python.org/3/library/sys.html#sys.getsizeof
# =============================================================================
