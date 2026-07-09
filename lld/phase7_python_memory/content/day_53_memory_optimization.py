"""
=============================================================================
MODULE 5: Python Memory Optimization Techniques
=============================================================================

GOAL: Master every technique for reducing Python's memory footprint —
      from __slots__ to zero-copy buffers.  These show up in system design
      interviews when asked "How would you handle 10M records in Python?"

TARGET AUDIENCE: Java developers learning Python internals.

=============================================================================
TABLE OF CONTENTS
=============================================================================
  1.  __slots__ — Eliminating __dict__ per Instance
  2.  String Interning — sys.intern()
  3.  Generators vs List Comprehensions
  4.  array.array vs list — Typed Arrays for Numeric Data
  5.  memoryview — Zero-Copy Slicing
  6.  struct.pack/unpack — Compact Binary Representation
  7.  __sizeof__() — Custom Memory Reporting
  8.  Flyweight Pattern
  9.  Memory-Efficient Data Structures
  10. Using __del__ Wisely
  11. Buffer Protocol and Zero-Copy Operations
  12. Java Comparisons
  13. Full Working Demos


=============================================================================
1. __slots__ — ELIMINATING __dict__ PER INSTANCE
=============================================================================

PROBLEM: Every Python instance carries a __dict__ (a hash table) to store
its attributes.  An empty dict alone costs 56-104 bytes.  With millions of
instances, this overhead dominates.

SOLUTION: Declare __slots__ = ('attr1', 'attr2', ...) on the class.
Python stores attributes in a fixed-size array instead of a dict.

Java parallel: Java objects already have fixed fields (no per-instance map).
               __slots__ brings Python closer to Java's memory layout.

    ┌──────────────────────────┬──────────────────────────────┐
    │ Normal class instance    │ __slots__ class instance      │
    ├──────────────────────────┼──────────────────────────────┤
    │ PyObject header (16B)    │ PyObject header (16B)         │
    │ __dict__ ptr (8B)        │ attr1 value ptr (8B)          │
    │ __weakref__ ptr (8B)     │ attr2 value ptr (8B)          │
    │ → dict struct (~100B+)   │ (no dict, no weakref)         │
    ├──────────────────────────┼──────────────────────────────┤
    │ Total: ~136+ bytes       │ Total: ~32 bytes              │
    │ per empty instance       │ per instance (2 attrs)        │
    └──────────────────────────┴──────────────────────────────┘
"""

import sys
import gc
import array
import struct
import collections
from collections import namedtuple


# ───────────────────────────────────────────────────────────────────────────
# 1. __slots__ demos
# ───────────────────────────────────────────────────────────────────────────

class PointWithDict:
    def __init__(self, x, y):
        self.x = x
        self.y = y


class PointWithSlots:
    __slots__ = ('x', 'y')

    def __init__(self, x, y):
        self.x = x
        self.y = y


class PointSlotsChild(PointWithSlots):
    __slots__ = ('z',)

    def __init__(self, x, y, z):
        super().__init__(x, y)
        self.z = z


def demo_slots_basics():
    """
    Shows the memory difference between a regular class and __slots__ class.
    """
    print("=" * 70)
    print("DEMO 1: __slots__ — Basic Memory Comparison")
    print("=" * 70)

    p_dict = PointWithDict(1.0, 2.0)
    p_slots = PointWithSlots(1.0, 2.0)

    size_dict = sys.getsizeof(p_dict) + sys.getsizeof(p_dict.__dict__)
    size_slots = sys.getsizeof(p_slots)

    print(f"PointWithDict instance:")
    print(f"  sys.getsizeof(instance):       {sys.getsizeof(p_dict)}")
    print(f"  sys.getsizeof(instance.__dict__): {sys.getsizeof(p_dict.__dict__)}")
    print(f"  Total (instance + dict):       {size_dict}")
    print(f"  Has __dict__: {hasattr(p_dict, '__dict__')}")

    print(f"\nPointWithSlots instance:")
    print(f"  sys.getsizeof(instance):       {size_slots}")
    print(f"  Has __dict__: {hasattr(p_slots, '__dict__')}")

    savings = size_dict - size_slots
    pct = (savings / size_dict) * 100
    print(f"\n  Savings per instance: {savings} bytes ({pct:.1f}%)")

    print(f"\n--- Attempting dynamic attribute on __slots__ class ---")
    try:
        p_slots.color = "red"
    except AttributeError as e:
        print(f"  AttributeError: {e}")

    print(f"\n--- __slots__ with inheritance ---")
    p3d = PointSlotsChild(1.0, 2.0, 3.0)
    print(f"  PointSlotsChild(1,2,3).z = {p3d.z}")
    print(f"  getsizeof: {sys.getsizeof(p3d)} bytes")
    print(f"  Has __dict__: {hasattr(p3d, '__dict__')}")
    print()


def demo_slots_mass_objects():
    """
    Compares memory usage when creating many instances.
    """
    print("=" * 70)
    print("DEMO 1b: __slots__ — Mass Object Creation (100K objects)")
    print("=" * 70)

    gc.collect()
    baseline = sys.getallocatedblocks()

    dict_objects = [PointWithDict(i, i) for i in range(100_000)]
    after_dict = sys.getallocatedblocks()

    del dict_objects
    gc.collect()

    slots_objects = [PointWithSlots(i, i) for i in range(100_000)]
    after_slots = sys.getallocatedblocks()

    dict_blocks = after_dict - baseline
    slots_blocks = after_slots - baseline

    print(f"  PointWithDict  — blocks used: {dict_blocks:>10,}")
    print(f"  PointWithSlots — blocks used: {slots_blocks:>10,}")
    print(f"  Ratio: __slots__ uses ~{slots_blocks/dict_blocks*100:.0f}% of dict-based memory")

    del slots_objects
    gc.collect()
    print()


"""
=============================================================================
2. STRING INTERNING
=============================================================================

Interning means storing only ONE copy of each distinct string value.
When you intern a string, Python returns a reference to the canonical copy.
Subsequent strings with the same value get the same object.

Python AUTO-INTERNS:
  - Identifiers (variable names, attribute names, function names)
  - Strings that look like identifiers (e.g., "hello" but not "hello world")
  - Single characters
  - String literals at compile time (within the same code object)

MANUAL INTERNING: sys.intern(s) forces any string to be interned.

USE CASE: When you have millions of repeated string values (e.g., status
          codes, country names, dict keys from JSON parsing).

Java parallel: String.intern() does the same thing.  Java also auto-interns
               string literals.
"""


def demo_string_interning():
    print("=" * 70)
    print("DEMO 2: String Interning")
    print("=" * 70)

    a = "hello"
    b = "hello"
    print(f"  'hello' is 'hello':  {a is b}  (auto-interned: looks like identifier)")

    c = "hello world"
    d = "hello world"
    print(f"  'hello world' is 'hello world':  {c is d}  (may or may not be interned)")

    e = sys.intern("hello world")
    f = sys.intern("hello world")
    print(f"  intern('hello world') is intern('hello world'):  {e is f}")

    print(f"\n--- Memory savings demonstration ---")
    raw_strings = ["status_active" for _ in range(100_000)]
    interned_strings = [sys.intern("status_active") for _ in range(100_000)]

    print(f"  All raw list elements same object?     "
          f"{all(s is raw_strings[0] for s in raw_strings)}")
    print(f"  All interned list elements same object? "
          f"{all(s is interned_strings[0] for s in interned_strings)}")

    unique_ids_raw = len(set(id(s) for s in raw_strings))
    unique_ids_interned = len(set(id(s) for s in interned_strings))
    print(f"  Unique object ids in raw list:          {unique_ids_raw}")
    print(f"  Unique object ids in interned list:     {unique_ids_interned}")
    print()


"""
=============================================================================
3. GENERATORS vs LIST COMPREHENSIONS
=============================================================================

List comprehension: [expr for x in iterable]
  - Creates the ENTIRE list in memory at once.
  - O(N) memory.

Generator expression: (expr for x in iterable)
  - Yields one item at a time.  Only one item in memory.
  - O(1) memory.

Use generators when:
  - You only need to iterate once (no random access).
  - The dataset is large (millions of items).
  - You're piping data through a processing chain.

Java parallel: Stream<T> (lazy) vs collecting to List<T> (eager).
"""


def demo_generator_vs_list():
    print("=" * 70)
    print("DEMO 3: Generator vs List Comprehension — Memory")
    print("=" * 70)

    list_comp = [x * x for x in range(100_000)]
    gen_expr = (x * x for x in range(100_000))

    list_size = sys.getsizeof(list_comp)
    gen_size = sys.getsizeof(gen_expr)

    print(f"  [x*x for x in range(100K)]  →  {list_size:>10,} bytes")
    print(f"  (x*x for x in range(100K))  →  {gen_size:>10,} bytes")
    print(f"  Ratio: list is {list_size / gen_size:.0f}x larger than generator")

    print(f"\n--- range() is already lazy ---")
    r = range(1_000_000_000)
    print(f"  range(1_000_000_000)  →  {sys.getsizeof(r)} bytes  (O(1)!)")
    print(f"  Contains 500M?  {500_000_000 in r}  (O(1) membership test)")

    del list_comp
    list(gen_expr)
    print()


"""
=============================================================================
4. array.array vs list — TYPED ARRAYS FOR NUMERIC DATA
=============================================================================

list: Each element is a pointer (8 bytes) to a full PyObject.
      An int PyObject is 28 bytes.  So each int costs ~36 bytes.

array.array: Stores raw C values contiguously.
      An 'i' (signed int) is 4 bytes.  An 'l' (signed long) is 8 bytes.
      No per-element PyObject overhead.

Java parallel: int[] (primitive array) vs Integer[] (boxed array).
               array.array is like int[]; list is like Integer[].
"""


def demo_array_vs_list():
    print("=" * 70)
    print("DEMO 4: array.array vs list — Memory Comparison")
    print("=" * 70)

    N = 100_000
    int_list = list(range(N))
    int_array = array.array('l', range(N))

    list_size = sys.getsizeof(int_list) + sum(sys.getsizeof(x) for x in int_list[:100]) / 100 * N
    array_size = sys.getsizeof(int_array)

    print(f"  list of {N:,} ints:")
    print(f"    getsizeof(list) alone:   {sys.getsizeof(int_list):>12,} bytes (pointer array)")
    print(f"    + element overhead est:  {int(list_size):>12,} bytes (each int ~28 bytes)")

    print(f"\n  array.array('l', ...) of {N:,} ints:")
    print(f"    getsizeof(array):        {array_size:>12,} bytes (raw longs)")

    print(f"\n  Memory ratio: list / array ≈ {list_size / array_size:.1f}x")

    print(f"\n--- Type codes and sizes ---")
    for code, desc in [('b', 'signed char'), ('B', 'unsigned char'),
                       ('h', 'short'), ('H', 'unsigned short'),
                       ('i', 'signed int'), ('I', 'unsigned int'),
                       ('l', 'signed long'), ('L', 'unsigned long'),
                       ('q', 'signed long long'), ('Q', 'unsigned long long'),
                       ('f', 'float'), ('d', 'double')]:
        a = array.array(code)
        print(f"    '{code}' ({desc:>20}):  {a.itemsize} byte(s) per element")
    print()


"""
=============================================================================
5. memoryview — ZERO-COPY SLICING
=============================================================================

Normally, slicing a bytes/bytearray creates a NEW copy.
memoryview wraps the buffer and lets you slice WITHOUT copying.

USE CASE: Processing large binary data (network packets, file I/O, images)
          where you need to read sub-regions without copying megabytes.

Java parallel: ByteBuffer.slice() — creates a view into the same backing array.
"""


def demo_memoryview():
    print("=" * 70)
    print("DEMO 5: memoryview — Zero-Copy Slicing")
    print("=" * 70)

    data = bytearray(b"Hello, World! This is a binary buffer example.")

    regular_slice = data[7:12]
    mv = memoryview(data)
    mv_slice = mv[7:12]

    print(f"  Original:       {data}")
    print(f"  Regular slice:  {bytes(regular_slice)}  (NEW copy)")
    print(f"  memoryview:     {bytes(mv_slice)}  (zero-copy view)")

    print(f"\n  getsizeof(regular_slice):  {sys.getsizeof(regular_slice)} bytes")
    print(f"  getsizeof(mv_slice):       {sys.getsizeof(mv_slice)} bytes")
    print(f"  (memoryview object is larger, but it shares the underlying buffer)")

    mv_slice_write = mv[0:5]
    mv_slice_write[:] = b"HELLO"
    print(f"\n  After writing 'HELLO' via memoryview: {data}")
    print(f"  (Original data mutated — proves zero-copy!)")

    print(f"\n--- Large buffer example ---")
    big = bytearray(10_000_000)
    mv_big = memoryview(big)

    sub = mv_big[1_000_000:2_000_000]
    print(f"  10MB buffer, 1MB memoryview slice:")
    print(f"    getsizeof(slice): {sys.getsizeof(sub)} bytes (just the view object)")
    print(f"    No 1MB copy was made!")

    mv.release()
    mv_big.release()
    sub.release()
    print()


"""
=============================================================================
6. struct.pack/unpack — COMPACT BINARY REPRESENTATION
=============================================================================

struct converts between Python values and C-level binary data.
Useful for:
  - Network protocols (parsing headers)
  - Binary file formats
  - Compact in-memory storage of fixed-format records

Java parallel: ByteBuffer.putInt(), DataInputStream.readFloat(), etc.
"""


def demo_struct():
    print("=" * 70)
    print("DEMO 6: struct.pack/unpack — Compact Binary Records")
    print("=" * 70)

    record_format = '!I f 10s'

    user_id = 12345
    score = 98.5
    name = b"Alice"

    packed = struct.pack(record_format, user_id, score, name.ljust(10, b'\x00'))
    print(f"  Format: '{record_format}'")
    print(f"  Values: user_id={user_id}, score={score}, name={name}")
    print(f"  Packed: {packed}  ({len(packed)} bytes)")

    unpacked = struct.unpack(record_format, packed)
    print(f"  Unpacked: {unpacked}")
    cleaned_name = unpacked[2].rstrip(b'\x00').decode()
    print(f"  Name (cleaned): {cleaned_name}")

    print(f"\n--- Size comparison: struct vs dict ---")
    as_dict = {"user_id": user_id, "score": score, "name": "Alice"}
    dict_size = (sys.getsizeof(as_dict) +
                 sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in as_dict.items()))
    struct_size = len(packed)
    print(f"  Dict representation: ~{dict_size} bytes (deep)")
    print(f"  Struct packed:        {struct_size} bytes")
    print(f"  Ratio: dict / struct ≈ {dict_size / struct_size:.1f}x")
    print()


"""
=============================================================================
7. __sizeof__() — CUSTOM MEMORY REPORTING
=============================================================================

sys.getsizeof(obj) calls obj.__sizeof__() + garbage collector overhead.
You can implement __sizeof__ on your own classes to report accurate sizes.

WHY THIS MATTERS —
sys.getsizeof only counts the bytes of the object handed to it, so for a wrapper
class it reports the tiny Python shell (~40-56 bytes) while completely missing
the megabyte array.array or buffer the object actually owns. A profiler that
trusts the default getsizeof will then undercount your heaviest objects by 100x
and steer you at the wrong allocation. Overriding __sizeof__ to add the
referenced buffer's size makes getsizeof — and every tool built on it — tell the
truth about what your object really costs.
"""


class CompactBuffer:
    __slots__ = ('_data', '_count')

    def __init__(self, typecode, initial_data):
        self._data = array.array(typecode, initial_data)
        self._count = len(initial_data)

    def __sizeof__(self):
        base = object.__sizeof__(self)
        return base + sys.getsizeof(self._data)


def demo_sizeof_custom():
    print("=" * 70)
    print("DEMO 7: __sizeof__() — Custom Memory Reporting")
    print("=" * 70)

    buf = CompactBuffer('i', range(1000))
    print(f"  CompactBuffer(1000 ints):")
    print(f"    sys.getsizeof():  {sys.getsizeof(buf)} bytes")
    print(f"    __sizeof__():     {buf.__sizeof__()} bytes")

    print(f"\n--- Built-in __sizeof__ examples ---")
    for obj, label in [([1,2,3], "list [1,2,3]"),
                       ({1:2}, "dict {1:2}"),
                       ("hello", "str 'hello'"),
                       (b"hello", "bytes b'hello'")]:
        print(f"    {label:>20}  __sizeof__={obj.__sizeof__():>6}  "
              f"getsizeof={sys.getsizeof(obj):>6}  "
              f"diff={sys.getsizeof(obj) - obj.__sizeof__():>3} (GC overhead)")
    print()


"""
=============================================================================
8. FLYWEIGHT PATTERN — INTERN YOUR OWN OBJECTS
=============================================================================

The Flyweight pattern shares common state across many objects to save memory.
Python's string interning is a built-in flyweight.  You can do the same for
any immutable object.

Java parallel: Flyweight pattern is the same; also see Integer.valueOf(),
               Boolean.TRUE/FALSE.
"""


class Color:
    _cache = {}

    def __new__(cls, r, g, b):
        key = (r, g, b)
        if key not in cls._cache:
            instance = super().__new__(cls)
            instance.r = r
            instance.g = g
            instance.b = b
            cls._cache[key] = instance
        return cls._cache[key]

    def __repr__(self):
        return f"Color({self.r}, {self.g}, {self.b})"


def demo_flyweight():
    print("=" * 70)
    print("DEMO 8: Flyweight Pattern — Shared Object Instances")
    print("=" * 70)

    c1 = Color(255, 0, 0)
    c2 = Color(255, 0, 0)
    c3 = Color(0, 255, 0)

    print(f"  c1 = Color(255, 0, 0)  →  id={id(c1)}")
    print(f"  c2 = Color(255, 0, 0)  →  id={id(c2)}")
    print(f"  c3 = Color(0, 255, 0)  →  id={id(c3)}")
    print(f"  c1 is c2:  {c1 is c2}  (same object — flyweight!)")
    print(f"  c1 is c3:  {c1 is c3}  (different color)")

    pixels = [Color(255, 0, 0) for _ in range(100_000)]
    unique_ids = len(set(id(p) for p in pixels))
    print(f"\n  100K red pixels: {unique_ids} unique Color object(s)")
    print(f"  Memory for 100K pointers: {sys.getsizeof(pixels):,} bytes")
    print(f"  Without flyweight: 100K * ~{sys.getsizeof(object()) + 24} bytes = "
          f"{100_000 * (sys.getsizeof(object()) + 24):,} bytes")
    print()


"""
=============================================================================
9. MEMORY-EFFICIENT DATA STRUCTURES
=============================================================================

Choosing the right data structure can reduce memory by orders of magnitude.
"""


def demo_efficient_structures():
    print("=" * 70)
    print("DEMO 9: Memory-Efficient Data Structure Choices")
    print("=" * 70)

    N = 10_000

    print("--- tuple vs list (when immutable is sufficient) ---")
    lst = list(range(N))
    tpl = tuple(range(N))
    print(f"  list(range({N})): {sys.getsizeof(lst):>10,} bytes")
    print(f"  tuple(range({N})): {sys.getsizeof(tpl):>10,} bytes")
    print(f"  tuple is {sys.getsizeof(lst) - sys.getsizeof(tpl)} bytes smaller "
          f"(no over-allocation)")

    print(f"\n--- namedtuple vs class ---")

    Point = namedtuple('Point', ['x', 'y'])
    p_named = Point(1.0, 2.0)
    p_class = PointWithDict(1.0, 2.0)
    p_slots = PointWithSlots(1.0, 2.0)

    size_named = sys.getsizeof(p_named)
    size_class = sys.getsizeof(p_class) + sys.getsizeof(p_class.__dict__)
    size_slots = sys.getsizeof(p_slots)

    print(f"  namedtuple('Point', 'x y')(1, 2): {size_named} bytes")
    print(f"  Regular class instance:            {size_class} bytes")
    print(f"  __slots__ class instance:          {size_slots} bytes")

    print(f"\n--- deque vs list (for queue operations) ---")
    from collections import deque

    dq = deque(range(N))
    ls = list(range(N))
    print(f"  deque({N} items):  {sys.getsizeof(dq):>10,} bytes")
    print(f"  list({N} items):   {sys.getsizeof(ls):>10,} bytes")
    print(f"  deque advantage: O(1) popleft vs O(N) for list")

    print(f"\n--- frozenset vs set (hashable, usable as dict key) ---")
    s = frozenset(range(100))
    m = set(range(100))
    print(f"  frozenset(100): {sys.getsizeof(s):>6} bytes")
    print(f"  set(100):       {sys.getsizeof(m):>6} bytes")
    print(f"  frozenset is hashable: {hash(s) is not None}")
    print()


"""
=============================================================================
10. USING __del__ WISELY
=============================================================================

__del__ is called when the object's reference count drops to zero
(or when the garbage collector collects a cycle).

PROBLEMS WITH __del__:
  1. Unpredictable timing (especially in cycles — GC decides when).
  2. Can resurrect objects (by creating a new reference in __del__).
  3. Can prevent garbage collection of reference cycles entirely
     (in Python < 3.4, __del__ + cycle = memory leak; fixed in 3.4+).
  4. Exceptions in __del__ are silently ignored.

BEST PRACTICE: Use context managers (with statement) for cleanup.
               Use weakref.finalize() if you need destructor behavior.

Java parallel: finalize() is deprecated for the same reasons.
               Java recommends try-with-resources / Cleaner.
"""

import weakref


class ManagedResource:
    def __init__(self, name):
        self.name = name
        self._finalizer = weakref.finalize(self, self._cleanup, name)

    @staticmethod
    def _cleanup(name):
        print(f"    [cleanup] Resource '{name}' released via weakref.finalize")

    def close(self):
        self._finalizer()


class RiskyResource:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print(f"    [__del__] RiskyResource '{self.name}' — timing unpredictable!")


def demo_del_vs_finalize():
    print("=" * 70)
    print("DEMO 10: __del__ vs weakref.finalize()")
    print("=" * 70)

    print("  --- weakref.finalize (recommended) ---")
    r = ManagedResource("db_conn")
    r.close()

    print("\n  --- __del__ (risky, avoid in production) ---")
    r2 = RiskyResource("file_handle")
    del r2

    print("\n  --- Context manager is the best approach ---")
    class SafeFile:
        def __init__(self, name):
            self.name = name
            print(f"    [open] {name}")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            print(f"    [close] {self.name}  (guaranteed by __exit__)")

    with SafeFile("data.csv") as f:
        print(f"    [using] {f.name}")
    print()


"""
=============================================================================
11. BUFFER PROTOCOL AND ZERO-COPY OPERATIONS
=============================================================================

The buffer protocol lets objects expose their raw memory to other objects
without copying.  Types that support it: bytes, bytearray, array.array,
memoryview, numpy arrays, mmap, ctypes arrays.

Zero-copy chain:
  file → mmap → memoryview → struct.unpack_from
  (No intermediate copies at any step!)

Java parallel: FileChannel → MappedByteBuffer → .slice()
"""


def demo_buffer_protocol():
    print("=" * 70)
    print("DEMO 11: Buffer Protocol — Zero-Copy Chain")
    print("=" * 70)

    data = array.array('i', [10, 20, 30, 40, 50])
    mv = memoryview(data)

    print(f"  array.array('i', [10,20,30,40,50])")
    print(f"  memoryview format: {mv.format}, itemsize: {mv.itemsize}, "
          f"shape: {mv.shape}")
    print(f"  mv[2] = {mv[2]}  (direct access, no copy)")

    mv_cast = mv.cast('b')
    print(f"\n  Cast to bytes view: format={mv_cast.format}, "
          f"len={len(mv_cast)} bytes")
    print(f"  Raw bytes: {bytes(mv_cast)[:20]}...")

    raw = bytearray(struct.pack('!3I', 1, 2, 3))
    mv_raw = memoryview(raw)
    val = struct.unpack_from('!I', mv_raw, 4)
    print(f"\n  struct.unpack_from on memoryview: offset=4 → {val}")
    print(f"  (No copy — read directly from buffer)")

    mv.release()
    mv_cast.release()
    mv_raw.release()
    print()


"""
=============================================================================
12. JAVA COMPARISON — Memory Optimization Parallels
=============================================================================

┌──────────────────────────┬───────────────────────┬───────────────────────┐
│ Technique                │ Python                │ Java                  │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Eliminate per-object map │ __slots__             │ N/A (fields are fixed)│
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ String dedup             │ sys.intern()          │ String.intern()       │
│                          │                       │ -XX:+UseStringDedup   │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Lazy iteration           │ Generator expression  │ Stream<T>             │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Compact numeric array    │ array.array           │ int[] / float[]       │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Zero-copy buffer view    │ memoryview            │ ByteBuffer.slice()    │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Binary packing           │ struct.pack           │ ByteBuffer.putInt()   │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Flyweight / caching      │ __new__ + cache dict  │ Integer.valueOf()     │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Compressed pointers      │ N/A                   │ -XX:+UseCompressedOops│
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Destructor / cleanup     │ weakref.finalize()    │ Cleaner (post-Java 9) │
│                          │ context manager       │ try-with-resources    │
├──────────────────────────┼───────────────────────┼───────────────────────┤
│ Lightweight record       │ namedtuple / @dataclass│ record (Java 16+)   │
└──────────────────────────┴───────────────────────┴───────────────────────┘
"""


# ───────────────────────────────────────────────────────────────────────────
# Bonus: Dataclass with slots (Python 3.10+)
# ───────────────────────────────────────────────────────────────────────────

def demo_dataclass_slots():
    print("=" * 70)
    print("DEMO 12: dataclass with slots (Python 3.10+)")
    print("=" * 70)

    try:
        from dataclasses import dataclass

        @dataclass
        class RegularDC:
            x: float
            y: float
            z: float

        @dataclass(slots=True)
        class SlottedDC:
            x: float
            y: float
            z: float

        r = RegularDC(1.0, 2.0, 3.0)
        s = SlottedDC(1.0, 2.0, 3.0)

        r_size = sys.getsizeof(r) + sys.getsizeof(r.__dict__)
        s_size = sys.getsizeof(s)

        print(f"  @dataclass RegularDC:        {r_size} bytes (instance + dict)")
        print(f"  @dataclass(slots=True) DC:   {s_size} bytes")
        print(f"  Savings: {r_size - s_size} bytes per instance")
        print(f"  Has __dict__: regular={hasattr(r, '__dict__')}, "
              f"slotted={hasattr(s, '__dict__')}")

    except TypeError:
        print("  (slots=True requires Python 3.10+, skipping)")
    print()


# ═══════════════════════════════════════════════════════════════════════════
# MAIN — Run all demos
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    demo_slots_basics()
    demo_slots_mass_objects()
    demo_string_interning()
    demo_generator_vs_list()
    demo_array_vs_list()
    demo_memoryview()
    demo_struct()
    demo_sizeof_custom()
    demo_flyweight()
    demo_efficient_structures()
    demo_del_vs_finalize()
    demo_buffer_protocol()
    demo_dataclass_slots()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: __slots__ — eliminating per-instance __dict__ to shrink
#   object memory —
#   https://docs.python.org/3/reference/datamodel.html#slots
# - Python docs: sys.intern — deduplicating strings to cut memory for
#   repeated keys/labels —
#   https://docs.python.org/3/library/sys.html#sys.intern
# - Python docs: array module — compact homogeneous numeric storage vs. a
#   boxed list of ints —
#   https://docs.python.org/3/library/array.html
# =============================================================================
