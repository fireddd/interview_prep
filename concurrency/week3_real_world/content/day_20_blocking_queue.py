"""
Day 20: Blocking Queue (LeetCode 1188 -- Design Bounded Blocking Queue)
=========================================================================

Python's queue module provides thread-safe queue implementations with built-in
blocking, back-pressure, and coordination -- the workhorse of producer-consumer
patterns.

Theory
------
1) queue.Queue Internals
   - Wraps a collections.deque with a mutex (Lock) and two Condition
     variables: not_full and not_empty.
   - put() acquires the mutex, checks capacity, inserts or waits on not_full.
     get() acquires the mutex, checks emptiness, removes or waits on not_empty.
   - No external locks needed when using Queue across threads.

2) put/get Blocking Behavior
   - put(item, block=True, timeout=None): blocks until space available.
     block=False raises queue.Full immediately. timeout caps the wait.
   - get(block=True, timeout=None): blocks until item available.
     block=False raises queue.Empty immediately. timeout caps the wait.

    INTERVIEW: "Design a bounded blocking queue." → Use a mutex and two
    condition variables: not_full and not_empty. put() acquires the mutex,
    waits on not_full if at capacity, inserts the item, then signals
    not_empty. get() acquires the mutex, waits on not_empty if the queue is
    empty, removes an item, then signals not_full.

3) maxsize
   - Caps the number of items (0 = unlimited). A bounded queue applies
     back-pressure: fast producers slow down, preventing memory growth.

4) task_done / join
   - join() blocks until every put() item has a matching task_done() call.
   - Internally an "unfinished tasks" counter: put() increments, task_done()
     decrements. At zero, threads blocked on join() are released.

    INTERVIEW: "How does Queue.join() work?" → It maintains an internal
    counter of unfinished tasks. Every put() increments the counter and every
    task_done() decrements it. join() blocks (via a Condition variable) until
    the counter reaches zero, signaling that all enqueued work is complete.

5) PriorityQueue and LifoQueue
   - PriorityQueue: lowest-value-first retrieval. Use (priority, item) tuples.
   - LifoQueue: stack semantics (last-in, first-out).
"""

import queue
import threading
import time
import random


def demo_queue_basics():
    """Demonstrate put, get, full, empty, and qsize."""
    print("=" * 60)
    print("DEMO 1: Queue Basics")
    print("=" * 60)

    q = queue.Queue(maxsize=3)
    print(f"Empty at start? {q.empty()}  (qsize={q.qsize()})")

    q.put("alpha")
    q.put("beta")
    q.put("gamma")
    print(f"Full after 3 puts? {q.full()}  (qsize={q.qsize()})")

    try:
        q.put("delta", block=False)
    except queue.Full:
        print("put(block=False) raised queue.Full -- as expected")

    items = []
    while not q.empty():
        items.append(q.get())
    print(f"Retrieved items: {items}")
    print(f"Empty after drain? {q.empty()}\n")


def demo_blocking_behavior():
    """Show blocking on full and empty queues with timeouts."""
    print("=" * 60)
    print("DEMO 2: Blocking Behavior")
    print("=" * 60)

    q = queue.Queue(maxsize=2)
    q.put("x")
    q.put("y")

    # Blocking put with timeout on a full queue
    print("Queue is full. Attempting put with 0.5s timeout...")
    start = time.monotonic()
    try:
        q.put("z", timeout=0.5)
    except queue.Full:
        elapsed = time.monotonic() - start
        print(f"  queue.Full raised after {elapsed:.2f}s")

    # Blocking get with timeout on an empty queue
    q.get()
    q.get()
    print("Queue is empty. Attempting get with 0.5s timeout...")
    start = time.monotonic()
    try:
        q.get(timeout=0.5)
    except queue.Empty:
        elapsed = time.monotonic() - start
        print(f"  queue.Empty raised after {elapsed:.2f}s")

    # A thread unblocks another thread's blocking put
    q2 = queue.Queue(maxsize=1)
    q2.put("occupant")

    def delayed_consumer():
        time.sleep(0.3)
        q2.get()

    t = threading.Thread(target=delayed_consumer)
    t.start()
    print("Queue full. Putting item (another thread consumes in 0.3s)...")
    start = time.monotonic()
    q2.put("new_item")  # blocks until consumer frees a slot
    elapsed = time.monotonic() - start
    print(f"  put() unblocked after {elapsed:.2f}s")
    t.join()
    print()


def demo_task_done_join():
    """Producer-consumer showing task_done() and queue.join()."""
    print("=" * 60)
    print("DEMO 3: task_done / join")
    print("=" * 60)

    work_queue = queue.Queue()
    results = []
    results_lock = threading.Lock()

    def worker(name):
        while True:
            item = work_queue.get()
            if item is None:
                work_queue.task_done()
                break
            time.sleep(random.uniform(0.05, 0.15))
            with results_lock:
                results.append(f"{name} processed {item}")
            work_queue.task_done()

    workers = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(f"Worker-{i}",))
        t.start()
        workers.append(t)

    for task_id in range(9):
        work_queue.put(f"task-{task_id}")

    work_queue.join()
    print("queue.join() returned -- all tasks are done!")

    # Poison pills to shut down workers
    for _ in workers:
        work_queue.put(None)
    work_queue.join()
    for t in workers:
        t.join()

    for r in sorted(results):
        print(f"  {r}")
    print()


def demo_priority_queue():
    """PriorityQueue retrieves items in priority order (lowest first)."""
    print("=" * 60)
    print("DEMO 4: PriorityQueue & LifoQueue")
    print("=" * 60)

    pq = queue.PriorityQueue()
    tasks = [
        (3, "low-priority: generate report"),
        (1, "high-priority: fix crash"),
        (2, "medium-priority: update cache"),
        (1, "high-priority: patch security hole"),
        (3, "low-priority: clean logs"),
    ]
    for priority, description in tasks:
        pq.put((priority, description))
        print(f"  Enqueued (priority={priority}): {description}")

    print("\nProcessing in priority order:")
    while not pq.empty():
        priority, description = pq.get()
        print(f"  [{priority}] {description}")

    # LifoQueue quick demo
    print("\nLifoQueue (stack) demo:")
    lq = queue.LifoQueue()
    for val in ["first", "second", "third"]:
        lq.put(val)
    while not lq.empty():
        print(f"  got: {lq.get()}")
    print()


class BlockingQueue:
    """A blocking queue built from Lock + Condition, mirroring queue.Queue."""

    def __init__(self, maxsize=0):
        self._maxsize = maxsize
        self._queue = []
        self._lock = threading.Lock()
        self._not_empty = threading.Condition(self._lock)
        self._not_full = threading.Condition(self._lock)
        self._unfinished = 0
        self._all_done = threading.Condition(self._lock)

    def put(self, item, timeout=None):
        with self._not_full:
            if self._maxsize > 0:
                if not self._not_full.wait_for(
                    lambda: len(self._queue) < self._maxsize, timeout=timeout
                ):
                    raise queue.Full("BlockingQueue is full")
            self._queue.append(item)
            self._unfinished += 1
            self._not_empty.notify()

    def get(self, timeout=None):
        with self._not_empty:
            if not self._not_empty.wait_for(
                lambda: len(self._queue) > 0, timeout=timeout
            ):
                raise queue.Empty("BlockingQueue is empty")
            item = self._queue.pop(0)
            self._not_full.notify()
            return item

    def task_done(self):
        with self._all_done:
            if self._unfinished <= 0:
                raise ValueError("task_done() called too many times")
            self._unfinished -= 1
            if self._unfinished == 0:
                self._all_done.notify_all()

    def join(self):
        with self._all_done:
            self._all_done.wait_for(lambda: self._unfinished == 0)

    def qsize(self):
        with self._lock:
            return len(self._queue)


def demo_build_blocking_queue():
    """Exercise the custom BlockingQueue with a producer-consumer pair."""
    print("=" * 60)
    print("DEMO 5: Custom BlockingQueue (Lock + Condition)")
    print("=" * 60)

    bq = BlockingQueue(maxsize=3)
    produced = []
    consumed = []
    consumed_lock = threading.Lock()

    def producer():
        for i in range(8):
            item = f"item-{i}"
            bq.put(item)
            produced.append(item)
            time.sleep(random.uniform(0.01, 0.05))

    def consumer(name):
        for _ in range(4):
            item = bq.get()
            time.sleep(random.uniform(0.02, 0.08))
            with consumed_lock:
                consumed.append(f"{name} got {item}")
            bq.task_done()

    threads = []
    t_prod = threading.Thread(target=producer)
    t_prod.start()
    threads.append(t_prod)
    for cid in range(2):
        t = threading.Thread(target=consumer, args=(f"Consumer-{cid}",))
        t.start()
        threads.append(t)

    bq.join()
    print("bq.join() returned -- all items processed!")
    for t in threads:
        t.join()

    print(f"  Produced {len(produced)} items: {produced}")
    for c in sorted(consumed):
        print(f"  {c}")

    # Test timeout behavior
    print("\nTesting timeout on custom BlockingQueue:")
    bq2 = BlockingQueue(maxsize=1)
    bq2.put("occupant")
    try:
        bq2.put("overflow", timeout=0.3)
    except queue.Full:
        print("  put() timed out on full queue -- correct!")
    bq2.get()
    bq2.task_done()
    try:
        bq2.get(timeout=0.3)
    except queue.Empty:
        print("  get() timed out on empty queue -- correct!")
    print()


if __name__ == "__main__":
    print("\nDay 16: Blocking Queue")
    print("*" * 60, "\n")
    demo_queue_basics()
    demo_blocking_behavior()
    demo_task_done_join()
    demo_priority_queue()
    demo_build_blocking_queue()
    print("=" * 60)
    print("All demos complete.")
    print("=" * 60)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — queue — Queue/LifoQueue/PriorityQueue with blocking put/get
#   and maxsize back-pressure — https://docs.python.org/3/library/queue.html
# - Python docs — Condition objects — the not_full/not_empty conditions that a
#   bounded blocking queue is built on —
#   https://docs.python.org/3/library/threading.html#condition-objects
# =============================================================================
