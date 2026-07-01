"""
Exercise -- Day 33: Lock-Free Concepts
=======================================
Lock-free programming lets multiple threads make progress without
traditional locks.  Python's GIL limits true lock-free structures,
but we can explore the core ideas: Compare-And-Swap (CAS), lock-free
stacks, and high-throughput queues.

QUIZ (5 MCQs) -- answer inline, then check QUIZ_ANSWERS.
EXERCISES (3) -- implement each TODO, then compare with SOLUTIONS.
"""

import threading
import time
from queue import Queue, SimpleQueue

# ---------------------------------------------------------------------------
# QUIZ
# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

QUIZ_QUESTIONS = """
Q1: What does CAS (Compare-And-Swap) do atomically?
    a) Locks a variable, updates it, then unlocks
    b) Compares a location to an expected value and swaps only if they match
    c) Swaps two memory locations unconditionally
    d) Copies a value from one thread's cache to another

Q2: Why is a lock-free stack typically implemented with CAS on the head?
    a) CAS is faster than any other CPU instruction
    b) It atomically redirects the head only if no other thread changed it
    c) Stacks cannot be implemented with locks
    d) CAS automatically handles memory reclamation

Q3: What happens when a CAS operation fails?
    a) The program crashes
    b) The thread sleeps until the value matches
    c) It returns False and the caller retries
    d) The OS kills the thread to avoid deadlock

Q4: Which stdlib queue is a simpler, faster, unbounded FIFO?
    a) queue.PriorityQueue   b) queue.LifoQueue
    c) queue.SimpleQueue     d) collections.deque

Q5: What is the ABA problem in lock-free programming?
    a) A reads A, B changes it to B then back to A, so A's CAS wrongly
       succeeds despite an intermediate state change
    b) Two threads always swap the same two values
    c) A deadlock that only occurs with three threads
    d) A memory leak caused by failed CAS retries
"""

QUIZ_ANSWERS = {"Q1": "b", "Q2": "b", "Q3": "c", "Q4": "c", "Q5": "a"}

# ---------------------------------------------------------------------------
# EXERCISE 1 -- CAS Counter
# ---------------------------------------------------------------------------
# Simulate a CAS counter.  increment() must:
#   1. Read the current value (old).
#   2. Attempt compare_and_swap(old, old + 1).
#   3. Retry if the CAS fails (another thread changed it first).

class CASCounter:
    """Thread-safe counter using simulated Compare-And-Swap."""

    def __init__(self):
        self._value = 0
        self._lock = threading.Lock()

    def get(self) -> int:
        return self._value

    def compare_and_swap(self, expected: int, new_value: int) -> bool:
        """Atomically set _value to new_value if _value == expected."""
        with self._lock:
            if self._value == expected:
                self._value = new_value
                return True
            return False

    def increment(self) -> None:
        """Increment using a CAS retry loop."""
        # TODO: implement
        pass

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Lock-Free Stack Simulation
# ---------------------------------------------------------------------------
# Implement push/pop on a singly-linked stack using CAS on the head.
# Nodes are (value, next_node) tuples.

class LockFreeStack:
    """Thread-safe stack using simulated CAS on the head pointer."""

    def __init__(self):
        self._head = None
        self._lock = threading.Lock()

    def compare_and_swap_head(self, expected, new_head):
        with self._lock:
            if self._head is expected:
                self._head = new_head
                return True
            return False

    def push(self, value) -> None:
        """Push value using a CAS retry loop."""
        # TODO: create node (value, old_head), CAS onto head
        pass

    def pop(self):
        """Pop top value (or None if empty) using CAS."""
        # TODO: CAS head to head[1], return head[0]
        pass

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Benchmark SimpleQueue vs Queue
# ---------------------------------------------------------------------------
# N producer threads each enqueue items_per_thread ints; N consumer threads
# each dequeue the same count.
# Return {"SimpleQueue": seconds, "Queue": seconds}.

def benchmark_queues(num_threads: int = 4, items_per_thread: int = 50_000):
    """Benchmark SimpleQueue vs Queue with producer/consumer threads."""
    # TODO: implement and return timing dict
    pass

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _sol_increment(self: CASCounter) -> None:
    while True:
        old = self._value
        if self.compare_and_swap(old, old + 1):
            return

def _sol_push(self: LockFreeStack, value) -> None:
    while True:
        old_head = self._head
        if self.compare_and_swap_head(old_head, (value, old_head)):
            return

def _sol_pop(self: LockFreeStack):
    while True:
        old_head = self._head
        if old_head is None:
            return None
        if self.compare_and_swap_head(old_head, old_head[1]):
            return old_head[0]

def _sol_benchmark(num_threads=4, items_per_thread=50_000):
    results = {}
    for label, QClass in [("SimpleQueue", SimpleQueue), ("Queue", Queue)]:
        q = QClass()
        def producer(q=q):
            for i in range(items_per_thread):
                q.put(i)
        def consumer(q=q):
            for _ in range(items_per_thread):
                q.get()
        threads = []
        start = time.perf_counter()
        for _ in range(num_threads):
            t = threading.Thread(target=producer); threads.append(t); t.start()
        for _ in range(num_threads):
            t = threading.Thread(target=consumer); threads.append(t); t.start()
        for t in threads:
            t.join()
        results[label] = round(time.perf_counter() - start, 4)
    return results

# ---------------------------------------------------------------------------
# Verification helpers
# ---------------------------------------------------------------------------

def _verify_cas_counter():
    c = CASCounter()
    ts = []
    for _ in range(8):
        t = threading.Thread(target=lambda: [c.increment() for _ in range(1000)])
        ts.append(t); t.start()
    for t in ts:
        t.join()
    ok = c.get() == 8000
    print(f"  CAS Counter: {'PASS' if ok else 'FAIL'} (expected=8000, got={c.get()})")

def _verify_stack():
    s = LockFreeStack()
    ts = []
    for v in range(200):
        t = threading.Thread(target=s.push, args=(v,)); ts.append(t); t.start()
    for t in ts:
        t.join()
    popped = []
    while (val := s.pop()) is not None:
        popped.append(val)
    ok = sorted(popped) == list(range(200))
    print(f"  Lock-Free Stack: {'PASS' if ok else 'FAIL'} ({len(popped)} items)")

def _verify_benchmark():
    r = benchmark_queues(num_threads=2, items_per_thread=10_000)
    if r and "SimpleQueue" in r and "Queue" in r:
        print(f"  Benchmark: PASS  SimpleQueue={r['SimpleQueue']}s  Queue={r['Queue']}s")
    else:
        print("  Benchmark: FAIL (returned None or missing keys)")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("Day 26: Lock-Free Concepts")
    print("=" * 60)

    print("\n--- Quiz Answers ---")
    for q, a in QUIZ_ANSWERS.items():
        print(f"  {q}: {a}")

    print("\n--- Exercise Verification ---")
    _verify_cas_counter()
    _verify_stack()
    _verify_benchmark()

    print("\n--- Full Benchmark ---")
    full = _sol_benchmark(num_threads=4, items_per_thread=50_000)
    for name, elapsed in full.items():
        print(f"  {name}: {elapsed}s")

    print("\nDone. Compare your code with the SOLUTIONS in this file.")
