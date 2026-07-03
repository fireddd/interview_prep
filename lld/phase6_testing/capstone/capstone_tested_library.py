"""
Phase 6 Capstone: A Test-Driven LRU Cache
==========================================
An end-to-end demonstration of the RED -> GREEN -> REFACTOR workflow on a
real component: a fixed-capacity Least-Recently-Used (LRU) cache. The class
is accompanied by a comprehensive stdlib `unittest` suite that exercises the
public contract, edge cases, eviction ordering, and error handling.

Covers: unittest.TestCase, setUp/tearDown, assertEqual/assertTrue/assertIs,
assertRaises for exception contracts, subTest for parametrized-style loops,
and running a suite programmatically with unittest.TextTestRunner.

HFT relevance: LRU caches sit in front of reference-data lookups, symbol
resolution tables, and risk snapshots on the hot path. A cache that evicts
the wrong entry or reports a stale hit is a correctness bug that a mock-heavy
test can hide — so the suite tests observable behavior (the contract), not
the internal wiring.

-----------------------------------------------------------------------------
THE RED-GREEN-REFACTOR CYCLE (how this file was built)
-----------------------------------------------------------------------------
  RED:      Write a failing test that states one small requirement.
            Example: `get` on a missing key raises KeyError. Run it — it
            fails (RED) because the method does not exist yet.
  GREEN:    Write the *minimum* code to make the test pass. Do not gold-plate.
            Run the suite — it goes GREEN.
  REFACTOR: With the safety net of green tests, improve the design (rename,
            extract, tighten invariants) WITHOUT changing behavior. Re-run
            the tests to prove you did not break the contract.

Repeat one requirement at a time. The test suite below is the accumulated
result of many such cycles — each test documents one decision about the
cache's contract.

Usage:
    python capstone_tested_library.py            # run the whole suite (verbose)

Dependencies: Python stdlib only (unittest, collections, sys).
"""
import sys
import unittest
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Component under test: a fixed-capacity LRU cache.
#
# Contract (each clause was pinned down by a test below):
#   - Construction with capacity <= 0 is a programming error (ValueError).
#   - put(key, value) inserts or updates; updating refreshes recency.
#   - get(key) returns the value and marks the key most-recently-used;
#     a missing key raises KeyError (misses must be explicit, not None).
#   - When full, put() evicts the least-recently-used key.
#   - len(), `in`, and peek() are read-only and do NOT affect recency.
# ---------------------------------------------------------------------------

class LRUCache:
    """A fixed-capacity cache that evicts the least-recently-used entry."""

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError(f"capacity must be positive, got {capacity}")
        self._capacity = capacity
        self._store: "OrderedDict[object, object]" = OrderedDict()
        self.evictions = 0  # observable counter, handy for assertions

    @property
    def capacity(self) -> int:
        return self._capacity

    def put(self, key, value) -> None:
        """Insert or update key. Updating an existing key refreshes recency."""
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = value
        if len(self._store) > self._capacity:
            # popitem(last=False) removes the least-recently-used entry.
            self._store.popitem(last=False)
            self.evictions += 1

    def get(self, key):
        """Return value for key and mark it most-recently-used.

        Raises KeyError on a miss so callers cannot confuse a stored None
        with an absent key.
        """
        if key not in self._store:
            raise KeyError(key)
        self._store.move_to_end(key)
        return self._store[key]

    def peek(self, key):
        """Read a value WITHOUT changing recency. Raises KeyError on a miss."""
        if key not in self._store:
            raise KeyError(key)
        return self._store[key]

    def __contains__(self, key) -> bool:
        return key in self._store

    def __len__(self) -> int:
        return len(self._store)

    def keys_lru_to_mru(self):
        """Return keys ordered least- to most-recently-used (for tests/debug)."""
        return list(self._store.keys())


# ---------------------------------------------------------------------------
# Test suite. Organized into TestCase classes by concern so a failure name
# tells you which part of the contract broke.
# ---------------------------------------------------------------------------

class TestLRUCacheConstruction(unittest.TestCase):
    """RED-GREEN cycle 1: constructing the cache."""

    def test_valid_capacity_starts_empty(self):
        cache = LRUCache(3)
        self.assertEqual(len(cache), 0)
        self.assertEqual(cache.capacity, 3)

    def test_zero_capacity_rejected(self):
        with self.assertRaises(ValueError):
            LRUCache(0)

    def test_negative_capacity_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            LRUCache(-5)
        # Assert on the message too — the contract promises a useful error.
        self.assertIn("capacity", str(ctx.exception))


class TestLRUCacheBasics(unittest.TestCase):
    """RED-GREEN cycle 2: put/get round-trips and misses."""

    def setUp(self):
        # setUp runs before EACH test method, giving every test a clean cache.
        self.cache = LRUCache(3)

    def test_put_then_get_round_trip(self):
        self.cache.put("a", 1)
        self.assertEqual(self.cache.get("a"), 1)

    def test_get_missing_key_raises_keyerror(self):
        with self.assertRaises(KeyError):
            self.cache.get("nope")

    def test_stored_none_is_distinct_from_miss(self):
        # A stored None must be retrievable; only true misses raise.
        self.cache.put("k", None)
        self.assertIsNone(self.cache.get("k"))
        with self.assertRaises(KeyError):
            self.cache.get("absent")

    def test_update_existing_key_overwrites_value(self):
        self.cache.put("a", 1)
        self.cache.put("a", 2)
        self.assertEqual(self.cache.get("a"), 2)
        self.assertEqual(len(self.cache), 1)

    def test_contains_and_len(self):
        self.assertNotIn("a", self.cache)
        self.cache.put("a", 1)
        self.assertIn("a", self.cache)
        self.assertEqual(len(self.cache), 1)


class TestLRUCacheEviction(unittest.TestCase):
    """RED-GREEN cycle 3: the eviction policy — the heart of the contract."""

    def setUp(self):
        self.cache = LRUCache(2)

    def test_eviction_when_over_capacity(self):
        self.cache.put("a", 1)
        self.cache.put("b", 2)
        self.cache.put("c", 3)  # evicts "a" (least recently used)
        self.assertNotIn("a", self.cache)
        self.assertIn("b", self.cache)
        self.assertIn("c", self.cache)
        self.assertEqual(self.cache.evictions, 1)

    def test_get_refreshes_recency(self):
        self.cache.put("a", 1)
        self.cache.put("b", 2)
        self.cache.get("a")            # "a" is now most-recently-used
        self.cache.put("c", 3)         # so "b" is evicted, not "a"
        self.assertIn("a", self.cache)
        self.assertNotIn("b", self.cache)

    def test_update_refreshes_recency(self):
        self.cache.put("a", 1)
        self.cache.put("b", 2)
        self.cache.put("a", 11)        # updating "a" refreshes it
        self.cache.put("c", 3)         # evicts "b"
        self.assertIn("a", self.cache)
        self.assertNotIn("b", self.cache)

    def test_peek_does_not_refresh_recency(self):
        self.cache.put("a", 1)
        self.cache.put("b", 2)
        self.assertEqual(self.cache.peek("a"), 1)  # read without touching order
        self.cache.put("c", 3)                     # "a" is still LRU -> evicted
        self.assertNotIn("a", self.cache)

    def test_len_never_exceeds_capacity(self):
        for i in range(100):
            self.cache.put(i, i)
            self.assertLessEqual(len(self.cache), self.cache.capacity)


class TestLRUCacheParametrized(unittest.TestCase):
    """Parametrized-style testing with subTest — many cases, one method.

    subTest keeps every case running even if one fails, and labels the
    failure with its parameters so you know exactly which case broke.
    """

    def test_eviction_order_across_sequences(self):
        # Each case: (capacity, sequence of puts, expected surviving keys).
        cases = [
            (1, ["a", "b", "c"], {"c"}),
            (2, ["a", "b", "c"], {"b", "c"}),
            (3, ["a", "b", "c"], {"a", "b", "c"}),
            (2, ["x", "x", "y"], {"x", "y"}),  # repeated key does not grow size
        ]
        for capacity, seq, expected in cases:
            with self.subTest(capacity=capacity, seq=seq):
                cache = LRUCache(capacity)
                for k in seq:
                    cache.put(k, k)
                self.assertEqual(set(cache.keys_lru_to_mru()), expected)

    def test_lru_to_mru_ordering(self):
        cache = LRUCache(3)
        for k in ("a", "b", "c"):
            cache.put(k, k)
        # Insertion order is LRU..MRU when nothing has been touched.
        self.assertEqual(cache.keys_lru_to_mru(), ["a", "b", "c"])
        cache.get("a")  # move "a" to MRU
        self.assertEqual(cache.keys_lru_to_mru(), ["b", "c", "a"])


# ---------------------------------------------------------------------------
# Programmatic runner: build the suite, run it, print a summary, set exit code.
# ---------------------------------------------------------------------------

def build_suite() -> unittest.TestSuite:
    """Collect every TestCase in this module into one suite."""
    loader = unittest.TestLoader()
    return loader.loadTestsFromModule(sys.modules[__name__])


def main() -> int:
    print("=" * 70)
    print("Phase 6 Capstone: TDD LRU Cache — running unittest suite")
    print("=" * 70)

    # verbosity=2 lists each test; TextTestRunner returns a TestResult we
    # can inspect to build our own summary and exit code.
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(build_suite())

    total = result.testsRun
    failed = len(result.failures)
    errored = len(result.errors)
    skipped = len(result.skipped)
    passed = total - failed - errored - skipped

    print("\n" + "-" * 70)
    print("SUMMARY")
    print("-" * 70)
    print(f"  ran:      {total}")
    print(f"  passed:   {passed}")
    print(f"  failed:   {failed}")
    print(f"  errored:  {errored}")
    print(f"  skipped:  {skipped}")

    green = result.wasSuccessful()
    print(f"\n  RESULT: {'GREEN — all tests passed' if green else 'RED — failures present'}")
    print("-" * 70)
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
