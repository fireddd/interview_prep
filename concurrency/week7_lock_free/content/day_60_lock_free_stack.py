"""
Day 60: Lock-Free Stack (Treiber Stack)
========================================

Topics Covered:
    Treiber stack algorithm, CAS push/pop

1. What is a Treiber Stack?
   -------------------------
   A singly-linked LIFO stack where push and pop use Compare-And-Swap (CAS)
   instead of locks. Keep a shared pointer to the top; each operation reads
   the current top, prepares the new state, then atomically swaps only if
   nobody else changed it first.

       Thread A (push 30)            Thread B (push 40)
       read top -> [20]->[10]        read top -> [20]->[10]
       CAS(top, [20], [30])  WIN     CAS(top, [20], [40])  FAIL
                                     retry -> CAS(top, [30], [40])  WIN
       Final: [40] -> [30] -> [20] -> [10]

2. CAS-Based Push
   -------------------------
       new_node = Node(value)
       while True:
           old_top = top                        # snapshot
           new_node.next = old_top              # link
           if CAS(top, old_top, new_node): return   # swing

       BEFORE:  top --> [30] --> [20] --> None
       new [50] --next--> [30]
       AFTER:   top --> [50] --> [30] --> [20] --> None

3. CAS-Based Pop
   -------------------------
       while True:
           old_top = top                        # snapshot
           if old_top is None: return EMPTY
           if CAS(top, old_top, old_top.next): return old_top.value

       BEFORE:  top --> [50] --> [30] --> [20] --> None
       AFTER:   top -----------> [30] --> [20] --> None

4. The ABA Problem
   -------------------------
   Thread A reads top=X, sleeps. Thread B pops X, pops Y, pushes X back.
   Thread A wakes: CAS sees top==X and succeeds, but the stack changed.
   Python's GC mitigates this; C/C++ uses hazard pointers or tags.

5. Contention, Back-Off, and Performance
   -------------------------
   Many threads failing CAS simultaneously waste cycles. Exponential
   back-off spreads retries: sleep(random(0, min(BASE*2^attempt, MAX))).
   Lock-free stacks avoid deadlock and priority inversion but trade
   blocking for spinning -- best on many-core systems with real CAS.

    INTERVIEW: "How does a lock-free stack (Treiber stack) work?" -->
    Keep a shared pointer to the top node.  Push: create a new node,
    set its next to the current top, then CAS(top, current, new).  If
    CAS fails (another thread changed top), re-read and retry.  Pop:
    read the current top, CAS(top, current, current.next).  No locks,
    no deadlock, no priority inversion.  The main hazard is the ABA
    problem: a CAS sees the expected value but the stack changed
    underneath.  Solutions include tagged pointers or hazard pointers.

    INTERVIEW: "What is the ABA problem and how do you solve it?" -->
    Thread A reads top=X, gets preempted.  Thread B pops X, pops Y,
    pushes X back.  Thread A wakes and CAS succeeds (top is X), but
    Y is gone -- the stack is corrupt.  Solutions: (1) tagged pointers
    that increment a counter on every CAS so the "same" pointer has a
    different tag, (2) hazard pointers that defer reclamation until no
    thread holds a reference, (3) in GC languages like Python/Java, the
    GC prevents reuse of the same node, largely avoiding ABA.
"""

import threading
import time
import random

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates a lock-free stack using GIL-protected CAS operations.
# In production C/C++, you would use std::atomic for the top pointer with
# compare_exchange_weak instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


class Node:
    """A singly-linked node for our stack implementations."""
    __slots__ = ("value", "next")

    def __init__(self, value, next_node=None):
        self.value = value
        self.next = next_node


class TreiberStack:
    """Lock-free stack using compare-and-swap semantics.
    CAS is simulated with a tiny lock; the algorithm structure is identical
    to a real lock-free implementation."""

    def __init__(self):
        self._top = None
        self._cas_lock = threading.Lock()
        self.push_retries = 0
        self.pop_retries = 0

    def _cas(self, expected, desired):
        """Simulate an atomic compare-and-swap on self._top."""
        with self._cas_lock:
            if self._top is expected:
                self._top = desired
                return True
            return False

    def push(self, value):
        """Lock-free push using CAS retry loop."""
        new_node = Node(value)
        while True:
            old_top = self._top
            new_node.next = old_top
            if self._cas(old_top, new_node):
                return
            self.push_retries += 1

    def pop(self):
        """Lock-free pop using CAS retry loop. Returns None if empty."""
        while True:
            old_top = self._top
            if old_top is None:
                return None
            new_top = old_top.next
            if self._cas(old_top, new_top):
                return old_top.value
            self.pop_retries += 1

    def is_empty(self):
        return self._top is None

    def to_list(self):
        """Snapshot the stack into a list (top-first)."""
        result, node = [], self._top
        while node is not None:
            result.append(node.value)
            node = node.next
        return result


class LockedStack:
    """A traditional mutex-based stack for comparison."""

    def __init__(self):
        self._top = None
        self._lock = threading.Lock()

    def push(self, value):
        with self._lock:
            self._top = Node(value, self._top)

    def pop(self):
        with self._lock:
            if self._top is None:
                return None
            value = self._top.value
            self._top = self._top.next
            return value

    def is_empty(self):
        return self._top is None


def demo_basic_treiber_operations():
    """Demonstrate basic push and pop on a Treiber stack."""
    print("=" * 60)
    print("DEMO: Basic Treiber Stack Push / Pop")
    print("=" * 60)

    stack = TreiberStack()

    for val in [10, 20, 30, 40]:
        stack.push(val)
        print(f"  push({val})  =>  stack (top-first): {stack.to_list()}")

    print()
    while not stack.is_empty():
        val = stack.pop()
        print(f"  pop() => {val}   remaining: {stack.to_list()}")

    print(f"\n  Pop from empty stack => {stack.pop()}")
    print()


def demo_concurrent_push_pop():
    """Run many threads pushing and popping concurrently to verify that
    the Treiber stack never loses or duplicates items."""
    print("=" * 60)
    print("DEMO: Concurrent Push/Pop Correctness Test")
    print("=" * 60)

    stack = TreiberStack()
    num_threads = 8
    items_per_thread = 500
    popped_values = [[] for _ in range(num_threads)]
    barrier = threading.Barrier(num_threads)

    def worker(tid):
        barrier.wait()
        base = tid * items_per_thread
        for i in range(items_per_thread):
            stack.push(base + i)
        for i in range(items_per_thread):
            val = stack.pop()
            if val is not None:
                popped_values[tid].append(val)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    total_pushed = num_threads * items_per_thread
    total_popped = sum(len(pv) for pv in popped_values)
    remaining = stack.to_list()

    print(f"  {num_threads} threads x {items_per_thread} items = {total_pushed} total")
    print(f"  Popped: {total_popped}, remaining: {len(remaining)}, "
          f"accounted: {total_popped + len(remaining)}")

    all_values = sorted(remaining)
    for pv in popped_values:
        all_values.extend(pv)
    all_values.sort()
    is_correct = (all_values == list(range(total_pushed)))
    print(f"  All values accounted for, no duplicates: {is_correct}")
    print(f"  CAS retries -- push: {stack.push_retries}, pop: {stack.pop_retries}")
    print(f"  Elapsed: {elapsed:.4f}s")
    print()


def demo_backoff_under_contention():
    """Compare raw CAS spinning vs. exponential back-off under heavy
    contention to show how back-off reduces wasted retries."""
    print("=" * 60)
    print("DEMO: Exponential Back-Off Under Contention")
    print("=" * 60)

    class BackoffTreiberStack(TreiberStack):
        BASE_DELAY = 0.00001   # 10 microseconds
        MAX_DELAY = 0.001      # 1 millisecond

        def push(self, value):
            new_node = Node(value)
            attempt = 0
            while True:
                old_top = self._top
                new_node.next = old_top
                if self._cas(old_top, new_node):
                    return
                self.push_retries += 1
                time.sleep(random.uniform(0, min(self.BASE_DELAY * (2 ** attempt),
                                                  self.MAX_DELAY)))
                attempt += 1

        def pop(self):
            attempt = 0
            while True:
                old_top = self._top
                if old_top is None:
                    return None
                if self._cas(old_top, old_top.next):
                    return old_top.value
                self.pop_retries += 1
                time.sleep(random.uniform(0, min(self.BASE_DELAY * (2 ** attempt),
                                                  self.MAX_DELAY)))
                attempt += 1

    num_threads, ops_per_thread = 8, 400

    for label, make_stack in [("Plain CAS", TreiberStack),
                              ("With Back-Off", BackoffTreiberStack)]:
        stack = make_stack()
        barrier = threading.Barrier(num_threads)

        def worker(s=stack, b=barrier):
            b.wait()
            for i in range(ops_per_thread):
                s.push(i)
            for i in range(ops_per_thread):
                s.pop()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_retries = stack.push_retries + stack.pop_retries
        total_ops = num_threads * ops_per_thread * 2
        print(f"  {label:16s} | ops: {total_ops:>6} | retries: {total_retries:>6} "
              f"| time: {elapsed:.4f}s")
    print()


def demo_treiber_vs_locked():
    """Benchmark the Treiber stack against a traditional locked stack."""
    print("=" * 60)
    print("DEMO: Treiber Stack vs. Locked Stack Benchmark")
    print("=" * 60)

    num_threads, ops_per_thread = 6, 2000

    for label, stack in [("Locked Stack", LockedStack()),
                         ("Treiber Stack", TreiberStack())]:
        barrier = threading.Barrier(num_threads)

        def worker(s=stack, b=barrier):
            b.wait()
            for i in range(ops_per_thread):
                s.push(i)
                s.pop()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        total_ops = num_threads * ops_per_thread * 2
        throughput = total_ops / elapsed
        extra = ""
        if isinstance(stack, TreiberStack):
            extra = (f" | retries: push={stack.push_retries}, "
                     f"pop={stack.pop_retries}")
        print(f"  {label:16s} | {total_ops} ops in {elapsed:.4f}s "
              f"| {throughput:,.0f} ops/s{extra}")

    print("\n  NOTE: On CPython the GIL serializes threads, so differences")
    print("  reflect locking overhead. In C/C++ lock-free structures")
    print("  shine on many-core machines.")
    print()


CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <cstddef>

// Treiber stack -- replaces Python's TreiberStack class.
// Uses std::atomic<Node*> and compare_exchange_weak for CAS.

struct Node {
    int value;
    Node* next;
    Node(int v) : value(v), next(nullptr) {}
};

class TreiberStack {
    std::atomic<Node*> top_{nullptr};

public:
    void push(int value) {
        Node* new_node = new Node(value);
        Node* old_top = top_.load(std::memory_order_relaxed);
        do {
            new_node->next = old_top;
            // compare_exchange_weak: if top_ == old_top, set to new_node.
            // On failure, old_top is updated to current top_ (re-read).
            // weak is OK here because we are in a retry loop.
        } while (!top_.compare_exchange_weak(
                     old_top, new_node,
                     std::memory_order_release,    // success: publish
                     std::memory_order_relaxed));   // failure: just retry
    }

    bool pop(int& out) {
        Node* old_top = top_.load(std::memory_order_acquire);
        do {
            if (!old_top) return false;  // empty
        } while (!top_.compare_exchange_weak(
                     old_top, old_top->next,
                     std::memory_order_acquire,
                     std::memory_order_relaxed));
        out = old_top->value;
        // WARNING: cannot delete old_top here (ABA problem).
        // Use hazard pointers or epoch-based reclamation to defer free.
        return true;
    }
};

// KEY: CAS retry loop on top_ pointer. No locks, no blocking.
// ABA problem: use tagged pointers (std::atomic<uintptr_t> with version).
"""


if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  DAY 60: LOCK-FREE STACK (TREIBER STACK)")
    print("*" * 60)
    print()

    demo_basic_treiber_operations()
    demo_concurrent_push_pop()
    demo_backoff_under_contention()
    demo_treiber_vs_locked()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("  1. The Treiber stack uses a CAS retry loop for push and pop,")
    print("     eliminating mutexes and avoiding deadlocks entirely.")
    print("  2. Push: link new node to current top, CAS the top pointer.")
    print("     Pop: read top and its successor, CAS top to successor.")
    print("  3. Lock-free means at least one thread always makes progress")
    print("     even if others stall -- no thread can block the system.")
    print("  4. The ABA problem is mitigated in GC languages like Python")
    print("     but requires hazard pointers or tagged pointers in C/C++.")
    print("  5. Exponential back-off on CAS failure reduces contention")
    print("     and wasted CPU cycles under heavy thread competition.")
    print()
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Treiber stack" — the canonical CAS-based lock-free stack,
#   its history, and the reclamation pitfalls —
#   https://en.wikipedia.org/wiki/Treiber_stack
# - Michael & Alexandrescu, "Lock-Free Data Structures with Hazard Pointers"
#   (2004, PDF) — how hazard pointers safely reclaim popped nodes without a GC
#   and defeat ABA in C/C++ —
#   https://erdani.com/publications/cuj-2004-12.pdf
# =============================================================================
