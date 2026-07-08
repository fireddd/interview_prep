"""
Day 11: The Producer-Consumer Problem
========================================

Topics Covered:
    1. The problem statement (bounded buffer)
    2. Why naive implementations break
    3. Solution with Lock + Condition Variable
    4. Solution with queue.Queue (built-in thread-safe)
    5. Multiple producers, multiple consumers
    6. Poison pill pattern for shutdown
    7. Back-pressure when buffer is full

=============================================================================
1. THE PROBLEM STATEMENT (BOUNDED BUFFER)
=============================================================================

    Producer-Consumer is the canonical concurrency coordination problem.

    Setup:
      - One or more PRODUCER threads generate data items.
      - One or more CONSUMER threads process those items.
      - A shared BUFFER sits between them (finite capacity).

    ASCII diagram:

        Producer-0 --\                          /--> Consumer-0
        Producer-1 ---+--> [ BOUNDED BUFFER ] --+
        Producer-2 --/     capacity = N         \--> Consumer-1

    The buffer decouples production speed from consumption speed. But it
    introduces two coordination problems:

      - Consumer must WAIT when the buffer is empty (nothing to consume).
      - Producer must WAIT when the buffer is full (back-pressure).

    Without proper synchronization, both problems lead to data corruption,
    lost items, or deadlocks.

=============================================================================
2. WHY NAIVE IMPLEMENTATIONS BREAK
=============================================================================

    A naive approach uses a plain list as the buffer with no locking:

        buffer = []

        # Producer:                    # Consumer:
        buffer.append(item)            item = buffer.pop(0)

    Race conditions:
      - Two producers call append() simultaneously: one item may be lost
        or the internal list structure may be corrupted.
      - A consumer calls pop(0) on an empty list: IndexError.
      - A producer checks len(buffer) < MAX, but before it appends,
        another producer fills the last slot: buffer overflows.

    Even with a Lock protecting the list, consumers must busy-wait
    (spin in a loop checking if items are available), which wastes CPU:

        while True:
            with lock:
                if buffer:
                    item = buffer.pop(0)
                    break
            # spin... spin... spin...

=============================================================================
3. SOLUTION WITH LOCK + CONDITION VARIABLE
=============================================================================

    A Condition variable eliminates busy-waiting. Threads sleep until
    the condition they care about becomes true:

        cv = threading.Condition()
        buffer = []

        # Producer:
        with cv:
            while len(buffer) >= MAX_SIZE:
                cv.wait()           # sleep until consumer removes an item
            buffer.append(item)
            cv.notify()             # wake a sleeping consumer

        # Consumer:
        with cv:
            while len(buffer) == 0:
                cv.wait()           # sleep until producer adds an item
            item = buffer.pop(0)
            cv.notify()             # wake a sleeping producer

    Key rules:
      - Always use WHILE, never IF, before wait() (spurious wakeups).
      - notify() wakes ONE waiter; notify_all() wakes ALL.
      - The Condition's underlying lock protects the buffer.

=============================================================================
4. SOLUTION WITH queue.Queue (BUILT-IN THREAD-SAFE)
=============================================================================

    Python's queue.Queue handles all the locking internally:

        import queue
        q = queue.Queue(maxsize=10)

        # Producer:
        q.put(item)          # blocks if full

        # Consumer:
        item = q.get()        # blocks if empty
        q.task_done()         # signal that processing is complete

    queue.Queue is the RIGHT choice for most real-world Python code.
    Understanding the Condition-based solution helps you reason about
    what Queue does under the hood, and prepares you for languages
    that lack a built-in thread-safe queue.

=============================================================================
5. MULTIPLE PRODUCERS, MULTIPLE CONSUMERS
=============================================================================

    The same patterns scale to M producers and N consumers. Each thread
    independently puts/gets from the shared buffer. The synchronization
    primitives handle contention automatically.

    Tuning knobs:
      - Buffer size: larger buffers absorb bursts, smaller buffers limit
        memory and latency.
      - Producer/consumer ratio: match to workload characteristics.

=============================================================================
6. POISON PILL PATTERN FOR SHUTDOWN
=============================================================================

    Problem: how does a consumer know when to stop?

    Solution: the producer sends a special SENTINEL value (the "poison pill")
    through the buffer. When a consumer reads it, it shuts down.

        POISON_PILL = None   # or a unique sentinel object

        # Producer (when done):
        for _ in range(num_consumers):
            q.put(POISON_PILL)

        # Consumer:
        while True:
            item = q.get()
            if item is POISON_PILL:
                break
            process(item)

    One poison pill per consumer. If you have 3 consumers, send 3 pills.

=============================================================================
7. BACK-PRESSURE WHEN BUFFER IS FULL
=============================================================================

    Back-pressure means slowing down producers when consumers cannot keep up.
    A bounded buffer provides natural back-pressure:

      - queue.Queue(maxsize=N): put() blocks when N items are buffered.
      - The producer is forced to wait, reducing its effective rate.

    Without back-pressure, a fast producer can exhaust memory by growing
    an unbounded buffer forever. Always set maxsize in production code.

    put(item, timeout=5) raises queue.Full if the buffer does not drain
    within 5 seconds -- useful for detecting stuck consumers.

    INTERVIEW: "Design a thread-safe producer-consumer queue." → Use a
    bounded buffer protected by a lock with two condition variables:
    not_full (producer waits when buffer is at capacity) and not_empty
    (consumer waits when buffer is empty). Producers append and notify
    not_empty; consumers pop and notify not_full. Always use while-loops
    around wait() to handle spurious wakeups. In Python, queue.Queue
    encapsulates this pattern.

    INTERVIEW: "What happens when the buffer is full?" → The producer
    blocks on the not_full condition variable, providing natural
    back-pressure. This prevents unbounded memory growth. Without
    back-pressure, a fast producer can exhaust memory. Use put(timeout=N)
    to detect stuck consumers instead of blocking forever.
"""

import threading
import time
import random
import queue


# =============================================================================
# DEMO 1: Naive Broken Producer-Consumer (Race Condition)
# =============================================================================

def demo_naive_broken():
    """Show a producer-consumer with no synchronization -- data is lost."""
    print("=" * 60)
    print("DEMO 1: NAIVE BROKEN PRODUCER-CONSUMER")
    print("=" * 60)

    buffer = []
    TOTAL_ITEMS = 200
    produced_count = [0]
    consumed_count = [0]

    def producer():
        for i in range(TOTAL_ITEMS):
            # No lock -- two threads may interleave list operations
            buffer.append(i)
            produced_count[0] += 1

    def consumer():
        failures = 0
        while consumed_count[0] < TOTAL_ITEMS:
            try:
                if buffer:
                    # Race: another thread may pop between the check and pop
                    _item = buffer.pop(0)
                    consumed_count[0] += 1
                else:
                    failures += 1
                    if failures > 50000:
                        break  # avoid infinite spin
            except IndexError:
                # pop(0) on empty list -- classic race condition
                failures += 1

    print(f"  Producing {TOTAL_ITEMS} items with NO synchronization...\n")

    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)

    t_cons.start()
    t_prod.start()
    t_prod.join()
    t_cons.join()

    items_lost = TOTAL_ITEMS - consumed_count[0]
    print(f"    Produced: {produced_count[0]}")
    print(f"    Consumed: {consumed_count[0]}")
    print(f"    Items remaining in buffer: {len(buffer)}")
    if items_lost > 0 or len(buffer) > 0:
        print(f"    ** PROBLEM: {items_lost} items lost or stuck in buffer!")
    else:
        print(f"    (Got lucky this run -- race conditions are non-deterministic.)")
    print(f"    The consumer also had to busy-wait, burning CPU cycles.\n")
    print(f"  Lesson: a plain list with no locking is NOT safe for concurrent")
    print(f"  access. Even if it appears to work, data loss is lurking.\n")


# =============================================================================
# DEMO 2: Condition Variable Solution (Correct)
# =============================================================================

def demo_condition_variable_solution():
    """Fix the producer-consumer with a Condition variable and bounded buffer."""
    print("=" * 60)
    print("DEMO 2: CONDITION VARIABLE SOLUTION")
    print("=" * 60)

    MAX_SIZE = 5
    buffer = []
    cv = threading.Condition()
    TOTAL_ITEMS = 20
    produced = []
    consumed = []

    def producer():
        for i in range(TOTAL_ITEMS):
            with cv:
                while len(buffer) >= MAX_SIZE:
                    # Buffer full -- wait for consumer to drain
                    cv.wait()
                item = f"item-{i}"
                buffer.append(item)
                produced.append(item)
                print(f"    [Producer] put {item:>8}  | buffer size: {len(buffer)}/{MAX_SIZE}")
                cv.notify()  # wake a waiting consumer
            time.sleep(random.uniform(0.01, 0.03))

    def consumer():
        while True:
            with cv:
                while len(buffer) == 0:
                    # Buffer empty -- wait for producer
                    cv.wait()
                item = buffer.pop(0)
                consumed.append(item)
                remaining = len(buffer)
                cv.notify()  # wake the producer if it was blocked on full
            print(f"    [Consumer] got {item:>8}  | buffer size: {remaining}/{MAX_SIZE}")

            if len(consumed) >= TOTAL_ITEMS:
                break
            time.sleep(random.uniform(0.02, 0.05))

    print(f"  Bounded buffer capacity: {MAX_SIZE} | Items to produce: {TOTAL_ITEMS}\n")

    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)
    t_cons.start()
    t_prod.start()
    t_prod.join()
    t_cons.join()

    print(f"\n    Produced: {len(produced)} items")
    print(f"    Consumed: {len(consumed)} items")
    print(f"    Buffer empty: {len(buffer) == 0}")
    print(f"    All items accounted for: {produced == consumed}")
    print(f"\n  No busy-waiting: threads slept efficiently via cv.wait().\n")


# =============================================================================
# DEMO 3: queue.Queue Solution (Pythonic)
# =============================================================================

def demo_queue_solution():
    """Simplify with queue.Queue -- the right tool for the job."""
    print("=" * 60)
    print("DEMO 3: queue.Queue SOLUTION (PYTHONIC)")
    print("=" * 60)

    MAX_SIZE = 5
    TOTAL_ITEMS = 15
    q = queue.Queue(maxsize=MAX_SIZE)
    consumed = []
    consumed_lock = threading.Lock()

    def producer():
        for i in range(TOTAL_ITEMS):
            item = f"task-{i}"
            q.put(item)  # blocks automatically if queue is full
            print(f"    [Producer] put {item:>8}  | queue size: ~{q.qsize()}/{MAX_SIZE}")
            time.sleep(random.uniform(0.01, 0.03))
        # Signal completion with a sentinel
        q.put(None)

    def consumer():
        while True:
            item = q.get()  # blocks automatically if queue is empty
            if item is None:
                q.task_done()
                break
            with consumed_lock:
                consumed.append(item)
            print(f"    [Consumer] got {item:>8}  | queue size: ~{q.qsize()}/{MAX_SIZE}")
            q.task_done()
            time.sleep(random.uniform(0.02, 0.05))

    print(f"  queue.Queue(maxsize={MAX_SIZE}) | {TOTAL_ITEMS} items\n")

    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)
    t_cons.start()
    t_prod.start()
    t_prod.join()
    t_cons.join()

    print(f"\n    Consumed {len(consumed)} items")
    print(f"    Queue empty: {q.empty()}")
    print(f"\n  queue.Queue handles all locking, blocking, and notification")
    print(f"  internally. This is the preferred approach in Python.\n")


# =============================================================================
# DEMO 4: Multiple Producers, Multiple Consumers
# =============================================================================

def demo_multiple_producers_consumers():
    """3 producers, 2 consumers sharing one bounded queue."""
    print("=" * 60)
    print("DEMO 4: MULTIPLE PRODUCERS, MULTIPLE CONSUMERS")
    print("=" * 60)

    NUM_PRODUCERS = 3
    NUM_CONSUMERS = 2
    ITEMS_PER_PRODUCER = 6
    MAX_SIZE = 4

    q = queue.Queue(maxsize=MAX_SIZE)
    produced_by = {i: 0 for i in range(NUM_PRODUCERS)}
    consumed_by = {i: 0 for i in range(NUM_CONSUMERS)}
    stats_lock = threading.Lock()

    def producer(pid):
        for i in range(ITEMS_PER_PRODUCER):
            item = f"P{pid}-item{i}"
            q.put(item)  # blocks if buffer full (back-pressure)
            with stats_lock:
                produced_by[pid] += 1
            print(f"    [Producer-{pid}] put {item:>12}  | qsize: ~{q.qsize()}")
            time.sleep(random.uniform(0.01, 0.04))

    def consumer(cid):
        while True:
            try:
                item = q.get(timeout=0.5)
            except queue.Empty:
                # No more items and producers are done
                break
            with stats_lock:
                consumed_by[cid] += 1
            print(f"    [Consumer-{cid}] got {item:>12}")
            q.task_done()
            time.sleep(random.uniform(0.02, 0.06))

    total_items = NUM_PRODUCERS * ITEMS_PER_PRODUCER
    print(f"  {NUM_PRODUCERS} producers x {ITEMS_PER_PRODUCER} items = {total_items} total")
    print(f"  {NUM_CONSUMERS} consumers | buffer size: {MAX_SIZE}\n")

    producers = []
    consumers = []
    for i in range(NUM_PRODUCERS):
        t = threading.Thread(target=producer, args=(i,), name=f"Producer-{i}")
        producers.append(t)
    for i in range(NUM_CONSUMERS):
        t = threading.Thread(target=consumer, args=(i,), name=f"Consumer-{i}")
        consumers.append(t)

    for t in consumers + producers:
        t.start()
    for t in producers:
        t.join()
    for t in consumers:
        t.join()

    total_produced = sum(produced_by.values())
    total_consumed = sum(consumed_by.values())

    print(f"\n    Production breakdown: {dict(produced_by)}")
    print(f"    Consumption breakdown: {dict(consumed_by)}")
    print(f"    Total produced: {total_produced} | Total consumed: {total_consumed}")
    print(f"    All items processed: {total_produced == total_consumed}")
    print(f"\n  Work was distributed across consumers automatically.")
    print(f"  Back-pressure kicked in when the buffer filled to {MAX_SIZE}.\n")


# =============================================================================
# DEMO 5: Poison Pill Shutdown
# =============================================================================

def demo_poison_pill_shutdown():
    """Graceful shutdown using sentinel values."""
    print("=" * 60)
    print("DEMO 5: POISON PILL GRACEFUL SHUTDOWN")
    print("=" * 60)

    POISON_PILL = object()  # unique sentinel -- cannot collide with real data
    NUM_CONSUMERS = 3
    ITEMS_TO_PRODUCE = 12

    q = queue.Queue(maxsize=5)
    shutdown_order = []
    order_lock = threading.Lock()

    def producer():
        for i in range(ITEMS_TO_PRODUCE):
            item = f"work-{i}"
            q.put(item)
            print(f"    [Producer]    put {item}")
            time.sleep(random.uniform(0.01, 0.03))

        # Send one poison pill PER consumer
        print(f"\n    [Producer]    work done -- sending {NUM_CONSUMERS} poison pills...")
        for _ in range(NUM_CONSUMERS):
            q.put(POISON_PILL)
        print(f"    [Producer]    all pills sent, exiting.\n")

    def consumer(cid):
        items_processed = 0
        while True:
            item = q.get()
            if item is POISON_PILL:
                with order_lock:
                    shutdown_order.append(cid)
                print(f"    [Consumer-{cid}] received poison pill -- shutting down "
                      f"(processed {items_processed} items)")
                q.task_done()
                return
            items_processed += 1
            q.task_done()
            time.sleep(random.uniform(0.02, 0.05))

    print(f"  {ITEMS_TO_PRODUCE} items, {NUM_CONSUMERS} consumers, poison pill shutdown\n")

    t_prod = threading.Thread(target=producer)
    consumers = []
    for i in range(NUM_CONSUMERS):
        t = threading.Thread(target=consumer, args=(i,))
        consumers.append(t)

    for t in consumers:
        t.start()
    t_prod.start()

    t_prod.join()
    for t in consumers:
        t.join()

    print(f"\n    Shutdown order: Consumer-{', Consumer-'.join(str(c) for c in shutdown_order)}")
    print(f"    All {NUM_CONSUMERS} consumers exited cleanly.")
    print(f"    Queue empty: {q.empty()}")
    print(f"\n  Poison pills guarantee every consumer sees the shutdown signal.")
    print(f"  Send exactly one pill per consumer to avoid leaving any behind.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 11: THE PRODUCER-CONSUMER PROBLEM")
    print("=" * 60 + "\n")

    demo_naive_broken()
    demo_condition_variable_solution()
    demo_queue_solution()
    demo_multiple_producers_consumers()
    demo_poison_pill_shutdown()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Producer-Consumer decouples data production from consumption
       using a shared bounded buffer. Both sides must coordinate
       on empty and full conditions.

    2. A plain list with no locking is UNSAFE. Even if it seems to
       work, race conditions cause lost items and IndexError crashes.

    3. Lock + Condition Variable is the fundamental solution:
       - Producers wait when the buffer is full.
       - Consumers wait when the buffer is empty.
       - notify() wakes the other side. Always use while-loops.

    4. queue.Queue is the Pythonic solution. It handles locking,
       blocking on empty/full, and back-pressure internally.
       Use it in production code.

    5. Multiple producers and consumers share a single queue.
       Work is distributed automatically -- no manual dispatching.

    6. Poison pills (sentinel values) provide graceful shutdown.
       Send one pill per consumer so every consumer sees the signal.

    7. Always set maxsize on your queue to enforce back-pressure.
       Without it, a fast producer can exhaust memory. Use
       put(timeout=N) to detect stuck consumers.

    Next: Day 10-11 -- The Readers-Writers Problem.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — queue — the thread-safe FIFO with built-in blocking and
#   back-pressure for producer-consumer —
#   https://docs.python.org/3/library/queue.html
# - Allen Downey — 'The Little Book of Semaphores' — the producer-consumer /
#   bounded-buffer problem from first principles —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
