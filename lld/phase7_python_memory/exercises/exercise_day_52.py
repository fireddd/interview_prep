"""
Exercise: Module 4 — Memory Allocation Internals
==================================================

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What is the size of a pymalloc arena?
    a) 4 KB
    b) 64 KB
    c) 256 KB
    d) 1 MB

Q2: What is the maximum object size that pymalloc handles?
    a) 64 bytes
    b) 256 bytes
    c) 512 bytes
    d) 1024 bytes

Q3: What is the size class block increment in pymalloc?
    a) 4 bytes
    b) 8 bytes
    c) 16 bytes
    d) 32 bytes

Q4: When does CPython release an arena back to the OS?
    a) When the garbage collector runs
    b) When half the pools in the arena are empty
    c) When ALL pools in the arena are empty
    d) When sys.gc.collect() is called

Q5: What is the range of Python's small integer cache?
    a) 0 to 127
    b) -128 to 127 (like Java)
    c) -5 to 256
    d) -256 to 256

Q6: How does CPython's list handle growth on append()?
    a) Doubles the capacity each time
    b) Over-allocates by roughly 12.5%
    c) Adds exactly one slot per append
    d) Pre-allocates 1000 slots

Q7: Why can't CPython compact memory like the JVM?
    a) Python doesn't have a garbage collector
    b) Moving objects would invalidate C-level pointers to them
    c) Python objects are immutable
    d) The GIL prevents object movement

Answers: Q1=c, Q2=c, Q3=b, Q4=c, Q5=c, Q6=b, Q7=b

=============================================================================
EXERCISES
=============================================================================
"""

import sys
import gc
import struct


# ---------------------------------------------------------------------------
# Exercise 1: Size Class Calculator
# ---------------------------------------------------------------------------
# Implement pymalloc's size-class logic.
# Given a requested byte size (1-512), return:
#   - size_class_index (0-63)
#   - block_size (8, 16, 24, ... 512)
#   - blocks_per_pool (how many blocks fit in a 4 KB pool)
# For sizes > 512, return None (handled by malloc, not pymalloc).

def calculate_size_class(requested_bytes: int):
    """TODO: Implement pymalloc size class calculation.

    Args:
        requested_bytes: number of bytes requested (positive integer)

    Returns:
        tuple of (size_class_index, block_size, blocks_per_pool)
        or None if requested_bytes > 512 or <= 0
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Free List Simulator
# ---------------------------------------------------------------------------
# Simulate a simplified pymalloc pool with a free-block linked list.
# The pool has a fixed number of blocks.  Allocation returns the first
# free block.  Deallocation adds the block back to the front of the list.

class PoolSimulator:
    """TODO: Simulate a pymalloc pool.

    __init__(block_size, pool_size=4096):
        - Calculate total_blocks = pool_size // block_size
        - Initialize a free list containing block indices [0, 1, 2, ...]
        - Track allocated blocks (set)

    allocate() -> int:
        - Return the index of the next free block
        - Raise MemoryError if no free blocks

    deallocate(block_index: int):
        - Return block to front of free list
        - Raise ValueError if block wasn't allocated

    Properties/methods:
        - free_count: number of free blocks
        - allocated_count: number of allocated blocks
        - state: "empty" if all free, "full" if none free, "used" otherwise
    """

    def __init__(self, block_size: int, pool_size: int = 4096):
        pass

    def allocate(self) -> int:
        pass

    def deallocate(self, block_index: int):
        pass

    @property
    def free_count(self) -> int:
        pass

    @property
    def allocated_count(self) -> int:
        pass

    @property
    def state(self) -> str:
        pass


# ---------------------------------------------------------------------------
# Exercise 3: Arena Fragmentation Analyzer
# ---------------------------------------------------------------------------
# Given a list of arenas (each arena is a list of pool states),
# calculate fragmentation metrics.

def analyze_fragmentation(arenas: list[list[str]]):
    """TODO: Analyze memory fragmentation across arenas.

    Args:
        arenas: list of arenas, where each arena is a list of pool states.
                Pool state is one of: "full", "used", "empty"
                Example: [["full", "used", "empty"], ["empty", "empty", "empty"]]

    Returns:
        dict with keys:
            - "total_arenas": total number of arenas
            - "releasable_arenas": arenas where ALL pools are "empty"
            - "fragmented_arenas": arenas that have at least one "empty" pool
                                   but are NOT fully empty (stuck due to live data)
            - "total_pools": total pools across all arenas
            - "empty_pools": total empty pools
            - "wasted_pools": empty pools in fragmented arenas (can't be released)
            - "fragmentation_ratio": wasted_pools / total_pools (0.0 to 1.0)
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 4: Object Size Deep Calculator
# ---------------------------------------------------------------------------
# sys.getsizeof() is shallow.  Implement a recursive/deep size calculator
# that follows references for common container types.

def deep_getsizeof(obj, seen=None):
    """TODO: Calculate the deep (recursive) memory size of an object.

    Traverse into: list, tuple, dict, set, frozenset.
    Use a 'seen' set of ids to avoid counting shared objects twice.

    Args:
        obj: any Python object
        seen: set of ids already counted (for deduplication)

    Returns:
        int: total bytes including all referenced objects
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 5: Type Cache Detector
# ---------------------------------------------------------------------------
# Write a function that detects whether a given value benefits from
# CPython's built-in caches (small-int cache, string interning, etc.)

def detect_caching(value):
    """TODO: Detect if CPython caches/interns the given value.

    Strategy:
        - Create a "fresh" copy of the value so it's not the same literal.
        - Compare identity (is) with the original.
        - If they're the same object, CPython is caching it.

    For ints: use arithmetic to create a fresh copy (e.g., value + 0 won't work
              for cached ints — need to bypass via other means).
              Hint: create from a computation like int(str(value))
    For strings: create a fresh copy via ''.join(list(value))
    For tuples: empty tuple ()
    For floats: float(str(value))
    For None/True/False: always singletons

    Returns:
        dict with keys:
            - "value": the input value
            - "type": type name
            - "is_cached": bool
            - "explanation": str describing why
    """
    pass


# =============================================================================
# SOLUTIONS
# =============================================================================


def solution_calculate_size_class(requested_bytes: int):
    if requested_bytes <= 0 or requested_bytes > 512:
        return None

    ALIGNMENT = 8
    POOL_SIZE = 4096

    size_class_index = (requested_bytes - 1) // ALIGNMENT
    block_size = (size_class_index + 1) * ALIGNMENT
    blocks_per_pool = POOL_SIZE // block_size

    return (size_class_index, block_size, blocks_per_pool)


class SolutionPoolSimulator:
    def __init__(self, block_size: int, pool_size: int = 4096):
        self.block_size = block_size
        self.pool_size = pool_size
        self.total_blocks = pool_size // block_size
        self._free_list = list(range(self.total_blocks - 1, -1, -1))
        self._allocated = set()

    def allocate(self) -> int:
        if not self._free_list:
            raise MemoryError("Pool is full — no free blocks")
        block_index = self._free_list.pop()
        self._allocated.add(block_index)
        return block_index

    def deallocate(self, block_index: int):
        if block_index not in self._allocated:
            raise ValueError(f"Block {block_index} is not currently allocated")
        self._allocated.discard(block_index)
        self._free_list.append(block_index)

    @property
    def free_count(self) -> int:
        return len(self._free_list)

    @property
    def allocated_count(self) -> int:
        return len(self._allocated)

    @property
    def state(self) -> str:
        if self.allocated_count == 0:
            return "empty"
        if self.free_count == 0:
            return "full"
        return "used"


def solution_analyze_fragmentation(arenas: list[list[str]]):
    total_arenas = len(arenas)
    releasable = 0
    fragmented = 0
    total_pools = 0
    empty_pools = 0
    wasted_pools = 0

    for arena in arenas:
        total_pools += len(arena)
        arena_empty_count = sum(1 for p in arena if p == "empty")
        empty_pools += arena_empty_count

        all_empty = all(p == "empty" for p in arena)
        has_empty = arena_empty_count > 0

        if all_empty:
            releasable += 1
        elif has_empty:
            fragmented += 1
            wasted_pools += arena_empty_count

    frag_ratio = wasted_pools / total_pools if total_pools > 0 else 0.0

    return {
        "total_arenas": total_arenas,
        "releasable_arenas": releasable,
        "fragmented_arenas": fragmented,
        "total_pools": total_pools,
        "empty_pools": empty_pools,
        "wasted_pools": wasted_pools,
        "fragmentation_ratio": frag_ratio,
    }


def solution_deep_getsizeof(obj, seen=None):
    if seen is None:
        seen = set()

    obj_id = id(obj)
    if obj_id in seen:
        return 0
    seen.add(obj_id)

    size = sys.getsizeof(obj)

    if isinstance(obj, dict):
        for k, v in obj.items():
            size += solution_deep_getsizeof(k, seen)
            size += solution_deep_getsizeof(v, seen)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            size += solution_deep_getsizeof(item, seen)

    return size


def solution_detect_caching(value):
    result = {
        "value": value,
        "type": type(value).__name__,
        "is_cached": False,
        "explanation": "",
    }

    if value is None:
        result["is_cached"] = True
        result["explanation"] = "None is a singleton — always the same object"
        return result

    if isinstance(value, bool):
        result["is_cached"] = True
        result["explanation"] = f"bool({value}) is a singleton (True/False)"
        return result

    if isinstance(value, int) and not isinstance(value, bool):
        fresh = int(str(value))
        result["is_cached"] = fresh is value
        if result["is_cached"]:
            result["explanation"] = (
                f"int {value} is in the small-int cache range [-5, 256]"
            )
        else:
            result["explanation"] = (
                f"int {value} is outside the small-int cache range"
            )
        return result

    if isinstance(value, str):
        fresh = "".join(list(value))
        result["is_cached"] = fresh is value
        if result["is_cached"]:
            result["explanation"] = (
                f"string '{value}' is auto-interned (identifier-like or single char)"
            )
        else:
            result["explanation"] = (
                f"string '{value}' is NOT auto-interned "
                f"(use sys.intern() to force)"
            )
        return result

    if isinstance(value, float):
        fresh = float(str(value))
        result["is_cached"] = fresh is value
        result["explanation"] = (
            "Floats are not cached (but reuse free-list memory)"
        )
        return result

    if isinstance(value, tuple) and len(value) == 0:
        fresh = tuple()
        result["is_cached"] = fresh is value
        result["explanation"] = "Empty tuple () is a singleton"
        return result

    result["explanation"] = f"Type {type(value).__name__} — no known cache"
    return result


# =============================================================================
# VERIFICATION
# =============================================================================


def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: pymalloc size-class math ---
    assert solution_calculate_size_class(0) is None
    assert solution_calculate_size_class(513) is None
    assert solution_calculate_size_class(1) == (0, 8, 512)
    assert solution_calculate_size_class(8) == (0, 8, 512)
    assert solution_calculate_size_class(9) == (1, 16, 256)
    assert solution_calculate_size_class(512) == (63, 512, 8)

    # --- Exercise 2: pool free-list allocate/deallocate/state ---
    pool = SolutionPoolSimulator(block_size=32)  # 4096 // 32 = 128 blocks
    assert pool.total_blocks == 128
    assert pool.state == "empty"
    blocks = [pool.allocate() for _ in range(5)]
    assert pool.allocated_count == 5 and pool.free_count == 123
    assert pool.state == "used"
    pool.deallocate(blocks[2])
    assert pool.allocated_count == 4
    assert pool.allocate() == blocks[2], "freed block returns to front of free list"
    try:
        pool.deallocate(999)
        assert False, "deallocating an unallocated block must raise"
    except ValueError:
        pass
    while pool.free_count > 0:
        pool.allocate()
    assert pool.state == "full"
    try:
        pool.allocate()
        assert False, "allocating from a full pool must raise"
    except MemoryError:
        pass

    # --- Exercise 3: fragmentation analysis ---
    frag = solution_analyze_fragmentation([
        ["full", "used", "empty", "empty"],
        ["empty", "empty", "empty", "empty"],
    ])
    assert frag["total_arenas"] == 2
    assert frag["releasable_arenas"] == 1
    assert frag["fragmented_arenas"] == 1
    assert frag["total_pools"] == 8
    assert frag["empty_pools"] == 6
    assert frag["wasted_pools"] == 2
    assert abs(frag["fragmentation_ratio"] - 2 / 8) < 1e-9

    # --- Exercise 4: deep size exceeds shallow ---
    assert solution_deep_getsizeof([1, 2, 3]) > sys.getsizeof([1, 2, 3])

    # --- Exercise 5: cache detection ---
    assert solution_detect_caching(0)["is_cached"] is True
    assert solution_detect_caching(256)["is_cached"] is True
    assert solution_detect_caching(257)["is_cached"] is False
    assert solution_detect_caching(None)["is_cached"] is True
    assert solution_detect_caching(True)["is_cached"] is True
    assert solution_detect_caching(())["is_cached"] is True


# =============================================================================
# MAIN — Run the solutions
# =============================================================================

if __name__ == "__main__":

    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Size Class Calculator")
    print("=" * 70)
    test_sizes = [1, 7, 8, 9, 16, 17, 24, 28, 32, 48, 64, 100, 128, 256, 500, 512, 513, 0]
    print(f"{'Requested':>12} {'Class Idx':>12} {'Block Size':>12} {'Blocks/Pool':>14}")
    print("-" * 55)
    for s in test_sizes:
        result = solution_calculate_size_class(s)
        if result:
            idx, blk, bpp = result
            print(f"{s:>12} {idx:>12} {blk:>12} {bpp:>14}")
        else:
            print(f"{s:>12} {'N/A (malloc or invalid)':>40}")
    print()

    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Pool Simulator")
    print("=" * 70)
    pool = SolutionPoolSimulator(block_size=32)
    print(f"  Block size: 32 bytes")
    print(f"  Total blocks: {pool.total_blocks}")
    print(f"  Initial state: {pool.state}")

    allocated_blocks = []
    for i in range(5):
        blk = pool.allocate()
        allocated_blocks.append(blk)
        print(f"  Allocated block {blk}, state={pool.state}, "
              f"free={pool.free_count}, alloc={pool.allocated_count}")

    pool.deallocate(allocated_blocks[2])
    print(f"  Deallocated block {allocated_blocks[2]}, state={pool.state}")

    reused = pool.allocate()
    print(f"  Re-allocated block {reused}  "
          f"(should reuse {allocated_blocks[2]})")

    while pool.free_count > 0:
        pool.allocate()
    print(f"  Filled pool: state={pool.state}, "
          f"alloc={pool.allocated_count}")

    try:
        pool.allocate()
    except MemoryError as e:
        print(f"  MemoryError on full pool: {e}")
    print()

    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Fragmentation Analyzer")
    print("=" * 70)
    arenas = [
        ["full", "used", "empty", "empty"],
        ["empty", "empty", "empty", "empty"],
        ["full", "full", "full", "used"],
        ["used", "empty", "empty", "used"],
        ["empty", "empty", "empty", "empty"],
    ]
    print("  Arena states:")
    for i, arena in enumerate(arenas):
        print(f"    Arena {i}: {arena}")

    analysis = solution_analyze_fragmentation(arenas)
    print(f"\n  Analysis:")
    for k, v in analysis.items():
        if isinstance(v, float):
            print(f"    {k}: {v:.4f}")
        else:
            print(f"    {k}: {v}")
    print()

    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Deep getsizeof")
    print("=" * 70)
    test_objects = [
        ("int(42)", 42),
        ("'hello'", "hello"),
        ("[1, 2, 3]", [1, 2, 3]),
        ("{'a': [1,2], 'b': [3,4]}", {"a": [1, 2], "b": [3, 4]}),
        ("nested lists", [[1, 2], [3, [4, 5]]]),
    ]
    for label, obj in test_objects:
        shallow = sys.getsizeof(obj)
        deep = solution_deep_getsizeof(obj)
        print(f"  {label:>30}  shallow={shallow:>6}  deep={deep:>6}  "
              f"hidden={deep - shallow:>6}")
    print()

    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Cache Detector")
    print("=" * 70)
    test_values = [0, 256, 257, -5, -6, None, True, False,
                   "hello", "hello world", 3.14, (), (1, 2)]
    for val in test_values:
        info = solution_detect_caching(val)
        cached = "CACHED" if info["is_cached"] else "not cached"
        print(f"  {repr(val):>20}  [{cached:>10}]  {info['explanation']}")
    print()

    _verify()
    print("[OK] exercise_day_52.py verification passed")
