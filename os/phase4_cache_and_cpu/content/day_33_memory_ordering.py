#!/usr/bin/env python3
"""
Day 33 -- Memory Ordering and Barriers
========================================

THEORY
------
Modern CPUs do NOT execute memory operations in the order you wrote them.
They use store buffers, load buffers, and out-of-order pipelines to extract
maximum instruction-level parallelism.  For single-threaded code this is
invisible -- the CPU maintains the *illusion* of sequential execution.  But
the moment two cores share data without proper synchronization, the hardware
reorderings become observable and your "obviously correct" lock-free code
breaks in subtle, intermittent, impossible-to-debug ways.

Writing correct lock-free data structures for HFT (order books, SPSC ring
buffers, sequence locks) demands that you understand EXACTLY which
reorderings the hardware permits and how to prevent them.


STORE BUFFERS AND LOAD BUFFERS
------------------------------
                     Core 0                          Core 1
                 +------------+                  +------------+
                 |    CPU     |                  |    CPU     |
                 +-----+------+                  +-----+------+
                       |                               |
                 +-----v------+                  +-----v------+
                 |   Store    |                  |   Store    |
                 |   Buffer   |  <-- NOT YET     |   Buffer   |
                 +-----+------+     VISIBLE      +-----+------+
                       |          TO OTHER             |
                 +-----v------+    CORES         +-----v------+
                 |  L1 Cache  | <--- coherent -->|  L1 Cache  |
                 +-----+------+   (MESI/MOESI)   +-----+------+
                       |                               |
                 +-----v------+                  +-----v------+
                 |  L2 Cache  |                  |  L2 Cache  |
                 +------------+                  +------------+
                       |                               |
                       +----------- L3 / RAM ----------+

A store buffer sits between the CPU pipeline and L1 cache.  When the CPU
executes a store, the value goes into the store buffer and the CPU
continues *immediately* -- it does NOT wait for the cache-coherence
protocol to grant ownership of that cache line.  This is critical for
performance: a cache miss on a store could stall for 100+ ns otherwise.

The store buffer drains to L1 asynchronously.  Until it drains, the store
is INVISIBLE to other cores but IS visible to the local core (store
forwarding: a subsequent load from the same address will snoop the store
buffer and get the latest value).

A load buffer holds outstanding loads waiting for data from the cache
hierarchy.  On out-of-order CPUs, later loads can complete before earlier
loads if the earlier load missed in cache.


MEMORY MODELS
-------------
                       Weak                             Strong
    ARM / POWER  <------------------------>  x86-64 (TSO)
    |                                                    |
    | All four reorderings allowed:          Only ONE reordering allowed: |
    |   - Store-Store  (yes)                   - Store-Load  (yes)       |
    |   - Store-Load   (yes)                   - Store-Store (no)        |
    |   - Load-Load    (yes)                   - Load-Load   (no)        |
    |   - Load-Store   (yes)                   - Load-Store  (no)        |

x86-64 TSO (Total Store Order):
    - Stores are seen by other cores in program order (no store-store
      reordering).  This is why "TSO" -- stores are *totally ordered*.
    - Loads are not reordered with respect to other loads.
    - Loads are not reordered with prior stores to *different* addresses.
    - BUT: a load CAN be reordered before a prior store to a DIFFERENT
      address.  This is the ONE reordering x86 allows, and it is the
      reason you need MFENCE (or LOCK prefix) for things like Dekker's
      algorithm or seqlocks.

ARM / POWER (Weak Ordering):
    - The hardware gives you almost NO ordering guarantees between
      independent memory operations.
    - You must use explicit barrier instructions (DMB, DSB, ISB on ARM)
      or acquire/release instructions (LDAR/STLR on ARMv8).
    - This is why lock-free code written on x86 "just works" there but
      explodes on ARM.


BARRIER TYPES
-------------
    +-------------------+------------------+---------------------------+
    | Barrier           | x86 Instruction  | Effect                    |
    +-------------------+------------------+---------------------------+
    | Full fence        | MFENCE / LOCK    | No loads or stores cross  |
    |                   |                  | the barrier in either     |
    |                   |                  | direction                 |
    +-------------------+------------------+---------------------------+
    | Store fence       | SFENCE           | All prior stores complete |
    |                   |                  | before later stores       |
    |                   |                  | (redundant on x86 TSO    |
    |                   |                  | except for NT stores)     |
    +-------------------+------------------+---------------------------+
    | Load fence        | LFENCE           | All prior loads complete  |
    |                   |                  | before later loads        |
    |                   |                  | (mostly for speculation)  |
    +-------------------+------------------+---------------------------+
    | Compiler barrier  | asm volatile(""  | Prevents the COMPILER     |
    |                   |  ::: "memory")   | from reordering across    |
    |                   |                  | the barrier. No hardware  |
    |                   |                  | fence emitted.            |
    +-------------------+------------------+---------------------------+


ACQUIRE / RELEASE SEMANTICS
----------------------------
    Acquire (e.g., load-acquire):
        All memory operations AFTER the acquire are guaranteed to happen
        AFTER it.  Nothing floats UP past an acquire.

            load-acquire X       <-- barrier is HERE
            ... reads/writes ... <-- these stay BELOW

    Release (e.g., store-release):
        All memory operations BEFORE the release are guaranteed to happen
        BEFORE it.  Nothing floats DOWN past a release.

            ... reads/writes ... <-- these stay ABOVE
            store-release X      <-- barrier is HERE

    An acquire-release pair between two threads creates a
    "happens-before" edge -- the releasing thread's prior writes are
    guaranteed visible to the acquiring thread's subsequent reads.

        Thread A:                    Thread B:
        data = 42                    while (flag.load(acquire) == 0)
        flag.store(1, release)           ;  // spin
                                     assert(data == 42)  // GUARANTEED


HFT RELEVANCE
-------------
    - SPSC ring buffers use a release-store on the write index and an
      acquire-load on the read index.  No full fence needed.
    - Sequence locks (seqlocks) require a full fence after incrementing
      the sequence counter to prevent the "payload" stores from becoming
      visible before the counter increment.
    - On x86, the LOCK-prefixed XCHG used for spinlocks already acts as
      a full fence, so you get ordering "for free" with atomic RMW.
    - On ARM, you must use explicit acquire/release or DMB barriers.
      Code that "worked on x86" will corrupt your order book on ARM.


=============================================================================
INTERVIEW Q&A (HFT Focus)
=============================================================================

Q: What is a store buffer and why does it exist?
A: A store buffer is a small FIFO queue between the CPU execution pipeline
   and L1 cache.  When the CPU executes a store, the value is written into
   the store buffer and the CPU continues immediately without waiting for
   the cache-coherence protocol (MESI) to grant exclusive ownership of the
   target cache line.  This hides the latency of cache misses on stores
   (which can be 100+ ns for an L3 miss) and allows the pipeline to keep
   executing.  The store buffer drains asynchronously to L1.
   The key consequence: stores in the buffer are invisible to other cores
   until they drain, which is the root cause of store-load reordering.
   The local core CAN see its own buffered stores via store-to-load
   forwarding.

Q: Explain the difference between x86 TSO and ARM weak memory model.
A: x86-64 implements Total Store Order (TSO).  Stores become visible to
   other cores in program order (no store-store reordering).  Loads are
   not reordered with other loads, and loads are not reordered before
   prior stores to different addresses -- EXCEPT for the ONE case: a load
   CAN be satisfied before a prior store to a DIFFERENT address drains
   from the store buffer (store-load reordering).
   ARM (and POWER) implement a weak memory model where ALL four
   reorderings (store-store, store-load, load-load, load-store) are
   permitted by the hardware.  You must insert explicit barriers (DMB on
   ARM) or use acquire/release instructions (LDAR/STLR) to enforce
   ordering.  This means lock-free code that works on x86 may silently
   break on ARM due to missing barriers that x86's TSO gave you for free.

Q: What memory reorderings can happen on x86? What CANNOT happen?
A: CAN happen: Store-Load reordering.  A younger load can observe a value
   from cache/memory before an older store (to a different address) has
   drained from the store buffer.
   CANNOT happen: Store-Store (stores retire in order), Load-Load (loads
   complete in order), Load-Store (a load cannot be reordered after a
   later store).
   Also: stores to the SAME address are always seen in program order.
   Note: x86 CAN reorder non-temporal (NT) stores with respect to other
   stores, which is why SFENCE exists.

Q: What is the difference between a compiler barrier and a hardware
   memory barrier?
A: A compiler barrier (e.g., asm volatile("" ::: "memory") in GCC, or
   std::atomic_signal_fence in C++) prevents the COMPILER from reordering
   memory accesses across the barrier during optimization.  It does NOT
   emit any CPU fence instruction -- it has zero runtime cost.
   A hardware memory barrier (e.g., MFENCE on x86, DMB on ARM) is an
   actual CPU instruction that prevents the HARDWARE from reordering
   memory operations across the barrier.  It has a runtime cost (tens of
   nanoseconds for MFENCE).
   You need BOTH: the compiler barrier to prevent the compiler from
   reordering, and the hardware barrier to prevent the CPU from
   reordering.  Hardware barriers typically imply a compiler barrier, but
   compiler barriers do NOT imply a hardware barrier.

Q: What are acquire and release semantics?
A: Acquire semantics on a load mean that no subsequent memory operation
   (load or store) can be reordered before the acquire-load.  It is a
   one-way "downward" barrier.
   Release semantics on a store mean that no prior memory operation (load
   or store) can be reordered after the release-store.  It is a one-way
   "upward" barrier.
   Together, acquire-release creates a "happens-before" relationship:
   everything the releasing thread wrote before the release-store is
   guaranteed visible to the acquiring thread after the acquire-load
   returns the released value.
   This is cheaper than a full fence because it allows reorderings in
   the non-restricted direction.  HFT SPSC queues use exactly this
   pattern: the producer does a release-store on the write pointer, and
   the consumer does an acquire-load on the write pointer.

=============================================================================
"""

import time
import random
import threading
from collections import OrderedDict
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Optional


# =============================================================================
# DEMO 1: Store Buffer Visualization -- Why Reordering Happens
# =============================================================================

def demo_store_buffer_simulation():
    """
    Simulates a store buffer to show how store-load reordering arises.

    We model two cores, each with a store buffer that drains asynchronously.
    The classic litmus test:

        Initially: x = 0, y = 0

        Core 0:          Core 1:
        STORE x = 1      STORE y = 1
        r0 = LOAD y      r1 = LOAD x

    Under sequential consistency, at least one of r0/r1 must be 1.
    But with store buffers, both can be 0 (the stores are buffered and
    haven't drained when the loads execute).
    """
    print("=" * 72)
    print("DEMO 1: Store Buffer Simulation -- Store-Load Reordering")
    print("=" * 72)

    @dataclass
    class StoreBufferEntry:
        address: str
        value: int

    class CoreSimulator:
        """Simulates a CPU core with a store buffer."""

        def __init__(self, core_id: int, shared_memory: dict):
            self.core_id = core_id
            self.store_buffer: List[StoreBufferEntry] = []
            self.shared_memory = shared_memory  # reference to global memory
            self.local_registers: dict = {}

        def store(self, address: str, value: int):
            """Store goes into the store buffer, NOT directly to memory."""
            self.store_buffer.append(StoreBufferEntry(address, value))

        def load(self, address: str) -> int:
            """
            Load checks the store buffer first (store forwarding),
            then reads from shared memory.
            """
            # Store forwarding: check local store buffer (newest first)
            for entry in reversed(self.store_buffer):
                if entry.address == address:
                    return entry.value
            # Not in store buffer -> read from shared memory (cache)
            return self.shared_memory.get(address, 0)

        def drain_one(self):
            """Drain the oldest store buffer entry to shared memory."""
            if self.store_buffer:
                entry = self.store_buffer.pop(0)
                self.shared_memory[entry.address] = entry.value
                return entry
            return None

        def drain_all(self):
            """Drain entire store buffer (simulates MFENCE)."""
            while self.store_buffer:
                self.drain_one()

    # --- Run the litmus test many times with random drain timing ---
    both_zero_count = 0
    total_runs = 10000

    for _ in range(total_runs):
        shared_mem = {"x": 0, "y": 0}
        core0 = CoreSimulator(0, shared_mem)
        core1 = CoreSimulator(1, shared_mem)

        # Both cores execute their stores
        core0.store("x", 1)   # Core 0: STORE x = 1
        core1.store("y", 1)   # Core 1: STORE y = 1

        # Randomly drain 0 or 1 entries from each store buffer before loads
        # This simulates the non-deterministic timing of store buffer drains
        for _ in range(random.randint(0, 1)):
            core0.drain_one()
        for _ in range(random.randint(0, 1)):
            core1.drain_one()

        # Both cores execute their loads
        r0 = core0.load("y")  # Core 0: LOAD y
        r1 = core1.load("x")  # Core 1: LOAD x

        if r0 == 0 and r1 == 0:
            both_zero_count += 1

    print(f"\n  Litmus test: Initially x=0, y=0")
    print(f"  Core 0: STORE x=1, then LOAD y -> r0")
    print(f"  Core 1: STORE y=1, then LOAD x -> r1")
    print(f"\n  Results over {total_runs} runs:")
    print(f"    r0=0 AND r1=0 (store-load reordering): "
          f"{both_zero_count} times ({100*both_zero_count/total_runs:.1f}%)")
    print(f"    At least one sees the other's store:   "
          f"{total_runs - both_zero_count} times")
    print(f"\n  Under sequential consistency, r0=0 AND r1=0 is IMPOSSIBLE.")
    print(f"  With store buffers, it happens {100*both_zero_count/total_runs:.1f}% of the time!")

    # --- Now show the fix: drain store buffer (MFENCE) before load ---
    print(f"\n  --- With MFENCE (drain store buffer) before each load ---")
    both_zero_fenced = 0
    for _ in range(total_runs):
        shared_mem = {"x": 0, "y": 0}
        core0 = CoreSimulator(0, shared_mem)
        core1 = CoreSimulator(1, shared_mem)

        core0.store("x", 1)
        core1.store("y", 1)

        # MFENCE: drain store buffers completely before loading
        core0.drain_all()
        core1.drain_all()

        r0 = core0.load("y")
        r1 = core1.load("x")

        if r0 == 0 and r1 == 0:
            both_zero_fenced += 1

    print(f"    r0=0 AND r1=0: {both_zero_fenced} times (should be 0)")
    print()


# =============================================================================
# DEMO 2: Memory Model Comparison -- x86 TSO vs ARM Weak Ordering
# =============================================================================

def demo_memory_model_comparison():
    """
    Simulates the difference between x86 TSO and ARM weak ordering by
    running several litmus tests and showing which outcomes each model
    allows.
    """
    print("=" * 72)
    print("DEMO 2: Memory Model Comparison -- x86 TSO vs ARM Weak Ordering")
    print("=" * 72)

    class MemoryModel(Enum):
        X86_TSO = auto()
        ARM_WEAK = auto()

    class ReorderingSimulator:
        """
        Simulates memory reordering under different memory models.

        Operations are (type, addr, value) tuples.
        We model which reorderings each model permits.
        """

        @staticmethod
        def can_reorder(op1: tuple, op2: tuple, model: MemoryModel) -> bool:
            """
            Returns True if op1 and op2 can be reordered (op2 executed
            before op1) under the given memory model.
            op format: ('store'|'load', address, value)
            """
            type1, addr1, _ = op1
            type2, addr2, _ = op2

            # Same address: NEVER reordered on any model
            if addr1 == addr2:
                return False

            if model == MemoryModel.X86_TSO:
                # x86 TSO only allows store-load reordering
                if type1 == "store" and type2 == "load":
                    return True  # The ONE reordering x86 allows
                return False
            elif model == MemoryModel.ARM_WEAK:
                # ARM allows all reorderings between independent addresses
                return True

            return False

    sim = ReorderingSimulator()

    litmus_tests = [
        {
            "name": "Store-Load (SB litmus test)",
            "op1": ("store", "x", 1),
            "op2": ("load", "y", None),
            "desc": "Can a load be reordered before a prior store?",
        },
        {
            "name": "Store-Store (write ordering)",
            "op1": ("store", "x", 1),
            "op2": ("store", "y", 2),
            "desc": "Can two stores to different addresses be reordered?",
        },
        {
            "name": "Load-Load (read ordering)",
            "op1": ("load", "x", None),
            "op2": ("load", "y", None),
            "desc": "Can two loads from different addresses be reordered?",
        },
        {
            "name": "Load-Store",
            "op1": ("load", "x", None),
            "op2": ("store", "y", 1),
            "desc": "Can a store be reordered before a prior load?",
        },
    ]

    header = f"  {'Litmus Test':<35} {'x86-TSO':<12} {'ARM/POWER':<12}"
    print(f"\n{header}")
    print(f"  {'-'*35} {'-'*12} {'-'*12}")

    for test in litmus_tests:
        x86_result = sim.can_reorder(test["op1"], test["op2"],
                                     MemoryModel.X86_TSO)
        arm_result = sim.can_reorder(test["op1"], test["op2"],
                                     MemoryModel.ARM_WEAK)

        x86_str = "ALLOWED" if x86_result else "blocked"
        arm_str = "ALLOWED" if arm_result else "blocked"

        # Color-code: ALLOWED in uppercase stands out
        print(f"  {test['name']:<35} {x86_str:<12} {arm_str:<12}")

    print(f"\n  Key insight for HFT:")
    print(f"    On x86, your SPSC queue works without barriers for")
    print(f"    store-store and load-load ordering.  On ARM, you need")
    print(f"    explicit DMB barriers (or LDAR/STLR) for ALL of these.")
    print(f"\n  The ONLY reordering x86 allows is Store-Load.")
    print(f"  This is why Dekker's/Peterson's algorithm breaks on x86")
    print(f"  but MOST lock-free structures \"accidentally\" work.\n")

    # --- Show specific HFT scenario: SPSC ring buffer ---
    print(f"  --- SPSC Ring Buffer Ordering Requirements ---")
    print(f"  Producer: write data[idx], then write_idx = idx+1")
    print(f"  Consumer: read write_idx, then read data[idx]")
    print()
    print(f"  {'Required Ordering':<35} {'x86-TSO':<15} {'ARM':<15}")
    print(f"  {'-'*35} {'-'*15} {'-'*15}")

    scenarios = [
        ("Producer: store-store", ("store", "data", 42),
         ("store", "write_idx", 1),
         "data before idx"),
        ("Consumer: load-load", ("load", "write_idx", None),
         ("load", "data", None),
         "idx before data"),
    ]

    for name, op1, op2, why in scenarios:
        x86_reorder = sim.can_reorder(op1, op2, MemoryModel.X86_TSO)
        arm_reorder = sim.can_reorder(op1, op2, MemoryModel.ARM_WEAK)

        x86_str = "NEED BARRIER" if x86_reorder else "safe (TSO)"
        arm_str = "NEED BARRIER" if arm_reorder else "safe"

        print(f"  {name:<35} {x86_str:<15} {arm_str:<15}")

    print(f"\n  On x86, SPSC queues need no fences for store-store or")
    print(f"  load-load.  On ARM, both producer and consumer need barriers.")
    print()


# =============================================================================
# DEMO 3: Compiler Reordering Demonstration
# =============================================================================

def demo_compiler_reordering():
    """
    Demonstrates how a compiler might reorder operations and why compiler
    barriers matter, even on x86 where the hardware provides TSO.

    Python's interpreter does not reorder bytecodes, but C/C++ compilers
    aggressively do.  We simulate what a C compiler might produce.
    """
    print("=" * 72)
    print("DEMO 3: Compiler Reordering Simulation")
    print("=" * 72)

    class CompilerSimulator:
        """
        Simulates a C compiler's optimizer that can reorder independent
        memory operations for better instruction scheduling.
        """

        @dataclass
        class MemOp:
            kind: str          # 'load' or 'store'
            var: str           # variable name
            value: object      # value for store, register name for load
            depends_on: list = field(default_factory=list)

        def __init__(self):
            self.operations: List['CompilerSimulator.MemOp'] = []
            self.barriers: set = set()  # indices of barrier positions

        def add_op(self, kind: str, var: str, value: object,
                   depends_on: list = None):
            op = self.MemOp(kind, var, value, depends_on or [])
            self.operations.append(op)
            return len(self.operations) - 1

        def add_compiler_barrier(self):
            self.barriers.add(len(self.operations))

        def optimize(self) -> List['CompilerSimulator.MemOp']:
            """
            Reorder operations to minimize pipeline stalls.
            Group stores together, group loads together, respecting
            dependencies and barriers.
            """
            if not self.operations:
                return []

            # Split into segments divided by barriers
            segments = []
            current_segment = []
            for i, op in enumerate(self.operations):
                if i in self.barriers:
                    segments.append(current_segment)
                    current_segment = []
                current_segment.append((i, op))
            segments.append(current_segment)

            reordered = []
            for segment in segments:
                # Within each segment, try to group loads before stores
                # (a common compiler optimization to hide store latency)
                loads = [(i, op) for i, op in segment if op.kind == 'load']
                stores = [(i, op) for i, op in segment if op.kind == 'store']
                # Loads first (cheaper to reorder for pipeline)
                reordered.extend([op for _, op in loads])
                reordered.extend([op for _, op in stores])

            return reordered

    def format_ops(ops):
        lines = []
        for op in ops:
            if op.kind == 'store':
                lines.append(f"    STORE {op.var} = {op.value}")
            else:
                lines.append(f"    {op.value} = LOAD {op.var}")
        return "\n".join(lines)

    # --- Example 1: Flag-based signaling (BROKEN without barrier) ---
    print(f"\n  Example 1: Flag-based signaling pattern")
    print(f"  -----------------------------------------")
    print(f"  C code:  data = 42;  flag = 1;  // signal consumer")
    print()

    compiler = CompilerSimulator()
    compiler.add_op("store", "data", 42)
    compiler.add_op("store", "flag", 1)

    print(f"  Original program order:")
    print(format_ops(compiler.operations))

    reordered = compiler.optimize()
    print(f"\n  After compiler 'optimization' (no barrier):")
    print(format_ops(reordered))

    # Check if flag store moved before data store
    flag_idx = next(i for i, op in enumerate(reordered)
                    if op.var == "flag")
    data_idx = next(i for i, op in enumerate(reordered)
                    if op.var == "data")
    if flag_idx < data_idx:
        print(f"\n  BUG: flag=1 is visible before data=42!")
        print(f"  Consumer sees flag=1, reads stale data=0.")
    else:
        print(f"\n  Order preserved (coincidental -- no guarantee).")

    # --- Example 2: With compiler barrier ---
    print(f"\n  Example 2: With compiler barrier")
    print(f"  ----------------------------------")
    print(f"  C code:  data = 42;")
    print(f"           asm volatile(\"\" ::: \"memory\");  // compiler barrier")
    print(f"           flag = 1;")
    print()

    compiler2 = CompilerSimulator()
    compiler2.add_op("store", "data", 42)
    compiler2.add_compiler_barrier()
    compiler2.add_op("store", "flag", 1)

    print(f"  Original program order:")
    print(format_ops(compiler2.operations))

    reordered2 = compiler2.optimize()
    print(f"\n  After compiler 'optimization' (WITH barrier):")
    print(format_ops(reordered2))
    print(f"\n  Barrier prevents reordering: data=42 ALWAYS before flag=1")

    # --- Example 3: Compiler hoisting a load out of a spin loop ---
    print(f"\n  Example 3: Spin-loop load hoisting")
    print(f"  ------------------------------------")
    print(f"  C code WITHOUT volatile:")
    print(f"    while (flag == 0) {{ }}  // spin")
    print(f"    use(data);")
    print()
    print(f"  Compiler can 'optimize' to:")
    print(f"    r1 = flag;           // load ONCE")
    print(f"    while (r1 == 0) {{ }} // infinite loop if flag was 0!")
    print(f"    use(data);")
    print()
    print(f"  Fix: declare flag as volatile (compiler barrier per access)")
    print(f"  or use atomic loads (which imply compiler barriers).")
    print()
    print(f"  KEY POINT: Compiler barriers have ZERO runtime cost.")
    print(f"  They only constrain the optimizer. Hardware barriers")
    print(f"  (MFENCE, DMB) have real cost: ~10-30 ns on modern CPUs.")
    print()


# =============================================================================
# DEMO 4: Dekker's Algorithm Failure Under Weak Ordering
# =============================================================================

def demo_dekker_failure():
    """
    Simulates the classic Dekker/Peterson mutual exclusion algorithm and
    shows how it breaks under store-load reordering (which x86 DOES allow).

    Peterson's algorithm:
        flag[me] = true        // store
        turn = other           // store
        while (flag[other] && turn == other)  // loads
            ;
        // critical section

    The store-load reordering means: the loads of flag[other] can execute
    BEFORE the store to flag[me] drains from the store buffer.  Both
    threads can then see flag[other]=false and enter the critical section.
    """
    print("=" * 72)
    print("DEMO 4: Peterson's Algorithm Failure Under Store-Load Reordering")
    print("=" * 72)

    class PetersonSimulator:
        """
        Simulates Peterson's mutual exclusion with and without
        store-load reordering.
        """

        def __init__(self, allow_store_load_reorder: bool = False):
            self.flag = [False, False]
            self.turn = 0
            self.allow_reorder = allow_store_load_reorder
            self.in_critical = [False, False]
            self.violations = 0
            self.total_entries = 0

        def thread_action(self, tid: int):
            """Execute Peterson's entry protocol for thread tid."""
            other = 1 - tid

            if self.allow_reorder and random.random() < 0.5:
                # SIMULATE store-load reordering:
                # The load of flag[other] executes BEFORE the store to
                # flag[tid] drains from the store buffer.

                # Load flag[other] FIRST (sees stale value: False)
                other_flag = self.flag[other]
                other_turn = self.turn

                # THEN store flag[tid] = True (buffered, not yet visible)
                self.flag[tid] = True
                self.turn = other

                # Decision based on stale loads
                if not other_flag or other_turn != other:
                    return True  # Enter critical section (possibly wrong!)
                return False
            else:
                # Correct sequential execution
                self.flag[tid] = True
                self.turn = other

                # Check entry condition
                if not self.flag[other] or self.turn != other:
                    return True  # Enter critical section
                return False

        def run_simulation(self, iterations: int):
            """Run both threads and check for mutual exclusion violations."""
            for _ in range(iterations):
                # Both threads try to enter simultaneously
                t0_enters = self.thread_action(0)
                t1_enters = self.thread_action(1)

                if t0_enters:
                    self.total_entries += 1
                if t1_enters:
                    self.total_entries += 1

                if t0_enters and t1_enters:
                    self.violations += 1

                # Reset for next round
                self.flag = [False, False]

    # --- Run without reordering (correct) ---
    iterations = 10000

    print(f"\n  Peterson's Algorithm: two threads competing for a lock")
    print(f"  Each thread: flag[me]=1; turn=other; while(flag[other]&&turn==other);")
    print()

    sim_correct = PetersonSimulator(allow_store_load_reorder=False)
    sim_correct.run_simulation(iterations)
    print(f"  Without store-load reordering (sequential consistency):")
    print(f"    Violations: {sim_correct.violations}/{iterations} "
          f"({100*sim_correct.violations/iterations:.2f}%)")

    # --- Run WITH reordering (broken) ---
    sim_broken = PetersonSimulator(allow_store_load_reorder=True)
    sim_broken.run_simulation(iterations)
    print(f"\n  WITH store-load reordering (as on x86 without MFENCE):")
    print(f"    Violations: {sim_broken.violations}/{iterations} "
          f"({100*sim_broken.violations/iterations:.2f}%)")

    print(f"\n  This is why Peterson's algorithm needs MFENCE on x86!")
    print(f"  Corrected version inserts a full fence between the stores")
    print(f"  (flag[me]=1, turn=other) and the loads (flag[other], turn).")
    print()
    print(f"  Timeline of a violation:")
    print(f"  +---------+----------------------------+----------------------------+")
    print(f"  | Step    | Thread 0                   | Thread 1                   |")
    print(f"  +---------+----------------------------+----------------------------+")
    print(f"  | 1       | STORE flag[0]=1 (buffered) | STORE flag[1]=1 (buffered) |")
    print(f"  | 2       | STORE turn=1   (buffered)  | STORE turn=0   (buffered)  |")
    print(f"  | 3       | LOAD flag[1] -> 0 (stale!) | LOAD flag[0] -> 0 (stale!) |")
    print(f"  | 4       | Enter CS!                  | Enter CS!                  |")
    print(f"  +---------+----------------------------+----------------------------+")
    print(f"  Both threads see each other's flag as 0 because their own")
    print(f"  stores haven't drained from the store buffer yet.")

    # --- Show the fix ---
    print(f"\n  FIX: Insert MFENCE after stores, before loads:")
    print(f"    flag[me] = 1;")
    print(f"    turn = other;")
    print(f"    MFENCE;          // <-- drain store buffer")
    print(f"    while (flag[other] && turn == other);")
    print()


# =============================================================================
# DEMO 5: Barrier Placement Simulator -- Correct vs Incorrect
# =============================================================================

def demo_barrier_placement():
    """
    Simulates an HFT message publishing scenario where barrier placement
    determines correctness.

    Scenario: A producer writes a market data update (price, quantity,
    symbol) and then sets a sequence number to signal the consumer.
    Without proper barriers, the consumer may see the new sequence number
    but read stale price/quantity data.
    """
    print("=" * 72)
    print("DEMO 5: Barrier Placement -- HFT Market Data Publisher")
    print("=" * 72)

    class BarrierType(Enum):
        NONE = "none"
        COMPILER_ONLY = "compiler_barrier"
        RELEASE_STORE = "release_store"
        FULL_FENCE = "mfence"

    @dataclass
    class MarketDataSlot:
        sequence: int = 0
        price: float = 0.0
        quantity: int = 0
        symbol: str = ""

    class MarketDataPublisher:
        """
        Simulates a lock-free market data publisher with configurable
        barrier placement.
        """

        def __init__(self, model: str = "x86"):
            self.slot = MarketDataSlot()
            self.store_buffer: List[Tuple[str, object]] = []
            self.model = model  # "x86" or "arm"

        def store(self, field: str, value: object):
            """Store goes into store buffer."""
            self.store_buffer.append((field, value))

        def drain_stores(self, count: int = -1):
            """Drain stores to the actual slot. -1 = drain all."""
            if count < 0:
                count = len(self.store_buffer)
            drained = 0
            while self.store_buffer and drained < count:
                field, value = self.store_buffer.pop(0)
                setattr(self.slot, field, value)
                drained += 1

        def publish(self, seq: int, price: float, qty: int, symbol: str,
                    barrier: BarrierType) -> MarketDataSlot:
            """
            Publish an update.  Returns a snapshot of what a consumer
            might see depending on barrier type and timing.
            """
            # Store the payload
            self.store("price", price)
            self.store("quantity", qty)
            self.store("symbol", symbol)

            if barrier == BarrierType.FULL_FENCE:
                # Full fence: drain ALL stores before sequence write
                self.drain_stores()
            elif barrier == BarrierType.RELEASE_STORE:
                # Release semantics: all prior stores drain before this one
                self.drain_stores()
            elif barrier == BarrierType.COMPILER_ONLY:
                # Compiler barrier: order is correct in code but hardware
                # may still reorder.
                if self.model == "arm":
                    # ARM: hardware CAN reorder stores
                    # Simulate partial drain (some stores may not be visible)
                    self.drain_stores(random.randint(0, 3))
                else:
                    # x86 TSO: stores drain in order, so compiler barrier
                    # is actually sufficient for store-store ordering
                    self.drain_stores()
            elif barrier == BarrierType.NONE:
                # No barrier at all
                if self.model == "arm":
                    self.drain_stores(random.randint(0, 3))
                else:
                    # x86: stores still drain in order (TSO)
                    # but compiler may have reordered the stores themselves
                    # Simulate compiler reordering: sequence might go first
                    if random.random() < 0.4:
                        # Compiler moved sequence store before payload
                        self.store_buffer.clear()
                        self.store("sequence", seq)
                        self.store("price", price)
                        self.store("quantity", qty)
                        self.store("symbol", symbol)
                        self.drain_stores(random.randint(1, 4))
                        return MarketDataSlot(
                            self.slot.sequence, self.slot.price,
                            self.slot.quantity, self.slot.symbol
                        )

            # Store the sequence number (signal to consumer)
            self.store("sequence", seq)
            self.drain_stores()

            return MarketDataSlot(
                self.slot.sequence, self.slot.price,
                self.slot.quantity, self.slot.symbol
            )

    # --- Run tests ---
    print(f"\n  Scenario: Producer publishes market data update")
    print(f"    1. Write price, quantity, symbol  (payload)")
    print(f"    2. Write sequence number          (signal)")
    print(f"  Consumer spins on sequence number, then reads payload.")
    print()

    test_cases = [
        ("No barriers at all",   BarrierType.NONE),
        ("Compiler barrier only", BarrierType.COMPILER_ONLY),
        ("Release-store on seq",  BarrierType.RELEASE_STORE),
        ("Full fence (MFENCE)",   BarrierType.FULL_FENCE),
    ]

    for model_name, model_code in [("x86-TSO", "x86"), ("ARM (weak)", "arm")]:
        print(f"  === {model_name} ===")
        print(f"  {'Barrier':<25} {'Corrupted Reads':<20} {'Verdict':<12}")
        print(f"  {'-'*25} {'-'*20} {'-'*12}")

        for barrier_name, barrier_type in test_cases:
            corrupted = 0
            total = 5000

            for i in range(total):
                pub = MarketDataPublisher(model=model_code)
                # Set up initial "old" data
                pub.slot = MarketDataSlot(
                    sequence=0, price=100.0, quantity=10, symbol="OLD"
                )

                # Publish new data
                snapshot = pub.publish(
                    seq=1, price=142.50, qty=500, symbol="AAPL",
                    barrier=barrier_type
                )

                # Consumer sees new sequence but stale payload?
                if snapshot.sequence == 1:
                    if (snapshot.price != 142.50 or
                            snapshot.quantity != 500 or
                            snapshot.symbol != "AAPL"):
                        corrupted += 1

            pct = 100 * corrupted / total
            if corrupted == 0:
                verdict = "SAFE"
            else:
                verdict = "BROKEN"
            print(f"  {barrier_name:<25} {corrupted:>5}/{total} "
                  f"({pct:>5.1f}%)   {verdict}")

        print()

    print(f"  KEY TAKEAWAYS:")
    print(f"    - On x86: compiler barrier is sufficient for store-store")
    print(f"      ordering (TSO handles hardware ordering).  But you")
    print(f"      should still use release-store for portability.")
    print(f"    - On ARM: you MUST use release-store (or full fence) to")
    print(f"      ensure the payload is visible before the sequence number.")
    print(f"    - In HFT C++: use seq.store(n, std::memory_order_release)")
    print(f"      for the publisher and seq.load(std::memory_order_acquire)")
    print(f"      for the consumer.  This is the minimum correct barrier.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("=" * 72)
    print("KEY TAKEAWAYS -- Memory Ordering and Barriers")
    print("=" * 72)
    takeaways = [
        "Store buffers hide store latency but make stores temporarily\n"
        "    invisible to other cores.  This is the root cause of\n"
        "    store-load reordering and the reason memory barriers exist.",

        "x86-64 TSO is strong: the ONLY reordering is store-load.\n"
        "    Stores are always seen in program order by other cores.\n"
        "    This makes many lock-free patterns work 'accidentally' on x86.",

        "ARM/POWER weak ordering allows ALL four reorderings.\n"
        "    Code that works on x86 can silently corrupt data on ARM.\n"
        "    Always code to the weakest model you need to support.",

        "Compiler barriers (zero cost) prevent the compiler from\n"
        "    reordering.  Hardware barriers (10-30 ns) prevent the CPU\n"
        "    from reordering.  You usually need both (hardware barriers\n"
        "    imply compiler barriers, but not vice versa).",

        "Acquire-release is the sweet spot for HFT lock-free code:\n"
        "    cheaper than full fences, portable across architectures,\n"
        "    and sufficient for producer-consumer patterns (SPSC queues,\n"
        "    seqlocks, publish/subscribe).  Use std::memory_order_release\n"
        "    for stores and std::memory_order_acquire for loads.",

        "Classic mutual exclusion algorithms (Peterson's, Dekker's)\n"
        "    break on EVERY modern CPU (even x86) without barriers.\n"
        "    The store-load reordering lets both threads enter the\n"
        "    critical section.  Fix: MFENCE between stores and loads.",

        "For HFT interviews: know that x86 LOCK-prefixed instructions\n"
        "    (XCHG, CMPXCHG, LOCK ADD) act as full fences.  Spinlocks\n"
        "    using XCHG get ordering for free.  But pure load/store\n"
        "    based protocols (seqlocks, flags) need explicit barriers.",
    ]

    for i, point in enumerate(takeaways, 1):
        print(f"\n  {i}. {point}")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("Day 33: Memory Ordering and Barriers")
    print("HFT Systems -- OS Internals Deep Dive")
    print()

    demos = [
        ("Store Buffer Simulation", demo_store_buffer_simulation),
        ("Memory Model Comparison", demo_memory_model_comparison),
        ("Compiler Reordering", demo_compiler_reordering),
        ("Peterson's Algorithm Failure", demo_dekker_failure),
        ("Barrier Placement (HFT Publisher)", demo_barrier_placement),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except Exception as e:
            print(f"  [ERROR in Demo {i} ({name})]: {e}")
            import traceback
            traceback.print_exc()

    print_takeaways()

    print("=" * 72)
    print("End of Day 33 -- Memory Ordering and Barriers")
    print("=" * 72)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Paul McKenney, "Is Parallel Programming Hard, And, If So, What Can
#   You Do About It?" (perfbook) -- hardware memory ordering, store
#   buffers.
#   https://www.kernel.org/pub/linux/kernel/people/paulmck/perfbook/perfbook.html
# - Intel 64 and IA-32 SDM, Vol. 3A section 8 -- x86-TSO memory ordering,
#   mfence/lfence/sfence.
#   https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html
# - Linux Documentation/memory-barriers.txt (McKenney & Howells) -- the
#   definitive treatment of barriers and ordering.
#   https://www.kernel.org/doc/Documentation/memory-barriers.txt
# =============================================================================
