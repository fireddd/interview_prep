"""
Day 61: Lock-Free Queue (Michael-Scott)
========================================

Topics Covered:
    Michael-Scott queue, sentinel node, CAS enqueue/dequeue

1. The Michael-Scott Queue
---------------------------
The M&S queue (1996) is the foundational lock-free FIFO. Separate
head and tail so enqueue/dequeue rarely contend.

    [ tail ] --> [node] --> [node] <-- [ head ]

2. The Sentinel (Dummy) Node
------------------------------
A sentinel node at the front holds no data, eliminating the
empty-queue special case where both pointers would be None.

    Empty:   HEAD --> [sentinel] <-- TAIL
    One el:  HEAD --> [sentinel] --> [A] <-- TAIL

3. CAS Enqueue -- Two-Step Commit
-----------------------------------
    Step 1 -- CAS(tail.next, None, new_node):
        HEAD --> [sent] --> [B] --> [X]   (tail still on B!)
    Step 2 -- CAS(tail, B, X):
        HEAD --> [sent] --> [B] --> [X] <-- TAIL
    Between steps, tail "lags." Other threads HELP advance it.
4. CAS Dequeue -- Swing Head Forward
--------------------------------------
    CAS(head, sent, node_A) --> return A's data, A = new sentinel

5. Python Simulation vs Real Lock-Free
-----------------------------------------
Python lacks hardware CAS so we simulate it with a lock-protected
compare_and_swap. The algorithm is identical to C++ -- only the
CAS primitive differs.

    INTERVIEW: "How does a lock-free queue (Michael-Scott queue) work?" -->
    Separate head and tail pointers reduce contention since enqueue
    touches only tail and dequeue touches only head.  A sentinel (dummy)
    node eliminates the empty-queue special case.  Enqueue is a two-step
    commit: CAS(tail.next, None, newNode) then CAS(tail, oldTail,
    newNode).  Between steps, tail "lags" -- other threads HELP advance
    it before enqueuing their own node.  Dequeue swings head forward
    via CAS(head, sentinel, sentinel.next) and returns the value.

    INTERVIEW: "Why does the Michael-Scott queue use a sentinel node?" -->
    Without a sentinel, the empty queue has head=tail=None.  Enqueue
    and dequeue both need to handle this special case, introducing an
    extra CAS path and a risk of racing between the two pointers.  The
    sentinel means head always points to a valid node, so dequeue is
    always "swing head to head.next" -- simpler and fewer corner cases.
"""

import threading
import time
import collections

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates a lock-free queue using GIL-protected CAS operations.
# In production C/C++, you would use std::atomic for head/tail pointers with
# compare_exchange_weak instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


class Node:
    """A single node in the lock-free linked list."""
    __slots__ = ("value", "next")

    def __init__(self, value=None):
        self.value = value
        self.next = None


class AtomicReference:
    """Simulates an atomic pointer with compare-and-swap (CAS)."""

    def __init__(self, initial=None):
        self._value = initial
        self._lock = threading.Lock()

    def get(self):
        return self._value

    def compare_and_swap(self, expected, desired):
        with self._lock:
            if self._value is expected:
                self._value = desired
                return True
            return False


class MSQueue:
    """Michael-Scott lock-free queue with sentinel node."""

    def __init__(self):
        sentinel = Node()
        self.head = AtomicReference(sentinel)
        self.tail = AtomicReference(sentinel)

    def enqueue(self, value):
        new_node = Node(value)
        while True:
            tail = self.tail.get()
            next_node = tail.next
            if tail is self.tail.get():
                if next_node is None:
                    linked = False
                    with self.tail._lock:
                        if tail.next is None:
                            tail.next = new_node
                            linked = True
                    if linked:
                        self.tail.compare_and_swap(tail, new_node)
                        return
                else:
                    self.tail.compare_and_swap(tail, next_node)

    def dequeue(self):
        while True:
            head = self.head.get()
            tail = self.tail.get()
            first = head.next
            if head is self.head.get():
                if head is tail:
                    if first is None:
                        return None
                    self.tail.compare_and_swap(tail, first)
                else:
                    value = first.value
                    if self.head.compare_and_swap(head, first):
                        return value


# ---------------------------------------------------------------------------
# DEMO 1: Basic single-threaded FIFO
# ---------------------------------------------------------------------------

def demo_basic_operations():
    """Show that the MSQueue behaves as a correct FIFO queue."""
    print("=" * 60)
    print("DEMO 1: Basic Single-Threaded FIFO Operations")
    print("=" * 60)

    q = MSQueue()
    for item in ["alpha", "bravo", "charlie", "delta"]:
        q.enqueue(item)
        print(f"  enqueued: {item}")

    results = []
    while True:
        val = q.dequeue()
        if val is None:
            break
        results.append(val)
        print(f"  dequeued: {val}")

    assert results == ["alpha", "bravo", "charlie", "delta"]
    print(f"  FIFO order verified: {results}")
    assert q.dequeue() is None
    print("  Dequeue from empty queue returned None (correct)\n")


# ---------------------------------------------------------------------------
# DEMO 2: Multi-producer, multi-consumer correctness
# ---------------------------------------------------------------------------

def demo_concurrent_stress_test():
    """Verify no data loss or duplication under concurrency."""
    print("=" * 60)
    print("DEMO 2: Multi-Producer Multi-Consumer Stress Test")
    print("=" * 60)

    NUM_PRODUCERS, NUM_CONSUMERS, ITEMS_PER = 4, 4, 500
    q = MSQueue()
    produced, consumed = [], []
    prod_lock, cons_lock = threading.Lock(), threading.Lock()

    def producer(pid):
        for i in range(ITEMS_PER):
            item = f"P{pid}-{i}"
            q.enqueue(item)
            with prod_lock:
                produced.append(item)

    def consumer():
        local = []
        while True:
            val = q.dequeue()
            if val is not None:
                local.append(val)
            elif threading.active_count() <= NUM_CONSUMERS + 1:
                val = q.dequeue()
                if val is not None:
                    local.append(val)
                else:
                    break
        with cons_lock:
            consumed.extend(local)

    threads = ([threading.Thread(target=producer, args=(i,))
                for i in range(NUM_PRODUCERS)] +
               [threading.Thread(target=consumer)
                for _ in range(NUM_CONSUMERS)])
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    # Drain remaining
    while True:
        val = q.dequeue()
        if val is None:
            break
        consumed.append(val)

    lost = set(produced) - set(consumed)
    dupes = len(consumed) - len(set(consumed))
    print(f"  {NUM_PRODUCERS} producers x {ITEMS_PER} items, "
          f"{NUM_CONSUMERS} consumers")
    print(f"  Produced: {len(produced)}  Consumed: {len(consumed)}")
    print(f"  Lost: {len(lost)}  Duplicated: {dupes}  Time: {elapsed:.4f}s")
    assert len(lost) == 0 and dupes == 0
    print("  PASSED -- no data loss, no duplicates\n")


# ---------------------------------------------------------------------------
# DEMO 3: Visualizing the helping mechanism
# ---------------------------------------------------------------------------

def demo_helping_mechanism():
    """Instrument the queue to log when threads help advance tail."""
    print("=" * 60)
    print("DEMO 3: Visualizing the Tail-Helping Mechanism")
    print("=" * 60)

    help_events = []
    help_lock = threading.Lock()

    class InstrumentedMSQueue(MSQueue):
        def enqueue(self, value):
            new_node = Node(value)
            while True:
                tail = self.tail.get()
                next_node = tail.next
                if tail is self.tail.get():
                    if next_node is None:
                        linked = False
                        with self.tail._lock:
                            if tail.next is None:
                                tail.next = new_node
                                linked = True
                        if linked:
                            self.tail.compare_and_swap(tail, new_node)
                            return
                    else:
                        tid = threading.current_thread().name
                        with help_lock:
                            help_events.append(f"{tid} helped advance tail")
                        self.tail.compare_and_swap(tail, next_node)

    q = InstrumentedMSQueue()
    barrier = threading.Barrier(4)

    def rapid_enqueue(tid):
        barrier.wait()
        for i in range(100):
            q.enqueue(f"T{tid}-{i}")

    threads = [threading.Thread(target=rapid_enqueue, args=(i,),
                                name=f"Worker-{i}") for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    count = 0
    while q.dequeue() is not None:
        count += 1

    print(f"  Enqueued and dequeued: {count}")
    print(f"  Tail-help events: {len(help_events)}")
    for event in help_events[:5]:
        print(f"    -> {event}")
    if len(help_events) > 5:
        print(f"    ... and {len(help_events) - 5} more")
    if not help_events:
        print("  (No help events -- low contention this run)")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Lock-free vs lock-based throughput comparison
# ---------------------------------------------------------------------------

def demo_performance_comparison():
    """Compare MSQueue against a mutex-protected deque."""
    print("=" * 60)
    print("DEMO 4: Lock-Free vs Lock-Based Throughput")
    print("=" * 60)

    NUM_THREADS, OPS = 4, 2000

    class LockedQueue:
        def __init__(self):
            self._q = collections.deque()
            self._lock = threading.Lock()

        def enqueue(self, v):
            with self._lock:
                self._q.append(v)

        def dequeue(self):
            with self._lock:
                return self._q.popleft() if self._q else None

    def bench(factory, label):
        q = factory()

        def worker():
            for i in range(OPS):
                q.enqueue(i)
                q.dequeue()

        ts = [threading.Thread(target=worker) for _ in range(NUM_THREADS)]
        t0 = time.perf_counter()
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        elapsed = time.perf_counter() - t0
        ops_sec = (NUM_THREADS * OPS * 2) / elapsed
        print(f"  {label:28s} {elapsed:.4f}s  ({ops_sec:,.0f} ops/sec)")
        return elapsed

    t_lock = bench(LockedQueue, "Lock-based (deque + Lock)")
    t_free = bench(MSQueue, "Lock-free (Michael-Scott)")

    print()
    if t_free > t_lock:
        print(f"  Lock-based was ~{t_free / t_lock:.1f}x faster (expected under GIL).")
    else:
        print("  Lock-free was faster -- unusual under GIL!")
    print("  In C/C++ with real CAS, lock-free wins under contention.\n")


CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstddef>

// Michael-Scott lock-free queue with sentinel node.
// Replaces Python's MSQueue class. Uses CAS on head and tail.

struct MSNode {
    int value;
    std::atomic<MSNode*> next;
    MSNode(int v = 0) : value(v), next(nullptr) {}
};

class MSQueue {
    std::atomic<MSNode*> head_;
    std::atomic<MSNode*> tail_;

public:
    MSQueue() {
        MSNode* sentinel = new MSNode();  // dummy node
        head_.store(sentinel);
        tail_.store(sentinel);
    }

    void enqueue(int value) {
        MSNode* node = new MSNode(value);
        for (;;) {
            MSNode* tail = tail_.load(std::memory_order_acquire);
            MSNode* next = tail->next.load(std::memory_order_acquire);
            if (tail == tail_.load(std::memory_order_relaxed)) {
                if (next == nullptr) {
                    // Step 1: link new node after tail
                    if (tail->next.compare_exchange_weak(
                            next, node, std::memory_order_release))
                    {
                        // Step 2: advance tail (best effort)
                        tail_.compare_exchange_strong(
                            tail, node, std::memory_order_release);
                        return;
                    }
                } else {
                    // Tail lagging -- help advance it
                    tail_.compare_exchange_weak(
                        tail, next, std::memory_order_release);
                }
            }
        }
    }

    bool dequeue(int& out) {
        for (;;) {
            MSNode* head = head_.load(std::memory_order_acquire);
            MSNode* tail = tail_.load(std::memory_order_acquire);
            MSNode* next = head->next.load(std::memory_order_acquire);
            if (head == head_.load(std::memory_order_relaxed)) {
                if (head == tail) {
                    if (!next) return false;  // empty
                    tail_.compare_exchange_weak(tail, next);
                } else {
                    out = next->value;
                    if (head_.compare_exchange_weak(
                            head, next, std::memory_order_release))
                        return true;  // defer delete head (hazard ptrs)
                }
            }
        }
    }
};

// KEY: Two-phase enqueue (link, then advance tail). Helping mechanism
// ensures progress even if enqueueing thread stalls between phases.
"""

if __name__ == "__main__":
    print("\nDAY 61: LOCK-FREE QUEUE (MICHAEL-SCOTT)")
    print("=" * 60)
    print()

    demo_basic_operations()
    demo_concurrent_stress_test()
    demo_helping_mechanism()
    demo_performance_comparison()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("  1. The M&S queue separates head/tail so producers and")
    print("     consumers rarely contend with each other.")
    print("  2. A sentinel node eliminates empty-queue special cases.")
    print("  3. Enqueue is two-phase: CAS onto tail.next, then CAS")
    print("     tail forward. Between steps, tail 'lags.'")
    print("  4. The helping mechanism (advancing a lagging tail)")
    print("     guarantees system-wide lock-free progress.")
    print("  5. Python simulates CAS with locks; in C++ the same")
    print("     algorithm uses a single CMPXCHG instruction.")
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Michael & Scott, "Simple, Fast, and Practical Non-Blocking and Blocking
#   Concurrent Queue Algorithms" (1996, PDF) — the foundational M&S queue:
#   sentinel node, two-step enqueue, and the tail-helping mechanism —
#   https://www.cs.rochester.edu/~scott/papers/1996_PODC_queues.pdf
# - Dmitry Vyukov, 1024cores "Intrusive MPSC node-based queue" — a
#   production-grade lock-free queue with a line-by-line walkthrough of the
#   atomics involved —
#   https://www.1024cores.net/home/lock-free-algorithms/queues/intrusive-mpsc-node-based-queue
# =============================================================================
