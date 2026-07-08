"""
Day 35: Concurrency Patterns for System Design

=== Fan-Out / Fan-In ===
Split a job into N sub-tasks (fan-out), run them in parallel, merge results
(fan-in).  The backbone of map-reduce and parallel scraping.

    [task] --fan-out--> [worker-1]
                        [worker-2]  --fan-in--> [merged result]
                        [worker-3]

=== Pipeline Pattern with Queues ===
Chain stages via thread-safe queues.  Each stage reads from an input queue,
transforms items, and writes to the next queue.  Stages run at their own pace.

    INTERVIEW: "Design a concurrent pipeline" → Chain processing stages via
    bounded thread-safe queues. Each stage runs in its own thread, reads from
    an input queue, transforms items, and writes to the next stage's queue.
    Bounded queues provide natural backpressure -- a fast stage blocks on
    put() until the slow stage catches up. Use sentinel values to signal
    shutdown.

=== Circuit Breaker ===
Wraps calls to an unreliable dependency.  Starts CLOSED; after repeated
failures trips to OPEN (instant rejection).  After a cool-down moves to
HALF_OPEN, letting one probe through to test recovery.

    CLOSED --> OPEN --> HALF_OPEN --> CLOSED (on success) or OPEN (on fail)

=== Scatter-Gather ===
Send the same request to multiple backends, return the fastest response.
Trades extra compute for lower tail latency.

    INTERVIEW: "What is the fan-out/fan-in pattern?" → Split a task into N
    independent sub-tasks (fan-out), execute them in parallel across a thread
    or process pool, then merge all results (fan-in). This is the foundation
    of map-reduce. The key design decision is how to partition work and
    whether partial results can be combined associatively.

=== Back-Pressure ===
Bounded queues block fast producers when slow consumers fall behind,
preventing memory exhaustion and keeping the system stable under load.
"""

import threading
import queue
import time
import random
import enum

# ---------------------------------------------------------------------------
# Pattern 1: Fan-Out / Fan-In
# ---------------------------------------------------------------------------

def demo_fan_out_fan_in():
    """Distribute tasks to N worker threads, collect results."""
    print("=" * 60)
    print("PATTERN 1: Fan-Out / Fan-In")
    print("=" * 60)

    def worker(task_id, data, results, index):
        time.sleep(random.uniform(0.05, 0.15))
        result = sum(x * x for x in data)
        results[index] = (task_id, result)

    full_dataset = list(range(1, 101))
    num_workers = 4
    chunk_size = len(full_dataset) // num_workers
    chunks = [full_dataset[i * chunk_size:(i + 1) * chunk_size]
              for i in range(num_workers)]

    results = [None] * num_workers
    threads = []
    print(f"Splitting {len(full_dataset)} items across {num_workers} workers...")
    start = time.perf_counter()

    for i, chunk in enumerate(chunks):
        t = threading.Thread(target=worker, args=(i, chunk, results, i))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    # Fan-in: merge partial results
    total = sum(r[1] for r in results)
    elapsed = time.perf_counter() - start

    for task_id, partial in results:
        print(f"  Worker {task_id} partial sum: {partial}")
    print(f"  Merged total: {total}")
    print(f"  Completed in {elapsed:.3f}s\n")

# ---------------------------------------------------------------------------
# Pattern 2: Pipeline with Queues
# ---------------------------------------------------------------------------

def demo_pipeline():
    """Multi-stage processing pipeline using queue.Queue between stages."""
    print("=" * 60)
    print("PATTERN 2: Pipeline with Queues")
    print("=" * 60)

    SENTINEL = None

    def stage_generate(out_q, count):
        for i in range(1, count + 1):
            out_q.put({"id": i, "raw": random.randint(10, 99)})
            time.sleep(0.02)
        out_q.put(SENTINEL)

    def stage_transform(in_q, out_q):
        while True:
            item = in_q.get()
            if item is SENTINEL:
                out_q.put(SENTINEL)
                break
            item["doubled"] = item["raw"] * 2
            out_q.put(item)

    def stage_sink(in_q, collected):
        while True:
            item = in_q.get()
            if item is SENTINEL:
                break
            collected.append(item)

    q_ab = queue.Queue(maxsize=5)  # bounded -- provides back-pressure
    q_bc = queue.Queue(maxsize=5)
    collected = []

    t_a = threading.Thread(target=stage_generate, args=(q_ab, 8))
    t_b = threading.Thread(target=stage_transform, args=(q_ab, q_bc))
    t_c = threading.Thread(target=stage_sink, args=(q_bc, collected))

    start = time.perf_counter()
    for t in (t_a, t_b, t_c):
        t.start()
    for t in (t_a, t_b, t_c):
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Pipeline processed {len(collected)} items in {elapsed:.3f}s")
    for item in collected[:3]:
        print(f"    Item {item['id']}: raw={item['raw']}  doubled={item['doubled']}")
    print(f"    ... ({len(collected)} total items)\n")

# ---------------------------------------------------------------------------
# Pattern 3: Circuit Breaker
# ---------------------------------------------------------------------------

class CircuitState(enum.Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

class CircuitBreaker:
    """Wraps a callable and short-circuits after repeated failures."""

    def __init__(self, failure_threshold=3, cooldown_seconds=0.5):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure_time = 0.0
        self._lock = threading.Lock()

    @property
    def state(self):
        with self._lock:
            if self._state == CircuitState.OPEN:
                if time.monotonic() - self._last_failure_time >= self.cooldown_seconds:
                    self._state = CircuitState.HALF_OPEN
            return self._state

    def call(self, func, *args, **kwargs):
        current = self.state
        if current == CircuitState.OPEN:
            raise RuntimeError("CircuitBreaker is OPEN -- call rejected")
        try:
            result = func(*args, **kwargs)
        except Exception:
            self._record_failure()
            raise
        else:
            self._record_success()
            return result

    def _record_failure(self):
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()
            if self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN

    def _record_success(self):
        with self._lock:
            self._failure_count = 0
            self._state = CircuitState.CLOSED

def demo_circuit_breaker():
    """Show CircuitBreaker transitioning through CLOSED/OPEN/HALF_OPEN."""
    print("=" * 60)
    print("PATTERN 3: Circuit Breaker")
    print("=" * 60)

    call_count = 0

    def flaky_service():
        nonlocal call_count
        call_count += 1
        if call_count <= 4:
            raise ConnectionError(f"service down (attempt {call_count})")
        return "OK"

    cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=0.3)

    for i in range(1, 9):
        try:
            result = cb.call(flaky_service)
            print(f"  Call {i}: SUCCESS ({result})  state={cb.state.value}")
        except RuntimeError:
            print(f"  Call {i}: REJECTED          state={cb.state.value}")
        except ConnectionError as e:
            print(f"  Call {i}: FAILED ({e})  state={cb.state.value}")

        if cb.state == CircuitState.OPEN:
            print("    (waiting for cooldown...)")
            time.sleep(0.35)
    print()

# ---------------------------------------------------------------------------
# Pattern 4: Scatter-Gather
# ---------------------------------------------------------------------------

def demo_scatter_gather():
    """Send request to 3 backends, return the fastest response."""
    print("=" * 60)
    print("PATTERN 4: Scatter-Gather")
    print("=" * 60)

    def backend(name, latency, result_q):
        time.sleep(latency)
        result_q.put((name, f"response from {name}", latency))

    result_q = queue.Queue()
    backends = [("backend-A", random.uniform(0.05, 0.30)),
                ("backend-B", random.uniform(0.05, 0.30)),
                ("backend-C", random.uniform(0.05, 0.30))]

    print("  Scattering request to 3 backends...")
    threads = []
    start = time.perf_counter()
    for name, latency in backends:
        t = threading.Thread(target=backend, args=(name, latency, result_q))
        t.start()
        threads.append(t)

    # Gather: take the first (fastest) response
    winner_name, winner_resp, winner_latency = result_q.get()
    elapsed = time.perf_counter() - start
    print(f"  Fastest: {winner_name} in {winner_latency:.3f}s")
    print(f"  Result:  {winner_resp}")
    print(f"  Wall time to first response: {elapsed:.3f}s")

    # Let remaining threads finish to avoid resource leaks
    for t in threads:
        t.join()

    # Show all latencies for comparison
    remaining = []
    while not result_q.empty():
        remaining.append(result_q.get_nowait())
    all_results = sorted(
        [(winner_name, winner_latency)] + [(n, l) for n, _, l in remaining],
        key=lambda x: x[1],
    )
    for name, lat in all_results:
        tag = " <-- winner" if name == winner_name else ""
        print(f"    {name}: {lat:.3f}s{tag}")
    print()

# ---------------------------------------------------------------------------
# Pattern 5: Back-Pressure with bounded queues
# ---------------------------------------------------------------------------

def demo_back_pressure():
    """Show how a bounded queue throttles a fast producer."""
    print("=" * 60)
    print("PATTERN 5: Back-Pressure")
    print("=" * 60)

    produced = 0
    consumed = 0
    bq = queue.Queue(maxsize=3)

    def fast_producer(q, n):
        nonlocal produced
        for i in range(1, n + 1):
            t0 = time.perf_counter()
            q.put(i)  # blocks when queue is full
            blocked = time.perf_counter() - t0
            produced += 1
            if blocked > 0.01:
                print(f"  Producer blocked {blocked:.3f}s before enqueueing item {i}")

    def slow_consumer(q, n):
        nonlocal consumed
        for _ in range(n):
            q.get()
            time.sleep(0.08)
            consumed += 1

    N = 10
    tp = threading.Thread(target=fast_producer, args=(bq, N))
    tc = threading.Thread(target=slow_consumer, args=(bq, N))

    start = time.perf_counter()
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    elapsed = time.perf_counter() - start

    print(f"  Produced: {produced}  Consumed: {consumed}  Time: {elapsed:.3f}s")
    print(f"  Consumer paced the system -- bounded queues prevent memory spikes.\n")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\nDay 28: Concurrency Patterns for System Design")
    print("=" * 60, "\n")

    demo_fan_out_fan_in()
    demo_pipeline()
    demo_circuit_breaker()
    demo_scatter_gather()
    demo_back_pressure()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
1. Fan-Out/Fan-In: Split work across workers, merge results.
   Use threading or concurrent.futures for embarrassingly parallel tasks.

2. Pipeline: Chain stages with queues for streaming data processing.
   Each stage is independently scalable and testable.

3. Circuit Breaker: Stop hammering a failing dependency.
   CLOSED -> OPEN -> HALF_OPEN -> CLOSED.
   Prevents cascading failures in microservice architectures.

4. Scatter-Gather: Race redundant backends, take the fastest reply.
   Trades extra compute for lower tail latency.

5. Back-Pressure: Bounded queues so fast producers cannot overwhelm
   slow consumers. The system self-regulates.

These patterns compose: a pipeline stage might fan-out internally,
a scatter-gather call might be wrapped in a circuit breaker, and
every queue boundary is an opportunity for back-pressure.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: queue — thread-safe queues for pipelines and fan-in
#   https://docs.python.org/3/library/queue.html
# - David Beazley — "Python Concurrency From the Ground Up" -- pipelines live
#   https://www.youtube.com/watch?v=MCs5OvhV9S4
# - Python docs: concurrent.futures — fan-out / fan-in with executor.map and
#   submit
#   https://docs.python.org/3/library/concurrent.futures.html
# =============================================================================
