"""
Exercise -- Day 20: Blocking Queue
=====================================

A blocking queue is a thread-safe queue where producers block when the
queue is full and consumers block when the queue is empty.  It is one
of the most widely used concurrency primitives in real-world systems --
connection pools, thread-pool executors, and logging pipelines all
rely on it.

In this session you will build one from scratch using Condition
variables, extend it with task-tracking semantics, and finally create
a priority-aware variant.

QUIZ (5 MCQs)
--------------

Q1: In a bounded blocking queue, what should a producer thread do
    when the queue is at maximum capacity?
    a) Raise a Full exception immediately
    b) Drop the item silently
    c) Block (wait) until a consumer removes an item
    d) Spin in a busy loop until space appears

Q2: Why does a Condition variable need an underlying Lock?
    a) It does not -- the Lock is optional
    b) The Lock protects the shared predicate state that the
       Condition checks with wait_for()
    c) The Lock is only needed for notify(), not for wait()
    d) Python requires it but other languages do not

Q3: What is the purpose of a task_done() / join() protocol on a
    blocking queue?
    a) It lets producers know when consumers have started
    b) It allows a coordinating thread to block until every
       enqueued item has been fully processed
    c) It prevents the queue from accepting new items
    d) It forces consumers to process items in strict FIFO order

Q4: When using notify() vs notify_all() on a Condition, which
    statement is correct?
    a) notify() is always sufficient for a producer-consumer queue
    b) notify_all() must be used when there are multiple waiters
       whose predicates differ (e.g. not-full vs not-empty)
    c) notify_all() is slower and should never be used
    d) There is no difference in CPython due to the GIL

Q5: In a PriorityBlockingQueue, what data structure is most
    appropriate for the internal buffer?
    a) A plain list with append/pop
    b) A collections.deque
    c) A heapq-managed list
    d) A dict mapping priority to items

ANSWERS: Q1=c, Q2=b, Q3=b, Q4=b, Q5=c


EXERCISES
---------
1. exercise_1_blocking_queue()
   Build a bounded BlockingQueue using threading.Condition.
   - put(item) blocks while the queue is full.
   - get() blocks while the queue is empty.

2. exercise_2_task_done_join()
   Extend the queue with task_done() and join() so that a
   coordinator can wait until all enqueued items are processed.

3. exercise_3_priority_blocking_queue()
   Build a PriorityBlockingQueue where get() always returns
   the lowest-priority (highest-urgency) item first.
"""

import threading
import heapq
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Bounded BlockingQueue with Condition
# ---------------------------------------------------------------------------
class BlockingQueue:
    """
    TODO:
    __init__(self, capacity):
        - Store capacity.
        - Create an internal list (or deque) as the buffer.
        - Create a threading.Condition().

    put(self, item):
        - Acquire the condition.
        - Wait while len(buffer) >= capacity.
        - Append the item.
        - Notify waiting consumers.

    get(self):
        - Acquire the condition.
        - Wait while the buffer is empty.
        - Pop the first item (FIFO).
        - Notify waiting producers.
        - Return the item.
    """

    def __init__(self, capacity):
        pass

    def put(self, item):
        pass

    def get(self):
        pass


def exercise_1_blocking_queue():
    """
    TODO:
    - Create a BlockingQueue(capacity=3).
    - Start 2 producer threads that each put 5 items.
    - Start 2 consumer threads that each get 5 items.
    - Join all threads and return the list of consumed items.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- task_done / join
# ---------------------------------------------------------------------------
class JoinableBlockingQueue:
    """
    TODO:
    Extend BlockingQueue with:

    __init__(self, capacity):
        - Same as BlockingQueue, plus an 'unfinished' counter (starts 0)
          and a separate Condition for join-waiters.

    put(self, item):
        - Same blocking put, but also increment unfinished by 1.

    get(self):
        - Same blocking get.

    task_done(self):
        - Decrement unfinished by 1.
        - If unfinished reaches 0, notify join-waiters.

    join(self):
        - Block until unfinished == 0.
    """

    def __init__(self, capacity):
        pass

    def put(self, item):
        pass

    def get(self):
        pass

    def task_done(self):
        pass

    def join(self):
        pass


def exercise_2_task_done_join():
    """
    TODO:
    - Create a JoinableBlockingQueue(capacity=5).
    - Producer puts 10 items.
    - 3 consumer threads get items, simulate work, call task_done.
    - Main thread calls join() and returns after all work completes.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- PriorityBlockingQueue
# ---------------------------------------------------------------------------
class PriorityBlockingQueue:
    """
    TODO:
    __init__(self, capacity):
        - Store capacity.
        - Create a heap list [].
        - Create a threading.Condition().
        - Keep a tie-breaking counter for equal priorities.

    put(self, item, priority):
        - Block while heap size >= capacity.
        - Push (priority, counter, item) onto the heap.
        - Notify consumers.

    get(self):
        - Block while the heap is empty.
        - Pop and return the item with lowest priority number.
    """

    def __init__(self, capacity):
        pass

    def put(self, item, priority):
        pass

    def get(self):
        pass


def exercise_3_priority_blocking_queue():
    """
    TODO:
    - Create a PriorityBlockingQueue(capacity=5).
    - Put items with mixed priorities.
    - Consume all items and verify they emerge in priority order.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolBlockingQueue:
    def __init__(self, capacity):
        self.capacity = capacity
        self.buffer = []
        self.cond = threading.Condition()

    def put(self, item):
        with self.cond:
            self.cond.wait_for(lambda: len(self.buffer) < self.capacity)
            self.buffer.append(item)
            self.cond.notify_all()

    def get(self):
        with self.cond:
            self.cond.wait_for(lambda: len(self.buffer) > 0)
            item = self.buffer.pop(0)
            self.cond.notify_all()
            return item


def solution_1_blocking_queue():
    q = SolBlockingQueue(capacity=3)
    consumed = []
    lock = threading.Lock()

    def producer(pid):
        for i in range(5):
            q.put(f"p{pid}-{i}")

    def consumer(cid):
        for _ in range(5):
            item = q.get()
            with lock:
                consumed.append(item)

    threads = []
    for pid in range(2):
        threads.append(threading.Thread(target=producer, args=(pid,)))
    for cid in range(2):
        threads.append(threading.Thread(target=consumer, args=(cid,)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Consumed {len(consumed)} items (expected 10): {consumed[:6]}...")
    assert len(consumed) == 10
    return consumed


class SolJoinableBlockingQueue:
    def __init__(self, capacity):
        self.capacity = capacity
        self.buffer = []
        self.cond = threading.Condition()
        self.unfinished = 0
        self.join_cond = threading.Condition()

    def put(self, item):
        with self.cond:
            self.cond.wait_for(lambda: len(self.buffer) < self.capacity)
            self.buffer.append(item)
            with self.join_cond:
                self.unfinished += 1
            self.cond.notify_all()

    def get(self):
        with self.cond:
            self.cond.wait_for(lambda: len(self.buffer) > 0)
            item = self.buffer.pop(0)
            self.cond.notify_all()
            return item

    def task_done(self):
        with self.join_cond:
            self.unfinished -= 1
            if self.unfinished <= 0:
                self.join_cond.notify_all()

    def join(self):
        with self.join_cond:
            self.join_cond.wait_for(lambda: self.unfinished == 0)


def solution_2_task_done_join():
    q = SolJoinableBlockingQueue(capacity=5)
    done_items = []
    lock = threading.Lock()

    def producer():
        for i in range(10):
            q.put(i)

    def consumer():
        while True:
            item = q.get()
            time.sleep(0.01)
            with lock:
                done_items.append(item)
            q.task_done()
            if item == -1:
                break

    prod = threading.Thread(target=producer)
    workers = []
    for _ in range(3):
        workers.append(threading.Thread(target=consumer, daemon=True))

    # Start producer and consumers concurrently: with a bounded (capacity=5)
    # queue, the producer blocks on the 6th put() until consumers drain it, so
    # the consumers MUST be running before we wait on the producer. (Starting
    # consumers only after prod.join() deadlocks the producer on a full queue.)
    prod.start()
    for w in workers:
        w.start()

    prod.join()
    q.join()
    print(f"  All 10 items processed: {sorted(done_items)}")
    assert len(done_items) == 10
    return sorted(done_items)


class SolPriorityBlockingQueue:
    def __init__(self, capacity):
        self.capacity = capacity
        self.heap = []
        self.counter = 0
        self.cond = threading.Condition()

    def put(self, item, priority):
        with self.cond:
            self.cond.wait_for(lambda: len(self.heap) < self.capacity)
            heapq.heappush(self.heap, (priority, self.counter, item))
            self.counter += 1
            self.cond.notify_all()

    def get(self):
        with self.cond:
            self.cond.wait_for(lambda: len(self.heap) > 0)
            priority, _, item = heapq.heappop(self.heap)
            self.cond.notify_all()
            return item


def solution_3_priority_blocking_queue():
    items_with_prio = [
        ("low-urgency", 10), ("critical", 1), ("medium", 5),
        ("high", 2), ("normal", 7), ("urgent", 0),
    ]
    # Capacity must fit every item: this demo enqueues ALL items, then drains
    # to show strict *global* priority order (urgent, critical, ...). A queue
    # smaller than the item count would block the producer's last put() forever
    # (no consumer has started yet) — and draining before all items are present
    # would break the global-ordering guarantee this exercise is demonstrating.
    q = SolPriorityBlockingQueue(capacity=len(items_with_prio))
    results = []

    def producer():
        for item, prio in items_with_prio:
            q.put(item, prio)

    def consumer():
        for _ in range(len(items_with_prio)):
            results.append(q.get())

    p = threading.Thread(target=producer)
    p.start()
    p.join()

    c = threading.Thread(target=consumer)
    c.start()
    c.join()

    print(f"  Priority order: {results}")
    assert results[0] == "urgent"
    assert results[1] == "critical"
    return results


# ===================================================================
# Main
# ===================================================================

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_bounded_blocking_queue():
    """
    Implement a bounded blocking queue from scratch using Lock + Condition.

    Your BoundedQueue class should:
      - __init__(self, capacity): store capacity, create a list buffer,
        create a threading.Condition.
      - put(self, item): block while buffer is full, then append item
        and notify waiters.
      - get(self): block while buffer is empty, then pop(0) and notify
        waiters. Return the item.

    Test it:
      - Create a BoundedQueue with capacity=3.
      - 2 producer threads each put 8 items (16 total).
      - 2 consumer threads each get 8 items (16 total).
      - After all threads join, assert 16 items were consumed.

    Hint: See Day 20, Section 2 (Building a blocking queue) --
    use "with self.cond:" to acquire the condition, then
    "while len(self.buffer) >= self.capacity: self.cond.wait()"
    for the full-buffer guard. Use notify_all() after modifying
    the buffer so both producers and consumers can wake up.
    """
    import threading

    class BoundedQueue:
        def __init__(self, capacity):
            self.capacity = capacity
            self.buffer = []
            # TODO: Create a Condition variable
            # self.cond = ???

        def put(self, item):
            # TODO: Acquire condition
            # TODO: Wait while buffer is full
            # TODO: Append item
            # TODO: Notify waiters
            pass  # Replace with your implementation

        def get(self):
            # TODO: Acquire condition
            # TODO: Wait while buffer is empty
            # TODO: Pop first item (FIFO)
            # TODO: Notify waiters
            # TODO: Return the item
            pass  # Replace with your implementation

    # --- Test ---
    q = BoundedQueue(capacity=3)
    consumed = []
    lock = threading.Lock()

    def producer(pid):
        for i in range(8):
            q.put(f"p{pid}-{i}")

    def consumer(cid):
        for _ in range(8):
            item = q.get()
            with lock:
                consumed.append(item)

    threads = []
    for pid in range(2):
        threads.append(threading.Thread(target=producer, args=(pid,)))
    for cid in range(2):
        threads.append(threading.Thread(target=consumer, args=(cid,)))

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(consumed) == 16, f"Expected 16 items, got {len(consumed)}"
    print(f"PASSED: Bounded blocking queue delivered {len(consumed)} items!")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║             STOP — CODING-EXERCISE SOLUTIONS BELOW               ║
# ║   Try the coding exercises above before scrolling past here.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_bounded_blocking_queue():
    """Reference solution for coding_exercise_1_bounded_blocking_queue."""
    import threading

    class BoundedQueue:
        def __init__(self, capacity):
            self.capacity = capacity
            self.buffer = []
            self.cond = threading.Condition()

        def put(self, item):
            with self.cond:
                self.cond.wait_for(lambda: len(self.buffer) < self.capacity)
                self.buffer.append(item)
                self.cond.notify_all()

        def get(self):
            with self.cond:
                self.cond.wait_for(lambda: len(self.buffer) > 0)
                item = self.buffer.pop(0)
                self.cond.notify_all()
                return item

    # --- Test ---
    q = BoundedQueue(capacity=3)
    consumed = []
    lock = threading.Lock()

    def producer(pid):
        for i in range(8):
            q.put(f"p{pid}-{i}")

    def consumer(cid):
        for _ in range(8):
            item = q.get()
            with lock:
                consumed.append(item)

    threads = []
    for pid in range(2):
        threads.append(threading.Thread(target=producer, args=(pid,)))
    for cid in range(2):
        threads.append(threading.Thread(target=consumer, args=(cid,)))

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(consumed) == 16, f"Expected 16 items, got {len(consumed)}"
    print(f"PASSED: Bounded blocking queue delivered {len(consumed)} items!")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 16 Exercises -- Blocking Queue")
    print("=" * 60)

    print("\n--- Solution 1: Bounded BlockingQueue ---")
    solution_1_blocking_queue()

    print("\n--- Solution 2: JoinableBlockingQueue ---")
    solution_2_task_done_join()

    print("\n--- Solution 3: PriorityBlockingQueue ---")
    solution_3_priority_blocking_queue()

    print("\n" + "=" * 60)
    print("CODING EXERCISES")
    print("=" * 60)
    print("Uncomment to run:")
    print("  coding_exercise_1_bounded_blocking_queue()")
    # coding_exercise_1_bounded_blocking_queue()
    print("\n--- Coding Exercise 1 Solution ---")
    solution_coding_exercise_1_bounded_blocking_queue()

    print("\n" + "=" * 60)
    print("All solutions passed.")
    print("=" * 60)
