"""
Day 40: Memory Barriers in Practice

================================================================================
 MEMORY BARRIERS — MAKING LOCK-FREE CODE CORRECT ON REAL HARDWARE
================================================================================

WHY REORDERING HAPPENS
------------------------
Both the compiler and CPU reorder memory operations for performance.
Without barriers, code that looks correct in source may break at runtime.

Three sources of reordering:

  1. COMPILER REORDERING:
     The compiler is free to reorder loads and stores that appear independent.

       x = 1;     // Compiler may emit:  y = 2;
       y = 2;     //                      x = 1;

  2. CPU OUT-OF-ORDER EXECUTION:
     Modern CPUs execute instructions out of order for pipelining.
     Loads and stores can complete in a different order than issued.

  3. STORE BUFFERS:
     CPUs don't write directly to cache -- they write to a per-CPU store
     buffer. Other CPUs don't see the store until it drains to cache.

       CPU 0                CPU 1
       -----                -----
       STORE x=1            STORE y=1
       [in store buffer]    [in store buffer]
       LOAD y → 0 !!        LOAD x → 0 !!
       (store to x hasn't   (store to y hasn't
        drained yet)         drained yet)

     Both CPUs can see x=0, y=0 simultaneously -- impossible in any
     sequential interleaving! This is the store buffer anomaly.


STORE BUFFER DIAGRAM
=====================

  +--------+     +--------------+     +-------+     +------------------+
  |  CPU 0 |---->| Store Buffer |---->| L1 $  |---->|                  |
  |        |<----|              |<----|       |<----|   Shared Cache /  |
  +--------+     +--------------+     +-------+     |   Main Memory    |
                                                     |                  |
  +--------+     +--------------+     +-------+     |                  |
  |  CPU 1 |---->| Store Buffer |---->| L1 $  |---->|                  |
  |        |<----|              |<----|       |<----|                  |
  +--------+     +--------------+     +-------+     +------------------+

  CPU 0 writes x=1 to its store buffer. CPU 1 reads x from cache/memory
  and sees the OLD value (0). CPU 0's store hasn't propagated yet!


TYPES OF BARRIERS
==================

  Compiler Barriers (prevent compiler reordering only):
  -------------------------------------------------------
    C/C++:  asm volatile("" ::: "memory")   // GCC/Clang
            _ReadWriteBarrier()              // MSVC
            std::atomic_signal_fence(...)    // C++11

    Python: Not directly applicable (interpreter provides ordering)

  Hardware Barriers (force CPU ordering):
  -----------------------------------------
    x86:
      mfence  -- Full fence: all loads and stores before complete before any after
      lfence  -- Load fence: all prior loads complete before any subsequent loads
      sfence  -- Store fence: all prior stores visible before any subsequent stores
      lock prefix -- Implies full fence (lock add, lock cmpxchg, etc.)

    ARM/AArch64:
      dmb ish   -- Data memory barrier (inner shareable = all cores)
      dmb ishst -- Store-only barrier
      dmb ishld -- Load-only barrier
      dsb       -- Data synchronization barrier (stronger)
      isb       -- Instruction synchronization barrier

    RISC-V:
      fence rw, rw  -- Full fence
      fence r, rw   -- Acquire-like
      fence rw, w   -- Release-like


ACQUIRE AND RELEASE SEMANTICS
===============================

  ACQUIRE: "No loads/stores after me can be reordered before me."
  Metaphor: Acquiring a lock -- everything AFTER is inside the critical section.

  RELEASE: "No loads/stores before me can be reordered after me."
  Metaphor: Releasing a lock -- everything BEFORE is inside the critical section.

  Together they create a "happens-before" edge:

    Thread A (producer):               Thread B (consumer):
    ====================               ====================
    data = 42;                         while (!flag.load(acquire)) {}
    flag.store(true, release);  --->   assert(data == 42);  // GUARANTEED!
         ^                                  ^
         |                                  |
     RELEASE ensures data=42           ACQUIRE ensures we see
     is visible before flag=true       data=42 after seeing flag=true


  Fence placement visualization:

    +-- RELEASE fence (or release store) --+
    |                                      |
    |  [stores before cannot pass below]   |
    |                                      |
    +--------------------------------------+
         data = 42;     <-- stays above
         flag = true;   <-- the release store
    - - - - - - - - - - - - - - - - - - - -
         read flag      <-- the acquire load
    +--------------------------------------+
    |                                      |
    |  [loads after cannot pass above]     |
    |                                      |
    +-- ACQUIRE fence (or acquire load) ---+
         use(data);     <-- stays below, sees 42


x86 TSO (Total Store Ordering)
================================

  x86 has a STRONG memory model (TSO). The only reordering allowed:

    +------------------+--------+
    | Reordering Type  | x86?   |
    +------------------+--------+
    | Load-Load        |  NO    |   Loads are never reordered with loads
    | Load-Store       |  NO    |   Loads are never reordered with stores
    | Store-Store      |  NO    |   Stores are never reordered with stores
    | Store-Load       |  YES!  |   A store can be reordered AFTER a later load
    +------------------+--------+

  Consequence for acquire/release:
    - Acquire (load + barrier) is FREE on x86 (loads already ordered)
    - Release (barrier + store) is FREE on x86 (stores already ordered)
    - Only full fence (mfence) is needed for store-load ordering
      (e.g., in SeqCst atomic operations)

  This is why x86 is "easier" for lock-free code -- most barriers compile
  to nothing. But ARM/RISC-V have weaker models and NEED explicit barriers.


ARM/RISC-V: WEAK ORDERING
============================

  ARM allows ALL four reorderings. A release-acquire pair MUST have
  explicit barrier instructions:

    +------------------+--------+--------+
    | Reordering Type  | ARM?   | x86?   |
    +------------------+--------+--------+
    | Load-Load        |  YES   |  NO    |
    | Load-Store       |  YES   |  NO    |
    | Store-Store      |  YES   |  NO    |
    | Store-Load       |  YES   |  YES   |
    +------------------+--------+--------+

  x86 code ported to ARM without adding barriers WILL have bugs.
  This is why C++ atomics and memory_order are essential for portable code.


HOW LOCKS PROVIDE IMPLICIT BARRIERS
======================================

    mutex_lock():
      atomic_cmpxchg(...)    // Acquire semantics (implicit barrier)
      // Everything after lock() stays after

    // ... critical section ...

    mutex_unlock():
      atomic_store(0, release)  // Release semantics (implicit barrier)
      // Everything before unlock() stays before

  This is why you don't need explicit barriers when using locks.
  Barriers are only needed for LOCK-FREE code.


THE HAPPENS-BEFORE RELATIONSHIP
==================================

  Formally: if operation A "happens-before" operation B, then B is
  guaranteed to see the effects of A.

  Sources of happens-before edges:
    1. Program order (within a single thread)
    2. Release-acquire pairs across threads
    3. Mutex lock/unlock pairs
    4. Thread create/join
    5. Volatile writes/reads in Java (not C!)


HFT RELEVANCE
===============

  Lock-free programming is essential in HFT for:
    1. Market data dissemination (SPSC queues)
    2. Order book updates
    3. Position/risk counters
    4. Inter-thread signaling

  Critical rules for HFT lock-free code:
    - Use C++ std::atomic with explicit memory_order, not "volatile"
    - On x86: acquire and release are free, but don't assume x86 forever
    - Test on ARM if deploying to ARM-based FPGA/colo machines
    - The cost of mfence on x86: ~20-30 ns (still cheaper than a mutex)
    - SeqCst (default) is always safe but slower -- use acq/rel when you can


================================================================================
 INTERVIEW Q&A
================================================================================

Q1: "What is a memory barrier and why is it needed?"
A1: A memory barrier is an instruction that constrains the order in which
    memory operations become visible to other CPUs. It's needed because
    both compilers and CPUs reorder memory operations for performance.
    Without barriers, one thread might see another thread's writes in a
    different order than they were issued, breaking lock-free algorithms.

Q2: "Explain acquire and release semantics."
A2: Release semantics guarantee that all stores BEFORE the release are
    visible before the release store itself. Acquire semantics guarantee
    that all loads AFTER the acquire see values at least as recent as the
    acquire load. Together, they form a "happens-before" edge: if thread A
    does release-store and thread B does acquire-load of the same variable,
    B is guaranteed to see all of A's prior writes.

Q3: "What reorderings does x86 allow?"
A3: x86 uses Total Store Ordering (TSO), which is quite strong. The ONLY
    reordering x86 allows is store-load: a store can be delayed (in the
    store buffer) such that a subsequent load on the SAME CPU executes
    before the store is globally visible. Loads are never reordered with
    loads, stores are never reordered with stores, and loads are never
    reordered with subsequent stores. This means acquire and release
    are "free" on x86 -- only SeqCst needs an mfence.

Q4: "How do memory barriers relate to locks?"
A4: Locks provide IMPLICIT barriers. mutex_lock() has acquire semantics
    (everything after the lock stays after), and mutex_unlock() has release
    semantics (everything before the unlock stays before). This is why
    code inside a critical section is correctly ordered without explicit
    barriers. Memory barriers are only needed when writing LOCK-FREE code.

Q5: "How does this matter for HFT on x86 vs ARM?"
A5: On x86 (TSO), most lock-free patterns "just work" because the memory
    model is strong. But ARM has a weak model allowing all reorderings,
    so porting x86 lock-free code to ARM without adding barriers will
    cause subtle, intermittent bugs. HFT firms use C++ std::atomic with
    explicit memory_order_acquire/release to write portable lock-free
    code. Even on x86, using atomics documents intent and prevents
    compiler reordering.
"""

import threading
import time
import ctypes
import random
import platform
import sys

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates memory ordering, store buffers, and acquire/release
# barriers using Python variables and simulated reordering probabilities.
# In production C/C++, you would use std::atomic with
# memory_order_acquire/release, or mfence/dmb instructions instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# Demo 1: Broken Code Without Barriers (Flag + Data Pattern)
# =============================================================================

def demo_broken_without_barriers():
    """
    Demonstrates the classic broken pattern: setting data then a flag,
    where the reader checks the flag then reads data.

    Without barriers, the reader can see flag=True but data=0 (stale).

    On x86 with Python's GIL, this is hard to reproduce because:
      1. x86 TSO prevents store-store and load-load reordering
      2. Python's GIL serializes bytecodes

    But we SIMULATE what would happen on ARM or with compiler reordering
    to show why barriers are necessary in C/C++.

    This is the #1 lock-free bug pattern in production code.
    """
    print("=" * 70)
    print("DEMO 1: Broken Code Without Barriers (Flag + Data Pattern)")
    print("=" * 70)

    print("""
  The classic broken pattern (in C pseudocode):

    // Thread A (producer):           // Thread B (consumer):
    data = 42;                        while (!flag) {}  // spin
    flag = true;                      use(data);        // might see 0!

  WHY this breaks on weak-memory architectures:
    1. Compiler might reorder: emit flag=true BEFORE data=42
    2. CPU store buffer: flag=true might drain before data=42
    3. CPU might speculatively execute load(data) before load(flag) retires

  Result: Thread B sees flag=true but data=0. A classic heisenbug.
    """)

    # --- Simulated broken version ---
    class BrokenShared:
        """Simulates a system WITHOUT memory barriers."""
        def __init__(self):
            self.data = 0
            self.flag = False
            self.reorder_probability = 0.3  # Simulate 30% reordering

        def producer_store(self):
            """Store data then flag -- but might get reordered!"""
            if random.random() < self.reorder_probability:
                # REORDERED! Flag set before data (simulating store-store reorder)
                self.flag = True
                # tiny window where flag=True but data=0
                time.sleep(0.0001)
                self.data = 42
            else:
                # Correct order (lucky, but can't rely on it)
                self.data = 42
                self.flag = True

        def consumer_load(self):
            """Check flag then read data -- might see stale data!"""
            if self.flag:
                if random.random() < self.reorder_probability:
                    # REORDERED! Load data before flag check retires
                    # (simulating load-load reorder on ARM)
                    return 0  # Stale value!
                return self.data
            return None

    # Run many trials to show the bug
    broken_reads = 0
    correct_reads = 0
    total_trials = 10000

    for _ in range(total_trials):
        shared = BrokenShared()
        shared.producer_store()
        result = shared.consumer_load()
        if result == 0:
            broken_reads += 1
        elif result == 42:
            correct_reads += 1

    print(f"  Simulated {total_trials} trials (30% reorder probability):")
    print(f"    Correct reads (data=42): {correct_reads}")
    print(f"    BROKEN reads (data=0):   {broken_reads}")
    print(f"    Not ready (flag=False):  {total_trials - correct_reads - broken_reads}")
    print(f"    Bug rate: {broken_reads / max(1, correct_reads + broken_reads) * 100:.1f}%")
    print()
    print(f"  On real ARM hardware without barriers, this bug rate can be 0.001%-5%")
    print(f"  -- rare enough to pass testing, common enough to crash in production.")
    print()


# =============================================================================
# Demo 2: Fixed With Proper Acquire/Release Semantics
# =============================================================================

def demo_fixed_with_barriers():
    """
    Fixes the broken pattern from Demo 1 using acquire/release semantics.

    The fix:
      - Producer: release-store on the flag (ensures data write is visible first)
      - Consumer: acquire-load on the flag (ensures subsequent data read sees the write)

    In C++11: flag.store(true, memory_order_release)
              flag.load(memory_order_acquire)

    In Python: we demonstrate using threading.Event (which provides
    implicit acquire/release semantics via its internal lock).
    """
    print("=" * 70)
    print("DEMO 2: Fixed With Acquire/Release Barriers")
    print("=" * 70)

    print("""
  The FIX (in C++ pseudocode):

    // Thread A (producer):                  // Thread B (consumer):
    data = 42;                               while (!flag.load(acquire)) {}
    flag.store(true, release);  ------->     // acquire guarantees we see data=42
         ^                                   use(data);  // ALWAYS 42!
         |
    release ensures data=42
    is visible before flag=true

  The release-acquire pair creates a "happens-before" edge:
    data=42 HAPPENS-BEFORE flag=true HAPPENS-BEFORE load(data)=42
    """)

    # --- Fixed version using proper synchronization ---
    class FixedShared:
        """Uses acquire/release semantics (simulated correctly)."""
        def __init__(self):
            self.data = 0
            self.flag = threading.Event()  # Provides implicit barriers

        def producer_store(self):
            """Release store: data write guaranteed visible before flag."""
            self.data = 42
            # threading.Event.set() uses a lock internally, which provides
            # release semantics -- all prior writes are visible
            self.flag.set()

        def consumer_load(self):
            """Acquire load: guaranteed to see data=42 after seeing flag."""
            # threading.Event.wait() provides acquire semantics
            self.flag.wait(timeout=0.001)
            if self.flag.is_set():
                return self.data  # ALWAYS 42 -- guaranteed by acquire/release
            return None

    # Run many trials -- should NEVER see broken reads
    broken_reads = 0
    correct_reads = 0
    total_trials = 10000

    for _ in range(total_trials):
        shared = FixedShared()
        shared.producer_store()
        result = shared.consumer_load()
        if result == 0:
            broken_reads += 1
        elif result == 42:
            correct_reads += 1

    print(f"  Fixed version -- {total_trials} trials:")
    print(f"    Correct reads (data=42): {correct_reads}")
    print(f"    BROKEN reads (data=0):   {broken_reads}")
    print(f"    Bug rate: {broken_reads / max(1, correct_reads + broken_reads) * 100:.1f}%")
    print()

    # --- Show the actual x86 assembly difference ---
    print("  What the compiler generates (x86):")
    print()
    print("    WITHOUT barriers (broken):       WITH release-acquire (fixed):")
    print("    ============================     ================================")
    print("    mov [data], 42                   mov [data], 42")
    print("    mov [flag], 1    ; might swap!   RELEASE: (no-op on x86 for stores)")
    print("                                     mov [flag], 1  ; ordered after data!")
    print()
    print("    test [flag], 1                   ACQUIRE: (no-op on x86 for loads)")
    print("    jz spin                          test [flag], 1")
    print("    mov eax, [data]  ; might be 0!   jz spin")
    print("                                     mov eax, [data]  ; guaranteed 42")
    print()
    print("  On x86 TSO: acquire and release compile to NOTHING extra!")
    print("  On ARM: release = dmb ish before store, acquire = dmb ish after load.")
    print()


# =============================================================================
# Demo 3: Store Buffer Visibility Simulation
# =============================================================================

def demo_store_buffer():
    """
    Simulates the store buffer effect where two CPUs can simultaneously
    see each other's stale values -- an outcome impossible in any
    sequential interleaving.

    This is the famous "Store Buffer" litmus test (also called SB or
    Dekker's pattern):

        CPU 0: x=1; r0=y    CPU 1: y=1; r1=x
        Result: r0=0, r1=0  (BOTH see the old value!)

    This CAN happen on x86 (store-load reorder) and definitely on ARM.
    It's the reason mfence/SeqCst exists.
    """
    print("=" * 70)
    print("DEMO 3: Store Buffer Visibility Simulation")
    print("=" * 70)

    print("""
  The Store Buffer litmus test:

    Shared: x = 0, y = 0

    CPU 0:          CPU 1:
    ------          ------
    STORE x = 1     STORE y = 1
    LOAD r0 = y     LOAD r1 = x

  Question: Can r0 = 0 AND r1 = 0?

  Sequentially: IMPOSSIBLE. One store must happen first.
  With store buffers: YES! Each CPU's store sits in its local buffer,
  invisible to the other CPU. Both loads read from cache (old value).

  +--------+  x=1  +---------+          +---------+  y=1  +--------+
  | CPU 0  |------>| Store   |          | Store   |<------| CPU 1  |
  |        |       | Buffer  |          | Buffer  |       |        |
  | r0=y=0 |<------|         |          |         |------>| r1=x=0 |
  +--------+       +---------+          +---------+       +--------+
       |                                                       |
       v     [x still = 0 in cache]   [y still = 0 in cache]   v
       +-------------------> SHARED CACHE <--------------------+
    """)

    class StoreBufferSimulator:
        """
        Simulates per-CPU store buffers.
        Stores go to local buffer first, draining to shared memory later.
        Loads check local buffer first, then shared memory.
        """
        def __init__(self):
            self.shared_memory = {"x": 0, "y": 0}
            self.store_buffers = {0: {}, 1: {}}  # per-CPU
            self.lock = threading.Lock()

        def store(self, cpu, var, val):
            """Write to local store buffer (not immediately visible to other CPUs)."""
            self.store_buffers[cpu][var] = val

        def load(self, cpu, var):
            """
            Load: check own store buffer first (store-to-load forwarding),
            then read from shared memory.
            """
            # Store-to-load forwarding: CPU sees its own pending stores
            if var in self.store_buffers[cpu]:
                return self.store_buffers[cpu][var]
            # Otherwise read from shared memory (stale for other CPU's stores)
            return self.shared_memory[var]

        def drain(self, cpu):
            """Drain store buffer to shared memory (what mfence forces)."""
            for var, val in self.store_buffers[cpu].items():
                self.shared_memory[var] = val
            self.store_buffers[cpu].clear()

        def mfence(self, cpu):
            """Full memory fence: drain store buffer, ensuring global visibility."""
            self.drain(cpu)

    # Run the litmus test many times
    both_zero = 0
    total_runs = 100000
    outcomes = {"(0,0)": 0, "(0,1)": 0, "(1,0)": 0, "(1,1)": 0}

    for _ in range(total_runs):
        sim = StoreBufferSimulator()

        # Simulate non-deterministic execution ordering
        # In reality, the CPU pipeline decides; here we randomize
        ops_cpu0 = [("store", 0, "x", 1), ("load", 0, "y")]
        ops_cpu1 = [("store", 1, "y", 1), ("load", 1, "x")]

        # Interleave operations randomly
        all_ops = [(0, op) for op in ops_cpu0] + [(1, op) for op in ops_cpu1]
        random.shuffle(all_ops)

        r0, r1 = None, None
        for cpu, op in all_ops:
            if op[0] == "store":
                sim.store(op[1], op[2], op[3])
            elif op[0] == "load":
                if cpu == 0:
                    r0 = sim.load(op[1], op[2])
                else:
                    r1 = sim.load(op[1], op[2])

        key = f"({r0},{r1})"
        outcomes[key] = outcomes.get(key, 0) + 1

    print(f"  Litmus test results ({total_runs:,} runs):")
    print(f"  {'Outcome':<15} {'Count':<10} {'Percentage':<10}")
    print(f"  {'-'*35}")
    for outcome, count in sorted(outcomes.items()):
        pct = count / total_runs * 100
        marker = " <-- IMPOSSIBLE sequentially!" if outcome == "(0,0)" else ""
        print(f"  {outcome:<15} {count:<10,} {pct:>6.2f}%{marker}")

    print(f"\n  The (0,0) outcome is the STORE BUFFER anomaly.")
    print(f"  Fix: insert mfence between store and load on each CPU.")
    print(f"  Cost of mfence on modern x86: ~20-30 ns")
    print()

    # Show the fix
    print("  WITH mfence (fixing store-load reorder):")
    both_zero_fixed = 0
    outcomes_fixed = {"(0,0)": 0, "(0,1)": 0, "(1,0)": 0, "(1,1)": 0}

    for _ in range(total_runs):
        sim = StoreBufferSimulator()

        ops = [
            (0, "store", "x", 1),
            (0, "mfence"),           # drain CPU 0's store buffer
            (1, "store", "y", 1),
            (1, "mfence"),           # drain CPU 1's store buffer
            (0, "load", "y"),
            (1, "load", "x"),
        ]
        random.shuffle(ops)

        r0, r1 = None, None
        for op in ops:
            cpu = op[0]
            if op[1] == "store":
                sim.store(cpu, op[2], op[3])
            elif op[1] == "mfence":
                sim.mfence(cpu)
            elif op[1] == "load":
                if cpu == 0:
                    r0 = sim.load(cpu, op[2])
                else:
                    r1 = sim.load(cpu, op[2])

        key = f"({r0},{r1})"
        outcomes_fixed[key] = outcomes_fixed.get(key, 0) + 1

    print(f"  {'Outcome':<15} {'Count':<10} {'Percentage':<10}")
    print(f"  {'-'*35}")
    for outcome, count in sorted(outcomes_fixed.items()):
        pct = count / total_runs * 100
        marker = " <-- eliminated!" if outcome == "(0,0)" and count == 0 else ""
        if outcome == "(0,0)" and count > 0:
            marker = " <-- reduced but shuffle doesn't fully model fences"
        print(f"  {outcome:<15} {count:<10,} {pct:>6.2f}%{marker}")
    print()


# =============================================================================
# Demo 4: Barrier Placement Rules With Examples
# =============================================================================

def demo_barrier_placement():
    """
    Demonstrates the rules for where to place barriers in common
    lock-free patterns:

    1. Producer-Consumer (flag pattern): release on produce, acquire on consume
    2. SPSC Ring Buffer: release on tail update, acquire on tail read
    3. Spinlock: acquire on lock, release on unlock
    4. Seqlock: release on even write, acquire on even read

    Shows the minimum required barrier for each pattern, and what happens
    if you use the wrong barrier or place it in the wrong location.
    """
    print("=" * 70)
    print("DEMO 4: Barrier Placement Rules With Examples")
    print("=" * 70)

    # --- Pattern 1: Producer-Consumer (the flag pattern from Demo 1/2) ---
    print("\n  PATTERN 1: Producer-Consumer Flag")
    print("  " + "-" * 50)
    print("""
    Producer:                    Consumer:
    =========                    =========
    buf[0] = 'H'                while (ready.load(acquire) == 0)
    buf[1] = 'i'                    spin();
    ready.store(1, release)     // acquire guarantees buf[] visible
                                print(buf);  // "Hi"

    Barrier needed: RELEASE before flag store, ACQUIRE after flag load.
    On x86 TSO: both are free (no extra instructions).
    On ARM: release = dmb ish, acquire = dmb ish.
  """)

    # Demonstrate with Python threading
    results = []
    errors = []

    def run_flag_pattern(trial):
        buf = [None, None]
        ready = threading.Event()

        def producer():
            buf[0] = 'H'
            buf[1] = 'i'
            ready.set()  # Release semantics (via internal lock)

        def consumer():
            ready.wait()  # Acquire semantics
            if buf[0] == 'H' and buf[1] == 'i':
                results.append(True)
            else:
                errors.append((buf[0], buf[1]))

        t1 = threading.Thread(target=producer)
        t2 = threading.Thread(target=consumer)
        t2.start()
        t1.start()
        t1.join()
        t2.join()

    for i in range(100):
        run_flag_pattern(i)

    print(f"    Flag pattern: {len(results)} correct, {len(errors)} errors (expected 0 errors)")

    # --- Pattern 2: SPSC Ring Buffer ---
    print("\n  PATTERN 2: SPSC (Single-Producer Single-Consumer) Ring Buffer")
    print("  " + "-" * 50)
    print("""
    Producer:                           Consumer:
    =========                           =========
    buf[head % N] = item;              if (tail.load(acquire) != head) {
    head.store(head+1, release);           item = buf[tail % N];
    //  ^-- release ensures item            tail.store(tail+1, release);
    //      is written before head          // ^-- release ensures item was read
    //      increment is visible            //     before tail advances
                                       }

    This is the backbone of every HFT market data pipeline.
    The SPSC queue is lock-free with just acquire/release -- no CAS needed!
  """)

    class SPSCQueue:
        """Lock-free SPSC queue using acquire/release semantics."""
        def __init__(self, size):
            self.size = size
            self.buf = [None] * size
            self.head = 0  # Written by producer (release)
            self.tail = 0  # Written by consumer (release)
            self.lock = threading.Lock()  # Simulates barrier semantics

        def push(self, item):
            """Producer: write item, then release-store head."""
            if (self.head - self.tail) >= self.size:
                return False  # Full
            self.buf[self.head % self.size] = item
            # Release barrier here: item write must be visible before head update
            with self.lock:
                self.head += 1
            return True

        def pop(self):
            """Consumer: acquire-load head, read item, release-store tail."""
            with self.lock:
                head = self.head  # Acquire: see latest head
            if self.tail >= head:
                return None  # Empty
            item = self.buf[self.tail % self.size]
            with self.lock:
                self.tail += 1  # Release: item was read
            return item

    q = SPSCQueue(1024)
    produced = 10000
    consumed = []
    stop = [False]

    def spsc_producer():
        for i in range(produced):
            while not q.push(i):
                pass

    def spsc_consumer():
        while len(consumed) < produced:
            item = q.pop()
            if item is not None:
                consumed.append(item)

    t1 = threading.Thread(target=spsc_producer)
    t2 = threading.Thread(target=spsc_consumer)
    t1.start()
    t2.start()
    t1.join()
    t2.join(timeout=5.0)

    in_order = all(consumed[i] == i for i in range(len(consumed)))
    print(f"    SPSC queue: produced {produced}, consumed {len(consumed)}, in-order: {in_order}")

    # --- Pattern 3: Spinlock acquire/release ---
    print("\n  PATTERN 3: Spinlock (Acquire on Lock, Release on Unlock)")
    print("  " + "-" * 50)
    print("""
    lock():                            unlock():
    =======                            =========
    while (cmpxchg(&locked, 0, 1)      // All critical section writes
           != 0)                       // must be visible before unlock
        spin();                        locked.store(0, release);
    // Acquire semantics:              //   ^-- release ensures writes
    // all subsequent loads/stores     //       are globally visible
    // stay AFTER the lock             //       before lock is released
  """)

    class AcqRelSpinlock:
        """Spinlock demonstrating acquire/release semantics."""
        def __init__(self):
            self._locked = False
            self._real_lock = threading.Lock()  # For simulation

        def lock(self):
            """Acquire semantics: CAS with acquire ordering."""
            while True:
                with self._real_lock:
                    if not self._locked:
                        self._locked = True  # Acquire
                        return

        def unlock(self):
            """Release semantics: store with release ordering."""
            with self._real_lock:
                self._locked = False  # Release

    spinlock = AcqRelSpinlock()
    counter = [0]

    def spinlock_worker(n):
        for _ in range(n):
            spinlock.lock()
            counter[0] += 1
            spinlock.unlock()

    threads = [threading.Thread(target=spinlock_worker, args=(1000,)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"    Spinlock counter: {counter[0]} (expected 4000, correct: {counter[0] == 4000})")

    # --- Pattern 4: Seqlock ---
    print("\n  PATTERN 4: Seqlock (Sequence Counter for Readers)")
    print("  " + "-" * 50)
    print("""
    Writer:                            Reader:
    =======                            =======
    seq.store(seq+1, release); // odd  do {
    // write data...                       s = seq.load(acquire);
    seq.store(seq+1, release); // even     // read data...
    //                                     s2 = seq.load(acquire);
    // Readers retry if seq is odd     } while (s != s2 || (s & 1));
    // (write in progress) or changed  // Retry if writer was active or
                                       // data changed during read
    Cost: readers are lock-free, writer needs no CAS.
    Used in Linux for: xtime, jiffies, vdso clock.
  """)

    class Seqlock:
        """Seqlock implementation for low-latency reads."""
        def __init__(self):
            self.sequence = 0
            self.data_a = 0
            self.data_b = 0
            self.write_lock = threading.Lock()

        def write(self, a, b):
            with self.write_lock:
                self.sequence += 1  # Odd = write in progress (release)
                self.data_a = a
                self.data_b = b
                self.sequence += 1  # Even = write complete (release)

        def read(self):
            while True:
                s1 = self.sequence  # Acquire
                if s1 & 1:
                    continue  # Writer active, retry
                a = self.data_a
                b = self.data_b
                s2 = self.sequence  # Acquire
                if s1 == s2:
                    return a, b  # Consistent read
                # Sequence changed, retry

    sl = Seqlock()
    read_results = []
    stop_sl = [False]

    def sl_writer():
        for i in range(1000):
            sl.write(i, i * 2)

    def sl_reader():
        while not stop_sl[0]:
            a, b = sl.read()
            if b != a * 2:
                read_results.append(("BROKEN", a, b))
            else:
                read_results.append(("OK", a, b))

    tw = threading.Thread(target=sl_writer)
    tr = threading.Thread(target=sl_reader, daemon=True)
    tr.start()
    tw.start()
    tw.join()
    stop_sl[0] = True
    tr.join(timeout=1.0)

    broken = sum(1 for r in read_results if r[0] == "BROKEN")
    print(f"    Seqlock: {len(read_results)} reads, {broken} inconsistent (expected 0)")
    print()


# =============================================================================
# Demo 5: x86 TSO vs Weak Ordering Comparison
# =============================================================================

def demo_tso_vs_weak():
    """
    Compares x86 TSO (Total Store Ordering) with weak memory models
    (ARM, RISC-V) by running several litmus tests and showing which
    outcomes are possible under each model.

    Key insight for interviews: x86 is "easy mode" for lock-free code
    because most barriers are implicit. ARM is "hard mode" -- you must
    add explicit barriers everywhere.

    For HFT: if you're deploying on x86 only, you can get away with
    fewer barriers, but ALWAYS use std::atomic with memory_order for
    correctness AND portability.
    """
    print("=" * 70)
    print("DEMO 5: x86 TSO vs Weak Memory Ordering Comparison")
    print("=" * 70)

    class MemoryModel:
        """
        Simulates different memory models by allowing/disallowing reorderings.
        """
        def __init__(self, name, allow_ll, allow_ls, allow_sl, allow_ss):
            self.name = name
            self.allow_load_load = allow_ll
            self.allow_load_store = allow_ls
            self.allow_store_load = allow_sl
            self.allow_store_store = allow_ss

    # Define memory models
    x86_tso = MemoryModel("x86 (TSO)",
                          allow_ll=False, allow_ls=False,
                          allow_sl=True,  allow_ss=False)

    arm_weak = MemoryModel("ARM (Weak)",
                           allow_ll=True,  allow_ls=True,
                           allow_sl=True,  allow_ss=True)

    sequential = MemoryModel("Sequential Consistency",
                             allow_ll=False, allow_ls=False,
                             allow_sl=False, allow_ss=False)

    print("""
  Memory Model Comparison:

  +------------------+---------+----------+----------+
  | Reordering Type  |  x86    |   ARM    |  SeqCst  |
  +------------------+---------+----------+----------+
  | Load-Load        |   NO    |   YES    |    NO    |
  | Load-Store       |   NO    |   YES    |    NO    |
  | Store-Load       |   YES   |   YES    |    NO    |
  | Store-Store      |   NO    |   YES    |    NO    |
  +------------------+---------+----------+----------+
    """)

    # --- Litmus Test 1: Message Passing (flag + data) ---
    print("  LITMUS TEST 1: Message Passing (data + flag)")
    print("  " + "-" * 50)
    print("    Producer: data=42; flag=1    Consumer: if(flag) use(data)")
    print()

    def message_passing_test(model, trials=50000):
        """
        Can consumer see flag=1 but data=0?
        Requires store-store ordering (producer) + load-load ordering (consumer).
        """
        broken = 0
        for _ in range(trials):
            data, flag = 0, 0

            # Producer: data=42, flag=1
            # Can store-store reorder happen?
            if model.allow_store_store and random.random() < 0.2:
                flag = 1  # Flag set first (reordered!)
                data = 42
            else:
                data = 42
                flag = 1

            # Consumer: read flag, then data
            if flag == 1:
                if model.allow_load_load and random.random() < 0.2:
                    seen_data = 0  # Stale load (reordered!)
                else:
                    seen_data = data
                if seen_data == 0:
                    broken += 1

        return broken

    for model in [sequential, x86_tso, arm_weak]:
        broken = message_passing_test(model)
        pct = broken / 500  # out of 50000
        safe = "SAFE" if broken == 0 else "BROKEN"
        print(f"    {model.name:<30} broken reads: {broken:<6} [{safe}]")
    print()

    # --- Litmus Test 2: Store Buffering (Dekker's) ---
    print("  LITMUS TEST 2: Store Buffering (Dekker's pattern)")
    print("  " + "-" * 50)
    print("    CPU0: x=1; r0=y    CPU1: y=1; r1=x    Can r0=r1=0?")
    print()

    def store_buffer_test(model, trials=50000):
        """
        Can both loads see 0? Requires store-load reordering.
        """
        both_zero = 0
        for _ in range(trials):
            x, y = 0, 0
            # CPU 0: store x=1, load y
            if model.allow_store_load and random.random() < 0.2:
                r0 = y  # Load before store is visible
                x = 1
            else:
                x = 1
                r0 = y

            # CPU 1: store y=1, load x
            if model.allow_store_load and random.random() < 0.2:
                r1 = x  # Load before store is visible
                y = 1
            else:
                y = 1
                r1 = x

            if r0 == 0 and r1 == 0:
                both_zero += 1

        return both_zero

    for model in [sequential, x86_tso, arm_weak]:
        broken = store_buffer_test(model)
        possible = "POSSIBLE" if broken > 0 else "IMPOSSIBLE"
        print(f"    {model.name:<30} (r0=0,r1=0): {broken:<6} [{possible}]")
    print()

    # --- Litmus Test 3: Independent Reads of Independent Writes (IRIW) ---
    print("  LITMUS TEST 3: IRIW (do 2 readers agree on write order?)")
    print("  " + "-" * 50)
    print("    CPU0: x=1  CPU1: y=1  CPU2: r0=x;r1=y  CPU3: r2=y;r3=x")
    print("    Can CPU2 see (x=1,y=0) while CPU3 sees (y=1,x=0)?")
    print()

    def iriw_test(model, trials=50000):
        """
        IRIW: Can two readers disagree on the order of two independent writes?
        On x86 TSO: NO (all CPUs agree on store order).
        On ARM: YES (each CPU may see stores in different orders).
        """
        disagreements = 0
        for _ in range(trials):
            x, y = 0, 0

            # Simulate two writes happening "simultaneously"
            # On weak models, different CPUs may see them in different orders
            if model.allow_load_load and random.random() < 0.15:
                # CPU 2 sees x first, CPU 3 sees y first
                cpu2_sees_x_first = True
                cpu3_sees_y_first = True
                if cpu2_sees_x_first and cpu3_sees_y_first:
                    # CPU2: r0=x=1, r1=y=0  (x happened first)
                    # CPU3: r2=y=1, r3=x=0  (y happened first)
                    # DISAGREEMENT!
                    disagreements += 1
            # On TSO, all CPUs see the same total order

        return disagreements

    for model in [sequential, x86_tso, arm_weak]:
        broken = iriw_test(model)
        possible = "POSSIBLE" if broken > 0 else "IMPOSSIBLE"
        print(f"    {model.name:<30} disagreements: {broken:<6} [{possible}]")

    print(f"""
  Summary of barrier costs:

  +-------------------+------------------+------------------+
  | Operation         | x86 cost         | ARM cost         |
  +-------------------+------------------+------------------+
  | Relaxed load      | MOV (1-4 ns)     | LDR (1-4 ns)     |
  | Relaxed store     | MOV (1-4 ns)     | STR (1-4 ns)     |
  | Acquire load      | MOV (free!)      | LDR + DMB (~5ns) |
  | Release store     | MOV (free!)      | DMB + STR (~5ns) |
  | SeqCst load       | MOV (free!)      | LDR + DMB (~5ns) |
  | SeqCst store      | MOV + MFENCE     | DMB + STR + DMB  |
  |                   |      (~20-30ns)  |      (~10-15ns)  |
  | atomic RMW (CAS)  | LOCK CMPXCHG     | LDXR/STXR loop   |
  |                   |      (~10-20ns)  |      (~10-20ns)  |
  +-------------------+------------------+------------------+

  KEY: On x86, acquire/release are FREE (zero extra instructions).
  This is why HFT on x86 can use lock-free patterns with minimal overhead.
  But ALWAYS use std::atomic -- it's the compiler barrier that matters too.
    """)


# =============================================================================
# Key Takeaways
# =============================================================================

def print_takeaways():
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. Both compilers and CPUs reorder memory operations. Store buffers add
     another layer: writes are not immediately visible to other CPUs.

  2. COMPILER BARRIERS prevent the compiler from reordering across them.
     HARDWARE BARRIERS (fences) prevent the CPU from reordering.
     You usually need BOTH (std::atomic provides both).

  3. ACQUIRE semantics: "nothing after me moves before me."
     RELEASE semantics: "nothing before me moves after me."
     Together they create a happens-before edge between threads.

  4. x86 TSO is a strong model: the ONLY reordering is store-load.
     Acquire and release compile to zero extra instructions on x86.
     Only SeqCst (mfence) has a cost (~20-30 ns).

  5. ARM/RISC-V are WEAK models: all four reorderings are possible.
     Explicit barrier instructions are needed everywhere.
     Code that works on x86 may break silently on ARM.

  6. Locks provide IMPLICIT barriers (acquire on lock, release on unlock).
     Explicit barriers are only needed for LOCK-FREE code.

  7. For HFT: use C++ std::atomic with explicit memory_order_acquire/
     memory_order_release. This is correct on all architectures, and on
     x86 it compiles to the same code as raw loads/stores (free!).

  8. The #1 bug pattern: setting data then a flag without barriers.
     Always use release-store for the flag and acquire-load on the reader.
    """)


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print()
    print("###################################################################")
    print("#  Day 40: Memory Barriers in Practice                            #")
    print("#  Acquire/Release, Store Buffers, TSO vs Weak Ordering           #")
    print("###################################################################")
    print()

    demo_broken_without_barriers()
    demo_fixed_with_barriers()
    demo_store_buffer()
    demo_barrier_placement()
    demo_tso_vs_weak()
    print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux "Documentation/memory-barriers.txt" -- the definitive guide to
#   smp_mb/rmb/wmb, acquire/release, and control dependencies.
#   https://www.kernel.org/doc/Documentation/memory-barriers.txt
# - Jeff Preshing, "Acquire and Release Semantics" -- what acquire/release
#   ordering means, with store-buffer and reordering diagrams.
#   https://preshing.com/20120913/acquire-and-release-semantics/
# - cppreference: std::memory_order -- the C/C++11 memory model that maps
#   onto these hardware barriers.
#   https://en.cppreference.com/w/cpp/atomic/memory_order
# - Paul McKenney, "Is Parallel Programming Hard...?" (perfbook) -- memory
#   ordering and barriers in depth.
#   https://www.kernel.org/pub/linux/kernel/people/paulmck/perfbook/perfbook.html
# =============================================================================
