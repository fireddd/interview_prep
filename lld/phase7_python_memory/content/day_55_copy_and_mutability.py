"""
Module 7 — Copy Semantics and Mutability in Python
====================================================

Target audience: Java developers learning Python internals for interviews.

MUTABILITY IN PYTHON
    Mutable:   list, dict, set, bytearray, user-defined class instances
    Immutable: int, float, str, tuple, frozenset, bytes, bool, NoneType, range

    Why it matters:
    - Mutable objects can be changed in place → aliasing bugs are possible.
    - Immutable objects are safe to share across names / threads.
    - Mutable objects cannot be dict keys or set elements (they're not hashable).

ASSIGNMENT IS NOT COPYING
    In Python, `b = a` does NOT copy the object. It creates a second name
    (reference) pointing to the SAME object. Mutating through `b` changes
    what `a` sees too.

    Java parallel: Java primitives are copied on assignment, but reference
    types work exactly like Python — `List<String> b = a;` makes `b` point
    to the same ArrayList.

COPY MODULE
    copy.copy(obj)      → shallow copy (new outer container, shared innards)
    copy.deepcopy(obj)  → deep copy (recursively clones the entire graph)

    Java parallel: Object.clone() is shallow by default. Deep copy in Java
    requires manual implementation or serialization round-trip.

PERFORMANCE
    Shallow copy: O(n) where n = number of top-level elements
    Deep copy:    O(total nodes in object graph) — can be expensive

THE MUTABLE DEFAULT ARGUMENT TRAP
    def foo(items=[]):  ← this list is created ONCE at function definition
                           and shared across ALL calls. This is Python's most
                           infamous gotcha for Java developers.
"""

import copy
import sys
import io
from dataclasses import dataclass, field


# =============================================================================
# 1. Mutability — Mutable vs Immutable Types
# =============================================================================

def demo_mutability():
    """
    Python types are either mutable (can be changed in place) or immutable
    (any "change" creates a new object).

    Mutable:   list, dict, set, bytearray, user-defined classes
    Immutable: int, float, str, tuple, frozenset, bytes, bool, None

    Key insight for Java devs: Python ints are immutable objects on the heap,
    not stack-allocated primitives. `x = 5; x += 1` creates a NEW int(6)
    and rebinds x to it. The old int(5) may be collected.
    """
    print("=" * 70)
    print("1. Mutability — Mutable vs Immutable Types")
    print("=" * 70)

    x = 5
    print(f"  x = 5       → id(x) = {id(x)}")
    x += 1
    print(f"  x += 1      → id(x) = {id(x)}  (different! new int object)")

    s = "hello"
    old_id = id(s)
    s += " world"
    print(f"  str concat  → id changed: {old_id != id(s)}  (new string object)")

    lst = [1, 2, 3]
    old_id = id(lst)
    lst.append(4)
    print(f"  list.append → id changed: {old_id != id(lst)}  (same object, mutated)")

    d = {"a": 1}
    old_id = id(d)
    d["b"] = 2
    print(f"  dict['b']=2 → id changed: {old_id != id(d)}  (same object, mutated)")
    print()


# =============================================================================
# 2. Assignment is NOT Copying
# =============================================================================

def demo_assignment_is_aliasing():
    """
    CRITICAL CONCEPT: Assignment creates an ALIAS, not a copy.

        a = [1, 2, 3]
        b = a           ← b IS a. Same object. Same id.
        b.append(4)     ← a is now [1, 2, 3, 4] too!

    Java equivalent:
        ArrayList<Integer> a = new ArrayList<>(List.of(1,2,3));
        ArrayList<Integer> b = a;  // same reference, not a copy
        b.add(4);                   // a is also [1,2,3,4]

    Prove it with id() — Python's equivalent of Java's System.identityHashCode().
    """
    print("=" * 70)
    print("2. Assignment is NOT Copying — It's Aliasing")
    print("=" * 70)

    a = [1, 2, 3]
    b = a
    print(f"  a = [1, 2, 3]; b = a")
    print(f"  id(a) == id(b): {id(a) == id(b)}  → SAME object")
    print(f"  a is b: {a is b}")

    b.append(4)
    print(f"  b.append(4)")
    print(f"  a = {a}  ← a is affected!")
    print(f"  b = {b}")

    c = {"x": [1, 2]}
    d = c
    d["x"].append(3)
    print(f"\n  dict aliasing: c['x'] = {c['x']}  (modified through d)")
    print()


# =============================================================================
# 3. Shallow Copy — copy.copy()
# =============================================================================

def demo_shallow_copy():
    """
    copy.copy(obj) creates a NEW outer container, but the inner objects
    are SHARED (same references).

    Equivalent methods for built-in types:
        list:  lst.copy()  or  lst[:]  or  list(lst)
        dict:  d.copy()    or  dict(d)
        set:   s.copy()    or  set(s)

    GOTCHA: If the list contains mutable objects (like nested lists),
    modifying an inner object affects BOTH the original and the copy.

    Java equivalent: Object.clone() (default shallow behavior).
    """
    print("=" * 70)
    print("3. Shallow Copy — copy.copy()")
    print("=" * 70)

    original = [[1, 2], [3, 4], [5, 6]]
    shallow = copy.copy(original)

    print(f"  original: {original}")
    print(f"  shallow:  {shallow}")
    print(f"  original is shallow: {original is shallow}  → different outer list")
    print(f"  original[0] is shallow[0]: {original[0] is shallow[0]}  → SAME inner list!")

    shallow[0].append(99)
    print(f"\n  After shallow[0].append(99):")
    print(f"  original: {original}  ← inner list ALSO changed!")
    print(f"  shallow:  {shallow}")

    shallow.append([7, 8])
    print(f"\n  After shallow.append([7, 8]):")
    print(f"  original: {original}  ← outer list NOT changed")
    print(f"  shallow:  {shallow}")

    print(f"\n  --- Alternative shallow copy methods ---")
    lst = [1, 2, 3]
    print(f"  list.copy():  {lst.copy()}, same? {lst.copy() is lst}")
    print(f"  lst[:]:       {lst[:]}, same? {lst[:] is lst}")
    print(f"  list(lst):    {list(lst)}, same? {list(lst) is lst}")

    d = {"a": 1, "b": [2, 3]}
    d_copy = d.copy()
    d_copy["b"].append(4)
    print(f"\n  dict.copy() is shallow: d['b'] = {d['b']}  (inner list shared)")
    print()


# =============================================================================
# 4. Deep Copy — copy.deepcopy()
# =============================================================================

def demo_deep_copy():
    """
    copy.deepcopy(obj) recursively copies the entire object graph.
    Inner objects are INDEPENDENT clones — no sharing at all.

    Handles circular references: deepcopy uses an internal 'memo' dict
    that maps id(original) → copied_object. If it encounters the same
    object twice, it reuses the copy instead of recursing infinitely.

    Performance: O(total objects in graph). Can be expensive for large,
    deeply nested structures.

    Java equivalent: No built-in deep copy. Common approaches:
        - Serialization round-trip (ObjectOutputStream → ObjectInputStream)
        - Manual clone() implementations
        - Copy constructors
    """
    print("=" * 70)
    print("4. Deep Copy — copy.deepcopy()")
    print("=" * 70)

    original = [[1, 2], [3, 4], {"nested": [5, 6]}]
    deep = copy.deepcopy(original)

    print(f"  original: {original}")
    print(f"  deep:     {deep}")
    print(f"  original is deep: {original is deep}")
    print(f"  original[0] is deep[0]: {original[0] is deep[0]}  → DIFFERENT inner lists!")

    deep[0].append(99)
    deep[2]["nested"].append(7)
    print(f"\n  After mutating deep copy:")
    print(f"  original: {original}  ← UNCHANGED")
    print(f"  deep:     {deep}")

    print(f"\n  --- Circular reference handling ---")
    a = [1, 2]
    b = [3, 4]
    a.append(b)
    b.append(a)
    print(f"  a contains b, b contains a (circular)")

    deep_a = copy.deepcopy(a)
    print(f"  deepcopy succeeded (no infinite recursion)")
    print(f"  deep_a[2] is deep_a[2][2][2]: {deep_a[2] is deep_a[2][2][2]}  → same cycle, but independent")
    print()


# =============================================================================
# 5. Custom __copy__ and __deepcopy__
# =============================================================================

class Connection:
    _id_counter = 0

    def __init__(self, host: str, port: int):
        Connection._id_counter += 1
        self.conn_id = Connection._id_counter
        self.host = host
        self.port = port
        self.buffer = []

    def __repr__(self):
        return f"Connection(id={self.conn_id}, {self.host}:{self.port}, buffer={self.buffer})"

    def __copy__(self):
        new = Connection(self.host, self.port)
        new.buffer = self.buffer
        return new

    def __deepcopy__(self, memo):
        new = Connection(self.host, self.port)
        memo[id(self)] = new
        new.buffer = copy.deepcopy(self.buffer, memo)
        return new


def demo_custom_copy():
    """
    You can customize copy/deepcopy behavior by defining:
        __copy__(self)             → called by copy.copy()
        __deepcopy__(self, memo)   → called by copy.deepcopy()

    Use cases:
        - Skip non-copyable resources (file handles, sockets, locks)
        - Generate new unique IDs for copies
        - Share certain sub-objects intentionally

    In __deepcopy__, you MUST:
        1. Add self to memo BEFORE recursing (prevents infinite loops for cycles)
        2. Pass memo to copy.deepcopy() for any nested objects

    Java parallel: Implement Cloneable and override clone().
    """
    print("=" * 70)
    print("5. Custom __copy__ and __deepcopy__")
    print("=" * 70)

    conn = Connection("db.example.com", 5432)
    conn.buffer.append("query1")

    shallow = copy.copy(conn)
    print(f"  original:     {conn}")
    print(f"  shallow copy: {shallow}")
    print(f"  Same buffer? {conn.buffer is shallow.buffer}  → YES (shallow)")
    print(f"  New conn_id? {conn.conn_id != shallow.conn_id}  → YES (custom __copy__)")

    deep = copy.deepcopy(conn)
    print(f"  deep copy:    {deep}")
    print(f"  Same buffer? {conn.buffer is deep.buffer}  → NO (deep)")
    deep.buffer.append("query2")
    print(f"  After deep.buffer.append: original.buffer = {conn.buffer}")
    print()


# =============================================================================
# 6. The Mutable Default Argument Trap
# =============================================================================

def buggy_append(item, items=[]):
    items.append(item)
    return items


def fixed_append(item, items=None):
    if items is None:
        items = []
    items.append(item)
    return items


def demo_mutable_default():
    """
    THE TRAP: Default argument values are evaluated ONCE at function
    definition time (when the 'def' statement executes), NOT on each call.

    def foo(items=[]):   ← This list is created ONCE. Every call that
                           uses the default shares the SAME list object.

    THE FIX: Use None as the default, create a new list inside the function.

    def foo(items=None):
        items = items if items is not None else []

    WHY THIS HAPPENS:
        In Python, default values are stored in func.__defaults__.
        They're part of the function object itself, not recreated per call.
        This is actually by design — it enables techniques like memoization
        caches in default args. But it surprises everyone at first.

    Java comparison: Java evaluates default parameter values (in overloads)
    at each call site. There's no equivalent trap.
    """
    print("=" * 70)
    print("6. The Mutable Default Argument Trap")
    print("=" * 70)

    print(f"  --- Buggy version ---")
    r1 = buggy_append("a")
    print(f"  buggy_append('a') → {r1}")
    r2 = buggy_append("b")
    print(f"  buggy_append('b') → {r2}  ← Surprise! 'a' is still there!")
    r3 = buggy_append("c")
    print(f"  buggy_append('c') → {r3}  ← Keeps accumulating!")
    print(f"  All results are same object: {r1 is r2 is r3}")

    print(f"  Default list object: {buggy_append.__defaults__}")

    print(f"\n  --- Fixed version ---")
    r1 = fixed_append("a")
    print(f"  fixed_append('a') → {r1}")
    r2 = fixed_append("b")
    print(f"  fixed_append('b') → {r2}  ← Clean! Fresh list each time.")
    r3 = fixed_append("c")
    print(f"  fixed_append('c') → {r3}")
    print(f"  All results same object: {r1 is r2 is r3}")
    print()


# =============================================================================
# 7. Tuple Immutability is SHALLOW
# =============================================================================

def demo_tuple_shallow_immutability():
    """
    Tuples are immutable: you CANNOT reassign elements.
        t = (1, 2, 3)
        t[0] = 99        → TypeError

    BUT if a tuple contains mutable objects (like lists), those inner
    objects CAN be modified in place! The tuple doesn't change — it still
    holds the same list OBJECT — but the list's CONTENTS change.

        t = ([1, 2], [3, 4])
        t[0].append(5)    → Works! t is now ([1, 2, 5], [3, 4])
        t[0] = [9, 9]     → TypeError! Can't replace the slot.

    This is "shallow immutability" — the tuple protects the slots
    (which references they hold), not the objects those references point to.

    Java parallel: final List<List<Integer>> items = ...;
        - Can't reassign items (it's final).
        - CAN modify items.get(0).add(99) — the inner list is mutable.
    """
    print("=" * 70)
    print("7. Tuple Immutability is SHALLOW")
    print("=" * 70)

    t = ([1, 2], [3, 4])
    print(f"  t = {t}")
    print(f"  id(t[0]) = {id(t[0])}")

    t[0].append(99)
    print(f"  t[0].append(99) → t = {t}  ← inner list modified!")
    print(f"  id(t[0]) = {id(t[0])}  ← same list object, different contents")

    try:
        t[0] = [9, 9]
    except TypeError as e:
        print(f"  t[0] = [9, 9] → TypeError: {e}")

    try:
        t += ([5, 6],)
        print(f"  t += ([5, 6],) → t = {t}  ← but this creates a NEW tuple!")
    except TypeError:
        pass
    print()


# =============================================================================
# 8. String Immutability and Efficient Concatenation
# =============================================================================

def demo_string_concatenation():
    """
    Strings are immutable. Every s += "x" creates a NEW string:
        - Allocates len(s) + len("x") bytes
        - Copies old string + new string into the new allocation
        - For n concatenations: O(1 + 2 + 3 + ... + n) = O(n²)

    THE FIX: Use ''.join(parts) or io.StringIO.
        - Collects all parts first, then allocates once: O(n)

    Java parallel: String concatenation in Java also creates new objects,
    which is why Java has StringBuilder. Python's "".join() is the equivalent
    of Java's StringBuilder pattern.

    CPython optimization: CPython sometimes optimizes s += "x" for local
    variables when refcount == 1 (in-place resize). But this is an
    implementation detail — DON'T rely on it.
    """
    print("=" * 70)
    print("8. String Immutability and Efficient Concatenation")
    print("=" * 70)

    import time

    n = 50_000

    start = time.perf_counter()
    s = ""
    for i in range(n):
        s += "x"
    slow_time = time.perf_counter() - start

    start = time.perf_counter()
    parts = []
    for i in range(n):
        parts.append("x")
    s = "".join(parts)
    fast_time = time.perf_counter() - start

    print(f"  {n} concatenations:")
    print(f"    s += 'x' loop:  {slow_time:.4f}s")
    print(f"    ''.join(parts): {fast_time:.4f}s")
    print(f"    Speedup: {slow_time / fast_time:.1f}x")

    start = time.perf_counter()
    buf = io.StringIO()
    for i in range(n):
        buf.write("x")
    s = buf.getvalue()
    io_time = time.perf_counter() - start
    print(f"    StringIO:       {io_time:.4f}s")
    print()


# =============================================================================
# 9. Frozen Dataclass — Immutable Instances
# =============================================================================

@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class Color:
    r: int
    g: int
    b: int


def demo_frozen_dataclass():
    """
    @dataclass(frozen=True) makes instances immutable:
        - Setting attributes raises FrozenInstanceError
        - __hash__ is generated, so instances can be dict keys / set elements

    Under the hood, frozen=True overrides __setattr__ and __delattr__
    to raise dataclasses.FrozenInstanceError.

    Java parallel: Records (Java 16+) are similarly immutable value holders.
        record Point(double x, double y) {}

    Use cases:
        - Value objects that represent data (coordinates, colors, configs)
        - Dict keys / set elements that need to be hashable
        - Thread-safe shared data (no mutation possible)
    """
    print("=" * 70)
    print("9. Frozen Dataclass — Immutable Instances")
    print("=" * 70)

    p = Point(3.0, 4.0)
    print(f"  p = {p}")
    print(f"  hash(p) = {hash(p)}")

    try:
        p.x = 10.0
    except AttributeError as e:
        print(f"  p.x = 10.0 → {type(e).__name__}: {e}")

    points_set = {Point(1, 2), Point(3, 4), Point(1, 2)}
    print(f"  Set of Points: {points_set}  (duplicate removed)")

    color_map = {Color(255, 0, 0): "red", Color(0, 255, 0): "green"}
    print(f"  Color as dict key: color_map[Color(255,0,0)] = {color_map[Color(255, 0, 0)]}")
    print()


# =============================================================================
# 10. copy.copy() vs copy.deepcopy() — Performance
# =============================================================================

def demo_copy_performance():
    """
    Shallow copy: O(n) where n = number of top-level elements.
        Creates a new container, inserts references to existing inner objects.

    Deep copy: O(total objects in the graph).
        Recursively traverses and clones every reachable object.
        Also maintains a memo dict to handle shared objects and cycles.

    For large, deeply nested structures, deepcopy can be 10-100x slower
    than shallow copy. Choose the minimal copy depth you need.
    """
    print("=" * 70)
    print("10. Shallow vs Deep Copy — Performance")
    print("=" * 70)

    import time

    data = [[i, i + 1, i + 2] for i in range(10_000)]

    start = time.perf_counter()
    for _ in range(100):
        copy.copy(data)
    shallow_time = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(100):
        copy.deepcopy(data)
    deep_time = time.perf_counter() - start

    print(f"  10,000-element list of lists, 100 iterations:")
    print(f"    copy.copy():     {shallow_time:.4f}s")
    print(f"    copy.deepcopy(): {deep_time:.4f}s")
    print(f"    Deep/Shallow ratio: {deep_time / shallow_time:.1f}x")
    print()


# =============================================================================
# 11. When to Use Which
# =============================================================================

def demo_when_to_use():
    """
    DECISION GUIDE:

    ┌─────────────────┬────────────────────────────────────────────────┐
    │ Technique        │ When to use                                    │
    ├─────────────────┼────────────────────────────────────────────────┤
    │ Assignment       │ You WANT aliasing. Both names should see      │
    │ b = a            │ the same mutations. (Common for shared state.) │
    ├─────────────────┼────────────────────────────────────────────────┤
    │ Shallow copy     │ You need a new container, but inner objects   │
    │ copy.copy(a)     │ are immutable OR you don't mutate them.       │
    │                  │ E.g., list of ints/strings.                   │
    ├─────────────────┼────────────────────────────────────────────────┤
    │ Deep copy        │ You need full independence. Inner mutable     │
    │ copy.deepcopy(a) │ objects must NOT be shared.                   │
    │                  │ E.g., list of lists, nested dicts.            │
    └─────────────────┴────────────────────────────────────────────────┘

    Rule of thumb: Start with the cheapest option (assignment). Only
    upgrade to shallow/deep copy when you have evidence of aliasing bugs.
    """
    print("=" * 70)
    print("11. When to Use Which — Decision Guide")
    print("=" * 70)

    print("  --- Assignment: shared state ---")
    config = {"debug": True, "verbose": False}
    alias = config
    alias["debug"] = False
    print(f"  config = {config}  (alias changed it)")

    print("\n  --- Shallow copy: list of immutables ---")
    scores = [100, 95, 88, 76]
    scores_backup = scores.copy()
    scores.append(50)
    print(f"  scores = {scores}")
    print(f"  backup = {scores_backup}  (independent — ints are immutable)")

    print("\n  --- Deep copy: nested mutables ---")
    matrix = [[1, 2], [3, 4]]
    matrix_clone = copy.deepcopy(matrix)
    matrix[0][0] = 999
    print(f"  matrix = {matrix}")
    print(f"  clone  = {matrix_clone}  (fully independent)")

    print("\n  --- WRONG: shallow copy of nested mutables ---")
    matrix2 = [[1, 2], [3, 4]]
    bad_clone = copy.copy(matrix2)
    matrix2[0][0] = 999
    print(f"  matrix2   = {matrix2}")
    print(f"  bad_clone = {bad_clone}  ← inner list was shared!")
    print()


# =============================================================================
# MAIN — Run All Demos
# =============================================================================

if __name__ == "__main__":
    print()
    print("╔" + "═" * 68 + "╗")
    print("║  Module 7 — Copy Semantics and Mutability in Python               ║")
    print("╚" + "═" * 68 + "╝")
    print()

    demo_mutability()
    demo_assignment_is_aliasing()
    demo_shallow_copy()
    demo_deep_copy()
    demo_custom_copy()
    demo_mutable_default()
    demo_tuple_shallow_immutability()
    demo_string_concatenation()
    demo_frozen_dataclass()
    demo_copy_performance()
    demo_when_to_use()

    print("=" * 70)
    print("Module 7 complete. All demos executed successfully.")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: copy module — shallow vs. deep copy, and the
#   __copy__/__deepcopy__ hooks —
#   https://docs.python.org/3/library/copy.html
# - Python docs: Data model — objects, values and mutability — why a=b
#   shares one object —
#   https://docs.python.org/3/reference/datamodel.html
# =============================================================================
