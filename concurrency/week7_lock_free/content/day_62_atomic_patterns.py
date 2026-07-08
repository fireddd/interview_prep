"""
Day 62: Atomic Patterns and SimpleQueue
========================================

Topics Covered:
    GIL-atomic ops, queue.SimpleQueue, immutable data

1. What Does "Atomic" Mean Under the GIL?
-------------------------------------------
Python's GIL ensures only one thread executes bytecodes at a time.
Operations that compile to a SINGLE bytecode are effectively atomic.

    GIL-atomic (single bytecode):
        L.append(item)    # LIST_APPEND
        d[key] = val      # STORE_SUBSCR

    NOT atomic (multiple bytecodes):
        x = x + 1         # LOAD, LOAD, ADD, STORE

    +--------------------------------------------------+
    |  Thread A              Thread B                   |
    |  LOAD x  (gets 5)                                 |
    |                        LOAD x  (also gets 5)      |
    |  ADD 1   (6)                                      |
    |                        ADD 1   (6)                 |
    |  STORE x (x=6)                                    |
    |                        STORE x (x=6)  LOST UPDATE |
    +--------------------------------------------------+

2. queue.SimpleQueue -- Lightweight Thread-Safe Queue
------------------------------------------------------
Unbounded FIFO with a fast C implementation. No maxsize, no
task_done/join -- simpler and faster than queue.Queue.

    Producer Thread           SimpleQueue           Consumer Thread
    +--------------+     +------------------+     +--------------+
    | put(item)    | --> | [A] [B] [C] [D]  | --> | get()        |
    +--------------+     +------------------+     +--------------+

3. Immutable Data as a Concurrency Pattern
-------------------------------------------
If data never changes, no synchronization is needed.

    +-------------------+-------------------+
    |   Mutable types   | Immutable types   |
    +-------------------+-------------------+
    |   list, dict, set | tuple, frozenset  |
    |   bytearray       | str, bytes, int   |
    +-------------------+-------------------+

    Strategy: build data, freeze into tuple/namedtuple, then share.

4. The "Snapshot and Replace" Pattern
--------------------------------------
Keep shared state as a single immutable reference. To update, build
a NEW immutable object and do a single atomic assignment.

    +----------+     +----------+     +----------+
    | state v1 | --> | state v2 | --> | state v3 |
    +----------+     +----------+     +----------+
         ^                ^                ^
      readers          readers          readers

    No reader sees a half-built state because the reference swap
    is atomic and the object itself is immutable.

5. When GIL-Atomicity Is NOT Enough
-------------------------------------
    - GIL is a CPython detail, not a language spec.
    - Jython, IronPython, PyPy have no GIL.
    - Free-threaded CPython (PEP 703) may remove the GIL.
    - Compound operations (check-then-act) are never atomic.

    Rule: use Lock for correctness, SimpleQueue for messaging,
    immutable snapshots for read-heavy state.

    INTERVIEW: "What operations are atomic under the GIL?" -->
    Single-bytecode operations like L.append(x), d[k] = v, and reading
    a variable are effectively atomic under CPython's GIL because the
    GIL only releases between bytecodes.  Compound operations like
    `x = x + 1` (LOAD, ADD, STORE) are NOT atomic -- the GIL can
    release between them.  But GIL atomicity is a CPython implementation
    detail, not a language guarantee.  Free-threaded Python (PEP 703)
    may remove it entirely, so always use proper synchronization.

    INTERVIEW: "Explain the snapshot-and-replace concurrency pattern." -->
    Keep shared state as a single immutable reference (tuple, frozenset,
    namedtuple).  Readers just read the reference -- always consistent,
    no lock needed.  Writers build a NEW immutable object and do a single
    atomic reference assignment (`self.state = new_state`).  No reader
    ever sees a half-built state because the swap is atomic and the old
    object stays valid until GC collects it.  This is ideal for read-heavy
    workloads like configuration or market data snapshots.
"""

import threading
import time
import queue
from collections import namedtuple, Counter


# ---------------------------------------------------------------------------
# DEMO 1: GIL-Atomic vs Non-Atomic Operations
# ---------------------------------------------------------------------------
def demo_gil_atomic_vs_nonatomic():
    """Show that x += 1 is NOT atomic (lost updates),
    while list.append() is effectively atomic under CPython."""
    print("=" * 60)
    print("DEMO: GIL-Atomic vs Non-Atomic Operations")
    print("=" * 60)

    # Part A: Non-atomic increment
    counter = {"value": 0}
    iterations = 100_000

    def increment_unsafe():
        for _ in range(iterations):
            counter["value"] += 1  # NOT atomic: LOAD, ADD, STORE

    threads = [threading.Thread(target=increment_unsafe) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    expected = iterations * 4
    actual = counter["value"]
    lost = expected - actual
    print(f"\n  [Non-atomic x += 1]")
    print(f"    Expected: {expected}  Actual: {actual}  Lost: {lost}")
    if lost > 0:
        print(f"    --> Race condition confirmed!")
    else:
        print(f"    --> Got lucky this run, but the race still exists.")

    # Part B: Atomic list.append()
    results = []

    def append_safe(tid):
        for i in range(1000):
            results.append((tid, i))  # single bytecode in CPython

    threads = [threading.Thread(target=append_safe, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  [Atomic list.append()]")
    print(f"    Expected: 4000  Actual: {len(results)}  "
          f"All present: {len(results) == 4000}\n")


# ---------------------------------------------------------------------------
# DEMO 2: SimpleQueue for Producer-Consumer
# ---------------------------------------------------------------------------
def demo_simplequeue_producer_consumer():
    """Demonstrate SimpleQueue as a safe channel between producer
    and consumer threads with no external locking."""
    print("=" * 60)
    print("DEMO: SimpleQueue Producer-Consumer Pipeline")
    print("=" * 60)

    sq = queue.SimpleQueue()
    consumed = []
    num_items, num_producers, num_consumers = 20, 3, 2
    sentinel = None

    def producer(pid):
        for i in range(num_items):
            sq.put(f"P{pid}-item{i:02d}")
            time.sleep(0.001)

    def consumer(cid):
        while True:
            item = sq.get()
            if item is sentinel:
                break
            consumed.append((cid, item))

    producers = [threading.Thread(target=producer, args=(p,)) for p in range(num_producers)]
    consumers = [threading.Thread(target=consumer, args=(c,)) for c in range(num_consumers)]

    start = time.perf_counter()
    for t in consumers + producers:
        t.start()
    for t in producers:
        t.join()
    for _ in range(num_consumers):
        sq.put(sentinel)
    for t in consumers:
        t.join()
    elapsed = time.perf_counter() - start

    total = num_producers * num_items
    print(f"\n  {num_producers} producers x {num_items} items = {total} total")
    print(f"  Consumed: {len(consumed)}  Queue empty: {sq.empty()}")
    dist = Counter(cid for cid, _ in consumed)
    print(f"  Load distribution: {dict(dist)}")
    print(f"  Elapsed: {elapsed:.4f}s\n")


# ---------------------------------------------------------------------------
# DEMO 3: Immutable Snapshots for Safe Shared State
# ---------------------------------------------------------------------------
def demo_immutable_snapshot():
    """Use namedtuples (immutable) as shared state, swapping references
    atomically to avoid locks for readers."""
    print("=" * 60)
    print("DEMO: Immutable Snapshot Pattern")
    print("=" * 60)

    ServerStatus = namedtuple("ServerStatus", ["cpu", "memory", "connections"])
    state = {"current": ServerStatus(cpu=0.0, memory=0.0, connections=0)}
    update_count = {"n": 0}
    read_log = []
    stop = threading.Event()

    def writer():
        import random
        while not stop.is_set():
            new_status = ServerStatus(
                cpu=random.uniform(10, 90),
                memory=random.uniform(30, 80),
                connections=random.randint(50, 500),
            )
            state["current"] = new_status  # atomic reference swap
            update_count["n"] += 1
            time.sleep(0.005)

    def reader(rid):
        while not stop.is_set():
            snapshot = state["current"]  # atomic read
            read_log.append((rid, snapshot.cpu, snapshot.connections))
            time.sleep(0.003)

    writer_t = threading.Thread(target=writer)
    readers = [threading.Thread(target=reader, args=(r,)) for r in range(3)]
    for t in readers + [writer_t]:
        t.start()

    time.sleep(0.2)
    stop.set()
    for t in readers + [writer_t]:
        t.join()

    final = state["current"]
    print(f"\n  Writer updates: {update_count['n']}")
    print(f"  Reader reads:   {len(read_log)}")
    print(f"  Final: cpu={final.cpu:.1f}%, mem={final.memory:.1f}%, "
          f"conns={final.connections}")

    bad = sum(1 for _, cpu, c in read_log
              if not (0 <= cpu <= 100 and 0 <= c <= 1000))
    print(f"  Inconsistent reads: {bad}  All consistent: {bad == 0}\n")


# ---------------------------------------------------------------------------
# DEMO 4: Lock-Based vs SimpleQueue Accumulation
# ---------------------------------------------------------------------------
def demo_lock_vs_simplequeue():
    """Compare a lock-protected counter with SimpleQueue-based
    accumulation to show the queue avoids explicit locking."""
    print("=" * 60)
    print("DEMO: Lock-Based vs SimpleQueue Accumulation")
    print("=" * 60)

    num_threads, num_ops = 4, 50_000

    # Approach A: Lock-protected counter
    lock = threading.Lock()
    lock_counter = {"value": 0}

    def locked_increment():
        for _ in range(num_ops):
            with lock:
                lock_counter["value"] += 1

    start = time.perf_counter()
    threads = [threading.Thread(target=locked_increment) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lock_time = time.perf_counter() - start

    # Approach B: SimpleQueue accumulation
    sq = queue.SimpleQueue()

    def queue_increment():
        for _ in range(num_ops):
            sq.put(1)

    start = time.perf_counter()
    threads = [threading.Thread(target=queue_increment) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    queue_total = 0
    while not sq.empty():
        queue_total += sq.get()
    queue_time = time.perf_counter() - start

    expected = num_threads * num_ops
    print(f"\n  {num_threads} threads x {num_ops} ops = {expected} expected")
    print(f"\n  [Lock-based]  Result: {lock_counter['value']}  "
          f"Correct: {lock_counter['value'] == expected}  Time: {lock_time:.4f}s")
    print(f"  [SimpleQueue] Result: {queue_total}  "
          f"Correct: {queue_total == expected}  Time: {queue_time:.4f}s")
    print(f"\n  SimpleQueue trades memory for simplicity. Best for")
    print(f"  message-passing, not raw counting.\n")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  DAY 62: ATOMIC PATTERNS AND SIMPLEQUEUE")
    print("*" * 60)
    print()

    demo_gil_atomic_vs_nonatomic()
    demo_simplequeue_producer_consumer()
    demo_immutable_snapshot()
    demo_lock_vs_simplequeue()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. GIL-atomicity is a CPython detail, not a language guarantee.
     Never rely on it for correctness.

  2. x += 1 is NOT atomic -- it compiles to multiple bytecodes
     and causes lost-update race conditions.

  3. queue.SimpleQueue is a fast, unbounded, thread-safe FIFO
     that needs no external locking for producer-consumer.

  4. Immutable objects (tuples, namedtuples, frozensets) can be
     shared freely across threads without synchronization.

  5. The "snapshot and replace" pattern combines immutable data
     with atomic reference swaps for lock-free read-heavy state.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python FAQ, "What kinds of global value mutation are thread-safe?" —
#   exactly which CPython operations the GIL makes atomic, and why you must
#   not rely on it for correctness —
#   https://docs.python.org/3/faq/library.html#what-kinds-of-global-value-mutation-are-thread-safe
# - Jeff Preshing, "Atomic vs. Non-Atomic Operations" — what 'atomic' really
#   means at the hardware level and why x += 1 is a read-modify-write race —
#   https://preshing.com/20130618/atomic-vs-non-atomic-operations/
# =============================================================================
