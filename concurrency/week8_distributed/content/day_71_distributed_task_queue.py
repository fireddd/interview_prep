"""
Day 71: Distributed Task Queue
========================================

Topics Covered:
    task broker, workers, retry, dead letter queue, task chains

A distributed task queue lets you offload work from a main application
to background workers. Real systems like Celery or RQ use Redis or
RabbitMQ as brokers. Here we simulate the full architecture using
only stdlib threads and queues to learn the core mechanics.

1. The Broker (Central Task Queue)
-----------------------------------
The broker sits between producers and consumers. Producers submit
tasks; workers pull them off and execute them.

    Producer A ---\                      /--> Worker 1
    Producer B ---+--> [ BROKER QUEUE ] --+--> Worker 2
    Producer C ---/                      \--> Worker 3

The broker is a thread-safe queue. Multiple producers can enqueue
tasks concurrently, and multiple workers can dequeue them. The
broker decouples "who requests work" from "who does work."

2. Workers (Consumer Threads)
-----------------------------------
Each worker runs in its own thread (or process, in real systems).
It loops forever: pull a task, execute it, report the result.

    Worker loop:
    +---------------------------+
    | while running:            |
    |   task = broker.get()     |
    |   try:                    |
    |     result = execute(task)|
    |     results.put(result)   |
    |   except:                 |
    |     retry or dead-letter  |
    +---------------------------+

3. Retry Logic
-----------------------------------
Transient failures happen. A robust queue retries tasks a fixed
number of times with exponential backoff before giving up.

    Attempt 1 --> FAIL --> wait 1s
    Attempt 2 --> FAIL --> wait 2s
    Attempt 3 --> FAIL --> move to Dead Letter Queue

4. Dead Letter Queue (DLQ)
-----------------------------------
Tasks that exhaust all retries land here. The DLQ lets you inspect
failures later without losing data.

    BROKER ---> Worker ---> FAIL (max retries)
                              |
                              v
                     [ DEAD LETTER QUEUE ]
                              |
                       inspect / alert / manual replay

5. Task Chains (Pipelines)
-----------------------------------
Sometimes task B depends on the output of task A. A task chain
links tasks so each one feeds its result into the next.

    Task A --> result_a --> Task B(result_a) --> result_b --> Task C(result_b)

    +--------+      +--------+      +--------+
    | step 1 | ---> | step 2 | ---> | step 3 |
    +--------+      +--------+      +--------+

6. Priority Tasks
-----------------------------------
Not all tasks are equal. A priority queue lets urgent tasks
jump ahead of normal ones.

    HIGH priority ---> processed first
    LOW  priority ---> processed when high-priority queue is empty

    INTERVIEW: "Design a distributed task queue. What components do you need?" -->
    Four components: (1) a broker (message queue like Redis or RabbitMQ)
    that decouples producers from workers; (2) workers that poll the
    broker, execute tasks, and report results; (3) retry logic with
    exponential backoff for transient failures, plus a dead letter queue
    (DLQ) for tasks that exhaust retries; (4) a result store so callers
    can retrieve outcomes.  For ordering guarantees, use task chains
    where each task's output feeds the next.  For prioritization, use
    a priority queue so urgent tasks jump ahead.

    INTERVIEW: "What is a dead letter queue and why do you need one?" -->
    A DLQ captures messages that failed processing after a configurable
    number of retries.  Without a DLQ, a "poison" message (one that
    always fails) blocks the queue forever, stalling all downstream work.
    With a DLQ, failed messages are sidelined for inspection and manual
    replay, while the main queue keeps flowing.  In production, DLQs
    trigger alerts so engineers can investigate root causes.
"""

import threading
import time
import queue
import random
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional


# ---------------------------------------------------------------------------
# Core data structures
# ---------------------------------------------------------------------------

@dataclass
class Task:
    """Represents a unit of work in the distributed queue."""
    task_id: str
    func_name: str
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    max_retries: int = 3
    attempt: int = 0
    priority: int = 5  # lower number = higher priority

    def __lt__(self, other):
        """Allow ordering in a PriorityQueue."""
        return self.priority < other.priority


@dataclass
class TaskResult:
    """Outcome of executing a task."""
    task_id: str
    success: bool
    value: Any = None
    error: str = ""
    attempts: int = 0


# ---------------------------------------------------------------------------
# DEMO 1: Basic Broker and Workers
# ---------------------------------------------------------------------------

def demo_basic_broker_and_workers():
    """Demonstrates a simple task broker with multiple worker threads
    pulling tasks from a shared queue and reporting results."""

    print("=" * 60)
    print("DEMO: Basic Broker and Workers")
    print("=" * 60)

    # The broker is simply a thread-safe queue
    broker = queue.Queue()
    results = queue.Queue()
    shutdown_event = threading.Event()

    # Registry of functions workers can execute
    def add(a, b):
        time.sleep(random.uniform(0.05, 0.15))
        return a + b

    def multiply(a, b):
        time.sleep(random.uniform(0.05, 0.15))
        return a * b

    func_registry = {"add": add, "multiply": multiply}

    def worker(name):
        """Worker loop: pull tasks, execute, report results."""
        while not shutdown_event.is_set():
            try:
                task = broker.get(timeout=0.2)
            except queue.Empty:
                continue
            func = func_registry[task.func_name]
            result_val = func(*task.args, **task.kwargs)
            results.put(TaskResult(
                task_id=task.task_id,
                success=True,
                value=result_val,
                attempts=1,
            ))
            print(f"  [{name}] completed {task.func_name}{task.args} = {result_val}")
            broker.task_done()

    # Start 3 workers
    workers = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(f"Worker-{i}",), daemon=True)
        t.start()
        workers.append(t)

    # Producer: submit 8 tasks
    tasks_submitted = []
    for i in range(4):
        tid = f"add-{i}"
        broker.put(Task(task_id=tid, func_name="add", args=(i, i + 10)))
        tasks_submitted.append(tid)
    for i in range(4):
        tid = f"mul-{i}"
        broker.put(Task(task_id=tid, func_name="multiply", args=(i, 5)))
        tasks_submitted.append(tid)

    print(f"  Submitted {len(tasks_submitted)} tasks to broker\n")

    # Wait for all tasks to finish
    broker.join()
    shutdown_event.set()

    # Collect results
    collected = []
    while not results.empty():
        collected.append(results.get())
    print(f"\n  Results collected: {len(collected)}")
    for r in sorted(collected, key=lambda x: x.task_id):
        print(f"    {r.task_id}: {r.value}")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Retry Logic and Dead Letter Queue
# ---------------------------------------------------------------------------

def demo_retry_and_dead_letter_queue():
    """Demonstrates automatic retry with exponential backoff and a
    dead letter queue for permanently failed tasks."""

    print("=" * 60)
    print("DEMO: Retry Logic and Dead Letter Queue")
    print("=" * 60)

    broker = queue.Queue()
    result_queue = queue.Queue()
    dead_letter_queue = queue.Queue()
    shutdown_event = threading.Event()

    call_counts = {}
    call_lock = threading.Lock()

    def flaky_task(task_id):
        """Fails the first 2 times, succeeds on the 3rd."""
        with call_lock:
            call_counts[task_id] = call_counts.get(task_id, 0) + 1
            count = call_counts[task_id]
        if count < 3:
            raise RuntimeError(f"Transient error on attempt {count}")
        return f"success after {count} attempts"

    def always_fails(task_id):
        """Always raises an exception -- will land in DLQ."""
        raise RuntimeError("Permanent failure")

    func_registry = {"flaky_task": flaky_task, "always_fails": always_fails}

    def worker_with_retry(name):
        while not shutdown_event.is_set():
            try:
                task = broker.get(timeout=0.2)
            except queue.Empty:
                continue

            task.attempt += 1
            func = func_registry[task.func_name]
            try:
                val = func(task.task_id, *task.args, **task.kwargs)
                result_queue.put(TaskResult(
                    task_id=task.task_id, success=True,
                    value=val, attempts=task.attempt,
                ))
                print(f"  [{name}] {task.task_id} SUCCEEDED on attempt {task.attempt}")
            except Exception as exc:
                if task.attempt < task.max_retries:
                    backoff = 0.05 * (2 ** (task.attempt - 1))
                    print(f"  [{name}] {task.task_id} FAILED attempt {task.attempt}, "
                          f"retrying in {backoff:.2f}s...")
                    time.sleep(backoff)
                    broker.put(task)  # re-enqueue for retry
                else:
                    print(f"  [{name}] {task.task_id} EXHAUSTED retries -> Dead Letter Queue")
                    dead_letter_queue.put(TaskResult(
                        task_id=task.task_id, success=False,
                        error=str(exc), attempts=task.attempt,
                    ))
            finally:
                broker.task_done()

    # Start 2 workers
    for i in range(2):
        t = threading.Thread(target=worker_with_retry, args=(f"RetryWorker-{i}",), daemon=True)
        t.start()

    # Submit tasks
    broker.put(Task(task_id="flaky-1", func_name="flaky_task", max_retries=4))
    broker.put(Task(task_id="flaky-2", func_name="flaky_task", max_retries=4))
    broker.put(Task(task_id="doomed-1", func_name="always_fails", max_retries=3))
    print("  Submitted 3 tasks (2 flaky, 1 doomed)\n")

    broker.join()
    shutdown_event.set()

    # Report
    print("\n  -- Successful Results --")
    while not result_queue.empty():
        r = result_queue.get()
        print(f"    {r.task_id}: {r.value} (took {r.attempts} attempts)")

    print("  -- Dead Letter Queue --")
    while not dead_letter_queue.empty():
        r = dead_letter_queue.get()
        print(f"    {r.task_id}: {r.error} (after {r.attempts} attempts)")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Task Chains (Pipelines)
# ---------------------------------------------------------------------------

def demo_task_chains():
    """Demonstrates chaining tasks so the output of one step feeds
    into the next, forming a processing pipeline."""

    print("=" * 60)
    print("DEMO: Task Chains (Pipelines)")
    print("=" * 60)

    def step_fetch(url):
        """Simulate fetching data."""
        time.sleep(0.05)
        data = f"raw_data_from_{url}"
        print(f"  [step 1] Fetched: {data}")
        return data

    def step_parse(raw):
        """Simulate parsing raw data."""
        time.sleep(0.05)
        parsed = raw.upper().replace("RAW_DATA_FROM_", "")
        print(f"  [step 2] Parsed: {parsed}")
        return parsed

    def step_store(parsed):
        """Simulate storing the result."""
        time.sleep(0.05)
        record = {"id": uuid.uuid4().hex[:8], "value": parsed, "stored": True}
        print(f"  [step 3] Stored: {record}")
        return record

    class TaskChain:
        """Runs a list of callables as a pipeline, threading results."""

        def __init__(self, steps: List[Callable]):
            self.steps = steps

        def execute(self, initial_input):
            value = initial_input
            for i, step in enumerate(self.steps):
                value = step(value)
            return value

    chain = TaskChain(steps=[step_fetch, step_parse, step_store])

    # Run multiple chains concurrently
    results = {}
    lock = threading.Lock()

    def run_chain(chain_id, url):
        result = chain.execute(url)
        with lock:
            results[chain_id] = result

    urls = ["example.com/api", "data.org/feed", "service.io/v2"]
    threads = []
    for i, url in enumerate(urls):
        t = threading.Thread(target=run_chain, args=(f"chain-{i}", url))
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    print("\n  -- Chain Results --")
    for cid, res in sorted(results.items()):
        print(f"    {cid}: {res}")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Priority Task Queue
# ---------------------------------------------------------------------------

def demo_priority_queue():
    """Demonstrates a priority-based task queue where high-priority
    tasks are processed before low-priority ones."""

    print("=" * 60)
    print("DEMO: Priority Task Queue")
    print("=" * 60)

    broker = queue.PriorityQueue()
    processing_order = []
    order_lock = threading.Lock()
    shutdown_event = threading.Event()

    def compute(name, duration):
        time.sleep(duration)
        return f"{name} done"

    func_registry = {"compute": compute}

    def priority_worker(name):
        while not shutdown_event.is_set():
            try:
                task = broker.get(timeout=0.2)
            except queue.Empty:
                continue
            func = func_registry[task.func_name]
            result = func(*task.args, **task.kwargs)
            with order_lock:
                processing_order.append((task.task_id, task.priority))
            print(f"  [{name}] priority={task.priority} {task.task_id}: {result}")
            broker.task_done()

    # Use a single worker so we can observe strict priority ordering
    t = threading.Thread(target=priority_worker, args=("PriorityWorker",), daemon=True)
    t.start()

    # Enqueue tasks with varying priorities (lower number = higher priority)
    # Enqueue them all before the worker starts processing substantially
    tasks_to_submit = [
        Task(task_id="low-report",     func_name="compute", args=("report", 0.05),     priority=10),
        Task(task_id="low-cleanup",    func_name="compute", args=("cleanup", 0.05),    priority=9),
        Task(task_id="medium-email",   func_name="compute", args=("email", 0.05),      priority=5),
        Task(task_id="high-alert",     func_name="compute", args=("alert", 0.05),      priority=1),
        Task(task_id="critical-fix",   func_name="compute", args=("hotfix", 0.05),     priority=0),
        Task(task_id="medium-log",     func_name="compute", args=("log", 0.05),        priority=5),
    ]

    for task in tasks_to_submit:
        broker.put(task)
    print(f"  Submitted {len(tasks_to_submit)} tasks with mixed priorities\n")

    broker.join()
    shutdown_event.set()
    t.join(timeout=1)

    print("\n  -- Processing Order (by priority) --")
    for i, (tid, pri) in enumerate(processing_order):
        print(f"    {i + 1}. [{pri:>2}] {tid}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 71: DISTRIBUTED TASK QUEUE")
    print("*" * 60)
    print()

    demo_basic_broker_and_workers()
    demo_retry_and_dead_letter_queue()
    demo_task_chains()
    demo_priority_queue()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. A BROKER decouples producers from consumers. Producers submit
       tasks without knowing which worker will handle them.

    2. WORKERS are independent threads (or processes) that pull tasks
       from the broker, execute them, and report results.

    3. RETRY with exponential backoff handles transient failures
       gracefully. Set a max-retry limit to avoid infinite loops.

    4. A DEAD LETTER QUEUE captures permanently failed tasks so they
       can be inspected, debugged, or replayed later.

    5. TASK CHAINS let you compose multi-step pipelines where each
       step's output becomes the next step's input.

    6. PRIORITY QUEUES ensure urgent tasks are processed before
       less important ones, even if they arrive later.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RabbitMQ, "Work Queues" tutorial — the competing-consumers pattern with
#   acknowledgements and fair dispatch, exactly what today simulates —
#   https://www.rabbitmq.com/tutorials/tutorial-two-python
# - RabbitMQ, "Dead Letter Exchanges" — how failed or expired messages are
#   routed to a DLX for retry or inspection —
#   https://www.rabbitmq.com/docs/dlx
# - AWS, "Amazon SQS dead-letter queues" — how a managed broker isolates
#   poison messages after a maxReceiveCount, and how to redrive them —
#   https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html
# =============================================================================
