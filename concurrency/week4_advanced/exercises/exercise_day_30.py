"""
Exercise -- Day 30: Python Internals
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_64.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When a Python list needs to grow, what is the approximate over-allocation
    formula used by CPython?
    A) new_size = old_size * 2
    B) new_size = old_size + old_size // 8 + 6  (small constant adjustment)
    C) new_size = old_size + 1 (no over-allocation)
    D) new_size = old_size * 3

Q2: How many bytes does a Python int object with value 1 consume in
    CPython (64-bit)?
    A) 8 bytes (just the C long)
    B) 16 bytes (header + value)
    C) 28 bytes (object header + ob_digit array)
    D) 64 bytes (padded to cache line)

Q3: What range of integers does CPython pre-allocate and cache as
    singleton objects (small integer cache)?
    A) 0 to 255
    B) -5 to 256
    C) -128 to 127
    D) -1000 to 1000

Q4: What does gc.freeze() do?
    A) Pauses all garbage collection permanently
    B) Moves all currently tracked objects to a permanent generation so
       the GC never scans them again, reducing GC pause times
    C) Freezes the reference counts of all objects
    D) Converts all objects to immutable types

Q5: Why does CPython's reference counting mechanism work correctly
    without atomic increments on refcounts?
    A) Python objects are immutable so refcounts never change
    B) The GIL ensures only one thread executes bytecode at a time,
       so refcount updates are never concurrent
    C) CPython uses lock-free atomic operations on refcounts
    D) Each thread has its own copy of every object's refcount

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Growth is ~12.5% over-allocation plus a small constant.
Q2 = C  28 bytes: 8 (refcount) + 8 (type ptr) + 4 (ob_size) + 4 (ob_digit) + padding.
Q3 = B  CPython caches integers from -5 to 256 inclusive as singletons.
Q4 = B  gc.freeze() moves tracked objects out of GC generations permanently.
Q5 = B  The GIL serializes bytecode execution, protecting refcount updates.
"""

import sys
import gc
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Measure list growth pattern (capacity at each resize)
# =============================================================================
def exercise_1_list_growth_pattern():
    """
    TODO:
    Start with an empty list. Append elements one at a time up to 100
    elements. After each append, check sys.getsizeof(the_list).
    Record each size change (when the reported size increases).

    Build a list of tuples: [(length_at_resize, size_in_bytes), ...]
    showing each point where the list's allocated size jumped.

    Return: list of (length, size_bytes) tuples at each resize point.
    This reveals CPython's over-allocation strategy.
    """
    pass


# =============================================================================
# EXERCISE 2: Show reference counting with sys.getrefcount
# =============================================================================
def exercise_2_reference_counting():
    """
    TODO:
    - Create an object (e.g., a list: obj = [1, 2, 3]).
    - Record its refcount with sys.getrefcount(obj).
      (Note: getrefcount itself adds +1 temporary reference.)
    - Create 3 additional references (alias1 = obj, alias2 = obj, etc.)
    - Record refcount after each alias.
    - Delete each alias one by one, recording refcount after each del.
    - Put obj in a container (e.g., a dict), record refcount.
    - Remove from container, record refcount.

    Return: dict {"initial": int, "after_aliases": list[int],
                  "after_dels": list[int],
                  "in_container": int, "out_container": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Demonstrate small integer cache and string interning
# =============================================================================
def exercise_3_small_int_cache_and_interning():
    """
    TODO:
    - Show that integers in [-5, 256] are cached singletons:
      a = 256; b = 256 -> a is b should be True
      a = 257; b = 257 -> a is b should be False
      (use indirect construction to avoid compile-time folding,
      e.g., a = int("256"), b = int("256"))
    - Show that small negative ints are also cached:
      a = int("-5"); b = int("-5") -> a is b True
      a = int("-6"); b = int("-6") -> a is b False
    - Demonstrate string interning:
      a = "hello"; b = "hello" -> a is b (True, auto-interned)
      a = "hello world!"; b = "hello world!" -> may not be interned
      a = sys.intern("hello world!"); b = sys.intern("hello world!") -> True

    Return: dict with boolean results for each identity test.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_list_growth_pattern():
    lst = []
    prev_size = sys.getsizeof(lst)
    resize_points = [(0, prev_size)]

    for i in range(1, 101):
        lst.append(i)
        cur_size = sys.getsizeof(lst)
        if cur_size != prev_size:
            resize_points.append((i, cur_size))
            prev_size = cur_size

    print(f"[Solution 1] List resize points (length -> size in bytes):")
    for length, size in resize_points:
        n_slots = (size - sys.getsizeof([])) // 8  # each pointer is 8 bytes
        print(f"  len={length:3d}  size={size:5d} bytes  (~{n_slots} slots allocated)")
    print(f"  --> CPython over-allocates ~12.5% to amortize append to O(1).")
    return resize_points


def solution_2_reference_counting():
    obj = [1, 2, 3]
    initial = sys.getrefcount(obj)  # +1 for getrefcount arg

    after_aliases = []
    alias1 = obj
    after_aliases.append(sys.getrefcount(obj))
    alias2 = obj
    after_aliases.append(sys.getrefcount(obj))
    alias3 = obj
    after_aliases.append(sys.getrefcount(obj))

    after_dels = []
    del alias3
    after_dels.append(sys.getrefcount(obj))
    del alias2
    after_dels.append(sys.getrefcount(obj))
    del alias1
    after_dels.append(sys.getrefcount(obj))

    container = {"key": obj}
    in_container = sys.getrefcount(obj)
    del container
    out_container = sys.getrefcount(obj)

    result = {
        "initial": initial,
        "after_aliases": after_aliases,
        "after_dels": after_dels,
        "in_container": in_container,
        "out_container": out_container,
    }
    print(f"[Solution 2] Reference counting in action:")
    print(f"  Initial refcount:        {initial} (includes +1 from getrefcount)")
    print(f"  After adding 3 aliases:  {after_aliases}")
    print(f"  After deleting aliases:  {after_dels}")
    print(f"  After putting in dict:   {in_container}")
    print(f"  After removing from dict:{out_container}")
    print(f"  --> Each alias/container adds +1; each del/removal subtracts -1.")
    return result


def solution_3_small_int_cache_and_interning():
    # Small integer cache tests (use int() to avoid compile-time folding)
    a256 = int("256")
    b256 = int("256")
    cached_256 = a256 is b256

    a257 = int("257")
    b257 = int("257")
    cached_257 = a257 is b257

    a_neg5 = int("-5")
    b_neg5 = int("-5")
    cached_neg5 = a_neg5 is b_neg5

    a_neg6 = int("-6")
    b_neg6 = int("-6")
    cached_neg6 = a_neg6 is b_neg6

    # String interning tests
    s1 = "hello"
    s2 = "hello"
    simple_interned = s1 is s2

    # Use join to avoid compile-time interning
    s3 = " ".join(["hello", "world!"])
    s4 = " ".join(["hello", "world!"])
    complex_interned = s3 is s4

    s5 = sys.intern(s3)
    s6 = sys.intern(s4)
    force_interned = s5 is s6

    result = {
        "int_256_is_cached": cached_256,
        "int_257_is_cached": cached_257,
        "int_neg5_is_cached": cached_neg5,
        "int_neg6_is_cached": cached_neg6,
        "simple_str_interned": simple_interned,
        "complex_str_interned": complex_interned,
        "forced_intern_works": force_interned,
    }
    print(f"[Solution 3] Small integer cache and string interning:")
    print(f"  int('256') is int('256'):  {cached_256}  (in cache [-5..256])")
    print(f"  int('257') is int('257'):  {cached_257}  (outside cache)")
    print(f"  int('-5')  is int('-5'):   {cached_neg5}  (lower bound of cache)")
    print(f"  int('-6')  is int('-6'):   {cached_neg6}  (below cache)")
    print(f"  'hello' is 'hello':        {simple_interned}  (auto-interned)")
    print(f"  joined str is joined str:  {complex_interned}  (not interned)")
    print(f"  sys.intern() forces match: {force_interned}")
    print(f"  --> CPython caches small ints and auto-interns simple strings.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 64 Exercises -- Python Internals")
    print("=" * 60)

    print("\n--- Solution 1: List Growth Pattern ---")
    solution_1_list_growth_pattern()

    print("\n--- Solution 2: Reference Counting ---")
    solution_2_reference_counting()

    print("\n--- Solution 3: Small Integer Cache & String Interning ---")
    solution_3_small_int_cache_and_interning()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
