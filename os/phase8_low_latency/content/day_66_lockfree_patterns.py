"""
===============================================================================
 DAY 66: LOCK-FREE PATTERNS — The Data Structures Behind Every Trading System
===============================================================================

In HFT, the hot path is everything. A single order-to-trade cycle at Jump
Trading or HRT must complete in under 1 microsecond. Locks are the enemy of
this goal -- not because they are slow in isolation, but because they introduce
UNBOUNDED and UNPREDICTABLE latency. Lock-free patterns replace mutex-guarded
data structures with designs that use atomic operations (CAS, memory fences)
to guarantee progress without ever blocking.

This lesson covers the four lock-free building blocks found in every production
trading system: SPSC ring buffers, memory pools, CAS-based algorithms, and
sequence locks.

===============================================================================
 SECTION 1: WHY LOCKS ARE PROBLEMATIC FOR LATENCY
===============================================================================

Four reasons locks destroy tail latency on the hot path:

  1. PRIORITY INVERSION
     A low-priority thread holds the lock while a high-priority trading
     thread spins or sleeps waiting for it. The OS may schedule other work
     before the low-priority thread finishes.

  2. LOCK CONVOYING
     Multiple threads queue behind a lock. When the holder releases, the
     next waiter acquires, but the others keep sleeping/spinning. Convoy
     forms behind the slowest holder.

       Thread A (holds lock)   Thread B (waiting)   Thread C (waiting)
       ┌────────────────┐      ┌──────────┐         ┌──────────┐
       │  critical sect  │──X──│  BLOCKED  │───X─────│  BLOCKED │
       └────────────────┘      └──────────┘         └──────────┘
             │                      │                     │
             ▼ release              ▼ acquires            ▼ still waiting
                                ┌────────────────┐
                                │  critical sect  │──X───(convoy grows)
                                └────────────────┘

  3. UNBOUNDED BLOCKING
     A thread holding a lock can be preempted by the OS scheduler, causing
     all waiters to stall for the entire timeslice (~1-10 ms). In HFT, 1 ms
     is an eternity -- thousands of market data updates missed.

  4. CACHE LINE BOUNCING
     A contended mutex lives on a cache line. Every lock/unlock transfers
     that cache line between cores (MESI invalidation). Under N-thread
     contention, each operation pays ~50-100 ns of cross-core latency.

       Core 0           L3 Cache / Interconnect          Core 1
       ┌──────┐         ┌─────────────────────┐         ┌──────┐
       │ LOCK │ ──INV──>│   cache line ping    │<──INV── │ LOCK │
       │      │ <──ACK──│      -pong-          │──ACK──> │      │
       └──────┘         └─────────────────────┘         └──────┘
        ~50 ns each way = ~100+ ns wasted per operation

===============================================================================
 SECTION 2: SPSC RING BUFFER — The HFT Workhorse
===============================================================================

The Single-Producer Single-Consumer (SPSC) ring buffer is the #1 data
structure connecting pipeline stages in every trading system. It requires
NO locks, NO CAS operations -- just careful memory ordering.

  Producer writes here
       │
       ▼
  ┌────┬────┬────┬────┬────┬────┬────┬────┐
  │ D3 │    │    │    │ D0 │ D1 │ D2 │    │
  └────┴────┴────┴────┴────┴────┴────┴────┘
    ▲                    ▲              ▲
    │                    │              │
   tail (write)        head (read)    wrap-around
    (producer owns)    (consumer owns)

  Capacity = 8 (power of 2)
  Index    = counter & (capacity - 1)   ← bitwise AND, no modulo!

  Rules:
  - Producer increments tail AFTER writing data (store-release)
  - Consumer increments head AFTER reading data (load-acquire)
  - Buffer is full when:  (tail - head) == capacity
  - Buffer is empty when: tail == head

  Why power-of-2?
  - index = counter & (size - 1) is a single AND instruction
  - counter % size would require expensive division
  - At 1M+ messages/sec, this matters

  Memory ordering (C++ / hardware):
  ┌─────────────┐                    ┌─────────────┐
  │  PRODUCER    │                    │  CONSUMER   │
  │              │                    │             │
  │ buf[tail] = x│                    │ x = buf[head]
  │  ↓ (barrier) │                    │  ↓ (barrier)│
  │ tail++       │  ── tail visible ──>  read tail  │
  │ (release)    │                    │ (acquire)   │
  │              │                    │  head++     │
  │ read head ◄──── head visible ────│ (release)   │
  │ (acquire)    │                    │             │
  └─────────────┘                    └─────────────┘

  The producer does a STORE-RELEASE on tail: all prior writes (including
  the data write) are visible before tail is incremented.
  The consumer does a LOAD-ACQUIRE on tail: it sees all writes that
  happened before the producer's release.

===============================================================================
 SECTION 3: MEMORY POOLS — Eliminating malloc() from the Hot Path
===============================================================================

malloc() is forbidden on the HFT hot path because:
  - It can acquire an internal lock (glibc malloc uses arenas with locks)
  - It can call mmap() / sbrk(), which are syscalls (~1-10 us)
  - It fragments memory over time, causing TLB misses
  - It has unpredictable latency: O(1) best case, O(n) worst case

Solution: pre-allocate a fixed-size pool of objects at startup.

  Memory Pool (free list):
  ┌──────────────────────────────────────────────────┐
  │  Pool of 8 blocks (each 64 bytes, one cache line)│
  │                                                  │
  │  ┌───────┐   ┌───────┐   ┌───────┐   ┌───────┐ │
  │  │ FREE  │──>│ FREE  │──>│ FREE  │──>│ FREE  │ │
  │  │ blk 0 │   │ blk 1 │   │ blk 2 │   │ blk 3 │ │
  │  └───────┘   └───────┘   └───────┘   └───────┘ │
  │       ▲                                         │
  │       │                                         │
  │   free_head                                     │
  │                                                 │
  │  ┌───────┐   ┌───────┐   ┌───────┐   ┌───────┐│
  │  │ IN USE│   │ IN USE│   │ IN USE│   │ IN USE││
  │  │ blk 4 │   │ blk 5 │   │ blk 6 │   │ blk 7 ││
  │  └───────┘   └───────┘   └───────┘   └───────┘│
  └──────────────────────────────────────────────────┘

  Alloc: pop from free_head           O(1), no syscall
  Free:  push onto free_head          O(1), no syscall
  Every alloc/free is exactly the same cost -- no jitter.

===============================================================================
 SECTION 4: CAS AND THE ABA PROBLEM
===============================================================================

Compare-And-Swap (CAS) is the universal lock-free primitive:

    bool CAS(addr, expected, desired):
        atomically:
            if *addr == expected:
                *addr = desired
                return true
            else:
                return false

  CAS Loop Flow (lock-free update pattern):

    ┌──────────────────────────┐
    │  old = atomic_load(addr) │◄──────────────┐
    ├──────────────────────────┤               │
    │  new = compute(old)      │               │
    ├──────────────────────────┤               │
    │  ok = CAS(addr, old, new)│               │
    ├─────────┬────────────────┤               │
    │  TRUE   │     FALSE      │───── retry ───┘
    ├─────────┘                │
    │  done                    │
    └──────────────────────────┘

  THE ABA PROBLEM:

    Thread 1: reads *ptr = A, gets preempted
    Thread 2: changes *ptr from A -> B -> A  (A is recycled!)
    Thread 1: CAS(ptr, A, C) succeeds -- but the world has changed

    Solutions:
    1. Tagged pointers: pack a monotonic counter with the pointer
       (CMPXCHG16B on x86-64 for 128-bit CAS)
    2. Hazard pointers: each thread publishes pointers it is using;
       reclaimer skips those pointers
    3. Epoch-based reclamation (used in crossbeam-epoch in Rust):
       threads enter an epoch, retired nodes freed only when all
       threads have advanced past the retirement epoch

===============================================================================
 SECTION 5: SEQUENCE LOCKS (SEQLOCK)
===============================================================================

A seqlock is an optimistic locking primitive for read-heavy workloads.
Writers increment a sequence number before and after writing. Readers
check the sequence: if it changed or is odd, re-read.

  Writer:                          Reader:
  ┌───────────────────┐            ┌───────────────────────┐
  │ seq++ (now odd)   │            │ do {                  │
  │ write data...     │            │   s1 = load(seq)      │
  │ seq++ (now even)  │            │   if (s1 & 1) continue│
  └───────────────────┘            │   data = read(...)    │
                                   │   s2 = load(seq)      │
  seq odd = write in progress      │ } while (s1 != s2)    │
  seq even = consistent state      │ // data is valid      │
                                   └───────────────────────┘

  Properties:
  - Readers never block the writer (good for real-time)
  - Readers retry if they raced with a writer (optimistic)
  - Zero overhead for reads when there is no contention
  - Perfect for: shared timestamps, configuration, market data snapshots

  HFT use case: a single writer thread updates the "last known fair value"
  for an instrument. Hundreds of strategy threads read it without locks.

===============================================================================
 INTERVIEW Q&A -- HFT FOCUS
===============================================================================

INTERVIEW: Q: "Implement a lock-free SPSC ring buffer."
INTERVIEW: A: Use a power-of-2 sized array with head and tail counters.
  Producer writes data then increments tail with store-release semantics.
  Consumer reads tail with load-acquire, reads data, then increments head
  with store-release. No CAS needed because each index is owned by exactly
  one thread. The key insight is that the producer only writes tail and reads
  head, while the consumer only writes head and reads tail -- no shared
  mutable state. Use bitwise AND (index & (size-1)) instead of modulo for
  the wrap-around. In C++, use std::atomic with memory_order_release for
  stores and memory_order_acquire for loads.

INTERVIEW: Q: "Why can't you use malloc() on the hot path?"
INTERVIEW: A: malloc() has multiple sources of unbounded latency:
  1. Internal locks: glibc malloc uses per-arena mutexes. Under contention,
     your trading thread blocks waiting for an unrelated thread's allocation.
  2. Syscalls: when the allocator needs more memory, it calls mmap() or
     sbrk(), which trap into the kernel (~1-10 us).
  3. Fragmentation: over time, the heap fragments, causing longer search
     times and TLB misses from scattered pages.
  4. Page faults: newly allocated pages may not be physically mapped. The
     first write triggers a page fault (~2-10 us).
  Solution: pre-allocate a fixed-size memory pool at startup. Alloc/free
  is a simple free-list pop/push -- O(1), deterministic, no syscalls.

INTERVIEW: Q: "What is the ABA problem and how do you solve it?"
INTERVIEW: A: In CAS-based algorithms, if a value changes A->B->A, a
  concurrent CAS still sees A and succeeds, even though the underlying
  data structure has changed. This corrupts lock-free stacks and queues
  where nodes are recycled. Solutions:
  1. Tagged/versioned pointers: pair the pointer with a monotonically
     increasing counter. CAS on the pair (128-bit CAS via CMPXCHG16B).
  2. Hazard pointers: threads publish pointers they are currently using;
     the reclaimer defers freeing any published pointer.
  3. Epoch-based reclamation: threads enter epochs; retired objects are
     freed only after all threads have advanced past the retirement epoch.
  4. On ARM/RISC-V, LL/SC is inherently immune to ABA because it monitors
     the cache line address, not the value.

INTERVIEW: Q: "Explain memory ordering requirements for a lock-free queue."
INTERVIEW: A: For an SPSC queue, the producer must use store-release when
  updating the tail pointer. This ensures the data written to the buffer
  slot is visible to the consumer BEFORE the tail increment is visible.
  The consumer must use load-acquire when reading the tail pointer. This
  creates a happens-before relationship: everything the producer did before
  the release is guaranteed visible after the consumer's acquire. Without
  proper ordering, the consumer might read the updated tail but see stale
  data in the buffer -- a silent data corruption bug. On x86 (TSO), stores
  are not reordered with other stores, so release semantics are free. But
  on ARM (weakly ordered), explicit barriers (DMB) are required.

===============================================================================
"""

import threading
import time
import ctypes
import platform
import statistics

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates lock-free patterns using GIL-protected operations.
# In production C/C++, you would use std::atomic, memory_order_acquire/
# release, and hardware CAS (LOCK CMPXCHG on x86) instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: SPSC Ring Buffer — Lock-Free Inter-Thread Communication
# =============================================================================

def demo_1_spsc_ring_buffer():
    """
    Implements a fully working SPSC (Single-Producer Single-Consumer) ring
    buffer and tests it with a producer and consumer thread.

    This is the exact pattern used in HFT systems to connect pipeline stages:
    market data -> strategy -> order gateway, each linked by SPSC queues.

    Key design choices:
    - Power-of-2 capacity for bitwise AND indexing
    - Separate head/tail counters, each owned by one thread
    - No locks, no CAS -- only load/store with proper ordering
    """
    print("  SPSC Ring Buffer: Lock-Free Producer-Consumer")
    print("  " + "-" * 56)

    class SPSCRingBuffer:
        """
        Lock-free single-producer single-consumer ring buffer.

        In C/C++ you would use std::atomic with memory_order_release/acquire.
        In Python, we rely on the GIL making individual attribute stores atomic
        for correctness, but the DESIGN is what matters -- this is the exact
        algorithm you would implement in C++ for production.
        """

        def __init__(self, capacity):
            # Capacity must be power of 2
            assert capacity > 0 and (capacity & (capacity - 1)) == 0, \
                "Capacity must be a power of 2"
            self._capacity = capacity
            self._mask = capacity - 1  # For bitwise AND indexing
            self._buffer = [None] * capacity
            # Head (read index) -- owned by consumer
            # Tail (write index) -- owned by producer
            # These are monotonically increasing; wrap via & mask
            self._head = 0  # Consumer reads from here
            self._tail = 0  # Producer writes here

        def put(self, item):
            """
            Producer: write item to buffer.
            Returns True if successful, False if buffer is full.

            Memory ordering (C++ equivalent):
              buffer[tail & mask] = item;
              tail.store(tail + 1, memory_order_release);
            """
            tail = self._tail
            head = self._head  # Load-acquire in C++

            if (tail - head) >= self._capacity:
                return False  # Full

            self._buffer[tail & self._mask] = item
            # Release semantics: data is written before tail is updated
            self._tail = tail + 1
            return True

        def get(self):
            """
            Consumer: read item from buffer.
            Returns (True, item) if successful, (False, None) if empty.

            Memory ordering (C++ equivalent):
              if (head == tail.load(memory_order_acquire)) return empty;
              item = buffer[head & mask];
              head.store(head + 1, memory_order_release);
            """
            head = self._head
            tail = self._tail  # Load-acquire in C++

            if head == tail:
                return False, None  # Empty

            item = self._buffer[head & self._mask]
            # Release semantics: data is read before head is updated
            self._head = head + 1
            return True, item

        def size(self):
            return self._tail - self._head

        def empty(self):
            return self._head == self._tail

    # --- Test with producer and consumer threads ---
    NUM_ITEMS = 200_000
    BUFFER_SIZE = 1024  # Power of 2

    ring = SPSCRingBuffer(BUFFER_SIZE)
    produced = []
    consumed = []
    producer_spins = [0]
    consumer_spins = [0]

    def producer():
        spins = 0
        for i in range(NUM_ITEMS):
            while not ring.put(i):
                spins += 1  # Buffer full, spin (busy-wait)
            produced.append(i)
        producer_spins[0] = spins

    def consumer():
        spins = 0
        count = 0
        while count < NUM_ITEMS:
            ok, item = ring.get()
            if ok:
                consumed.append(item)
                count += 1
            else:
                spins += 1  # Buffer empty, spin
        consumer_spins[0] = spins

    start = time.perf_counter()
    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)
    t_prod.start()
    t_cons.start()
    t_prod.join()
    t_cons.join()
    elapsed = time.perf_counter() - start

    # Verify correctness
    correct_order = consumed == list(range(NUM_ITEMS))
    correct_count = len(consumed) == NUM_ITEMS

    print(f"  Buffer capacity: {BUFFER_SIZE} (2^{BUFFER_SIZE.bit_length()-1})")
    print(f"  Items transferred: {NUM_ITEMS:,}")
    print(f"  Correct count: {correct_count}")
    print(f"  Correct order (FIFO preserved): {correct_order}")
    print(f"  Producer spins (buffer full): {producer_spins[0]:,}")
    print(f"  Consumer spins (buffer empty): {consumer_spins[0]:,}")
    print(f"  Throughput: {NUM_ITEMS / elapsed:,.0f} items/sec")
    print(f"  Time: {elapsed:.4f}s")
    print()
    print(f"  Key insight: ZERO locks, ZERO CAS operations. The producer")
    print(f"  and consumer never contend on the same variable for writes.")
    print(f"  This is why SPSC queues dominate HFT architectures.")
    print()


# =============================================================================
# DEMO 2: Memory Pool — O(1) Alloc/Free Without malloc()
# =============================================================================

def demo_2_memory_pool():
    """
    Implements a fixed-size memory pool with O(1) allocation and deallocation
    using an intrusive free list. Benchmarks it against regular Python list
    allocation to demonstrate the consistency advantage.

    In production C++ HFT code, each object type (Order, Quote, Fill) has its
    own pre-allocated pool. During trading hours, zero calls to malloc/new.
    """
    print("  Memory Pool: O(1) Alloc/Free, Zero Syscalls")
    print("  " + "-" * 56)

    class MemoryPool:
        """
        Fixed-size object pool using an intrusive free list.

        Each block stores its "next free" index when unallocated.
        Alloc = pop from free list head.  O(1)
        Free  = push onto free list head. O(1)

        In C++, this would be a contiguous array of fixed-size blocks with
        a singly-linked free list threaded through the blocks themselves
        (intrusive -- no extra memory for list nodes).
        """

        def __init__(self, block_count, block_factory=None):
            """
            Pre-allocate block_count objects.
            block_factory: callable returning a new object, or None for dicts.
            """
            self._capacity = block_count
            self._factory = block_factory or (lambda: {})

            # Pre-allocate all blocks
            self._blocks = [self._factory() for _ in range(block_count)]

            # Free list: stack of available indices
            # In C, this would be an intrusive linked list through the blocks
            self._free_stack = list(range(block_count))  # All free initially
            self._allocated = 0

        def alloc(self):
            """
            O(1) allocation: pop index from free stack.
            Returns (index, block) or (None, None) if pool exhausted.
            """
            if not self._free_stack:
                return None, None  # Pool exhausted -- NEVER happens in good design

            idx = self._free_stack.pop()
            self._allocated += 1
            return idx, self._blocks[idx]

        def free(self, idx):
            """
            O(1) deallocation: push index back onto free stack.
            """
            self._free_stack.append(idx)
            self._allocated -= 1

        @property
        def available(self):
            return len(self._free_stack)

        @property
        def utilization(self):
            return self._allocated / self._capacity

    # --- Benchmark: Pool vs Dynamic Allocation ---
    POOL_SIZE = 10_000
    OPS = 50_000  # Total alloc/free cycles

    # Pool-based allocation
    pool = MemoryPool(POOL_SIZE, block_factory=lambda: {"price": 0.0, "qty": 0, "side": ""})

    pool_latencies = []
    active_handles = []

    start = time.perf_counter()
    for i in range(OPS):
        t0 = time.perf_counter_ns()
        if active_handles and (i % 3 != 0 or pool.available == 0):
            # Free an old block
            old_idx = active_handles.pop(0)
            pool.free(old_idx)
        else:
            # Allocate
            idx, block = pool.alloc()
            if idx is not None:
                block["price"] = 100.0 + i * 0.01
                block["qty"] = i
                block["side"] = "BUY"
                active_handles.append(idx)
        t1 = time.perf_counter_ns()
        pool_latencies.append(t1 - t0)
    pool_time = time.perf_counter() - start

    # Dynamic allocation (simulating malloc)
    dynamic_latencies = []
    active_objects = []

    start = time.perf_counter()
    for i in range(OPS):
        t0 = time.perf_counter_ns()
        if active_objects and (i % 3 != 0 or len(active_objects) >= POOL_SIZE):
            # "Free" -- just remove reference
            active_objects.pop(0)
        else:
            # "Allocate" -- create new object each time
            obj = {"price": 100.0 + i * 0.01, "qty": i, "side": "BUY"}
            active_objects.append(obj)
        t1 = time.perf_counter_ns()
        dynamic_latencies.append(t1 - t0)
    dynamic_time = time.perf_counter() - start

    # Compare latency distributions
    pool_p50 = sorted(pool_latencies)[len(pool_latencies) // 2]
    pool_p99 = sorted(pool_latencies)[int(len(pool_latencies) * 0.99)]
    pool_max = max(pool_latencies)

    dyn_p50 = sorted(dynamic_latencies)[len(dynamic_latencies) // 2]
    dyn_p99 = sorted(dynamic_latencies)[int(len(dynamic_latencies) * 0.99)]
    dyn_max = max(dynamic_latencies)

    print(f"  Pool size: {POOL_SIZE:,} blocks, Operations: {OPS:,}")
    print()
    print(f"  {'Metric':<20} {'Memory Pool':>15} {'Dynamic Alloc':>15}")
    print(f"  {'─' * 20} {'─' * 15} {'─' * 15}")
    print(f"  {'Total time':<20} {pool_time*1000:>12.2f} ms {dynamic_time*1000:>12.2f} ms")
    print(f"  {'p50 latency':<20} {pool_p50:>12} ns {dyn_p50:>12} ns")
    print(f"  {'p99 latency':<20} {pool_p99:>12} ns {dyn_p99:>12} ns")
    print(f"  {'Max latency':<20} {pool_max:>12} ns {dyn_max:>12} ns")
    print(f"  {'Jitter (p99/p50)':<20} {pool_p99/max(pool_p50,1):>12.1f}x {dyn_p99/max(dyn_p50,1):>12.1f}x")
    print()
    print(f"  Key insight: The pool has PREDICTABLE latency. In real C++, the")
    print(f"  difference is dramatic: malloc() can spike to 10+ us (mmap syscall)")
    print(f"  while a pool alloc is always ~5-10 ns. HFT cares about WORST case,")
    print(f"  not average case -- one 10 us stall loses the race.")
    print()


# =============================================================================
# DEMO 3: CAS Simulation — Lock-Free Updates and the ABA Problem
# =============================================================================

def demo_3_cas_simulation():
    """
    Simulates CAS (Compare-And-Swap) operations to demonstrate:
    1. How lock-free counters work using CAS loops
    2. The ABA problem with a lock-free stack
    3. How tagged pointers / version counters solve ABA

    In real hardware, CAS is a single instruction (LOCK CMPXCHG on x86).
    Here we simulate the semantics to focus on the algorithm.
    """
    print("  CAS Simulation: Lock-Free Updates and ABA Problem")
    print("  " + "-" * 56)

    class AtomicRef:
        """Simulates an atomic reference with CAS support."""
        def __init__(self, initial=None):
            self._value = initial
            self._lock = threading.Lock()  # Simulates hardware atomicity
            self.cas_attempts = 0
            self.cas_failures = 0

        def load(self):
            with self._lock:
                return self._value

        def cas(self, expected, desired):
            """Returns True if swap succeeded."""
            with self._lock:
                self.cas_attempts += 1
                if self._value is expected or self._value == expected:
                    self._value = desired
                    return True
                self.cas_failures += 1
                return False

    # Part 1: Lock-free counter via CAS loop
    print("  Part A: Lock-free counter via CAS loop")
    print()

    counter = AtomicRef(0)
    NUM_THREADS = 8
    INCREMENTS = 5000

    def cas_increment(atom, count):
        for _ in range(count):
            while True:
                old = atom.load()
                if atom.cas(old, old + 1):
                    break

    threads = []
    start = time.perf_counter()
    for _ in range(NUM_THREADS):
        t = threading.Thread(target=cas_increment, args=(counter, INCREMENTS))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = NUM_THREADS * INCREMENTS
    actual = counter.load()
    print(f"    Threads: {NUM_THREADS}, Increments/thread: {INCREMENTS:,}")
    print(f"    Expected: {expected:,}, Actual: {actual:,}, Correct: {actual == expected}")
    print(f"    CAS attempts: {counter.cas_attempts:,}, Failures: {counter.cas_failures:,}")
    if counter.cas_attempts > 0:
        print(f"    Failure rate: {counter.cas_failures / counter.cas_attempts:.1%}")
    print(f"    Time: {elapsed:.4f}s")
    print()

    # Part 2: ABA problem demonstration
    print("  Part B: ABA Problem Demonstration")
    print()

    class Node:
        def __init__(self, val, nxt=None):
            self.val = val
            self.nxt = nxt
        def __repr__(self):
            return f"Node({self.val})"

    node_a = Node("A")
    node_b = Node("B")
    node_c = Node("C")

    # Stack: top -> A -> B -> C
    node_a.nxt = node_b
    node_b.nxt = node_c
    stack_top = AtomicRef(node_a)

    print("    Initial stack: top -> A -> B -> C")

    # Thread 1 reads top=A, next=B (wants to pop A, set top=B)
    t1_old_top = stack_top.load()  # A
    t1_next = t1_old_top.nxt       # B
    print(f"    Thread 1: reads top={t1_old_top.val}, next={t1_next.val}")
    print(f"    Thread 1: preempted...")
    print()

    # Thread 2 runs: pop A, pop B, push A back
    stack_top._value = node_b      # pop A -> top=B
    stack_top._value = node_c      # pop B -> top=C
    node_a.nxt = node_c
    stack_top._value = node_a      # push A -> top=A (same node, but B is gone!)
    print(f"    Thread 2: pop A, pop B, push A back")
    print(f"    Stack is now: top -> A -> C  (B is gone!)")
    print()

    # Thread 1 resumes: CAS(top, A, B) -- A is there, so it succeeds!
    success = stack_top.cas(t1_old_top, t1_next)
    print(f"    Thread 1 resumes: CAS(top, A, B) = {success}")
    print(f"    BUG! top is now B, but B->next was set when B->C existed.")
    print(f"    B might point to freed memory in C/C++. Stack corrupted!")
    print()

    # Part 3: Solution with version counter
    print("  Part C: Solution -- Tagged CAS (version counter)")
    print()

    class VersionedAtomicRef:
        """Atomic reference with version tag to prevent ABA."""
        def __init__(self, initial=None):
            self._value = initial
            self._version = 0
            self._lock = threading.Lock()

        def load(self):
            with self._lock:
                return self._value, self._version

        def cas(self, expected_val, expected_ver, desired_val):
            with self._lock:
                if (self._value is expected_val and
                        self._version == expected_ver):
                    self._value = desired_val
                    self._version += 1  # Monotonically increasing
                    return True
                return False

    # Replay the scenario with versioned CAS
    node_a2 = Node("A")
    node_b2 = Node("B")
    node_c2 = Node("C")
    node_a2.nxt = node_b2
    node_b2.nxt = node_c2

    vstack = VersionedAtomicRef(node_a2)

    # Thread 1 reads value AND version
    t1_val, t1_ver = vstack.load()
    print(f"    Thread 1: reads top={t1_val.val}, version={t1_ver}")

    # Thread 2 modifies stack (version increments each time)
    vstack.cas(node_a2, 0, node_b2)  # pop A, ver -> 1
    vstack.cas(node_b2, 1, node_c2)  # pop B, ver -> 2
    node_a2.nxt = node_c2
    vstack.cas(node_c2, 2, node_a2)  # push A back, ver -> 3
    _, cur_ver = vstack.load()
    print(f"    Thread 2: pop A, pop B, push A -> version now {cur_ver}")

    # Thread 1 tries CAS with stale version
    result = vstack.cas(t1_val, t1_ver, t1_next)
    print(f"    Thread 1: CAS(top=A, ver={t1_ver}, new=B) -> {result}")
    print(f"    ABA DETECTED! Version mismatch (expected {t1_ver}, actual {cur_ver})")
    print(f"    Thread 1 must retry with fresh state -- corruption prevented.")
    print()


# =============================================================================
# DEMO 4: SPSC Ring Buffer vs Mutex-Protected Queue — Latency Comparison
# =============================================================================

def demo_4_spsc_vs_locked():
    """
    Benchmarks the SPSC ring buffer against a mutex-protected queue to
    quantify the latency advantage of lock-free design.

    In production C++, the difference is 5-50x. In Python, the GIL muddies
    the picture, but the structural advantage is still visible: the SPSC
    queue has less overhead per operation and more predictable latency.
    """
    print("  SPSC vs Locked Queue: Latency Benchmark")
    print("  " + "-" * 56)

    # --- SPSC Ring Buffer (from Demo 1, inlined) ---
    class SPSCQueue:
        def __init__(self, capacity):
            assert capacity > 0 and (capacity & (capacity - 1)) == 0
            self._cap = capacity
            self._mask = capacity - 1
            self._buf = [None] * capacity
            self._head = 0
            self._tail = 0

        def put(self, item):
            if (self._tail - self._head) >= self._cap:
                return False
            self._buf[self._tail & self._mask] = item
            self._tail += 1
            return True

        def get(self):
            if self._head == self._tail:
                return False, None
            item = self._buf[self._head & self._mask]
            self._head += 1
            return True, item

    # --- Mutex-Protected Queue ---
    class LockedQueue:
        def __init__(self, capacity):
            self._capacity = capacity
            self._queue = []
            self._lock = threading.Lock()

        def put(self, item):
            with self._lock:
                if len(self._queue) >= self._capacity:
                    return False
                self._queue.append(item)
                return True

        def get(self):
            with self._lock:
                if not self._queue:
                    return False, None
                return True, self._queue.pop(0)

    NUM_ITEMS = 100_000
    CAPACITY = 4096

    def benchmark_queue(queue_obj, num_items, label):
        """Run producer-consumer and measure per-operation latency."""
        latencies_put = []
        latencies_get = []
        items_received = []
        producer_done = threading.Event()

        def producer():
            for i in range(num_items):
                t0 = time.perf_counter_ns()
                while not queue_obj.put(i):
                    pass  # spin
                t1 = time.perf_counter_ns()
                latencies_put.append(t1 - t0)
            producer_done.set()

        def consumer():
            count = 0
            while count < num_items:
                t0 = time.perf_counter_ns()
                ok, item = queue_obj.get()
                t1 = time.perf_counter_ns()
                if ok:
                    items_received.append(item)
                    latencies_get.append(t1 - t0)
                    count += 1

        start = time.perf_counter()
        tp = threading.Thread(target=producer)
        tc = threading.Thread(target=consumer)
        tp.start()
        tc.start()
        tp.join()
        tc.join()
        elapsed = time.perf_counter() - start

        all_latencies = latencies_put + latencies_get
        all_latencies.sort()
        n = len(all_latencies)

        return {
            "label": label,
            "correct": items_received == list(range(num_items)),
            "throughput": num_items / elapsed,
            "time": elapsed,
            "p50": all_latencies[n // 2] if n else 0,
            "p99": all_latencies[int(n * 0.99)] if n else 0,
            "p999": all_latencies[int(n * 0.999)] if n else 0,
            "max": all_latencies[-1] if n else 0,
        }

    # Run benchmarks
    spsc = SPSCQueue(CAPACITY)
    locked = LockedQueue(CAPACITY)

    result_spsc = benchmark_queue(spsc, NUM_ITEMS, "SPSC Ring Buffer")
    result_locked = benchmark_queue(locked, NUM_ITEMS, "Locked Queue")

    print(f"  Items: {NUM_ITEMS:,}, Buffer capacity: {CAPACITY}")
    print()
    print(f"  {'Metric':<20} {'SPSC (lock-free)':>18} {'Mutex Queue':>18}")
    print(f"  {'─' * 20} {'─' * 18} {'─' * 18}")
    print(f"  {'Correct':.<20} {str(result_spsc['correct']):>18} {str(result_locked['correct']):>18}")
    print(f"  {'Throughput':.<20} {result_spsc['throughput']:>14,.0f}/s {result_locked['throughput']:>14,.0f}/s")
    print(f"  {'Total time':.<20} {result_spsc['time']*1000:>15.1f}ms {result_locked['time']*1000:>15.1f}ms")
    print(f"  {'p50 latency':.<20} {result_spsc['p50']:>15}ns {result_locked['p50']:>15}ns")
    print(f"  {'p99 latency':.<20} {result_spsc['p99']:>15}ns {result_locked['p99']:>15}ns")
    print(f"  {'p99.9 latency':.<20} {result_spsc['p999']:>15}ns {result_locked['p999']:>15}ns")
    print(f"  {'Max latency':.<20} {result_spsc['max']:>15}ns {result_locked['max']:>15}ns")
    print()

    if result_locked['p99'] > 0 and result_spsc['p99'] > 0:
        ratio = result_locked['p99'] / result_spsc['p99']
        print(f"  p99 ratio (locked/SPSC): {ratio:.1f}x")

    print()
    print(f"  Key insight: The SPSC queue avoids mutex acquire/release on every")
    print(f"  operation. In C++ on real hardware, this difference is 5-50x at p99.")
    print(f"  More importantly, the SPSC max latency is bounded -- no risk of")
    print(f"  thread preemption while holding a lock causing 10+ ms stalls.")
    print()


# =============================================================================
# DEMO 5: Sequence Lock (SeqLock) — Optimistic Reads for Read-Heavy Workloads
# =============================================================================

def demo_5_seqlock():
    """
    Implements a sequence lock (seqlock) for a shared data structure that is
    read far more often than written.

    Use case in HFT: a single pricing thread updates the "last fair value"
    for each instrument. Dozens of strategy threads read it without locks.
    Readers never block the writer -- they simply retry if they detect a
    concurrent write.

    Protocol:
    - Writer: increment seq (odd = write in progress), write data, increment
      seq again (even = consistent)
    - Reader: read seq, if odd retry. Read data. Read seq again. If changed,
      retry. Otherwise data is valid.
    """
    print("  Sequence Lock: Optimistic Reads for Read-Heavy Workloads")
    print("  " + "-" * 56)

    class SeqLock:
        """
        Sequence lock implementation.

        In C++, the sequence counter would be std::atomic<uint64_t>.
        Reads of the data would use acquire fences to prevent reordering.
        """

        def __init__(self):
            self._seq = 0  # Even = no write in progress
            self._lock = threading.Lock()  # Protects writer-writer exclusion
            # Shared data: a "market data snapshot"
            self.bid = 0.0
            self.ask = 0.0
            self.last = 0.0
            self.volume = 0

        def write(self, bid, ask, last, volume):
            """
            Writer: acquire lock (for multi-writer; single writer can skip),
            bump seq to odd, write data, bump seq to even.
            """
            with self._lock:
                self._seq += 1          # Now odd -> write in progress
                # In C++: atomic_thread_fence(memory_order_release)
                self.bid = bid
                self.ask = ask
                self.last = last
                self.volume = volume
                # In C++: atomic_thread_fence(memory_order_release)
                self._seq += 1          # Now even -> write complete

        def read(self):
            """
            Reader: optimistic read with retry on conflict.
            Returns (bid, ask, last, volume) -- guaranteed consistent snapshot.
            """
            while True:
                s1 = self._seq
                if s1 & 1:
                    # Odd: write in progress, spin
                    continue

                # In C++: atomic_thread_fence(memory_order_acquire)
                bid = self.bid
                ask = self.ask
                last = self.last
                volume = self.volume
                # In C++: atomic_thread_fence(memory_order_acquire)

                s2 = self._seq
                if s1 == s2:
                    return bid, ask, last, volume
                # Sequence changed: a write happened during our read, retry

    # --- Test: one writer, multiple readers ---
    seqlock = SeqLock()
    NUM_WRITES = 50_000
    NUM_READERS = 4
    stop_flag = threading.Event()

    write_count = [0]
    read_counts = [0] * NUM_READERS
    read_retries = [0] * NUM_READERS
    inconsistencies = [0] * NUM_READERS

    def writer():
        for i in range(NUM_WRITES):
            price = 100.0 + i * 0.01
            spread = 0.02
            seqlock.write(
                bid=price - spread / 2,
                ask=price + spread / 2,
                last=price,
                volume=i * 100
            )
            write_count[0] = i + 1
        stop_flag.set()

    def reader(reader_id):
        reads = 0
        retries = 0
        bad = 0
        while not stop_flag.is_set() or reads < 100:
            bid, ask, last, volume = seqlock.read()
            reads += 1
            # Consistency check: ask should always be > bid
            if ask < bid:
                bad += 1
            # Count retries by checking if we had to loop
            # (The retry is internal to seqlock.read())
        read_counts[reader_id] = reads
        inconsistencies[reader_id] = bad

    # Run benchmark
    start = time.perf_counter()
    threads = [threading.Thread(target=writer)]
    for i in range(NUM_READERS):
        threads.append(threading.Thread(target=reader, args=(i,)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    total_reads = sum(read_counts)
    total_bad = sum(inconsistencies)

    print(f"  Writer updates: {NUM_WRITES:,}")
    print(f"  Reader threads: {NUM_READERS}")
    print(f"  Total reads: {total_reads:,}")
    print(f"  Inconsistent reads: {total_bad} (should be 0)")
    print(f"  Read/Write ratio: {total_reads / max(NUM_WRITES, 1):.1f}:1")
    print(f"  Time: {elapsed:.4f}s")
    print()
    print(f"  Reads per reader:")
    for i in range(NUM_READERS):
        print(f"    Reader {i}: {read_counts[i]:>10,} reads")
    print()
    print(f"  Key insight: Readers NEVER block the writer. In HFT, the writer")
    print(f"  is the market data thread -- it must NEVER stall. Seqlocks let")
    print(f"  strategy threads read the latest price without interfering with")
    print(f"  the critical update path. Cost: occasional retry (~1 extra read).")
    print()

    # --- Compare with RWLock for perspective ---
    print("  Comparison: SeqLock vs RWLock conceptual tradeoffs")
    print()
    print(f"  {'Property':<30} {'SeqLock':>15} {'RWLock':>15}")
    print(f"  {'─' * 30} {'─' * 15} {'─' * 15}")
    print(f"  {'Writer blocks readers?':<30} {'No':>15} {'Yes':>15}")
    print(f"  {'Readers block writer?':<30} {'No':>15} {'Yes':>15}")
    print(f"  {'Reader can see torn data?':<30} {'Retries':>15} {'Never':>15}")
    print(f"  {'Writer starvation risk?':<30} {'None':>15} {'Yes':>15}")
    print(f"  {'Best for HFT hot path?':<30} {'Yes':>15} {'No':>15}")
    print()


# =============================================================================
# MAIN
# =============================================================================

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <new>

// SPSC queue with cache-line padding (production HFT pattern).
// Replaces Python's SPSCRingBuffer with real atomics + alignment.

template<typename T, size_t N>
class alignas(64) SPSCQueue {
    static_assert((N & (N - 1)) == 0, "N must be power of 2");
    static constexpr size_t Mask = N - 1;

    // Separate cache lines: no false sharing between producer/consumer.
    alignas(64) std::atomic<size_t> head_{0};   // written by consumer
    alignas(64) std::atomic<size_t> tail_{0};   // written by producer
    alignas(64) T slots_[N];                     // pre-allocated ring

public:
    bool try_push(const T& val) {
        size_t t = tail_.load(std::memory_order_relaxed);
        size_t h = head_.load(std::memory_order_acquire);
        if (t - h >= N) return false;       // full -- back-pressure
        slots_[t & Mask] = val;
        tail_.store(t + 1, std::memory_order_release);  // publish
        return true;
    }

    bool try_pop(T& val) {
        size_t h = head_.load(std::memory_order_relaxed);
        size_t t = tail_.load(std::memory_order_acquire);
        if (h >= t) return false;           // empty
        val = slots_[h & Mask];
        head_.store(h + 1, std::memory_order_release);  // consume
        return true;
    }
};

// Memory pool: pre-allocate objects, free-list for O(1) alloc/free.
// struct alignas(64) PoolNode { PoolNode* next; };
// std::atomic<PoolNode*> free_head;  // Treiber stack as free list

// KEY: alignas(64) = separate cache lines, zero false sharing.
// No CAS needed -- single writer per atomic variable.
"""


if __name__ == "__main__":
    print("=" * 60)
    print(" DAY 66: LOCK-FREE PATTERNS")
    print(" The Data Structures Behind Every Trading System")
    print("=" * 60)
    print()
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python: {platform.python_version()}")
    print()

    demos = [
        ("DEMO 1: SPSC Ring Buffer", demo_1_spsc_ring_buffer),
        ("DEMO 2: Memory Pool", demo_2_memory_pool),
        ("DEMO 3: CAS Simulation & ABA Problem", demo_3_cas_simulation),
        ("DEMO 4: SPSC vs Locked Queue Benchmark", demo_4_spsc_vs_locked),
        ("DEMO 5: Sequence Lock (SeqLock)", demo_5_seqlock),
    ]

    for title, func in demos:
        print("=" * 60)
        print(f" {title}")
        print("=" * 60)
        print()
        try:
            func()
        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
        print()

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("=" * 60)
    print(" KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. SPSC ring buffers are the #1 data structure in HFT. They connect
     every pipeline stage (market data -> strategy -> order gateway)
     with zero locks and zero CAS operations. Power-of-2 sizing enables
     bitwise AND indexing. Memory ordering (store-release / load-acquire)
     is the only synchronization needed.

  2. Memory pools eliminate malloc() from the hot path. Pre-allocate all
     objects at startup, use a free list for O(1) alloc/free. In production,
     each object type (Order, Quote, Fill) has its own pool. Never call
     new/malloc during trading hours.

  3. CAS (Compare-And-Swap) is the universal lock-free primitive, but it
     has the ABA problem: if a value changes A->B->A, CAS succeeds when
     it should not. Solutions: tagged pointers (version counter), hazard
     pointers, or epoch-based reclamation.

  4. Sequence locks (seqlocks) are ideal for read-heavy shared state like
     price feeds. The writer never blocks, readers optimistically read and
     retry if they detect a concurrent write. Zero contention on the writer
     path -- critical for real-time trading threads.

  5. Lock-free does NOT mean wait-free. Lock-free guarantees system-wide
     progress (at least one thread makes progress), but individual threads
     can still starve under extreme contention. Wait-free guarantees every
     thread completes in bounded steps -- much harder to achieve.

  6. Memory ordering matters. On x86 (TSO), most ordering is free. On ARM
     (weakly ordered), missing barriers cause silent data corruption. Always
     specify your intent: acquire for loads, release for stores. When in
     doubt, use sequential consistency (seq_cst) and optimize later.

  7. In interviews, connect every lock-free pattern to a concrete HFT use
     case. SPSC = pipeline stages. Memory pool = order objects. SeqLock =
     shared fair value. CAS = lock-free order book updates. This shows
     you understand not just the theory, but why it matters in practice.
""")
    print(CPP_REFERENCE)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Paul McKenney, "Is Parallel Programming Hard, And, If So, What Can You
#   Do About It?" (perfbook) — memory ordering, RCU, and lock-free patterns.
#   https://www.kernel.org/pub/linux/kernel/people/paulmck/perfbook/perfbook.html
# - Erik Rigtorp, "Optimizing a Ring Buffer for Throughput" (2020) — a
#   real SPSC queue tuned for false-sharing and cache-line padding.
#   https://rigtorp.se/ringbuffer/
# - Thompson, Farley, Barker et al., "LMAX Disruptor" (2011) — the ring-
#   buffer messaging design at the core of a production exchange (PDF).
#   https://lmax-exchange.github.io/disruptor/files/Disruptor-1.0.pdf
# - Dmitry Vyukov, "Bounded MPMC Queue" (1024cores) — the canonical
#   sequence-numbered lock-free ring buffer, fully annotated.
#   https://sites.google.com/site/1024cores/home/lock-free-algorithms/queues/bounded-mpmc-queue
# =============================================================================
