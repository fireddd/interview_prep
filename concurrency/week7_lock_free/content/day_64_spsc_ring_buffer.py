"""
Day 64: SPSC/MPMC Ring Buffers and the Disruptor Pattern
=========================================================

Ring buffers are the backbone of low-latency inter-thread communication
in HFT systems.  The LMAX Disruptor achieves 3 orders of magnitude
lower latency than traditional blocking queues.

=============================================================================
1. RING BUFFER BASICS
=============================================================================

    A ring buffer is a fixed-size array used as a circular queue:

        Slots:  [0] [1] [2] [3] [4] [5] [6] [7]    (capacity = 8)
                          ^               ^
                         head            tail
                       (consumer)      (producer)

    - head: next slot to read from (consumer advances this)
    - tail: next slot to write to (producer advances this)
    - Wrap around: index = position % capacity
    - Full:  (tail + 1) % capacity == head
    - Empty: tail == head

    WHY ring buffers for low-latency:
      1. NO ALLOCATION: fixed-size, pre-allocated at startup.
      2. CACHE-FRIENDLY: sequential memory access, fits in cache.
      3. NO LOCK NEEDED (for SPSC): one writer, one reader.
      4. BOUNDED: natural back-pressure when full.

=============================================================================
2. SPSC (Single Producer Single Consumer)
=============================================================================

    The simplest and fastest lock-free queue.  No CAS needed!

    WHY no CAS:
      - Only the producer writes to `tail`.
      - Only the consumer writes to `head`.
      - Each variable has exactly ONE writer → no contention.
      - Just need acquire-release ordering:
          Producer: write data, then RELEASE-store tail.
          Consumer: ACQUIRE-load tail, then read data.

    Performance: ~10-20 ns per enqueue/dequeue on modern hardware.
    Compare with queue.Queue: ~1-5 μs (100-500x slower).

=============================================================================
3. MPSC and MPMC PATTERNS
=============================================================================

    MPSC (Multiple Producer, Single Consumer):
      - Multiple producers → tail needs CAS (atomic increment).
      - Single consumer → head still just a simple read.
      - Used for: logging (many threads → one writer).

    MPMC (Multiple Producer, Multiple Consumer):
      - Both head and tail need CAS.
      - More complex, more contention.
      - Used for: thread pool work queues.

    PERFORMANCE HIERARCHY:
      SPSC  >>  MPSC  >>  MPMC  >>  Lock-based queue
      ~15 ns   ~30 ns   ~60 ns     ~2000 ns

=============================================================================
4. WAIT STRATEGIES FOR RING BUFFERS
=============================================================================

    When the consumer has caught up to the producer (buffer empty) or the
    producer has filled the buffer (full), what should the waiting thread do?

    Strategy        Latency     CPU cost    When to use
    ──────────────  ──────────  ──────────  ──────────────────────────
    BusySpin        ~10 ns      100% core   Ultra-low latency (HFT).
                                            Dedicate a core to this thread.
    Yield           ~1 μs       Moderate    Low-latency but share cores.
                                            Thread yields its time slice.
    Sleep(N)        ~1-10 ms    Near zero   Throughput-oriented. Thread
                                            sleeps N ms then re-checks.
    Block (CV)      ~2-50 μs    Near zero   General purpose. Thread blocks
                                            on a condition variable, woken
                                            by the other side.

    BusySpin:
      while producer_seq == consumer_seq:
          pass  # spin, burning CPU cycles
      Latency: sub-microsecond.  Cost: 100% of a core doing nothing useful.
      Used by: LMAX Disruptor (default for matching engines), HFT firms
      that pin one thread per core and never share.

    Yield:
      while producer_seq == consumer_seq:
          os.sched_yield()  # give up time slice, re-scheduled quickly
      Latency: ~1 μs.  Saves some CPU vs spin but still wastes cycles
      if the producer is slow.

    Sleep:
      while producer_seq == consumer_seq:
          time.sleep(0.001)  # sleep 1 ms
      Latency: 1-10 ms (OS timer resolution).  Very CPU-friendly but
      too slow for latency-sensitive paths.

    Block (condition variable):
      with cv:
          while producer_seq == consumer_seq:
              cv.wait()  # block until notified
      Latency: 2-50 μs (context switch + wake-up).  Best for general
      use: no CPU waste, reasonable latency.  Python's queue.Queue uses this.

    Hybrid strategies (used in practice):
      - Spin for N iterations, then yield for M, then block.
      - LMAX Disruptor default: spin 100 iterations → yield → sleep(1ns).
      - Adaptive: track producer speed and switch strategy dynamically.

    INTERVIEW: "What wait strategy would you use for a matching engine?"
    → BusySpin on a dedicated core.  For a logging queue, Block.
    For a market data handler, spin-then-yield hybrid.
    The choice is a latency-vs-CPU tradeoff that depends on whether
    you can afford to dedicate a core to spinning.

=============================================================================
5. THE LMAX DISRUPTOR PATTERN
=============================================================================

    Created by LMAX Exchange (London forex trading platform).
    Processes 6 million orders per second on a single thread.

    Key ideas:
      a) RING BUFFER with power-of-2 size (index = seq & (size-1)).
      b) SEQUENCE NUMBERS instead of head/tail pointers.
         Each producer/consumer has its own sequence counter.
      c) NO LOCKS.  Producers claim slots with CAS on their sequence.
         Consumers wait until the producer's sequence advances.
      d) CACHE LINE PADDING between sequence counters to prevent
         false sharing.
      e) BATCHING: consumers can process multiple entries per wake-up.

    Architecture:
                    ┌─────────────────────────────┐
                    │       Ring Buffer            │
                    │  [0][1][2][3][4][5][6][7]    │
                    │   ↑                   ↑      │
                    │  consumer_seq     producer_seq│
                    │  (padded)         (padded)    │
                    └─────────────────────────────┘

    Why it's fast:
      - Mechanical sympathy: works WITH the hardware, not against it.
      - No contention on reads (consumer only reads producer_seq).
      - Pre-allocated slots → zero GC pressure.
      - Sequential access → hardware prefetcher helps.

    -------------------------------------------------------------------------
    5a. DISRUPTOR vs TRADITIONAL QUEUE (DEEP DIVE)
    -------------------------------------------------------------------------

    Traditional BlockingQueue (e.g., Java ArrayBlockingQueue):
      put():  lock.lock() → if full, condition.await() → array[tail++] = item
              → condition.signal() → lock.unlock()
      take(): lock.lock() → if empty, condition.await() → item = array[head++]
              → condition.signal() → lock.unlock()

      Cost per operation:
        - Lock acquisition:  ~25 ns (uncontended), ~200+ ns (contended)
        - CAS inside lock:   ~15-30 ns
        - Condition signal:  ~2-50 μs if threads are waiting
        - Possible resize:   dynamic arrays may realloc → unbounded latency spike
        - GC pressure:       objects created per enqueue → GC pauses

    Disruptor:
      publish(): next_seq = claim_seq.getAndIncrement()  // single CAS
                 ring[next_seq & mask] = event             // direct array write
                 cursor.set(next_seq)                      // volatile write

      consume(): wait until cursor >= my_next_seq         // spin/yield/block
                 event = ring[my_next_seq & mask]           // direct array read
                 consumer_seq.set(my_next_seq)              // volatile write

      Cost per operation:
        - Single producer: NO CAS at all (just increment a local counter)
        - Multi producer:  ONE CAS for sequence claim
        - No lock, no condition variable, no GC pressure
        - Batch drain: amortize wait-check over N items

      Result: ~15 ns/op (Disruptor) vs ~2,000-20,000 ns/op (BlockingQueue)
              = 100-1000x improvement (3 orders of magnitude)

    -------------------------------------------------------------------------
    5b. SEQUENCE BARRIERS AND CURSOR MECHANISM
    -------------------------------------------------------------------------

    The Disruptor uses sequence numbers as its core coordination primitive:

      PRODUCER CURSOR (also called "cursor"):
        - Highest COMMITTED sequence number.
        - After writing data to the slot, producer advances cursor.
        - Consumers read this to know how far they can safely read.
        - For single producer: simple volatile write (no CAS).
        - For multi producer: CAS to claim, then fence to commit.

      CONSUMER SEQUENCE:
        - Each consumer (EventProcessor) has its OWN sequence counter.
        - Tracks the highest sequence that consumer has processed.
        - Updated by the consumer after processing the event.
        - Other consumers/producers read it to know progress.

      SEQUENCE BARRIER:
        - Sits between producer cursor and consumer.
        - Consumer calls barrier.waitFor(nextSequence):
            1. Check cursor >= nextSequence (is data published?)
            2. If not, apply WaitStrategy (spin/yield/block)
            3. Check dependent consumers if in a pipeline
            4. Return highest available sequence (enables batching!)
        - The barrier encapsulates the wait strategy.

      GATING SEQUENCES:
        - Producer checks ALL consumer sequences before overwriting a slot.
        - Formula: producer can publish up to
            min(all_consumer_sequences) + buffer_size
        - This prevents overwriting data consumers haven't read yet.
        - Back-pressure: if slowest consumer is too far behind, producer waits.

        Example with buffer_size = 8:
          Producer wants to publish seq 15 → slot 15 & 7 = slot 7
          Consumer A at seq 10, Consumer B at seq 8
          min(10, 8) = 8 → producer can go up to 8 + 8 = 16 → 15 < 16 → OK
          If consumer B was at seq 6 → 6 + 8 = 14 → 15 > 14 → WAIT

    -------------------------------------------------------------------------
    5c. MULTI-CONSUMER COORDINATION
    -------------------------------------------------------------------------

    Each EventProcessor has its own sequence counter and runs in its own
    thread.  Consumers can be arranged in arbitrary dependency graphs:

      PARALLEL CONSUMERS (broadcast):
        Producer → Consumer A (independently)
                 → Consumer B (independently)
        Both see every event, process at their own pace.
        Gating: producer waits for BOTH to pass before reusing slot.

      SEQUENTIAL PIPELINE:
        Producer → Consumer A → Consumer B → Consumer C
        A must finish before B starts on same sequence.
        B's barrier depends on A's sequence, not just the cursor.

      DIAMOND DEPENDENCY:
        Producer → A → B
                 → A → C
                      B + C → D
        D waits for BOTH B and C to finish the same sequence.
        A processes first, then B and C run in parallel, then D.

        Concrete example (order processing):
          Producer: incoming orders
          A: journal to disk (must happen first)
          B: update risk model (depends on A)
          C: notify market data (depends on A)
          D: send execution confirmation (depends on B AND C)

      WORKER POOL (competing consumers):
        Each event goes to exactly ONE consumer (load balancing).
        Uses a WorkProcessor with shared sequence + CAS to claim.
        Different from broadcast: events are distributed, not replicated.

    -------------------------------------------------------------------------
    5d. WAIT STRATEGIES IN DETAIL
    -------------------------------------------------------------------------

    The WaitStrategy is pluggable at the SequenceBarrier level:

    BusySpinWaitStrategy:
      while (cursor < sequence) {
          Thread.onSpinWait();  // Java 9+ → PAUSE instruction on x86
      }
      - Latency: <100 ns (sub-microsecond)
      - CPU: 100% of one core, burns power
      - Use: matching engines, market data processing
      - Requirement: pin thread to dedicated core, isolcpus
      - PAUSE instruction: ~140 cycles cooldown, saves power,
        avoids memory order violation pipeline flush on Skylake+

    YieldingWaitStrategy:
      int counter = 100;
      while (cursor < sequence) {
          if (--counter == 0) {
              Thread.yield();  // give up time slice
              counter = 100;
          }
      }
      - Latency: ~1-10 μs (depends on scheduler)
      - CPU: moderate (spinning 99% of time, yields 1%)
      - Use: low-latency where you can't dedicate a full core
      - Risk: OS may not reschedule quickly

    SleepingWaitStrategy:
      int counter = 200;
      while (cursor < sequence) {
          if (counter > 100)      counter--;               // phase 1: spin
          else if (counter > 0) { counter--; Thread.yield(); }  // phase 2: yield
          else LockSupport.parkNanos(1L);                  // phase 3: sleep 1ns
      }
      - Latency: ~100 μs worst case (timer resolution)
      - CPU: near zero in steady state
      - Use: logging, async I/O, non-latency-critical paths
      - Advantage: no lock, no condition variable overhead

    BlockingWaitStrategy:
      lock.lock();
      try {
          while (cursor < sequence)
              condition.await();  // OS blocks the thread
      } finally { lock.unlock(); }
      // Producer calls condition.signalAll() after publish
      - Latency: 2-50 μs (context switch overhead)
      - CPU: zero while waiting
      - Use: general purpose, CPU-limited environments
      - Trade-off: highest latency but most CPU-friendly

    PhasedBackoffWaitStrategy:
      Combines phases: spin N → yield M → fallback to blocking
      - Configurable spin/yield counts and fallback strategy
      - Latency: adapts from ~100 ns (busy) to ~50 μs (idle)
      - Use: variable-load systems (fast when busy, efficient when idle)
      - Example config: spin 10_000 → yield 10_000 → block

    CHOOSING A STRATEGY:
      ┌──────────────────┬───────────┬──────────┬───────────────────┐
      │ Strategy         │ Latency   │ CPU      │ Best For          │
      ├──────────────────┼───────────┼──────────┼───────────────────┤
      │ BusySpin         │ <100 ns   │ 100%     │ HFT hot path      │
      │ Yielding         │ ~1-10 μs  │ moderate │ low-lat, shared   │
      │ Sleeping         │ ~100 μs   │ near 0   │ async/logging     │
      │ Blocking         │ ~2-50 μs  │ zero     │ general purpose   │
      │ PhasedBackoff    │ adaptive  │ adaptive │ variable load     │
      └──────────────────┴───────────┴──────────┴───────────────────┘

    -------------------------------------------------------------------------
    5e. MECHANICAL SYMPATHY (CONCRETE NUMBERS)
    -------------------------------------------------------------------------

    Martin Thompson (LMAX co-founder) coined "mechanical sympathy" for
    software: understand the hardware to write fast code.

    SEQUENTIAL ACCESS vs POINTER CHASING:
      - Ring buffer: array[i], array[i+1], array[i+2]...
        → sequential read = ~4 ns per slot (L1 cache hit, prefetcher active)
      - Linked list: node->data, node->next->data, node->next->next->data...
        → pointer chase = ~60 ns per slot (L3 cache miss, prefetcher useless)
      - 15x difference from data structure choice alone

    CACHE LINE PADDING (preventing false sharing):
      A CPU cache line = 64 bytes on x86 (128 bytes on Apple M-series).
      If producer_seq and consumer_seq share a cache line, writing one
      invalidates the other in remote caches → ping-pong between cores.

      Without padding:                    With padding:
        struct {                            struct {
          long producer_seq;  // byte 0       long producer_seq;  // cache line 0
          long consumer_seq;  // byte 8       long pad[7];        // fill to 64B
        };                                    long consumer_seq;  // cache line 1
                                              long pad[7];
        Both on SAME cache line!            };
        Writing one invalidates other       Separate cache lines!
        → ~60 ns penalty per access         → no false sharing

      Java @Contended annotation or manual padding with dummy longs.
      C++: alignas(64) or manual char padding[64].

    NO CAS ON HOT PATH (single producer):
      Multi-threaded CAS (compare-and-swap) cost:
        - Uncontended CAS: ~15 ns (still a full memory barrier)
        - Contended CAS:   ~60-200 ns (retry loops, cache invalidation)
      Single producer Disruptor:
        - Just a volatile/release store: ~4 ns
        - No retry loop, no cache line bouncing
        - This is why SPSC Disruptor is fastest: zero contention

    BATCHING (process N items per wake):
      Instead of: check → process 1 → check → process 1 → ...
      Disruptor:  check → process N → check → process N → ...
      - availableSeq = barrier.waitFor(nextSeq) → returns HIGHEST available
      - Consumer loops from nextSeq to availableSeq without re-checking
      - Amortizes barrier overhead: 1 check per N items
      - Under load, batch size grows naturally (more items arrive while
        processing) → throughput scales with load
      - Example: 1M msg/sec, batch=64 → only 15,625 barrier checks/sec

=============================================================================
6. BOUNDED vs UNBOUNDED QUEUES
=============================================================================

    BOUNDED (ring buffer):
      + Predictable memory usage.
      + No allocation after init.
      + Natural back-pressure (producer blocks/spins when full).
      + Better cache behavior (same memory reused).
      - Producer may have to wait.

    UNBOUNDED (linked list):
      + Producer never blocks.
      - Memory grows without bound under overload.
      - Allocation per enqueue (malloc in hot path).
      - Pointer chasing → cache misses.
      - No back-pressure → can OOM.

    HFT choice: ALWAYS bounded.  Back-pressure is a feature, not a bug.
"""

import threading
import time
import queue
import collections

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates SPSC/MPMC ring buffers using GIL-protected operations.
# In production C/C++, you would use std::atomic with memory_order_acquire/
# memory_order_release for the head and tail pointers instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# SPSC Ring Buffer implementation
# ---------------------------------------------------------------------------

class SPSCRingBuffer:
    """Lock-free single-producer single-consumer ring buffer.

    In Python, we simulate the lock-free property. In C/C++, this would
    use atomic loads/stores with acquire-release ordering and no locks.
    """

    def __init__(self, capacity):
        assert capacity > 0 and (capacity & (capacity - 1)) == 0, \
            "Capacity must be a power of 2"
        self._capacity = capacity
        self._mask = capacity - 1
        self._buffer = [None] * capacity
        self._head = 0  # consumer reads from here
        self._tail = 0  # producer writes here

    def put(self, item):
        """Enqueue. Returns False if full."""
        next_tail = (self._tail + 1) & self._mask
        if next_tail == self._head:
            return False  # full
        self._buffer[self._tail] = item
        self._tail = next_tail  # release-store in C++
        return True

    def get(self):
        """Dequeue. Returns None if empty."""
        if self._head == self._tail:  # acquire-load in C++
            return None  # empty
        item = self._buffer[self._head]
        self._buffer[self._head] = None  # help GC
        self._head = (self._head + 1) & self._mask
        return item

    def __len__(self):
        return (self._tail - self._head) & self._mask

    @property
    def capacity(self):
        return self._capacity

    @property
    def is_empty(self):
        return self._head == self._tail

    @property
    def is_full(self):
        return ((self._tail + 1) & self._mask) == self._head


# ---------------------------------------------------------------------------
# Disruptor-style ring buffer
# ---------------------------------------------------------------------------

class DisruptorRingBuffer:
    """Simplified Disruptor pattern with sequence numbers."""

    def __init__(self, capacity):
        assert capacity > 0 and (capacity & (capacity - 1)) == 0
        self._capacity = capacity
        self._mask = capacity - 1
        self._buffer = [None] * capacity
        self._producer_seq = -1  # last published sequence
        self._consumer_seq = -1  # last consumed sequence
        # In real Disruptor: pad these to separate cache lines

    def publish(self, item):
        """Producer: claim next slot and publish."""
        next_seq = self._producer_seq + 1
        # Wait until consumer has freed the slot
        while next_seq - self._consumer_seq > self._capacity:
            pass  # spin-wait (backpressure)
        self._buffer[next_seq & self._mask] = item
        self._producer_seq = next_seq  # release-store

    def consume(self):
        """Consumer: wait for next item and consume."""
        next_seq = self._consumer_seq + 1
        while self._producer_seq < next_seq:
            pass  # spin-wait
        item = self._buffer[next_seq & self._mask]
        self._consumer_seq = next_seq
        return item

    def consume_batch(self, max_batch=16):
        """Consumer: consume up to max_batch items at once."""
        available = self._producer_seq - self._consumer_seq
        if available <= 0:
            return []
        batch_size = min(available, max_batch)
        items = []
        for _ in range(batch_size):
            self._consumer_seq += 1
            items.append(self._buffer[self._consumer_seq & self._mask])
        return items


# ---------------------------------------------------------------------------
# Demo 1: SPSC ring buffer basics
# ---------------------------------------------------------------------------

def demo_spsc_basics():
    """Show basic SPSC ring buffer operations."""

    print("=" * 65)
    print("DEMO 1: SPSC Ring Buffer -- Basic Operations")
    print("=" * 65)

    rb = SPSCRingBuffer(8)

    # Enqueue items
    for i in range(7):  # capacity-1 = 7 usable slots
        ok = rb.put(f"item_{i}")
        print(f"  put(item_{i}): {'OK' if ok else 'FULL'}  len={len(rb)}")

    # Try to overfill
    ok = rb.put("overflow")
    print(f"  put(overflow): {'OK' if ok else 'FULL (backpressure!)'}  len={len(rb)}")

    print()

    # Dequeue items
    for _ in range(4):
        item = rb.get()
        print(f"  get(): {item}  len={len(rb)}")

    # More items wrap around
    for i in range(4):
        ok = rb.put(f"wrap_{i}")
        print(f"  put(wrap_{i}): {'OK' if ok else 'FULL'}  len={len(rb)}")

    print(f"""
  Key properties:
  - Fixed capacity (8), usable slots = 7 (one slot reserved for full detection)
  - Wraps around using modular arithmetic: index = pos & (capacity - 1)
  - Power-of-2 capacity lets us use bitmask instead of modulo (faster)
  - No memory allocation during put/get
""")


# ---------------------------------------------------------------------------
# Demo 2: SPSC vs queue.Queue benchmark
# ---------------------------------------------------------------------------

def demo_spsc_vs_queue():
    """Benchmark SPSC ring buffer against stdlib queue.Queue."""

    print("=" * 65)
    print("DEMO 2: SPSC Ring Buffer vs queue.Queue -- Benchmark")
    print("=" * 65)

    iterations = 200_000

    # --- SPSC Ring Buffer ---
    rb = SPSCRingBuffer(1024)
    done_rb = threading.Event()

    def spsc_producer():
        for i in range(iterations):
            while not rb.put(i):
                pass  # spin until space available
        done_rb.set()

    def spsc_consumer():
        count = 0
        while count < iterations:
            item = rb.get()
            if item is not None:
                count += 1

    t0 = time.perf_counter()
    tp = threading.Thread(target=spsc_producer)
    tc = threading.Thread(target=spsc_consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    spsc_time = time.perf_counter() - t0

    # --- queue.Queue ---
    q = queue.Queue(maxsize=1024)

    def queue_producer():
        for i in range(iterations):
            q.put(i)

    def queue_consumer():
        for _ in range(iterations):
            q.get()

    t0 = time.perf_counter()
    tp = threading.Thread(target=queue_producer)
    tc = threading.Thread(target=queue_consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    queue_time = time.perf_counter() - t0

    # --- collections.deque (thread-safe for append/popleft) ---
    d = collections.deque(maxlen=1024)
    deque_lock = threading.Lock()

    def deque_producer():
        for i in range(iterations):
            while True:
                with deque_lock:
                    if len(d) < 1024:
                        d.append(i)
                        break

    def deque_consumer():
        count = 0
        while count < iterations:
            with deque_lock:
                if d:
                    d.popleft()
                    count += 1

    t0 = time.perf_counter()
    tp = threading.Thread(target=deque_producer)
    tc = threading.Thread(target=deque_consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    deque_time = time.perf_counter() - t0

    spsc_ns = (spsc_time / iterations) * 1e9
    queue_ns = (queue_time / iterations) * 1e9
    deque_ns = (deque_time / iterations) * 1e9

    print(f"  Messages: {iterations:,}")
    print(f"  SPSC Ring Buffer: {spsc_time:.3f}s  ({spsc_ns:.0f} ns/msg)")
    print(f"  queue.Queue:      {queue_time:.3f}s  ({queue_ns:.0f} ns/msg)")
    print(f"  deque + Lock:     {deque_time:.3f}s  ({deque_ns:.0f} ns/msg)")

    if spsc_ns > 0:
        print(f"  queue.Queue is {queue_ns/spsc_ns:.1f}x slower than SPSC")

    print(f"""
  In C/C++ with real atomics, SPSC ring buffers achieve ~10-20 ns/msg
  vs ~2000 ns/msg for mutex-based queues (100x difference).

  Python's GIL limits the benefit here, but the CONCEPTS are what
  interviews test:
  - Why is SPSC lock-free? (one writer per pointer)
  - Why power-of-2 capacity? (bitmask instead of modulo)
  - Why bounded? (no allocation, back-pressure, cache-friendly)
""")


# ---------------------------------------------------------------------------
# Demo 3: Disruptor pattern
# ---------------------------------------------------------------------------

def demo_disruptor():
    """Demonstrate the Disruptor pattern with sequence numbers."""

    print("=" * 65)
    print("DEMO 3: LMAX Disruptor Pattern")
    print("=" * 65)

    ring = DisruptorRingBuffer(256)
    message_count = 50_000
    consumed = []

    def producer():
        for i in range(message_count):
            ring.publish(i)

    def consumer():
        count = 0
        while count < message_count:
            batch = ring.consume_batch(max_batch=32)
            if batch:
                consumed.extend(batch)
                count += len(batch)

    t0 = time.perf_counter()
    tp = threading.Thread(target=producer)
    tc = threading.Thread(target=consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    elapsed = time.perf_counter() - t0

    # Verify ordering
    correct = all(consumed[i] == i for i in range(len(consumed)))
    ns_per_msg = (elapsed / message_count) * 1e9

    print(f"  Messages: {message_count:,}")
    print(f"  Time: {elapsed:.3f}s  ({ns_per_msg:.0f} ns/msg)")
    print(f"  All consumed: {len(consumed):,}")
    print(f"  Order preserved: {correct}")

    print(f"""
  DISRUPTOR KEY IDEAS:
    1. Sequence numbers replace head/tail pointers.
       seq & (capacity-1) gives the slot index.
    2. BATCHING: consumer reads multiple items per wake-up.
       Amortizes the cost of checking producer_seq.
    3. No CAS needed for SPSC variant (only atomic load/store).
    4. Producer and consumer sequences are cache-line padded
       to prevent false sharing.
    5. Ring buffer is pre-allocated → zero GC pressure.

  REAL-WORLD: LMAX Disruptor processes 6M orders/sec on one thread.
  The key insight: avoid locks, avoid allocation, work WITH the
  hardware cache architecture.
""")


# ---------------------------------------------------------------------------
# Demo 4: MPMC pattern sketch
# ---------------------------------------------------------------------------

def demo_mpmc_sketch():
    """Show the MPMC pattern with multiple producers and consumers."""

    print("=" * 65)
    print("DEMO 4: MPMC Queue -- Multiple Producers, Multiple Consumers")
    print("=" * 65)

    # Use queue.Queue as the MPMC baseline (it IS thread-safe MPMC)
    q = queue.Queue(maxsize=256)
    num_producers = 4
    num_consumers = 2
    items_per_producer = 10_000
    total_items = num_producers * items_per_producer
    consumed_count = [0]
    count_lock = threading.Lock()

    def producer(pid):
        for i in range(items_per_producer):
            q.put((pid, i))

    def consumer(cid):
        while True:
            try:
                item = q.get(timeout=0.5)
                with count_lock:
                    consumed_count[0] += 1
            except queue.Empty:
                break

    t0 = time.perf_counter()
    producers = [threading.Thread(target=producer, args=(i,))
                 for i in range(num_producers)]
    consumers = [threading.Thread(target=consumer, args=(i,))
                 for i in range(num_consumers)]

    for t in producers + consumers:
        t.start()
    for t in producers:
        t.join()
    # Signal consumers by adding sentinels
    for _ in range(num_consumers):
        q.put(None)
    for t in consumers:
        t.join()
    elapsed = time.perf_counter() - t0

    print(f"  Producers: {num_producers}, Consumers: {num_consumers}")
    print(f"  Items per producer: {items_per_producer:,}")
    print(f"  Total consumed: {consumed_count[0]:,}")
    print(f"  Time: {elapsed:.3f}s")

    print(f"""
  MPMC requires CAS on both head AND tail because multiple
  threads compete to advance each pointer.

  PERFORMANCE COMPARISON (C/C++, ~numbers):
    SPSC ring buffer:   ~15 ns/msg
    MPSC ring buffer:   ~30 ns/msg  (CAS on tail only)
    MPMC ring buffer:   ~60 ns/msg  (CAS on both)
    Mutex + condition:  ~2000 ns/msg

  INTERVIEW: "When would you use MPMC vs SPSC?"
    - SPSC: one producer, one consumer (network → processor).
    - MPSC: many sources, one sink (logging, metrics aggregation).
    - MPMC: thread pool work queue (any thread can produce or consume).
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstddef>
#include <array>

// SPSC ring buffer -- no locks, no CAS.
// Only acquire-release ordering on head/tail.
// Replaces the Python SPSCRingBuffer class.

template<typename T, size_t Capacity>
class SPSCRingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0, "power of 2");

    alignas(64) std::atomic<uint64_t> head_{0};  // consumer reads, cache line 0
    alignas(64) std::atomic<uint64_t> tail_{0};  // producer writes, cache line 1
    std::array<T, Capacity> buf_;                 // pre-allocated slots

    static constexpr uint64_t Mask = Capacity - 1;

public:
    bool push(const T& item) {
        uint64_t t = tail_.load(std::memory_order_relaxed);   // only producer writes
        uint64_t h = head_.load(std::memory_order_acquire);   // see consumer progress
        if (t - h >= Capacity) return false;                  // full
        buf_[t & Mask] = item;                                // write data
        tail_.store(t + 1, std::memory_order_release);        // publish to consumer
        return true;
    }

    bool pop(T& item) {
        uint64_t h = head_.load(std::memory_order_relaxed);   // only consumer writes
        uint64_t t = tail_.load(std::memory_order_acquire);   // see producer progress
        if (h >= t) return false;                             // empty
        item = buf_[h & Mask];                                // read data
        head_.store(h + 1, std::memory_order_release);        // publish to producer
        return true;
    }
    // alignas(64): separate cache lines prevent false sharing.
    // No CAS needed because each atomic has exactly ONE writer.
};
"""

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 64: SPSC/MPMC RING BUFFERS AND THE DISRUPTOR PATTERN")
    print("*" * 65)
    print()

    demo_spsc_basics()
    demo_spsc_vs_queue()
    demo_disruptor()
    demo_mpmc_sketch()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. RING BUFFER = fixed-size circular array, NO ALLOCATION.
       Power-of-2 capacity → bitmask for index.  Bounded = backpressure.

    2. SPSC NEEDS NO LOCKS OR CAS
       One writer per pointer.  Just acquire-release ordering.
       ~15 ns/msg in C++ vs ~2000 ns for mutex queues (100x).

    3. MPMC NEEDS CAS ON BOTH HEAD AND TAIL
       Multiple writers compete.  CAS retry loops add ~30-60 ns.

    4. WAIT STRATEGIES: BusySpin (~10 ns, 100% CPU), Yield (~1 μs),
       Sleep (~1-10 ms), Block/CV (~2-50 μs).  HFT = BusySpin on
       dedicated core.  General = Block.  Hybrid = spin-then-yield.

    5. THE LMAX DISRUPTOR: sequence numbers + batching + padding.
       6M orders/sec on one thread.  Key: mechanical sympathy.

    6. BOUNDED > UNBOUNDED FOR LOW-LATENCY
       No allocation, natural back-pressure, predictable cache.

    7. INTERVIEW HIERARCHY: SPSC >> MPSC >> MPMC >> Lock-based.
       Know when to use each and WHY it's faster.
    """)
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - LMAX, "The Disruptor" technical paper — the sequence-number ring buffer,
#   cache-line padding, and wait strategies behind millions of ops/sec —
#   https://lmax-exchange.github.io/disruptor/disruptor.html
# - Dmitry Vyukov, 1024cores "Bounded MPMC queue" — a fast bounded ring-
#   buffer queue using per-slot sequence numbers and CAS on head/tail —
#   https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue
# =============================================================================
