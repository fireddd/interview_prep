"""
Exercise -- Day 71: Distributed Task Queue

Build the core components of a distributed task queue from scratch:
a message broker that accepts and dispatches tasks, workers with
exponential-backoff retry and dead-letter queue support, and
composable task chains (pipelines).

Concepts covered:
    - Task brokers and message passing between producers and consumers
    - Worker pools that pull tasks from a shared queue
    - Retry strategies with exponential backoff for transient failures
    - Dead letter queues for permanently failed tasks
    - Task chaining where one task's output feeds the next

All implementations use only the Python standard library.
"""

import threading, queue, time, uuid, enum
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

# ---- Quiz ----------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ = [
    {"question": "1. What is the primary role of a task broker?",
     "options": {"A": "Execute tasks directly on the broker node",
                 "B": "Accept tasks from producers, store them, deliver to workers",
                 "C": "Monitor CPU usage across worker machines",
                 "D": "Compile task code before sending it to workers"},
     "answer": "B",
     "explanation": "A broker receives task messages, persists them, and dispatches them to workers."},
    {"question": "2. Why prefer exponential backoff over fixed-interval retry?",
     "options": {"A": "It guarantees eventual success",
                 "B": "It reduces thundering-herd pressure on a recovering service",
                 "C": "It makes the code simpler",
                 "D": "It uses less memory"},
     "answer": "B",
     "explanation": "Progressive delays spread retry load so a recovering service is not overwhelmed."},
    {"question": "3. What is a dead letter queue (DLQ)?",
     "options": {"A": "Stores tasks that permanently failed after all retries",
                 "B": "A queue reserved for high-priority tasks",
                 "C": "A temporary buffer during broker restarts",
                 "D": "A queue that auto-deletes tasks after processing"},
     "answer": "A",
     "explanation": "A DLQ captures messages that failed after max retries for manual inspection."},
    {"question": "4. In chain A->B->C, what happens if B fails?",
     "options": {"A": "C executes with None",
                 "B": "A is re-executed from scratch",
                 "C": "The chain breaks; C does not execute",
                 "D": "C runs with A's result instead"},
     "answer": "C",
     "explanation": "A failure in any link halts the pipeline to prevent incorrect downstream results."},
    {"question": "5. Which statement about task queue workers is TRUE?",
     "options": {"A": "Workers must run on a different machine than the broker",
                 "B": "A worker can only process one task type",
                 "C": "Workers pull tasks from the broker and execute them independently",
                 "D": "Workers send results directly to the producer"},
     "answer": "C",
     "explanation": "Workers receive tasks from the broker, run them, and report results back."},
]

# ---- Shared helpers -------------------------------------------------------

class TaskStatus(enum.Enum):
    PENDING = "pending"; RUNNING = "running"; SUCCESS = "success"
    FAILED = "failed"; DEAD = "dead"

@dataclass
class Task:
    task_id: str; func: Callable; args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None; error: Optional[str] = None
    retries: int = 0; max_retries: int = 3

# ---- Exercise 1: InMemoryBroker -------------------------------------------

def exercise_1_task_broker():
    """
    Build an InMemoryBroker class with these methods:

        submit_task(func, *args, **kwargs) -> task_id (str)
            Create a Task with a uuid, store it in self.tasks,
            put it on an internal queue.Queue, and return the id.

        get_task(timeout=1) -> Task | None
            Pop the next task from the queue. Return None on timeout.

        store_result(task_id, result)
            Save the result in self.results dict.

    Also provide resubmit_task(task) to re-queue a task (used by workers).
    Initialize self.running = True and self.dead_letter_queue = [].

    Return the broker instance.
    """
    raise NotImplementedError("Complete exercise_1_task_broker")

# ---- Exercise 2: Worker with retry + DLQ ----------------------------------

def exercise_2_worker_retry():
    """
    Create a Worker class that continuously pulls tasks from a broker:

        - Call broker.get_task() in a loop (stop when broker.running is False).
        - On success: store the result via broker.store_result(), set
          task.status = TaskStatus.SUCCESS.
        - On exception:
            * Increment task.retries.
            * If retries < max_retries, sleep for base_delay * 2**retries
              (use base_delay=0.05) then resubmit the task.
            * Otherwise set task.status = TaskStatus.DEAD and append the
              task to broker.dead_letter_queue.

    Start the worker in a daemon thread. Return (broker, worker_thread).
    """
    raise NotImplementedError("Complete exercise_2_worker_retry")

# ---- Exercise 3: Task chaining --------------------------------------------

def exercise_3_task_chain():
    """
    Implement a TaskChain for composable pipelines:

        chain = TaskChain(add_one).then(double).then(to_string)
        result = chain.run(5)  # -> "result=12"

    Requirements:
        - __init__(func) stores the first function in self._steps.
        - .then(func) appends to _steps and returns self (fluent API).
        - .run(value) feeds value through each step sequentially.
          If any step raises, wrap it in ChainError(step_index,
          original_error) and re-raise.

    Define ChainError(Exception) with attrs step_index and original_error.
    Return (chain_instance, ChainError_class).
    """
    raise NotImplementedError("Complete exercise_3_task_chain")

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_task_broker():
    class InMemoryBroker:
        def __init__(self):
            self._queue = queue.Queue()
            self.results: Dict[str, Any] = {}
            self.tasks: Dict[str, Task] = {}
            self.running = True
            self.dead_letter_queue: List[Task] = []
        def submit_task(self, func, *args, **kwargs) -> str:
            tid = str(uuid.uuid4())
            t = Task(task_id=tid, func=func, args=args, kwargs=kwargs)
            self.tasks[tid] = t; self._queue.put(t); return tid
        def resubmit_task(self, task: Task):
            task.status = TaskStatus.PENDING; self._queue.put(task)
        def get_task(self, timeout=1) -> Optional[Task]:
            try: return self._queue.get(timeout=timeout)
            except queue.Empty: return None
        def store_result(self, task_id: str, result: Any):
            self.results[task_id] = result
    return InMemoryBroker()

def solution_2_worker_retry():
    broker = solution_1_task_broker()
    class Worker:
        def __init__(self, b, base_delay=0.05):
            self.broker = b; self.base_delay = base_delay
        def run(self):
            while self.broker.running:
                task = self.broker.get_task(timeout=0.2)
                if task is None: continue
                task.status = TaskStatus.RUNNING
                try:
                    res = task.func(*task.args, **task.kwargs)
                    task.status = TaskStatus.SUCCESS; task.result = res
                    self.broker.store_result(task.task_id, res)
                except Exception as exc:
                    task.retries += 1; task.error = str(exc)
                    if task.retries < task.max_retries:
                        time.sleep(self.base_delay * (2 ** task.retries))
                        self.broker.resubmit_task(task)
                    else:
                        task.status = TaskStatus.DEAD
                        self.broker.dead_letter_queue.append(task)
    w = Worker(broker)
    t = threading.Thread(target=w.run, daemon=True); t.start()
    return broker, t

def solution_3_task_chain():
    class ChainError(Exception):
        def __init__(self, step_index: int, original_error: Exception):
            self.step_index = step_index; self.original_error = original_error
            super().__init__(f"Chain failed at step {step_index}: {original_error}")
    class TaskChain:
        def __init__(self, func: Callable):
            self._steps: List[Callable] = [func]
        def then(self, func: Callable) -> "TaskChain":
            self._steps.append(func); return self
        def run(self, value: Any) -> Any:
            cur = value
            for i, step in enumerate(self._steps):
                try: cur = step(cur)
                except Exception as exc: raise ChainError(i, exc) from exc
            return cur
    chain = TaskChain(lambda x: x + 1).then(lambda x: x * 2).then(lambda x: f"result={x}")
    return chain, ChainError

# ===========================================================================
# Main
# ===========================================================================

if __name__ == "__main__":
    # Quiz
    print("=" * 60, "\nQUIZ\n" + "=" * 60)
    for q in QUIZ:
        print(f"\n{q['question']}")
        for k, v in q["options"].items(): print(f"  {k}. {v}")
        print(f"  --> {q['answer']}: {q['explanation']}")

    # Exercise 1
    print("\n" + "=" * 60, "\nExercise 1 -- InMemoryBroker\n" + "=" * 60)
    broker = solution_1_task_broker()
    t1 = broker.submit_task(lambda x, y: x + y, 3, 4)
    t2 = broker.submit_task(lambda s: s.upper(), "hello")
    for tid in (t1, t2):
        task = broker.get_task(); r = task.func(*task.args, **task.kwargs)
        broker.store_result(task.task_id, r)
    assert broker.results[t1] == 7 and broker.results[t2] == "HELLO"
    print(f"Results: {broker.results[t1]}, {broker.results[t2]} -- OK")

    # Exercise 2
    print("\n" + "=" * 60, "\nExercise 2 -- Worker retry + DLQ\n" + "=" * 60)
    counter = {"n": 0}
    def flaky(x):
        counter["n"] += 1
        if counter["n"] < 3: raise RuntimeError("transient")
        return x * 10
    b2, wt = solution_2_worker_retry()
    tid3 = b2.submit_task(flaky, 5); time.sleep(2)
    assert b2.results.get(tid3) == 50
    print(f"Flaky task succeeded after {counter['n']} attempts: {b2.results[tid3]}")
    tid4 = b2.submit_task(lambda: (_ for _ in ()).throw(ValueError("permanent")))
    time.sleep(2); b2.running = False; wt.join(timeout=3)
    assert any(t.task_id == tid4 for t in b2.dead_letter_queue)
    print(f"DLQ has {len(b2.dead_letter_queue)} task(s) -- OK")

    # Exercise 3
    print("\n" + "=" * 60, "\nExercise 3 -- Task chaining\n" + "=" * 60)
    chain, ChainError = solution_3_task_chain()
    assert chain.run(5) == "result=12"
    print(f"chain.run(5) = {chain.run(5)} -- OK")
    fc = type(chain)(lambda x: x + 1).then(lambda x: 1 / 0).then(lambda x: x)
    try: fc.run(10); assert False
    except ChainError as e:
        assert e.step_index == 1
        print(f"ChainError at step {e.step_index}: {e.original_error} -- OK")

    print("\nAll exercises verified successfully.")
