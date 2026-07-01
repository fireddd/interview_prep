"""
Exercise -- Day 61: Lock-Free Queue
====================================

A lock-free queue lets threads enqueue/dequeue without holding a mutex.
The Michael-Scott queue (1996) uses compare-and-swap (CAS) on atomic
head/tail pointers.  Python lacks hardware CAS, so we emulate it with
a tiny lock protecting only the pointer swap.

QUIZ SECTION
------------
Q1: In the Michael-Scott queue, what structure connects the nodes?
    A) A doubly-linked list    B) A singly-linked list with "next" refs
    C) A circular buffer       D) A binary heap ordered by time

Q2: Why does the Michael-Scott queue use a sentinel (dummy) node?
    A) To store overflow items     B) So enqueue/dequeue rarely
       touch the same pointer      C) To hold a global mutex
    D) To count enqueued items

Q3: In an MPMC stress test, how do you verify correctness?
    A) Check that the queue is empty after all threads finish
    B) Compare the multiset of dequeued items against enqueued items
    C) Ensure each thread dequeued the same count
    D) Measure throughput and reject runs below a threshold

Q4: What does "bounded" mean for a concurrent queue?
    A) Only one thread may use it  B) Fixed max capacity; blocks or
       rejects enqueues when full  C) Discards oldest on overflow
    D) Can only hold one data type

Q5: In a ring-buffer queue, how is the next index computed?
    A) index + 1, resetting at a sentinel  B) (index+1) % capacity
    C) index * 2, doubling for amortized growth
    D) hash(item) % capacity

QUIZ ANSWERS
------------
Q1: B -- Singly-linked; each node has a value and a "next" pointer.
Q2: B -- The sentinel separates head/tail, reducing contention.
Q3: B -- Collect all produced and consumed items, confirm multisets match.
Q4: B -- Bounded = fixed capacity with back-pressure on producers.
Q5: B -- Modular arithmetic wraps the index back to zero.
"""

import threading, time, collections

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- Michael-Scott Queue (CAS-emulated)
# ---------------------------------------------------------------------------
# Create Node (.value, .next) and MSQueue with __init__ (sentinel, Lock),
# _cas(obj, attr, expected, desired), enqueue(value), dequeue().
# Smoke-test: enqueue 1-5, dequeue all, confirm FIFO order.

def exercise_1_michael_scott_queue():
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 2 -- MPMC Stress Test
# ---------------------------------------------------------------------------
# Spawn num_producers threads each enqueuing (pid, seq) tuples and
# num_consumers draining until a "done" event + empty queue.
# Verify multisets match.  Return (produced, consumed, passed_bool).

def exercise_2_mpmc_stress_test(queue, num_producers=4, num_consumers=4,
                                items_per_producer=500):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Bounded Lock-Free Ring-Buffer Queue
# ---------------------------------------------------------------------------
# Fixed-size ring buffer with Condition-based back-pressure.
# enqueue raises Full on timeout; dequeue raises Empty on timeout.
# Smoke-test: fill to capacity, confirm Full, dequeue one, re-enqueue.

def exercise_3_bounded_ring_queue():
    pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
class _Node:
    __slots__ = ("value", "next")
    def __init__(self, value=None):
        self.value = value
        self.next = None
class MSQueue:
    def __init__(self):
        s = _Node()
        self.head = self.tail = s
        self._lock = threading.Lock()

    def _cas(self, obj, attr, expected, desired):
        with self._lock:
            if getattr(obj, attr) is expected:
                setattr(obj, attr, desired)
                return True
            return False

    def enqueue(self, value):
        node = _Node(value)
        while True:
            tail = self.tail
            nxt = tail.next
            if tail is not self.tail:
                continue
            if nxt is None:
                if self._cas(tail, "next", None, node):
                    self._cas(self, "tail", tail, node)
                    return
            else:
                self._cas(self, "tail", tail, nxt)

    def dequeue(self):
        while True:
            head, tail = self.head, self.tail
            nxt = head.next
            if head is not self.head:
                continue
            if nxt is None:
                return None
            if head is tail:
                self._cas(self, "tail", tail, nxt)
                continue
            val = nxt.value
            if self._cas(self, "head", head, nxt):
                return val
def solution_1():
    q = MSQueue()
    for i in range(1, 6):
        q.enqueue(i)
    results = []
    while (v := q.dequeue()) is not None:
        results.append(v)
    print("=== Solution 1: Michael-Scott Queue ===")
    print(f"  Enqueued: [1, 2, 3, 4, 5]  Dequeued: {results}")
    assert results == [1, 2, 3, 4, 5]
    print("  FIFO order verified.\n")
    return q

def solution_2():
    q = MSQueue()
    NP, NC, IPP = 4, 4, 500
    produced, consumed = [], []
    plk, clk = threading.Lock(), threading.Lock()
    done = threading.Event()

    def producer(pid):
        local = [(pid, s) for s in range(IPP)]
        for it in local:
            q.enqueue(it)
        with plk: produced.extend(local)

    def consumer():
        local = []
        while True:
            item = q.dequeue()
            if item is not None:
                local.append(item)
            elif done.is_set():
                while (item := q.dequeue()) is not None:
                    local.append(item)
                break
            else:
                time.sleep(0.0001)
        with clk: consumed.extend(local)

    threads_p = [threading.Thread(target=producer, args=(i,)) for i in range(NP)]
    threads_c = [threading.Thread(target=consumer) for _ in range(NC)]
    for t in threads_c + threads_p:
        t.start()
    for t in threads_p:
        t.join()
    done.set()
    for t in threads_c:
        t.join()
    pm, cm = collections.Counter(produced), collections.Counter(consumed)
    ok = pm == cm
    print("=== Solution 2: MPMC Stress Test ===")
    print(f"  {NP} producers x {IPP} items, {NC} consumers")
    print(f"  Produced: {len(produced)}  Consumed: {len(consumed)}  Match: {ok}")
    assert ok
    print()
    return pm, cm, ok

class Full(Exception):
    pass

class Empty(Exception):
    pass

class BoundedQueue:
    def __init__(self, capacity):
        self.capacity = capacity
        self.buf = [None] * capacity
        self.head = self.tail = self.count = 0
        self._lock = threading.Lock()
        self._not_full = threading.Condition(self._lock)
        self._not_empty = threading.Condition(self._lock)

    def enqueue(self, value, timeout=None):
        with self._not_full:
            if not self._not_full.wait_for(
                    lambda: self.count < self.capacity, timeout=timeout):
                raise Full("Queue is full")
            self.buf[self.tail % self.capacity] = value
            self.tail += 1
            self.count += 1
            self._not_empty.notify()

    def dequeue(self, timeout=None):
        with self._not_empty:
            if not self._not_empty.wait_for(
                    lambda: self.count > 0, timeout=timeout):
                raise Empty("Queue is empty")
            value = self.buf[self.head % self.capacity]
            self.head += 1
            self.count -= 1
            self._not_full.notify()
            return value

def solution_3():
    bq = BoundedQueue(4)
    for i in range(4):
        bq.enqueue(i)
    print("=== Solution 3: Bounded Ring-Buffer Queue ===")
    print(f"  Capacity 4, filled with [0,1,2,3]")
    try:
        bq.enqueue(99, timeout=0.05)
        assert False, "Full not raised"
    except Full:
        print("  5th enqueue correctly raised Full.")
    val = bq.dequeue()
    bq.enqueue(99)
    print(f"  Dequeued {val}, enqueued 99 in freed slot.")
    results = [bq.dequeue() for _ in range(4)]
    print(f"  Drained: {results}")
    assert results == [1, 2, 3, 99]
    try:
        bq.dequeue(timeout=0.05)
        assert False, "Empty not raised"
    except Empty:
        print("  Dequeue on empty correctly raised Empty.\n")
    return bq

# ===================================================================
if __name__ == "__main__":
    print("Day 43 -- Lock-Free Queue\n")
    t0 = time.perf_counter()
    solution_1()
    solution_2()
    solution_3()
    print(f"All solutions completed in {time.perf_counter() - t0:.3f}s")
