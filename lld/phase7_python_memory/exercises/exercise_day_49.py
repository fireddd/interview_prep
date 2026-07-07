"""
Exercise — Module 1: Python's Memory Model
============================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_module_1.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: In CPython, where does the integer object for `x = 42` live?
    A) On the stack, like Java's int primitive
    B) On the heap — all Python objects live on the heap
    C) In the CPU register
    D) In the metaspace

Q2: What does `b = a` do in Python?
    A) Creates a copy of a's value and puts it in a new box called b
    B) Makes b point to the same object that a points to (name binding)
    C) Creates a new object with the same value
    D) Moves a's value into b, leaving a empty

Q3: What is the minimum memory size of a Python int on a 64-bit system?
    A) 4 bytes (like Java int)
    B) 8 bytes (like Java long)
    C) 28 bytes (PyObject header + value)
    D) 16 bytes (pointer only)

Q4: What does `a is b` check?
    A) Whether a and b have the same value (equality)
    B) Whether a and b point to the same object (identity)
    C) Whether a and b have the same type
    D) Whether a is an instance of b

Q5: Given `a = 100; b = 100`, what is `a is b`?
    A) True — 100 is in the small integer cache (-5 to 256)
    B) False — every assignment creates a new object
    C) Error — `is` doesn't work with integers
    D) Undefined behavior

Q6: Given `a = "hello"; b = "hello"`, what is `a is b`?
    A) True — identifier-like strings are interned
    B) False — strings are never cached
    C) True — all strings are interned
    D) Depends on the Python version only

Q7: What does sys.getsizeof([1, 2, 3]) measure?
    A) Total deep size including all elements
    B) Shallow size — the list object + array of pointers (not elements)
    C) Only the size of the elements
    D) The size of the list class definition

ANSWERS: Q1=B, Q2=B, Q3=C, Q4=B, Q5=A, Q6=A, Q7=B
"""

import sys


# =============================================================================
# EXERCISE 1: Name Binding Detective
# =============================================================================
# Predict what each print statement outputs, then verify by running.

def exercise_1_name_binding():
    """
    TODO: For each step below, predict the output BEFORE running.
    Fill in the expected values in the comments, then run to check.
    """
    a = [10, 20, 30]
    b = a
    # Predict: a is b → ???
    # Predict: id(a) == id(b) → ???

    b.append(40)
    # Predict: a → ???
    # Predict: len(a) → ???

    b = [10, 20, 30, 40]
    # Predict: a is b → ???
    # Predict: a → ???
    # Predict: b → ???

    pass  # TODO: Replace with your predictions and verification prints


# =============================================================================
# EXERCISE 2: Integer Cache Boundary Finder
# =============================================================================
# Write a function that empirically finds the boundaries of CPython's
# small integer cache by testing which integers share the same object.

def exercise_2_find_cache_boundaries():
    """
    TODO: Return a tuple (low, high) representing the range of integers
    that CPython caches (i.e., where `int(str(x)) is int(str(x))` may
    still return True, or use a more reliable method).

    Hint: For integers in the cache, creating them separately should give
    the same id. Test from -10 upward and from 260 downward.

    Expected result: (-5, 256)
    """
    low = 0   # TODO: find the lowest cached integer
    high = 0  # TODO: find the highest cached integer
    return (low, high)


# =============================================================================
# EXERCISE 3: Deep Size Calculator
# =============================================================================
# sys.getsizeof() returns shallow size. Write a function that calculates
# the TOTAL (deep) memory used by a nested data structure.

def exercise_3_deep_getsizeof(obj):
    """
    TODO: Calculate the total deep memory size of obj in bytes.
    Must handle: int, float, str, bytes, list, tuple, dict, set.
    Must handle circular references (don't infinite loop!).

    Args:
        obj: any Python object

    Returns:
        int: total bytes used by obj and all objects it references
    """
    return 0  # TODO: implement


# =============================================================================
# EXERCISE 4: Identity vs Equality Quiz Engine
# =============================================================================
# Create a function that generates test cases and checks if the user
# (or the code) can correctly predict `is` vs `==` results.

def exercise_4_identity_quiz():
    """
    TODO: Create a list of at least 5 test cases as tuples:
        (description, obj_a, obj_b, expected_is, expected_eq)

    Then iterate through them and verify each prediction.
    Print PASS/FAIL for each case.

    Example cases to include:
        - Two references to the same list
        - Two separate lists with same content
        - Small cached integers
        - Large integers
        - Interned vs non-interned strings
    """
    test_cases = []  # TODO: fill in test cases
    pass


# =============================================================================
# EXERCISE 5: Memory Usage Profiler
# =============================================================================
# Compare memory usage of different representations of the same data.

def exercise_5_memory_comparison():
    """
    TODO: For a dataset of 1000 (x, y) coordinate pairs:
    1. Store as a list of tuples: [(0, 0), (1, 1), ...]
    2. Store as a list of dicts: [{'x': 0, 'y': 0}, ...]
    3. Store as two separate lists: xs = [...], ys = [...]
    4. Store as a list of lists: [[0, 0], [1, 1], ...]

    For each representation, calculate the DEEP total memory usage.
    Print a comparison table showing which is most memory-efficient.
    """
    pass  # TODO: implement


# =============================================================================
#                           SOLUTIONS
# =============================================================================


def solution_1_name_binding():
    a = [10, 20, 30]
    b = a
    print(f"  a is b → {a is b}")
    print(f"  id(a) == id(b) → {id(a) == id(b)}")

    b.append(40)
    print(f"  After b.append(40): a → {a}")
    print(f"  len(a) → {len(a)}")

    b = [10, 20, 30, 40]
    print(f"  After b = [10,20,30,40]: a is b → {a is b}")
    print(f"  a → {a}")
    print(f"  b → {b}")

    print(f"\n  EXPLANATION:")
    print(f"  - b = a makes both point to SAME list → a is b = True")
    print(f"  - b.append(40) mutates the shared list → a sees it too")
    print(f"  - b = [10,20,30,40] REBINDS b to a NEW list → a is b = False")
    print(f"  - a still points to the original list (now [10,20,30,40])")


def solution_2_find_cache_boundaries():
    low = 0
    for i in range(0, -300, -1):
        a = i
        b = int(str(i))
        if a is not b:
            low = i + 1
            break

    high = 0
    for i in range(0, 500):
        a = i
        b = int(str(i))
        if a is not b:
            high = i - 1
            break

    return (low, high)


def solution_3_deep_getsizeof(obj, _seen=None):
    if _seen is None:
        _seen = set()

    obj_id = id(obj)
    if obj_id in _seen:
        return 0
    _seen.add(obj_id)

    size = sys.getsizeof(obj)

    if isinstance(obj, dict):
        for k, v in obj.items():
            size += solution_3_deep_getsizeof(k, _seen)
            size += solution_3_deep_getsizeof(v, _seen)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            size += solution_3_deep_getsizeof(item, _seen)

    return size


def solution_4_identity_quiz():
    a_list = [1, 2, 3]
    b_list = a_list
    c_list = [1, 2, 3]

    test_cases = [
        ("Same list (alias)", a_list, b_list, True, True),
        ("Equal lists (diff objects)", a_list, c_list, False, True),
        ("Small int (cached)", 100, 100, True, True),
        ("Large int (separate creation)", int("1000"), int("1000"), False, True),
        ("Interned string", "hello", "hello", True, True),
        ("None singleton", None, None, True, True),
        ("Empty tuple", (), (), True, True),
        ("Bool True is True", True, True, True, True),
    ]

    passed = 0
    for desc, obj_a, obj_b, exp_is, exp_eq in test_cases:
        actual_is = obj_a is obj_b
        actual_eq = obj_a == obj_b
        is_ok = actual_is == exp_is
        eq_ok = actual_eq == exp_eq
        status = "PASS" if (is_ok and eq_ok) else "FAIL"
        if status == "PASS":
            passed += 1
        print(f"  [{status}] {desc:35s} "
              f"is={actual_is!s:5s} (exp {exp_is!s:5s})  "
              f"=={actual_eq!s:5s} (exp {exp_eq!s:5s})")

    print(f"\n  Score: {passed}/{len(test_cases)}")


def solution_5_memory_comparison():
    n = 1000

    tuples = [(i, i * 2) for i in range(n)]
    dicts = [{"x": i, "y": i * 2} for i in range(n)]
    xs = list(range(n))
    ys = [i * 2 for i in range(n)]
    lists = [[i, i * 2] for i in range(n)]

    results = {
        "List of tuples": solution_3_deep_getsizeof(tuples),
        "List of dicts": solution_3_deep_getsizeof(dicts),
        "Two lists (xs+ys)": (solution_3_deep_getsizeof(xs) +
                              solution_3_deep_getsizeof(ys)),
        "List of lists": solution_3_deep_getsizeof(lists),
    }

    print(f"  {'Representation':<25s} {'Memory (bytes)':>15s} {'Ratio':>10s}")
    print(f"  {'-'*25} {'-'*15} {'-'*10}")

    min_size = min(results.values())
    for name, size in sorted(results.items(), key=lambda x: x[1]):
        ratio = size / min_size
        print(f"  {name:<25s} {size:>15,d} {ratio:>9.2f}x")

    print(f"\n  Two separate lists is most efficient (array of pointers")
    print(f"  + shared small-int cache for values < 257).")


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: name binding is aliasing, rebinding breaks the alias ---
    a = [10, 20, 30]
    b = a
    assert a is b, "b = a must alias the same list object"
    b.append(40)
    assert a == [10, 20, 30, 40], "mutation through alias is visible via a"
    b = [10, 20, 30, 40]
    assert a is not b, "rebinding b must not affect what a points to"
    assert a == [10, 20, 30, 40]

    # --- Exercise 2: small-int cache boundaries are deterministic ---
    assert solution_2_find_cache_boundaries() == (-5, 256)
    x, y = 100, 100
    assert x is y, "small ints (-5..256) share one cached object"
    assert int("1000") is not int("1000"), "large ints are not cached"

    # --- Exercise 3: deep size exceeds shallow, and cycles terminate ---
    nested = {"a": [1, 2, 3], "b": {"c": [4, 5], "d": "hello"}}
    assert solution_3_deep_getsizeof(nested) > sys.getsizeof(nested)
    circular = [1, 2]
    circular.append(circular)
    size = solution_3_deep_getsizeof(circular)  # must not infinite-loop
    assert isinstance(size, int) and size > 0

    # --- Exercise 4: identity vs equality invariants ---
    same = [1, 2, 3]
    assert (same is same) and (same == same)
    other = [1, 2, 3]
    assert (same is not other) and (same == other)
    assert (None is None) and (() is ())


if __name__ == "__main__":
    print("=" * 70)
    print("EXERCISE MODULE 1: Python's Memory Model — Solutions")
    print("=" * 70)

    print(f"\n{'='*70}")
    print("SOLUTION 1: Name Binding Detective")
    print(f"{'='*70}")
    solution_1_name_binding()

    print(f"\n{'='*70}")
    print("SOLUTION 2: Integer Cache Boundary Finder")
    print(f"{'='*70}")
    low, high = solution_2_find_cache_boundaries()
    print(f"  Cache range found: ({low}, {high})")
    print(f"  Expected: (-5, 256)")

    print(f"\n{'='*70}")
    print("SOLUTION 3: Deep Size Calculator")
    print(f"{'='*70}")
    nested = {"a": [1, 2, 3], "b": {"c": [4, 5], "d": "hello"}}
    shallow = sys.getsizeof(nested)
    deep = solution_3_deep_getsizeof(nested)
    print(f"  Object: {nested}")
    print(f"  Shallow size: {shallow} bytes")
    print(f"  Deep size:    {deep} bytes")
    print(f"  Difference:   {deep - shallow} bytes (nested objects)")

    circular = [1, 2]
    circular.append(circular)
    deep_circ = solution_3_deep_getsizeof(circular)
    print(f"\n  Circular list: deep size = {deep_circ} bytes (no infinite loop!)")

    print(f"\n{'='*70}")
    print("SOLUTION 4: Identity vs Equality Quiz")
    print(f"{'='*70}")
    solution_4_identity_quiz()

    print(f"\n{'='*70}")
    print("SOLUTION 5: Memory Usage Profiler")
    print(f"{'='*70}")
    solution_5_memory_comparison()

    print(f"\n{'='*70}")
    print("ALL EXERCISES COMPLETE")
    print(f"{'='*70}")

    _verify()
    print("[OK] exercise_day_49.py verification passed")
