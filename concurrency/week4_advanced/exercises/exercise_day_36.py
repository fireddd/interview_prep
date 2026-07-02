"""
Exercise -- Day 36: Backpressure Deep Dive
==========================================

Covers backpressure fundamentals: unbounded vs bounded queues,
dropping strategies, load shedding, and async backpressure.

QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------

Q1: A fast producer writes to a queue.Queue() with no maxsize while
    a slow consumer drains it.  What happens over time?
    a) The queue self-regulates and stabilises
    b) The producer blocks until the consumer catches up
    c) Memory grows without bound until the process is killed
    d) Python raises queue.Full automatically

Q2: What is the PRIMARY effect of queue.Queue(maxsize=N)?
    a) Items older than N seconds are automatically discarded
    b) The producer's put() blocks when the queue is full
    c) The consumer receives items in batches of N
    d) The queue switches to disk storage after N items

Q3: A system uses "head drop" when its queue is full.  Which item
    is discarded?
    a) The newest item the producer is trying to enqueue
    b) A randomly chosen item in the queue
    c) The oldest item currently in the queue
    d) All items -- the queue is flushed entirely

Q4: How does load shedding differ from dropping strategies?
    a) Load shedding drops items inside the queue; dropping rejects
       them at the entry point
    b) Load shedding rejects work at the entry point BEFORE it
       enters any queue
    c) Load shedding only applies to async code
    d) There is no meaningful difference

Q5: In an asyncio pipeline, what happens when you call
    `await queue.put(item)` on a full asyncio.Queue(maxsize=N)?
    a) The item is silently discarded
    b) A queue.Full exception is raised immediately
    c) The coroutine suspends until a slot opens (cooperative block)
    d) The event loop is blocked and all tasks freeze

ANSWERS: Q1=c, Q2=b, Q3=c, Q4=b, Q5=c
"""

import threading
import queue
import time
import random
import asyncio
from typing import Any, Callable, Optional

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


def _fast_producer(q, n, payload_size=64):
    """Push n items rapidly (no sleep)."""
    for i in range(n):
        q.put({"id": i, "data": "X" * payload_size})


def _slow_consumer(q, n, delay=0.02):
    """Drain n items slowly."""
    consumed = 0
    while consumed < n:
        try:
            q.get(timeout=1.0)
            time.sleep(delay)
            consumed += 1
        except queue.Empty:
            break
    return consumed

# ===================================================================
# EXERCISE 1: Add backpressure to an unbounded producer-consumer
# ===================================================================
# The code below uses an unbounded queue.  Under sustained load the
# queue grows without bound.
#
# Your task:
#   - Replace the unbounded queue with a bounded one (maxsize=10).
#   - Verify that the queue depth never exceeds maxsize.
#   - Track how many times the producer was blocked (waited > 1ms).
#   - Return (consumed_count, max_queue_depth, producer_block_count).
#
# Constraints: do NOT change the producer/consumer speeds.

def exercise_add_backpressure(num_items: int = 60):
    max_depth = 0
    block_count = 0
    consumed = 0

    # TODO: replace with a bounded queue
    q = queue.Queue()  # <-- fix this

    def producer():
        nonlocal max_depth, block_count
        for i in range(num_items):
            # TODO: measure how long put() takes; if > 0.001s count it
            q.put(i)
            depth = q.qsize()
            if depth > max_depth:
                max_depth = depth

    def consumer():
        nonlocal consumed
        for _ in range(num_items):
            q.get()
            time.sleep(0.01)  # slow consumer
            consumed += 1

    tp = threading.Thread(target=producer)
    tc = threading.Thread(target=consumer)
    tp.start(); tc.start()
    tp.join(); tc.join()

    return consumed, max_depth, block_count

# ===================================================================
# EXERCISE 2: Dropping queue with configurable strategy
# ===================================================================
# Implement a DroppingQueue that wraps queue.Queue(maxsize) and
# supports three drop strategies: "tail", "head", "red".
#
#   - tail: reject the new item when full (put_nowait + catch Full)
#   - head: discard the oldest item, then enqueue the new one
#   - red:  as the queue fills past 60%, drop with probability
#           proportional to (fill_ratio - 0.6) / 0.4 ; at 100% always drop
#
# Track self.dropped count.  Provide put(item) and get() methods.

class DroppingQueue:
    def __init__(self, maxsize: int, strategy: str = "tail"):
        """strategy is one of 'tail', 'head', 'red'."""
        self.maxsize = maxsize
        self.strategy = strategy
        self.dropped = 0
        self._q = queue.Queue(maxsize=maxsize)
        # TODO: initialise anything else you need

    def put(self, item: Any) -> bool:
        """Enqueue item.  Return True if accepted, False if dropped."""
        # TODO: implement based on self.strategy
        pass

    def get(self, timeout: float = 1.0) -> Any:
        """Dequeue an item."""
        return self._q.get(timeout=timeout)

    def qsize(self) -> int:
        return self._q.qsize()

# ===================================================================
# EXERCISE 3: Load shedder
# ===================================================================
# Build a LoadShedder that wraps a worker pool and rejects incoming
# requests when the pending backlog exceeds a configurable threshold.
#
# Interface:
#   submit(request) -> int   (returns 200 if accepted, 503 if shed)
#   shutdown()               (waits for workers to drain the backlog)
#   stats -> dict with keys: accepted, rejected, processed
#
# The worker pool has N threads that pull from an internal queue.
# The load shedder checks qsize() BEFORE putting.

class LoadShedder:
    def __init__(self, worker_count: int = 2, backlog_limit: int = 5):
        self.worker_count = worker_count
        self.backlog_limit = backlog_limit
        self.accepted = 0
        self.rejected = 0
        self.processed = 0
        # TODO: create internal queue, start worker threads
        pass

    def submit(self, request: Any) -> int:
        """Return 200 if accepted, 503 if shed."""
        # TODO: check backlog, accept or reject
        return 503

    def shutdown(self):
        """Signal workers to stop and wait for them to finish."""
        # TODO: send sentinels, join threads
        pass

    @property
    def stats(self) -> dict:
        return {
            "accepted": self.accepted,
            "rejected": self.rejected,
            "processed": self.processed,
        }

# ===================================================================
# EXERCISE 4: Async pipeline with backpressure between 3 stages
# ===================================================================
# Build an async pipeline:
#   Stage A (producer) -> q1 -> Stage B (transformer) -> q2 -> Stage C (sink)
#
# Requirements:
#   - q1 and q2 are asyncio.Queue(maxsize=max_depth)
#   - Stage A produces integers 1..num_items
#   - Stage B squares each integer
#   - Stage C collects results into a list
#   - Use None as sentinel to signal completion
#   - Return the collected list of squared values (in order received)

async def exercise_async_pipeline(num_items: int = 20,
                                  max_depth: int = 3) -> list:
    results = []
    # TODO: create queues, define stages, gather, return results
    return results

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_add_backpressure(num_items: int = 60):
    max_depth = 0
    block_count = 0
    consumed = 0

    q = queue.Queue(maxsize=10)

    def producer():
        nonlocal max_depth, block_count
        for i in range(num_items):
            t0 = time.perf_counter()
            q.put(i)
            wait = time.perf_counter() - t0
            if wait > 0.001:
                block_count += 1
            depth = q.qsize()
            if depth > max_depth:
                max_depth = depth

    def consumer():
        nonlocal consumed
        for _ in range(num_items):
            q.get()
            time.sleep(0.01)
            consumed += 1

    tp = threading.Thread(target=producer)
    tc = threading.Thread(target=consumer)
    tp.start(); tc.start()
    tp.join(); tc.join()

    return consumed, max_depth, block_count


class SolutionDroppingQueue:
    def __init__(self, maxsize: int, strategy: str = "tail"):
        self.maxsize = maxsize
        self.strategy = strategy
        self.dropped = 0
        self._q = queue.Queue(maxsize=maxsize)
        self._red_threshold = 0.6

    def put(self, item: Any) -> bool:
        if self.strategy == "tail":
            try:
                self._q.put_nowait(item)
                return True
            except queue.Full:
                self.dropped += 1
                return False

        elif self.strategy == "head":
            if self._q.full():
                try:
                    self._q.get_nowait()
                except queue.Empty:
                    pass
                self.dropped += 1
            self._q.put_nowait(item)
            return True

        elif self.strategy == "red":
            fill = self._q.qsize() / self.maxsize if self.maxsize > 0 else 1.0
            if fill >= 1.0:
                self.dropped += 1
                return False
            if fill >= self._red_threshold:
                drop_prob = (fill - self._red_threshold) / (1.0 - self._red_threshold)
                if random.random() < drop_prob:
                    self.dropped += 1
                    return False
            try:
                self._q.put_nowait(item)
                return True
            except queue.Full:
                self.dropped += 1
                return False
        else:
            raise ValueError(f"Unknown strategy: {self.strategy}")

    def get(self, timeout: float = 1.0) -> Any:
        return self._q.get(timeout=timeout)

    def qsize(self) -> int:
        return self._q.qsize()


class SolutionLoadShedder:
    def __init__(self, worker_count: int = 2, backlog_limit: int = 5):
        self.worker_count = worker_count
        self.backlog_limit = backlog_limit
        self.accepted = 0
        self.rejected = 0
        self.processed = 0
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._workers = []
        for _ in range(worker_count):
            t = threading.Thread(target=self._worker, daemon=True)
            t.start()
            self._workers.append(t)

    def _worker(self):
        while True:
            try:
                item = self._q.get(timeout=0.1)
            except queue.Empty:
                if self._stop.is_set():
                    break
                continue
            if item is None:
                break
            time.sleep(0.03)  # simulate work
            with self._lock:
                self.processed += 1

    def submit(self, request: Any) -> int:
        if self._q.qsize() >= self.backlog_limit:
            with self._lock:
                self.rejected += 1
            return 503
        self._q.put(request)
        with self._lock:
            self.accepted += 1
        return 200

    def shutdown(self):
        self._stop.set()
        for _ in self._workers:
            self._q.put(None)
        for t in self._workers:
            t.join(timeout=5)

    @property
    def stats(self) -> dict:
        return {
            "accepted": self.accepted,
            "rejected": self.rejected,
            "processed": self.processed,
        }


async def solution_async_pipeline(num_items: int = 20,
                                  max_depth: int = 3) -> list:
    q1 = asyncio.Queue(maxsize=max_depth)
    q2 = asyncio.Queue(maxsize=max_depth)
    SENTINEL = None
    results = []

    async def stage_a():
        for i in range(1, num_items + 1):
            await q1.put(i)
        await q1.put(SENTINEL)

    async def stage_b():
        while True:
            item = await q1.get()
            if item is SENTINEL:
                await q2.put(SENTINEL)
                break
            await asyncio.sleep(0.01)
            await q2.put(item * item)

    async def stage_c():
        while True:
            item = await q2.get()
            if item is SENTINEL:
                break
            results.append(item)

    await asyncio.gather(stage_a(), stage_b(), stage_c())
    return results

# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("Exercise 1: Add Backpressure")
    print("=" * 60)
    consumed, max_depth, block_count = solution_add_backpressure(60)
    assert consumed == 60, f"Expected 60 consumed, got {consumed}"
    assert max_depth <= 10, f"Max depth {max_depth} exceeds maxsize 10"
    assert block_count > 0, "Producer should have been blocked at least once"
    print(f"  Consumed: {consumed}  Max depth: {max_depth}  "
          f"Producer blocks: {block_count}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 2: Dropping Queue")
    print("=" * 60)

    # Tail drop
    dq_tail = SolutionDroppingQueue(maxsize=10, strategy="tail")
    for i in range(50):
        dq_tail.put(i)
    assert dq_tail.qsize() == 10
    assert dq_tail.dropped == 40
    print(f"  Tail: enqueued={dq_tail.qsize()}, dropped={dq_tail.dropped}")

    # Head drop
    dq_head = SolutionDroppingQueue(maxsize=10, strategy="head")
    for i in range(50):
        dq_head.put(i)
    assert dq_head.qsize() == 10
    # Verify newest items are kept
    items = [dq_head.get(timeout=0.1) for _ in range(10)]
    assert items == list(range(40, 50)), f"Expected newest items, got {items}"
    print(f"  Head: kept={items}, dropped={dq_head.dropped}")

    # RED
    random.seed(42)
    dq_red = SolutionDroppingQueue(maxsize=10, strategy="red")
    for i in range(50):
        dq_red.put(i)
    assert dq_red.dropped > 0
    assert dq_red.qsize() <= 10
    print(f"  RED: enqueued={dq_red.qsize()}, dropped={dq_red.dropped}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 3: Load Shedder")
    print("=" * 60)
    shedder = SolutionLoadShedder(worker_count=2, backlog_limit=5)
    codes = []
    for i in range(30):
        codes.append(shedder.submit(f"request-{i}"))
        time.sleep(0.005)
    shedder.shutdown()
    s = shedder.stats
    assert s["accepted"] + s["rejected"] == 30
    assert s["rejected"] > 0, "Should have shed some load"
    assert s["processed"] > 0, "Workers should have processed some"
    print(f"  Accepted: {s['accepted']}  Rejected: {s['rejected']}  "
          f"Processed: {s['processed']}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 4: Async Pipeline with Backpressure")
    print("=" * 60)
    results = asyncio.run(solution_async_pipeline(num_items=15, max_depth=3))
    expected = [i * i for i in range(1, 16)]
    assert results == expected, f"Expected {expected}, got {results}"
    print(f"  Results: {results}")
    print("PASSED\n")

    print("All exercises verified successfully.")

if __name__ == "__main__":
    main()
