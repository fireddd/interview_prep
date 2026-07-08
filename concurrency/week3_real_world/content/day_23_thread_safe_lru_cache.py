"""
Day 23: Thread-Safe LRU Cache
==============================

Topics Covered:
    1. LRU (Least Recently Used) cache eviction policy
    2. OrderedDict as the foundation for LRU ordering
    3. Thread-safety challenges with mutable shared state
    4. Adding Lock-based protection for concurrent access
    5. Stress testing under concurrent read/write workloads

Theory:

    An LRU cache is a fixed-size key-value store that evicts the *least
    recently used* entry when full. OrderedDict.move_to_end() marks a
    key as most-recently-used in O(1), and popitem(last=False) evicts
    the oldest entry in O(1).

    Without a lock, concurrent get/put calls can corrupt OrderedDict's
    internal linked list. The fix: wrap every public method in a
    threading.Lock so only one thread mutates the cache at a time.

    INTERVIEW: "Design a thread-safe LRU cache." → Use an OrderedDict for
    O(1) ordered access: get() calls move_to_end() to mark the key as
    most-recently-used; put() inserts at the end and calls popitem(last=False)
    to evict the oldest entry when capacity is exceeded. Wrap every public
    method with a threading.Lock so only one thread reads or mutates the
    internal linked list at a time.

    INTERVIEW: "What is the time complexity of LRU get and put?" → Both are
    O(1). get() does a dict lookup plus OrderedDict.move_to_end(), which
    re-links a node in the internal doubly-linked list in constant time.
    put() does a dict insert and, if at capacity, popitem(last=False) which
    removes the head of the linked list in O(1).
"""

import threading
import time
import random
from collections import OrderedDict


# =============================================================================
# DEMO 1: Basic (Non-Thread-Safe) LRU Cache
# =============================================================================

class BasicLRUCache:
    """LRU cache using OrderedDict -- NOT thread-safe."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.cache = OrderedDict()

    def get(self, key):
        if key not in self.cache:
            return -1
        self.cache.move_to_end(key)
        return self.cache[key]

    def put(self, key, value):
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = value
        if len(self.cache) > self.capacity:
            self.cache.popitem(last=False)

    def __len__(self):
        return len(self.cache)

    def peek_order(self):
        """Return keys from least-recently-used to most-recently-used."""
        return list(self.cache.keys())


def demo_basic_lru():
    """Demonstrate non-thread-safe LRU cache with OrderedDict."""
    print("=" * 60)
    print("DEMO 1: BASIC LRU CACHE (OrderedDict, single-threaded)")
    print("=" * 60)

    cache = BasicLRUCache(capacity=3)

    # Insert three entries
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)
    print(f"    After put(a,b,c):  order = {cache.peek_order()}")
    print(f"    Cache size: {len(cache)}")

    # Access "a" -- it moves to the end (most recent)
    val = cache.get("a")
    print(f"    get('a') = {val},  order = {cache.peek_order()}")

    # Insert "d" -- capacity exceeded, evict least-recently-used ("b")
    cache.put("d", 4)
    print(f"    After put('d'):    order = {cache.peek_order()}")

    # Verify "b" was evicted
    val_b = cache.get("b")
    print(f"    get('b') = {val_b}  (expected -1, evicted)")

    # Update existing key "c" -- moves to end, no eviction
    cache.put("c", 30)
    print(f"    After put('c',30): order = {cache.peek_order()}")
    print(f"    get('c') = {cache.get('c')}  (expected 30)")

    # Verify correctness
    assert cache.get("b") == -1, "b should have been evicted"
    assert cache.get("a") == 1, "a should still be present"
    assert cache.get("c") == 30, "c should have updated value"
    assert cache.get("d") == 4, "d should be present"
    assert len(cache) == 3, "cache should be at capacity"
    print("    All assertions passed.")
    print()


# =============================================================================
# DEMO 2: Thread-Safe LRU Cache
# =============================================================================

class ThreadSafeLRUCache:
    """LRU cache protected by a Lock for thread-safe concurrent access."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key):
        with self.lock:
            if key not in self.cache:
                self.misses += 1
                return -1
            self.cache.move_to_end(key)
            self.hits += 1
            return self.cache[key]

    def put(self, key, value):
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
            self.cache[key] = value
            if len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
                self.evictions += 1

    def size(self):
        with self.lock:
            return len(self.cache)

    def stats(self):
        with self.lock:
            return {
                "size": len(self.cache),
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
            }


def demo_thread_safe_lru():
    """Demonstrate adding Lock for thread safety with basic operations."""
    print("=" * 60)
    print("DEMO 2: THREAD-SAFE LRU CACHE (Lock-protected)")
    print("=" * 60)

    cache = ThreadSafeLRUCache(capacity=5)

    errors = []

    def writer(tid, keys):
        try:
            for k in keys:
                cache.put(k, tid * 1000 + k)
        except Exception as e:
            errors.append(f"Writer {tid}: {e}")

    def reader(tid, keys):
        try:
            for k in keys:
                cache.get(k)
        except Exception as e:
            errors.append(f"Reader {tid}: {e}")

    threads = []
    for i in range(4):
        w_keys = list(range(i * 5, i * 5 + 5))
        r_keys = list(range(0, 20))
        random.shuffle(r_keys)
        threads.append(threading.Thread(target=writer, args=(i, w_keys)))
        threads.append(threading.Thread(target=reader, args=(i, r_keys)))

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    stats = cache.stats()
    print(f"    Threads: 4 writers + 4 readers")
    print(f"    Elapsed: {elapsed:.4f}s")
    print(f"    Final cache size: {stats['size']} (capacity=5)")
    print(f"    Hits: {stats['hits']}, Misses: {stats['misses']}")
    print(f"    Evictions: {stats['evictions']}")

    if errors:
        print(f"    ERRORS: {errors}")
    else:
        print("    No errors -- lock protection worked correctly.")

    assert stats["size"] <= 5, "Cache size must not exceed capacity"
    assert not errors, "No exceptions should occur"
    print("    All assertions passed.")
    print()


# =============================================================================
# DEMO 3: Concurrent Stress Test
# =============================================================================

def demo_concurrent_stress_test():
    """Stress test with many reader/writer threads to verify correctness."""
    print("=" * 60)
    print("DEMO 3: CONCURRENT STRESS TEST")
    print("=" * 60)

    CAPACITY = 50
    NUM_WRITERS = 8
    NUM_READERS = 8
    OPS_PER_WRITER = 500
    OPS_PER_READER = 500
    KEY_RANGE = 200

    cache = ThreadSafeLRUCache(capacity=CAPACITY)
    errors = []
    barrier = threading.Barrier(NUM_WRITERS + NUM_READERS)

    def stress_writer(thread_id):
        """Perform many random put operations."""
        try:
            barrier.wait()
            for _ in range(OPS_PER_WRITER):
                key = random.randint(0, KEY_RANGE - 1)
                value = thread_id * 10000 + key
                cache.put(key, value)
        except Exception as e:
            errors.append(f"Writer-{thread_id}: {e}")

    def stress_reader(thread_id):
        """Perform many random get operations and validate results."""
        try:
            barrier.wait()
            for _ in range(OPS_PER_READER):
                key = random.randint(0, KEY_RANGE - 1)
                val = cache.get(key)
                # Value must be -1 (miss) or a valid encoded value
                if val != -1:
                    stored_key = val % 10000
                    if stored_key != key:
                        errors.append(
                            f"Reader-{thread_id}: corruption for key={key}, "
                            f"got value={val}, decoded_key={stored_key}"
                        )
        except Exception as e:
            errors.append(f"Reader-{thread_id}: {e}")

    total_ops = NUM_WRITERS * OPS_PER_WRITER + NUM_READERS * OPS_PER_READER
    print(f"    Config: capacity={CAPACITY}, {NUM_WRITERS} writers + "
          f"{NUM_READERS} readers, {total_ops} total ops")
    print()

    threads = []
    for i in range(NUM_WRITERS):
        threads.append(threading.Thread(target=stress_writer, args=(i,)))
    for i in range(NUM_READERS):
        threads.append(threading.Thread(target=stress_reader, args=(i,)))

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    stats = cache.stats()
    total_ops = NUM_WRITERS * OPS_PER_WRITER + NUM_READERS * OPS_PER_READER

    print(f"    Results:")
    print(f"      Elapsed time:  {elapsed:.4f}s")
    print(f"      Throughput:    {total_ops / elapsed:,.0f} ops/sec")
    print(f"      Final size:    {stats['size']} (capacity={CAPACITY})")
    print(f"      Cache hits:    {stats['hits']}")
    print(f"      Cache misses:  {stats['misses']}")
    print(f"      Evictions:     {stats['evictions']}")

    # Validate invariants
    size_ok = stats["size"] <= CAPACITY
    no_errors = len(errors) == 0
    stats_ok = (stats["hits"] + stats["misses"]) == NUM_READERS * OPS_PER_READER

    print()
    print(f"    Invariant checks:")
    print(f"      Size <= capacity:          {'OK' if size_ok else 'FAIL'}")
    print(f"      No data corruption:        {'OK' if no_errors else 'FAIL'}")
    print(f"      Hit+miss == reader ops:    {'OK' if stats_ok else 'FAIL'}")

    if errors:
        print(f"    ERRORS ({len(errors)}):")
        for e in errors[:5]:
            print(f"      {e}")
    else:
        print("    No errors detected under concurrent stress.")

    assert size_ok, "Cache size exceeded capacity"
    assert no_errors, f"Data corruption detected: {errors[:3]}"
    assert stats_ok, "Hit/miss count mismatch"
    print("    All assertions passed.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 23: THREAD-SAFE LRU CACHE")
    print("=" * 60 + "\n")

    demo_basic_lru()
    demo_thread_safe_lru()
    demo_concurrent_stress_test()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. OrderedDict gives O(1) move_to_end and popitem -- ideal for LRU.
    2. Without a Lock, concurrent access corrupts the internal state.
    3. A single Lock serializes all access -- simple and correct.
    4. Encoding keys inside values lets stress tests detect corruption.
    5. For read-heavy workloads, consider ReadWriteLock or sharding.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — functools.lru_cache — the stdlib LRU cache and its
#   thread-safety guarantees —
#   https://docs.python.org/3/library/functools.html#functools.lru_cache
# - Python docs — OrderedDict — move_to_end / popitem, the O(1) ordering
#   operations that back an LRU cache —
#   https://docs.python.org/3/library/collections.html#collections.OrderedDict
# =============================================================================
