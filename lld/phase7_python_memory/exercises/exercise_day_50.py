"""
Exercise — Module 2: Reference Counting
============================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_module_2.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What is the PRIMARY garbage collection mechanism in CPython?
    A) Mark-and-sweep (like Java)
    B) Reference counting — every object has an ob_refcnt field
    C) Generational GC
    D) Manual memory management

Q2: Why does sys.getrefcount(obj) always return at least 2?
    A) Python keeps a secret backup reference
    B) The function argument itself is a reference (+1)
    C) The GC holds an extra reference
    D) It counts the variable name as two references

Q3: Which operation INCREASES an object's reference count?
    A) del obj
    B) obj = None (on the old object)
    C) my_list.append(obj)
    D) Function returning (on local variables)

Q4: When does an object get freed in CPython?
    A) When the garbage collector runs its next cycle
    B) Immediately when its reference count drops to 0
    C) At program exit only
    D) When memory pressure triggers cleanup

Q5: What is the fundamental problem with reference counting?
    A) It's too slow
    B) It uses too much memory
    C) It cannot detect circular references (A→B→A)
    D) It doesn't work with threads

Q6: What does weakref.ref(obj) do differently from a normal reference?
    A) It creates a copy of the object
    B) It creates a reference that does NOT increment refcount
    C) It makes the object immutable
    D) It moves the object to a different generation

Q7: In Python, when is __del__ called?
    A) Only when gc.collect() runs
    B) When the reference count reaches 0 (or cycle GC collects it)
    C) Only at program exit
    D) When you call del obj (always, regardless of other references)

ANSWERS: Q1=B, Q2=B, Q3=C, Q4=B, Q5=C, Q6=B, Q7=B
"""

import sys
import weakref


# =============================================================================
# EXERCISE 1: Reference Count Tracker
# =============================================================================
# Create a class that wraps an object and prints a message every time
# the reference count changes.

def exercise_1_refcount_tracker():
    """
    TODO: Create a function that takes an object and performs these steps:
    1. Print initial refcount
    2. Create an alias → print new refcount
    3. Add to a list → print new refcount
    4. Add to a dict → print new refcount
    5. Delete the alias → print new refcount
    6. Clear the list → print new refcount
    7. Delete the dict → print new refcount

    For each step, print the operation and resulting refcount.
    Use sys.getrefcount(obj) - 1 for the "true" count.
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 2: Circular Reference Detector
# =============================================================================
# Write a function that checks if two objects reference each other.

def exercise_2_has_circular_ref(obj_a, obj_b):
    """
    TODO: Return True if obj_a references obj_b AND obj_b references obj_a.

    Check the object's __dict__ (if it has one) and if the object is a
    container (list, dict, tuple, set), check its contents.

    Args:
        obj_a: any Python object
        obj_b: any Python object

    Returns:
        bool: True if circular reference exists between obj_a and obj_b
    """
    return False  # TODO: implement


# =============================================================================
# EXERCISE 3: Reference Count Puzzle
# =============================================================================
# Predict the reference count at each step WITHOUT running the code.

def exercise_3_refcount_puzzle():
    """
    TODO: For each step below, predict the refcount of the target object
    BEFORE running. Write your predictions as comments, then verify.

    The "true" refcount is sys.getrefcount(obj) - 1.
    """
    # Step 1: x = object()
    # Predict refcount of x's object: ???

    # Step 2: y = x
    # Predict: ???

    # Step 3: z = [x, x, x]
    # Predict: ???

    # Step 4: del y
    # Predict: ???

    # Step 5: z.pop()
    # Predict: ???

    # Step 6: z = None
    # Predict: ???

    pass  # TODO: fill in predictions and verify


# =============================================================================
# EXERCISE 4: Custom Destructor Logger
# =============================================================================
# Create a class that logs its creation and destruction to understand
# when objects get freed.

def exercise_4_destructor_logger():
    """
    TODO: Create a class `Tracked` with:
    - __init__(self, name): stores name, prints "[CREATED] {name}"
    - __del__(self): prints "[DESTROYED] {name}"

    Then demonstrate:
    1. Normal destruction (create and del)
    2. Scope exit destruction (create in a function, let it go out of scope)
    3. Reassignment destruction (a = Tracked("x"), then a = Tracked("y"))
    4. Circular reference (a.ref = b, b.ref = a) — show they DON'T get
       destroyed by ref counting alone.
    """
    pass  # TODO: implement


# =============================================================================
# EXERCISE 5: Weak Reference Cache
# =============================================================================
# Implement a simple cache using weak references that automatically
# removes entries when objects are garbage collected.

def exercise_5_weak_cache():
    """
    TODO: Implement a class `WeakCache` with:
    - put(key, value): store value with a weak reference
    - get(key): return value if still alive, None if collected
    - size(): return number of still-alive entries
    - alive_keys(): return list of keys whose values are still alive

    Use weakref.ref() with a callback to clean up dead entries.

    Demo: Store 5 objects, delete 3 of them, show that the cache
    automatically reflects the change.
    """
    pass  # TODO: implement


# =============================================================================
#                           SOLUTIONS
# =============================================================================


def solution_1_refcount_tracker():
    class MyObj:
        pass

    obj = MyObj()
    print(f"  1. obj = MyObj()           → refcount = {sys.getrefcount(obj) - 1}")

    alias = obj
    print(f"  2. alias = obj             → refcount = {sys.getrefcount(obj) - 1}")

    my_list = [obj]
    print(f"  3. my_list = [obj]         → refcount = {sys.getrefcount(obj) - 1}")

    my_dict = {"k": obj}
    print(f"  4. my_dict = {{'k': obj}}    → refcount = {sys.getrefcount(obj) - 1}")

    del alias
    print(f"  5. del alias               → refcount = {sys.getrefcount(obj) - 1}")

    my_list.clear()
    print(f"  6. my_list.clear()         → refcount = {sys.getrefcount(obj) - 1}")

    del my_dict
    print(f"  7. del my_dict             → refcount = {sys.getrefcount(obj) - 1}")


def solution_2_has_circular_ref(obj_a, obj_b):
    def references(source, target):
        target_id = id(target)

        if hasattr(source, '__dict__'):
            for v in source.__dict__.values():
                if id(v) == target_id:
                    return True

        if isinstance(source, dict):
            for v in source.values():
                if id(v) == target_id:
                    return True
        elif isinstance(source, (list, tuple, set, frozenset)):
            for item in source:
                if id(item) == target_id:
                    return True

        return False

    return references(obj_a, obj_b) and references(obj_b, obj_a)


def solution_3_refcount_puzzle():
    x = object()
    rc = sys.getrefcount(x) - 1
    print(f"  Step 1: x = object()       → refcount = {rc}  (expected: 1)")

    y = x
    rc = sys.getrefcount(x) - 1
    print(f"  Step 2: y = x              → refcount = {rc}  (expected: 2)")

    z = [x, x, x]
    rc = sys.getrefcount(x) - 1
    print(f"  Step 3: z = [x, x, x]     → refcount = {rc}  (expected: 5)")

    del y
    rc = sys.getrefcount(x) - 1
    print(f"  Step 4: del y              → refcount = {rc}  (expected: 4)")

    z.pop()
    rc = sys.getrefcount(x) - 1
    print(f"  Step 5: z.pop()            → refcount = {rc}  (expected: 3)")

    z = None
    rc = sys.getrefcount(x) - 1
    print(f"  Step 6: z = None           → refcount = {rc}  (expected: 1)")


def solution_4_destructor_logger():
    import gc

    class Tracked:
        def __init__(self, name):
            self.name = name
            self.ref = None
            print(f"  [CREATED]   {name}")

        def __del__(self):
            print(f"  [DESTROYED] {self.name}")

    print("  --- Normal destruction ---")
    t = Tracked("temp")
    del t

    print("\n  --- Scope exit destruction ---")
    def create_in_scope():
        local = Tracked("local_obj")
        print(f"  Inside function, local exists")
    create_in_scope()
    print(f"  Function returned — local was destroyed")

    print("\n  --- Reassignment destruction ---")
    a = Tracked("first")
    a = Tracked("second")
    print(f"  'first' was destroyed when a was reassigned")
    del a

    print("\n  --- Circular reference (NOT destroyed by refcount) ---")
    gc.disable()
    c1 = Tracked("cycle_A")
    c2 = Tracked("cycle_B")
    c1.ref = c2
    c2.ref = c1
    weak1 = weakref.ref(c1)
    weak2 = weakref.ref(c2)
    del c1, c2
    print(f"  After del c1, c2:")
    print(f"  cycle_A alive? {weak1() is not None}")
    print(f"  cycle_B alive? {weak2() is not None}")
    print(f"  (They survive because of circular refs!)")
    gc.enable()
    gc.collect()
    print(f"  After gc.collect(): cycle_A alive? {weak1() is not None}")


class SolutionWeakCache:
    def __init__(self):
        self._store = {}

    def _make_remover(self, key):
        def remove(_ref):
            self._store.pop(key, None)
        return remove

    def put(self, key, value):
        self._store[key] = weakref.ref(value, self._make_remover(key))

    def get(self, key):
        ref = self._store.get(key)
        if ref is not None:
            return ref()
        return None

    def size(self):
        return sum(1 for ref in self._store.values() if ref() is not None)

    def alive_keys(self):
        return [k for k, ref in self._store.items() if ref() is not None]


def solution_5_weak_cache():
    class CacheItem:
        def __init__(self, name):
            self.name = name
        def __repr__(self):
            return f"CacheItem({self.name})"

    cache = SolutionWeakCache()

    items = {}
    for i in range(5):
        name = f"item_{i}"
        items[name] = CacheItem(name)
        cache.put(name, items[name])

    print(f"  Added 5 items to WeakCache")
    print(f"  Cache size: {cache.size()}")
    print(f"  Alive keys: {cache.alive_keys()}")

    del items["item_1"]
    del items["item_3"]
    del items["item_4"]

    print(f"\n  Deleted items 1, 3, 4 (strong refs removed)")
    print(f"  Cache size: {cache.size()}")
    print(f"  Alive keys: {cache.alive_keys()}")
    print(f"  cache.get('item_0') → {cache.get('item_0')}")
    print(f"  cache.get('item_1') → {cache.get('item_1')}  (collected!)")
    print(f"  cache.get('item_2') → {cache.get('item_2')}")


def _verify():
    """Deterministic self-checks for the reference solutions."""
    import gc

    # --- Exercise 2: circular reference detector ---
    class Node:
        def __init__(self, name):
            self.name = name
            self.partner = None

    a, b = Node("A"), Node("B")
    a.partner = b
    b.partner = a
    assert solution_2_has_circular_ref(a, b) is True, "A<->B is circular"

    c, d = Node("C"), Node("D")
    c.partner = d  # one-way only
    assert solution_2_has_circular_ref(c, d) is False, "C->D is not circular"

    la, lb = [1], [2]
    la.append(lb)
    lb.append(la)
    assert solution_2_has_circular_ref(la, lb) is True, "list<->list is circular"

    # --- Exercise 5: weak cache reflects collection of its values ---
    class Item:
        pass

    cache = SolutionWeakCache()
    obj = Item()
    cache.put("k", obj)
    assert cache.get("k") is obj
    assert cache.size() == 1
    assert cache.alive_keys() == ["k"]
    del obj
    gc.collect()
    assert cache.get("k") is None, "value collected -> weak cache returns None"
    assert cache.size() == 0
    assert cache.alive_keys() == []

    # --- Weakref invariant: dead referent dereferences to None ---
    live = Item()
    wr = weakref.ref(live)
    assert wr() is live
    del live
    gc.collect()
    assert wr() is None


if __name__ == "__main__":
    print("=" * 70)
    print("EXERCISE MODULE 2: Reference Counting — Solutions")
    print("=" * 70)

    print(f"\n{'='*70}")
    print("SOLUTION 1: Reference Count Tracker")
    print(f"{'='*70}")
    solution_1_refcount_tracker()

    print(f"\n{'='*70}")
    print("SOLUTION 2: Circular Reference Detector")
    print(f"{'='*70}")

    class Node:
        def __init__(self, name):
            self.name = name
            self.partner = None

    a, b = Node("A"), Node("B")
    a.partner = b
    b.partner = a
    print(f"  A ↔ B (circular): {solution_2_has_circular_ref(a, b)}")

    c, d = Node("C"), Node("D")
    c.partner = d
    print(f"  C → D (one-way):  {solution_2_has_circular_ref(c, d)}")

    list_a = [1, 2]
    list_b = [3, 4]
    list_a.append(list_b)
    list_b.append(list_a)
    print(f"  list_a ↔ list_b:  {solution_2_has_circular_ref(list_a, list_b)}")

    print(f"\n{'='*70}")
    print("SOLUTION 3: Reference Count Puzzle")
    print(f"{'='*70}")
    solution_3_refcount_puzzle()

    print(f"\n{'='*70}")
    print("SOLUTION 4: Destructor Logger")
    print(f"{'='*70}")
    solution_4_destructor_logger()

    print(f"\n{'='*70}")
    print("SOLUTION 5: Weak Reference Cache")
    print(f"{'='*70}")
    solution_5_weak_cache()

    print(f"\n{'='*70}")
    print("ALL EXERCISES COMPLETE")
    print(f"{'='*70}")

    _verify()
    print("[OK] exercise_day_50.py verification passed")
