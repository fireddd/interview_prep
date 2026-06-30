"""Week 4 Capstone: Task Processing System with Advanced Patterns

Fully integrated system combining ThreadPoolExecutor for workers, circuit breaker
for external calls, pipeline processing with queues, fan-out/fan-in aggregation,
comprehensive logging, and stress-test capability.
"""

import threading
import queue
import time
import random
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(threadName)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("task_processor")


class TaskStatus(Enum):
    PENDING = auto()
    RUNNING = auto()
    COMPLETED = auto()
    FAILED = auto()
    RETRYING = auto()


class CircuitState(Enum):
    CLOSED = auto()
    OPEN = auto()
    HALF_OPEN = auto()


@dataclass
class Task:
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    payload: Any = None
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None
    error: Optional[str] = None
    retries: int = 0
    created_at: float = field(default_factory=time.monotonic)
    completed_at: Optional[float] = None


class CircuitBreaker:
    """Protects external calls with open/half-open/closed state transitions.

    Opens after failure_threshold consecutive failures, waits recovery_timeout
    seconds before moving to half-open, and allows half_open_max trial calls
    before fully closing again on success.
    """

    def __init__(self, failure_threshold: int = 3, recovery_timeout: float = 5.0,
                 half_open_max: int = 1):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max = half_open_max
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time: Optional[float] = None
        self._half_open_calls = 0
        self._lock = threading.Lock()
        self.total_calls = 0
        self.total_failures = 0
        self.total_blocked = 0

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if (self._state == CircuitState.OPEN
                    and self._last_failure_time is not None
                    and time.monotonic() - self._last_failure_time >= self.recovery_timeout):
                logger.info("CircuitBreaker OPEN -> HALF_OPEN")
                self._state = CircuitState.HALF_OPEN
                self._half_open_calls = 0
            return self._state

    def call(self, fn: Callable, *args, **kwargs) -> Any:
        """Execute fn through the circuit breaker, raising on open circuit."""
        current = self.state
        with self._lock:
            self.total_calls += 1
        if current == CircuitState.OPEN:
            with self._lock:
                self.total_blocked += 1
            raise RuntimeError("CircuitBreaker is OPEN -- call blocked")
        if current == CircuitState.HALF_OPEN:
            with self._lock:
                if self._half_open_calls >= self.half_open_max:
                    self.total_blocked += 1
                    raise RuntimeError("CircuitBreaker HALF_OPEN limit reached")
                self._half_open_calls += 1
        try:
            result = fn(*args, **kwargs)
            self._record_success()
            return result
        except Exception as exc:
            self._record_failure()
            raise exc

    def _record_success(self):
        with self._lock:
            self._failure_count = 0
            self._success_count += 1
            if self._state == CircuitState.HALF_OPEN:
                logger.info("CircuitBreaker HALF_OPEN -> CLOSED")
                self._state = CircuitState.CLOSED
                self._half_open_calls = 0

    def _record_failure(self):
        with self._lock:
            self._failure_count += 1
            self.total_failures += 1
            self._last_failure_time = time.monotonic()
            if self._failure_count >= self.failure_threshold:
                if self._state != CircuitState.OPEN:
                    logger.warning("CircuitBreaker %s -> OPEN after %d failures",
                                   self._state.name, self._failure_count)
                self._state = CircuitState.OPEN

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return {"state": self._state.name, "total_calls": self.total_calls,
                    "total_failures": self.total_failures,
                    "total_blocked": self.total_blocked,
                    "consecutive_failures": self._failure_count}


class Pipeline:
    """Multi-stage processing pipeline connected by thread-safe queues.

    Each stage runs in its own daemon thread(s), pulling from an input queue,
    applying a transform, and pushing results to the next stage's queue.
    """
    _SENTINEL = object()

    def __init__(self, name: str = "Pipeline"):
        self.name = name
        self._stages: List[Dict[str, Any]] = []
        self._threads: List[threading.Thread] = []
        self._error_queue: queue.Queue = queue.Queue()
        self._processed_count = 0
        self._count_lock = threading.Lock()

    def add_stage(self, name: str, fn: Callable[[Any], Any],
                  workers: int = 1) -> "Pipeline":
        in_q: queue.Queue = queue.Queue()
        out_q: queue.Queue = queue.Queue()
        self._stages.append({"name": name, "fn": fn, "workers": workers,
                             "in_q": in_q, "out_q": out_q})
        return self

    def start(self):
        for i in range(len(self._stages) - 1):
            self._stages[i + 1]["in_q"] = self._stages[i]["out_q"]
        for stage in self._stages:
            for w in range(stage["workers"]):
                t = threading.Thread(target=self._run_stage, args=(stage,),
                                     name=f"Pipe-{stage['name']}-{w}", daemon=True)
                self._threads.append(t)
                t.start()

    def submit(self, item: Any):
        if self._stages:
            self._stages[0]["in_q"].put(item)

    def drain(self, timeout: float = 10.0) -> List[Any]:
        if not self._stages:
            return []
        first_q = self._stages[0]["in_q"]
        for _ in range(self._stages[0]["workers"]):
            first_q.put(self._SENTINEL)
        deadline = time.monotonic() + timeout
        for t in self._threads:
            t.join(timeout=max(0.1, deadline - time.monotonic()))
        results = []
        last_q = self._stages[-1]["out_q"]
        while not last_q.empty():
            results.append(last_q.get_nowait())
        return results

    def _run_stage(self, stage: Dict[str, Any]):
        in_q, out_q, fn, name = stage["in_q"], stage["out_q"], stage["fn"], stage["name"]
        while True:
            item = in_q.get()
            if item is self._SENTINEL:
                out_q.put(self._SENTINEL)
                break
            try:
                out_q.put(fn(item))
                with self._count_lock:
                    self._processed_count += 1
            except Exception as exc:
                logger.error("Pipeline stage '%s' error: %s", name, exc)
                self._error_queue.put((name, item, exc))

    @property
    def processed(self) -> int:
        with self._count_lock:
            return self._processed_count

    @property
    def errors(self) -> List:
        errs = []
        while not self._error_queue.empty():
            errs.append(self._error_queue.get_nowait())
        return errs


class TaskProcessor:
    """Orchestrates task processing combining thread pool, circuit breaker,
    pipeline stages, and fan-out/fan-in aggregation."""

    def __init__(self, max_workers: int = 4, failure_rate: float = 0.15,
                 max_retries: int = 2, circuit_threshold: int = 5):
        self.max_workers = max_workers
        self.failure_rate = failure_rate
        self.max_retries = max_retries
        self.circuit_breaker = CircuitBreaker(
            failure_threshold=circuit_threshold, recovery_timeout=3.0, half_open_max=2)
        self._results: Dict[str, Task] = {}
        self._results_lock = threading.Lock()
        self._tasks_submitted = 0
        self._tasks_completed = 0
        self._tasks_failed = 0
        self._counter_lock = threading.Lock()

    def _external_service(self, payload: Any) -> Any:
        """Simulate a remote API call that may fail."""
        time.sleep(random.uniform(0.01, 0.05))
        if random.random() < self.failure_rate:
            raise ConnectionError("Simulated external service failure")
        return {"processed": payload, "ts": time.monotonic()}

    def _execute_task(self, task: Task) -> Task:
        task.status = TaskStatus.RUNNING
        logger.debug("Executing task %s (attempt %d)", task.task_id, task.retries + 1)
        try:
            result = self.circuit_breaker.call(self._external_service, task.payload)
            task.result = result
            task.status = TaskStatus.COMPLETED
            task.completed_at = time.monotonic()
            with self._counter_lock:
                self._tasks_completed += 1
        except (RuntimeError, ConnectionError) as exc:
            task.error = str(exc)
            if task.retries < self.max_retries:
                task.retries += 1
                task.status = TaskStatus.RETRYING
                logger.info("Task %s retrying (%d/%d)", task.task_id,
                            task.retries, self.max_retries)
                if isinstance(exc, RuntimeError):
                    time.sleep(0.5)  # back off when circuit is open
                return self._execute_task(task)
            task.status = TaskStatus.FAILED
            with self._counter_lock:
                self._tasks_failed += 1
        with self._results_lock:
            self._results[task.task_id] = task
        return task

    def process_batch(self, payloads: List[Any]) -> List[Task]:
        """Submit a batch of payloads and process via ThreadPoolExecutor."""
        tasks = [Task(payload=p) for p in payloads]
        with self._counter_lock:
            self._tasks_submitted += len(tasks)
        logger.info("Processing batch of %d tasks with %d workers",
                     len(tasks), self.max_workers)
        completed: List[Task] = []
        with ThreadPoolExecutor(max_workers=self.max_workers,
                                thread_name_prefix="Worker") as pool:
            futures = {pool.submit(self._execute_task, t): t for t in tasks}
            for future in as_completed(futures):
                try:
                    completed.append(future.result())
                except Exception as exc:
                    orig = futures[future]
                    orig.status = TaskStatus.FAILED
                    orig.error = str(exc)
                    completed.append(orig)
        return completed

    def fan_out_fan_in(self, payload: Any, num_subtasks: int = 4) -> Dict[str, Any]:
        """Split payload into subtasks, process concurrently, aggregate results."""
        logger.info("Fan-out: splitting into %d subtasks", num_subtasks)
        subtasks = [Task(payload={"parent": payload, "shard": i, "of": num_subtasks})
                    for i in range(num_subtasks)]
        results: List[Task] = []
        with ThreadPoolExecutor(max_workers=min(num_subtasks, self.max_workers),
                                thread_name_prefix="FanOut") as pool:
            futures = {pool.submit(self._execute_task, t): t for t in subtasks}
            for future in as_completed(futures):
                results.append(future.result())
        succeeded = [t for t in results if t.status == TaskStatus.COMPLETED]
        failed = [t for t in results if t.status == TaskStatus.FAILED]
        aggregated = {
            "parent_payload": payload, "total_subtasks": num_subtasks,
            "succeeded": len(succeeded), "failed": len(failed),
            "shard_results": [t.result for t in succeeded],
            "errors": [t.error for t in failed],
        }
        logger.info("Fan-in: %d/%d subtasks succeeded", len(succeeded), num_subtasks)
        return aggregated

    def run_pipeline(self, items: List[Any]) -> List[Any]:
        """Push items through a validate -> enrich -> finalize pipeline."""
        pipe = Pipeline(name="TaskPipeline")

        def validate(item):
            if item is None:
                raise ValueError("Null item rejected")
            return {"validated": True, "data": item}

        def enrich(item):
            item["enriched_at"] = time.monotonic()
            item["extra"] = hash(str(item["data"])) % 1000
            return item

        def finalize(item):
            item["finalized"] = True
            item["score"] = (item.get("extra", 0) * 7 + 13) % 100
            return item

        pipe.add_stage("validate", validate, workers=2)
        pipe.add_stage("enrich", enrich, workers=2)
        pipe.add_stage("finalize", finalize, workers=1)
        pipe.start()
        for item in items:
            pipe.submit(item)
        results = pipe.drain(timeout=15.0)
        results = [r for r in results if r is not Pipeline._SENTINEL]
        logger.info("Pipeline processed %d items, %d errors",
                     pipe.processed, len(pipe.errors))
        return results

    def stats(self) -> Dict[str, Any]:
        with self._counter_lock:
            return {"tasks_submitted": self._tasks_submitted,
                    "tasks_completed": self._tasks_completed,
                    "tasks_failed": self._tasks_failed,
                    "circuit_breaker": self.circuit_breaker.stats()}


def stress_test(num_tasks: int = 100, max_workers: int = 8):
    """Run a high-volume stress test to validate system stability."""
    logger.info("=== STRESS TEST: %d tasks, %d workers ===", num_tasks, max_workers)
    processor = TaskProcessor(max_workers=max_workers, failure_rate=0.20,
                              max_retries=2, circuit_threshold=8)
    start = time.monotonic()
    results = processor.process_batch([f"stress-{i}" for i in range(num_tasks)])
    elapsed = time.monotonic() - start
    succeeded = sum(1 for t in results if t.status == TaskStatus.COMPLETED)
    failed = sum(1 for t in results if t.status == TaskStatus.FAILED)
    logger.info("Stress test: %.2fs, %d ok, %d failed, %.1f tasks/sec",
                elapsed, succeeded, failed, num_tasks / max(elapsed, 0.001))
    logger.info("Circuit breaker: %s", processor.circuit_breaker.stats())
    return processor.stats()


def main():
    print("=" * 70)
    print("  Week 4 Capstone: Distributed Task Processing System")
    print("=" * 70)

    processor = TaskProcessor(max_workers=4, failure_rate=0.10,
                              max_retries=2, circuit_threshold=5)

    # 1. Batch processing
    print("\n--- 1. Batch Processing (12 tasks) ---")
    batch_results = processor.process_batch([f"order-{i:03d}" for i in range(12)])
    for t in batch_results[:5]:
        print(f"  Task {t.task_id}: {t.status.name:>10}  retries={t.retries}")
    if len(batch_results) > 5:
        print(f"  ... and {len(batch_results) - 5} more tasks")

    # 2. Fan-out / fan-in
    print("\n--- 2. Fan-Out / Fan-In Aggregation ---")
    agg = processor.fan_out_fan_in("big-report-2024", num_subtasks=6)
    print(f"  Succeeded: {agg['succeeded']}/{agg['total_subtasks']}")
    print(f"  Failed:    {agg['failed']}/{agg['total_subtasks']}")
    if agg["shard_results"]:
        print(f"  Sample shard: {agg['shard_results'][0]}")

    # 3. Pipeline processing
    print("\n--- 3. Pipeline Processing ---")
    pipe_results = processor.run_pipeline([f"event-{i}" for i in range(10)])
    for item in pipe_results[:4]:
        print(f"  {item}")
    if len(pipe_results) > 4:
        print(f"  ... and {len(pipe_results) - 4} more items")

    # 4. Circuit breaker stats
    print("\n--- 4. Circuit Breaker Status ---")
    for k, v in processor.circuit_breaker.stats().items():
        print(f"  {k}: {v}")

    # 5. Overall stats
    print("\n--- 5. Processor Statistics ---")
    for k, v in processor.stats().items():
        if k != "circuit_breaker":
            print(f"  {k}: {v}")

    # 6. Stress test
    print("\n--- 6. Stress Test ---")
    st = stress_test(num_tasks=80, max_workers=8)
    print(f"  Final stats: {st}")

    print("\n" + "=" * 70)
    print("  Capstone demo complete.")
    print("=" * 70)


if __name__ == "__main__":
    main()
