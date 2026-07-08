"""
Day 53: Inter-Process Communication

=============================================================================
THEORY
=============================================================================

Processes have separate memory spaces, so they cannot share variables
directly like threads can. They need explicit IPC mechanisms to exchange
data. Python's multiprocessing module provides four primary IPC tools:

1. QUEUE (multiprocessing.Queue)
   - Process-safe FIFO queue built on pipes and locks.
   - Items must be picklable. Supports put(), get(), get_nowait().
   - Best for: producer-consumer patterns, distributing work items.

2. PIPE (multiprocessing.Pipe)
   - Returns two Connection objects: (parent_conn, child_conn).
   - Duplex by default (both ends can send/recv). Use duplex=False
     for one-way communication.
   - Lower overhead than Queue but connects exactly two endpoints.
   - Warning: a single Pipe end is NOT safe for concurrent access.

3. VALUE / ARRAY (multiprocessing.Value, multiprocessing.Array)
   - Shared memory backed by ctypes ('i' for int, 'd' for double, etc.).
   - Value wraps a single scalar; Array wraps a fixed-length typed array.
   - Both have a built-in Lock via .get_lock() for safe mutation.
   - Best for: shared counters, accumulators, small fixed-size buffers.

4. MANAGER (multiprocessing.Manager)
   - Spawns a server process hosting Python objects (dict, list, etc.)
     and exposes them via proxy objects.
   - Any process with a proxy can read/write transparently; mutations
     are forwarded to the server and serialized automatically.
   - Best for: complex mutable structures across many processes.
   - Trade-off: every operation is an IPC round-trip, so it is slower
     than shared memory or Queue.

CHOOSING THE RIGHT MECHANISM
   Stream of work items          -> Queue
   Two-process request/response  -> Pipe
   Shared counter / small buffer -> Value / Array
   Shared dict / list / complex  -> Manager

    INTERVIEW: "What IPC mechanisms exist in Python and when do you use each?" -->
    Queue for producer-consumer streams (picklable items, many-to-many).
    Pipe for fast two-endpoint request/response (lower overhead than Queue
    but only connects two processes; not safe for concurrent access on one
    end without a lock).  Value/Array for shared counters or small numeric
    buffers (ctypes-backed shared memory with a built-in lock).  Manager
    for complex shared state (dict, list) -- it spawns a server process
    and proxies every operation over IPC, so it is the slowest but most
    flexible option.

    INTERVIEW: "Why can't you share a regular Python variable between processes?" -->
    Each process has its own virtual address space.  When you fork, the
    child gets a copy-on-write clone of the parent's memory, but any
    mutation creates a private copy.  To share state you must use an
    explicit mechanism that lives outside any single process's memory:
    OS-level shared memory (Value, Array, SharedMemory), pipes, sockets,
    or a manager proxy server.
=============================================================================
"""

import time
import os
from multiprocessing import Process, Queue, Pipe, Value, Array, Manager


# ---------------------------------------------------------------------------
# Demo 1: Queue-based IPC (producer-consumer)
# ---------------------------------------------------------------------------

def _queue_producer(queue, producer_id, num_items):
    """Produce items and place them on the shared queue."""
    for i in range(num_items):
        item = f"producer-{producer_id}-item-{i}"
        queue.put(item)
        time.sleep(0.05)
    print(f"  [Producer {producer_id}] finished, sent {num_items} items")


def _queue_consumer(queue, consumer_id, sentinel):
    """Consume items from the shared queue until sentinel is received."""
    count = 0
    while True:
        item = queue.get()
        if item is sentinel:
            break
        count += 1
    print(f"  [Consumer {consumer_id}] processed {count} items")


def demo_queue_ipc():
    """Demonstrate IPC using multiprocessing.Queue.

    Two producers push items onto a shared queue. One consumer reads
    until it receives a sentinel value signaling completion.
    """
    print("=" * 60)
    print("DEMO 1: Queue IPC -- Producer / Consumer")
    print("=" * 60)

    SENTINEL = None
    NUM_PRODUCERS = 2
    ITEMS_PER_PRODUCER = 8

    queue = Queue()

    producers = []
    for pid in range(NUM_PRODUCERS):
        p = Process(target=_queue_producer, args=(queue, pid, ITEMS_PER_PRODUCER))
        producers.append(p)

    consumer = Process(target=_queue_consumer, args=(queue, 0, SENTINEL))

    consumer.start()
    for p in producers:
        p.start()

    for p in producers:
        p.join()

    # Signal consumer to stop
    queue.put(SENTINEL)
    consumer.join()

    total = NUM_PRODUCERS * ITEMS_PER_PRODUCER
    print(f"  Total items transferred through queue: {total}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Pipe-based IPC (request / response)
# ---------------------------------------------------------------------------

def _pipe_server(conn):
    """Receive numbers, return their squares, stop on -1."""
    while True:
        number = conn.recv()
        if number == -1:
            conn.send("goodbye")
            break
        conn.send(number * number)
    conn.close()


def demo_pipe_ipc():
    """Demonstrate IPC using multiprocessing.Pipe.

    The parent sends numbers to a child process through a duplex pipe.
    The child squares each number and sends the result back.
    """
    print("=" * 60)
    print("DEMO 2: Pipe IPC -- Request / Response")
    print("=" * 60)

    parent_conn, child_conn = Pipe()

    server = Process(target=_pipe_server, args=(child_conn,))
    server.start()

    test_numbers = [2, 7, 11, 25, 100]
    for num in test_numbers:
        parent_conn.send(num)
        squared = parent_conn.recv()
        print(f"  Sent {num:>4d}, received {squared:>6d}  (squared)")

    # Signal shutdown
    parent_conn.send(-1)
    farewell = parent_conn.recv()
    print(f"  Server said: {farewell}")

    parent_conn.close()
    server.join()
    print()


# ---------------------------------------------------------------------------
# Demo 3: Shared Value and Array
# ---------------------------------------------------------------------------

def _increment_counter(shared_counter, num_increments):
    """Increment a shared counter with proper locking."""
    for _ in range(num_increments):
        with shared_counter.get_lock():
            shared_counter.value += 1


def _increment_counter_unsafe(shared_counter, num_increments):
    """Increment without locking -- demonstrates data races."""
    for _ in range(num_increments):
        shared_counter.value += 1


def demo_shared_value():
    """Demonstrate shared memory with multiprocessing.Value and Array.

    Multiple processes increment a shared counter. We compare locked
    (correct) vs unlocked (racy) access, then show Array usage.
    """
    print("=" * 60)
    print("DEMO 3: Shared Value and Array")
    print("=" * 60)

    NUM_PROCESSES = 4
    INCREMENTS = 10_000
    expected = NUM_PROCESSES * INCREMENTS

    # Part A: Locked counter (safe)
    counter_safe = Value('i', 0)  # 'i' = signed int
    procs = []
    for _ in range(NUM_PROCESSES):
        p = Process(target=_increment_counter, args=(counter_safe, INCREMENTS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()

    print(f"  [With lock]    Expected: {expected}, Got: {counter_safe.value}")

    # Part B: Unlocked counter (unsafe -- may show race)
    counter_unsafe = Value('i', 0, lock=False)
    procs = []
    for _ in range(NUM_PROCESSES):
        p = Process(target=_increment_counter_unsafe,
                    args=(counter_unsafe, INCREMENTS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()

    lost = expected - counter_unsafe.value
    print(f"  [Without lock] Expected: {expected}, Got: {counter_unsafe.value}"
          f"  (lost {lost} increments)")

    # Part C: Shared Array
    shared_arr = Array('d', [0.0, 0.0, 0.0, 0.0, 0.0])

    def _fill_array(arr, start_val):
        for i in range(len(arr)):
            arr[i] = start_val + i

    filler = Process(target=_fill_array, args=(shared_arr, 10.0))
    filler.start()
    filler.join()

    print(f"  Shared Array after child filled it: {list(shared_arr)}")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Manager for shared dict and list
# ---------------------------------------------------------------------------

def _worker_update_dict(managed_dict, worker_id, items):
    """Write key-value pairs into a managed dict."""
    for i, item in enumerate(items):
        key = f"worker_{worker_id}_item_{i}"
        managed_dict[key] = {"value": item, "pid": os.getpid()}
        time.sleep(0.02)


def _worker_append_list(managed_list, worker_id, count):
    """Append entries to a managed list."""
    for i in range(count):
        managed_list.append(f"w{worker_id}-{i}")
        time.sleep(0.01)


def demo_manager_dict():
    """Demonstrate multiprocessing.Manager for sharing complex structures.

    A Manager spawns a server process that hosts dict and list objects.
    Workers receive proxy objects that forward reads/writes to the server.
    """
    print("=" * 60)
    print("DEMO 4: Manager -- Shared Dict and List")
    print("=" * 60)

    NUM_WORKERS = 3
    ITEMS = ["alpha", "beta", "gamma"]

    with Manager() as manager:
        shared_dict = manager.dict()
        shared_list = manager.list()

        # Part A: Workers update a shared dict
        procs = []
        for wid in range(NUM_WORKERS):
            p = Process(target=_worker_update_dict,
                        args=(shared_dict, wid, ITEMS))
            procs.append(p)
            p.start()
        for p in procs:
            p.join()

        print(f"  Shared dict has {len(shared_dict)} entries "
              f"after {NUM_WORKERS} workers")
        for key in sorted(shared_dict.keys()):
            entry = shared_dict[key]
            print(f"    {key}: value={entry['value']}, "
                  f"written by pid={entry['pid']}")

        # Part B: Workers append to a shared list
        procs = []
        for wid in range(NUM_WORKERS):
            p = Process(target=_worker_append_list,
                        args=(shared_list, wid, 4))
            procs.append(p)
            p.start()
        for p in procs:
            p.join()

        print(f"\n  Shared list has {len(shared_list)} entries: "
              f"{list(shared_list)}")

    print()


# ===========================================================================
# Main entry point
# ===========================================================================

if __name__ == "__main__":
    print()
    print("Day 37: Inter-Process Communication")
    print("Exploring Queue, Pipe, Value/Array, and Manager")
    print()

    demo_queue_ipc()
    demo_pipe_ipc()
    demo_shared_value()
    demo_manager_dict()

    print("All IPC demos complete.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Pipes and Queues — Queue and Pipe -- the core IPC channels
#   https://docs.python.org/3/library/multiprocessing.html#pipes-and-queues
# - Python docs: pickle — what can and cannot cross a process boundary
#   https://docs.python.org/3/library/pickle.html#what-can-be-pickled-and-unpickled
# - Python docs: programming guidelines — safe IPC patterns and avoiding queue
#   deadlocks
#   https://docs.python.org/3/library/multiprocessing.html#programming-guidelines
# =============================================================================
