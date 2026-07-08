"""
=============================================================================
MODULE 1: Python's Memory Model — Everything You Need to Know
=============================================================================

GOAL: Understand how Python manages memory at the C level — PyObject structs,
      name bindings vs. boxes, stack vs. heap, identity vs. equality, integer
      caching, string interning, and how it all compares to Java.

TARGET: Java developer preparing for Python internals interviews.

=============================================================================
PYTHON MEMORY MODEL — BIG PICTURE (ASCII DIAGRAM)
=============================================================================

     STACK (per thread)                   HEAP (shared)
    ┌──────────────────┐           ┌──────────────────────────┐
    │ Frame: main()    │           │  ┌────────────────────┐  │
    │   name 'a' ──────┼──────────►│  │ PyObject (int 10)  │  │
    │   name 'b' ──────┼──────────►│  │  ob_refcnt = 2     │  │
    │                  │           │  │  ob_type → int      │  │
    ├──────────────────┤           │  │  ob_ival = 10       │  │
    │ Frame: foo()     │           │  └────────────────────┘  │
    │   name 'x' ──────┼────┐     │                          │
    │   name 'y' ──────┼──┐ │     │  ┌────────────────────┐  │
    └──────────────────┘  │ └────►│  │ PyObject (str)     │  │
                          │       │  │  ob_refcnt = 1     │  │
                          │       │  │  "hello"           │  │
                          │       │  └────────────────────┘  │
                          │       │                          │
                          │       │  ┌────────────────────┐  │
                          └──────►│  │ PyObject (list)    │  │
                                  │  │  ob_refcnt = 1     │  │
                                  │  │  [1, 2, 3]         │  │
                                  │  └────────────────────┘  │
                                  └──────────────────────────┘

    KEY INSIGHT: The stack holds only NAMES (pointers/references).
                 ALL actual objects live on the HEAP.
                 Even `a = 10` — the int 10 is a heap object!

=============================================================================
1. EVERYTHING IS AN OBJECT — PyObject Struct
=============================================================================

In CPython, every Python value is a C struct called PyObject:

    typedef struct {
        Py_ssize_t ob_refcnt;   // Reference count (for GC)
        PyTypeObject *ob_type;  // Pointer to the type object
    } PyObject;

For an integer (PyLongObject):
    struct {
        Py_ssize_t ob_refcnt;   // 8 bytes
        PyTypeObject *ob_type;  // 8 bytes
        Py_ssize_t ob_size;     // 8 bytes (number of digits)
        digit ob_digit[1];      // variable (the actual number)
    }

JAVA COMPARISON:
    Java int = 4 bytes (primitive, no overhead)
    Java Integer = ~16 bytes (object header 12 + padding)
    Python int = 28 bytes minimum (PyObject header + value)

This is WHY Python uses more memory than Java for numerics.
"""

import sys
import ctypes


def demo_everything_is_object():
    """Every value in Python is a full PyObject on the heap."""
    print("=" * 70)
    print("DEMO: Everything is an Object")
    print("=" * 70)

    values = [42, 3.14, "hello", True, None, [1, 2], (1, 2), {1: 2}]

    for val in values:
        print(f"  {str(val):20s} → type={type(val).__name__:10s} "
              f"id=0x{id(val):x}  size={sys.getsizeof(val)} bytes")

    print(f"\n  Even 'type' is an object: type(int) = {type(int)}")
    print(f"  type(type) = {type(type)}  ← it's types all the way down!")
    print()


"""
=============================================================================
2. VARIABLES ARE NAME BINDINGS, NOT BOXES
=============================================================================

JAVA mental model (WRONG for Python):
    int a = 10;   // a is a BOX that CONTAINS the value 10
    int b = a;    // b is a SEPARATE BOX, value 10 is COPIED into it

PYTHON mental model (CORRECT):
    a = 10        # An int(10) object is created on the HEAP.
                  # The name 'a' is a LABEL stuck onto that object.
    b = a         # The name 'b' is ANOTHER LABEL on the SAME object.
                  # No copy is made. Both names point to the same int(10).

This is like Java REFERENCE types (not primitives):
    String a = "hello";   // a is a reference to a String object
    String b = a;         // b is another reference to the SAME object
"""


def demo_name_bindings():
    """Show that assignment creates name bindings, not copies."""
    print("=" * 70)
    print("DEMO: Variables are Name Bindings, Not Boxes")
    print("=" * 70)

    a = [1, 2, 3]
    b = a

    print(f"  a = [1, 2, 3]")
    print(f"  b = a")
    print(f"  id(a) = {id(a)}")
    print(f"  id(b) = {id(b)}")
    print(f"  a is b → {a is b}  (SAME object!)")

    b.append(4)
    print(f"\n  b.append(4)")
    print(f"  a = {a}  ← a changed too! They're the same list.")

    c = 10
    d = c
    print(f"\n  c = 10, d = c")
    print(f"  id(c) = {id(c)}, id(d) = {id(d)}")
    print(f"  c is d → {c is d}  (same int object from cache)")

    d = 20
    print(f"\n  d = 20  (REBINDING d to a new int object)")
    print(f"  c = {c}  ← c is unchanged, it still points to int(10)")
    print(f"  id(c) = {id(c)}, id(d) = {id(d)}  (different objects now)")
    print()


"""
=============================================================================
3. id() FUNCTION — MEMORY ADDRESS OF AN OBJECT
=============================================================================

id(obj) returns a unique integer identifier for the object.
In CPython, this IS the memory address of the PyObject struct.

IMPORTANT: id is only unique for the LIFETIME of the object.
           After the object is freed, a new object might get the same id.
"""


def demo_id_function():
    """Demonstrate id() returning memory addresses."""
    print("=" * 70)
    print("DEMO: id() — Object Identity (Memory Address)")
    print("=" * 70)

    a = "hello"
    b = [1, 2, 3]
    c = 42

    print(f"  id('hello')   = {id(a)} (0x{id(a):x})")
    print(f"  id([1,2,3])   = {id(b)} (0x{id(b):x})")
    print(f"  id(42)        = {id(c)} (0x{id(c):x})")

    x = object()
    addr1 = id(x)
    del x
    y = object()
    addr2 = id(y)
    print(f"\n  After del x and creating y:")
    print(f"  id(x) was {addr1}, id(y) is {addr2}")
    print(f"  Same address reused? {addr1 == addr2}")
    print()


"""
=============================================================================
4. `is` vs `==` — IDENTITY vs EQUALITY
=============================================================================

    a == b   → calls a.__eq__(b) → do they have the SAME VALUE?
    a is b   → compares id(a) == id(b) → are they the SAME OBJECT?

JAVA EQUIVALENT:
    a.equals(b)  → value equality  ≡  Python: a == b
    a == b       → reference eq    ≡  Python: a is b

RULE: Use `is` ONLY for singletons: None, True, False
      Use `==` for value comparison everywhere else.
"""


def demo_is_vs_equals():
    """Show the difference between `is` (identity) and `==` (equality)."""
    print("=" * 70)
    print("DEMO: `is` vs `==` — Identity vs Equality")
    print("=" * 70)

    a = [1, 2, 3]
    b = [1, 2, 3]
    c = a

    print(f"  a = [1, 2, 3], b = [1, 2, 3], c = a")
    print(f"  a == b → {a == b}  (same VALUE)")
    print(f"  a is b → {a is b}  (different OBJECTS)")
    print(f"  a is c → {a is c}  (same OBJECT)")

    print(f"\n  Correct usage with None:")
    x = None
    print(f"  x is None → {x is None}  ✓  (use `is` for singletons)")
    print(f"  x == None → {x == None}  ✗  (works but bad practice)")
    print()


"""
=============================================================================
5. SMALL INTEGER CACHING (-5 to 256)
=============================================================================

CPython pre-allocates integer objects for -5 through 256.
Any time you use one of these values, you get the SAME cached object.

WHY? These values are used extremely frequently. Pre-allocating them
avoids creating/destroying thousands of identical int objects.

    a = 10; b = 10
    a is b → True   (both point to the cached int(10) object)

    a = 300; b = 300
    a is b → ???    (implementation dependent — may or may not be cached)
"""


def demo_integer_caching():
    """Show Python's small integer cache in action."""
    print("=" * 70)
    print("DEMO: Small Integer Caching (-5 to 256)")
    print("=" * 70)

    print("  Testing integers within cache range (-5 to 256):")
    for val in [-5, 0, 1, 100, 256]:
        a = val
        b = val
        print(f"    a={val}, b={val}: a is b → {a is b}, "
              f"id(a)={id(a)}, id(b)={id(b)}")

    print("\n  Testing integers OUTSIDE cache range:")
    for val in [-6, 257, 1000, -100]:
        a = val
        # Force separate object creation via arithmetic
        b = val + 0  # noqa: does not guarantee separate object
        # More reliable: use int() constructor
        c = int(str(val))
        print(f"    a={val}, c=int(str({val})): a is c → {a is c}")

    print("\n  IMPORTANT: In interactive shell, `a = 300; b = 300` on the same")
    print("  line may share the object due to compiler optimization.")
    print("  In different statements, they're typically different objects.")
    print()


"""
=============================================================================
6. STRING INTERNING
=============================================================================

Python automatically interns (caches) some strings:
  - String literals that look like identifiers (only letters, digits, _)
  - Strings used as variable names, dict keys, attribute names

You can force interning: sys.intern("my_string")

WHY? Interning allows `is` comparison (pointer compare) instead of
     character-by-character `==` comparison — much faster for dict lookups.
"""


def demo_string_interning():
    """Show string interning behavior."""
    print("=" * 70)
    print("DEMO: String Interning")
    print("=" * 70)

    a = "hello"
    b = "hello"
    print(f"  a = 'hello', b = 'hello'")
    print(f"  a is b → {a is b}  (interned — same object)")

    a = "hello world"
    b = "hello world"
    print(f"\n  a = 'hello world', b = 'hello world'")
    print(f"  a is b → {a is b}  (may or may not be interned)")

    a = "hello!"
    b = "hello!"
    print(f"\n  a = 'hello!', b = 'hello!'")
    print(f"  a is b → {a is b}  (non-identifier chars — less likely interned)")

    a = sys.intern("my_custom_string_12345")
    b = sys.intern("my_custom_string_12345")
    print(f"\n  sys.intern() forces interning:")
    print(f"  a is b → {a is b}  (guaranteed same object)")
    print()


"""
=============================================================================
7. STACK vs HEAP IN PYTHON (vs JAVA)
=============================================================================

┌────────────────────────────────────────────────────────────────────────┐
│                    JAVA MEMORY MODEL                                   │
├──────────────┬─────────────────────────────────────────────────────────┤
│   STACK      │  • Primitives (int, double, boolean) — ACTUAL VALUES   │
│ (per thread) │  • References (pointers) to heap objects               │
│              │  • Stack frames (local vars, return addresses)         │
├──────────────┼─────────────────────────────────────────────────────────┤
│   HEAP       │  • All objects (new Object())                          │
│ (shared)     │  • Arrays (even int[] lives on heap)                   │
│              │  • Garbage collected                                    │
├──────────────┼─────────────────────────────────────────────────────────┤
│  METASPACE   │  • Class metadata, method bytecodes                    │
│  (off-heap)  │  • Replaced PermGen in Java 8                         │
└──────────────┴─────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│                   PYTHON MEMORY MODEL                                  │
├──────────────┬─────────────────────────────────────────────────────────┤
│   STACK      │  • Names (variable name → pointer to heap object)      │
│ (per thread) │  • Stack frames (local/global namespace dicts)         │
│              │  • NO primitives — everything is a pointer to heap!    │
├──────────────┼─────────────────────────────────────────────────────────┤
│   HEAP       │  • ALL objects: int, str, list, functions, classes     │
│ (shared)     │  • Even `42` and `True` are heap objects               │
│              │  • Reference counted + GC                               │
├──────────────┼─────────────────────────────────────────────────────────┤
│  INTERNAL    │  • Small integer cache (-5 to 256)                     │
│  POOLS       │  • String intern table                                 │
│              │  • pymalloc arena pools for small objects              │
└──────────────┴─────────────────────────────────────────────────────────┘

KEY DIFFERENCE:
    Java:   `int x = 42;`  → 42 lives ON THE STACK (4 bytes)
    Python: `x = 42`       → int(42) is a PyObject ON THE HEAP (28 bytes)
                              x is just a name on the stack pointing to it
"""


def demo_stack_vs_heap():
    """Demonstrate that all Python objects live on the heap."""
    print("=" * 70)
    print("DEMO: Stack vs Heap — All Objects on the Heap")
    print("=" * 70)

    def inner():
        local_int = 42
        local_str = "test"
        local_list = [1, 2]
        print(f"  Inside inner():")
        print(f"    local_int  id=0x{id(local_int):x}  (heap!)")
        print(f"    local_str  id=0x{id(local_str):x}  (heap!)")
        print(f"    local_list id=0x{id(local_list):x}  (heap!)")
        return id(local_list)

    list_id = inner()
    print(f"\n  After inner() returns:")
    print(f"  The list at 0x{list_id:x} may have been freed")
    print(f"  (local names are gone, refcount dropped)")
    print()


"""
=============================================================================
8. sys.getsizeof() — MEASURING OBJECT SIZE
=============================================================================

sys.getsizeof(obj) returns the size of the object in bytes.
This is the SHALLOW size — it doesn't include referenced objects.

For a list, it counts the list struct + array of pointers,
but NOT the sizes of the elements the pointers refer to.
"""


def demo_getsizeof():
    """Show memory sizes of various Python objects."""
    print("=" * 70)
    print("DEMO: sys.getsizeof() — Actual Memory Usage")
    print("=" * 70)

    objects = {
        "int(0)": 0,
        "int(1)": 1,
        "int(42)": 42,
        "int(2**30)": 2**30,
        "int(2**100)": 2**100,
        "float(3.14)": 3.14,
        "True": True,
        "None": None,
        "'' (empty str)": "",
        "'hello'": "hello",
        "'a' * 100": "a" * 100,
        "[] (empty list)": [],
        "[1,2,3]": [1, 2, 3],
        "() (empty tuple)": (),
        "(1,2,3)": (1, 2, 3),
        "{} (empty dict)": {},
        "{'a':1}": {"a": 1},
        "set()": set(),
        "object()": object(),
    }

    print(f"  {'Object':<25s} {'Size (bytes)':>15s}")
    print(f"  {'-'*25} {'-'*15}")
    for name, obj in objects.items():
        print(f"  {name:<25s} {sys.getsizeof(obj):>15,d}")

    print(f"\n  KEY OBSERVATIONS:")
    print(f"  • int(0) = {sys.getsizeof(0)} bytes (vs Java int = 4 bytes)")
    print(f"  • Empty list = {sys.getsizeof([])} bytes of overhead")
    print(f"  • Empty dict = {sys.getsizeof({})} bytes of overhead")
    print(f"  • None = {sys.getsizeof(None)} bytes (it's a real object!)")
    print()

    print("  SHALLOW vs DEEP size:")
    inner_list = [1, 2, 3]
    outer_list = [inner_list, inner_list]
    print(f"  inner_list = [1, 2, 3]")
    print(f"  outer_list = [inner_list, inner_list]")
    print(f"  sys.getsizeof(outer_list) = {sys.getsizeof(outer_list)} "
          f"(only counts pointers)")
    print(f"  sys.getsizeof(inner_list) = {sys.getsizeof(inner_list)} "
          f"(not included above)")

    def deep_getsizeof(obj, seen=None):
        if seen is None:
            seen = set()
        obj_id = id(obj)
        if obj_id in seen:
            return 0
        seen.add(obj_id)
        size = sys.getsizeof(obj)
        if isinstance(obj, dict):
            size += sum(deep_getsizeof(k, seen) + deep_getsizeof(v, seen)
                        for k, v in obj.items())
        elif hasattr(obj, '__iter__') and not isinstance(obj, (str, bytes)):
            size += sum(deep_getsizeof(i, seen) for i in obj)
        return size

    print(f"\n  Deep size of outer_list: {deep_getsizeof(outer_list)} bytes")
    print()


"""
=============================================================================
9. PyObject HEADER SIZE & OVERHEAD
=============================================================================

Every CPython object has at minimum:
    ob_refcnt:  8 bytes (Py_ssize_t on 64-bit)
    ob_type:    8 bytes (pointer to type object)
    ─────────────────
    Total:     16 bytes minimum header

Variable-length objects add:
    ob_size:    8 bytes
    ─────────────────
    Total:     24 bytes header

Plus the actual data. That's WHY even a small int is 28 bytes:
    24 bytes object header (refcount 8 + type ptr 8 + ob_size 8) + 4 bytes digit = 28 bytes
"""


def demo_pyobject_overhead():
    """Show the overhead of PyObject headers using ctypes."""
    print("=" * 70)
    print("DEMO: PyObject Header Overhead")
    print("=" * 70)

    print(f"  Pointer size on this platform: {ctypes.sizeof(ctypes.c_void_p)} bytes")
    print(f"  Py_ssize_t size: {ctypes.sizeof(ctypes.c_ssize_t)} bytes")
    print()

    print("  Object sizes showing header overhead:")
    for val, desc in [
        (0, "int(0)"),
        (1, "int(1)"),
        (2**30, "int(2^30)"),
        (2**60, "int(2^60)"),
        (2**100, "int(2^100) — multi-digit"),
    ]:
        print(f"    {desc:25s}: {sys.getsizeof(val):4d} bytes")

    print(f"\n  Notice: int grows in 4-byte increments as the value exceeds")
    print(f"  what fits in a single 'digit' (30-bit chunk in CPython).")
    print()


"""
=============================================================================
10. JAVA vs PYTHON MEMORY MODEL — COMPARISON TABLE
=============================================================================

┌─────────────────────┬──────────────────────┬──────────────────────────┐
│ Feature             │ Java                 │ Python (CPython)          │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Primitives          │ int, double, boolean │ None — everything is obj │
│                     │ live on stack        │                          │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ int memory          │ 4 bytes (primitive)  │ 28+ bytes (PyObject)     │
│                     │ 16 bytes (Integer)   │                          │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Variable            │ Box (primitives)     │ Always name binding      │
│ semantics           │ Ref (objects)        │ (like Java references)   │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Identity check      │ == (for refs)        │ is                       │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Equality check      │ .equals()            │ ==                       │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Integer caching     │ -128 to 127          │ -5 to 256                │
│                     │ (Integer.valueOf)    │ (automatic)              │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ String pooling      │ Intern pool          │ String interning         │
│                     │ ("abc" auto-interned)│ (identifier-like auto)   │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ GC strategy         │ Tracing GC           │ Reference counting +     │
│                     │ (G1, ZGC, etc.)      │ generational cycle GC    │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Memory regions      │ Stack + Heap +       │ Stack (names) +          │
│                     │ Metaspace            │ Heap (all objects)       │
├─────────────────────┼──────────────────────┼──────────────────────────┤
│ Manual memory       │ No                   │ No (but gc module gives  │
│ management          │                      │ some control)            │
└─────────────────────┴──────────────────────┴──────────────────────────┘
"""


def demo_java_comparison():
    """Demonstrate key differences from Java memory model."""
    print("=" * 70)
    print("DEMO: Java vs Python Memory — Key Differences")
    print("=" * 70)

    print("\n  1. NO PRIMITIVES IN PYTHON:")
    print(f"     type(42) = {type(42)}  ← it's an object, not a primitive")
    print(f"     type(True) = {type(True)}  ← bool is a subclass of int!")
    print(f"     isinstance(True, int) = {isinstance(True, int)}")

    print("\n  2. INTEGER CACHING RANGE:")
    print("     Java:   Integer.valueOf cache: -128 to 127")
    print("     Python: small int cache: -5 to 256")

    cached = 256
    a, b = cached, cached
    not_cached = 257
    c = int(str(not_cached))
    d = int(str(not_cached))
    print(f"\n     Python: 256 is cached → {a is b}")
    print(f"     Python: 257 is NOT cached → {c is d} "
          f"(when forced separate creation)")

    print("\n  3. ASSIGNMENT SEMANTICS:")
    print("     Java: int x = 5; int y = x; → COPY of value")
    print("     Python: x = 5; y = x; → BOTH point to same int(5) object")
    x = 5
    y = x
    print(f"     x is y → {x is y}")

    print("\n  4. MUTABLE DEFAULT ARGUMENT TRAP (no Java equivalent):")

    def bad_append(item, lst=[]):
        lst.append(item)
        return lst

    print(f"     bad_append(1) → {bad_append(1)}")
    print(f"     bad_append(2) → {bad_append(2)}  ← SAME list object!")
    print(f"     This is because default args are evaluated ONCE at def time,")
    print(f"     not on every call. The list object persists between calls.")
    print()


if __name__ == "__main__":
    demo_everything_is_object()
    demo_name_bindings()
    demo_id_function()
    demo_is_vs_equals()
    demo_integer_caching()
    demo_string_interning()
    demo_stack_vs_heap()
    demo_getsizeof()
    demo_pyobject_overhead()
    demo_java_comparison()

    print("=" * 70)
    print("MODULE 1 SUMMARY")
    print("=" * 70)
    print("""
    1. Everything in Python is a PyObject on the heap (even int, bool, None).
    2. Variables are name bindings (labels), not boxes.
    3. `a = b` makes both names point to the SAME object (no copy).
    4. id(obj) returns the memory address of the object.
    5. `is` checks identity (same object), `==` checks equality (same value).
    6. Small ints (-5 to 256) are cached — `a = 10; b = 10; a is b → True`.
    7. Identifier-like strings are interned automatically.
    8. Python has MUCH higher per-object overhead than Java primitives.
    9. sys.getsizeof() shows shallow byte size of any object.
    10. Use `is` ONLY for None/True/False. Use `==` for everything else.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Data model — how objects, values, types and identity work —
#   the foundation of name-binding semantics —
#   https://docs.python.org/3/reference/datamodel.html
# - Python docs: sys.getsizeof — measuring the shallow byte size of any
#   object, incl. PyObject overhead —
#   https://docs.python.org/3/library/sys.html#sys.getsizeof
# - Python docs: sys.intern — how and why identifier-like strings are
#   interned and shared —
#   https://docs.python.org/3/library/sys.html#sys.intern
# - Python C-API: Object structures — the actual PyObject / ob_refcnt /
#   ob_type struct layout on the heap —
#   https://docs.python.org/3/c-api/structures.html
# =============================================================================
