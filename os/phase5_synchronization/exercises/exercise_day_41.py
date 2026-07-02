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
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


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
# EXERCISE 5: Hazard Pointer Manager
# =============================================================================
def hazard_pointer_test(num_threads=4, num_operations=5000):
    """
    TODO: Implement a simple hazard pointer manager for safe memory
    reclamation in lock-free data structures.

    MINI-QUIZ (answer mentally before implementing):

    Q1: What problem do hazard pointers solve?
        Answer: Safe memory reclamation -- when a thread removes a node
        from a lock-free structure, it cannot immediately free the node
        because other threads may still hold a reference to it. Hazard
        pointers let each thread advertise which nodes it is currently
        accessing, so the retiring thread knows which nodes are safe to
        reclaim.

    Q2: How does a thread "protect" a pointer with a hazard pointer?
        Answer: The thread writes the pointer into its hazard pointer slot
        (a globally visible, per-thread variable). Before accessing the
        node, it re-validates that the node is still reachable (the
        pointer hasn't been swapped out). This publish-then-validate
        pattern ensures the reclaimer will see the hazard pointer before
        it frees the node.

    Q3: How does reclamation (scan) work?
        Answer: When a thread retires a node, it adds it to a thread-local
        retired list. Periodically, it scans all threads' hazard pointers,
        collects the set of protected pointers, and frees any retired node
        NOT in that set. The scan is O(H*T) where H = hazard pointers per
        thread and T = number of threads.

    Q4: Hazard pointers vs epoch-based reclamation (EBR)?
        Answer: Hazard pointers provide per-pointer granularity (never
        delay reclamation for uninvolved nodes) but have higher overhead
        per access (store + fence + validate). EBR is cheaper per access
        (just enter/exit epoch) but can delay reclamation if any thread
        stalls in a critical section. Hazard pointers are non-blocking;
        EBR is not (a stalled reader blocks all reclamation).

    Args:
        num_threads: int -- number of concurrent threads
        num_operations: int -- operations per thread

    Returns:
        dict with keys:
            "nodes_retired": int -- total nodes passed to retire()
            "nodes_reclaimed": int -- nodes actually freed by scan()
            "nodes_protected": int -- nodes that survived scan (still hazarded)
            "correct": bool -- no use-after-free occurred
            "scan_count": int -- number of scan() invocations

    Notes:
        - HazardPointerManager class with:
            - protect(thread_id, ptr): publish ptr in thread's HP slot
            - retire(ptr): add ptr to thread-local retired list
            - scan(): check all HP slots, free unprotected retired nodes
            - clear(thread_id): release thread's HP slot (set to None)
        - Each thread simulates: protect a node, read it, clear the HP,
          then retire old nodes.
        - Verify that no node is freed while another thread's HP points
          to it (no use-after-free).

    Example:
        hazard_pointer_test(4, 5000)
        -> {"correct": True, "nodes_retired": 20000, "nodes_reclaimed": 19500}
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python CAS simulation: ~1-10us per operation (lock overhead)
# C __sync_val_compare_and_swap: ~5-15ns per CAS (200-1000x faster)
# Python GIL serializes threads, hiding real contention patterns
# ─────────────────────────────────────────────────────────────────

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


def solution_hazard_pointer_test(num_threads=4, num_operations=5000):
    """Solution: Hazard pointer manager for safe memory reclamation."""

    class Node:
        """Simulated dynamically allocated node."""
        __slots__ = ['value', 'freed']
        _id_counter = 0

        def __init__(self, value):
            self.value = value
            self.freed = False  # Track if this node has been "freed"

    class HazardPointerManager:
        """
        Hazard pointer implementation for safe memory reclamation.

        Each thread gets one hazard pointer slot. Before accessing a node,
        the thread publishes the node's reference in its HP slot. When
        retiring a node, it goes into a per-thread retired list. A scan()
        pass checks all HP slots and only frees nodes that no thread is
        currently protecting.

        In real C/C++ (x86):
            protect:  atomic_store_release(&hp[tid], ptr)
                      (must be visible before the thread reads the node)
            scan:     collect all hp[i] with load-acquire, then free
                      any retired node not in the collected set

        Memory ordering:
            - The store to the HP slot must use release semantics so that
              the reclaimer's load-acquire of the HP slot sees it.
            - The reclaimer loads all HP slots with acquire before deciding
              which nodes to free.

        Compared to EBR (epoch-based reclamation):
            - HP: per-pointer protection, higher per-access cost (store +
              fence + revalidate), but reclamation is never blocked by a
              stalled thread.
            - EBR: per-epoch protection, lower per-access cost (just
              enter/exit epoch), but a stalled thread in a critical section
              blocks ALL reclamation.
        """

        def __init__(self, max_threads):
            self.max_threads = max_threads
            # One HP slot per thread (in real impl, could be K slots/thread)
            self.hp_slots = [None] * max_threads
            self.hp_lock = threading.Lock()  # protects hp_slots reads in scan

            # Per-thread retired lists
            self.retired = [[] for _ in range(max_threads)]
            self.retired_locks = [threading.Lock() for _ in range(max_threads)]

            # Stats
            self.nodes_retired = 0
            self.nodes_reclaimed = 0
            self.scan_count = 0
            self.stats_lock = threading.Lock()

            # Threshold: scan when retired list reaches this size
            self.scan_threshold = max_threads * 2

        def protect(self, thread_id, ptr):
            """
            Publish ptr in this thread's hazard pointer slot.

            In C/C++: atomic_store(&hp[tid], ptr); compiler_barrier();
            Then re-read the source to validate ptr is still reachable.
            If the source has changed, the protect is invalid -- retry.
            """
            self.hp_slots[thread_id] = ptr

        def clear(self, thread_id):
            """Release this thread's hazard pointer (done accessing node)."""
            self.hp_slots[thread_id] = None

        def retire(self, thread_id, node):
            """
            Add node to this thread's retired list. The node has been
            logically removed from the data structure but cannot be freed
            yet because other threads may still hold references.
            """
            with self.retired_locks[thread_id]:
                self.retired[thread_id].append(node)

            with self.stats_lock:
                self.nodes_retired += 1

            # Trigger scan if retired list is large enough
            if len(self.retired[thread_id]) >= self.scan_threshold:
                self.scan(thread_id)

        def scan(self, thread_id):
            """
            Scan all hazard pointer slots, collect the set of protected
            pointers, and free any retired node NOT in that set.

            Complexity: O(H * R) where H = number of HP slots, R = retired
            list size. In practice both are small (H = num_threads,
            R = scan_threshold).
            """
            with self.stats_lock:
                self.scan_count += 1

            # Step 1: Collect all currently protected pointers
            with self.hp_lock:
                protected = set()
                for slot in self.hp_slots:
                    if slot is not None:
                        protected.add(id(slot))

            # Step 2: Partition retired list into still-protected and reclaimable
            with self.retired_locks[thread_id]:
                still_retired = []
                reclaimed = 0
                for node in self.retired[thread_id]:
                    if id(node) in protected:
                        # Someone is still accessing this node -- keep it
                        still_retired.append(node)
                    else:
                        # Safe to reclaim
                        node.freed = True
                        reclaimed += 1
                self.retired[thread_id] = still_retired

            with self.stats_lock:
                self.nodes_reclaimed += reclaimed

    hp_mgr = HazardPointerManager(num_threads)

    # Shared "data structure": a list of nodes that threads access and retire
    shared_nodes = [Node(i) for i in range(num_operations)]
    shared_lock = threading.Lock()
    next_idx = [0]  # index into shared_nodes

    use_after_free_detected = [False]
    uaf_lock = threading.Lock()

    print(f"  Hazard Pointer Manager")
    print(f"  Threads: {num_threads}, Operations: {num_operations}")

    def worker(tid):
        local_ops = 0
        while True:
            # Get next node to work with
            with shared_lock:
                if next_idx[0] >= len(shared_nodes):
                    break
                idx = next_idx[0]
                next_idx[0] += 1
                node = shared_nodes[idx]

            # Protect the node before accessing it
            hp_mgr.protect(tid, node)

            # Simulate reading the node (verify it hasn't been freed)
            if node.freed:
                with uaf_lock:
                    use_after_free_detected[0] = True

            # Access the node's data
            _ = node.value

            # Clear hazard pointer (done with node)
            hp_mgr.clear(tid)

            # Retire the node (simulate removing it from a data structure)
            hp_mgr.retire(tid, node)

            local_ops += 1

    start = time.monotonic()
    threads = []
    for t in range(num_threads):
        thread = threading.Thread(target=worker, args=(t,))
        threads.append(thread)
        thread.start()
    for t in threads:
        t.join()

    # Final scan pass to reclaim any remaining retired nodes
    for t in range(num_threads):
        hp_mgr.scan(t)

    elapsed = time.monotonic() - start

    # Count nodes still in retired lists (protected at scan time)
    still_retired = sum(len(hp_mgr.retired[t]) for t in range(num_threads))

    correct = not use_after_free_detected[0]

    print(f"  Nodes retired:     {hp_mgr.nodes_retired}")
    print(f"  Nodes reclaimed:   {hp_mgr.nodes_reclaimed}")
    print(f"  Still protected:   {still_retired}")
    print(f"  Scans performed:   {hp_mgr.scan_count}")
    print(f"  Use-after-free:    {'NONE (correct)' if correct else 'DETECTED (bug!)'}")
    print(f"  Elapsed:           {elapsed:.4f}s")
    print(f"\n  How hazard pointers work in production (C/C++):")
    print(f"    1. Thread stores ptr into its HP slot (atomic store-release)")
    print(f"    2. Thread re-validates ptr is still in the data structure")
    print(f"    3. Thread reads/uses the node safely")
    print(f"    4. Thread clears its HP slot when done")
    print(f"    5. Retiree periodically scans all HP slots to find")
    print(f"       which retired nodes are safe to free")
    print(f"    6. Typical implementations: libcds, Folly HazPtr")
    print(f"\n  Hazard pointers vs EBR tradeoff:")
    print(f"    HP:  higher per-access cost, but a stalled thread never")
    print(f"         blocks reclamation of other nodes")
    print(f"    EBR: lower per-access cost, but a stalled thread in a")
    print(f"         critical section blocks ALL reclamation")

    return {
        "nodes_retired": hp_mgr.nodes_retired,
        "nodes_reclaimed": hp_mgr.nodes_reclaimed,
        "nodes_protected": still_retired,
        "correct": correct,
        "scan_count": hp_mgr.scan_count,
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

    print("\n--- Solution 5: Hazard Pointer Manager ---")
    solution_hazard_pointer_test(num_threads=4, num_operations=5000)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
