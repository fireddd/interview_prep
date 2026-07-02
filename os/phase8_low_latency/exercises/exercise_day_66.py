#!/usr/bin/env python3
"""
Exercise -- Day 66: Lock-Free Patterns
========================================
Phase 8: Low Latency

Focus: SPSC ring buffers, lock-free memory pools, CAS loops, sequence locks,
       ABA problem, memory ordering semantics, and benchmarking lock-free
       vs mutex-based structures. These patterns form the backbone of every
       production HFT matching engine and market-data path.

Prerequisites: threading, time, ctypes, random, statistics

Instructions:
    1. Read each quiz question and try to answer before checking.
    2. Implement each exercise function (exercise_1 through exercise_5).
    3. Compare your solutions against the provided solution_N() functions.
    4. Pay close attention to why each lock-free structure is faster and
       under what conditions it breaks.
"""

import threading
import time
import ctypes
import random
import statistics
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
+======================================================================+
|              DAY 66 QUIZ: LOCK-FREE PATTERNS                         |
+======================================================================+

Q1. Why do SPSC (Single-Producer, Single-Consumer) ring buffers NOT
    require CAS (Compare-And-Swap) operations?

    A) They use mutexes internally which are faster than CAS
    B) Because only one thread writes the head and only one thread
       writes the tail, there is no contention on any shared mutable
       variable, so atomic stores/loads with proper ordering suffice
    C) They rely on the OS kernel for synchronization instead
    D) Python's GIL eliminates the need for any synchronization

Q2. What is the ABA problem, and when does it occur?

    A) A bug where the allocator returns addresses in alphabetical order
    B) A race where thread T1 reads value A, T2 changes it to B then
       back to A, and T1's CAS succeeds despite the underlying state
       having changed -- the pointer looks the same but now points to
       a recycled/different object
    C) A deadlock that occurs when three threads each hold one lock
    D) A memory leak caused by circular references in lock-free lists

Q3. Why is malloc (dynamic heap allocation) forbidden on the HFT
    hot path?

    A) malloc is too slow on modern CPUs
    B) malloc may acquire a global lock (contention), may trigger mmap
       syscalls (kernel entry), has unbounded worst-case latency from
       heap fragmentation/coalescing, and can trigger page faults --
       all of which create unpredictable multi-microsecond stalls
    C) malloc returns NULL too often under high load
    D) malloc is not thread-safe in any implementation

Q4. In a sequence lock (seqlock), which statement about blocking
    is correct?

    A) Readers block writers to ensure consistency
    B) Writers block readers by holding a spinlock on the data
    C) Writers never block for readers; readers never block writers.
       Writers increment a sequence counter before and after the
       update. Readers retry if they observe an odd sequence or if
       the sequence changed between the start and end of their read.
    D) Both readers and writers use CAS, so neither blocks

Q5. What happens if a producer stores data into a ring buffer slot
    WITHOUT a store-release barrier before updating the write index?

    A) The CPU will crash with a segfault
    B) Nothing -- modern CPUs always write in order
    C) The consumer may observe the updated write index (via its
       load-acquire) BEFORE the slot data is globally visible,
       reading stale/uninitialized memory -- a classic torn read
    D) The ring buffer will deadlock because the consumer never wakes
"""

QUIZ_ANSWERS = """
+======================================================================+
|              DAY 66 QUIZ ANSWERS                                     |
+======================================================================+

Q1. Answer: B
    Explanation: In SPSC, the producer is the sole writer of the write
    index (head) and the consumer is the sole writer of the read index
    (tail). Each side only READS the other's index. With single-writer
    semantics, no read-modify-write (CAS) is needed -- a simple atomic
    store-release (producer writes head after filling slot) paired with
    load-acquire (consumer reads head) establishes the happens-before
    relationship. This is why SPSC is the fastest possible IPC queue.

Q2. Answer: B
    Explanation: ABA occurs in CAS-based lock-free structures when a
    pointer is recycled. Thread T1 reads pointer P=A, gets preempted.
    T2 pops A, pushes B, then pushes A back (possibly a different
    object at the same address via a free list). T1 resumes, CAS sees
    P still equals A, succeeds, but the structure's state is corrupted.
    Solutions: tagged/versioned pointers (128-bit CAS with a monotonic
    counter), hazard pointers, or epoch-based reclamation (RCU-style).

Q3. Answer: B
    Explanation: glibc malloc uses per-thread arenas but still contends
    on the global heap lock for large allocations and mmap thresholds.
    Even without contention, the allocator must search free lists,
    potentially coalesce blocks, and may invoke mmap/munmap (kernel
    syscalls with TLB shootdowns). Worst case is a page fault on a
    newly mapped page (can be >10us). HFT systems pre-allocate all
    memory in pools at startup, achieving O(1) deterministic alloc/free
    with zero syscalls on the hot path.

Q4. Answer: C
    Explanation: Seqlocks are reader-optimistic. The writer grabs a
    write-side lock (for writer-writer exclusion only), increments seq
    to odd (signaling "write in progress"), performs the update, then
    increments seq to even. Readers snapshot seq, read the data,
    re-read seq; if seq was odd at start OR changed, they retry.
    Writers never wait for readers. This makes seqlocks ideal for
    data that is read far more often than written (e.g., system time,
    configuration, reference data).

Q5. Answer: C
    Explanation: Without store-release on the data write and the
    matching load-acquire on the index read, the CPU and/or compiler
    may reorder the store of the write index BEFORE the store of the
    data. The consumer sees a valid new index and reads the slot, but
    the data hasn't arrived yet -- it reads garbage. On x86 (TSO) this
    is less likely (stores are ordered) but compilers can still reorder.
    On ARM/POWER with relaxed memory models, this is a guaranteed bug.
"""

# =============================================================================
# EXERCISE STUBS -- Implement these yourself before checking solutions
# =============================================================================

def exercise_1():
    """
    SPSC Ring Buffer
    ----------------
    Implement a single-producer, single-consumer ring buffer with:
      - Power-of-2 capacity (e.g., 1024)
      - Bitwise AND for index wrapping (idx & (capacity - 1))
      - put(item) -> bool: returns False if full
      - get() -> item or None: returns None if empty
    Test with one producer thread and one consumer thread pushing/pulling
    10,000 items. Verify FIFO ordering and zero data loss.
    """
    pass


def exercise_2():
    """
    Lock-Free Memory Pool
    ----------------------
    Implement a fixed-size memory pool with:
      - Pre-allocated N slots at init (no runtime allocation)
      - Free list for O(1) alloc/free
      - alloc() -> slot index (or -1 if exhausted)
      - free(index) -> returns slot to pool
    Benchmark: time 100,000 alloc/free cycles from the pool vs. creating
    100,000 new Python objects. Show that pool timing variance is near-zero.
    """
    pass


def exercise_3():
    """
    CAS Counter
    -----------
    Implement a thread-safe counter using a simulated CAS loop:
      - compare_and_swap(expected, desired) -> bool
      - increment(): CAS loop until successful
    Run 8 threads each incrementing 10,000 times. Verify final count
    is exactly 80,000. Track and print total CAS retries / contention.
    """
    pass


def exercise_4():
    """
    Sequence Lock (SeqLock)
    -----------------------
    Implement a SeqLock protecting a multi-field structure (e.g., a
    3D coordinate x, y, z):
      - write(x, y, z): grab write lock, bump seq odd, write, bump seq even
      - read() -> (x, y, z): optimistic loop, retry if seq is odd or changed
    Test with 1 writer thread mutating coordinates and 4 reader threads.
    Verify readers never see torn reads (e.g., x from one write mixed
    with y from another).
    """
    pass


def exercise_5():
    """
    SPSC vs Locked Queue Benchmark
    --------------------------------
    Compare the SPSC ring buffer from exercise 1 against a mutex-protected
    collections.deque with the same workload:
      - 1 producer, 1 consumer, N items (e.g., 100,000)
      - Measure: total throughput (items/sec), per-item latency percentiles
        (p50, p99, max)
    Print a side-by-side comparison table.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """SPSC Ring Buffer -- full implementation and verification."""
    print("=" * 65)
    print("  SOLUTION 1: SPSC Ring Buffer")
    print("=" * 65)

    class SPSCRingBuffer:
        """Single-Producer Single-Consumer lock-free ring buffer.

        Uses power-of-2 capacity for branchless index wrapping via
        bitwise AND. No locks, no CAS -- only store-release / load-acquire
        semantics (simulated here via Python's GIL + volatile-style reads).
        """

        def __init__(self, capacity_exp=10):
            self.capacity = 1 << capacity_exp        # power of 2
            self.mask = self.capacity - 1
            self.buf = [None] * self.capacity
            # Separate cache lines in real C: alignas(64)
            self.write_idx = 0   # only producer writes
            self.read_idx = 0    # only consumer writes

        def put(self, item):
            """Producer: write item if not full. Returns True on success."""
            w = self.write_idx
            # Full when next write slot equals read index
            if ((w + 1) & self.mask) == self.read_idx:
                return False
            self.buf[w & self.mask] = item
            # store-release: data must be visible before index advances
            self.write_idx = (w + 1) & self.mask
            return True

        def get(self):
            """Consumer: read item if available. Returns item or None."""
            r = self.read_idx
            if r == self.write_idx:
                return None       # empty
            item = self.buf[r & self.mask]
            # store-release: slot consumed before index advances
            self.read_idx = (r + 1) & self.mask
            return item

    NUM_ITEMS = 10_000
    rb = SPSCRingBuffer(capacity_exp=10)  # 1024 slots
    produced = []
    consumed = []
    done_producing = threading.Event()

    def producer():
        for i in range(NUM_ITEMS):
            while not rb.put(i):
                pass   # spin -- back-pressure
            produced.append(i)
        done_producing.set()

    def consumer():
        while True:
            item = rb.get()
            if item is not None:
                consumed.append(item)
                if len(consumed) == NUM_ITEMS:
                    break
            elif done_producing.is_set():
                # drain remaining
                item = rb.get()
                if item is not None:
                    consumed.append(item)
                if len(consumed) == NUM_ITEMS:
                    break

    t0 = time.perf_counter()
    pt = threading.Thread(target=producer)
    ct = threading.Thread(target=consumer)
    pt.start()
    ct.start()
    pt.join()
    ct.join()
    elapsed = time.perf_counter() - t0

    fifo_ok = consumed == list(range(NUM_ITEMS))
    loss = NUM_ITEMS - len(consumed)

    print(f"\n  Capacity:       {rb.capacity} (2^10)")
    print(f"  Items sent:     {NUM_ITEMS}")
    print(f"  Items received: {len(consumed)}")
    print(f"  Data loss:      {loss}")
    print(f"  FIFO order OK:  {fifo_ok}")
    print(f"  Elapsed:        {elapsed*1e6:.0f} us")
    print(f"  Throughput:     {NUM_ITEMS/elapsed:,.0f} items/sec")
    print()


def solution_2():
    """Lock-Free Memory Pool vs dynamic allocation benchmark."""
    print("=" * 65)
    print("  SOLUTION 2: Lock-Free Memory Pool")
    print("=" * 65)

    class MemoryPool:
        """Fixed-size object pool with free-list for O(1) alloc/free.

        In C/C++ each slot would be a fixed-size byte buffer. Here we
        simulate with a list of pre-allocated dicts (representing objects).
        """

        def __init__(self, size):
            self.size = size
            self.slots = [{"x": 0, "y": 0, "z": 0} for _ in range(size)]
            # Free list: stack of available indices
            self.free_list = list(range(size - 1, -1, -1))

        def alloc(self):
            """O(1) allocation from free list. Returns index or -1."""
            if not self.free_list:
                return -1
            return self.free_list.pop()

        def free(self, idx):
            """O(1) return slot to pool."""
            # Reset slot (in real pool: just return to free list)
            self.slots[idx]["x"] = 0
            self.slots[idx]["y"] = 0
            self.slots[idx]["z"] = 0
            self.free_list.append(idx)

        def get(self, idx):
            return self.slots[idx]

    POOL_SIZE = 1024
    CYCLES = 100_000

    pool = MemoryPool(POOL_SIZE)

    # -- Benchmark pool alloc/free --
    pool_times = []
    for _ in range(CYCLES):
        t0 = time.perf_counter()
        idx = pool.alloc()
        if idx != -1:
            obj = pool.get(idx)
            obj["x"] = 42
            pool.free(idx)
        dt = time.perf_counter() - t0
        pool_times.append(dt)

    # -- Benchmark dynamic allocation --
    dyn_times = []
    for _ in range(CYCLES):
        t0 = time.perf_counter()
        obj = {"x": 0, "y": 0, "z": 0}
        obj["x"] = 42
        del obj
        dt = time.perf_counter() - t0
        dyn_times.append(dt)

    pool_ns = [t * 1e9 for t in pool_times]
    dyn_ns = [t * 1e9 for t in dyn_times]

    print(f"\n  {'Metric':<22} {'Pool':>14} {'Dynamic':>14}")
    print(f"  {'-'*22} {'-'*14} {'-'*14}")
    print(f"  {'Mean (ns)':<22} {statistics.mean(pool_ns):>14.1f} "
          f"{statistics.mean(dyn_ns):>14.1f}")
    print(f"  {'Median (ns)':<22} {statistics.median(pool_ns):>14.1f} "
          f"{statistics.median(dyn_ns):>14.1f}")
    print(f"  {'Stdev (ns)':<22} {statistics.stdev(pool_ns):>14.1f} "
          f"{statistics.stdev(dyn_ns):>14.1f}")
    print(f"  {'Max (ns)':<22} {max(pool_ns):>14.1f} "
          f"{max(dyn_ns):>14.1f}")
    print(f"  {'Min (ns)':<22} {min(pool_ns):>14.1f} "
          f"{min(dyn_ns):>14.1f}")

    pool_p99 = sorted(pool_ns)[int(CYCLES * 0.99)]
    dyn_p99 = sorted(dyn_ns)[int(CYCLES * 0.99)]
    print(f"  {'p99 (ns)':<22} {pool_p99:>14.1f} {dyn_p99:>14.1f}")

    print(f"\n  Key insight: pool stdev ({statistics.stdev(pool_ns):.1f} ns) "
          f"shows O(1) consistency.")
    print(f"  Dynamic allocation variance is higher due to GC, heap search,")
    print(f"  and potential OS-level page management.\n")


def solution_3():
    """CAS Counter -- simulated compare-and-swap with retry tracking."""
    print("=" * 65)
    print("  SOLUTION 3: CAS Counter")
    print("=" * 65)

    class CASCounter:
        """Thread-safe counter using a simulated CAS loop.

        In C/C++ this would use __atomic_compare_exchange_n or
        std::atomic::compare_exchange_weak.
        """

        def __init__(self):
            self._value = 0
            self._lock = threading.Lock()  # simulates atomic CAS hardware
            self.total_cas_attempts = 0
            self.total_cas_failures = 0

        def compare_and_swap(self, expected, desired):
            """Atomic CAS: if current == expected, set to desired, return True.
            Otherwise return False (caller must retry)."""
            with self._lock:
                self.total_cas_attempts += 1
                if self._value == expected:
                    self._value = desired
                    return True
                self.total_cas_failures += 1
                return False

        def get(self):
            return self._value

        def increment(self):
            """CAS loop: read current, attempt CAS(current, current+1)."""
            while True:
                current = self._value  # relaxed load
                if self.compare_and_swap(current, current + 1):
                    return

    NUM_THREADS = 8
    INCS_PER_THREAD = 10_000
    counter = CASCounter()
    barrier = threading.Barrier(NUM_THREADS)

    def worker():
        barrier.wait()
        for _ in range(INCS_PER_THREAD):
            counter.increment()

    threads = [threading.Thread(target=worker) for _ in range(NUM_THREADS)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0

    expected = NUM_THREADS * INCS_PER_THREAD
    actual = counter.get()
    retries = counter.total_cas_failures
    attempts = counter.total_cas_attempts
    success_rate = ((attempts - retries) / attempts * 100) if attempts else 0

    print(f"\n  Threads:          {NUM_THREADS}")
    print(f"  Increments/thread:{INCS_PER_THREAD}")
    print(f"  Expected total:   {expected}")
    print(f"  Actual total:     {actual}  {'OK' if actual == expected else 'MISMATCH'}")
    print(f"  CAS attempts:     {attempts:,}")
    print(f"  CAS retries:      {retries:,}")
    print(f"  Success rate:     {success_rate:.2f}%")
    print(f"  Elapsed:          {elapsed*1e3:.1f} ms")
    print(f"\n  In real C++, CAS retries indicate cache-line bouncing between")
    print(f"  cores. High retry rates (>10%) signal the data structure is")
    print(f"  contention-bound and may need partitioning or backoff.\n")


def solution_4():
    """Sequence Lock -- optimistic reads, no reader blocking."""
    print("=" * 65)
    print("  SOLUTION 4: Sequence Lock (SeqLock)")
    print("=" * 65)

    class SeqLock:
        """Sequence lock for protecting a multi-word value.

        Writers: increment seq to odd, write, increment to even.
        Readers: snapshot seq (must be even), read, verify seq unchanged.

        In C/C++ the seq counter is std::atomic<uint64_t> with:
          - Writer: seq.store(s+1, release), ..., seq.store(s+2, release)
          - Reader: seq.load(acquire), ..., seq.load(acquire)
        """

        def __init__(self):
            self.seq = 0
            self.x = 0.0
            self.y = 0.0
            self.z = 0.0
            self._write_lock = threading.Lock()  # writer-writer exclusion

        def write(self, x, y, z):
            """Update all three coordinates atomically from reader's view."""
            with self._write_lock:
                self.seq += 1       # odd: write in progress
                self.x = x
                self.y = y
                self.z = z
                self.seq += 1       # even: write complete

        def read(self):
            """Optimistic read with retry. Returns (x, y, z)."""
            while True:
                s1 = self.seq
                if s1 & 1:
                    continue        # writer active, spin
                x = self.x
                y = self.y
                z = self.z
                s2 = self.seq
                if s1 == s2:
                    return (x, y, z)
                # seq changed during read -- torn read, retry

    lock = SeqLock()
    NUM_WRITES = 5_000
    NUM_READERS = 4
    torn_reads = [0] * NUM_READERS
    read_counts = [0] * NUM_READERS
    stop_readers = threading.Event()

    # Each write sets a consistent triple (i, i*10, i*100)
    def writer():
        for i in range(1, NUM_WRITES + 1):
            lock.write(float(i), float(i * 10), float(i * 100))
        stop_readers.set()

    def reader(rid):
        while not stop_readers.is_set():
            x, y, z = lock.read()
            read_counts[rid] += 1
            # Verify consistency: y == x*10 and z == x*100
            if x != 0 and (y != x * 10 or z != x * 100):
                torn_reads[rid] += 1
        # drain any remaining
        for _ in range(100):
            x, y, z = lock.read()
            read_counts[rid] += 1
            if x != 0 and (y != x * 10 or z != x * 100):
                torn_reads[rid] += 1

    wt = threading.Thread(target=writer)
    rts = [threading.Thread(target=reader, args=(i,)) for i in range(NUM_READERS)]

    t0 = time.perf_counter()
    wt.start()
    for rt in rts:
        rt.start()
    wt.join()
    for rt in rts:
        rt.join()
    elapsed = time.perf_counter() - t0

    total_reads = sum(read_counts)
    total_torn = sum(torn_reads)

    print(f"\n  Writer updates:   {NUM_WRITES}")
    print(f"  Reader threads:   {NUM_READERS}")
    print(f"  Total reads:      {total_reads:,}")
    print(f"  Torn reads:       {total_torn}  "
          f"{'NONE -- seqlock working correctly' if total_torn == 0 else 'BUG!'}")
    print(f"  Elapsed:          {elapsed*1e3:.1f} ms")
    for i in range(NUM_READERS):
        print(f"    Reader {i}: {read_counts[i]:>8,} reads, "
              f"{torn_reads[i]} torn")
    print(f"\n  SeqLock properties:")
    print(f"    - Writers never block for readers (zero reader overhead)")
    print(f"    - Readers are wait-free when no writer is active")
    print(f"    - Readers retry only during the brief write window")
    print(f"    - Ideal for config/reference data (read >> write)\n")


def solution_5():
    """SPSC vs Locked Queue benchmark with latency percentiles."""
    print("=" * 65)
    print("  SOLUTION 5: SPSC vs Locked Queue Benchmark")
    print("=" * 65)

    # -- SPSC Ring Buffer (same as solution 1) --
    class SPSCRingBuffer:
        def __init__(self, cap_exp=10):
            self.capacity = 1 << cap_exp
            self.mask = self.capacity - 1
            self.buf = [None] * self.capacity
            self.write_idx = 0
            self.read_idx = 0

        def put(self, item):
            w = self.write_idx
            if ((w + 1) & self.mask) == self.read_idx:
                return False
            self.buf[w & self.mask] = item
            self.write_idx = (w + 1) & self.mask
            return True

        def get(self):
            r = self.read_idx
            if r == self.write_idx:
                return None
            item = self.buf[r & self.mask]
            self.read_idx = (r + 1) & self.mask
            return item

    # -- Mutex-protected deque --
    class LockedQueue:
        def __init__(self, capacity=1024):
            self.capacity = capacity
            self.q = collections.deque()
            self.lock = threading.Lock()

        def put(self, item):
            with self.lock:
                if len(self.q) >= self.capacity:
                    return False
                self.q.append(item)
                return True

        def get(self):
            with self.lock:
                if not self.q:
                    return None
                return self.q.popleft()

    NUM_ITEMS = 100_000

    def bench_queue(queue, label):
        """Returns (elapsed, per_item_latencies_ns)."""
        latencies = []
        consumed = []
        done = threading.Event()

        def producer():
            for i in range(NUM_ITEMS):
                while not queue.put(i):
                    pass
            done.set()

        def consumer():
            while True:
                t0 = time.perf_counter()
                item = queue.get()
                dt = time.perf_counter() - t0
                if item is not None:
                    consumed.append(item)
                    latencies.append(dt * 1e9)  # ns
                    if len(consumed) == NUM_ITEMS:
                        break
                elif done.is_set():
                    continue

        t_start = time.perf_counter()
        pt = threading.Thread(target=producer)
        ct = threading.Thread(target=consumer)
        pt.start()
        ct.start()
        pt.join()
        ct.join()
        elapsed = time.perf_counter() - t_start

        return elapsed, latencies, consumed

    # Run benchmarks
    spsc_elapsed, spsc_lat, spsc_data = bench_queue(
        SPSCRingBuffer(cap_exp=10), "SPSC"
    )
    locked_elapsed, locked_lat, locked_data = bench_queue(
        LockedQueue(capacity=1024), "Locked"
    )

    def percentile(data, p):
        k = int(len(data) * p / 100)
        k = min(k, len(data) - 1)
        return sorted(data)[k]

    def fmt_ns(v):
        if v > 1_000_000:
            return f"{v/1e6:.1f} ms"
        if v > 1_000:
            return f"{v/1e3:.1f} us"
        return f"{v:.0f} ns"

    spsc_p50 = percentile(spsc_lat, 50)
    spsc_p99 = percentile(spsc_lat, 99)
    spsc_max = max(spsc_lat)

    locked_p50 = percentile(locked_lat, 50)
    locked_p99 = percentile(locked_lat, 99)
    locked_max = max(locked_lat)

    print(f"\n  Items transferred: {NUM_ITEMS:,}")
    print(f"\n  {'Metric':<24} {'SPSC Ring':>16} {'Mutex Queue':>16}")
    print(f"  {'-'*24} {'-'*16} {'-'*16}")
    print(f"  {'Throughput (items/s)':<24} "
          f"{NUM_ITEMS/spsc_elapsed:>16,.0f} "
          f"{NUM_ITEMS/locked_elapsed:>16,.0f}")
    print(f"  {'Total time':<24} "
          f"{spsc_elapsed*1e3:>15.1f}ms "
          f"{locked_elapsed*1e3:>15.1f}ms")
    print(f"  {'p50 latency':<24} "
          f"{fmt_ns(spsc_p50):>16} "
          f"{fmt_ns(locked_p50):>16}")
    print(f"  {'p99 latency':<24} "
          f"{fmt_ns(spsc_p99):>16} "
          f"{fmt_ns(locked_p99):>16}")
    print(f"  {'Max latency':<24} "
          f"{fmt_ns(spsc_max):>16} "
          f"{fmt_ns(locked_max):>16}")
    print(f"  {'FIFO correct':<24} "
          f"{'Yes' if spsc_data == list(range(NUM_ITEMS)) else 'No':>16} "
          f"{'Yes' if locked_data == list(range(NUM_ITEMS)) else 'No':>16}")

    ratio = locked_p99 / spsc_p99 if spsc_p99 > 0 else float('inf')
    print(f"\n  p99 ratio (locked/SPSC): {ratio:.1f}x")
    print(f"\n  Why locks hurt tail latency:")
    print(f"    - Lock acquisition contends on a shared cache line")
    print(f"    - Lock holder can be preempted (priority inversion)")
    print(f"    - Waiters spin or sleep (lock convoying)")
    print(f"    - Worst-case is unbounded (OS scheduler dependent)")
    print(f"    - SPSC eliminates ALL of these: no shared mutable state\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print(QUIZ)
    print(QUIZ_ANSWERS)
    print()

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("=" * 65)
    print("  All Day 66 solutions complete.")
    print("=" * 65)
