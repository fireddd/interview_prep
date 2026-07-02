"""
Exercise -- Day 64: SPSC Ring Buffers and Disruptor
=====================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_62.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why does a single-producer single-consumer (SPSC) ring buffer NOT
    need CAS (compare-and-swap) or locks?
    A) Because Python's GIL makes all operations atomic
    B) Because the producer only writes the write-index and the consumer
       only writes the read-index -- no variable is written by both sides
    C) Because ring buffers use shared memory which is inherently safe
    D) Because the data is copied on every enqueue

Q2: In a ring buffer of capacity N, if head == tail, the buffer is empty.
    What is the standard "full" condition?
    A) head == tail
    B) (tail + 1) % N == head
    C) tail - head == N
    D) head - tail == 1

Q3: Why is ring buffer capacity typically a power of 2?
    A) It wastes less memory due to alignment
    B) Modulo by a power of 2 can be replaced with a bitmask (index & (N-1)),
       which is faster than the % operator
    C) Powers of 2 match CPU cache line sizes exactly
    D) The OS requires power-of-2 sizes for mmap

Q4: What is the main disadvantage of a bounded (fixed-size) queue compared
    to an unbounded one?
    A) It is slower in all cases
    B) The producer must block or drop data when the buffer is full
    C) It cannot be used with multiple consumers
    D) It requires more memory

Q5: What is the key innovation of the LMAX Disruptor over a traditional
    ring buffer?
    A) It uses a linked list instead of an array
    B) It pre-allocates all entries and uses sequence barriers for
       coordination, eliminating allocation and enabling batching
    C) It uses a lock-free hash map for indexing
    D) It compresses data before storing in the ring

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  In SPSC, producer owns tail (write index), consumer owns head
        (read index).  Each side only writes its own index and reads the
        other's.  With proper memory ordering, no CAS is needed.
Q2 = B  One slot is always kept empty to distinguish full from empty.
        So usable capacity is N-1.  (Alternative: use a separate count.)
Q3 = B  index & (capacity - 1) is a single bitwise AND, whereas
        index % capacity requires an expensive division.
Q4 = B  Bounded queues apply backpressure: the producer must handle the
        full case (block, spin, drop, or grow).  Unbounded queues risk OOM.
Q5 = B  The Disruptor pre-allocates a ring of event objects and reuses
        them via sequence numbers, avoiding GC pressure and enabling
        mechanical sympathy (cache-line-friendly sequential access).
"""

import threading
import time
import queue
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement SPSC ring buffer from scratch
# =============================================================================
def exercise_1_spsc_ring_buffer():
    """
    TODO:
    Implement an SPSCRingBuffer class with:
    - __init__(self, capacity): capacity must be power of 2.
      Store items in a list.  Track head (read index) and tail (write index).
    - put(self, item) -> bool: return False if full, otherwise store item
      at tail and advance tail.  Use (tail + 1) & (capacity - 1) for wrap.
    - get(self) -> item or None: return None if empty, otherwise return
      item at head and advance head.
    - __len__(self): return number of items currently in the buffer.

    Test: put 10 items, get 5, put 5 more, get all remaining.
    Verify FIFO order is maintained.

    Return: dict {"capacity": int, "fifo_correct": bool, "items": list}
    """
    pass


# =============================================================================
# EXERCISE 2: Benchmark SPSC ring buffer vs queue.Queue
# =============================================================================
def exercise_2_benchmark_spsc_vs_queue():
    """
    TODO:
    - Create an SPSC ring buffer (capacity 1024 or larger).
    - Create a queue.Queue(maxsize=1024).
    - Benchmark: one producer thread and one consumer thread.
      Producer pushes N=500_000 items, consumer pops them.
    - Time both implementations.
    - Report throughput (items/sec) for each.

    Return: dict {"spsc_ms": float, "queue_ms": float,
                  "spsc_throughput": int, "queue_throughput": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Add batch consumption to a ring buffer
# =============================================================================
def exercise_3_batch_consumption():
    """
    TODO:
    Extend an SPSC ring buffer with a get_batch(max_items) method:
    - Returns a list of up to max_items items in one call.
    - This is more efficient than calling get() in a loop because it
      reduces per-item overhead (fewer index updates, better locality).

    Benchmark:
    - Fill a ring buffer with 100_000 items.
    - Time: draining with get() one at a time.
    - Refill, then time: draining with get_batch(64) or get_batch(256).
    - Compare throughput.

    Return: dict {"single_ms": float, "batch_64_ms": float,
                  "batch_256_ms": float, "speedup_64": float,
                  "speedup_256": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python SPSC: ~1-5us per enqueue/dequeue
# C++ std::atomic SPSC: ~10-30ns per operation
# LMAX Disruptor (Java): ~100ns per operation
# ─────────────────────────────────────────────────────────────────

class SPSCRingBuffer:
    """Lock-free SPSC ring buffer (single-threaded safety via index ownership)."""

    def __init__(self, capacity):
        # Round up to power of 2
        assert capacity > 0
        cap = 1
        while cap < capacity:
            cap <<= 1
        self._capacity = cap
        self._mask = cap - 1
        self._buffer = [None] * cap
        self._head = 0  # read index (consumer owns)
        self._tail = 0  # write index (producer owns)

    @property
    def capacity(self):
        return self._capacity

    def __len__(self):
        return (self._tail - self._head) & self._mask

    def full(self):
        return ((self._tail + 1) & self._mask) == self._head

    def empty(self):
        return self._head == self._tail

    def put(self, item):
        """Put an item. Returns False if full."""
        next_tail = (self._tail + 1) & self._mask
        if next_tail == self._head:
            return False  # full
        self._buffer[self._tail] = item
        self._tail = next_tail
        return True

    def get(self):
        """Get an item. Returns None if empty."""
        if self._head == self._tail:
            return None  # empty
        item = self._buffer[self._head]
        self._buffer[self._head] = None  # help GC
        self._head = (self._head + 1) & self._mask
        return item

    def get_batch(self, max_items):
        """Get up to max_items in one call. Returns a list."""
        result = []
        count = 0
        while count < max_items and self._head != self._tail:
            result.append(self._buffer[self._head])
            self._buffer[self._head] = None
            self._head = (self._head + 1) & self._mask
            count += 1
        return result


def solution_1_spsc_ring_buffer():
    rb = SPSCRingBuffer(16)  # capacity = 16 (power of 2)

    # Put 10 items
    for i in range(10):
        assert rb.put(f"item-{i}"), f"Failed to put item-{i}"

    # Get 5
    first_five = []
    for _ in range(5):
        item = rb.get()
        assert item is not None
        first_five.append(item)

    # Put 5 more
    for i in range(10, 15):
        assert rb.put(f"item-{i}"), f"Failed to put item-{i}"

    # Get all remaining
    remaining = []
    while True:
        item = rb.get()
        if item is None:
            break
        remaining.append(item)

    all_items = first_five + remaining
    expected = [f"item-{i}" for i in range(15)]
    fifo_correct = all_items == expected

    result = {
        "capacity": rb.capacity,
        "fifo_correct": fifo_correct,
        "items": all_items,
    }
    print(f"[Solution 1] SPSC Ring Buffer:")
    print(f"  Capacity: {rb.capacity}")
    print(f"  Retrieved {len(all_items)} items in FIFO order: {fifo_correct}")
    print(f"  First 5:  {first_five}")
    print(f"  Remaining: {remaining[:5]}... ({len(remaining)} total)")
    print(f"  --> Ring buffer wraps around correctly using bitmask indexing.")
    return result


def solution_2_benchmark_spsc_vs_queue():
    N = 500_000
    SENTINEL = None  # signals consumer to stop

    # --- SPSC Ring Buffer ---
    rb = SPSCRingBuffer(1024)

    def spsc_producer():
        for i in range(N):
            while not rb.put(i):
                pass  # spin if full
        while not rb.put(SENTINEL):
            pass

    consumed_spsc = [0]

    def spsc_consumer():
        while True:
            item = rb.get()
            if item is None and rb.empty():
                # Might be empty or sentinel
                # Peek again to distinguish "empty" from "sentinel"
                continue
            if item is SENTINEL:
                break
            consumed_spsc[0] += 1

    # Need a different sentinel strategy since None is used for "empty"
    # Use a special object instead
    STOP = object()
    rb2 = SPSCRingBuffer(1024)

    def spsc_producer2():
        for i in range(N):
            while not rb2.put(i):
                time.sleep(0)  # yield GIL so consumer can run
        while not rb2.put(STOP):
            time.sleep(0)

    count_spsc = [0]

    def spsc_consumer2():
        while True:
            item = rb2.get()
            if item is None:
                time.sleep(0)  # yield GIL so producer can run
                continue
            if item is STOP:
                break
            count_spsc[0] += 1

    t0 = time.perf_counter()
    tp = threading.Thread(target=spsc_producer2)
    tc = threading.Thread(target=spsc_consumer2)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    spsc_ms = (time.perf_counter() - t0) * 1000

    # --- queue.Queue ---
    q = queue.Queue(maxsize=1024)

    def queue_producer():
        for i in range(N):
            q.put(i)
        q.put(STOP)

    count_queue = [0]

    def queue_consumer():
        while True:
            item = q.get()
            if item is STOP:
                break
            count_queue[0] += 1

    t0 = time.perf_counter()
    tp = threading.Thread(target=queue_producer)
    tc = threading.Thread(target=queue_consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    queue_ms = (time.perf_counter() - t0) * 1000

    spsc_throughput = int(N / (spsc_ms / 1000)) if spsc_ms > 0 else 0
    queue_throughput = int(N / (queue_ms / 1000)) if queue_ms > 0 else 0

    result = {
        "spsc_ms": round(spsc_ms, 1),
        "queue_ms": round(queue_ms, 1),
        "spsc_throughput": spsc_throughput,
        "queue_throughput": queue_throughput,
    }
    print(f"[Solution 2] SPSC Ring Buffer vs queue.Queue:")
    print(f"  SPSC:  {spsc_ms:.1f} ms  ({spsc_throughput:,} items/sec)  consumed={count_spsc[0]}")
    print(f"  Queue: {queue_ms:.1f} ms  ({queue_throughput:,} items/sec)  consumed={count_queue[0]}")
    ratio = queue_ms / spsc_ms if spsc_ms > 0 else 0
    print(f"  SPSC is {ratio:.1f}x {'faster' if ratio > 1 else 'slower'} than queue.Queue")
    print(f"  --> queue.Queue uses locks internally; SPSC avoids locking.")
    print(f"  Note: Under GIL, the difference may be modest. In C/C++/Rust,")
    print(f"  SPSC ring buffers can be 10-50x faster than locked queues.")
    return result


def solution_3_batch_consumption():
    SIZE = 100_000

    # --- Single get() ---
    rb_single = SPSCRingBuffer(131072)  # 2^17, enough for 100k items
    for i in range(SIZE):
        rb_single.put(i)

    t0 = time.perf_counter()
    count = 0
    while True:
        item = rb_single.get()
        if item is None:
            break
        count += 1
    single_ms = (time.perf_counter() - t0) * 1000

    # --- Batch get (64) ---
    rb_batch64 = SPSCRingBuffer(131072)
    for i in range(SIZE):
        rb_batch64.put(i)

    t0 = time.perf_counter()
    count64 = 0
    while True:
        batch = rb_batch64.get_batch(64)
        if not batch:
            break
        count64 += len(batch)
    batch64_ms = (time.perf_counter() - t0) * 1000

    # --- Batch get (256) ---
    rb_batch256 = SPSCRingBuffer(131072)
    for i in range(SIZE):
        rb_batch256.put(i)

    t0 = time.perf_counter()
    count256 = 0
    while True:
        batch = rb_batch256.get_batch(256)
        if not batch:
            break
        count256 += len(batch)
    batch256_ms = (time.perf_counter() - t0) * 1000

    speedup_64 = single_ms / batch64_ms if batch64_ms > 0 else 0
    speedup_256 = single_ms / batch256_ms if batch256_ms > 0 else 0

    result = {
        "single_ms": round(single_ms, 1),
        "batch_64_ms": round(batch64_ms, 1),
        "batch_256_ms": round(batch256_ms, 1),
        "speedup_64": round(speedup_64, 2),
        "speedup_256": round(speedup_256, 2),
    }
    print(f"[Solution 3] Batch Consumption:")
    print(f"  Single get():     {single_ms:.1f} ms  ({count} items)")
    print(f"  Batch get(64):    {batch64_ms:.1f} ms  ({count64} items)  speedup={speedup_64:.2f}x")
    print(f"  Batch get(256):   {batch256_ms:.1f} ms  ({count256} items)  speedup={speedup_256:.2f}x")
    print(f"  --> Batching amortizes per-item overhead (fewer method calls,")
    print(f"      fewer index updates, better branch prediction).")
    print(f"  --> The Disruptor pattern takes this further by letting consumers")
    print(f"      process entire sequences without any per-item coordination.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 62 Exercises -- SPSC Ring Buffers and Disruptor")
    print("=" * 60)

    print("\n--- Solution 1: SPSC Ring Buffer ---")
    solution_1_spsc_ring_buffer()

    print("\n--- Solution 2: SPSC vs queue.Queue ---")
    solution_2_benchmark_spsc_vs_queue()

    print("\n--- Solution 3: Batch Consumption ---")
    solution_3_batch_consumption()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
