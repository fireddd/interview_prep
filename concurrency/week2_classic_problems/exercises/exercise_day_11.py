"""
Exercise -- Day 11: Producer-Consumer
========================================

QUIZ (5 MCQs)
--------------

Q1: In a bounded-buffer producer-consumer, what happens when a producer
    tries to insert into a full buffer?
    a) The item is silently discarded
    b) The producer overwrites the oldest item
    c) The producer blocks until a consumer removes an item
    d) A BufferError is raised automatically

Q2: What is a "poison pill" in the producer-consumer pattern?
    a) A thread that kills other threads on error
    b) A sentinel value placed on the queue to signal consumers to shut down
    c) A timeout mechanism that terminates idle consumers
    d) A lock that prevents further production

Q3: Which pair of operations on a threading.Condition is used to
    implement wait/notify for a bounded buffer?
    a) acquire() / release()
    b) lock() / unlock()
    c) wait() / notify() (or notify_all())
    d) sleep() / wake()

Q4: What advantage does queue.Queue provide over a manually managed
    list with Condition variables?
    a) It is faster because it avoids locking entirely
    b) It bundles thread-safe put/get with built-in blocking and optional
       timeouts
    c) It automatically serialises items to disk
    d) It supports only LIFO ordering

Q5: How does back-pressure protect a producer-consumer system?
    a) It discards low-priority items when the queue is full
    b) It forces consumers to speed up by raising their priority
    c) It slows or blocks producers when the buffer is full, preventing
       unbounded memory growth
    d) It duplicates items across multiple queues for redundancy

ANSWERS: Q1=c, Q2=b, Q3=c, Q4=b, Q5=c


EXERCISES
---------
1. exercise_1_single_producer_consumer()
   Implement a single-producer / single-consumer bounded buffer of
   size 5 using threading.Condition.  The producer creates 20 items;
   the consumer collects them all.

2. exercise_2_multiple_producers()
   3 producers, 1 consumer.  Each producer creates 10 items tagged
   with its producer id.  The consumer collects all 30 items and
   returns a dict mapping producer_id -> count.

3. exercise_3_poison_pill()
   1 producer, 2 consumers.  The producer creates 20 items, then
   places one poison pill per consumer.  Each consumer exits when it
   receives the poison pill.  Return the total items consumed
   (excluding pills).

4. exercise_4_priority_queue()
   1 producer, 1 consumer.  The producer enqueues items with mixed
   priorities (1=high, 5=low).  The consumer always processes the
   highest-priority (lowest number) item first.  Return the items in
   the order they were consumed.
"""

import threading
import time
import queue


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1 -- Single Producer / Single Consumer
# ---------------------------------------------------------------------------
def exercise_1_single_producer_consumer():
    """
    TODO:
    - Create a list-based bounded buffer (max size 5) guarded by a
      threading.Condition.
    - Producer thread: generate items 0..19, appending each to the
      buffer.  If the buffer is full, wait on the condition.  After
      appending, notify the consumer.
    - Consumer thread: remove items from the front of the buffer.
      If the buffer is empty, wait on the condition.  After removing,
      notify the producer.  Collect every consumed item in a list.
    - Join both threads.
    - Assert the consumer collected items 0..19 (order preserved).
    - Return the collected list.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Multiple Producers
# ---------------------------------------------------------------------------
def exercise_2_multiple_producers():
    """
    TODO:
    - Use a queue.Queue(maxsize=5) as the bounded buffer.
    - Start 3 producer threads.  Producer k (k=0,1,2) puts 10 items
      onto the queue, each item being the tuple (k, seq) where seq
      goes from 0..9.
    - Start 1 consumer thread that gets all 30 items, storing them
      in a shared list.
    - After all producers finish, place a sentinel None to tell the
      consumer to stop.
    - Join all threads.
    - Build a dict {producer_id: count} from the collected items.
    - Assert every producer contributed exactly 10 items.
    - Return the dict.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Poison Pill Shutdown
# ---------------------------------------------------------------------------
POISON_PILL = "STOP"


def exercise_3_poison_pill():
    """
    TODO:
    - Use a queue.Queue (unbounded is fine).
    - 1 producer creates items 0..19 and puts them on the queue.
    - After producing, the producer puts exactly 2 poison pills
      (one per consumer) so each consumer will eventually receive one.
    - 2 consumer threads each loop: get an item, if it equals
      POISON_PILL break, otherwise append the item to a shared
      results list (protected by a Lock).
    - Join all threads.
    - Assert len(results) == 20.
    - Return len(results).
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 4 -- Priority Queue
# ---------------------------------------------------------------------------
def exercise_4_priority_queue():
    """
    TODO:
    - Use a queue.PriorityQueue().
    - Producer puts 10 items as (priority, data) tuples.  Use this
      specific sequence of priorities:
        priorities = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3]
        data values = "item_0" .. "item_9"
    - After producing all items, put a sentinel (float('inf'), None)
      so the consumer knows to stop.
    - Consumer gets items one at a time, collecting the data values
      (skip the sentinel).  Because it is a priority queue, lower
      priority numbers come out first.
    - Join both threads.
    - Return the list of data values in the order consumed.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_single_producer_consumer():
    buf = []
    MAX_SIZE = 5
    cond = threading.Condition()
    collected = []

    def producer():
        for i in range(20):
            with cond:
                while len(buf) >= MAX_SIZE:
                    cond.wait()
                buf.append(i)
                cond.notify()

    def consumer():
        for _ in range(20):
            with cond:
                while len(buf) == 0:
                    cond.wait()
                item = buf.pop(0)
                cond.notify()
            collected.append(item)

    pt = threading.Thread(target=producer)
    ct = threading.Thread(target=consumer)
    pt.start()
    ct.start()
    pt.join()
    ct.join()

    assert collected == list(range(20)), f"Expected 0..19, got {collected}"
    print(f"[Solution 1] collected {len(collected)} items: {collected[:5]}...")
    return collected


def solution_2_multiple_producers():
    q = queue.Queue(maxsize=5)
    results = []
    results_lock = threading.Lock()

    def producer(pid):
        for seq in range(10):
            q.put((pid, seq))

    def consumer():
        while True:
            item = q.get()
            if item is None:
                break
            with results_lock:
                results.append(item)

    producers = [threading.Thread(target=producer, args=(k,)) for k in range(3)]
    ct = threading.Thread(target=consumer)
    for p in producers:
        p.start()
    ct.start()

    for p in producers:
        p.join()
    q.put(None)  # sentinel after all producers done
    ct.join()

    counts = {}
    for pid, _ in results:
        counts[pid] = counts.get(pid, 0) + 1

    for pid in range(3):
        assert counts.get(pid, 0) == 10, (
            f"Producer {pid} contributed {counts.get(pid, 0)}, expected 10"
        )
    print(f"[Solution 2] producer counts: {counts}")
    return counts


def solution_3_poison_pill():
    q = queue.Queue()
    results = []
    results_lock = threading.Lock()

    def producer():
        for i in range(20):
            q.put(i)
        for _ in range(2):
            q.put(POISON_PILL)

    def consumer():
        while True:
            item = q.get()
            if item == POISON_PILL:
                break
            with results_lock:
                results.append(item)

    pt = threading.Thread(target=producer)
    consumers = [threading.Thread(target=consumer) for _ in range(2)]
    pt.start()
    for c in consumers:
        c.start()
    pt.join()
    for c in consumers:
        c.join()

    assert len(results) == 20, f"Expected 20 items, got {len(results)}"
    print(f"[Solution 3] total items consumed (excl. pills): {len(results)}")
    return len(results)


def solution_4_priority_queue():
    pq = queue.PriorityQueue()
    consumed_order = []

    priorities = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3]

    def producer():
        for idx, pri in enumerate(priorities):
            pq.put((pri, f"item_{idx}"))
        pq.put((float('inf'), None))

    def consumer():
        while True:
            pri, data = pq.get()
            if data is None:
                break
            consumed_order.append(data)

    pt = threading.Thread(target=producer)
    ct = threading.Thread(target=consumer)
    pt.start()
    # Let producer finish first so all items compete on priority
    pt.join()
    ct.start()
    ct.join()

    print(f"[Solution 4] consumption order: {consumed_order}")
    return consumed_order


# ===================================================================
# Main
# ===================================================================

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_multi_producer_multi_consumer_poison():
    """
    Implement a multi-producer, multi-consumer system with poison pill shutdown.

    Setup:
      - Use queue.Queue(maxsize=10) as the shared buffer.
      - 3 producer threads, each producing 10 items (ints 0..9 tagged with
        the producer id, e.g., (pid, seq)).
      - 2 consumer threads, each consuming until they receive a poison pill.

    Shutdown protocol:
      - After ALL producers finish, the main thread puts exactly 2 poison
        pills (one per consumer) onto the queue. Use the sentinel value None.
      - Each consumer loops: get an item; if it is None, break; otherwise
        append the item to a shared results list (protected by a Lock).

    Assertions:
      - Total items consumed (excluding pills) == 30.
      - Each producer contributed exactly 10 items.

    Hint: See Day 11, Section 3 (Poison pills) -- the key insight is that
    you need exactly one poison pill PER consumer thread to guarantee each
    one gets the shutdown signal.
    """
    import threading
    import queue as queue_module

    q = queue_module.Queue(maxsize=10)
    results = []
    results_lock = threading.Lock()

    POISON = None
    NUM_PRODUCERS = 3
    NUM_CONSUMERS = 2
    ITEMS_PER_PRODUCER = 10

    def producer(pid):
        for seq in range(ITEMS_PER_PRODUCER):
            # TODO: Put (pid, seq) onto the queue
            pass  # Replace with your implementation

    def consumer():
        while True:
            # TODO: Get an item from the queue
            # TODO: If it is POISON (None), break
            # TODO: Otherwise, append it to results (with results_lock)
            pass  # Replace with your implementation

    # Start producers
    producers = [threading.Thread(target=producer, args=(pid,))
                 for pid in range(NUM_PRODUCERS)]
    for p in producers:
        p.start()

    # Start consumers
    consumers = [threading.Thread(target=consumer)
                 for _ in range(NUM_CONSUMERS)]
    for c in consumers:
        c.start()

    # Wait for all producers to finish
    for p in producers:
        p.join()

    # TODO: Put one poison pill per consumer onto the queue
    # for _ in range(NUM_CONSUMERS):
    #     q.put(???)

    # Wait for all consumers to finish
    for c in consumers:
        c.join()

    # Verify
    assert len(results) == 30, f"Expected 30 items, got {len(results)}"

    counts = {}
    for pid, _ in results:
        counts[pid] = counts.get(pid, 0) + 1
    for pid in range(NUM_PRODUCERS):
        assert counts.get(pid, 0) == ITEMS_PER_PRODUCER, (
            f"Producer {pid} contributed {counts.get(pid, 0)}, "
            f"expected {ITEMS_PER_PRODUCER}"
        )

    print(f"PASSED: {len(results)} items consumed, counts per producer: {counts}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║              STOP — CODING-EXERCISE SOLUTIONS BELOW              ║
# ║   Try the coding exercises above before scrolling past here.     ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_multi_producer_multi_consumer_poison():
    q = queue.Queue(maxsize=10)
    results = []
    results_lock = threading.Lock()

    POISON = None
    NUM_PRODUCERS = 3
    NUM_CONSUMERS = 2
    ITEMS_PER_PRODUCER = 10

    def producer(pid):
        for seq in range(ITEMS_PER_PRODUCER):
            q.put((pid, seq))

    def consumer():
        while True:
            item = q.get()
            if item is POISON:
                break
            with results_lock:
                results.append(item)

    # Start producers
    producers = [threading.Thread(target=producer, args=(pid,))
                 for pid in range(NUM_PRODUCERS)]
    for p in producers:
        p.start()

    # Start consumers
    consumers = [threading.Thread(target=consumer)
                 for _ in range(NUM_CONSUMERS)]
    for c in consumers:
        c.start()

    # Wait for all producers to finish
    for p in producers:
        p.join()

    # One poison pill per consumer, placed only after all items are queued.
    for _ in range(NUM_CONSUMERS):
        q.put(POISON)

    # Wait for all consumers to finish
    for c in consumers:
        c.join()

    # Verify
    assert len(results) == 30, f"Expected 30 items, got {len(results)}"

    counts = {}
    for pid, _ in results:
        counts[pid] = counts.get(pid, 0) + 1
    for pid in range(NUM_PRODUCERS):
        assert counts.get(pid, 0) == ITEMS_PER_PRODUCER, (
            f"Producer {pid} contributed {counts.get(pid, 0)}, "
            f"expected {ITEMS_PER_PRODUCER}"
        )

    print(f"PASSED: {len(results)} items consumed, counts per producer: {counts}")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 8-9 Exercises -- Producer-Consumer")
    print("=" * 60)

    print("\n--- Solution 1: Single Producer-Consumer ---")
    solution_1_single_producer_consumer()

    print("\n--- Solution 2: Multiple Producers ---")
    solution_2_multiple_producers()

    print("\n--- Solution 3: Poison Pill Shutdown ---")
    solution_3_poison_pill()

    print("\n--- Solution 4: Priority Queue ---")
    solution_4_priority_queue()

    print("\n" + "=" * 60)
    print("CODING EXERCISES")
    print("=" * 60)
    print("Uncomment to run:")
    print("  coding_exercise_1_multi_producer_multi_consumer_poison()")
    # coding_exercise_1_multi_producer_multi_consumer_poison()
    print("\n--- Coding Exercise 1: Multi-Producer Multi-Consumer Poison ---")
    solution_coding_exercise_1_multi_producer_multi_consumer_poison()

    print("\nAll solutions passed.")
