#!/usr/bin/env python3
"""
Day 35 Exercises: Atomic Operations
=====================================
Phase 5: Synchronization Primitives

Focus: CAS loops, ABA problem, lock-free data structures, fetch-and-add,
       word tearing. Core knowledge for HFT systems where lock-free
       algorithms are the norm.

Prerequisites: threading, ctypes, struct
"""

import threading
import time
import ctypes
import struct
import random
import sys
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
╔══════════════════════════════════════════════════════════════════════════╗
║                    DAY 35 QUIZ: ATOMIC OPERATIONS                      ║
╠══════════════════════════════════════════════════════════════════════════╣

Q1. What does the Compare-And-Swap (CAS) instruction do?

    A) Atomically reads a value and increments it
    B) Atomically compares a memory location to an expected value
       and, only if they match, replaces it with a new value
    C) Locks a cache line and performs a swap
    D) Compares two memory locations and swaps their contents

    Answer: B
    Explanation: CAS(addr, expected, desired) atomically checks if *addr ==
    expected; if so, writes desired to *addr and returns success. If not,
    it fails and returns the current value. This is the fundamental
    building block of most lock-free algorithms. The entire read-compare-
    write sequence is performed as a single atomic operation by the CPU.


Q2. What is the ABA problem?

    A) A deadlock that occurs when two threads try to acquire locks in
       different orders
    B) A race condition where a value changes from A to B and back to A,
       making CAS incorrectly succeed because it only checks the value,
       not whether it changed in between
    C) A bug in ARM processors where atomic operations are not sequentially
       consistent
    D) A performance problem where cache lines bounce between two cores

    Answer: B
    Explanation: Thread 1 reads value A, gets preempted. Thread 2 changes
    A->B->A. Thread 1 resumes, CAS sees A (matches expected), and succeeds
    -- but the data structure may have changed underneath. Classic example:
    lock-free stack where a node is popped and a new node reuses the same
    address. Solutions include tagged pointers (version counters), hazard
    pointers, or epoch-based reclamation.


Q3. What is the minimum width guaranteed to be atomically readable/writable
    on x86-64 for naturally aligned data?

    A) 1 byte only
    B) Up to 4 bytes (32-bit)
    C) Up to 8 bytes (64-bit)
    D) Up to 16 bytes (128-bit via CMPXCHG16B)

    Answer: C
    Explanation: On x86-64, naturally aligned loads and stores up to 8 bytes
    (64-bit) are guaranteed atomic by the architecture. CMPXCHG16B provides
    a 16-byte CAS, but regular 16-byte loads/stores are NOT guaranteed
    atomic. Misaligned accesses that cross cache line boundaries lose their
    atomicity guarantee. For HFT, this means a single 64-bit pointer or
    counter can be read/written atomically without any special instructions.


Q4. How does LL/SC (Load-Linked / Store-Conditional) differ from CAS?

    A) LL/SC is slower but more portable
    B) LL/SC detects ANY write to the location between load and store
       (even A->B->A), avoiding the ABA problem at the hardware level
    C) LL/SC is only available on Intel processors
    D) LL/SC works on multiple memory locations simultaneously

    Answer: B
    Explanation: LL/SC (used on ARM, RISC-V, MIPS, PowerPC) works
    differently from CAS: LL loads a value and sets a hardware reservation
    on that cache line. SC only succeeds if NO write occurred to that
    reservation set since the LL. This means even if the value goes
    A->B->A, the SC fails because a write happened. However, LL/SC can
    also fail spuriously (e.g., context switch, cache eviction), so it
    must always be used in a retry loop.


Q5. Which memory ordering is sufficient for a simple atomic counter that
    only needs to be eventually consistent (no ordering of surrounding
    operations)?

    A) memory_order_seq_cst (sequentially consistent)
    B) memory_order_acquire / memory_order_release
    C) memory_order_relaxed
    D) memory_order_consume

    Answer: C
    Explanation: memory_order_relaxed guarantees atomicity of the operation
    itself but provides no ordering guarantees with respect to other memory
    operations. For a simple counter (e.g., stats/metrics), this is
    sufficient and fastest. In HFT systems, choosing relaxed ordering for
    counters avoids unnecessary memory barriers that would add latency.
    Sequential consistency (seq_cst) is the strongest and slowest; it is
    the default in C++ std::atomic but rarely needed.

╚══════════════════════════════════════════════════════════════════════════╝
"""

# =============================================================================
# EXERCISE 1: Lock-Free Counter Using CAS Loop
# =============================================================================

"""
Exercise 1: Lock-Free Counter Using CAS Loop
---------------------------------------------
Implement a thread-safe counter WITHOUT using locks. Use a CAS-style loop
where each thread:
  1. Reads the current value
  2. Computes the new value
  3. Attempts to swap -- if the value changed since reading, retry

Python's GIL makes true races hard to observe, so we simulate CAS with
explicit checks to demonstrate the algorithm pattern.

Requirements:
  - Implement CASCounter with increment(), decrement(), get() methods
  - increment/decrement must use a CAS retry loop
  - Track the number of CAS retries for analysis
  - Run 8 threads, each incrementing 10,000 times
  - Verify final count == 80,000
  - Also implement a BROKEN non-atomic counter to contrast
"""

# YOUR CODE HERE: class BrokenCounter and class CASCounter


# =============================================================================
# EXERCISE 2: Demonstrate and Detect the ABA Problem
# =============================================================================

"""
Exercise 2: Demonstrate and Detect the ABA Problem
----------------------------------------------------
Build a simple lock-free stack where the ABA problem can occur:

Scenario:
  1. Thread 1: reads top = Node_A (A -> B -> C)
  2. Thread 1: gets preempted
  3. Thread 2: pops A, pops B, pushes A back (now A -> C)
  4. Thread 1: resumes, CAS(top, A, B) succeeds -- but B was already popped!

Then fix it using a tagged pointer (version counter alongside the pointer).

Requirements:
  - Implement LockFreeStack (broken version susceptible to ABA)
  - Implement TaggedLockFreeStack that uses (pointer, version) tuples
  - Demonstrate the ABA scenario with controlled thread scheduling
  - Show that the tagged version detects the ABA case
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: Lock-Free Stack Using CAS
# =============================================================================

"""
Exercise 3: Lock-Free Stack Using CAS
---------------------------------------
Implement a complete lock-free stack with push and pop using CAS.

Requirements:
  - Implement LockFreeStack with push(value) and pop() -> value methods
  - Use a CAS loop for both push and pop
  - Handle empty stack (pop returns None)
  - Test with multiple producer and consumer threads
  - Verify no elements are lost or duplicated
  - Track CAS retry statistics
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: Fetch-And-Add Using CAS
# =============================================================================

"""
Exercise 4: Fetch-And-Add Using CAS
-------------------------------------
Implement fetch_and_add (atomically read old value, add delta, return old)
and fetch_and_or, fetch_and_and using a CAS loop.

This is how hardware implements atomic RMW operations -- a CAS loop that
retries until the swap succeeds.

Requirements:
  - Implement AtomicInt with:
      fetch_add(delta) -> old_value
      fetch_or(mask) -> old_value
      fetch_and(mask) -> old_value
      compare_exchange(expected, desired) -> (success, actual)
  - Each operation must be implemented via CAS loop
  - Test with concurrent threads
  - Measure retry rates under contention
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: Word Tearing Detector
# =============================================================================

"""
Exercise 5: Word Tearing Detector
-----------------------------------
Demonstrate that non-atomic multi-byte writes can "tear" -- a reader sees
a partially-updated value.

Strategy:
  - Use a shared bytearray or ctypes buffer
  - Writer threads alternate writing two distinct patterns:
      Pattern A: 0xAAAAAAAAAAAAAAAA (8 bytes of 0xAA)
      Pattern B: 0x5555555555555555 (8 bytes of 0x55)
  - But write BYTE-BY-BYTE (not atomically)
  - Reader thread continuously reads and checks if the value is
    entirely pattern A or entirely pattern B
  - Any mixed value indicates tearing

Note: Python's GIL makes this hard to trigger with pure Python. We use
ctypes shared memory and deliberate byte-by-byte writes with yields to
simulate the effect.

Requirements:
  - Implement TearDetector with writer and reader methods
  - Count number of torn reads detected
  - Contrast with an "atomic" writer that writes all bytes at once
"""

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    """Lock-Free Counter Using CAS Loop"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Lock-Free Counter Using CAS Loop")
    print("=" * 70)

    class BrokenCounter:
        """Non-atomic counter that will lose updates under contention."""
        def __init__(self):
            self.value = 0

        def increment(self):
            # Read-modify-write is NOT atomic: another thread can
            # read the same value between our read and write
            temp = self.value
            # Simulate work / context switch opportunity
            temp += 1
            self.value = temp

        def get(self):
            return self.value

    class CASCounter:
        """Lock-free counter using CAS retry loop."""
        def __init__(self):
            self._value = 0
            self._lock = threading.Lock()  # Simulates CAS hardware
            self.cas_retries = 0
            self._retry_lock = threading.Lock()

        def _cas(self, expected, desired):
            """Simulate atomic CAS. In real hardware, this is a single
            instruction (CMPXCHG on x86, CASA on SPARC, etc.)"""
            with self._lock:
                if self._value == expected:
                    self._value = desired
                    return True, expected
                return False, self._value

        def increment(self):
            retries = 0
            while True:
                old = self._value  # Read current value
                success, _ = self._cas(old, old + 1)
                if success:
                    break
                retries += 1
            if retries > 0:
                with self._retry_lock:
                    self.cas_retries += retries

        def decrement(self):
            while True:
                old = self._value
                success, _ = self._cas(old, old - 1)
                if success:
                    break

        def get(self):
            return self._value

    # Test broken counter
    print("\n--- Broken Counter (non-atomic increment) ---")
    broken = BrokenCounter()
    num_threads = 8
    increments_per_thread = 10000
    expected = num_threads * increments_per_thread

    def broken_worker():
        for _ in range(increments_per_thread):
            broken.increment()

    threads = [threading.Thread(target=broken_worker) for _ in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Expected: {expected}")
    print(f"  Actual:   {broken.get()}")
    print(f"  Lost:     {expected - broken.get()} updates")
    print(f"  Time:     {elapsed:.4f}s")

    # Test CAS counter
    print("\n--- CAS Counter (lock-free) ---")
    cas_counter = CASCounter()

    def cas_worker():
        for _ in range(increments_per_thread):
            cas_counter.increment()

    threads = [threading.Thread(target=cas_worker) for _ in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Expected: {expected}")
    print(f"  Actual:   {cas_counter.get()}")
    print(f"  Correct:  {cas_counter.get() == expected}")
    print(f"  CAS retries: {cas_counter.cas_retries}")
    print(f"  Time:     {elapsed:.4f}s")
    print()


def solution_exercise_2():
    """Demonstrate and Detect the ABA Problem"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: ABA Problem Demonstration")
    print("=" * 70)

    class Node:
        def __init__(self, value, next_node=None):
            self.value = value
            self.next = next_node

        def __repr__(self):
            return f"Node({self.value})"

    class ABAVulnerableStack:
        """Stack where ABA problem can occur."""
        def __init__(self):
            self.top = None
            self._lock = threading.Lock()  # Simulates CAS

        def _cas_top(self, expected, desired):
            """CAS that only checks pointer identity (value), not version."""
            with self._lock:
                if self.top is expected:  # Only checks identity!
                    self.top = desired
                    return True
                return False

        def push(self, node):
            while True:
                old_top = self.top
                node.next = old_top
                if self._cas_top(old_top, node):
                    return

        def pop(self):
            while True:
                old_top = self.top
                if old_top is None:
                    return None
                new_top = old_top.next
                if self._cas_top(old_top, new_top):
                    return old_top

    class TaggedStack:
        """Stack with tagged pointers to prevent ABA."""
        def __init__(self):
            self.top = None
            self.version = 0
            self._lock = threading.Lock()

        def _cas_top(self, expected_top, expected_ver, desired_top):
            with self._lock:
                if self.top is expected_top and self.version == expected_ver:
                    self.top = desired_top
                    self.version += 1
                    return True
                return False

        def push(self, node):
            while True:
                old_top = self.top
                old_ver = self.version
                node.next = old_top
                if self._cas_top(old_top, old_ver, node):
                    return

        def pop(self):
            while True:
                old_top = self.top
                old_ver = self.version
                if old_top is None:
                    return None
                new_top = old_top.next
                if self._cas_top(old_top, old_ver, new_top):
                    return old_top

    # Demonstrate ABA scenario
    print("\n--- ABA Scenario (Controlled) ---")

    barrier1 = threading.Barrier(2)
    barrier2 = threading.Barrier(2)
    aba_detected = [False]

    # Setup: stack is A -> B -> C
    node_c = Node("C")
    node_b = Node("B", node_c)
    node_a = Node("A", node_b)

    stack = ABAVulnerableStack()
    stack.top = node_a

    print(f"  Initial stack: A -> B -> C")

    def thread1_aba():
        """Reads top=A, then waits while thread2 does A->B->A manipulation."""
        old_top = stack.top  # Reads A
        old_next = old_top.next  # Reads B (as the new top after pop)
        print(f"  Thread1: read top = {old_top}, next = {old_next}")

        barrier1.wait()  # Let thread2 run
        barrier2.wait()  # Wait for thread2 to finish

        # Now try CAS: top should be A (and it is! -- ABA!)
        # But B has been freed/reused, so setting top=B is wrong
        success = stack._cas_top(old_top, old_next)
        if success:
            print(f"  Thread1: CAS succeeded (ABA occurred!)")
            print(f"  Thread1: top is now {stack.top} but B was already popped!")
            aba_detected[0] = True
        else:
            print(f"  Thread1: CAS failed (ABA prevented)")

    def thread2_aba():
        barrier1.wait()  # Wait for thread1 to read

        # Pop A
        popped_a = stack.pop()
        print(f"  Thread2: popped {popped_a}")

        # Pop B
        popped_b = stack.pop()
        print(f"  Thread2: popped {popped_b}")

        # Push A back (same node object)
        popped_a.next = stack.top
        stack.push(popped_a)
        print(f"  Thread2: pushed A back, stack now: A -> C")

        barrier2.wait()  # Let thread1 continue

    t1 = threading.Thread(target=thread1_aba)
    t2 = threading.Thread(target=thread2_aba)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    print(f"  ABA problem occurred: {aba_detected[0]}")

    # Now with tagged stack
    print("\n--- Tagged Stack (ABA-safe) ---")

    node_c2 = Node("C")
    node_b2 = Node("B", node_c2)
    node_a2 = Node("A", node_b2)

    tagged = TaggedStack()
    tagged.top = node_a2
    tagged.version = 0

    barrier3 = threading.Barrier(2)
    barrier4 = threading.Barrier(2)
    tagged_aba = [False]

    def thread1_tagged():
        old_top = tagged.top
        old_ver = tagged.version
        old_next = old_top.next
        print(f"  Thread1: read top={old_top}, ver={old_ver}")

        barrier3.wait()
        barrier4.wait()

        success = tagged._cas_top(old_top, old_ver, old_next)
        if success:
            print(f"  Thread1: CAS succeeded (ABA occurred!)")
            tagged_aba[0] = True
        else:
            print(f"  Thread1: CAS failed -- ABA detected and prevented!")
            print(f"  Thread1: version was {old_ver}, now {tagged.version}")

    def thread2_tagged():
        barrier3.wait()
        tagged.pop()
        tagged.pop()
        node_a2.next = tagged.top
        tagged.push(node_a2)
        print(f"  Thread2: did pop-pop-push, version now {tagged.version}")
        barrier4.wait()

    t1 = threading.Thread(target=thread1_tagged)
    t2 = threading.Thread(target=thread2_tagged)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    print(f"  ABA problem occurred: {tagged_aba[0]}")
    print()


def solution_exercise_3():
    """Lock-Free Stack Using CAS"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Lock-Free Stack Using CAS")
    print("=" * 70)

    class Node:
        __slots__ = ['value', 'next']
        def __init__(self, value, next_node=None):
            self.value = value
            self.next = next_node

    class LockFreeStack:
        def __init__(self):
            self.top = None
            self.version = 0  # ABA protection
            self._lock = threading.Lock()  # Simulates CAS
            self.push_retries = 0
            self.pop_retries = 0
            self._stats_lock = threading.Lock()

        def _cas_top(self, expected_top, expected_ver, desired_top):
            with self._lock:
                if self.top is expected_top and self.version == expected_ver:
                    self.top = desired_top
                    self.version += 1
                    return True
                return False

        def push(self, value):
            node = Node(value)
            retries = 0
            while True:
                old_top = self.top
                old_ver = self.version
                node.next = old_top
                if self._cas_top(old_top, old_ver, node):
                    break
                retries += 1
            if retries > 0:
                with self._stats_lock:
                    self.push_retries += retries

        def pop(self):
            retries = 0
            while True:
                old_top = self.top
                old_ver = self.version
                if old_top is None:
                    return None
                new_top = old_top.next
                if self._cas_top(old_top, old_ver, new_top):
                    if retries > 0:
                        with self._stats_lock:
                            self.pop_retries += retries
                    return old_top.value
                retries += 1

    stack = LockFreeStack()
    num_threads = 4
    items_per_thread = 5000
    all_pushed = []
    all_popped = []
    push_lock = threading.Lock()
    pop_lock = threading.Lock()

    def producer(tid):
        local_pushed = []
        for i in range(items_per_thread):
            val = tid * items_per_thread + i
            stack.push(val)
            local_pushed.append(val)
        with push_lock:
            all_pushed.extend(local_pushed)

    def consumer():
        local_popped = []
        failures = 0
        while failures < 100:  # Stop after 100 consecutive empty pops
            val = stack.pop()
            if val is not None:
                local_popped.append(val)
                failures = 0
            else:
                failures += 1
                time.sleep(0.0001)
        with pop_lock:
            all_popped.extend(local_popped)

    print(f"\n  Pushing {num_threads * items_per_thread} items with "
          f"{num_threads} producers...")
    start = time.perf_counter()

    producers = [threading.Thread(target=producer, args=(i,))
                 for i in range(num_threads)]
    for t in producers:
        t.start()
    for t in producers:
        t.join()

    push_time = time.perf_counter() - start
    print(f"  Push time: {push_time:.4f}s")
    print(f"  Push CAS retries: {stack.push_retries}")

    print(f"\n  Popping with {num_threads} consumers...")
    start = time.perf_counter()

    consumers = [threading.Thread(target=consumer) for _ in range(num_threads)]
    for t in consumers:
        t.start()
    for t in consumers:
        t.join()

    pop_time = time.perf_counter() - start

    # Drain remaining
    while True:
        val = stack.pop()
        if val is None:
            break
        all_popped.append(val)

    print(f"  Pop time: {pop_time:.4f}s")
    print(f"  Pop CAS retries: {stack.pop_retries}")

    pushed_set = sorted(all_pushed)
    popped_set = sorted(all_popped)
    print(f"\n  Pushed: {len(pushed_set)} items")
    print(f"  Popped: {len(popped_set)} items")
    print(f"  No items lost: {pushed_set == popped_set}")
    print(f"  No duplicates in popped: {len(popped_set) == len(set(popped_set))}")
    print()


def solution_exercise_4():
    """Fetch-And-Add Using CAS"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Fetch-And-Add Using CAS")
    print("=" * 70)

    class AtomicInt:
        def __init__(self, initial=0):
            self._value = initial
            self._lock = threading.Lock()  # Simulates CAS hardware
            self.total_retries = 0
            self._stats_lock = threading.Lock()

        def _cas(self, expected, desired):
            """Simulate hardware CAS instruction."""
            with self._lock:
                actual = self._value
                if actual == expected:
                    self._value = desired
                    return True, actual
                return False, actual

        def compare_exchange(self, expected, desired):
            """CAS: returns (success, actual_value)."""
            return self._cas(expected, desired)

        def fetch_add(self, delta):
            """Atomically: old = *self; *self += delta; return old"""
            retries = 0
            while True:
                old = self._value
                success, _ = self._cas(old, old + delta)
                if success:
                    if retries > 0:
                        with self._stats_lock:
                            self.total_retries += retries
                    return old
                retries += 1

        def fetch_or(self, mask):
            """Atomically: old = *self; *self |= mask; return old"""
            retries = 0
            while True:
                old = self._value
                success, _ = self._cas(old, old | mask)
                if success:
                    if retries > 0:
                        with self._stats_lock:
                            self.total_retries += retries
                    return old
                retries += 1

        def fetch_and(self, mask):
            """Atomically: old = *self; *self &= mask; return old"""
            retries = 0
            while True:
                old = self._value
                success, _ = self._cas(old, old & mask)
                if success:
                    if retries > 0:
                        with self._stats_lock:
                            self.total_retries += retries
                    return old
                retries += 1

        def load(self):
            return self._value

    # Test fetch_add
    print("\n--- fetch_add test ---")
    counter = AtomicInt(0)
    num_threads = 8
    ops_per_thread = 10000
    expected = num_threads * ops_per_thread

    def add_worker():
        for _ in range(ops_per_thread):
            counter.fetch_add(1)

    threads = [threading.Thread(target=add_worker) for _ in range(num_threads)]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"  Expected: {expected}")
    print(f"  Actual:   {counter.load()}")
    print(f"  Correct:  {counter.load() == expected}")
    print(f"  Retries:  {counter.total_retries}")
    print(f"  Time:     {elapsed:.4f}s")

    # Test fetch_or (set bits from multiple threads)
    print("\n--- fetch_or test ---")
    bits = AtomicInt(0)

    def or_worker(bit_index):
        bits.fetch_or(1 << bit_index)

    threads = [threading.Thread(target=or_worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Expected: 0x{0xFFFF:04x} (all 16 low bits set)")
    print(f"  Actual:   0x{bits.load():04x}")
    print(f"  Correct:  {bits.load() == 0xFFFF}")

    # Test fetch_and (clear bits)
    print("\n--- fetch_and test ---")
    mask_val = AtomicInt(0xFFFF)

    def and_worker(bit_index):
        mask_val.fetch_and(~(1 << bit_index) & 0xFFFFFFFF)

    threads = [threading.Thread(target=and_worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Expected: 0x0000 (all 16 low bits cleared)")
    print(f"  Actual:   0x{mask_val.load():04x}")
    print(f"  Correct:  {mask_val.load() == 0}")

    # Test compare_exchange
    print("\n--- compare_exchange test ---")
    atom = AtomicInt(42)
    success, actual = atom.compare_exchange(42, 100)
    print(f"  CAS(42, 100): success={success}, actual={actual}, value={atom.load()}")
    success, actual = atom.compare_exchange(42, 200)
    print(f"  CAS(42, 200): success={success}, actual={actual}, value={atom.load()}")
    print()


def solution_exercise_5():
    """Word Tearing Detector"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Word Tearing Detector")
    print("=" * 70)

    class TearDetector:
        def __init__(self):
            self.buffer = ctypes.create_string_buffer(8)
            self.running = True
            self.torn_reads = 0
            self.total_reads = 0
            self.torn_lock = threading.Lock()

        def byte_by_byte_writer(self, pattern):
            """Write pattern one byte at a time (non-atomic, can tear)."""
            pattern_bytes = struct.pack(">Q", pattern)
            while self.running:
                for i in range(8):
                    self.buffer[i] = pattern_bytes[i:i+1]
                    # Yield to increase chance of interleaving
                    if random.random() < 0.01:
                        time.sleep(0)

        def atomic_writer(self, pattern):
            """Write all 8 bytes at once (atomic-ish for demonstration)."""
            pattern_bytes = struct.pack(">Q", pattern)
            while self.running:
                # Single slice assignment -- closer to atomic
                self.buffer[:8] = pattern_bytes

        def reader(self):
            """Read and check for torn values."""
            pattern_a = struct.pack(">Q", 0xAAAAAAAAAAAAAAAA)
            pattern_b = struct.pack(">Q", 0x5555555555555555)
            local_torn = 0
            local_total = 0

            while self.running:
                # Read byte by byte (to match the non-atomic writer)
                value = bytes(self.buffer[:8])
                local_total += 1

                if value != pattern_a and value != pattern_b:
                    local_torn += 1

            with self.torn_lock:
                self.torn_reads += local_torn
                self.total_reads += local_total

    # Test with byte-by-byte writers (can tear)
    print("\n--- Byte-by-byte writers (non-atomic, may tear) ---")
    detector = TearDetector()

    # Initialize to pattern A
    detector.buffer[:8] = struct.pack(">Q", 0xAAAAAAAAAAAAAAAA)

    writer1 = threading.Thread(
        target=detector.byte_by_byte_writer,
        args=(0xAAAAAAAAAAAAAAAA,)
    )
    writer2 = threading.Thread(
        target=detector.byte_by_byte_writer,
        args=(0x5555555555555555,)
    )
    readers = [threading.Thread(target=detector.reader) for _ in range(2)]

    for t in [writer1, writer2] + readers:
        t.start()

    time.sleep(0.5)
    detector.running = False

    for t in [writer1, writer2] + readers:
        t.join()

    print(f"  Total reads:  {detector.total_reads}")
    print(f"  Torn reads:   {detector.torn_reads}")
    if detector.total_reads > 0:
        tear_pct = detector.torn_reads / detector.total_reads * 100
        print(f"  Tear rate:    {tear_pct:.4f}%")
    else:
        print(f"  Tear rate:    N/A (no reads completed)")
    print(f"  Note: Python's GIL reduces tearing; in C/C++ this would be much worse")

    # Test with atomic writers (should not tear)
    print("\n--- Atomic writers (single write, should not tear) ---")
    detector2 = TearDetector()
    detector2.buffer[:8] = struct.pack(">Q", 0xAAAAAAAAAAAAAAAA)

    writer1 = threading.Thread(
        target=detector2.atomic_writer,
        args=(0xAAAAAAAAAAAAAAAA,)
    )
    writer2 = threading.Thread(
        target=detector2.atomic_writer,
        args=(0x5555555555555555,)
    )
    readers = [threading.Thread(target=detector2.reader) for _ in range(2)]

    for t in [writer1, writer2] + readers:
        t.start()

    time.sleep(0.5)
    detector2.running = False

    for t in [writer1, writer2] + readers:
        t.join()

    print(f"  Total reads:  {detector2.total_reads}")
    print(f"  Torn reads:   {detector2.torn_reads}")
    if detector2.total_reads > 0:
        tear_pct = detector2.torn_reads / detector2.total_reads * 100
        print(f"  Tear rate:    {tear_pct:.4f}%")
    else:
        print(f"  Tear rate:    N/A (no reads completed)")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    solutions = [
        ("Exercise 1: Lock-Free Counter", solution_exercise_1),
        ("Exercise 2: ABA Problem", solution_exercise_2),
        ("Exercise 3: Lock-Free Stack", solution_exercise_3),
        ("Exercise 4: Fetch-And-Add", solution_exercise_4),
        ("Exercise 5: Word Tearing", solution_exercise_5),
    ]

    if len(sys.argv) > 1:
        try:
            idx = int(sys.argv[1]) - 1
            if 0 <= idx < len(solutions):
                name, func = solutions[idx]
                print(f"\nRunning {name}...\n")
                func()
            else:
                print(f"Invalid exercise number. Use 1-{len(solutions)}")
        except ValueError:
            print("Usage: python exercise_day_35.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
