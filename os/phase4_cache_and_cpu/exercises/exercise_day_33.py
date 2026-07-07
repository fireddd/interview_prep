"""
Exercise -- Day 33: Memory Ordering and Barriers
==================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_33.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary purpose of a CPU store buffer?
    A) To cache frequently written memory locations for faster reads
    B) To allow the CPU to continue executing without waiting for stores
       to commit to the cache hierarchy
    C) To batch multiple stores and write them to DRAM in a single burst
    D) To provide a backup copy of data in case of cache eviction

Q2: Under x86 Total Store Order (TSO), which of the following reorderings
    is permitted by the hardware?
    A) Stores can be reordered with respect to other stores
    B) Loads can be reordered with respect to earlier loads
    C) A younger load can be satisfied before an older store to a DIFFERENT
       address becomes globally visible (store-load reordering)
    D) A load can return a stale value even after a store to the same
       address by the same core

Q3: A "full memory barrier" (e.g., MFENCE on x86, DMB on ARM) guarantees:
    A) Only that stores before the barrier are visible before stores after it
    B) Only that loads before the barrier complete before loads after it
    C) That all loads and stores before the barrier are globally visible
       before any loads or stores after the barrier execute
    D) That the CPU pipeline is flushed and all instructions restart

Q4: What is the key difference between a compiler barrier and a hardware
    memory barrier?
    A) A compiler barrier prevents the CPU from reordering; a hardware
       barrier prevents the compiler from reordering
    B) A compiler barrier prevents the compiler from moving loads/stores
       across it during optimization, but emits no CPU fence instruction;
       a hardware barrier emits an actual fence instruction to prevent
       CPU reordering
    C) They are identical -- both prevent compiler and CPU reordering
    D) A compiler barrier only affects reads; a hardware barrier only
       affects writes

Q5: In acquire/release semantics, an "acquire" load guarantees:
    A) All memory operations BEFORE the acquire are visible to other threads
    B) No memory operation AFTER the acquire can be reordered to appear
       before it -- it prevents loads/stores from "leaking up" past
       the acquire
    C) The loaded value is the most recent value written by any thread
    D) All subsequent stores become immediately visible to other threads

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The store buffer lets the CPU pipeline continue executing
        instructions without stalling until each store propagates through
        the cache coherence protocol. This is critical for performance but
        introduces the possibility that a core's own stores are not yet
        visible to other cores, which is the root cause of store-load
        reordering.

Q2 = C  TSO preserves store-store, load-load, and load-store ordering, but
        permits a load to read from cache/memory before an older store (to a
        different address) drains from the store buffer. This is the ONLY
        reordering x86 allows (apart from store-buffer forwarding to the
        same core). This is why MFENCE or a locked instruction is needed in
        patterns like Peterson's algorithm on x86.

Q3 = C  A full barrier (MFENCE / DMB ISH / sync) ensures all prior memory
        operations are globally visible before any subsequent memory
        operations execute. It is the strongest barrier and the most
        expensive -- typically draining the store buffer completely.

Q4 = B  A compiler barrier (e.g., asm volatile("":::"memory") in GCC,
        signal.pthread_sigmask trick, or ctypes-level barrier) only
        constrains the compiler's optimizer. It emits no machine
        instruction, so the CPU is still free to reorder. A hardware
        barrier (MFENCE, DMB, SYNC) emits an actual fence instruction
        that constrains the CPU's memory subsystem. Correct code on weak
        architectures needs BOTH.

Q5 = B  Acquire semantics create a one-way barrier: nothing below the
        acquire can move above it. This pairs with release semantics on
        the writer side (nothing above the release can move below it).
        Together they form the acquire-release pair used in lock
        implementations and lock-free data structures to ensure the
        critical section's memory operations stay between the lock
        acquire and the lock release.
"""

import threading
import time
import itertools
import ctypes
import sys
import platform
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Trace Memory Reordering Outcomes
# =============================================================================
def exercise_1():
    """
    Consider two threads operating on shared variables x and y, both
    initially 0:

        Thread 1:           Thread 2:
        x = 1               y = 1
        r1 = y              r2 = x

    Enumerate ALL possible outcomes for (r1, r2) under:
      (a) Sequential Consistency (SC)
      (b) x86 TSO
      (c) A weak memory model (e.g., ARM/POWER)

    Implement a function that returns a dict mapping each model name to
    a set of (r1, r2) tuples representing all valid outcomes.

    Then run the two-thread scenario many times using real Python threads
    to empirically observe which outcomes actually occur on this machine.

    TODO: Fill in the theoretical outcomes and implement the empirical test.
    """
    # TODO: Return theoretical outcomes for each model
    # theoretical = {
    #     "SC":   { ... },
    #     "TSO":  { ... },
    #     "Weak": { ... },
    # }

    # TODO: Run the scenario empirically 100_000 times.
    # Count occurrences of each (r1, r2) pair.
    # Note: Python's GIL makes true reordering unlikely, but the
    # exercise teaches the enumeration methodology.
    pass


# =============================================================================
# EXERCISE 2: Store Buffer Simulator
# =============================================================================
def exercise_2():
    """
    Build a store buffer simulator that models a 2-core system.

    Each core has:
      - A store buffer (list of pending (address, value) pairs)
      - Access to a shared memory (dict mapping address -> value)

    Implement these operations:
      - store(core_id, addr, value): writes to the core's store buffer
      - load(core_id, addr): checks the core's OWN store buffer first
        (most recent entry), then falls back to shared memory
      - flush(core_id): drains all store buffer entries to shared memory
      - barrier(core_id): alias for flush -- forces all pending stores
        to become globally visible

    Then demonstrate store-load reordering:
      Core 0: store(0, "x", 1); r1 = load(0, "y")
      Core 1: store(1, "y", 1); r2 = load(1, "x")
    WITHOUT flushing, show that r1=0 AND r2=0 is possible.
    WITH barriers before the loads, show it is NOT possible.

    TODO: Implement the StoreBufferSimulator class and demonstrate.
    """
    pass


# =============================================================================
# EXERCISE 3: Peterson's Lock with Barrier Annotations
# =============================================================================
def exercise_3():
    """
    Implement Peterson's lock algorithm for 2 threads.

    The algorithm (for thread i, other thread j = 1-i):
      flag[i] = True          # I want to enter
      turn = j                # But I yield to you
      while flag[j] and turn == j:
          pass                # Spin until safe
      # ... critical section ...
      flag[i] = False         # Release

    Under Sequential Consistency this is correct. Under weak memory
    models (and even TSO for the store-load case), it can break.

    Tasks:
    1. Implement PetersonLock with acquire(thread_id) / release(thread_id)
    2. Identify WHERE memory barriers are needed and WHY
    3. Add barrier annotations as comments and implement using
       threading barriers or atomic-like operations
    4. Test with two threads incrementing a shared counter 100_000 times

    TODO: Implement PetersonLock and the stress test.
    """
    pass


# =============================================================================
# EXERCISE 4: Identify Missing Memory Barriers
# =============================================================================
def exercise_4():
    """
    Below are several code snippets (as strings) with MISSING memory
    barriers. For each snippet:
      1. Identify the bug (what reordering can break correctness)
      2. State what TYPE of barrier is needed (acquire, release,
         full, compiler-only)
      3. State WHERE it should be inserted (print the line number)

    Implement a function that returns a list of dicts, one per snippet,
    with keys: "bug", "barrier_type", "location".

    Snippets are provided as multi-line strings below.

    TODO: Analyze each snippet and return the diagnoses.
    """
    snippet_1 = """
    // Producer-consumer with a flag (initially data=0, ready=0)
    // PRODUCER:
    1: data = 42
    2: ready = 1
    // CONSUMER:
    3: while (ready == 0) spin;
    4: assert(data == 42)   // CAN THIS FAIL?
    """

    snippet_2 = """
    // Spin-lock release (initially locked=1)
    1: shared_counter += 1    // critical section work
    2: locked = 0             // release the lock
    // OTHER THREAD:
    3: while (locked != 0) spin;
    4: read shared_counter    // expects to see the update
    """

    snippet_3 = """
    // Double-checked locking (singleton pattern)
    1: if (instance == NULL) {
    2:     lock(mutex);
    3:     if (instance == NULL) {
    4:         tmp = allocate_and_init();
    5:         instance = tmp;
    6:     }
    7:     unlock(mutex);
    8: }
    9: use(instance);   // CAN THIS SEE PARTIALLY INITIALIZED OBJECT?
    """

    snippet_4 = """
    // Dekker's algorithm turn variable (initially turn=0)
    // Thread 0:
    1: flag[0] = 1
    2: if (flag[1] == 0) { enter_cs(); }
    3: else if (turn == 0) { enter_cs(); }
    // Thread 1:
    4: flag[1] = 1
    5: if (flag[0] == 0) { enter_cs(); }
    6: else if (turn == 1) { enter_cs(); }
    """

    # TODO: Analyze and return diagnoses
    # return [
    #     {"snippet": 1, "bug": "...", "barrier_type": "...", "location": "..."},
    #     ...
    # ]
    pass


# =============================================================================
# EXERCISE 5: Sequence Lock (SeqLock) Implementation
# =============================================================================
def exercise_5():
    """
    Implement a sequence lock (seqlock) -- a reader-writer synchronization
    mechanism used in the Linux kernel and HFT systems.

    Writer side:
      1. Increment sequence number (making it odd = write in progress)
      2. <write barrier>
      3. Write the data
      4. <write barrier>
      5. Increment sequence number again (making it even = write complete)

    Reader side:
      1. Read sequence number into seq1
      2. If seq1 is odd, retry (writer in progress)
      3. <read barrier>
      4. Read the data
      5. <read barrier>
      6. Read sequence number into seq2
      7. If seq1 != seq2, retry (data was modified during read)
      8. Return data

    Implement SeqLock protecting a (timestamp, price, quantity) tuple.
    Stress test with 1 writer and 4 readers.

    TODO: Implement SeqLock with correct barrier placement.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Trace all possible memory reordering outcomes."""
    print("--- Exercise 1: Memory Reordering Outcomes ---\n")

    # Theoretical analysis:
    # Thread 1: x=1; r1=y    Thread 2: y=1; r2=x
    # Initial: x=0, y=0

    # Under Sequential Consistency -- all interleavings of the 4 ops,
    # preserving per-thread order:
    #
    # Interleaving 1: x=1, r1=y(0), y=1, r2=x(1) -> (0,1)
    # Interleaving 2: x=1, y=1, r1=y(1), r2=x(1) -> (1,1)
    # Interleaving 3: x=1, y=1, r2=x(1), r1=y(1) -> (1,1)
    # Interleaving 4: y=1, r2=x(0), x=1, r1=y(1) -> (1,0)
    # Interleaving 5: y=1, x=1, r2=x(1), r1=y(1) -> (1,1)
    # Interleaving 6: y=1, x=1, r1=y(1), r2=x(1) -> (1,1)
    sc_outcomes = {(0, 1), (1, 0), (1, 1)}

    # Under TSO -- store-load reordering is allowed.
    # Each core can read the other's variable BEFORE its own store is visible.
    # So r1=0 AND r2=0 is possible (both loads execute before either
    # store drains from the store buffer).
    tso_outcomes = {(0, 0), (0, 1), (1, 0), (1, 1)}

    # Under Weak ordering -- all of the above plus any combination
    # (in practice same set as TSO for this pattern, but weak models
    # can also reorder store-store and load-load in other patterns).
    weak_outcomes = {(0, 0), (0, 1), (1, 0), (1, 1)}

    theoretical = {
        "SC":   sc_outcomes,
        "TSO":  tso_outcomes,
        "Weak": weak_outcomes,
    }

    for model, outcomes in theoretical.items():
        print(f"  {model:5s} valid outcomes: {sorted(outcomes)}")
        if (0, 0) in outcomes:
            print(f"         (0,0) is possible -- store-load reordering!")
        else:
            print(f"         (0,0) is IMPOSSIBLE -- SC prevents it")

    # Empirical test
    print("\n  Running empirical test (100,000 iterations)...")
    observed = {}
    num_trials = 100_000

    for _ in range(num_trials):
        x = [0]
        y = [0]
        r1 = [0]
        r2 = [0]
        barrier = threading.Barrier(2)

        def thread1():
            barrier.wait()
            x[0] = 1
            r1[0] = y[0]

        def thread2():
            barrier.wait()
            y[0] = 1
            r2[0] = x[0]

        t1 = threading.Thread(target=thread1)
        t2 = threading.Thread(target=thread2)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        outcome = (r1[0], r2[0])
        observed[outcome] = observed.get(outcome, 0) + 1

    print(f"\n  Empirical results ({num_trials} trials):")
    for outcome in sorted(observed.keys()):
        count = observed[outcome]
        pct = count / num_trials * 100
        print(f"    (r1={outcome[0]}, r2={outcome[1]}): "
              f"{count:>7} ({pct:5.1f}%)")

    print("\n  Note: Python's GIL serializes bytecode execution, so (0,0)")
    print("  is extremely rare in CPython. On real hardware with C/C++,")
    print("  (0,0) appears regularly on x86 and frequently on ARM.")


def solution_2():
    """Store buffer simulator demonstrating store-load reordering."""
    print("\n--- Exercise 2: Store Buffer Simulator ---\n")

    class StoreBufferSimulator:
        def __init__(self, num_cores=2):
            self.num_cores = num_cores
            self.shared_memory = {}       # globally visible memory
            self.store_buffers = [[] for _ in range(num_cores)]

        def store(self, core_id, addr, value):
            """Write to the core's store buffer (NOT yet globally visible)."""
            self.store_buffers[core_id].append((addr, value))

        def load(self, core_id, addr):
            """
            Load: check own store buffer first (most recent entry),
            then fall back to shared memory.
            This models store-buffer forwarding -- a core sees its own
            stores even before they are globally visible.
            """
            # Search store buffer in reverse (most recent first)
            for a, v in reversed(self.store_buffers[core_id]):
                if a == addr:
                    return v
            # Fall back to shared memory
            return self.shared_memory.get(addr, 0)

        def flush(self, core_id):
            """Drain store buffer to shared memory (makes stores visible)."""
            for addr, value in self.store_buffers[core_id]:
                self.shared_memory[addr] = value
            self.store_buffers[core_id].clear()

        def barrier(self, core_id):
            """Memory barrier = flush the store buffer."""
            self.flush(core_id)

        def state_str(self):
            parts = [f"SharedMem={self.shared_memory}"]
            for i in range(self.num_cores):
                parts.append(f"SB[{i}]={self.store_buffers[i]}")
            return "  " + " | ".join(parts)

    # --- Demonstrate store-load reordering ---
    print("  === WITHOUT barriers (store-load reordering possible) ===\n")

    sim = StoreBufferSimulator(num_cores=2)
    print(f"  Initial state: {sim.state_str()}")

    # Core 0: store x=1 (goes to store buffer, not yet visible)
    sim.store(0, "x", 1)
    print(f"  Core 0: store x=1      -> {sim.state_str()}")

    # Core 1: store y=1 (goes to store buffer, not yet visible)
    sim.store(1, "y", 1)
    print(f"  Core 1: store y=1      -> {sim.state_str()}")

    # Core 0: load y (store buffer has no 'y', shared memory has y=0)
    r1 = sim.load(0, "y")
    print(f"  Core 0: load y -> r1={r1} -> {sim.state_str()}")

    # Core 1: load x (store buffer has no 'x', shared memory has x=0)
    r2 = sim.load(1, "x")
    print(f"  Core 1: load x -> r2={r2} -> {sim.state_str()}")

    print(f"\n  Result: r1={r1}, r2={r2}")
    print(f"  Both are 0! Stores were in the store buffers but not")
    print(f"  globally visible when the loads executed.\n")

    # Now flush to show final state
    sim.flush(0)
    sim.flush(1)
    print(f"  After flushing both SBs: {sim.state_str()}")

    # --- With barriers ---
    print("\n  === WITH barriers (store-load reordering prevented) ===\n")

    sim2 = StoreBufferSimulator(num_cores=2)

    sim2.store(0, "x", 1)
    print(f"  Core 0: store x=1      -> {sim2.state_str()}")
    sim2.barrier(0)  # MFENCE
    print(f"  Core 0: MFENCE (flush) -> {sim2.state_str()}")

    sim2.store(1, "y", 1)
    print(f"  Core 1: store y=1      -> {sim2.state_str()}")
    sim2.barrier(1)  # MFENCE
    print(f"  Core 1: MFENCE (flush) -> {sim2.state_str()}")

    r1 = sim2.load(0, "y")
    print(f"  Core 0: load y -> r1={r1}")
    r2 = sim2.load(1, "x")
    print(f"  Core 1: load x -> r2={r2}")

    print(f"\n  Result: r1={r1}, r2={r2}")
    print(f"  At least one is 1 -- the barrier forced the store to be")
    print(f"  globally visible before the load executed.")


def solution_3():
    """Peterson's lock with barrier annotations and stress test."""
    print("\n--- Exercise 3: Peterson's Lock with Barriers ---\n")

    class PetersonLock:
        """
        Peterson's mutual exclusion algorithm for 2 threads.

        Memory ordering requirements (weakest sufficient barrier):
          - After writing flag[i] and turn, we need a FULL BARRIER
            (store-load) before reading flag[j] and turn.
            On x86 TSO: only store-load reordering is possible, so
            MFENCE is needed between the stores and the loads.
            On ARM/POWER: store-store and load-load also need ordering,
            so release on the stores and acquire on the loads.
        """
        def __init__(self):
            self.flag = [False, False]
            self.turn = 0
            # We use a threading.Lock internally ONLY as a compiler/
            # interpreter barrier. In C, you'd use atomic_thread_fence.
            self._barrier_lock = threading.Lock()

        def _memory_barrier(self):
            """
            Simulated full memory barrier.
            In C on x86:   asm volatile("mfence":::"memory")
            In C on ARM:   __atomic_thread_fence(__ATOMIC_SEQ_CST)
            In Python: we acquire/release a lock, which acts as a
            full barrier in CPython due to the GIL and mutex internals.
            """
            self._barrier_lock.acquire()
            self._barrier_lock.release()

        def acquire(self, thread_id):
            other = 1 - thread_id
            self.flag[thread_id] = True
            self.turn = other

            # >>> BARRIER NEEDED HERE <<<
            # Without this barrier, the CPU could reorder the stores to
            # flag[i]/turn with the loads of flag[j]/turn below.
            # On x86 (TSO): the store to turn could sit in the store
            # buffer while we read flag[other] from cache, potentially
            # seeing stale data.
            # On ARM: stores could be reordered, and loads could be
            # reordered, breaking the algorithm entirely.
            self._memory_barrier()

            while self.flag[other] and self.turn == other:
                time.sleep(0)  # spin -- yield the GIL so the other thread
                               # can run its critical section and release;
                               # a bare `pass` starves it for a full ~5ms
                               # GIL quantum per handoff (effectively hangs).

        def release(self, thread_id):
            # No barrier needed before this store on TSO (stores are
            # ordered w.r.t. earlier stores). On ARM, a release barrier
            # would be needed to ensure critical section stores are
            # visible before flag[i]=False.
            self.flag[thread_id] = False

    # Stress test
    lock = PetersonLock()
    counter = [0]
    num_iterations = 100_000
    violations = [0]

    def worker(tid):
        for _ in range(num_iterations):
            lock.acquire(tid)
            # Critical section: read-modify-write
            val = counter[0]
            counter[0] = val + 1
            lock.release(tid)

    print("  Running stress test: 2 threads x 100,000 increments...")
    t0 = threading.Thread(target=worker, args=(0,))
    t1 = threading.Thread(target=worker, args=(1,))

    start = time.perf_counter()
    t0.start()
    t1.start()
    t0.join()
    t1.join()
    elapsed = time.perf_counter() - start

    expected = 2 * num_iterations
    actual = counter[0]
    print(f"  Expected counter: {expected}")
    print(f"  Actual counter:   {actual}")
    if actual == expected:
        print(f"  PASS -- no mutual exclusion violations")
    else:
        print(f"  FAIL -- {expected - actual} lost updates detected")
    print(f"  Time: {elapsed:.3f}s")

    print("\n  Barrier placement summary:")
    print("  -------------------------------------------------")
    print("  Location          | Barrier Type     | Why")
    print("  -------------------------------------------------")
    print("  After flag+turn   | Full (MFENCE)    | Prevent store-load")
    print("    stores, before  |                  | reorder of flag/turn")
    print("    flag[j] read    |                  | writes vs reads")
    print("  Before flag=False | Release (on ARM) | Ensure CS stores")
    print("    (release)       | None on x86 TSO  | visible before unlock")
    print("  -------------------------------------------------")


def solution_4():
    """Identify missing memory barriers in code snippets."""
    print("\n--- Exercise 4: Missing Memory Barriers ---\n")

    diagnoses = [
        {
            "snippet": 1,
            "title": "Producer-Consumer Flag",
            "bug": (
                "The store to 'data' (line 1) can be reordered AFTER the "
                "store to 'ready' (line 2) on a weak memory model. The "
                "consumer may see ready=1 but read stale data=0."
            ),
            "barrier_type": "Release barrier (store-store) on producer; "
                           "Acquire barrier (load-load) on consumer",
            "location": (
                "PRODUCER: release barrier between line 1 and line 2 "
                "(ensures data store is visible before ready store). "
                "CONSUMER: acquire barrier between line 3 and line 4 "
                "(ensures ready load completes before data load)."
            ),
            "note": (
                "On x86 TSO: store-store order is guaranteed, so the "
                "producer side is safe. But the compiler could still "
                "reorder, so a compiler barrier is needed at minimum. "
                "On ARM/POWER: hardware barriers are essential on both sides."
            ),
        },
        {
            "snippet": 2,
            "title": "Spin-Lock Release",
            "bug": (
                "The critical section store (line 1: shared_counter += 1) "
                "can be reordered AFTER the lock release store "
                "(line 2: locked = 0) on weak models. Another thread may "
                "acquire the lock and read a stale shared_counter."
            ),
            "barrier_type": "Release barrier (store-store)",
            "location": (
                "Between line 1 and line 2 (the lock release). "
                "This ensures all critical-section writes are globally "
                "visible before the lock appears free. "
                "Consumer side (line 3->4) needs an acquire barrier "
                "after observing locked==0."
            ),
            "note": (
                "This is why unlock implementations use a 'store-release' "
                "on the lock word, and lock implementations use a "
                "'load-acquire' or an atomic RMW with acquire semantics."
            ),
        },
        {
            "snippet": 3,
            "title": "Double-Checked Locking",
            "bug": (
                "The store to 'instance' (line 5) can become visible to "
                "other cores BEFORE the initialization inside "
                "allocate_and_init() (line 4) completes. A racing thread "
                "at line 1 sees instance != NULL and uses a partially "
                "constructed object at line 9."
            ),
            "barrier_type": "Release barrier on the writer side (line 4->5); "
                           "Acquire barrier on the reader side (line 1->9)",
            "location": (
                "WRITER: release barrier between line 4 and line 5 "
                "(ensure init completes before pointer publication). "
                "READER: acquire barrier after reading instance at line 1 "
                "(ensure subsequent use sees fully initialized object). "
                "In C++11: use std::atomic<T*> with memory_order_release "
                "for the store and memory_order_acquire for the load."
            ),
            "note": (
                "This is the classic DCLP (Double-Checked Locking Pattern) "
                "bug. Broken in C++ before C++11 memory model. In Java, "
                "fixed by declaring instance as 'volatile'."
            ),
        },
        {
            "snippet": 4,
            "title": "Dekker's Algorithm",
            "bug": (
                "The store to flag[i] (lines 1,4) can be reordered with "
                "the load of flag[j] (lines 2,5) due to store-load "
                "reordering. Both threads can see flag[other]==0 and both "
                "enter the critical section simultaneously."
            ),
            "barrier_type": "Full barrier (MFENCE) -- must prevent "
                           "store-load reordering",
            "location": (
                "Thread 0: full barrier between line 1 and line 2. "
                "Thread 1: full barrier between line 4 and line 5. "
                "A release barrier is NOT sufficient here -- we need "
                "to prevent store-load reordering specifically, which "
                "requires MFENCE on x86 or DMB ISH + ISB on ARM."
            ),
            "note": (
                "Even on x86 TSO, this is broken without MFENCE because "
                "TSO allows store-load reordering. This is why Dekker's "
                "and Peterson's algorithms need special treatment on "
                "real hardware."
            ),
        },
    ]

    for d in diagnoses:
        print(f"  Snippet {d['snippet']}: {d['title']}")
        print(f"    Bug:          {d['bug']}")
        print(f"    Barrier Type: {d['barrier_type']}")
        print(f"    Location:     {d['location']}")
        print(f"    Note:         {d['note']}")
        print()


def solution_5():
    """Sequence lock (seqlock) with correct barrier placement."""
    print("\n--- Exercise 5: Sequence Lock (SeqLock) ---\n")

    class SeqLock:
        """
        A sequence lock protecting a composite data structure.

        The sequence number is even when no write is in progress,
        odd when a write is in progress. Readers retry if they observe
        an odd sequence or if the sequence changed during their read.

        Barrier placement:
          Writer:
            seq++ (odd)     -- announce write
            RELEASE BARRIER -- ensure seq increment is visible before data
            write data
            RELEASE BARRIER -- ensure data writes are visible before seq
            seq++ (even)    -- announce write complete

          Reader:
            read seq -> s1
            if odd: retry
            ACQUIRE BARRIER -- ensure seq read completes before data read
            read data
            ACQUIRE BARRIER -- ensure data read completes before seq re-read
            read seq -> s2
            if s1 != s2: retry
        """
        def __init__(self):
            self._seq = 0
            self._lock = threading.Lock()  # writer mutex (single writer)
            # Protected data
            self._timestamp = 0.0
            self._price = 0.0
            self._quantity = 0
            # Simulated barrier using a lock
            self._barrier = threading.Lock()
            # Stats
            self.reader_retries = 0

        def _memory_barrier(self):
            """Simulated memory barrier."""
            self._barrier.acquire()
            self._barrier.release()

        def write(self, timestamp, price, quantity):
            """Writer side: update data under sequence lock."""
            with self._lock:  # serialize writers
                # Step 1: increment seq to odd (write in progress)
                self._seq += 1
                # Step 2: RELEASE BARRIER -- ensure seq store is visible
                #         before data stores, preventing readers from
                #         reading half-updated data with an even seq
                self._memory_barrier()
                # Step 3: write data (may be non-atomic for composite types)
                self._timestamp = timestamp
                self._price = price
                self._quantity = quantity
                # Step 4: RELEASE BARRIER -- ensure all data stores are
                #         globally visible before the seq store
                self._memory_barrier()
                # Step 5: increment seq to even (write complete)
                self._seq += 1

        def read(self):
            """
            Reader side: read data consistently.
            Returns (timestamp, price, quantity) or retries on conflict.
            Lock-free on the reader path -- no mutex needed.
            """
            while True:
                # Step 1: read sequence number
                s1 = self._seq
                # Step 2: if odd, writer is active -- retry immediately
                if s1 % 2 != 0:
                    self.reader_retries += 1
                    continue
                # Step 3: ACQUIRE BARRIER -- ensure seq load completes
                #         before data loads (prevent speculative reads
                #         from returning data from a future write)
                self._memory_barrier()
                # Step 4: read the data
                ts = self._timestamp
                px = self._price
                qt = self._quantity
                # Step 5: ACQUIRE BARRIER -- ensure data loads complete
                #         before seq re-read
                self._memory_barrier()
                # Step 6: re-read sequence number
                s2 = self._seq
                # Step 7: if seq changed, data may be inconsistent -- retry
                if s1 != s2:
                    self.reader_retries += 1
                    continue
                return (ts, px, qt)

    # Stress test
    seqlock = SeqLock()
    num_writes = 50_000
    num_readers = 4
    reads_per_reader = 50_000
    errors = [0]
    total_reads = [0]

    def writer():
        for i in range(num_writes):
            ts = time.monotonic()
            price = 100.0 + (i % 1000) * 0.01
            qty = i % 500
            seqlock.write(ts, price, qty)

    def reader(reader_id):
        local_errors = 0
        local_reads = 0
        for _ in range(reads_per_reader):
            ts, price, qty = seqlock.read()
            local_reads += 1
            # Consistency check: price and qty should correspond
            # price = 100.0 + (write_i % 1000) * 0.01
            # qty = write_i % 500
            # We can't check exact correspondence without knowing
            # write_i, but we CAN check the values are in valid ranges
            if not (100.0 <= price <= 110.0):
                local_errors += 1
            if not (0 <= qty < 500):
                local_errors += 1
        errors[0] += local_errors
        total_reads[0] += local_reads

    print(f"  Configuration:")
    print(f"    Writers: 1 (writing {num_writes} updates)")
    print(f"    Readers: {num_readers} (each reading {reads_per_reader} times)")

    threads = []
    w = threading.Thread(target=writer)
    threads.append(w)
    for i in range(num_readers):
        r = threading.Thread(target=reader, args=(i,))
        threads.append(r)

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print(f"\n  Results:")
    print(f"    Total reads:     {total_reads[0]:>10}")
    print(f"    Reader retries:  {seqlock.reader_retries:>10}")
    print(f"    Data errors:     {errors[0]:>10}")
    print(f"    Final seq:       {seqlock._seq:>10} "
          f"(expected {num_writes * 2})")
    print(f"    Time:            {elapsed:>10.3f}s")

    if errors[0] == 0:
        print(f"    PASS -- all reads returned consistent data")
    else:
        print(f"    FAIL -- {errors[0]} inconsistent reads detected")

    retry_pct = (seqlock.reader_retries / total_reads[0] * 100
                 if total_reads[0] > 0 else 0)
    print(f"\n  Retry rate: {retry_pct:.2f}% -- this shows contention.")
    print(f"  SeqLock excels when writes are rare and reads are frequent.")
    print(f"  In HFT: used for market data distribution (1 writer, many")
    print(f"  readers) where readers must never block the writer.")

    # Show barrier placement summary
    print(f"\n  Barrier Placement Summary:")
    print(f"  -------------------------------------------------------")
    print(f"  Location                   | Barrier    | Prevents")
    print(f"  -------------------------------------------------------")
    print(f"  Writer: after seq++ (odd)  | Release    | Reader seeing")
    print(f"                             |            | data before seq")
    print(f"  Writer: before seq++ (even)| Release    | seq going even")
    print(f"                             |            | before data lands")
    print(f"  Reader: after seq read     | Acquire    | Speculative data")
    print(f"                             |            | read before seq")
    print(f"  Reader: after data read    | Acquire    | seq2 read before")
    print(f"                             |            | data read done")
    print(f"  -------------------------------------------------------")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 33: MEMORY ORDERING AND BARRIERS")
    print("=" * 60 + "\n")

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("\n" + "=" * 60)
    print("  ALL EXERCISES COMPLETE")
    print("=" * 60 + "\n")
