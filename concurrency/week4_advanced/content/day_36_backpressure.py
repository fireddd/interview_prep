"""
Day 36: Backpressure Deep Dive

Backpressure is the mechanism by which a slow consumer signals a fast
producer to slow down.  Without it, queued work grows without bound
until the process runs out of memory or the system becomes
unresponsive.  This module explores the problem, five solution
strategies, and how they appear in real systems.

=== 1. WHY UNBOUNDED QUEUES ARE DANGEROUS ===

A producer that generates work faster than a consumer can drain it
will pile items in memory forever:

    Producer (1000 items/s)            Consumer (10 items/s)
        |                                    |
        +---> [ Queue -- grows unbounded ] --+
                       |
                  RAM exhausted -> OOM kill

The queue acts as a buffer, but an infinite buffer is just deferred
failure.  The process RSS climbs linearly until the OS intervenes.

    INTERVIEW: "What is backpressure and why does it matter?" → Backpressure is the mechanism by which a slow consumer signals a fast producer to slow down. Without it, work piles up in unbounded queues until the process runs out of memory (OOM). A bounded queue (queue.Queue(maxsize=N)) is the simplest implementation -- the producer's put() call blocks when the queue is full, naturally throttling production to match consumption.

=== 2. BOUNDED QUEUES AS BACKPRESSURE ===

queue.Queue(maxsize=N) blocks the producer on put() when the queue
has N items.  The slow side *automatically* throttles the fast side:

    Producer (fast)      Bounded Queue (maxsize=5)      Consumer (slow)
        |                   [X][X][X][X][X]                  |
        +---BLOCKED--->     queue is full     <---drains-----+
        |                                                    |
        +--- resumes when a slot opens  <--------------------+

No coordination logic needed -- the queue *is* the backpressure.
Memory stays flat regardless of how long the system runs.

=== 3. DROPPING STRATEGIES ===

Sometimes blocking the producer is unacceptable (real-time data,
event streams, GUI threads).  Instead, drop items:

  a) Tail drop (drop newest):  reject the incoming item when full.
     Use put_nowait() and catch queue.Full.

  b) Head drop (drop oldest):  pop the front item to make room,
     then enqueue the new item.  Keeps freshest data.

  c) Random early detection (RED):  as the queue fills past a
     threshold, start dropping items with a probability proportional
     to fullness.  Prevents bursty drops at capacity.

    Queue depth        0%                  75%    100%
    Drop probability   |--- 0% ---|-- ramp --|100%|

    INTERVIEW: "What dropping strategies exist when blocking is unacceptable?" → Three main strategies: tail drop (reject newest item when full), head drop (evict oldest item to make room for newest, keeping data fresh), and Random Early Detection (RED) which starts probabilistically dropping items as the queue fills past a threshold, preventing bursty drops at capacity.

=== 4. LOAD SHEDDING ===

Rather than buffering AND THEN dropping, reject work at the entry
point before it enters the system.  Benefits:

  - The caller gets an immediate signal (HTTP 503, exception)
  - No memory is wasted on work that will be discarded
  - Integrates with circuit breakers and health checks

    Incoming request
         |
         v
    [Load Shedder] -- backlog > threshold? -- YES --> reject (503)
         |                                             |
         NO                                            |
         |                                             |
         v                                             v
    [Worker Pool]                              caller retries later

=== 5. ASYNC BACKPRESSURE ===

asyncio.Queue(maxsize=N) provides the same blocking semantics as
queue.Queue but cooperatively -- await q.put() suspends the coroutine
instead of blocking the OS thread.

asyncio.Semaphore limits concurrency: at most N tasks can hold the
semaphore at once, forcing later arrivals to wait.  Useful when each
task consumes a resource (connection, file handle).

    Stage A ---[asyncio.Queue(5)]--> Stage B ---[asyncio.Queue(5)]--> Stage C

=== 6. BACKPRESSURE IN REAL SYSTEMS ===

- TCP flow control: the receiver advertises a window size; the
  sender may not have more than that many unacked bytes in flight.
  This *is* backpressure at the transport layer.

- Kafka consumer lag: consumers read at their own pace; the broker
  retains messages.  Monitoring consumer lag tells you when the
  consumer cannot keep up.

- asyncio.StreamWriter.drain(): suspends the coroutine until the
  OS write buffer has been flushed, preventing the application from
  outrunning the network.

- Reactive Streams (e.g. RxPY, Project Reactor): the subscriber
  requests N items at a time; the publisher must respect the
  demand signal.
"""

import threading
import queue
import time
import random
import resource
import asyncio
import sys

# ---------------------------------------------------------------------------
# Demo 1: Unbounded queue danger -- memory growth
# ---------------------------------------------------------------------------

def demo_unbounded_danger():
    """Show RSS climbing when producer vastly outpaces consumer."""
    print("=" * 60)
    print("DEMO 1: Unbounded Queue -- Memory Growth")
    print("=" * 60)

    ITEMS = 200_000  # enough to see RSS climb visibly
    q = queue.Queue()  # no maxsize -- unbounded

    def _rss_mb():
        """Current process resident set size in MB (macOS + Linux)."""
        usage = resource.getrusage(resource.RUSAGE_SELF)
        # ru_maxrss is bytes on Linux, KB on macOS
        if sys.platform == "darwin":
            return usage.ru_maxrss / (1024 * 1024)
        return usage.ru_maxrss / 1024

    rss_before = _rss_mb()
    print(f"  RSS before: {rss_before:.1f} MB")

    # Fast producer -- push large payloads rapidly
    def producer():
        for i in range(ITEMS):
            q.put({"id": i, "payload": "X" * 512})

    # Slow consumer -- drains at a fraction of the rate
    consumed = 0
    def consumer():
        nonlocal consumed
        while consumed < ITEMS:
            try:
                q.get(timeout=0.5)
                consumed += 1
            except queue.Empty:
                break

    t_prod = threading.Thread(target=producer)
    t_cons = threading.Thread(target=consumer)

    t_prod.start()
    # Let the producer fill the queue before consumer even starts
    t_prod.join()

    rss_after_fill = _rss_mb()
    print(f"  RSS after filling {ITEMS} items: {rss_after_fill:.1f} MB")
    print(f"  Queue size: {q.qsize()}")

    t_cons.start()
    t_cons.join()
    print(f"  Consumed: {consumed}")
    print(f"  In production this growth is unbounded and ends in OOM.\n")

# ---------------------------------------------------------------------------
# Demo 2: Bounded queue stabilises memory
# ---------------------------------------------------------------------------

def demo_bounded_queue():
    """Bounded queue blocks the producer -- memory stays flat."""
    print("=" * 60)
    print("DEMO 2: Bounded Queue -- Natural Backpressure")
    print("=" * 60)

    MAXSIZE = 10
    ITEMS = 50
    q = queue.Queue(maxsize=MAXSIZE)
    produced = 0
    consumed = 0
    blocked_times = []

    def producer():
        nonlocal produced
        for i in range(1, ITEMS + 1):
            t0 = time.perf_counter()
            q.put(i)  # blocks when queue has MAXSIZE items
            wait = time.perf_counter() - t0
            produced += 1
            if wait > 0.005:
                blocked_times.append((i, wait))

    def consumer():
        nonlocal consumed
        for _ in range(ITEMS):
            q.get()
            time.sleep(0.02)  # consumer is ~10x slower per item
            consumed += 1

    start = time.perf_counter()
    tp = threading.Thread(target=producer)
    tc = threading.Thread(target=consumer)
    tp.start(); tc.start()
    tp.join(); tc.join()
    elapsed = time.perf_counter() - start

    print(f"  maxsize={MAXSIZE}  produced={produced}  consumed={consumed}")
    print(f"  Total wall time: {elapsed:.3f}s (paced by the consumer)")
    print(f"  Producer was blocked {len(blocked_times)} times:")
    for item, wait in blocked_times[:5]:
        print(f"    item {item:3d}: blocked {wait:.3f}s")
    if len(blocked_times) > 5:
        print(f"    ... and {len(blocked_times) - 5} more")
    print(f"  Queue depth never exceeded {MAXSIZE} -- memory is stable.\n")

# ---------------------------------------------------------------------------
# Demo 3: Dropping strategies
# ---------------------------------------------------------------------------

def demo_dropping_strategies():
    """Compare tail-drop, head-drop, and random early detection."""
    print("=" * 60)
    print("DEMO 3: Dropping Strategies")
    print("=" * 60)

    MAXSIZE = 10
    ITEMS = 50

    # --- 3a: Tail drop (drop newest) ---
    print("\n  --- 3a: Tail Drop (drop newest) ---")
    q_tail = queue.Queue(maxsize=MAXSIZE)
    tail_dropped = 0
    for i in range(ITEMS):
        try:
            q_tail.put_nowait(i)
        except queue.Full:
            tail_dropped += 1  # newest item is simply lost
    print(f"  Enqueued: {q_tail.qsize()}, Dropped: {tail_dropped}")

    # --- 3b: Head drop (drop oldest to keep newest) ---
    print("\n  --- 3b: Head Drop (drop oldest) ---")
    q_head = queue.Queue(maxsize=MAXSIZE)
    head_dropped = 0
    for i in range(ITEMS):
        if q_head.full():
            q_head.get_nowait()  # discard oldest
            head_dropped += 1
        q_head.put_nowait(i)
    remaining = []
    while not q_head.empty():
        remaining.append(q_head.get_nowait())
    print(f"  Remaining items (newest): {remaining}")
    print(f"  Dropped (oldest): {head_dropped}")

    # --- 3c: Random early detection (RED) ---
    print("\n  --- 3c: Random Early Detection (RED) ---")
    q_red = queue.Queue(maxsize=MAXSIZE)
    red_dropped = 0
    red_threshold = 0.6  # start probabilistic drops at 60% full

    for i in range(ITEMS):
        fill_ratio = q_red.qsize() / MAXSIZE
        if fill_ratio >= 1.0:
            red_dropped += 1
            continue
        if fill_ratio >= red_threshold:
            # Linear ramp: 0% at threshold, 100% at full
            drop_prob = (fill_ratio - red_threshold) / (1.0 - red_threshold)
            if random.random() < drop_prob:
                red_dropped += 1
                continue
        q_red.put_nowait(i)
    print(f"  Enqueued: {q_red.qsize()}, Dropped (RED): {red_dropped}")
    print(f"  RED spreads drops over time instead of cliff-edge rejection.\n")

# ---------------------------------------------------------------------------
# Demo 4: Load shedding
# ---------------------------------------------------------------------------

def demo_load_shedding():
    """Simulated server that rejects requests when backlog is too deep."""
    print("=" * 60)
    print("DEMO 4: Load Shedding")
    print("=" * 60)

    BACKLOG_LIMIT = 5
    TOTAL_REQUESTS = 30

    backlog = queue.Queue()
    accepted = 0
    rejected = 0
    processed = 0
    stop_event = threading.Event()

    def worker():
        nonlocal processed
        while not stop_event.is_set() or not backlog.empty():
            try:
                req = backlog.get(timeout=0.1)
                time.sleep(0.05)  # simulate processing
                processed += 1
            except queue.Empty:
                continue

    def submit_request(req_id):
        nonlocal accepted, rejected
        if backlog.qsize() >= BACKLOG_LIMIT:
            rejected += 1
            return 503  # Service Unavailable
        backlog.put(req_id)
        accepted += 1
        return 200

    # Start 2 worker threads
    workers = []
    for _ in range(2):
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        workers.append(t)

    # Burst of requests
    status_codes = []
    for i in range(TOTAL_REQUESTS):
        code = submit_request(i)
        status_codes.append(code)
        time.sleep(0.01)  # requests arrive fast

    # Drain remaining work
    stop_event.set()
    for t in workers:
        t.join(timeout=5)

    ok_count = status_codes.count(200)
    shed_count = status_codes.count(503)
    print(f"  Requests: {TOTAL_REQUESTS}  Accepted: {ok_count}  "
          f"Rejected (503): {shed_count}")
    print(f"  Processed by workers: {processed}")
    print(f"  Load shedding gives the caller an immediate signal")
    print(f"  instead of queueing work that may never be served.\n")

# ---------------------------------------------------------------------------
# Demo 5: Async backpressure
# ---------------------------------------------------------------------------

def demo_async_backpressure():
    """Async pipeline with bounded asyncio.Queue between stages."""
    print("=" * 60)
    print("DEMO 5: Async Backpressure")
    print("=" * 60)

    async def _run_pipeline():
        MAXSIZE = 3
        ITEMS = 15
        q1 = asyncio.Queue(maxsize=MAXSIZE)  # stage A -> B
        q2 = asyncio.Queue(maxsize=MAXSIZE)  # stage B -> C
        SENTINEL = None

        produced = 0
        stage_b_count = 0
        consumed = 0
        blocked_events = []

        async def stage_a():
            nonlocal produced
            for i in range(1, ITEMS + 1):
                t0 = asyncio.get_event_loop().time()
                await q1.put(i)
                wait = asyncio.get_event_loop().time() - t0
                produced += 1
                if wait > 0.005:
                    blocked_events.append(("A", i, wait))
            await q1.put(SENTINEL)

        async def stage_b():
            nonlocal stage_b_count
            while True:
                item = await q1.get()
                if item is SENTINEL:
                    await q2.put(SENTINEL)
                    break
                await asyncio.sleep(0.02)  # simulate work
                await q2.put(item * 10)
                stage_b_count += 1

        async def stage_c():
            nonlocal consumed
            while True:
                item = await q2.get()
                if item is SENTINEL:
                    break
                await asyncio.sleep(0.04)  # slowest stage
                consumed += 1

        start = asyncio.get_event_loop().time()
        await asyncio.gather(stage_a(), stage_b(), stage_c())
        elapsed = asyncio.get_event_loop().time() - start

        print(f"  Pipeline: A -> [queue({MAXSIZE})] -> B -> "
              f"[queue({MAXSIZE})] -> C")
        print(f"  Produced={produced}  Transformed={stage_b_count}  "
              f"Consumed={consumed}")
        print(f"  Wall time: {elapsed:.3f}s (paced by slowest stage C)")
        print(f"  Upstream stages blocked {len(blocked_events)} times:")
        for stage, item, wait in blocked_events[:4]:
            print(f"    Stage {stage}, item {item}: blocked {wait:.3f}s")
        if len(blocked_events) > 4:
            print(f"    ... and {len(blocked_events) - 4} more")

    asyncio.run(_run_pipeline())

    # --- Semaphore as concurrency limiter ---
    print()
    print("  --- Semaphore as backpressure ---")

    async def _run_semaphore():
        MAX_CONCURRENT = 3
        sem = asyncio.Semaphore(MAX_CONCURRENT)
        active = 0
        max_active = 0

        async def task(task_id):
            nonlocal active, max_active
            async with sem:
                active += 1
                if active > max_active:
                    max_active = active
                await asyncio.sleep(0.05)
                active -= 1

        start = asyncio.get_event_loop().time()
        await asyncio.gather(*(task(i) for i in range(12)))
        elapsed = asyncio.get_event_loop().time() - start

        print(f"  12 tasks, semaphore({MAX_CONCURRENT}): "
              f"max concurrent = {max_active}, wall time = {elapsed:.3f}s")
        print(f"  Semaphore caps concurrency -- excess tasks wait.\n")

    asyncio.run(_run_semaphore())

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\nDay 68: Backpressure Deep Dive")
    print("=" * 60, "\n")

    demo_unbounded_danger()
    demo_bounded_queue()
    demo_dropping_strategies()
    demo_load_shedding()
    demo_async_backpressure()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
1. Unbounded queues are deferred OOM.  Always ask: what happens
   when the producer is faster than the consumer for an hour?

2. Bounded queues (queue.Queue(maxsize=N)) are the simplest
   backpressure: the producer blocks when the queue is full.
   Memory stays flat, throughput is paced by the slowest stage.

3. When blocking is unacceptable, DROP items:
   - Tail drop:  discard newest (put_nowait + catch Full)
   - Head drop:  discard oldest (dequeue, then enqueue)
   - RED:        probabilistic drop as fill ratio climbs

4. Load shedding rejects work at the entry point (HTTP 503,
   exception) instead of buffering it.  The caller gets an
   immediate signal and can retry or fail fast.

5. asyncio.Queue(maxsize=N) gives cooperative backpressure for
   async code.  asyncio.Semaphore limits concurrent tasks,
   which is backpressure on resource consumption.

6. Real systems use backpressure everywhere:
   - TCP receive window, Kafka consumer lag,
   - asyncio.StreamWriter.drain(), reactive streams demand signal.
   If you do not design for backpressure, the system will
   invent its own -- usually by crashing.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio.Queue — maxsize as async backpressure between
#   producer and consumer
#   https://docs.python.org/3/library/asyncio-queue.html
# - Python docs: queue.Queue — bounded queues (maxsize) block a fast producer
#   on put()
#   https://docs.python.org/3/library/queue.html
# - Python docs: StreamWriter.drain — TCP write flow control -- backpressure
#   at the socket
#   https://docs.python.org/3/library/asyncio-stream.html#asyncio.StreamWriter.drain
# =============================================================================
