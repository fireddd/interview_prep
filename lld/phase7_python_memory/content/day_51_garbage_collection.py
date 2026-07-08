"""
=============================================================================
MODULE 3: Python's Generational Garbage Collector
=============================================================================

GOAL: Deeply understand Python's supplementary cycle-detecting GC — the
      generational design, threshold triggers, the gc module API, when
      to manually collect, performance implications, and comparison with
      Java's collectors (G1, ZGC, Shenandoah).

TARGET: Java developer preparing for Python internals interviews.

=============================================================================
WHY REFERENCE COUNTING ISN'T ENOUGH
=============================================================================

Reference counting handles 99% of memory management beautifully:
    - Object freed immediately when refcount → 0
    - Deterministic destruction
    - No "stop the world" pauses

But it CANNOT handle circular references:

    a → b → a   (refcount never reaches 0)

Python's GENERATIONAL GARBAGE COLLECTOR is the safety net.
It ONLY deals with cycles. Everything else is handled by ref counting.

=============================================================================
PYTHON GC ARCHITECTURE (ASCII DIAGRAM)
=============================================================================

    ┌─────────────────────────────────────────────────────────────┐
    │                    MEMORY MANAGEMENT                         │
    │                                                             │
    │   ┌─────────────────────────────────────────────────────┐   │
    │   │  REFERENCE COUNTING (primary, always active)        │   │
    │   │  • Every object has ob_refcnt                       │   │
    │   │  • Freed immediately at refcnt = 0                  │   │
    │   │  • Handles ~99% of deallocation                     │   │
    │   └─────────────────────────────────────────────────────┘   │
    │                        │                                    │
    │                  Cannot handle                               │
    │                  circular refs                                │
    │                        ▼                                    │
    │   ┌─────────────────────────────────────────────────────┐   │
    │   │  GENERATIONAL CYCLE GC (supplementary)              │   │
    │   │                                                     │   │
    │   │  Gen 0 (young)  ──collect frequently──►  Gen 1      │   │
    │   │  Gen 1 (middle) ──collect less often──►  Gen 2      │   │
    │   │  Gen 2 (old)    ──collect rarely──────►  freed      │   │
    │   │                                                     │   │
    │   │  Only tracks CONTAINER objects (list, dict, class)  │   │
    │   │  Ints, strings, floats are NEVER tracked by GC      │   │
    │   └─────────────────────────────────────────────────────┘   │
    └─────────────────────────────────────────────────────────────┘

KEY: The cycle GC only tracks objects that CAN contain references
     to other objects (containers). Immutable atoms like int, str,
     float, bytes can never form cycles, so they're excluded.
"""

import gc
import sys
import weakref
import time


"""
=============================================================================
1. THE THREE GENERATIONS
=============================================================================

Python's GC uses THREE generations (0, 1, 2):

    Generation 0 (Young):
        - All newly allocated container objects start here
        - Collected MOST frequently
        - Short-lived objects die here (most do!)

    Generation 1 (Middle):
        - Objects that survived a Gen 0 collection
        - Collected less frequently
        - Medium-lived objects

    Generation 2 (Old):
        - Objects that survived a Gen 1 collection
        - Collected RARELY
        - Long-lived objects (module globals, class definitions, etc.)

HYPOTHESIS: Most objects die young (generational hypothesis).
This is true in almost all programs, making generational GC very efficient.

JAVA COMPARISON:
    Java G1 GC:  Young (Eden + Survivor) → Old → Humongous
    Python GC:   Gen 0 → Gen 1 → Gen 2
    Similar idea, but Java is much more sophisticated (compaction,
    concurrent marking, pause-time goals, etc.)
"""


def demo_three_generations():
    """Show the three generations and their object counts."""
    print("=" * 70)
    print("DEMO: The Three Generations")
    print("=" * 70)

    gc.collect()

    count = gc.get_count()
    print(f"  gc.get_count() = {count}")
    print(f"    Gen 0: {count[0]} objects (young — collected frequently)")
    print(f"    Gen 1: {count[1]} objects (middle — collected less often)")
    print(f"    Gen 2: {count[2]} objects (old — collected rarely)")

    threshold = gc.get_threshold()
    print(f"\n  gc.get_threshold() = {threshold}")
    print(f"    Gen 0 threshold: {threshold[0]} "
          f"(collect when allocs - deallocs > {threshold[0]})")
    print(f"    Gen 1 threshold: {threshold[1]} "
          f"(collect Gen 1 every {threshold[1]} Gen 0 collections)")
    print(f"    Gen 2 threshold: {threshold[2]} "
          f"(collect Gen 2 every {threshold[2]} Gen 1 collections)")

    print(f"\n  HOW THRESHOLDS WORK:")
    print(f"  • Python tracks (allocations - deallocations) since last Gen 0 GC")
    print(f"  • When this count > 700 → Gen 0 collection runs")
    print(f"  • Every 10th Gen 0 collection → also runs Gen 1")
    print(f"  • Every 10th Gen 1 collection → also runs Gen 2")
    print(f"  • So Gen 2 runs ~every 100 Gen 0 collections")
    print()


"""
=============================================================================
2. gc MODULE — THE FULL API
=============================================================================

The gc module gives you control over the garbage collector:

    gc.get_count()        → (gen0_count, gen1_count, gen2_count)
    gc.get_threshold()    → (threshold0, threshold1, threshold2)
    gc.set_threshold(t0, t1, t2) → change collection frequency
    gc.collect(gen=2)     → force a collection, return # unreachable found
    gc.disable()          → disable automatic GC (ref counting still works!)
    gc.enable()           → re-enable automatic GC
    gc.isenabled()        → is automatic GC enabled?
    gc.get_referrers(obj) → list of objects that reference obj
    gc.get_referents(obj) → list of objects that obj references
    gc.is_tracked(obj)    → is this object tracked by GC?
    gc.garbage            → list of uncollectable objects
    gc.callbacks          → list of functions called on GC events
    gc.freeze()           → move all tracked objects to permanent gen (3.7+)
    gc.unfreeze()         → move permanent objects back to old gen (3.7+)
    gc.get_freeze_count() → number of frozen objects (3.7+)
"""


def demo_gc_module_basics():
    """Demonstrate the core gc module functions."""
    print("=" * 70)
    print("DEMO: gc Module — Core Functions")
    print("=" * 70)

    print(f"  gc.isenabled() = {gc.isenabled()}")
    print(f"  gc.get_threshold() = {gc.get_threshold()}")

    gc.collect()
    print(f"\n  After gc.collect():")
    print(f"  gc.get_count() = {gc.get_count()}")

    class Container:
        def __init__(self, name):
            self.name = name
            self.children = []

    print(f"\n  Checking what GC tracks:")
    c = Container("test")
    i = 42
    s = "hello"
    f = 3.14

    print(f"    Container (can have refs): gc.is_tracked = {gc.is_tracked(c)}")
    print(f"    int 42 (atomic):           gc.is_tracked = {gc.is_tracked(i)}")
    print(f"    str 'hello' (atomic):      gc.is_tracked = {gc.is_tracked(s)}")
    print(f"    float 3.14 (atomic):       gc.is_tracked = {gc.is_tracked(f)}")
    print(f"    list [1,2,3]:              gc.is_tracked = {gc.is_tracked([1,2,3])}")
    print(f"    dict {{}}:                  gc.is_tracked = {gc.is_tracked({})}")
    print(f"    tuple (1,2):               gc.is_tracked = {gc.is_tracked((1,2))}")

    print(f"\n  KEY: GC only tracks containers (objects that can reference others).")
    print(f"  Atomic types (int, str, float, bytes) can never form cycles.")
    print()


def demo_gc_referrers_referents():
    """Show gc.get_referrers() and gc.get_referents()."""
    print("=" * 70)
    print("DEMO: gc.get_referrers() and gc.get_referents()")
    print("=" * 70)

    target = [1, 2, 3]
    list_a = [target]
    dict_b = {"key": target}

    referrers = gc.get_referrers(target)
    print(f"  target = [1, 2, 3]")
    print(f"  list_a = [target]")
    print(f"  dict_b = {{'key': target}}")
    print(f"\n  gc.get_referrers(target) found {len(referrers)} referrers")
    for r in referrers:
        if isinstance(r, list) and r is not target:
            print(f"    → list: {r}")
        elif isinstance(r, dict) and "key" in r:
            print(f"    → dict with 'key'")

    class Graph:
        def __init__(self, name):
            self.name = name
            self.neighbors = []

    g = Graph("node_1")
    g.neighbors.append(Graph("node_2"))
    g.neighbors.append(Graph("node_3"))

    referents = gc.get_referents(g)
    print(f"\n  gc.get_referents(graph_node):")
    for ref in referents:
        if isinstance(ref, dict):
            print(f"    → __dict__: {ref}")
        elif isinstance(ref, type):
            print(f"    → type: {ref}")

    del list_a, dict_b
    print()


"""
=============================================================================
3. HOW CYCLE DETECTION WORKS
=============================================================================

Python's cycle detector uses a variant of "trial deletion":

    ALGORITHM (simplified):
    1. For each object in the generation being collected:
       - Make a copy of its refcount → gc_refs
    2. For each object, visit all objects it references:
       - Decrement their gc_refs by 1
    3. After this, objects with gc_refs > 0 are reachable from OUTSIDE
       the generation (they have external references)
    4. Objects with gc_refs == 0 are only referenced by other objects
       in the cycle → they are UNREACHABLE → free them!

    STEP BY STEP for cycle A → B → A:

    Before trial deletion:
        A: refcount=1, gc_refs=1
        B: refcount=1, gc_refs=1

    Subtract internal references:
        A references B → B.gc_refs -= 1 → B.gc_refs = 0
        B references A → A.gc_refs -= 1 → A.gc_refs = 0

    Both have gc_refs == 0 → unreachable! → FREE them.

    If there was an external ref to A (e.g., some variable points to A):
        A: refcount=2, gc_refs=2
        After subtracting B's ref: gc_refs = 1 (still > 0)
        A is reachable → keep it (and transitively, B too)
"""


def demo_cycle_detection():
    """Create cycles and watch GC detect and collect them."""
    print("=" * 70)
    print("DEMO: Cycle Detection in Action")
    print("=" * 70)

    gc.collect()
    gc.disable()

    class CycleNode:
        def __init__(self, name):
            self.name = name
            self.partner = None

        def __repr__(self):
            return f"CycleNode({self.name})"

    a = CycleNode("A")
    b = CycleNode("B")
    a.partner = b
    b.partner = a

    weak_a = weakref.ref(a)
    weak_b = weakref.ref(b)

    print(f"  Created cycle: A ↔ B")
    print(f"  weak_a alive: {weak_a() is not None}")
    print(f"  weak_b alive: {weak_b() is not None}")

    del a, b

    print(f"\n  After del a, b:")
    print(f"  weak_a alive: {weak_a() is not None}  (cycle keeps them alive)")
    print(f"  weak_b alive: {weak_b() is not None}")

    collected = gc.collect()
    print(f"\n  gc.collect() freed {collected} objects")
    print(f"  weak_a alive: {weak_a() is not None}  (cycle broken!)")
    print(f"  weak_b alive: {weak_b() is not None}")

    gc.enable()
    print()


"""
=============================================================================
4. THRESHOLD TRIGGERING AND GENERATIONAL PROMOTION
=============================================================================

Gen 0 collection is triggered when:
    (number of allocations) - (number of deallocations) > threshold[0]

Default threshold[0] = 700.

After Gen 0 collection:
    - Unreachable objects are freed
    - Surviving objects are PROMOTED to Gen 1

After threshold[1] (default 10) Gen 0 collections:
    - Gen 1 collection also runs
    - Survivors promoted to Gen 2

After threshold[2] (default 10) Gen 1 collections:
    - Gen 2 collection also runs (the "full" collection)
"""


def demo_threshold_and_promotion():
    """Show how objects move through generations."""
    print("=" * 70)
    print("DEMO: Threshold Triggering and Generational Promotion")
    print("=" * 70)

    gc.collect()
    gc.set_threshold(5, 2, 2)
    print(f"  Set thresholds to (5, 2, 2) for demo purposes")
    print(f"  (normally 700, 10, 10)")

    collected_events = []

    def gc_callback(phase, info):
        if phase == "start":
            collected_events.append(info.copy())

    gc.callbacks.append(gc_callback)

    print(f"\n  Creating objects to trigger collections:")
    for i in range(30):
        _ = {"idx": i}

    print(f"  Created 30 dict objects")
    print(f"  Collections triggered: {len(collected_events)}")
    for i, event in enumerate(collected_events[:5]):
        print(f"    Collection {i}: generation={event.get('generation', '?')}")
    if len(collected_events) > 5:
        print(f"    ... and {len(collected_events) - 5} more")

    gc.callbacks.remove(gc_callback)
    gc.set_threshold(700, 10, 10)
    print(f"\n  Restored default thresholds (700, 10, 10)")
    print()


"""
=============================================================================
5. gc.collect() — MANUAL COLLECTION
=============================================================================

gc.collect(generation=2) forces a garbage collection.

WHEN TO USE:
    - After bulk deletes (clear a large cache, drop large data structures)
    - Before memory-sensitive operations (loading large dataset)
    - In long-running daemons at idle points
    - After disabling GC for a performance-critical section

Returns: number of unreachable objects found and freed.
"""


def demo_manual_collection():
    """Show when and how to manually trigger gc.collect()."""
    print("=" * 70)
    print("DEMO: Manual gc.collect()")
    print("=" * 70)

    gc.collect()

    class HeavyObject:
        def __init__(self, idx):
            self.data = list(range(100))
            self.idx = idx

    print("  Creating 1000 circular-reference pairs...")
    pairs = []
    for i in range(1000):
        a = HeavyObject(i)
        b = HeavyObject(i)
        a.partner = b
        b.partner = a
        pairs.append((a, b))

    print(f"  gc.get_count() = {gc.get_count()}")

    del pairs
    print(f"\n  After del pairs:")
    print(f"  gc.get_count() = {gc.get_count()}")

    print(f"\n  Forcing gc.collect():")
    start = time.perf_counter()
    freed = gc.collect()
    elapsed = (time.perf_counter() - start) * 1000
    print(f"  Freed {freed} unreachable objects in {elapsed:.2f} ms")
    print(f"  gc.get_count() = {gc.get_count()}")
    print()


"""
=============================================================================
6. gc.disable() / gc.enable() — PERFORMANCE OPTIMIZATION
=============================================================================

Some high-performance Python applications DISABLE the cycle GC:

    Instagram (2017): Disabled GC, saved ~10% memory.
        - Their Django web workers were forked from a master process
        - GC was touching shared memory pages, causing copy-on-write
        - Disabling GC prevented unnecessary page copies

    IMPORTANT: Disabling GC does NOT disable reference counting!
    Objects are still freed immediately at refcount 0.
    You only lose cycle detection — circular refs will leak.

    SAFE TO DISABLE when:
        - Your code doesn't create circular references
        - You manually call gc.collect() at safe points
        - You're in a short-lived process (OS reclaims everything at exit)
"""


def demo_disable_gc():
    """Show the impact of disabling and re-enabling GC."""
    print("=" * 70)
    print("DEMO: Disabling GC for Performance")
    print("=" * 70)

    print(f"  gc.isenabled() = {gc.isenabled()}")

    gc.disable()
    print(f"  gc.disable()")
    print(f"  gc.isenabled() = {gc.isenabled()}")

    class NonCyclic:
        def __init__(self, val):
            self.val = val

        def __del__(self):
            pass

    print(f"\n  Non-cyclic objects still freed (ref counting works):")
    before = gc.get_count()

    for _ in range(100):
        obj = NonCyclic(42)
        del obj

    print(f"  100 create/delete cycles — ref counting handled it.")

    print(f"\n  But circular refs will LEAK without GC:")

    class LeakNode:
        def __init__(self, name):
            self.name = name
            self.ref = None

    leaks = []
    for i in range(10):
        a = LeakNode(f"leak_{i}")
        b = LeakNode(f"leak_{i}_partner")
        a.ref = b
        b.ref = a
        leaks.append(weakref.ref(a))

    del a, b

    alive = sum(1 for w in leaks if w() is not None)
    print(f"  Circular pairs created: 10")
    print(f"  Still alive after del: {alive}  ← LEAKED!")

    gc.enable()
    gc.collect()

    alive_after = sum(1 for w in leaks if w() is not None)
    print(f"\n  After gc.enable() + gc.collect():")
    print(f"  Still alive: {alive_after}  ← Freed!")
    print()


"""
=============================================================================
7. gc.freeze() — PERMANENT GENERATION (Python 3.7+)
=============================================================================

gc.freeze() moves ALL currently tracked objects into a "permanent"
generation that is NEVER collected.

USE CASE: After application startup, you have many long-lived objects
(class definitions, module globals, cached data). These objects will
almost certainly never be garbage. Moving them to permanent gen means:
    - GC doesn't waste time scanning them
    - Reduced GC pause time
    - Better for forked processes (copy-on-write friendly)

INSTAGRAM USE CASE:
    1. Master process starts, loads Django app → many objects created
    2. gc.freeze() → all startup objects become permanent
    3. Fork worker processes → they share the master's memory pages
    4. GC in workers won't touch frozen objects → no copy-on-write
"""


def demo_gc_freeze():
    """Demonstrate gc.freeze() for performance optimization."""
    print("=" * 70)
    print("DEMO: gc.freeze() — Permanent Generation (Python 3.7+)")
    print("=" * 70)

    gc.collect()

    print(f"  Before freeze:")
    print(f"    gc.get_count() = {gc.get_count()}")
    print(f"    gc.get_freeze_count() = {gc.get_freeze_count()}")

    gc.freeze()

    print(f"\n  After gc.freeze():")
    print(f"    gc.get_count() = {gc.get_count()}")
    print(f"    gc.get_freeze_count() = {gc.get_freeze_count()}")

    new_objects = [{"idx": i} for i in range(10)]
    print(f"\n  Created 10 new dicts after freeze:")
    print(f"    gc.get_count() = {gc.get_count()}")
    print(f"    Only NEW objects are in Gen 0 — frozen ones are exempt.")

    gc.unfreeze()
    print(f"\n  After gc.unfreeze():")
    print(f"    gc.get_count() = {gc.get_count()}")
    print(f"    gc.get_freeze_count() = {gc.get_freeze_count()}")

    del new_objects
    gc.collect()
    print()


"""
=============================================================================
8. UNCOLLECTABLE OBJECTS — THE __del__ PROBLEM
=============================================================================

PRE-PYTHON 3.4:
    If objects in a cycle have __del__ methods, the GC CANNOT safely
    collect them because:
    - It doesn't know which __del__ to call first
    - Calling __del__ on A might need B to still exist (and vice versa)
    - These objects were moved to gc.garbage (leaked!)

PYTHON 3.4+ (PEP 442 — Safe Object Finalization):
    The GC CAN now collect cycles with __del__ methods!
    - It uses a safe finalization protocol
    - __del__ is called, then the objects are freed
    - gc.garbage is usually empty now

STILL PROBLEMATIC:
    - Objects that resurrect themselves in __del__
    - Very complex __del__ interactions
"""


def demo_uncollectable():
    """Show the historical __del__ cycle problem and PEP 442 fix."""
    print("=" * 70)
    print("DEMO: Uncollectable Objects and PEP 442")
    print("=" * 70)

    gc.collect()

    del_called = {"A": False, "B": False}

    class CyclicWithDel:
        def __init__(self, name):
            self.name = name
            self.partner = None

        def __del__(self):
            del_called[self.name] = True

    a = CyclicWithDel("A")
    b = CyclicWithDel("B")
    a.partner = b
    b.partner = a
    weak_a = weakref.ref(a)
    weak_b = weakref.ref(b)

    del a, b

    print(f"  Created cycle: A ↔ B (both have __del__)")
    print(f"  del a, b — only external refs removed")

    gc.collect()

    print(f"\n  After gc.collect() (Python 3.4+ with PEP 442):")
    print(f"  A.__del__ called: {del_called['A']}")
    print(f"  B.__del__ called: {del_called['B']}")
    print(f"  A freed: {weak_a() is None}")
    print(f"  B freed: {weak_b() is None}")
    print(f"  gc.garbage: {gc.garbage}  (empty — PEP 442 handles it!)")

    print(f"\n  PRE-Python 3.4, these would have been in gc.garbage,")
    print(f"  leaked forever. PEP 442 made __del__ safe in cycles.")
    print()


"""
=============================================================================
9. gc.set_debug() — DEBUGGING GC
=============================================================================

gc.set_debug() enables verbose GC output:

    gc.DEBUG_STATS       — print stats after each collection
    gc.DEBUG_COLLECTABLE — print objects that can be collected
    gc.DEBUG_UNCOLLECTABLE — print uncollectable objects
    gc.DEBUG_SAVEALL     — save all objects to gc.garbage (don't free)
    gc.DEBUG_LEAK        — DEBUG_COLLECTABLE | DEBUG_SAVEALL
"""


def demo_gc_debug():
    """Show gc.set_debug() for debugging memory issues."""
    print("=" * 70)
    print("DEMO: gc.set_debug() — Debugging GC")
    print("=" * 70)

    old_flags = gc.get_debug()

    gc.set_debug(gc.DEBUG_STATS)
    print("  gc.set_debug(gc.DEBUG_STATS) — stats printed to stderr")
    print("  Triggering a collection:")

    for _ in range(5):
        a = {}
        b = {}
        a["ref"] = b
        b["ref"] = a
    del a, b

    gc.collect()

    gc.set_debug(old_flags)
    print("  Debug flags restored.\n")

    print("  DEBUG FLAGS REFERENCE:")
    print(f"    gc.DEBUG_STATS        = {gc.DEBUG_STATS}")
    print(f"    gc.DEBUG_COLLECTABLE  = {gc.DEBUG_COLLECTABLE}")
    print(f"    gc.DEBUG_UNCOLLECTABLE= {gc.DEBUG_UNCOLLECTABLE}")
    print(f"    gc.DEBUG_SAVEALL      = {gc.DEBUG_SAVEALL}")
    print(f"    gc.DEBUG_LEAK         = {gc.DEBUG_LEAK}")
    print()


"""
=============================================================================
10. GC CALLBACKS — MONITORING COLLECTION EVENTS
=============================================================================

gc.callbacks is a list of functions called before/after each collection.
Useful for monitoring, logging, or custom actions.
"""


def demo_gc_callbacks():
    """Show how to use gc.callbacks for monitoring."""
    print("=" * 70)
    print("DEMO: gc.callbacks — Monitoring Collections")
    print("=" * 70)

    events = []

    def my_callback(phase, info):
        events.append({
            "phase": phase,
            "generation": info.get("generation"),
            "collected": info.get("collected", 0),
            "uncollectable": info.get("uncollectable", 0),
        })

    gc.callbacks.append(my_callback)

    for _ in range(5):
        a = {}
        b = {}
        a["ref"] = b
        b["ref"] = a
    del a, b

    gc.collect()

    gc.callbacks.remove(my_callback)

    print(f"  Registered GC callback, triggered collection.")
    print(f"  Events captured: {len(events)}")
    for e in events:
        print(f"    phase={e['phase']:8s}  gen={e['generation']}  "
              f"collected={e['collected']}  uncollectable={e['uncollectable']}")
    print()


"""
=============================================================================
11. JAVA vs PYTHON GC — DETAILED COMPARISON
=============================================================================

┌──────────────────┬──────────────────────────┬──────────────────────────┐
│ Feature          │ Java                     │ Python (CPython)         │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Primary GC       │ Tracing (mark-sweep)     │ Reference counting       │
│ mechanism        │                          │                          │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Cycle handling   │ Built into tracing       │ Separate generational GC │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Generations      │ Young (Eden + Survivors) │ Gen 0, Gen 1, Gen 2     │
│                  │ Old, Humongous (G1)      │                          │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Compaction       │ Yes (G1, ZGC)            │ No (pymalloc arenas)     │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Concurrent       │ Yes (G1, ZGC, Shenandoah)│ No (stop-the-world)     │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Pause time       │ <10ms (ZGC goal)         │ Usually <100ms           │
│ goals            │                          │ (depends on heap size)   │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Manual trigger   │ System.gc() (hint only)  │ gc.collect() (guaranteed)│
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Disable GC       │ Not possible             │ gc.disable() (ref count  │
│                  │                          │ still works)             │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Finalizers       │ finalize() (deprecated)  │ __del__ (use caution)    │
│                  │ Cleaner (Java 9+)        │                          │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Deallocation     │ Batched (GC decides)     │ Immediate (refcnt=0)     │
│ timing           │                          │ or GC (cycles)           │
├──────────────────┼──────────────────────────┼──────────────────────────┤
│ Heap sizing      │ -Xmx, -Xms              │ No fixed heap size       │
│                  │                          │ (grows with OS malloc)   │
└──────────────────┴──────────────────────────┴──────────────────────────┘

JAVA GC COLLECTORS:
    Serial GC:     Single-threaded, stop-the-world. For small heaps.
    Parallel GC:   Multi-threaded young gen. Good throughput.
    G1 GC:         Region-based, concurrent. Default since Java 9.
    ZGC:           Ultra-low latency (<10ms pauses). Java 15+.
    Shenandoah:    Concurrent compaction. Low pause. OpenJDK.

PYTHON:
    Only ONE collector strategy. No choice. No tuning knobs like Java.
    But the simplicity is a feature — less to misconfigure.
"""


def demo_java_comparison():
    """Highlight Java vs Python GC differences with live demos."""
    print("=" * 70)
    print("DEMO: Java vs Python GC Comparison")
    print("=" * 70)

    print("\n  1. DETERMINISTIC vs NON-DETERMINISTIC DESTRUCTION:")
    print("     Python: del obj → freed IMMEDIATELY (refcount)")
    print("     Java:   obj = null → freed WHENEVER GC runs")

    print("\n  2. gc.collect() is GUARANTEED, System.gc() is a HINT:")
    freed = gc.collect()
    print(f"     gc.collect() → freed {freed} objects (guaranteed to run)")
    print(f"     System.gc() in Java → JVM may IGNORE the request!")

    print("\n  3. Python can DISABLE GC, Java CANNOT:")
    print(f"     gc.isenabled() = {gc.isenabled()}")
    print(f"     gc.disable() turns off cycle GC")
    print(f"     Ref counting still works — most objects still freed!")
    print(f"     Java: no equivalent — GC is always on")

    print("\n  4. Python has NO heap size limit (just OS memory):")
    print(f"     Java: -Xmx512m limits heap to 512MB")
    print(f"     Python: keeps allocating until OS says no (MemoryError)")

    print("\n  5. Python GC is MUCH simpler:")
    print(f"     Java: choose from 5+ collectors, dozens of tuning flags")
    print(f"     Python: one GC, three tunable thresholds, that's it")
    print()


"""
=============================================================================
12. PRACTICAL PATTERNS — WHEN TO USE WHAT
=============================================================================

1. AVOID CYCLES when possible:
   - Use weak references for back-references
   - Design unidirectional data flows

2. MANUALLY COLLECT after bulk operations:
   gc.collect()  # after clearing large caches, loading new data

3. DISABLE GC for performance-critical sections:
   gc.disable()
   # ... performance-sensitive code ...
   gc.enable()
   gc.collect()

4. FREEZE for long-running servers:
   # At startup, after loading all modules/configs:
   gc.freeze()
   # Now GC won't scan startup objects

5. MONITOR with callbacks:
   gc.callbacks.append(my_monitor)
"""


def demo_practical_patterns():
    """Show practical GC optimization patterns."""
    print("=" * 70)
    print("DEMO: Practical GC Patterns")
    print("=" * 70)

    print("\n  Pattern 1: Bulk operation with manual collect")
    print("  " + "-" * 50)

    gc.disable()
    large_data = []
    for i in range(10000):
        large_data.append({"idx": i, "data": list(range(10))})
    del large_data
    gc.enable()
    freed = gc.collect()
    print(f"  Created and deleted 10k dicts with GC disabled.")
    print(f"  Manual gc.collect() freed {freed} objects.")

    print("\n  Pattern 2: Monitoring GC pauses")
    print("  " + "-" * 50)

    pause_times = []

    def measure_gc(phase, info):
        if phase == "start":
            info["_start"] = time.perf_counter()
        elif phase == "stop":
            start = info.get("_start", time.perf_counter())
            elapsed_ms = (time.perf_counter() - start) * 1000
            pause_times.append(elapsed_ms)

    gc.callbacks.append(measure_gc)
    for _ in range(50):
        a, b = {}, {}
        a["r"], b["r"] = b, a
    del a, b
    gc.collect()
    gc.callbacks.remove(measure_gc)

    if pause_times:
        print(f"  GC pauses recorded: {len(pause_times)}")
        print(f"  Max pause: {max(pause_times):.3f} ms")
        print(f"  Avg pause: {sum(pause_times)/len(pause_times):.3f} ms")

    print("\n  Pattern 3: Avoid cycles with weakref")
    print("  " + "-" * 50)

    class Parent:
        def __init__(self, name):
            self.name = name
            self.children = []

        def add_child(self, child):
            self.children.append(child)
            child._parent_ref = weakref.ref(self)

    class Child:
        def __init__(self, name):
            self.name = name
            self._parent_ref = None

        @property
        def parent(self):
            if self._parent_ref:
                return self._parent_ref()
            return None

    p = Parent("root")
    c = Child("leaf")
    p.add_child(c)

    print(f"  Parent '{p.name}' → Child '{c.name}'")
    print(f"  Child.parent = '{c.parent.name}'  (via weakref — no cycle!)")
    print(f"  gc.is_tracked(c) = {gc.is_tracked(c)}")
    print(f"  No circular ref → ref counting alone handles cleanup.")
    print()


if __name__ == "__main__":
    demo_three_generations()
    demo_gc_module_basics()
    demo_gc_referrers_referents()
    demo_cycle_detection()
    demo_threshold_and_promotion()
    demo_manual_collection()
    demo_disable_gc()
    demo_gc_freeze()
    demo_uncollectable()
    demo_gc_debug()
    demo_gc_callbacks()
    demo_java_comparison()
    demo_practical_patterns()

    print("=" * 70)
    print("MODULE 3 SUMMARY")
    print("=" * 70)
    print("""
    1. Python's cycle GC supplements reference counting for circular refs.
    2. Three generations: Gen 0 (young), Gen 1 (middle), Gen 2 (old).
    3. Default thresholds: (700, 10, 10) — Gen 0 collects most often.
    4. gc.collect() forces collection, gc.disable()/enable() controls it.
    5. Only CONTAINER objects are tracked (list, dict, class instances).
    6. gc.get_referrers()/get_referents() for debugging reference graphs.
    7. gc.freeze() (3.7+) optimizes for forked server processes.
    8. PEP 442 (3.4+) made __del__ in cycles safe to collect.
    9. Java has much more sophisticated GC (G1, ZGC) but no ref counting.
    10. Practical: avoid cycles, use weakref, collect after bulk ops.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: gc module — the cycle-detecting collector API —
#   generations, thresholds, collect() —
#   https://docs.python.org/3/library/gc.html
# - Python devguide: Garbage collector internals — the generational cycle-
#   detection algorithm in CPython, step by step —
#   https://devguide.python.org/internals/garbage-collector/
# =============================================================================
