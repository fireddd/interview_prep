"""
Exercise -- Day 35: System Design Patterns
===========================================

Covers concurrency design patterns: fan-out/fan-in, pipeline, circuit
breaker, and scatter-gather.

QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------

Q1: In fan-out/fan-in, what does "fan-out" refer to?
    a) Collecting partial results into one aggregate
    b) Distributing work across multiple concurrent workers
    c) Sending the final result to multiple consumers
    d) Serializing tasks into a single queue

Q2: Why is a sentinel (e.g. None) placed on a pipeline queue?
    a) To restart the pipeline from stage 1
    b) To flush buffered items inside the queue
    c) To signal downstream that no more items will arrive
    d) To increase throughput by padding the queue

Q3: What is the purpose of the circuit breaker pattern?
    a) To retry failed operations indefinitely
    b) To stop calling a failing service and let it recover
    c) To distribute load equally across backends
    d) To encrypt data between concurrent stages

Q4: Scatter-gather sends requests to N sources and merges K replies.
    What risk does this introduce?
    a) Deadlock between sources
    b) Wasted work from slow sources whose results are discarded
    c) Priority inversion among gathering threads
    d) Data corruption in the merged result

Q5: Which primitive best connects pipeline stages in threads?
    a) threading.Barrier   b) threading.Semaphore
    c) queue.Queue         d) threading.Event

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=c
"""

import time, random, threading, queue
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Callable, Optional

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


def simulate_api_call(item: int) -> int:
    time.sleep(random.uniform(0.01, 0.05))
    return item * 2

def stage_tokenize(text: str) -> List[str]:
    time.sleep(0.01); return text.lower().split()

def stage_filter(words: List[str]) -> List[str]:
    time.sleep(0.01); return [w for w in words if len(w) >= 4]

def stage_count(words: List[str]) -> Dict[str, int]:
    time.sleep(0.01)
    freq: Dict[str, int] = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    return freq

# ===================================================================
# EXERCISE 1: Fan-out / Fan-in Worker Pool
# ===================================================================
# Submit each int to simulate_api_call via ThreadPoolExecutor.
# Fan-in with as_completed(). Return sorted results.

def exercise_fan_out_fan_in(items: List[int],
                            worker_count: int = 4) -> List[int]:
    results: List[int] = []
    # TODO: fan-out work to threads, fan-in results
    return sorted(results)

# ===================================================================
# EXERCISE 2: Three-Stage Pipeline with Queues
# ===================================================================
# Stage 1 (producer) -> q1 -> Stage 2 (filter) -> q2 -> Stage 3 (agg)
# Each stage runs in its own thread. Use None sentinel to signal end.
# Return combined word-frequency dict.

def exercise_pipeline(sentences: List[str]) -> Dict[str, int]:
    combined: Dict[str, int] = {}
    # TODO: create queues, start stage threads, join, return combined
    return combined

# ===================================================================
# EXERCISE 3: Circuit Breaker
# ===================================================================
# CLOSED: pass through.  OPEN: reject (CircuitOpenError).
# HALF_OPEN: one trial call; success->CLOSED, failure->OPEN.
# Open after failure_threshold failures. HALF_OPEN after timeout.

class CircuitOpenError(Exception):
    pass

class CircuitBreaker:
    def __init__(self, func: Callable, failure_threshold: int = 3,
                 recovery_timeout: float = 1.0):
        self.func = func
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        # TODO: initialise state tracking

    @property
    def state(self) -> str:
        return "CLOSED"  # TODO

    def call(self, *args, **kwargs) -> Any:
        pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_fan_out_fan_in(items: List[int],
                            worker_count: int = 4) -> List[int]:
    results: List[int] = []
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futs = {pool.submit(simulate_api_call, i): i for i in items}
        for f in as_completed(futs):
            results.append(f.result())
    return sorted(results)

def solution_pipeline(sentences: List[str]) -> Dict[str, int]:
    q1: queue.Queue = queue.Queue()
    q2: queue.Queue = queue.Queue()
    combined: Dict[str, int] = {}

    def producer():
        for s in sentences:
            q1.put(stage_tokenize(s))
        q1.put(None)

    def filter_stage():
        while True:
            item = q1.get()
            if item is None:
                q2.put(None); break
            q2.put(stage_filter(item))

    def aggregator():
        while True:
            item = q2.get()
            if item is None:
                break
            for w, c in stage_count(item).items():
                combined[w] = combined.get(w, 0) + c

    threads = [threading.Thread(target=fn)
               for fn in (producer, filter_stage, aggregator)]
    for t in threads: t.start()
    for t in threads: t.join()
    return combined

class SolutionCircuitBreaker:
    def __init__(self, func: Callable, failure_threshold: int = 3,
                 recovery_timeout: float = 1.0):
        self.func = func
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._lock = threading.Lock()
        self._failure_count = 0
        self._state = "CLOSED"
        self._last_failure_time: Optional[float] = None

    @property
    def state(self) -> str:
        with self._lock:
            if self._state == "OPEN" and self._last_failure_time is not None:
                if time.monotonic() - self._last_failure_time >= self.recovery_timeout:
                    self._state = "HALF_OPEN"
            return self._state

    def call(self, *args, **kwargs) -> Any:
        if self.state == "OPEN":
            raise CircuitOpenError("Circuit is OPEN -- calls blocked")
        try:
            result = self.func(*args, **kwargs)
        except Exception:
            self._record_failure(); raise
        else:
            self._record_success(); return result

    def _record_failure(self):
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()
            if (self._state == "HALF_OPEN"
                    or self._failure_count >= self.failure_threshold):
                self._state = "OPEN"

    def _record_success(self):
        with self._lock:
            self._failure_count = 0
            self._state = "CLOSED"

# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("Exercise 1: Fan-out / Fan-in Worker Pool")
    print("=" * 60)
    items = list(range(1, 11))
    result = solution_fan_out_fan_in(items, worker_count=4)
    assert result == sorted(i * 2 for i in items)
    print(f"  Input:  {items}\n  Output: {result}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 2: Three-Stage Pipeline with Queues")
    print("=" * 60)
    sentences = [
        "The quick brown fox jumps over the lazy dog",
        "A quick brown dog outpaces the fox easily",
        "The lazy fox sleeps under the brown tree",
    ]
    result = solution_pipeline(sentences)
    assert result["quick"] == 2 and result["brown"] == 3
    assert "the" not in result and "fox" not in result
    print(f"  Frequencies: {result}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 3: Circuit Breaker")
    print("=" * 60)
    def flaky(fail: bool) -> str:
        if fail: raise ConnectionError("down")
        return "ok"

    cb = SolutionCircuitBreaker(flaky, failure_threshold=3,
                                recovery_timeout=0.3)
    assert cb.state == "CLOSED" and cb.call(False) == "ok"
    print("  CLOSED: call passed through")

    for _ in range(3):
        try: cb.call(True)
        except ConnectionError: pass
    assert cb.state == "OPEN"
    print("  OPEN: 3 failures tripped the breaker")

    try: cb.call(False); assert False
    except CircuitOpenError: pass
    print("  OPEN: call rejected with CircuitOpenError")

    time.sleep(0.35)
    assert cb.state == "HALF_OPEN"
    print("  HALF_OPEN: recovery timeout elapsed")

    assert cb.call(False) == "ok" and cb.state == "CLOSED"
    print("  CLOSED: trial call reset the breaker")
    print("PASSED\n")

    print("All exercises verified successfully.")

if __name__ == "__main__":
    main()
