"""
Day 58: Memory Ordering and Memory Barriers
=============================================

HFT firms (HRT, Jump Trading, Tower, Citadel) ask about memory ordering
because lock-free algorithms DEPEND on it for correctness.  Without
understanding memory ordering, you cannot reason about why a lock-free
queue works -- or why it might break.

=============================================================================
1. WHY MEMORY REORDERING HAPPENS
=============================================================================

    Modern CPUs do NOT execute instructions in program order.  They
    reorder for performance:

    a) COMPILER REORDERING: The compiler moves loads/stores to reduce
       stalls.  If it sees no dependency between two writes, it may
       swap them.

    b) CPU OUT-OF-ORDER EXECUTION: The CPU has a reorder buffer (ROB)
       and can execute later instructions while earlier ones wait for
       cache misses.

    c) STORE BUFFERS: Writes go into a per-core store buffer before
       reaching the cache.  Other cores cannot see these writes until
       they drain.  This means Core 0's write might be visible to
       Core 0 immediately (store-buffer forwarding) but invisible to
       Core 1 for some time.

    Example of dangerous reordering:

        # Thread 1                 # Thread 2
        data = 42                  while not ready:
        ready = True                   pass
                                   print(data)  # might print 0!

    The compiler or CPU might reorder Thread 1 so that ready = True
    happens BEFORE data = 42.  Thread 2 sees ready but gets stale data.

=============================================================================
2. MEMORY ORDERING LEVELS
=============================================================================

    From weakest (fastest) to strongest (slowest):

    RELAXED (memory_order_relaxed)
      - No ordering guarantees at all.
      - Only guarantees atomicity of the operation itself.
      - Use for: counters where order doesn't matter.

    ACQUIRE (memory_order_acquire) -- on LOADS
      - All reads/writes AFTER this load cannot be reordered BEFORE it.
      - "Acquire the right to see what the releasing thread published."
      - Think of it as: nothing leaks UP past an acquire.

    RELEASE (memory_order_release) -- on STORES
      - All reads/writes BEFORE this store cannot be reordered AFTER it.
      - "Release (publish) everything I've done so far."
      - Think of it as: nothing leaks DOWN past a release.

    ACQUIRE-RELEASE (memory_order_acq_rel)
      - Both acquire and release on the same operation (e.g., CAS).

    SEQUENTIALLY CONSISTENT (memory_order_seq_cst)
      - Strongest.  All seq_cst operations across ALL threads appear
        in a single total order that every thread agrees on.
      - Default in C++ std::atomic.  Slowest but easiest to reason about.

    ┌─────────────────────────────────────────────────────────────┐
    │  ACQUIRE fence                                              │
    │  ════════════ nothing moves above this line ════════════    │
    │  ... all subsequent reads/writes stay below ...             │
    │                                                             │
    │  ... all prior reads/writes stay above ...                  │
    │  ════════════ nothing moves below this line ════════════    │
    │  RELEASE fence                                              │
    └─────────────────────────────────────────────────────────────┘

=============================================================================
2b. THE volatile KEYWORD (C/C++/Java)
=============================================================================

    volatile is one of the most misunderstood keywords in systems programming.
    Its meaning differs by language:

    C/C++ volatile:
      - Tells the COMPILER: "don't optimize away loads/stores to this variable."
      - Every read/write goes to memory, not a register cache.
      - Does NOT provide atomicity.  Does NOT prevent CPU reordering.
      - Use for: memory-mapped I/O registers, signal handlers, setjmp/longjmp.
      - DO NOT use for thread synchronization -- it is NOT enough.
        (Use std::atomic instead.)

    Java volatile:
      - Much stronger.  Provides:
        1. Visibility: writes are immediately visible to all threads.
        2. Ordering: acts as an acquire-release barrier.
        3. Atomicity: for reads/writes of 32-bit values (and 64-bit with volatile).
      - Java volatile ≈ C++ std::atomic with memory_order_seq_cst.

    Python:
      - No volatile keyword.  The GIL provides implicit barriers between
        bytecode instructions.  For free-threaded Python (3.13+), use
        threading primitives (Lock, Event) for synchronization.

    INTERVIEW: "What does volatile do?" →
      In C/C++: prevents compiler optimization, NOT thread-safe.
      In Java: provides visibility + ordering + partial atomicity.
      "Can you use volatile instead of a mutex?" →
      In C/C++: NO.  In Java: only for simple flag variables (no compound
      read-modify-write).  For counters, use AtomicInteger.

=============================================================================
3. THE ACQUIRE-RELEASE PATTERN
=============================================================================

    The classic producer-consumer handoff:

        Producer (Thread 1):           Consumer (Thread 2):
          data = 42                      while not flag.load(ACQUIRE):
          flag.store(True, RELEASE)          pass
                                         assert data == 42  # guaranteed!

    The RELEASE on the store ensures data = 42 is visible before
    flag = True.  The ACQUIRE on the load ensures the consumer sees
    data = 42 after seeing flag = True.

    This is the HAPPENS-BEFORE relationship:
      "Everything before a release HAPPENS-BEFORE everything after
       the matching acquire."

=============================================================================
4. x86 TOTAL STORE ORDER (TSO)
=============================================================================

    x86 CPUs use Total Store Order:
      - Loads are NOT reordered with other loads.
      - Stores are NOT reordered with other stores.
      - Loads CAN be reordered before earlier stores (to different addresses).
      - Stores from one core become visible to other cores in order.

    This means x86 automatically provides acquire-release semantics
    for most operations!  Only STORE-LOAD reordering can happen.

    ARM and RISC-V have WEAKER memory models -- they allow more
    reorderings, so explicit barriers are more important there.

    ┌──────────────────────────────────────────────────┐
    │  Reordering allowed?    x86-TSO    ARM/RISC-V   │
    │  ──────────────────     ───────    ──────────    │
    │  Load  → Load           No         YES           │
    │  Load  → Store          No         YES           │
    │  Store → Store          No         YES           │
    │  Store → Load           YES        YES           │
    └──────────────────────────────────────────────────┘

=============================================================================
5. PYTHON AND MEMORY ORDERING
=============================================================================

    The GIL acts as an implicit FULL MEMORY BARRIER:
      - Every GIL acquire/release is a seq_cst fence.
      - So in CPython, you generally cannot observe reordering
        between Python-level operations.

    BUT:
      - Free-threaded Python (3.13+ with --disable-gil) removes
        this safety net.  Code that was "accidentally correct"
        under the GIL may break.
      - C extensions can release the GIL and operate without barriers.
      - Understanding memory ordering is essential for reasoning about
        lock-free algorithms, even when implementing them in Python
        with a simulated CAS.

=============================================================================
6. MEMORY BARRIERS / FENCES
=============================================================================

    A memory barrier (fence) is a CPU instruction that prevents
    reordering across it:

    LOAD FENCE (lfence):   All loads before complete before loads after.
    STORE FENCE (sfence):  All stores before complete before stores after.
    FULL FENCE (mfence):   All loads AND stores before complete before
                           any load or store after.

    In C/C++: std::atomic_thread_fence(memory_order)
    In Python: threading.Lock acquire/release acts as a full fence.
    In Java: volatile reads/writes have acquire/release semantics.

    Cost: a full fence on x86 is ~20-40 ns.  On ARM, barriers are
    cheaper individually but needed more often.
"""

import threading
import time
import ctypes
import sys

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates memory ordering effects using Python variables.
# In production C/C++, you would use std::atomic with memory_order instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Demo 1: The flag-based communication problem
# ---------------------------------------------------------------------------

def demo_flag_communication():
    """Show the classic producer-consumer flag pattern and why ordering matters."""

    print("=" * 65)
    print("DEMO 1: Flag-Based Communication -- Why Ordering Matters")
    print("=" * 65)

    shared_data = [0]
    ready_flag = [False]
    results = []
    iterations = 100_000

    def producer():
        for i in range(iterations):
            shared_data[0] = i + 1
            ready_flag[0] = True
            ready_flag[0] = False

    def consumer():
        observed_ready = 0
        observed_wrong = 0
        for _ in range(iterations):
            if ready_flag[0]:
                observed_ready += 1
                if shared_data[0] == 0:
                    observed_wrong += 1
        results.append((observed_ready, observed_wrong))

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=consumer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    observed_ready, observed_wrong = results[0] if results else (0, 0)

    print(f"""
  Iterations: {iterations:,}
  Consumer saw ready=True: {observed_ready:,} times
  Consumer saw data=0 when ready=True: {observed_wrong} times

  In CPython, the GIL acts as a memory barrier so reordering between
  Python statements is unlikely.  But in C/C++ without barriers, the
  compiler or CPU could reorder the producer's writes so that
  ready=True becomes visible BEFORE data is set.

  INTERVIEW ANSWER: "The GIL provides implicit sequential consistency
  in CPython.  Without it (C++, free-threaded Python, or inside C
  extensions), you need explicit acquire-release semantics to ensure
  the consumer sees the producer's data when it sees the flag."
""")


# ---------------------------------------------------------------------------
# Demo 2: Lock as a memory barrier
# ---------------------------------------------------------------------------

def demo_lock_as_barrier():
    """Show how a lock provides acquire-release memory ordering."""

    print("=" * 65)
    print("DEMO 2: Lock = Acquire + Release Barrier")
    print("=" * 65)

    lock = threading.Lock()
    shared = {"data": 0, "ready": False}
    consumer_saw = [None]

    def producer():
        local_data = 42
        with lock:  # <-- ACQUIRE barrier on entry
            shared["data"] = local_data
            shared["ready"] = True
            # <-- RELEASE barrier on exit

    def consumer():
        while True:
            with lock:  # <-- ACQUIRE barrier
                if shared["ready"]:
                    consumer_saw[0] = shared["data"]
                    break
                    # <-- RELEASE barrier on exit

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=consumer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"  Consumer saw data = {consumer_saw[0]}")
    print(f"""
  The lock guarantees:
    1. ACQUIRE on lock(): nothing after can move before the lock.
    2. RELEASE on unlock(): nothing before can move after the unlock.
    3. Combined: everything inside the critical section is VISIBLE to
       the next thread that acquires the same lock.

  This is why lock-based code is "easier" -- the lock provides
  memory ordering for free.  Lock-free code must manage ordering
  explicitly with atomic operations and barriers.
""")


# ---------------------------------------------------------------------------
# Demo 3: Acquire-Release vs Sequential Consistency (simulation)
# ---------------------------------------------------------------------------

def demo_acquire_release_vs_seqcst():
    """Simulate the difference between acquire-release and seq_cst ordering."""

    print("=" * 65)
    print("DEMO 3: Acquire-Release vs Sequential Consistency")
    print("=" * 65)

    print("""
  Consider two flags, X and Y, each written by a different thread:

      Thread 1: X = 1  (release)     Thread 2: Y = 1  (release)
      Thread 3: if X then read Y     Thread 4: if Y then read X

  SEQUENTIAL CONSISTENCY (seq_cst):
    All threads agree on ONE total order of operations.
    If T3 sees X=1, and T4 sees Y=1, then at least one of them
    must also see the other flag set.  It's impossible for T3 to
    see X=1,Y=0 AND T4 to see Y=1,X=0 simultaneously.

  ACQUIRE-RELEASE:
    Only pairs of release-acquire on the SAME variable synchronize.
    T1's release of X synchronizes with T3's acquire of X.
    T2's release of Y synchronizes with T4's acquire of Y.
    But T3 and T4 may disagree about the relative order of X and Y!

    So T3 CAN see X=1,Y=0 AND T4 CAN see Y=1,X=0.  This is the
    classic "independent reads of independent writes" (IRIW) scenario.

  COST DIFFERENCE:
    seq_cst on x86: MFENCE or LOCK-prefixed instruction (~20 ns)
    acquire-release on x86: free (TSO provides it naturally)
    acquire-release on ARM: DMB/DSB instructions (~5-15 ns)

  INTERVIEW TIP: "Use the weakest ordering that's correct.  If you
  only need a producer-consumer handoff, acquire-release suffices.
  If you need a total order visible to all threads, use seq_cst."
""")

    # Demonstrate with Python's threading Event (which uses seq_cst under the hood)
    x_set = threading.Event()
    y_set = threading.Event()
    results_3 = []
    results_4 = []

    def thread_1():
        x_set.set()

    def thread_2():
        y_set.set()

    def thread_3():
        x_set.wait(timeout=0.1)
        results_3.append(("X", x_set.is_set(), "Y", y_set.is_set()))

    def thread_4():
        y_set.wait(timeout=0.1)
        results_4.append(("Y", y_set.is_set(), "X", x_set.is_set()))

    threads = [
        threading.Thread(target=thread_1),
        threading.Thread(target=thread_2),
        threading.Thread(target=thread_3),
        threading.Thread(target=thread_4),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Thread 3 observed: {results_3}")
    print(f"  Thread 4 observed: {results_4}")
    print(f"  (Under seq_cst/GIL, both see consistent state)\n")


# ---------------------------------------------------------------------------
# Demo 4: Dekker's algorithm and memory barriers
# ---------------------------------------------------------------------------

def demo_dekkers_algorithm():
    """Show why Dekker's mutual exclusion algorithm needs memory barriers."""

    print("=" * 65)
    print("DEMO 4: Dekker's Algorithm -- Needs Memory Barriers")
    print("=" * 65)

    print("""
  Dekker's algorithm (1965) -- the first correct mutual exclusion
  algorithm for two threads using only shared memory (no hardware
  lock instructions):

      flag[0] = False, flag[1] = False, turn = 0

      Thread 0:                    Thread 1:
        flag[0] = True               flag[1] = True
        while flag[1]:               while flag[0]:
          if turn == 1:                if turn == 0:
            flag[0] = False              flag[1] = False
            while turn == 1: pass        while turn == 0: pass
            flag[0] = True               flag[1] = True
        # critical section           # critical section
        turn = 1                      turn = 0
        flag[0] = False               flag[1] = False

  WITHOUT memory barriers, this BREAKS on modern CPUs:
    - Thread 0 writes flag[0]=True, but the store sits in the store
      buffer.
    - Thread 0 reads flag[1] from cache (still False).
    - Thread 1 does the same: writes flag[1]=True (in store buffer),
      reads flag[0] (still False from cache).
    - BOTH threads enter the critical section!

  The fix: a STORE-LOAD barrier (mfence on x86) between the write
  to flag[i] and the read of flag[j].

  This is the ONLY reordering x86 allows (store-load), and it's
  exactly the one that breaks Dekker's algorithm.
""")

    # Demonstrate with Python (GIL prevents the reordering)
    flag = [False, False]
    turn = [0]
    critical_count = [0]
    violations = [0]
    in_critical = [False]
    iterations = 50_000

    def dekker_thread(tid):
        other = 1 - tid
        for _ in range(iterations):
            flag[tid] = True
            while flag[other]:
                if turn[0] == other:
                    flag[tid] = False
                    while turn[0] == other:
                        pass
                    flag[tid] = True
            # Critical section
            if in_critical[0]:
                violations[0] += 1
            in_critical[0] = True
            critical_count[0] += 1
            in_critical[0] = False
            turn[0] = other
            flag[tid] = False

    t0 = threading.Thread(target=dekker_thread, args=(0,))
    t1 = threading.Thread(target=dekker_thread, args=(1,))
    t0.start()
    t1.start()
    t0.join()
    t1.join()

    print(f"  Critical section entries: {critical_count[0]:,}")
    print(f"  Mutual exclusion violations: {violations[0]}")
    print(f"""
  Under CPython's GIL, Dekker's algorithm works because the GIL
  acts as a full memory barrier.  In C/C++ on x86 without barriers,
  the store-load reordering would cause violations.

  INTERVIEW KEY POINT: "On x86, the only reordering is store-load.
  Dekker's algorithm is the textbook example of code that breaks
  from exactly this reordering.  Adding an MFENCE between the flag
  write and the opponent's flag read fixes it."
""")


# ---------------------------------------------------------------------------
# Demo 5: Happens-before relationships
# ---------------------------------------------------------------------------

def demo_happens_before():
    """Explain happens-before with concrete examples."""

    print("=" * 65)
    print("DEMO 5: Happens-Before Relationships")
    print("=" * 65)

    print("""
  The HAPPENS-BEFORE relation (→) defines when one operation's
  effects are guaranteed visible to another:

  RULE 1: Program order
    Within a single thread, earlier statements happen-before later ones.
    a = 1; b = 2;  →  a=1 happens-before b=2

  RULE 2: Lock release → Lock acquire
    unlock(m) happens-before the next lock(m) by any thread.
    Everything before the unlock is visible after the lock.

  RULE 3: Volatile/atomic write → Volatile/atomic read
    A release-store happens-before a matching acquire-load.
    (Same variable, same memory location.)

  RULE 4: Thread start/join
    thread.start() happens-before the first statement in the thread.
    The last statement in a thread happens-before thread.join() returns.

  RULE 5: Transitivity
    If A → B and B → C, then A → C.

  EXAMPLE combining rules:
    Thread 1:                  Thread 2:
      x = 42        (1)         t1.join()       (4)  [Rule 4: 3→4]
      lock(m)       (2)         print(x)        (5)  [Rule 1: 4→5]
      y = 100       (3)
                                # x is guaranteed to be 42 at (5)
                                # because 1→2→3→4→5 by transitivity

  These rules are what make concurrent programs CORRECT.  Without
  happens-before, you cannot prove that a value written by one
  thread will be seen by another.
""")

    # Demonstrate with join
    result = [0]

    def writer():
        result[0] = 42

    t = threading.Thread(target=writer)
    t.start()
    t.join()  # happens-before: writer's result[0]=42 is visible here

    print(f"  After join, result = {result[0]}")
    print(f"  (Guaranteed by happens-before Rule 4: join synchronizes)\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <thread>
#include <cassert>

// std::atomic replaces Python's non-atomic variable access.
// memory_order controls compiler/CPU reordering.

std::atomic<int> data{0};
std::atomic<bool> ready{false};

// --- RELAXED: only atomicity, no ordering ---
// Use for counters where order does not matter.
std::atomic<uint64_t> counter{0};
// counter.fetch_add(1, std::memory_order_relaxed);

// --- STORE-RELEASE / LOAD-ACQUIRE pattern ---
// The producer-consumer handoff. Replaces Python's
// "data = 42; flag = True" with ordering guarantees.
void producer() {
    data.store(42, std::memory_order_relaxed);          // payload
    ready.store(true, std::memory_order_release);       // publish
    // release: everything ABOVE this store is visible
    // to the thread that does the matching acquire load.
}

void consumer() {
    while (!ready.load(std::memory_order_acquire)) {}   // wait
    // acquire: everything BELOW this load sees the
    // producer's writes that preceded the release store.
    assert(data.load(std::memory_order_relaxed) == 42); // guaranteed
}

// --- SEQ_CST: total order visible to all threads ---
// Default for std::atomic. Strongest, slowest (~20 ns on x86).
// std::atomic<int> x{0};
// x.store(1);  // implicitly memory_order_seq_cst

// --- STANDALONE FENCE ---
// std::atomic_thread_fence(std::memory_order_release);
// Equivalent to a release barrier without tying it to a specific store.

// KEY: Use the weakest ordering that is correct.
// acquire-release for producer-consumer, seq_cst for total ordering.
"""

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 58: MEMORY ORDERING AND MEMORY BARRIERS")
    print("*" * 65)
    print()

    demo_flag_communication()
    demo_lock_as_barrier()
    demo_acquire_release_vs_seqcst()
    demo_dekkers_algorithm()
    demo_happens_before()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. CPUs AND COMPILERS REORDER MEMORY OPERATIONS
       Out-of-order execution, store buffers, and compiler optimizations
       mean program order != execution order != visibility order.

    2. FOUR ORDERING LEVELS: RELAXED < ACQUIRE < RELEASE < SEQ_CST
       Use the weakest that's correct.  Acquire-release is usually
       enough for producer-consumer.  seq_cst for total ordering.

    3. ACQUIRE = "nothing moves up", RELEASE = "nothing moves down"
       Together they create a happens-before edge between the
       releasing thread and the acquiring thread.

    4. x86 IS TSO (Total Store Order)
       Only store-load reordering happens.  ARM/RISC-V are weaker
       and allow more reorderings.

    5. PYTHON'S GIL = IMPLICIT FULL BARRIER
       Under CPython, reordering between Python statements is
       invisible.  Free-threaded Python (3.13+) removes this.

    6. HAPPENS-BEFORE IS THE REASONING TOOL
       If A happens-before B, then A's effects are visible to B.
       No happens-before = no guarantee = potential data race.

    7. LOCKS PROVIDE BARRIERS FOR FREE
       Lock acquire = acquire barrier.  Lock release = release barrier.
       Lock-free code must manage barriers explicitly.
    """)
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jeff Preshing, "Acquire and Release Semantics" — the precise meaning of
#   acquire/release and the happens-before edge they create between threads —
#   https://preshing.com/20120913/acquire-and-release-semantics/
# - Jeff Preshing, "Weak vs. Strong Memory Models" — why x86 is TSO while
#   ARM/POWER reorder far more, and what that means for your barriers —
#   https://preshing.com/20120930/weak-vs-strong-memory-models/
# - cppreference, std::memory_order — the canonical reference for
#   relaxed/acquire/release/seq_cst and exactly what each forbids —
#   https://en.cppreference.com/w/cpp/atomic/memory_order
# =============================================================================
