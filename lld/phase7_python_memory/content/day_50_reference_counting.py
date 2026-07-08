"""
=============================================================================
MODULE 2: Reference Counting — Python's Primary Garbage Collection
=============================================================================

GOAL: Deeply understand reference counting — how every PyObject tracks its
      own reference count, when it increments/decrements, how objects are
      freed immediately at refcount 0, and the fatal flaw: circular references.

TARGET: Java developer preparing for Python internals interviews.

=============================================================================
OVERVIEW
=============================================================================

Python's PRIMARY memory management mechanism is REFERENCE COUNTING.
Every single PyObject has an ob_refcnt field:

    typedef struct {
        Py_ssize_t ob_refcnt;    ← THIS FIELD
        PyTypeObject *ob_type;
    } PyObject;

RULE: When ob_refcnt reaches 0, the object is freed IMMEDIATELY.

This is FUNDAMENTALLY different from Java:
    Java:   No ref counting. GC runs periodically, traces reachable objects,
            frees unreachable ones. Objects may linger after last reference dies.
    Python: The MOMENT the last reference disappears, the object is freed.
            Deterministic. Predictable. Immediate.

BENEFIT:  Deterministic destruction — files close, locks release, etc.
PROBLEM:  Cannot detect circular references (A → B → A).
SOLUTION: Supplementary cycle-detecting GC (Module 3).
"""

import sys
import weakref
import ctypes


"""
=============================================================================
1. sys.getrefcount() — INSPECTING REFERENCE COUNTS
=============================================================================

sys.getrefcount(obj) returns the current reference count of an object.

IMPORTANT GOTCHA: The result is ALWAYS at least 2, because:
    1. Your variable holds one reference
    2. The function argument holds another reference (passed by reference)

So the "true" count is sys.getrefcount(obj) - 1.

For a more "raw" count, you can use ctypes to read ob_refcnt directly.
"""


def get_true_refcount(obj):
    """Get reference count without the +1 bias from the function call."""
    return ctypes.c_long.from_address(id(obj)).value


def demo_getrefcount():
    """Show how sys.getrefcount() works and the +1 bias."""
    print("=" * 70)
    print("DEMO: sys.getrefcount() — Inspecting Reference Counts")
    print("=" * 70)

    a = object()
    print(f"  a = object()")
    print(f"  sys.getrefcount(a) = {sys.getrefcount(a)}  "
          f"(1 for 'a' + 1 for function arg = 2)")

    b = a
    print(f"\n  b = a")
    print(f"  sys.getrefcount(a) = {sys.getrefcount(a)}  "
          f"(1 for 'a' + 1 for 'b' + 1 for arg = 3)")

    c = a
    print(f"\n  c = a")
    print(f"  sys.getrefcount(a) = {sys.getrefcount(a)}  "
          f"(a + b + c + arg = 4)")

    print(f"\n  Small ints have HUGE refcounts (cached, used everywhere):")
    print(f"  sys.getrefcount(1) = {sys.getrefcount(1)}")
    print(f"  sys.getrefcount(0) = {sys.getrefcount(0)}")
    print(f"  sys.getrefcount(None) = {sys.getrefcount(None)}")
    print()


"""
=============================================================================
2. WHEN REFERENCE COUNT INCREASES
=============================================================================

The ob_refcnt of an object increases when:

    1. ASSIGNMENT:          a = obj          (+1)
    2. ALIAS:               b = a            (+1)
    3. CONTAINER ADD:       my_list.append(obj)  (+1)
    4. FUNCTION ARGUMENT:   fn(obj)          (+1 during call)
    5. ATTRIBUTE SET:       self.x = obj     (+1)

Each of these creates a NEW reference (pointer) to the same object.
"""


def demo_refcount_increases():
    """Step-by-step demonstration of reference count increasing."""
    print("=" * 70)
    print("DEMO: When Reference Count Increases")
    print("=" * 70)

    class Tracked:
        pass

    obj = Tracked()
    print(f"  obj = Tracked()")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    alias = obj
    print(f"\n  alias = obj  (alias creation)")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    my_list = [obj]
    print(f"\n  my_list = [obj]  (added to container)")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    my_dict = {"key": obj}
    print(f"\n  my_dict = {{'key': obj}}  (added to dict)")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    my_tuple = (obj,)
    print(f"\n  my_tuple = (obj,)  (added to tuple)")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    my_set = set()
    print(f"\n  (Note: custom objects can be in sets if hashable)")
    print(f"  Current refcount = {sys.getrefcount(obj) - 1}")

    del alias
    del my_list
    del my_dict
    del my_tuple
    del my_set
    print(f"\n  After del alias, my_list, my_dict, my_tuple:")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")
    print()


"""
=============================================================================
3. WHEN REFERENCE COUNT DECREASES
=============================================================================

The ob_refcnt of an object decreases when:

    1. del STATEMENT:       del a            (-1)
    2. REASSIGNMENT:        a = other_obj    (-1 on old obj)
    3. SCOPE EXIT:          function returns (-1 for each local)
    4. CONTAINER REMOVE:    list.remove(obj) (-1)
    5. CONTAINER CLEARED:   list.clear()     (-1 for each element)
    6. CONTAINER DELETED:   del my_list      (-1 for each element)

When refcount hits 0: tp_dealloc is called → memory freed IMMEDIATELY.
"""


def demo_refcount_decreases():
    """Step-by-step demonstration of reference count decreasing."""
    print("=" * 70)
    print("DEMO: When Reference Count Decreases")
    print("=" * 70)

    class Tracked:
        def __del__(self):
            print("    → Tracked.__del__() called! Object being freed.")

    obj = Tracked()
    ref = weakref.ref(obj)
    alias1 = obj
    alias2 = obj
    my_list = [obj]

    print(f"  Setup: obj + alias1 + alias2 + list element")
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    print(f"\n  del alias1:")
    del alias1
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    print(f"\n  del alias2:")
    del alias2
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    print(f"\n  my_list.clear():")
    my_list.clear()
    print(f"  refcount = {sys.getrefcount(obj) - 1}")

    print(f"\n  del obj (last reference — object freed immediately!):")
    del obj
    print(f"  weakref alive? {ref() is not None}")
    print()


def demo_scope_exit_frees():
    """Show that objects are freed when function scope exits."""
    print("=" * 70)
    print("DEMO: Scope Exit Frees Objects")
    print("=" * 70)

    class ScopeDemo:
        def __init__(self, name):
            self.name = name
            print(f"    → {name} created")

        def __del__(self):
            print(f"    → {self.name} destroyed (refcount hit 0)")

    def create_and_discard():
        print("  Entering create_and_discard():")
        local_a = ScopeDemo("local_a")
        local_b = ScopeDemo("local_b")
        print("  Exiting create_and_discard() — locals go out of scope:")

    create_and_discard()
    print("  Back in caller — objects were freed when function returned!")
    print()


"""
=============================================================================
4. IMMEDIATE DEALLOCATION — REFCOUNT 0
=============================================================================

Unlike Java (where GC runs "sometime later"), Python frees objects the
INSTANT their reference count drops to 0. No waiting. No GC pause.

This is called DETERMINISTIC DESTRUCTION.

BENEFIT: You can rely on __del__, context managers, etc. for cleanup.
         File handles close when the file object refcount → 0.

    f = open("file.txt")  # file opened
    del f                  # refcount → 0, file CLOSED immediately
                           # In Java, you'd need try-with-resources
"""


def demo_immediate_deallocation():
    """Show that deallocation happens the moment refcount hits 0."""
    print("=" * 70)
    print("DEMO: Immediate Deallocation at Refcount 0")
    print("=" * 70)

    class Resource:
        def __init__(self, name):
            self.name = name
            print(f"  [+] Resource '{name}' ACQUIRED")

        def __del__(self):
            print(f"  [-] Resource '{self.name}' RELEASED (refcount hit 0)")

    print("  Creating resources:")
    r1 = Resource("database_conn")
    r2 = Resource("file_handle")
    r3 = Resource("network_socket")

    print(f"\n  Deleting r2 (immediate release):")
    del r2

    print(f"\n  Reassigning r1 (old object freed if no other refs):")
    r1 = Resource("new_connection")

    print(f"\n  Function exit will free r1 and r3:")


"""
=============================================================================
5. THE PROBLEM: CIRCULAR REFERENCES
=============================================================================

Reference counting CANNOT handle circular references:

    class Node:
        def __init__(self):
            self.ref = None

    a = Node()        # Node_A refcount = 1
    b = Node()        # Node_B refcount = 1
    a.ref = b         # Node_B refcount = 2
    b.ref = a         # Node_A refcount = 2

    del a             # Node_A refcount = 1 (b.ref still points to it)
    del b             # Node_B refcount = 1 (a.ref still points to it)

    # BOTH objects have refcount 1 — they'll NEVER be freed by ref counting!
    # This is a MEMORY LEAK without the cycle-detecting GC (Module 3).

    ┌──────────┐      ref      ┌──────────┐
    │  Node_A  │──────────────►│  Node_B  │
    │  rc = 1  │◄──────────────│  rc = 1  │
    └──────────┘      ref      └──────────┘

    Both refcounts are 1 because they reference EACH OTHER.
    del a and del b only removed the EXTERNAL references.
    The INTERNAL cross-references keep each other alive!
"""


def demo_circular_reference():
    """Create a circular reference and show the problem."""
    print("=" * 70)
    print("DEMO: Circular References — The Achilles' Heel of Ref Counting")
    print("=" * 70)

    import gc
    gc.disable()

    class Node:
        def __init__(self, name):
            self.name = name
            self.ref = None

        def __repr__(self):
            return f"Node({self.name})"

    a = Node("A")
    b = Node("B")

    weak_a = weakref.ref(a)
    weak_b = weakref.ref(b)

    print(f"  a = Node('A'), b = Node('B')")
    print(f"  refcount(a) = {sys.getrefcount(a) - 1}")
    print(f"  refcount(b) = {sys.getrefcount(b) - 1}")

    a.ref = b
    b.ref = a
    print(f"\n  a.ref = b, b.ref = a  (circular reference created!)")
    print(f"  refcount(a) = {sys.getrefcount(a) - 1}  (a + b.ref)")
    print(f"  refcount(b) = {sys.getrefcount(b) - 1}  (b + a.ref)")

    del a
    del b
    print(f"\n  del a, del b")
    print(f"  Node A still alive? {weak_a() is not None}  ← MEMORY LEAK!")
    print(f"  Node B still alive? {weak_b() is not None}  ← MEMORY LEAK!")
    print(f"  Both have refcount 1 from the circular ref. Ref counting")
    print(f"  alone can NEVER free these. We need the cycle GC (Module 3).")

    gc.enable()
    gc.collect()
    print(f"\n  After gc.collect():")
    print(f"  Node A still alive? {weak_a() is not None}  ← Freed by cycle GC!")
    print(f"  Node B still alive? {weak_b() is not None}  ← Freed by cycle GC!")
    print()


"""
=============================================================================
6. WEAK REFERENCES — REFERENCES THAT DON'T COUNT
=============================================================================

weakref.ref(obj) creates a reference that does NOT increment refcount.
When the object is freed, the weak reference returns None.

USE CASES:
    - Caches (don't keep objects alive just because they're cached)
    - Observer pattern (don't keep observers alive just because they're observed)
    - Parent-child trees (child has weak ref to parent to avoid cycles)

JAVA EQUIVALENT: java.lang.ref.WeakReference<T>
"""


def demo_weak_references():
    """Show how weak references don't prevent garbage collection."""
    print("=" * 70)
    print("DEMO: Weak References — Don't Keep Objects Alive")
    print("=" * 70)

    class ExpensiveObject:
        def __init__(self, data):
            self.data = data

        def __del__(self):
            print(f"    → ExpensiveObject({self.data}) freed!")

    obj = ExpensiveObject("important_data")
    strong = obj
    weak = weakref.ref(obj)

    print(f"  obj = ExpensiveObject('important_data')")
    print(f"  strong = obj")
    print(f"  weak = weakref.ref(obj)")
    print(f"  refcount = {sys.getrefcount(obj) - 1}  (obj + strong, "
          f"weak doesn't count!)")

    print(f"\n  weak() returns: {weak()}")
    print(f"  weak() is obj → {weak() is obj}")

    print(f"\n  del obj:")
    del obj
    print(f"  refcount of strong = {sys.getrefcount(strong) - 1}")

    print(f"\n  del strong (last strong ref gone):")
    del strong
    print(f"  weak() returns: {weak()}  ← None! Object was freed.")
    print()

    print("  WeakValueDictionary — cache that doesn't prevent GC:")
    cache = weakref.WeakValueDictionary()
    temp = ExpensiveObject("cached_item")
    cache["item1"] = temp
    print(f"  cache['item1'] = {cache.get('item1')}")
    del temp
    print(f"  After del temp: cache.get('item1') = {cache.get('item1')}")
    print()


"""
=============================================================================
7. __del__ — FINALIZER / DESTRUCTOR
=============================================================================

__del__ is called when an object's refcount hits 0 (or when cycle GC
collects it).

PITFALLS:
    1. NOT GUARANTEED to run (interpreter shutdown, uncollectable cycles)
    2. RESURRECTION: if __del__ creates a new reference, object stays alive
    3. ORDER: in cycles, __del__ call order is undefined
    4. EXCEPTIONS: exceptions in __del__ are suppressed (just a warning)

BEST PRACTICE: Use context managers (with statement) instead of __del__
               for resource cleanup. __del__ is a safety net, not primary.

JAVA COMPARISON:
    Java finalize() was deprecated in Java 9 for the same reasons.
    Java Cleaner / PhantomReference is the modern replacement.
    Python __del__ is more reliable (called immediately at refcount 0)
    but still has pitfalls with cycles.
"""


def demo_del_finalizer():
    """Show __del__ behavior, pitfalls, and resurrection."""
    print("=" * 70)
    print("DEMO: __del__ — Finalizer / Destructor Pitfalls")
    print("=" * 70)

    class WellBehaved:
        def __init__(self, name):
            self.name = name

        def __del__(self):
            print(f"    → WellBehaved({self.name}).__del__() called")

    print("  Normal __del__ — called immediately at refcount 0:")
    w = WellBehaved("test")
    del w

    print("\n  Resurrection problem:")

    risen_objects = []

    class Zombie:
        def __init__(self, name):
            self.name = name

        def __del__(self):
            print(f"    → Zombie({self.name}).__del__() called — RESURRECTING!")
            risen_objects.append(self)

    z = Zombie("undead")
    del z
    print(f"  risen_objects: {risen_objects}")
    print(f"  Object escaped destruction by adding itself to a list!")
    risen_objects.clear()

    print("\n  Exception in __del__ (suppressed, just a warning):")

    class BadDel:
        def __del__(self):
            raise RuntimeError("Oops in __del__!")

    print("  Creating and deleting BadDel (exception swallowed):")
    bd = BadDel()
    del bd
    print("  Execution continues — exception was suppressed.\n")


"""
=============================================================================
8. STEP-BY-STEP REFCOUNT TRACE
=============================================================================

Let's trace reference counts through a realistic scenario to build
deep intuition.
"""


def demo_refcount_trace():
    """Complete step-by-step reference count trace."""
    print("=" * 70)
    print("DEMO: Step-by-Step Reference Count Trace")
    print("=" * 70)

    class Item:
        def __init__(self, value):
            self.value = value
        def __repr__(self):
            return f"Item({self.value})"

    def show_rc(name, obj):
        rc = sys.getrefcount(obj) - 1
        print(f"  Step: {name:40s} → refcount = {rc}")

    print()
    item = Item(42)
    show_rc("item = Item(42)", item)

    alias = item
    show_rc("alias = item", item)

    container = [item, item, item]
    show_rc("[item, item, item]", item)

    del alias
    show_rc("del alias", item)

    container.pop()
    show_rc("container.pop()", item)

    container.clear()
    show_rc("container.clear()", item)

    def process(x):
        show_rc("inside process(x)", x)
        return x

    result = process(item)
    show_rc("after process() returns", item)

    del result
    show_rc("del result", item)

    print()
    print("  TRACE COMPLETE — notice how every operation is deterministic.")
    print("  This predictability is the #1 advantage of reference counting.")
    print()


"""
=============================================================================
9. JAVA COMPARISON — NO REFERENCE COUNTING IN JAVA
=============================================================================

JAVA:
    - Uses ONLY tracing garbage collection (mark-and-sweep variants)
    - G1 GC (default), ZGC (low latency), Shenandoah (concurrent)
    - Objects are freed "eventually" — not deterministic
    - finalize() was the closest to __del__, deprecated in Java 9
    - try-with-resources is the standard cleanup pattern

PYTHON:
    - Reference counting is PRIMARY (immediate, deterministic)
    - Cycle-detecting GC is SUPPLEMENTARY (for circular refs only)
    - __del__ works reliably for non-cyclic objects
    - Context managers (with) are preferred for resource cleanup

WHY JAVA DOESN'T USE REFERENCE COUNTING:
    1. Thread safety: every pointer assignment needs an atomic inc/dec
       (expensive on multi-threaded apps)
    2. Circular references: still need a tracing GC anyway
    3. Cache performance: updating refcounts causes cache line bouncing
    4. Fragmentation: immediate freeing causes fragmentation

WHY PYTHON CAN USE IT:
    1. GIL: single-threaded execution means no atomic operations needed
    2. Cycle GC supplements it for circular references
    3. Most objects are short-lived — freed immediately, very efficient
"""


def demo_java_comparison():
    """Highlight the Java vs Python GC strategy differences."""
    print("=" * 70)
    print("DEMO: Java vs Python — GC Strategy Comparison")
    print("=" * 70)

    print("""
  ┌───────────────────────┬─────────────────────┬──────────────────────┐
  │ Feature               │ Java                │ Python               │
  ├───────────────────────┼─────────────────────┼──────────────────────┤
  │ Primary GC            │ Tracing (mark-sweep)│ Reference counting   │
  │ Cycle detection       │ Built into tracing  │ Separate cycle GC    │
  │ Deallocation timing   │ Non-deterministic   │ Immediate (refcnt=0) │
  │ Finalizer             │ finalize() (dead)   │ __del__ (use caution)│
  │ Resource cleanup      │ try-with-resources  │ with statement       │
  │ Memory overhead       │ 12-16 byte header   │ 16+ byte header      │
  │ Thread safety cost    │ N/A (tracing)       │ GIL handles it       │
  └───────────────────────┴─────────────────────┴──────────────────────┘
    """)

    print("  DETERMINISTIC DESTRUCTION DEMO:")
    print("  Python closes files at refcount 0 — no need to wait for GC.")
    print()

    import tempfile
    import os

    class ManagedFile:
        def __init__(self, path):
            self.path = path
            self.file = open(path, 'w')
            print(f"    File opened: {os.path.basename(path)}")

        def write(self, data):
            self.file.write(data)

        def __del__(self):
            if hasattr(self, 'file') and not self.file.closed:
                self.file.close()
                print(f"    File closed by __del__: {os.path.basename(self.path)}")

    tmpfile = tempfile.NamedTemporaryFile(delete=False, suffix='.txt')
    tmpname = tmpfile.name
    tmpfile.close()

    mf = ManagedFile(tmpname)
    mf.write("hello")
    print("    Deleting mf — file closes immediately (deterministic):")
    del mf

    os.unlink(tmpname)
    print()


if __name__ == "__main__":
    demo_getrefcount()
    demo_refcount_increases()
    demo_refcount_decreases()
    demo_scope_exit_frees()
    demo_immediate_deallocation()
    demo_circular_reference()
    demo_weak_references()
    demo_del_finalizer()
    demo_refcount_trace()
    demo_java_comparison()

    print("=" * 70)
    print("MODULE 2 SUMMARY")
    print("=" * 70)
    print("""
    1. Every PyObject has ob_refcnt — the reference count.
    2. sys.getrefcount(obj) returns refcount (+1 for the function arg).
    3. Refcount INCREASES: assignment, aliasing, container add, fn arg.
    4. Refcount DECREASES: del, reassignment, scope exit, container remove.
    5. At refcount 0: object freed IMMEDIATELY (deterministic destruction).
    6. CIRCULAR REFERENCES defeat ref counting — A→B→A never reaches 0.
    7. Weak references (weakref.ref) don't increment refcount.
    8. __del__ is called at refcount 0, but has pitfalls (resurrection, cycles).
    9. Java uses ONLY tracing GC — no reference counting at all.
    10. Python's cycle GC (Module 3) handles what ref counting cannot.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python C-API: Reference counting — Py_INCREF/Py_DECREF, the ob_refcnt
#   field, and when objects are freed —
#   https://docs.python.org/3/c-api/refcounting.html
# - Python docs: sys.getrefcount — inspecting an object's live reference
#   count from Python —
#   https://docs.python.org/3/library/sys.html#sys.getrefcount
# - Python devguide: Garbage collector internals — how refcounting is the
#   primary collector and why cycles defeat it —
#   https://devguide.python.org/internals/garbage-collector/
# =============================================================================
