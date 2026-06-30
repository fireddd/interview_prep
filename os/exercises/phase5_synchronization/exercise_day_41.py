"""
Exercise -- Day 41: Lock-Free Structures
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_41.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What does the CAS (Compare-And-Swap) instruction do atomically?
    A) It compares two memory locations and swaps their values
    B) It reads the current value at an address, compares it to an
       expected value, and only writes a new value if the current value
       matches the expected value -- all as one atomic operation
    C) It locks the memory bus and performs a swap
    D) It is a software-only construct implemented with mutexes

Q2: What is the ABA problem in lock-free programming?
    A) A thread accesses memory After, Before, and After a lock release
    B) A CAS succeeds because the value matches the expected value, but
       the value had changed from A to B and back to A between the read
       and the CAS -- the CAS cannot detect that an intervening
       modification occurred
    C) A deadlock between exactly three threads
    D) A memory leak caused by failed CAS operations

Q3: What is the difference between lock-free and wait-free algorithms?
    A) They are the same -- both guarantee no locks are used
    B) Lock-free: at least one thread makes progress in a finite number
       of steps (system-wide progress). Wait-free: EVERY thread
       completes in a bounded number of steps (per-thread progress).
       Wait-free is strictly stronger
    C) Lock-free uses CAS; wait-free uses FAA (fetch-and-add)
    D) Wait-free algorithms are always faster than lock-free ones

Q4: Why are per-CPU data structures useful in high-performance systems?
    A) Per-CPU data eliminates the need for any synchronization on the
       fast path -- each CPU accesses only its own data, with no cache
       line bouncing. Aggregation (e.g., summing counters) happens on
       the slow read path
    B) Per-CPU data uses less total memory
    C) Per-CPU data is required by the x86 architecture
    D) Per-CPU data is only useful in kernel space, not user space

Q5: What problem does epoch-based reclamation (EBR) solve for lock-free
    data structures?
    A) It solves the priority inversion problem
    B) It solves safe memory reclamation: a thread cannot free a node
       that other threads might still be accessing. EBR tracks which
       threads are in an active epoch and only reclaims memory once all
       threads have moved past the epoch in which the node was retired
    C) It prevents the ABA problem
    D) It eliminates the need for CAS operations

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  CAS(address, expected, desired) atomically: reads *address, if
        the value equals expected, writes desired and returns success;
        otherwise returns failure (and usually the current value). On
        x86, this is LOCK CMPXCHG. CAS is the fundamental building
        block of most lock-free algorithms. It provides both atomicity
        and an implicit full memory barrier on x86.

Q2 = B  Example: Thread 1 reads head=A, gets preempted. Thread 2 pops A,
        pops B, pushes A back. Thread 1 resumes, CAS(head, A, ...) succeeds
        because head is A again, but the list structure has changed.
        Thread 1 may now corrupt the data structure. Fix: use a version
        counter (tagged pointer) alongside the pointer, so CAS also
        checks the version. On x86-64, use the upper 16 bits of the
        pointer (since only 48 bits are used for addresses).

Q3 = B  Lock-free guarantees system-wide progress: even if one thread
        stalls, others continue. But individual threads may starve under
        high contention (CAS retry loops). Wait-free guarantees every
        thread completes in O(1) or O(n) steps regardless of contention.
        Wait-free is harder to implement and often slower in practice
        due to overhead. Most HFT systems use lock-free (not wait-free).

Q4 = A  Per-CPU counters are a classic example: each CPU increments its
        own counter with no atomic ops (just a regular store). When you
        need the total, you sum across all CPUs. The fast path (increment)
        is extremely fast -- no cache line bouncing, no atomics. The
        slow path (read) iterates all CPUs. Linux uses this extensively
        (percpu_counter). In HFT, per-thread statistics counters follow
        the same pattern.

Q5 = B  In lock-free structures, you cannot immediately free a removed
        node because concurrent readers may hold a reference to it.
        EBR divides time into epochs. When a thread enters the data
        structure, it records the current epoch. Nodes are retired into
        the current epoch's garbage list. Once ALL threads have observed
        an epoch transition (meaning no thread is in the old epoch),
        the retired nodes from two epochs ago can be safely freed.
        Hazard pointers are an alternative that tracks individual
        references rather than epochs.
"""

import threading
import time
import random
import collections

# =============================================================================
# EXERCISE 1: CAS-Based Atomic Counter
# =============================================================================
def cas_atomic_counter(num_threads=4, increments_per_thread=1000):
    """
    TODO: Implement an atomic counter using a CAS (compare-and-swap) loop
    instead of a mutex.

    Args:
        num_threads: int -- number of concurrent threads
        increments_per_thread: int -- how many times each thread increments

    Returns:
        dict with keys:
            "final_value": int -- the counter's final value
            "expected": int -- num_threads * increments_per_thread
            "correct": bool -- final_value == expected
            "total_cas_attempts": int -- total CAS attempts across all threads
            "total_cas_failures": int -- CAS failures (retries)
            "contention_ratio": float -- failures / attempts

    Notes:
        - Simulate CAS with a lock-protected compare-and-swap function:
          def cas(current_ref, expected, desired):
              atomically: if current_ref[0] == expected:
                  current_ref[0] = desired; return True
              else: return False
        - The increment loop: read current value, CAS(current, current+1).
          If CAS fails, retry (another thread modified the counter).
        - Also implement decrement the same way.
        - Track CAS failures to measure contention.
        - Compare performance with a simple Lock-based counter.

    Example:
        cas_atomic_counter(4, 1000) -> {"final_value": 4000, "correct": True}
    """
    pass


# =============================================================================
# EXERCISE 2: Lock-Free Stack (Treiber Stack)
# =============================================================================
def treiber_stack_test(num_threads=4, ops_per_thread=500):
    """
    TODO: Implement a lock-free stack using the Treiber stack algorithm.

    Args:
        num_threads: int -- number of concurrent threads
        ops_per_thread: int -- push/pop operations per thread

    Returns:
        dict with keys:
            "pushes": int -- total successful pushes
            "pops": int -- total successful pops
            "failed_pops": int -- pop attempts on empty stack
            "final_size": int -- elements remaining in stack
            "correct": bool -- pushes == pops + final_size
            "cas_retries": int -- total CAS retry count

    Notes:
        - Node class with value and next pointer.
        - Push: create new node, set node.next = head, CAS(head, old_head,
          new_node). Retry if CAS fails.
        - Pop: read head, if None return empty. Read head.next, CAS(head,
          old_head, head.next). Retry if CAS fails. Return old_head.value.
        - Use a simulated CAS (lock-protected) since Python lacks real CAS.
        - Each thread does a mix of pushes and pops.
        - Verify no items are lost or duplicated.

    Example:
        treiber_stack_test(4, 500) -> {"correct": True, "cas_retries": 123}
    """
    pass


# =============================================================================
# EXERCISE 3: ABA Problem Demonstrator
# =============================================================================
def aba_problem_demo():
    """
    TODO: Demonstrate the ABA problem and then fix it with a version
    counter (tagged pointer).

    Args:
        None

    Returns:
        dict with keys:
            "aba_detected": bool -- True if the ABA scenario was demonstrated
            "fix_applied": bool -- True if the version counter prevents ABA
            "scenario": str -- description of what happened
            "events": list of str -- step-by-step event log

    Notes:
        - Create a simple lock-free stack scenario:
          1. Thread 1 reads head = A (with A -> B -> C)
          2. Thread 1 is paused (simulated)
          3. Thread 2 pops A, pops B, pushes A back (head = A -> C)
          4. Thread 1 resumes, CAS(head, A, B) succeeds INCORRECTLY
             because head is still A, but B has been freed/reused
        - Show the incorrect outcome.
        - Fix: use a version/tag counter alongside the head pointer.
          CAS now checks both (head, version). Even though head == A,
          the version has changed, so CAS correctly fails.
        - Log each step to clearly show the problem and the fix.

    Example:
        aba_problem_demo()
        -> {"aba_detected": True, "fix_applied": True, ...}
    """
    pass


# =============================================================================
# EXERCISE 4: Per-CPU Counter with Sum-on-Read
# =============================================================================
def per_cpu_counter_test(num_cpus=4, increments_per_cpu=10000):
    """
    TODO: Implement a per-CPU counter where each "CPU" (thread) increments
    its own local counter, and a read operation sums all per-CPU values.

    Args:
        num_cpus: int -- number of simulated CPUs (threads)
        increments_per_cpu: int -- increments per CPU

    Returns:
        dict with keys:
            "expected_total": int -- num_cpus * increments_per_cpu
            "actual_total": int -- sum of all per-CPU counters
            "correct": bool -- expected_total == actual_total
            "per_cpu_values": list of int -- each CPU's local counter
            "increment_time_ns": float -- avg time per increment (ns)
            "read_time_ns": float -- avg time per read operation (ns)
            "speedup_vs_atomic": float -- ratio of atomic counter time
                to per-CPU counter time for increments

    Notes:
        - Each CPU has its own counter (no sharing on the increment path).
        - Increments are simple stores (no atomics, no locks).
        - Reading the total requires summing all per-CPU counters.
        - Compare the increment cost with an atomic (CAS-based) counter.
        - In real systems, per-CPU data is aligned to cache line boundaries
          (64 bytes) to prevent false sharing.
        - Demonstrate that increments are much faster than atomic counters,
          while reads are slower (but reads are infrequent).

    Example:
        per_cpu_counter_test(4, 10000)
        -> {"actual_total": 40000, "correct": True,
            "speedup_vs_atomic": 3.5}
    """
    pass


# =============================================================================
# EXERCISE 5: Lock-Free SPSC Ring Buffer
# =============================================================================
def spsc_ring_buffer_test(capacity=1024, num_items=10000):
    """
    TODO: Implement a single-producer single-consumer (SPSC) lock-free
    ring buffer.

    Args:
        capacity: int -- buffer capacity (should be power of 2)
        num_items: int -- total items to produce and consume

    Returns:
        dict with keys:
            "items_produced": int
            "items_consumed": int
            "correct": bool -- all items consumed in order, none lost
            "buffer_full_waits": int -- times producer waited (buffer full)
            "buffer_empty_waits": int -- times consumer waited (buffer empty)
            "throughput_ops_per_sec": float
            "consumed_values": list of int -- first 20 consumed values

    Notes:
        - Use a fixed-size array (list) with head and tail indices.
        - Producer writes at tail, advances tail.
        - Consumer reads at head, advances head.
        - No locks needed because there is exactly one producer and one
          consumer, and they access different indices.
        - Use modular arithmetic: index = raw_index % capacity.
        - Buffer is full when (tail + 1) % capacity == head.
        - Buffer is empty when head == tail.
        - The only synchronization needed is ensuring the producer's
          writes to the buffer are visible before the tail advance
          (release on tail write), and the consumer sees the tail update
          before reading the data (acquire on tail read).
        - In Python, the GIL provides sufficient ordering, but explain
          what barriers would be needed in C/C++.

    Example:
        spsc_ring_buffer_test(1024, 10000)
        -> {"correct": True, "throughput_ops_per_sec": 500000}
    """
    pass


# ============================================================================
#                              SOLUTIONS
# ============================================================================

def solution_cas_atomic_counter(num_threads=4, increments_per_thread=1000):
    """Solution: Atomic counter using CAS loop."""

    # Simulated CAS (uses a lock internally to simulate atomicity)
    cas_lock = threading.Lock()

    def compare_and_swap(ref, expected, desired):
        """
        Simulated CAS. In real hardware (x86):
            LOCK CMPXCHG [ref], desired
        This is a single atomic instruction with an implicit full barrier.
        """
        with cas_lock:
            if ref[0] == expected:
                ref[0] = desired
                return True
            return False

    counter = [0]  # mutable container to simulate a shared memory location
    total_attempts = [0]
    total_failures = [0]
    thread_local_attempts = [0] * num_threads
    stats_lock = threading.Lock()

    def worker(thread_id, iters):
        attempts = 0
        failures = 0
        for _ in range(iters):
            while True:
                attempts += 1
                current = counter[0]
                if compare_and_swap(counter, current, current + 1):
                    break
                failures += 1
        with stats_lock:
            total_attempts[0] += attempts
            total_failures[0] += failures
        thread_local_attempts[thread_id] = attempts

    print(f"  CAS-Based Atomic Counter")
    print(f"  Threads: {num_threads}, Increments/thread: "
          f"{increments_per_thread}")

    start = time.monotonic()
    threads = []
    for t in range(num_threads):
        thread = threading.Thread(target=worker,
                                  args=(t, increments_per_thread))
        threads.append(thread)
        thread.start()
    for t in threads:
        t.join()
    cas_elapsed = time.monotonic() - start

    expected = num_threads * increments_per_thread
    correct = counter[0] == expected
    contention = (total_failures[0] / total_attempts[0]
                  if total_attempts[0] > 0 else 0)

    # Compare with lock-based counter
    lock = threading.Lock()
    lock_counter = [0]

    def lock_worker(iters):
        for _ in range(iters):
            with lock:
                lock_counter[0] += 1

    start = time.monotonic()
    threads = []
    for t in range(num_threads):
        thread = threading.Thread(target=lock_worker,
                                  args=(increments_per_thread,))
        threads.append(thread)
        thread.start()
    for t in threads:
        t.join()
    lock_elapsed = time.monotonic() - start

    print(f"  Final value:       {counter[0]}")
    print(f"  Expected:          {expected}")
    print(f"  Correct:           {correct}")
    print(f"  CAS attempts:      {total_attempts[0]}")
    print(f"  CAS failures:      {total_failures[0]}")
    print(f"  Contention ratio:  {contention:.3f}")
    print(f"  Per-thread attempts: {thread_local_attempts}")
    print(f"  CAS time:          {cas_elapsed:.4f}s")
    print(f"  Lock time:         {lock_elapsed:.4f}s")
    print(f"\n  Note: In real C/C++, CAS-based counters are faster than")
    print(f"  mutexes for low contention. For high contention, use")
    print(f"  per-CPU counters (Exercise 4) or fetch-and-add (LOCK XADD).")

    return {
        "final_value": counter[0],
        "expected": expected,
        "correct": correct,
        "total_cas_attempts": total_attempts[0],
        "total_cas_failures": total_failures[0],
        "contention_ratio": contention,
    }


def solution_treiber_stack_test(num_threads=4, ops_per_thread=500):
    """Solution: Lock-free Treiber stack."""

    class Node:
        __slots__ = ['value', 'next']
        def __init__(self, value, nxt=None):
            self.value = value
            self.next = nxt

    class TreiberStack:
        """
        Lock-free stack using CAS on the head pointer.

        Push: new_node.next = head; CAS(head, old, new_node)
        Pop:  old_head = head; CAS(head, old_head, old_head.next)

        In real C/C++ (x86):
            Push: MOV [new_node.next], head; LOCK CMPXCHG [head], new_node
            Pop:  MOV old, [head]; MOV next, [old.next];
                  LOCK CMPXCHG [head], next

        Note: This simplified version does not handle the ABA problem.
        See Exercise 3 for ABA detection and mitigation.
        """
        def __init__(self):
            self._head = [None]  # mutable container for CAS simulation
            self._cas_lock = threading.Lock()
            self.cas_retries = 0

        def _cas(self, ref, expected, desired):
            with self._cas_lock:
                if ref[0] is expected:
                    ref[0] = desired
                    return True
                return False

        def push(self, value):
            node = Node(value)
            while True:
                old_head = self._head[0]
                node.next = old_head
                if self._cas(self._head, old_head, node):
                    return
                self.cas_retries += 1

        def pop(self):
            while True:
                old_head = self._head[0]
                if old_head is None:
                    return None  # empty
                new_head = old_head.next
                if self._cas(self._head, old_head, new_head):
                    return old_head.value
                self.cas_retries += 1

        def size(self):
            count = 0
            node = self._head[0]
            while node is not None:
                count += 1
                node = node.next
            return count

    stack = TreiberStack()
    push_count = [0]
    pop_count = [0]
    failed_pops = [0]
    push_lock = threading.Lock()
    pop_lock = threading.Lock()
    fail_lock = threading.Lock()

    def worker(thread_id, ops):
        local_push = 0
        local_pop = 0
        local_fail = 0
        for i in range(ops):
            if random.random() < 0.55:  # slightly more pushes
                stack.push(thread_id * 10000 + i)
                local_push += 1
            else:
                result = stack.pop()
                if result is not None:
                    local_pop += 1
                else:
                    local_fail += 1
        with push_lock:
            push_count[0] += local_push
        with pop_lock:
            pop_count[0] += local_pop
        with fail_lock:
            failed_pops[0] += local_fail

    print(f"  Treiber Stack (Lock-Free)")
    print(f"  Threads: {num_threads}, Ops/thread: {ops_per_thread}")

    start = time.monotonic()
    threads = []
    for t in range(num_threads):
        thread = threading.Thread(target=worker, args=(t, ops_per_thread))
        threads.append(thread)
        thread.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    final_size = stack.size()
    correct = push_count[0] == pop_count[0] + final_size

    print(f"  Pushes:         {push_count[0]}")
    print(f"  Pops:           {pop_count[0]}")
    print(f"  Failed pops:    {failed_pops[0]} (stack was empty)")
    print(f"  Final size:     {final_size}")
    print(f"  Conservation:   pushes == pops + remaining: {correct}")
    print(f"  CAS retries:    {stack.cas_retries}")
    print(f"  Elapsed:        {elapsed:.4f}s")
    print(f"  Throughput:     {(push_count[0]+pop_count[0])/elapsed:,.0f} "
          f"ops/sec")
    print(f"\n  Key: No mutex used -- only CAS on the head pointer.")
    print(f"  Retries occur when two threads race on push/pop simultaneously.")

    return {
        "pushes": push_count[0],
        "pops": pop_count[0],
        "failed_pops": failed_pops[0],
        "final_size": final_size,
        "correct": correct,
        "cas_retries": stack.cas_retries,
    }


def solution_aba_problem_demo():
    """Solution: Demonstrate ABA problem and fix with version counter."""

    events = []

    def log(msg):
        events.append(msg)
        print(f"    {msg}")

    # ---- Part 1: Demonstrate the ABA problem ----
    print("  Part 1: ABA Problem Demonstration")
    print("  Scenario: Lock-free stack with nodes A -> B -> C")
    print()

    class SimpleNode:
        def __init__(self, name, nxt=None):
            self.name = name
            self.next = nxt
        def __repr__(self):
            return f"Node({self.name})"

    # Initial stack: head -> A -> B -> C
    node_c = SimpleNode("C")
    node_b = SimpleNode("B", node_c)
    node_a = SimpleNode("A", node_b)
    head = [node_a]  # shared head pointer

    log("Initial: head -> A -> B -> C")

    # Thread 1 reads head = A, next = B (preparing to pop A)
    t1_old_head = head[0]
    t1_next = t1_old_head.next
    log(f"Thread 1: reads head={t1_old_head.name}, "
        f"next={t1_next.name} (wants to CAS head from A to B)")
    log("Thread 1: gets preempted...")

    # Thread 2: pop A, pop B, push A back
    log("Thread 2: pops A (head becomes B -> C)")
    head[0] = node_b  # pop A

    log("Thread 2: pops B (head becomes C)")
    head[0] = node_c  # pop B

    log("Thread 2: pushes A back (A -> C, head becomes A -> C)")
    node_a.next = node_c  # reuse A, point to C
    head[0] = node_a

    # Thread 1 resumes
    log("Thread 1: resumes, tries CAS(head, A, B)")
    # CAS checks: is head == A? YES (it's A again!)
    aba_cas_success = head[0] is t1_old_head
    log(f"Thread 1: CAS succeeds? {aba_cas_success} (head is A, matches!)")

    if aba_cas_success:
        # CAS succeeds, sets head = B, but B was freed/popped!
        head[0] = t1_next  # head = B
        log(f"Thread 1: head is now {head[0].name}, but B was already "
            f"popped!")
        log(f"CORRUPTION: head -> B, but B.next -> C in old state, "
            f"B may be freed")
        aba_detected = True
    else:
        aba_detected = False

    print()

    # ---- Part 2: Fix with version counter (tagged pointer) ----
    print("  Part 2: Fix with Version Counter (Tagged Pointer)")
    print()

    # Re-setup
    node_c2 = SimpleNode("C")
    node_b2 = SimpleNode("B", node_c2)
    node_a2 = SimpleNode("A", node_b2)
    head_tagged = [(node_a2, 0)]  # (pointer, version)

    def tagged_cas(ref, expected_ptr, expected_ver, new_ptr):
        """CAS that checks both pointer and version."""
        current_ptr, current_ver = ref[0]
        if current_ptr is expected_ptr and current_ver == expected_ver:
            ref[0] = (new_ptr, current_ver + 1)
            return True
        return False

    log("Initial: head -> A -> B -> C, version=0")

    # Thread 1 reads head
    t1_ptr, t1_ver = head_tagged[0]
    t1_next2 = t1_ptr.next
    log(f"Thread 1: reads head={t1_ptr.name}, version={t1_ver}")
    log("Thread 1: gets preempted...")

    # Thread 2: pop A, pop B, push A back (version increments each time)
    log("Thread 2: pops A (version becomes 1)")
    head_tagged[0] = (node_b2, 1)

    log("Thread 2: pops B (version becomes 2)")
    head_tagged[0] = (node_c2, 2)

    log("Thread 2: pushes A back (version becomes 3)")
    node_a2.next = node_c2
    head_tagged[0] = (node_a2, 3)

    # Thread 1 resumes
    log(f"Thread 1: resumes, tries CAS(head, A, version={t1_ver}, B)")
    fix_cas_result = tagged_cas(head_tagged, t1_ptr, t1_ver, t1_next2)
    log(f"Thread 1: CAS succeeds? {fix_cas_result}")

    if not fix_cas_result:
        current_ptr, current_ver = head_tagged[0]
        log(f"Thread 1: CAS correctly FAILED! Head is ({current_ptr.name}, "
            f"v{current_ver}), but expected v{t1_ver}")
        log("Thread 1: will retry pop with fresh head reading")
        fix_applied = True
    else:
        fix_applied = False

    print()
    print(f"  Summary:")
    print(f"    ABA detected (untagged CAS):  {aba_detected}")
    print(f"    Fix applied (tagged CAS):     {fix_applied}")
    print(f"    In x86-64: use upper 16 bits of pointer as version counter")
    print(f"    (only 48 bits used for addresses, 16 bits free for tagging)")
    print(f"    Alternative: DWCAS (double-width CAS) on 128-bit value")

    return {
        "aba_detected": aba_detected,
        "fix_applied": fix_applied,
        "scenario": ("ABA: CAS succeeded incorrectly without version counter; "
                     "tagged CAS correctly detected the version mismatch."),
        "events": events,
    }


def solution_per_cpu_counter_test(num_cpus=4, increments_per_cpu=10000):
    """Solution: Per-CPU counter with sum-on-read."""

    # Per-CPU counters: each "CPU" has its own counter
    # Aligned to cache line boundary (64 bytes) in real implementation
    # to prevent false sharing
    per_cpu = [0] * num_cpus
    # Padding would look like: per_cpu[i] at offset i * 64 bytes

    def increment(cpu_id):
        """Fast path: no atomics, no locks, just a local store."""
        per_cpu[cpu_id] += 1

    def read_total():
        """Slow path: sum all per-CPU values."""
        return sum(per_cpu)

    # Benchmark per-CPU increment
    def percpu_worker(cpu_id, iters):
        for _ in range(iters):
            increment(cpu_id)

    print(f"  Per-CPU Counter")
    print(f"  CPUs: {num_cpus}, Increments/CPU: {increments_per_cpu}")

    start = time.monotonic()
    threads = []
    for cpu in range(num_cpus):
        t = threading.Thread(target=percpu_worker,
                             args=(cpu, increments_per_cpu))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    percpu_elapsed = time.monotonic() - start

    total = read_total()
    expected = num_cpus * increments_per_cpu
    correct = total == expected

    # Benchmark read
    read_start = time.monotonic()
    for _ in range(10000):
        _ = read_total()
    read_elapsed = time.monotonic() - read_start

    # Benchmark atomic (CAS-based) counter for comparison
    cas_lock = threading.Lock()
    atomic_counter = [0]

    def cas_ref(ref, expected, desired):
        with cas_lock:
            if ref[0] == expected:
                ref[0] = desired
                return True
            return False

    def atomic_worker(iters):
        for _ in range(iters):
            while True:
                cur = atomic_counter[0]
                if cas_ref(atomic_counter, cur, cur + 1):
                    break

    start = time.monotonic()
    threads = []
    for _ in range(num_cpus):
        t = threading.Thread(target=atomic_worker,
                             args=(increments_per_cpu,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    atomic_elapsed = time.monotonic() - start

    inc_time_ns = (percpu_elapsed / (num_cpus * increments_per_cpu)) * 1e9
    read_time_ns = (read_elapsed / 10000) * 1e9
    speedup = atomic_elapsed / percpu_elapsed if percpu_elapsed > 0 else 0

    print(f"  Per-CPU values:      {per_cpu}")
    print(f"  Total (sum):         {total}")
    print(f"  Expected:            {expected}")
    print(f"  Correct:             {correct}")
    print(f"  Per-CPU inc time:    {percpu_elapsed:.4f}s "
          f"({inc_time_ns:.1f} ns/op)")
    print(f"  Atomic inc time:     {atomic_elapsed:.4f}s")
    print(f"  Read time (10K):     {read_elapsed:.4f}s "
          f"({read_time_ns:.1f} ns/read)")
    print(f"  Speedup vs atomic:   {speedup:.2f}x")
    print(f"\n  In real systems (C/C++):")
    print(f"    Per-CPU increment: ~1 ns (single store, no atomics)")
    print(f"    Atomic increment:  ~5-40 ns (LOCK XADD, cache line bounce)")
    print(f"    Key: align per-CPU data to 64-byte cache lines to avoid "
          f"false sharing")
    print(f"    Linux: DEFINE_PER_CPU(long, my_counter);")

    return {
        "expected_total": expected,
        "actual_total": total,
        "correct": correct,
        "per_cpu_values": list(per_cpu),
        "increment_time_ns": inc_time_ns,
        "read_time_ns": read_time_ns,
        "speedup_vs_atomic": speedup,
    }


def solution_spsc_ring_buffer_test(capacity=1024, num_items=10000):
    """Solution: Lock-free SPSC ring buffer."""

    class SPSCRingBuffer:
        """
        Single-Producer Single-Consumer lock-free ring buffer.

        Memory layout (power-of-2 capacity for fast modulo):
            [0] [1] [2] ... [capacity-1]
             ^               ^
             head (consumer)  tail (producer)

        Synchronization:
            - Producer writes buffer[tail], then advances tail with RELEASE
            - Consumer reads tail with ACQUIRE, then reads buffer[head]
            - Only one thread writes head, only one writes tail
            - No CAS needed! Just acquire/release on the indices.

        In C/C++ (x86):
            Producer: buffer[tail] = item; atomic_store_release(&tail, tail+1)
            Consumer: while (atomic_load_acquire(&tail) == head) spin;
                      item = buffer[head]; head++;

        Performance: ~2-5 ns per operation in C on modern x86.
        This is the standard pattern for HFT market data feed -> strategy
        communication.
        """

        def __init__(self, cap):
            self.capacity = cap
            self.buffer = [None] * cap
            self.head = 0  # read position (consumer)
            self.tail = 0  # write position (producer)
            self.full_waits = 0
            self.empty_waits = 0

        def push(self, item):
            """Producer: write item, advance tail. Block if full."""
            while True:
                next_tail = (self.tail + 1) % self.capacity
                if next_tail == self.head:
                    self.full_waits += 1
                    time.sleep(0)  # yield
                    continue
                self.buffer[self.tail] = item
                # RELEASE barrier here in C/C++: ensures buffer write
                # is visible before tail advance
                self.tail = next_tail
                return

        def pop(self):
            """Consumer: read item at head, advance head. Block if empty."""
            while True:
                # ACQUIRE barrier here in C/C++: ensures we see the
                # latest tail value and the corresponding buffer write
                if self.head == self.tail:
                    self.empty_waits += 1
                    time.sleep(0)  # yield
                    continue
                item = self.buffer[self.head]
                self.head = (self.head + 1) % self.capacity
                return item

    rb = SPSCRingBuffer(capacity)
    consumed = []
    consumed_lock = threading.Lock()

    print(f"  SPSC Ring Buffer (Lock-Free)")
    print(f"  Capacity: {capacity}, Items: {num_items}")

    def producer():
        for i in range(num_items):
            rb.push(i)

    def consumer():
        local = []
        for _ in range(num_items):
            item = rb.pop()
            local.append(item)
        with consumed_lock:
            consumed.extend(local)

    start = time.monotonic()
    prod_t = threading.Thread(target=producer)
    cons_t = threading.Thread(target=consumer)
    prod_t.start()
    cons_t.start()
    prod_t.join()
    cons_t.join()
    elapsed = time.monotonic() - start

    # Verify correctness: items should be in order, none lost
    correct = consumed == list(range(num_items))
    throughput = num_items / elapsed if elapsed > 0 else 0

    print(f"  Produced:         {num_items}")
    print(f"  Consumed:         {len(consumed)}")
    print(f"  In order:         {correct}")
    print(f"  Full waits:       {rb.full_waits}")
    print(f"  Empty waits:      {rb.empty_waits}")
    print(f"  Elapsed:          {elapsed:.4f}s")
    print(f"  Throughput:       {throughput:,.0f} ops/sec")
    print(f"  First 20 values: {consumed[:20]}")
    print(f"\n  Why SPSC is special for HFT:")
    print(f"    - No CAS, no atomics on x86 (store-release + load-acquire)")
    print(f"    - Predictable latency: ~2-5 ns per operation in C")
    print(f"    - Used for: market data feed -> strategy thread")
    print(f"    - Power-of-2 capacity: modulo becomes bitwise AND")
    print(f"    - Cache-friendly: sequential writes/reads")

    return {
        "items_produced": num_items,
        "items_consumed": len(consumed),
        "correct": correct,
        "buffer_full_waits": rb.full_waits,
        "buffer_empty_waits": rb.empty_waits,
        "throughput_ops_per_sec": throughput,
        "consumed_values": consumed[:20],
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 41: LOCK-FREE STRUCTURES")
    print("=" * 60)

    print("\n--- Solution 1: CAS-Based Atomic Counter ---")
    solution_cas_atomic_counter(num_threads=4, increments_per_thread=1000)

    print("\n--- Solution 2: Treiber Stack (Lock-Free) ---")
    solution_treiber_stack_test(num_threads=4, ops_per_thread=500)

    print("\n--- Solution 3: ABA Problem Demonstrator ---")
    solution_aba_problem_demo()

    print("\n--- Solution 4: Per-CPU Counter ---")
    solution_per_cpu_counter_test(num_cpus=4, increments_per_cpu=10000)

    print("\n--- Solution 5: SPSC Ring Buffer ---")
    solution_spsc_ring_buffer_test(capacity=1024, num_items=10000)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
