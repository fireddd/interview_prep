"""
Exercise: Module 5 — Memory Optimization Techniques
=====================================================

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What does __slots__ eliminate from each instance?
    a) The type pointer
    b) The reference count
    c) The __dict__ (per-instance attribute dictionary)
    d) The __class__ attribute

Q2: What is the approximate memory overhead of an empty __dict__?
    a) 8 bytes
    b) 28 bytes
    c) 56-104 bytes (depending on Python version)
    d) 256 bytes

Q3: What does sys.intern() do?
    a) Copies a string to the heap
    b) Ensures only one copy of the string exists in memory
    c) Encrypts the string
    d) Converts the string to bytes

Q4: How much memory does a generator expression (x for x in range(1M)) use?
    a) Proportional to 1M elements
    b) Constant / O(1) — only one item at a time
    c) Half of a list
    d) Depends on the value of x

Q5: What is the per-element overhead of array.array('i') vs a list of ints?
    a) array: 28 bytes each, list: 4 bytes each
    b) array: 4 bytes each, list: ~36 bytes each (pointer + PyObject)
    c) They use the same amount
    d) array: 1 byte each, list: 8 bytes each

Q6: What does memoryview provide?
    a) A deep copy of binary data
    b) A compressed version of the data
    c) A zero-copy view into the underlying buffer
    d) An encrypted view of memory

Q7: Why should you avoid __del__ for resource cleanup?
    a) __del__ doesn't exist in Python
    b) __del__ has unpredictable timing, especially with reference cycles
    c) __del__ causes immediate program exit
    d) __del__ only works on Linux

Answers: Q1=c, Q2=c, Q3=b, Q4=b, Q5=b, Q6=c, Q7=b

=============================================================================
EXERCISES
=============================================================================
"""

import sys
import gc
import array
import struct
from collections import namedtuple


# ---------------------------------------------------------------------------
# Exercise 1: Memory-Efficient Record Class
# ---------------------------------------------------------------------------
# Design a class to store employee records that minimizes per-instance memory.
# Compare three approaches: regular class, __slots__ class, and namedtuple.
# Create 100,000 instances of each and measure memory usage.

class EmployeeRegular:
    """Regular class — each instance has __dict__."""

    def __init__(self, emp_id: int, name: str, department: str, salary: float):
        pass


class EmployeeSlots:
    """TODO: Implement with __slots__ for emp_id, name, department, salary."""

    def __init__(self, emp_id: int, name: str, department: str, salary: float):
        pass


def compare_employee_memory(n: int = 100_000):
    """TODO: Create n instances of each employee type and compare memory.

    Returns:
        dict with keys "regular", "slots", "namedtuple", each mapping to
        the total estimated memory in bytes.
        Estimate: n * (sys.getsizeof(instance) + sys.getsizeof(__dict__) if present)
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2: String Interning Benchmark
# ---------------------------------------------------------------------------
# Simulate reading 500K "records" where each has a status field.
# Status values repeat heavily: "active", "inactive", "pending", "archived".
# Compare memory when strings are interned vs not interned.

def build_status_list_raw(n: int = 500_000) -> list:
    """TODO: Build a list of n status strings by cycling through the 4 values.
    Create each string by concatenating parts (e.g., "act" + "ive") so
    Python does NOT auto-intern them.

    Returns: list of status strings (NOT interned)
    """
    pass


def build_status_list_interned(n: int = 500_000) -> list:
    """TODO: Same as above, but sys.intern() each string.

    Returns: list of interned status strings
    """
    pass


def compare_interning(n: int = 500_000):
    """TODO: Build both lists, count unique object ids in each.

    Returns:
        dict with:
            - "raw_unique_objects": number of unique string objects in raw list
            - "interned_unique_objects": number of unique string objects in interned list
            - "raw_list_size": sys.getsizeof of the raw list
            - "interned_list_size": sys.getsizeof of the interned list
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Compact Binary Record Store
# ---------------------------------------------------------------------------
# Store records as packed binary using struct instead of dicts/objects.
# Each record: user_id (uint32), score (float32), name (16 bytes, padded).

RECORD_FORMAT = '!I f 16s'
RECORD_SIZE = struct.calcsize(RECORD_FORMAT)


def pack_record(user_id: int, score: float, name: str) -> bytes:
    """TODO: Pack a single record into bytes using RECORD_FORMAT.
    Pad/truncate name to exactly 16 bytes (UTF-8, null-padded).
    """
    pass


def unpack_record(data: bytes) -> dict:
    """TODO: Unpack bytes into a dict with keys: user_id, score, name.
    Strip null bytes from name and decode to str.
    """
    pass


class BinaryRecordStore:
    """TODO: A memory-efficient store using a bytearray as backing storage.

    __init__(): initialize empty bytearray
    append(user_id, score, name): pack and append record
    get(index) -> dict: unpack record at given index
    __len__(): return number of records
    total_bytes(): return len of backing bytearray
    """

    def __init__(self):
        pass

    def append(self, user_id: int, score: float, name: str):
        pass

    def get(self, index: int) -> dict:
        pass

    def __len__(self) -> int:
        pass

    def total_bytes(self) -> int:
        pass


# ---------------------------------------------------------------------------
# Exercise 4: Generator Pipeline for Large Data Processing
# ---------------------------------------------------------------------------
# Process a "log file" of 1M lines without loading all into memory.
# Pipeline: generate lines → filter errors → extract timestamps → count.

def generate_log_lines(n: int = 1_000_000):
    """TODO: Generator that yields n log lines.
    Format: "{line_number}|{level}|{message}"
    level cycles through: "INFO", "WARN", "ERROR", "DEBUG"
    message: "event_{line_number}"

    Yield one line at a time (generator, NOT a list).
    """
    pass


def filter_errors(lines):
    """TODO: Generator that yields only lines containing "|ERROR|".
    """
    pass


def extract_line_numbers(lines):
    """TODO: Generator that extracts the line number (int) from each line.
    Line format: "{line_number}|{level}|{message}"
    """
    pass


def process_pipeline(n: int = 1_000_000) -> dict:
    """TODO: Chain the generators: generate → filter_errors → extract_line_numbers.
    Consume the pipeline, collecting the count of error lines and the sum
    of their line numbers.

    Returns:
        dict with "error_count" and "line_number_sum"

    KEY POINT: At no point should all 1M lines be in memory at once.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 5: Flyweight Color Palette
# ---------------------------------------------------------------------------
# Implement a flyweight color class that ensures only one instance per
# unique (r, g, b) combination.  Track how many unique colors are created.

class FlyweightColor:
    """TODO: Implement a flyweight color.

    Use __new__ with a class-level _cache dict.
    If (r, g, b) already in cache, return existing instance.
    Otherwise create new, store in cache, return it.

    Attributes: r, g, b (ints 0-255)
    Class method: cache_size() → number of unique colors cached
    Class method: clear_cache() → empty the cache
    """

    def __new__(cls, r: int, g: int, b: int):
        pass

    @classmethod
    def cache_size(cls) -> int:
        pass

    @classmethod
    def clear_cache(cls):
        pass


# =============================================================================
# SOLUTIONS
# =============================================================================


class SolutionEmployeeRegular:
    def __init__(self, emp_id: int, name: str, department: str, salary: float):
        self.emp_id = emp_id
        self.name = name
        self.department = department
        self.salary = salary


class SolutionEmployeeSlots:
    __slots__ = ('emp_id', 'name', 'department', 'salary')

    def __init__(self, emp_id: int, name: str, department: str, salary: float):
        self.emp_id = emp_id
        self.name = name
        self.department = department
        self.salary = salary


SolutionEmployeeNT = namedtuple('SolutionEmployeeNT',
                                ['emp_id', 'name', 'department', 'salary'])


def solution_compare_employee_memory(n: int = 100_000):
    gc.collect()

    regular = SolutionEmployeeRegular(1, "Alice", "Eng", 100000.0)
    slots = SolutionEmployeeSlots(1, "Alice", "Eng", 100000.0)
    nt = SolutionEmployeeNT(1, "Alice", "Eng", 100000.0)

    regular_per = sys.getsizeof(regular) + sys.getsizeof(regular.__dict__)
    slots_per = sys.getsizeof(slots)
    nt_per = sys.getsizeof(nt)

    return {
        "regular": {"per_instance": regular_per, "total_est": regular_per * n},
        "slots": {"per_instance": slots_per, "total_est": slots_per * n},
        "namedtuple": {"per_instance": nt_per, "total_est": nt_per * n},
    }


def solution_build_status_list_raw(n: int = 500_000) -> list:
    parts = [("act", "ive"), ("inact", "ive"), ("pend", "ing"), ("archiv", "ed")]
    result = []
    for i in range(n):
        a, b = parts[i % 4]
        result.append("".join([a, b]))
    return result


def solution_build_status_list_interned(n: int = 500_000) -> list:
    parts = [("act", "ive"), ("inact", "ive"), ("pend", "ing"), ("archiv", "ed")]
    canonical = [sys.intern("".join([a, b])) for a, b in parts]
    return [canonical[i % 4] for i in range(n)]


def solution_compare_interning(n: int = 500_000):
    raw = solution_build_status_list_raw(n)
    interned = solution_build_status_list_interned(n)

    raw_unique = len(set(id(s) for s in raw))
    interned_unique = len(set(id(s) for s in interned))

    return {
        "raw_unique_objects": raw_unique,
        "interned_unique_objects": interned_unique,
        "raw_list_size": sys.getsizeof(raw),
        "interned_list_size": sys.getsizeof(interned),
    }


def solution_pack_record(user_id: int, score: float, name: str) -> bytes:
    name_bytes = name.encode('utf-8')[:16].ljust(16, b'\x00')
    return struct.pack(RECORD_FORMAT, user_id, score, name_bytes)


def solution_unpack_record(data: bytes) -> dict:
    user_id, score, name_bytes = struct.unpack(RECORD_FORMAT, data)
    name = name_bytes.rstrip(b'\x00').decode('utf-8')
    return {"user_id": user_id, "score": score, "name": name}


class SolutionBinaryRecordStore:
    def __init__(self):
        self._data = bytearray()
        self._count = 0

    def append(self, user_id: int, score: float, name: str):
        self._data.extend(solution_pack_record(user_id, score, name))
        self._count += 1

    def get(self, index: int) -> dict:
        if index < 0 or index >= self._count:
            raise IndexError(f"Record index {index} out of range")
        offset = index * RECORD_SIZE
        chunk = bytes(self._data[offset:offset + RECORD_SIZE])
        return solution_unpack_record(chunk)

    def __len__(self) -> int:
        return self._count

    def total_bytes(self) -> int:
        return len(self._data)


def solution_generate_log_lines(n: int = 1_000_000):
    levels = ("INFO", "WARN", "ERROR", "DEBUG")
    for i in range(n):
        yield f"{i}|{levels[i % 4]}|event_{i}"


def solution_filter_errors(lines):
    for line in lines:
        if "|ERROR|" in line:
            yield line


def solution_extract_line_numbers(lines):
    for line in lines:
        yield int(line.split("|", 1)[0])


def solution_process_pipeline(n: int = 1_000_000) -> dict:
    lines = solution_generate_log_lines(n)
    errors = solution_filter_errors(lines)
    numbers = solution_extract_line_numbers(errors)

    count = 0
    total = 0
    for num in numbers:
        count += 1
        total += num

    return {"error_count": count, "line_number_sum": total}


class SolutionFlyweightColor:
    _cache = {}

    def __new__(cls, r: int, g: int, b: int):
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

    @classmethod
    def cache_size(cls) -> int:
        return len(cls._cache)

    @classmethod
    def clear_cache(cls):
        cls._cache.clear()


# =============================================================================
# VERIFICATION
# =============================================================================


def _verify():
    """Deterministic self-checks for the reference solutions."""
    import types

    # --- Exercise 1: __slots__ removes __dict__ and blocks new attributes ---
    s = SolutionEmployeeSlots(1, "Alice", "Eng", 100.0)
    assert not hasattr(s, "__dict__"), "__slots__ instance must have no __dict__"
    try:
        s.bonus = 10
        assert False, "assigning an unslotted attribute must raise"
    except AttributeError:
        pass
    r = SolutionEmployeeRegular(1, "Alice", "Eng", 100.0)
    assert hasattr(r, "__dict__"), "regular instance keeps a __dict__"

    # --- Exercise 2: interning collapses duplicates to one object each ---
    res = solution_compare_interning(1000)
    assert res["interned_unique_objects"] == 4, "4 canonical interned strings"
    assert res["raw_unique_objects"] > 4, "un-interned strings are distinct objects"

    # --- Exercise 3: struct pack/unpack round-trips ---
    packed = solution_pack_record(42, 3.5, "Alice")
    assert len(packed) == RECORD_SIZE
    rec = solution_unpack_record(packed)
    assert rec["user_id"] == 42
    assert abs(rec["score"] - 3.5) < 1e-6  # 3.5 is exact in float32
    assert rec["name"] == "Alice"

    store = SolutionBinaryRecordStore()
    store.append(1, 1.0, "x")
    store.append(2, 2.0, "y")
    assert len(store) == 2
    assert store.total_bytes() == 2 * RECORD_SIZE
    assert store.get(1)["user_id"] == 2
    try:
        store.get(5)
        assert False, "out-of-range get must raise"
    except IndexError:
        pass

    # --- Exercise 4: generator pipeline is lazy and counts correctly ---
    gen = solution_generate_log_lines(8)
    assert isinstance(gen, types.GeneratorType), "must be a generator, not a list"
    # levels cycle INFO, WARN, ERROR, DEBUG -> ERROR at i%4 == 2 -> i = 2, 6
    result = solution_process_pipeline(8)
    assert result["error_count"] == 2
    assert result["line_number_sum"] == 2 + 6

    # --- Exercise 5: flyweight returns one instance per (r, g, b) ---
    SolutionFlyweightColor.clear_cache()
    red1 = SolutionFlyweightColor(255, 0, 0)
    red2 = SolutionFlyweightColor(255, 0, 0)
    assert red1 is red2, "same rgb must share one flyweight instance"
    green = SolutionFlyweightColor(0, 255, 0)
    assert red1 is not green
    assert SolutionFlyweightColor.cache_size() == 2


# =============================================================================
# MAIN — Run the solutions
# =============================================================================

if __name__ == "__main__":

    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Memory-Efficient Employee Records")
    print("=" * 70)
    results = solution_compare_employee_memory(100_000)
    for kind, data in results.items():
        print(f"  {kind:>12}: {data['per_instance']:>6} bytes/instance  "
              f"→  {data['total_est']:>12,} bytes for 100K")
    slots_save = results["regular"]["total_est"] - results["slots"]["total_est"]
    pct = slots_save / results["regular"]["total_est"] * 100
    print(f"\n  __slots__ saves {slots_save:,} bytes ({pct:.1f}%) over regular")
    print()

    print("=" * 70)
    print("EXERCISE 2 SOLUTION: String Interning Benchmark")
    print("=" * 70)
    intern_results = solution_compare_interning(500_000)
    print(f"  Raw list    — unique string objects: {intern_results['raw_unique_objects']:>10,}")
    print(f"  Interned    — unique string objects: {intern_results['interned_unique_objects']:>10,}")
    print(f"  Raw list size:      {intern_results['raw_list_size']:>12,} bytes")
    print(f"  Interned list size: {intern_results['interned_list_size']:>12,} bytes")
    print(f"\n  Interning reduced unique objects from "
          f"{intern_results['raw_unique_objects']:,} → {intern_results['interned_unique_objects']}")
    print()

    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Binary Record Store")
    print("=" * 70)
    store = SolutionBinaryRecordStore()
    test_records = [
        (1, 95.5, "Alice"),
        (2, 87.3, "Bob"),
        (3, 92.1, "Charlie"),
        (4, 78.9, "Diana"),
        (5, 99.0, "Eve"),
    ]
    for uid, score, name in test_records:
        store.append(uid, score, name)

    print(f"  Records stored: {len(store)}")
    print(f"  Total bytes:    {store.total_bytes()} "
          f"({RECORD_SIZE} bytes/record × {len(store)})")

    for i in range(len(store)):
        rec = store.get(i)
        print(f"    [{i}] {rec}")

    N_BENCH = 10_000
    bench_store = SolutionBinaryRecordStore()
    for i in range(N_BENCH):
        bench_store.append(i, float(i) * 1.1, f"user_{i}")
    dict_est = N_BENCH * 240
    struct_actual = bench_store.total_bytes()
    print(f"\n  {N_BENCH:,} records:")
    print(f"    Binary store: {struct_actual:>12,} bytes")
    print(f"    Dict estimate: {dict_est:>12,} bytes (rough)")
    print(f"    Ratio: ~{dict_est / struct_actual:.1f}x savings")
    print()

    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Generator Pipeline")
    print("=" * 70)
    pipeline_result = solution_process_pipeline(1_000_000)
    print(f"  Processed 1,000,000 log lines via generator pipeline:")
    print(f"    Error lines found: {pipeline_result['error_count']:>12,}")
    print(f"    Sum of line nums:  {pipeline_result['line_number_sum']:>12,}")

    gen = solution_generate_log_lines(1_000_000)
    print(f"\n  Memory of generator object: {sys.getsizeof(gen)} bytes  (constant!)")
    print(f"  Equivalent list would be:   ~{1_000_000 * 40:,} bytes  (millions!)")
    del gen
    print()

    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Flyweight Color Palette")
    print("=" * 70)
    SolutionFlyweightColor.clear_cache()

    red1 = SolutionFlyweightColor(255, 0, 0)
    red2 = SolutionFlyweightColor(255, 0, 0)
    green = SolutionFlyweightColor(0, 255, 0)
    blue = SolutionFlyweightColor(0, 0, 255)

    print(f"  red1 = {red1},  id = {id(red1)}")
    print(f"  red2 = {red2},  id = {id(red2)}")
    print(f"  red1 is red2:  {red1 is red2}")
    print(f"  Unique colors in cache: {SolutionFlyweightColor.cache_size()}")

    pixels = [SolutionFlyweightColor(i % 3 * 127, (i * 7) % 256, (i * 13) % 256)
              for i in range(100_000)]
    unique_pixel_ids = len(set(id(p) for p in pixels))
    print(f"\n  Created 100K pixel colors:")
    print(f"    Unique color objects: {SolutionFlyweightColor.cache_size()}")
    print(f"    Unique ids in list:   {unique_pixel_ids}")
    print(f"    Memory for list:      {sys.getsizeof(pixels):,} bytes (pointers only)")
    without = 100_000 * sys.getsizeof(object())
    print(f"    Without flyweight:    ~{without:,} bytes")
    print()

    _verify()
    print("[OK] exercise_day_53.py verification passed")
