"""
Day 63: Concurrent Data Structures
========================================

Topics Covered:
    striped hash map, copy-on-write, seqlock, sharded counters, RCU

1. Why Concurrent Data Structures Matter
-----------------------------------------
Regular data structures are NOT thread-safe for compound operations.
The GIL only protects individual bytecode ops, not read-modify-write.

    Thread A: read dict[k] -> modify -> write dict[k]
    Thread B: read dict[k] -> modify -> write dict[k]   <-- RACE!

2. Lock Striping (Striped Hash Map)
------------------------------------
Split the key space into N "stripes," each with its own lock.

    Stripe 0        Stripe 1        Stripe 2        Stripe 3
    +----------+    +----------+    +----------+    +----------+
    | Lock_0   |    | Lock_1   |    | Lock_2   |    | Lock_3   |
    | bucket 0 |    | bucket 1 |    | bucket 2 |    | bucket 3 |
    | bucket 4 |    | bucket 5 |    | bucket 6 |    | bucket 7 |
    +----------+    +----------+    +----------+    +----------+

    key "apple"  -> hash % 4 = 2 -> Lock_2
    key "banana" -> hash % 4 = 0 -> Lock_0  (NO contention!)

3. Copy-on-Write (COW) Collections
------------------------------------
Reads see an immutable snapshot (no lock). Writes copy, modify, swap.

    Readers (many)           Writer (rare)
    +-----------+            +-----------+
    | read ref -----+        | copy data |
    | no lock!  |   |        | modify    |
    +-----------+   v        | swap ref  |
              [data v1]      +-----------+
                                  v
                            [data v2]

4. Read-Copy-Update (RCU)
--------------------------
Like COW, but formalized for the Linux kernel. The idea:
  - READERS access shared data with NO locks and NO atomics.
  - WRITERS make a COPY, modify the copy, then atomically swap the pointer.
  - The OLD copy is freed only after a GRACE PERIOD -- when all
    pre-existing readers have finished (no reader holds a reference).

    Writer:                     Readers (lockless):
      new = copy(old)             data = shared_ptr  # just a read
      modify(new)                 use(data)          # no lock!
      shared_ptr = new            # if reader started before swap,
      wait_for_grace_period()     # it still sees old (valid) data
      free(old)

Why RCU matters:
  - Read-side overhead: ZERO.  No atomics, no locks, no fences.
  - Perfect for read-99%/write-1% workloads (routing tables, config).
  - Used extensively in the Linux kernel (>10,000 uses).
  - Python equivalent: swap a module-level reference (atomic under GIL).

5. Seqlock (Sequence Lock)
---------------------------
A reader-writer synchronization where:
  - READERS never block and never take a lock.
  - WRITERS use a sequence counter (even = stable, odd = writing).

    Writer:                         Reader:
      seq++        (even→odd)         retry:
      write data                        s1 = seq             # read seq
      seq++        (odd→even)           data = read(shared)  # read data
                                        s2 = seq             # read seq again
                                        if s1 != s2 or s1 is odd:
                                            goto retry       # writer was active

Why it's useful:
  - Readers are WAIT-FREE: no CAS, no lock, just two reads of seq.
  - Writers are exclusive (need a mutex among themselves).
  - Unlike RWLock, readers never block writers.  Writers never wait for readers.
  - Cost: readers may retry (waste work), but reads are so fast that retries
    are rare.

Where it's used:
  - Linux kernel: clock_gettime() uses a seqlock so readers never block.
  - HFT: sharing a "latest quote" struct between a writer thread and
    many reader threads.  Readers never stall the writer.

RCU vs Seqlock:
  - RCU: readers never retry, writer pays copy + swap + grace period.
  - Seqlock: readers may retry, writer just bumps a counter.
  - RCU is better for complex data; seqlock for small structs (fits cache line).

INTERVIEW: "What is a seqlock?" → Readers speculatively read data
bracketed by sequence counter checks. If the counter changed or is odd,
retry. Readers are wait-free; writers are exclusive.  Used for small,
frequently-read, rarely-written data like timestamps and market quotes.

6. Sharded Counters
--------------------
Spread updates across N sub-counters. Total = sum of all shards.

    Shard 0: 142   Shard 1: 137   Shard 2: 155   Shard 3: 148
    +--------+     +--------+     +--------+     +--------+
    | Lock_0 |     | Lock_1 |     | Lock_2 |     | Lock_3 |
    +--------+     +--------+     +--------+     +--------+
"""

import threading
import time
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates concurrent data structures using GIL-protected operations.
# In production C/C++, you would use std::atomic for lock-free patterns
# (SeqLock, RCU) and fine-grained locking primitives instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


class StripedHashMap:
    """A hash map with lock striping for concurrent access."""

    def __init__(self, num_stripes=16):
        self._num_stripes = num_stripes
        self._locks = [threading.Lock() for _ in range(num_stripes)]
        self._buckets = [dict() for _ in range(num_stripes)]

    def _stripe(self, key):
        return hash(key) % self._num_stripes

    def put(self, key, value):
        s = self._stripe(key)
        with self._locks[s]:
            self._buckets[s][key] = value

    def get(self, key, default=None):
        s = self._stripe(key)
        with self._locks[s]:
            return self._buckets[s].get(key, default)

    def increment(self, key, amount=1):
        s = self._stripe(key)
        with self._locks[s]:
            self._buckets[s][key] = self._buckets[s].get(key, 0) + amount

    def items(self):
        result = []
        for i in range(self._num_stripes):
            with self._locks[i]:
                result.extend(self._buckets[i].items())
        return result


class CopyOnWriteList:
    """A list using copy-on-write semantics for thread safety."""

    def __init__(self, initial=None):
        self._lock = threading.Lock()
        self._data = tuple(initial) if initial else ()

    def read(self):
        return self._data  # immutable snapshot, no lock needed

    def append(self, item):
        with self._lock:
            self._data = self._data + (item,)

    def remove(self, item):
        with self._lock:
            self._data = tuple(x for x in self._data if x != item)


class ShardedCounter:
    """A counter sharded across sub-counters to reduce contention."""

    def __init__(self, num_shards=8):
        self._num_shards = num_shards
        self._shards = [0] * num_shards
        self._locks = [threading.Lock() for _ in range(num_shards)]

    def _pick_shard(self):
        return threading.current_thread().ident % self._num_shards

    def increment(self, amount=1):
        s = self._pick_shard()
        with self._locks[s]:
            self._shards[s] += amount

    def value(self):
        total = 0
        for i in range(self._num_shards):
            with self._locks[i]:
                total += self._shards[i]
        return total

    def shard_values(self):
        return [self._shards[i] for i in range(self._num_shards)]


def demo_striped_hash_map():
    """Demonstrate lock-striped hash map vs single-lock dict under
    concurrent increments from multiple threads."""
    print("=" * 60)
    print("DEMO: Striped Hash Map")
    print("=" * 60)

    num_threads = 8
    ops_per_thread = 5000
    keys = ["alpha", "bravo", "charlie", "delta", "echo"]

    striped = StripedHashMap(num_stripes=4)
    naive = {}
    naive_lock = threading.Lock()

    def worker_striped(tid):
        for _ in range(ops_per_thread):
            striped.increment(keys[tid % len(keys)])

    def worker_naive(tid):
        for _ in range(ops_per_thread):
            k = keys[tid % len(keys)]
            with naive_lock:
                naive[k] = naive.get(k, 0) + 1

    start = time.perf_counter()
    threads = [threading.Thread(target=worker_striped, args=(i,))
               for i in range(num_threads)]
    for t in threads: t.start()
    for t in threads: t.join()
    striped_time = time.perf_counter() - start

    start = time.perf_counter()
    threads = [threading.Thread(target=worker_naive, args=(i,))
               for i in range(num_threads)]
    for t in threads: t.start()
    for t in threads: t.join()
    naive_time = time.perf_counter() - start

    expected = num_threads * ops_per_thread
    striped_total = sum(v for _, v in striped.items())
    naive_total = sum(naive.values())

    print(f"\n  {num_threads} threads x {ops_per_thread} increments = {expected} expected")
    print(f"\n  Striped map results:")
    for key, val in sorted(striped.items()):
        print(f"    {key:>10}: {val}")
    print(f"    {'TOTAL':>10}: {striped_total}  ({striped_time:.4f}s)")
    print(f"\n  Single-lock total: {naive_total}  ({naive_time:.4f}s)")
    print(f"  Both correct: {striped_total == naive_total == expected}\n")


def demo_copy_on_write_list():
    """Demonstrate copy-on-write list where many readers iterate safely
    while a writer occasionally mutates the collection."""
    print("=" * 60)
    print("DEMO: Copy-on-Write List")
    print("=" * 60)

    cow = CopyOnWriteList(initial=["config_v1"])
    read_count = [0]
    count_lock = threading.Lock()
    stop = threading.Event()

    def reader(rid):
        while not stop.is_set():
            snapshot = cow.read()
            _ = sum(len(item) for item in snapshot)  # safe iteration
            with count_lock:
                read_count[0] += 1
            time.sleep(0.0001)

    def writer():
        for v in ["config_v2", "config_v3", "config_v4", "config_v5"]:
            time.sleep(0.01)
            cow.append(v)

    readers = [threading.Thread(target=reader, args=(i,), daemon=True)
               for i in range(6)]
    wt = threading.Thread(target=writer)
    for r in readers: r.start()
    wt.start()
    wt.join()
    time.sleep(0.05)
    stop.set()
    for r in readers: r.join(timeout=1.0)

    final = cow.read()
    print(f"\n  Final list ({len(final)} items):")
    for item in final:
        print(f"    - {item}")
    print(f"  Lock-free reads completed: {read_count[0]}")
    print(f"  Readers NEVER blocked, NEVER saw partial state.\n")


def demo_sharded_counter():
    """Demonstrate sharded counter distributing increments across
    sub-counters to reduce lock contention."""
    print("=" * 60)
    print("DEMO: Sharded Counter")
    print("=" * 60)

    num_threads = 8
    ops = 50000
    expected = num_threads * ops

    sharded = ShardedCounter(num_shards=8)
    single = {"val": 0}
    single_lock = threading.Lock()

    def work_sharded():
        for _ in range(ops):
            sharded.increment()

    def work_single():
        for _ in range(ops):
            with single_lock:
                single["val"] += 1

    start = time.perf_counter()
    ts = [threading.Thread(target=work_sharded) for _ in range(num_threads)]
    for t in ts: t.start()
    for t in ts: t.join()
    sh_time = time.perf_counter() - start

    start = time.perf_counter()
    ts = [threading.Thread(target=work_single) for _ in range(num_threads)]
    for t in ts: t.start()
    for t in ts: t.join()
    si_time = time.perf_counter() - start

    vals = sharded.shard_values()
    max_v = max(max(vals), 1)
    print(f"\n  {num_threads} threads x {ops} increments = {expected} expected\n")
    print(f"  Sharded counter (per-shard distribution):")
    for i, v in enumerate(vals):
        bar = "#" * max(1, v * 30 // max_v)
        print(f"    Shard {i}: {v:>8}  {bar}")
    print(f"    Total:   {sharded.value():>8}  ({sh_time:.4f}s)")
    print(f"\n  Single-lock total: {single['val']:>8}  ({si_time:.4f}s)")
    print(f"  Both correct: {sharded.value() == single['val'] == expected}\n")


class SeqLock:
    """Sequence lock: readers are wait-free, writers are exclusive."""

    def __init__(self, initial_data):
        self._seq = 0  # even = stable, odd = writer active
        self._data = initial_data
        self._write_lock = threading.Lock()

    def read(self):
        while True:
            s1 = self._seq
            if s1 % 2 == 1:  # writer active, spin
                continue
            snapshot = dict(self._data)  # copy while (hopefully) stable
            s2 = self._seq
            if s1 == s2:  # no writer intervened
                return snapshot
            # else: writer was active during our read, retry

    def write(self, mutate_fn):
        with self._write_lock:
            self._seq += 1  # even → odd (signal: writing)
            mutate_fn(self._data)
            self._seq += 1  # odd → even (signal: done)


def demo_seqlock():
    """Demonstrate seqlock: readers never block, writers bump sequence."""
    print("=" * 60)
    print("DEMO: Seqlock (Readers Never Block)")
    print("=" * 60)

    quote = SeqLock({"symbol": "AAPL", "bid": 150.00, "ask": 150.05})
    read_count = [0]
    retries = [0]
    count_lock = threading.Lock()
    stop = threading.Event()

    def reader(rid):
        local_reads = 0
        while not stop.is_set():
            snapshot = quote.read()
            _ = snapshot["bid"]
            local_reads += 1
            time.sleep(0.0001)
        with count_lock:
            read_count[0] += local_reads

    def writer():
        prices = [150.10, 150.15, 150.20, 150.25, 150.30]
        for p in prices:
            time.sleep(0.01)
            quote.write(lambda d: d.update({"bid": p, "ask": p + 0.05}))

    readers = [threading.Thread(target=reader, args=(i,), daemon=True)
               for i in range(6)]
    wt = threading.Thread(target=writer)
    for r in readers:
        r.start()
    wt.start()
    wt.join()
    time.sleep(0.05)
    stop.set()
    for r in readers:
        r.join(timeout=1.0)

    final = quote.read()
    print(f"\n  Final quote: {final}")
    print(f"  Readers completed: {read_count[0]} reads (never blocked)")
    print(f"\n  Seqlock vs RCU vs RWLock:")
    print(f"    Seqlock: readers retry on conflict, zero-cost happy path")
    print(f"    RCU:     readers never retry, writer pays copy + swap")
    print(f"    RWLock:  readers take shared lock (~50ns), block writers")
    print(f"\n  Use seqlock for small, hot data (timestamps, quotes).\n")


class RCUProtected:
    """Read-Copy-Update pattern: readers are lock-free, writers copy-swap."""

    def __init__(self, initial_data):
        self._data = initial_data  # shared reference
        self._write_lock = threading.Lock()

    def read(self):
        """Lock-free read: just return the current reference.
        Under CPython's GIL, reading a reference is atomic."""
        return self._data

    def update(self, mutate_fn):
        """Writer: copy, mutate, swap. Only one writer at a time."""
        with self._write_lock:
            old = self._data
            new = type(old)(old)  # shallow copy (dict, list, etc.)
            mutate_fn(new)
            self._data = new  # atomic pointer swap under GIL
            # Grace period: in Python, old is freed when refcount → 0
            # (all readers that held a reference to old have finished)
            return old


def demo_rcu():
    """Demonstrate Read-Copy-Update for lock-free reads."""
    print("=" * 60)
    print("DEMO: Read-Copy-Update (RCU)")
    print("=" * 60)

    config = RCUProtected({"rate_limit": 100, "timeout": 30, "debug": False})
    read_count = [0]
    count_lock = threading.Lock()
    stop = threading.Event()

    def reader(rid):
        while not stop.is_set():
            snapshot = config.read()  # NO lock, NO atomic, just a read
            _ = snapshot["rate_limit"]
            with count_lock:
                read_count[0] += 1
            time.sleep(0.0001)

    def writer():
        updates = [
            lambda d: d.update({"rate_limit": 200}),
            lambda d: d.update({"timeout": 60}),
            lambda d: d.update({"debug": True}),
            lambda d: d.update({"rate_limit": 500, "new_key": "added"}),
        ]
        for fn in updates:
            time.sleep(0.01)
            config.update(fn)

    readers = [threading.Thread(target=reader, args=(i,), daemon=True)
               for i in range(6)]
    wt = threading.Thread(target=writer)
    for r in readers:
        r.start()
    wt.start()
    wt.join()
    time.sleep(0.05)
    stop.set()
    for r in readers:
        r.join(timeout=1.0)

    final = config.read()
    print(f"\n  Final config: {final}")
    print(f"  Lock-free reads completed: {read_count[0]}")
    print(f"\n  RCU vs other patterns:")
    print(f"    RCU:      read = FREE (no lock), write = copy + swap")
    print(f"    RWLock:   read = shared lock (~50ns), write = exclusive lock")
    print(f"    COW list: read = FREE, write = O(n) copy")
    print(f"    Mutex:    read = exclusive lock, write = exclusive lock")
    print(f"\n  Use RCU when reads >> writes (config, routing tables, ACLs).\n")


def demo_concurrent_word_count():
    """Practical use case: count word frequencies across text chunks
    using the striped hash map from multiple threads."""
    print("=" * 60)
    print("DEMO: Concurrent Word Frequency Map")
    print("=" * 60)

    chunks = [
        "the quick brown fox jumps over the lazy dog the fox",
        "a lazy dog sleeps while the quick fox runs and jumps",
        "the brown dog and the brown fox are quick and lazy",
        "jumps and runs the fox does while the dog rests lazy",
    ]
    freq = StripedHashMap(num_stripes=4)
    seq_freq = defaultdict(int)

    def count(chunk):
        for w in chunk.split():
            freq.increment(w)

    threads = [threading.Thread(target=count, args=(c,)) for c in chunks]
    for t in threads: t.start()
    for t in threads: t.join()

    for c in chunks:
        for w in c.split():
            seq_freq[w] += 1

    results = dict(freq.items())
    print(f"\n  {len(chunks)} chunks processed by {len(chunks)} threads")
    print(f"  Unique words: {len(results)}\n  Top words:")
    for w, n in sorted(results.items(), key=lambda x: -x[1])[:8]:
        print(f"    {w:>8}: {n:>2}  {'*' * n}")

    ok = all(results[k] == seq_freq[k] for k in seq_freq)
    print(f"\n  Matches sequential count: {ok}\n")


if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  DAY 63: CONCURRENT DATA STRUCTURES")
    print("*" * 60)
    print()

    demo_striped_hash_map()
    demo_copy_on_write_list()
    demo_seqlock()
    demo_rcu()
    demo_sharded_counter()
    demo_concurrent_word_count()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("  1. Lock striping partitions a structure into independently-")
    print("     locked segments so threads on different keys never contend.")
    print("  2. Copy-on-write gives readers zero-cost immutable snapshots;")
    print("     writers pay O(n) copy cost -- ideal for read-heavy loads.")
    print("  3. Sharded counters spread increments across N sub-counters,")
    print("     eliminating the single-lock bottleneck for high throughput.")
    print("  4. SEQLOCK: readers speculatively read, check sequence counter.")
    print("     If writer was active, retry. Readers never block writers.")
    print("     Use for small hot data (quotes, timestamps). Citadel asks.")
    print("  5. RCU (Read-Copy-Update): readers pay ZERO overhead (no lock,")
    print("     no atomic). Writers copy-mutate-swap. Used in Linux kernel")
    print("     for routing tables, config, ACLs -- anything read-99%.")
    print("  6. Choose by read/write ratio: RCU/COW for read-heavy,")
    print("     striping for balanced, sharded counters for write-heavy.")
    print("  6. Always verify correctness (totals match) before tuning")
    print("     for performance -- a fast wrong answer is still wrong.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Paul McKenney, LWN "What is RCU, Fundamentally?" — how Read-Copy-Update
#   gives readers zero-overhead access while writers copy-mutate-swap (Linux
#   kernel) —
#   https://lwn.net/Articles/262464/
# - Wikipedia, "Seqlock" — the sequence-counter trick that lets readers
#   retry instead of block, ideal for small hot data —
#   https://en.wikipedia.org/wiki/Seqlock
# =============================================================================
