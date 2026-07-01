"""
Exercise -- Day 30: Cache Coherence
=====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_30.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In the MESI protocol, what does the "Exclusive" state indicate about
    a cache line?
    A) The line is shared across multiple caches and is clean
    B) The line is present only in this cache and matches main memory
    C) The line has been modified and differs from main memory
    D) The line is marked for eviction on the next bus transaction

Q2: A cache line is in the "Modified" state in Core 0's cache. Core 1
    issues a BusRd (read request) for the same address. What happens
    under MESI?
    A) Core 0 ignores the request; Core 1 reads from main memory
    B) Core 0 transitions to Invalid and Core 1 gets the line in Exclusive
    C) Core 0 writes back the line to memory and both cores transition
       to Shared
    D) Core 0 keeps Modified and Core 1 gets a stale copy

Q3: Which coherence mechanism is more scalable for systems with many
    cores (64+)?
    A) Snooping-based coherence, because every core sees every bus
       transaction
    B) Directory-based coherence, because it avoids broadcast by
       tracking sharers per cache line
    C) Snooping-based coherence, because the shared bus provides total
       ordering for free
    D) Neither; cache coherence is unnecessary beyond 16 cores

Q4: "Cache line bouncing" in an HFT context most commonly occurs when:
    A) Multiple cores repeatedly write to addresses in the same cache
       line, forcing invalidations on every write
    B) A single core evicts and reloads the same cache line due to
       capacity misses
    C) The L3 cache is too small to hold the working set
    D) NUMA memory allocation places data on the wrong node

Q5: An "invalidation storm" can happen in a lock implementation when:
    A) A single thread holds the lock for too long
    B) Many threads spin-wait on a shared lock variable, and each
       release forces an invalidation to all sharers
    C) The lock variable spans two cache lines due to misalignment
    D) The CPU reorders stores around the lock acquire

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Exclusive means this cache holds the only copy of the line, and
        it is clean (matches main memory). This allows a silent upgrade
        to Modified on a subsequent write without a bus transaction.

Q2 = C  When another core reads a Modified line, the owning core must
        supply the data (often via cache-to-cache transfer) and write
        back to memory. Both caches then hold the line in Shared state.
        Some implementations use "Intervention" to supply data directly.

Q3 = B  Snooping requires every cache controller to observe every bus
        transaction, which saturates the interconnect at high core
        counts. Directory-based protocols maintain a per-line directory
        of sharers and send point-to-point messages, scaling far better.

Q4 = A  Cache line bouncing (also called "ping-ponging") occurs when
        multiple cores write to the same cache line. Each write
        invalidates all other copies, causing continuous coherence
        traffic. This is devastating for HFT latency -- a common case
        is multiple threads updating adjacent fields in a shared struct
        (false sharing).

Q5 = B  When N threads spin on a test-and-set lock, the cache line
        holding the lock is in Shared state across N caches. On unlock
        (a write), all N-1 copies are invalidated. All N-1 cores then
        race to re-read and attempt acquisition, causing a burst of
        coherence traffic proportional to N. This is why ticket locks
        and MCS locks exist.
"""

import os
import sys
import time
import struct
import threading
import multiprocessing
from enum import Enum, auto
from typing import Dict, List, Tuple, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: MESI State Machine for 2 Cores
# =============================================================================
def exercise_1():
    """
    TODO: Implement a complete MESI state machine simulator for 2 cores.

    The MESI protocol has four states:
        - Modified:  line is dirty, only copy
        - Exclusive: line is clean, only copy
        - Shared:    line is clean, may have copies elsewhere
        - Invalid:   line is not present / not valid

    Implement the MESICache class below, then trace this sequence:

        1. Core 0 reads address 0x100        (compulsory miss)
        2. Core 1 reads address 0x100        (Core 0 has it)
        3. Core 0 writes to address 0x100    (must invalidate Core 1)
        4. Core 1 reads address 0x100        (Core 0 has Modified copy)
        5. Core 1 writes to address 0x100    (must invalidate Core 0)
        6. Core 0 reads address 0x100        (Core 1 has Modified copy)

    Return a list of tuples: (step, core0_state, core1_state)
    after each operation.
    """
    pass


# =============================================================================
# EXERCISE 2: 4-Core MESI Simulator with Bus Transaction Counting
# =============================================================================
def exercise_2():
    """
    TODO: Extend the MESI simulator to support 4 cores and count bus
    transactions.

    Bus transactions to track:
        - BusRd:      read request on the bus (read miss)
        - BusRdX:     read-exclusive request (write miss or upgrade)
        - BusWB:      write-back of dirty data to memory
        - Flush:      cache-to-cache data supply

    Run this sequence and report total transactions of each type:

        1. Core 0 reads  0xA00
        2. Core 1 reads  0xA00
        3. Core 2 reads  0xA00
        4. Core 3 reads  0xA00
        5. Core 0 writes 0xA00
        6. Core 1 reads  0xA00
        7. Core 2 writes 0xA00
        8. Core 3 reads  0xA00

    Return a dict: {"BusRd": n, "BusRdX": n, "BusWB": n, "Flush": n}
    """
    pass


# =============================================================================
# EXERCISE 3: Read-Sharing vs Write-Sharing Benchmark
# =============================================================================
def exercise_3():
    """
    TODO: Create a benchmark that demonstrates the performance difference
    between read-sharing and write-sharing using multiprocessing.

    Scenario A -- Read Sharing:
        Create a shared array (multiprocessing.Array). Have N worker
        processes each read all elements repeatedly for a fixed number
        of iterations. Measure total time.

    Scenario B -- Write Sharing (False Sharing):
        Same shared array. Each worker writes to its own dedicated
        index repeatedly. Even though they write to different indices,
        if those indices fall on the same cache line, coherence traffic
        is generated. Measure total time.

    Scenario C -- Write Sharing (Padded / No False Sharing):
        Space out each worker's write index by 64 bytes (one cache line)
        to eliminate false sharing. Measure total time.

    Return a dict:
        {
            "read_sharing_ms": ...,
            "write_sharing_ms": ...,
            "write_padded_ms": ...,
            "false_sharing_penalty": write_sharing_ms / write_padded_ms,
        }

    Use 4 workers and 2_000_000 iterations each.
    """
    pass


# =============================================================================
# EXERCISE 4: Identify Cache Coherence Bottlenecks
# =============================================================================
def exercise_4():
    """
    TODO: Given the following multi-threaded program description, identify
    all cache coherence bottlenecks and classify each one.

    Program description (an HFT order book):
        - 8 threads share a single OrderBook object
        - The OrderBook has these fields laid out in a struct:
            offset 0:   lock (8 bytes, pthread_mutex_t)
            offset 8:   best_bid (8 bytes, double)
            offset 16:  best_ask (8 bytes, double)
            offset 24:  last_trade_price (8 bytes, double)
            offset 32:  sequence_number (8 bytes, uint64)
            offset 40:  num_updates (8 bytes, uint64)
            offset 48:  status_flags (8 bytes, uint64)
            offset 56:  padding (8 bytes)
        - Thread 0: market data handler -- acquires lock, updates
          best_bid, best_ask, last_trade_price, increments sequence_number
        - Threads 1-6: strategy threads -- read best_bid, best_ask,
          sequence_number without locking (lockfree read path)
        - Thread 7: monitoring -- reads num_updates, status_flags
          every 100ms

    For each bottleneck found, return a dict:
        {
            "field": <field name or set of fields>,
            "issue": <"true_sharing" | "false_sharing" | "lock_contention">,
            "affected_threads": <list of thread IDs>,
            "cache_lines": <which 64-byte cache lines are involved>,
            "fix": <suggested optimization>,
        }

    Return a list of all identified bottlenecks.
    """
    pass


# =============================================================================
# EXERCISE 5: Reader-Optimized Data Structure (Market Data)
# =============================================================================
def exercise_5():
    """
    TODO: Design and implement a data structure for distributing market
    data from one writer to many readers, minimizing coherence traffic.

    Requirements:
        - 1 writer thread publishes price updates (bid, ask, volume,
          sequence number)
        - N reader threads consume the latest snapshot
        - Readers must NEVER block the writer
        - Readers should not cause coherence traffic among themselves
        - Use only Python stdlib (threading, ctypes, struct, mmap, etc.)

    Approach: implement a SeqLock (sequence lock) with cache-line
    padding between the sequence counter and the data payload.

    The SeqLock protocol:
        Writer:
            1. Increment sequence to odd (signals write-in-progress)
            2. Write data fields
            3. Increment sequence to even (signals write-complete)

        Reader:
            1. Read sequence -- if odd, spin (writer active)
            2. Read data fields
            3. Re-read sequence -- if changed, retry from step 1
            4. Data is consistent; use it

    Implement the MarketDataPublisher class below, then run a
    correctness test with 1 writer + 4 readers.

    Return a dict:
        {
            "total_publishes": ...,
            "total_reads": ...,       # sum across all readers
            "torn_reads": ...,        # should be 0 if SeqLock is correct
            "reader_throughput": ...,  # reads per second across all readers
        }
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """MESI state machine for 2 cores with operation tracing."""

    class State(Enum):
        MODIFIED = "M"
        EXCLUSIVE = "E"
        SHARED = "S"
        INVALID = "I"

    class MESISimulator:
        def __init__(self, num_cores=2):
            self.num_cores = num_cores
            # cache[core_id][address] = State
            self.cache: List[Dict[int, State]] = [
                {} for _ in range(num_cores)
            ]
            self.trace: List[Tuple[str, List[str]]] = []

        def get_state(self, core: int, addr: int) -> State:
            return self.cache[core].get(addr, State.INVALID)

        def set_state(self, core: int, addr: int, state: State):
            if state == State.INVALID:
                self.cache[core].pop(addr, None)
            else:
                self.cache[core][addr] = state

        def other_cores(self, core: int) -> List[int]:
            return [c for c in range(self.num_cores) if c != core]

        def read(self, core: int, addr: int) -> str:
            my_state = self.get_state(core, addr)
            others = self.other_cores(core)
            other_states = [self.get_state(c, addr) for c in others]

            if my_state in (State.MODIFIED, State.EXCLUSIVE, State.SHARED):
                action = f"Core {core} read 0x{addr:X}: HIT ({my_state.value})"
                return action

            # Cache miss -- check if any other core has the line
            any_modified = any(
                self.get_state(c, addr) == State.MODIFIED for c in others
            )
            any_shared_or_exclusive = any(
                self.get_state(c, addr) in (State.SHARED, State.EXCLUSIVE)
                for c in others
            )

            if any_modified:
                # Other core has Modified -- it supplies data, both go
                # to Shared, write-back occurs
                for c in others:
                    if self.get_state(c, addr) == State.MODIFIED:
                        self.set_state(c, addr, State.SHARED)
                self.set_state(core, addr, State.SHARED)
                action = (
                    f"Core {core} read 0x{addr:X}: MISS -> "
                    f"snoop hit Modified, both to Shared"
                )
            elif any_shared_or_exclusive:
                # Other core has Exclusive or Shared -- line supplied,
                # all go to Shared
                for c in others:
                    if self.get_state(c, addr) in (
                        State.EXCLUSIVE, State.SHARED
                    ):
                        self.set_state(c, addr, State.SHARED)
                self.set_state(core, addr, State.SHARED)
                action = (
                    f"Core {core} read 0x{addr:X}: MISS -> "
                    f"snoop hit, all to Shared"
                )
            else:
                # No other core has it -- go to Exclusive
                self.set_state(core, addr, State.EXCLUSIVE)
                action = (
                    f"Core {core} read 0x{addr:X}: MISS -> "
                    f"no sharers, Exclusive"
                )
            return action

        def write(self, core: int, addr: int) -> str:
            my_state = self.get_state(core, addr)
            others = self.other_cores(core)

            if my_state == State.MODIFIED:
                action = (
                    f"Core {core} write 0x{addr:X}: HIT Modified, "
                    f"stay Modified"
                )
                return action

            if my_state == State.EXCLUSIVE:
                # Silent upgrade -- no bus transaction needed
                self.set_state(core, addr, State.MODIFIED)
                action = (
                    f"Core {core} write 0x{addr:X}: HIT Exclusive -> "
                    f"silent upgrade to Modified"
                )
                return action

            # Shared or Invalid -- must issue BusRdX (invalidate others)
            for c in others:
                st = self.get_state(c, addr)
                if st == State.MODIFIED:
                    # Other core writes back first
                    pass
                if st != State.INVALID:
                    self.set_state(c, addr, State.INVALID)

            self.set_state(core, addr, State.MODIFIED)
            if my_state == State.SHARED:
                action = (
                    f"Core {core} write 0x{addr:X}: Shared -> BusRdX, "
                    f"invalidate others -> Modified"
                )
            else:
                action = (
                    f"Core {core} write 0x{addr:X}: Invalid -> BusRdX, "
                    f"invalidate others -> Modified"
                )
            return action

        def snapshot(self, addr: int) -> List[str]:
            return [
                self.get_state(c, addr).value
                for c in range(self.num_cores)
            ]

    sim = MESISimulator(num_cores=2)
    addr = 0x100

    operations = [
        ("read",  0, addr, "Core 0 reads 0x100"),
        ("read",  1, addr, "Core 1 reads 0x100"),
        ("write", 0, addr, "Core 0 writes 0x100"),
        ("read",  1, addr, "Core 1 reads 0x100"),
        ("write", 1, addr, "Core 1 writes 0x100"),
        ("read",  0, addr, "Core 0 reads 0x100"),
    ]

    results = []
    print("  MESI State Trace (2 cores, address 0x100):")
    print(f"  {'Step':<6} {'Operation':<26} {'Action':<55} {'C0':>3} {'C1':>3}")
    print("  " + "-" * 96)

    for i, (op, core, address, desc) in enumerate(operations, 1):
        if op == "read":
            action = sim.read(core, address)
        else:
            action = sim.write(core, address)

        snap = sim.snapshot(address)
        results.append((i, snap[0], snap[1]))
        # Truncate action for display
        action_short = action.split(": ", 1)[1] if ": " in action else action
        if len(action_short) > 53:
            action_short = action_short[:50] + "..."
        print(f"  {i:<6} {desc:<26} {action_short:<55} {snap[0]:>3} {snap[1]:>3}")

    return results


def solution_2():
    """4-core MESI simulator with bus transaction counting."""

    class State(Enum):
        MODIFIED = "M"
        EXCLUSIVE = "E"
        SHARED = "S"
        INVALID = "I"

    class MESIBusSimulator:
        def __init__(self, num_cores=4):
            self.num_cores = num_cores
            self.cache: List[Dict[int, State]] = [
                {} for _ in range(num_cores)
            ]
            self.bus_transactions = {
                "BusRd": 0, "BusRdX": 0, "BusWB": 0, "Flush": 0,
            }

        def get_state(self, core: int, addr: int) -> State:
            return self.cache[core].get(addr, State.INVALID)

        def set_state(self, core: int, addr: int, state: State):
            if state == State.INVALID:
                self.cache[core].pop(addr, None)
            else:
                self.cache[core][addr] = state

        def other_cores(self, core: int) -> List[int]:
            return [c for c in range(self.num_cores) if c != core]

        def read(self, core: int, addr: int):
            my_state = self.get_state(core, addr)
            if my_state in (State.MODIFIED, State.EXCLUSIVE, State.SHARED):
                return  # Cache hit, no bus activity

            # Miss: issue BusRd
            self.bus_transactions["BusRd"] += 1
            others = self.other_cores(core)

            any_modified = False
            any_valid = False
            for c in others:
                s = self.get_state(c, addr)
                if s == State.MODIFIED:
                    any_modified = True
                if s != State.INVALID:
                    any_valid = True

            if any_modified:
                self.bus_transactions["Flush"] += 1
                self.bus_transactions["BusWB"] += 1
                for c in others:
                    if self.get_state(c, addr) == State.MODIFIED:
                        self.set_state(c, addr, State.SHARED)
                self.set_state(core, addr, State.SHARED)
            elif any_valid:
                self.bus_transactions["Flush"] += 1
                for c in others:
                    if self.get_state(c, addr) == State.EXCLUSIVE:
                        self.set_state(c, addr, State.SHARED)
                self.set_state(core, addr, State.SHARED)
            else:
                self.set_state(core, addr, State.EXCLUSIVE)

        def write(self, core: int, addr: int):
            my_state = self.get_state(core, addr)
            others = self.other_cores(core)

            if my_state == State.MODIFIED:
                return  # Already Modified, no bus activity

            if my_state == State.EXCLUSIVE:
                # Silent upgrade
                self.set_state(core, addr, State.MODIFIED)
                return

            # Shared or Invalid: issue BusRdX
            self.bus_transactions["BusRdX"] += 1

            for c in others:
                s = self.get_state(c, addr)
                if s == State.MODIFIED:
                    self.bus_transactions["BusWB"] += 1
                    self.bus_transactions["Flush"] += 1
                if s != State.INVALID:
                    self.set_state(c, addr, State.INVALID)

            self.set_state(core, addr, State.MODIFIED)

        def snapshot(self, addr: int) -> List[str]:
            return [
                self.get_state(c, addr).value
                for c in range(self.num_cores)
            ]

    sim = MESIBusSimulator(num_cores=4)
    addr = 0xA00

    operations = [
        ("read",  0, "Core 0 reads"),
        ("read",  1, "Core 1 reads"),
        ("read",  2, "Core 2 reads"),
        ("read",  3, "Core 3 reads"),
        ("write", 0, "Core 0 writes"),
        ("read",  1, "Core 1 reads"),
        ("write", 2, "Core 2 writes"),
        ("read",  3, "Core 3 reads"),
    ]

    print("  4-Core MESI Trace (address 0xA00):")
    print(f"  {'Step':<6} {'Operation':<18} {'C0':>3} {'C1':>3} {'C2':>3} {'C3':>3}")
    print("  " + "-" * 42)

    for i, (op, core, desc) in enumerate(operations, 1):
        if op == "read":
            sim.read(core, addr)
        else:
            sim.write(core, addr)
        snap = sim.snapshot(addr)
        print(
            f"  {i:<6} {desc:<18} "
            f"{snap[0]:>3} {snap[1]:>3} {snap[2]:>3} {snap[3]:>3}"
        )

    print("\n  Bus Transaction Summary:")
    for txn, count in sim.bus_transactions.items():
        print(f"    {txn:<8}: {count}")

    return sim.bus_transactions


def solution_3():
    """Benchmark read-sharing vs write-sharing vs padded write-sharing."""

    ITERATIONS = 2_000_000
    NUM_WORKERS = 4

    def read_worker(shared_arr, iterations, _worker_id):
        """Read all elements repeatedly -- read sharing."""
        total = 0
        for _ in range(iterations):
            for j in range(len(shared_arr)):
                total += shared_arr[j]
        return total

    def write_worker_dense(shared_arr, iterations, worker_id):
        """Write to adjacent indices -- false sharing likely."""
        idx = worker_id  # Adjacent indices: 0, 1, 2, 3
        for i in range(iterations):
            shared_arr[idx] = i

    def write_worker_padded(shared_arr, iterations, worker_id):
        """Write to indices spaced 16 apart (16*4=64 bytes) -- no false sharing."""
        idx = worker_id * 16  # Indices 0, 16, 32, 48 -- each on own cache line
        for i in range(iterations):
            shared_arr[idx] = i

    # --- Scenario A: Read Sharing ---
    read_arr = multiprocessing.Array("i", 64, lock=False)
    for i in range(64):
        read_arr[i] = i

    # Use fewer iterations for reads since each iteration reads all elements
    read_iters = ITERATIONS // 64

    start = time.perf_counter()
    procs = []
    for w in range(NUM_WORKERS):
        p = multiprocessing.Process(
            target=read_worker, args=(read_arr, read_iters, w)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    read_ms = (time.perf_counter() - start) * 1000

    # --- Scenario B: Write Sharing (Dense / False Sharing) ---
    write_arr = multiprocessing.Array("i", 64, lock=False)

    start = time.perf_counter()
    procs = []
    for w in range(NUM_WORKERS):
        p = multiprocessing.Process(
            target=write_worker_dense, args=(write_arr, ITERATIONS, w)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    write_ms = (time.perf_counter() - start) * 1000

    # --- Scenario C: Write Sharing (Padded / No False Sharing) ---
    padded_arr = multiprocessing.Array("i", 128, lock=False)

    start = time.perf_counter()
    procs = []
    for w in range(NUM_WORKERS):
        p = multiprocessing.Process(
            target=write_worker_padded, args=(padded_arr, ITERATIONS, w)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    padded_ms = (time.perf_counter() - start) * 1000

    penalty = write_ms / padded_ms if padded_ms > 0 else float("inf")

    result = {
        "read_sharing_ms": round(read_ms, 2),
        "write_sharing_ms": round(write_ms, 2),
        "write_padded_ms": round(padded_ms, 2),
        "false_sharing_penalty": round(penalty, 2),
    }

    print("  Read-Sharing vs Write-Sharing Benchmark:")
    print(f"    Workers:             {NUM_WORKERS}")
    print(f"    Iterations/worker:   {ITERATIONS:,}")
    print(f"    Read sharing:        {result['read_sharing_ms']:>10.2f} ms")
    print(f"    Write sharing:       {result['write_sharing_ms']:>10.2f} ms  (dense / false sharing)")
    print(f"    Write padded:        {result['write_padded_ms']:>10.2f} ms  (cache-line separated)")
    print(f"    False sharing cost:  {result['false_sharing_penalty']:>10.2f}x")
    return result


def solution_4():
    """Identify cache coherence bottlenecks in the HFT order book."""

    CACHE_LINE = 64  # bytes

    fields = {
        "lock":              (0,  8),
        "best_bid":          (8,  8),
        "best_ask":          (16, 8),
        "last_trade_price":  (24, 8),
        "sequence_number":   (32, 8),
        "num_updates":       (40, 8),
        "status_flags":      (48, 8),
        "padding":           (56, 8),
    }

    # Determine cache line assignment
    print("  Field Layout Analysis:")
    print(f"  {'Field':<22} {'Offset':<8} {'Size':<6} {'Cache Line':<12}")
    print("  " + "-" * 50)
    for name, (offset, size) in fields.items():
        cl = offset // CACHE_LINE
        print(f"  {name:<22} {offset:<8} {size:<6} CL {cl}")

    # All fields fit in cache line 0 (offsets 0-63).
    print("\n  ** ALL fields reside on a SINGLE 64-byte cache line! **")

    bottlenecks = [
        {
            "field": "lock",
            "issue": "lock_contention",
            "affected_threads": [0],
            "cache_lines": [0],
            "fix": (
                "Thread 0 acquires lock for writes, but since all fields "
                "are on the same cache line, acquiring the lock invalidates "
                "the line for all reading threads (1-6). Consider using a "
                "lock on a separate cache line, or replace with a SeqLock "
                "for the single-writer pattern."
            ),
        },
        {
            "field": {"best_bid", "best_ask", "last_trade_price",
                      "sequence_number"},
            "issue": "true_sharing",
            "affected_threads": [0, 1, 2, 3, 4, 5, 6],
            "cache_lines": [0],
            "fix": (
                "Thread 0 writes these fields while threads 1-6 read them. "
                "Every write by thread 0 invalidates cached copies in "
                "threads 1-6. Use a SeqLock or double-buffer pattern: "
                "writer publishes to a separate cache-line-aligned buffer, "
                "readers consume from a different buffer."
            ),
        },
        {
            "field": {"num_updates", "status_flags"},
            "issue": "false_sharing",
            "affected_threads": [0, 7],
            "cache_lines": [0],
            "fix": (
                "num_updates and status_flags are read only by thread 7 "
                "(monitoring) but share a cache line with the hot trading "
                "fields. Monitoring reads cause no coherence traffic by "
                "themselves, BUT writer invalidations from thread 0 also "
                "invalidate thread 7's view needlessly. Move monitoring "
                "fields to a separate cache-line-aligned struct: "
                "alignas(64) struct MonitorData { ... };"
            ),
        },
        {
            "field": "sequence_number",
            "issue": "true_sharing",
            "affected_threads": [0, 1, 2, 3, 4, 5, 6],
            "cache_lines": [0],
            "fix": (
                "sequence_number is written by thread 0 on every update "
                "and read by all strategy threads for staleness detection. "
                "Place sequence_number on its own cache line so that "
                "readers can poll it without being invalidated by data "
                "field updates: alignas(64) uint64_t sequence_number;"
            ),
        },
    ]

    print("\n  Identified Bottlenecks:")
    for i, b in enumerate(bottlenecks, 1):
        field_str = (
            ", ".join(sorted(b["field"]))
            if isinstance(b["field"], set) else b["field"]
        )
        print(f"\n  [{i}] Field(s): {field_str}")
        print(f"      Issue:    {b['issue']}")
        print(f"      Threads:  {b['affected_threads']}")
        print(f"      CL:       {b['cache_lines']}")
        print(f"      Fix:      {b['fix']}")

    print("\n  Optimized Layout Recommendation:")
    print("    CL 0 (  0- 63): sequence_number (8B) + padding (56B)")
    print("    CL 1 ( 64-127): best_bid, best_ask, last_trade_price + pad")
    print("    CL 2 (128-191): lock (8B) + padding (56B)")
    print("    CL 3 (192-255): num_updates, status_flags + padding")
    print("  This separates hot read data, the write lock, the sequence")
    print("  counter, and cold monitoring data onto different cache lines.")

    return bottlenecks


def solution_5():
    """SeqLock-based market data publisher optimized for readers."""

    import ctypes
    import mmap

    # We use a shared ctypes structure backed by a bytearray via
    # multiprocessing.Value/Array. For maximum clarity, we implement
    # the SeqLock manually using a shared memory buffer.

    CACHE_LINE = 64

    class SeqLockMarketData:
        """
        Memory layout (cache-line padded):
            Bytes   0- 63:  sequence counter (uint64) + 56B padding
            Bytes  64-127:  bid (double) + ask (double) + volume (uint64)
                            + 40B padding
            Bytes 128-135:  torn_read_counter (uint64) -- for validation
        Total: 192 bytes in shared memory.
        """
        SEQ_OFFSET = 0
        BID_OFFSET = CACHE_LINE
        ASK_OFFSET = CACHE_LINE + 8
        VOL_OFFSET = CACHE_LINE + 16
        TORN_OFFSET = CACHE_LINE * 2
        TOTAL_SIZE = CACHE_LINE * 3

        def __init__(self):
            # Use multiprocessing shared memory via RawArray
            self.buf = multiprocessing.RawArray(
                ctypes.c_char, self.TOTAL_SIZE
            )
            # Initialize sequence to 0 (even = no write in progress)
            struct.pack_into("Q", self.buf, self.SEQ_OFFSET, 0)
            struct.pack_into("d", self.buf, self.BID_OFFSET, 0.0)
            struct.pack_into("d", self.buf, self.ASK_OFFSET, 0.0)
            struct.pack_into("Q", self.buf, self.VOL_OFFSET, 0)
            struct.pack_into("Q", self.buf, self.TORN_OFFSET, 0)

        def publish(self, bid: float, ask: float, volume: int):
            """Writer: publish new market data using SeqLock protocol."""
            # Read current sequence
            seq = struct.unpack_from("Q", self.buf, self.SEQ_OFFSET)[0]
            # Increment to odd (write-in-progress)
            seq += 1
            struct.pack_into("Q", self.buf, self.SEQ_OFFSET, seq)

            # Write data fields (on separate cache line from sequence)
            struct.pack_into("d", self.buf, self.BID_OFFSET, bid)
            struct.pack_into("d", self.buf, self.ASK_OFFSET, ask)
            struct.pack_into("Q", self.buf, self.VOL_OFFSET, volume)

            # Increment to even (write-complete)
            seq += 1
            struct.pack_into("Q", self.buf, self.SEQ_OFFSET, seq)

        def read(self) -> Optional[Tuple[float, float, int, bool]]:
            """
            Reader: read latest market data using SeqLock protocol.
            Returns (bid, ask, volume, is_valid).
            is_valid is False if a torn read was detected.
            """
            max_retries = 100
            for _ in range(max_retries):
                seq1 = struct.unpack_from("Q", self.buf, self.SEQ_OFFSET)[0]
                if seq1 & 1:
                    # Odd = write in progress, spin
                    continue

                bid = struct.unpack_from("d", self.buf, self.BID_OFFSET)[0]
                ask = struct.unpack_from("d", self.buf, self.ASK_OFFSET)[0]
                vol = struct.unpack_from("Q", self.buf, self.VOL_OFFSET)[0]

                seq2 = struct.unpack_from("Q", self.buf, self.SEQ_OFFSET)[0]
                if seq1 == seq2:
                    return (bid, ask, vol, True)
                # Sequence changed during read -- retry

            # If we exhaust retries, return last read as torn
            return (bid, ask, vol, False)

    def writer_process(md, num_publishes, done_flag):
        """Publish market data updates."""
        import random
        for i in range(num_publishes):
            bid = 100.0 + (i % 1000) * 0.01
            ask = bid + 0.01
            volume = i
            md.publish(bid, ask, volume)
        done_flag.value = 1

    def reader_process(md, done_flag, result_arr, reader_id):
        """
        Read market data until writer is done.
        result_arr layout per reader: [total_reads, torn_reads]
        """
        total_reads = 0
        torn_reads = 0
        while True:
            result = md.read()
            if result is not None:
                bid, ask, vol, valid = result
                total_reads += 1
                if not valid:
                    torn_reads += 1
                # Consistency check: ask should be bid + 0.01 (approx)
                if valid and bid > 0:
                    expected_ask = bid + 0.01
                    if abs(ask - expected_ask) > 0.001:
                        torn_reads += 1
            if done_flag.value == 1:
                # Drain a few more reads to catch stragglers
                for _ in range(100):
                    result = md.read()
                    if result is not None:
                        total_reads += 1
                        bid, ask, vol, valid = result
                        if not valid:
                            torn_reads += 1
                break

        offset = reader_id * 2
        result_arr[offset] = total_reads
        result_arr[offset + 1] = torn_reads

    NUM_PUBLISHES = 500_000
    NUM_READERS = 4

    md = SeqLockMarketData()
    done_flag = multiprocessing.Value("i", 0)
    # Each reader stores [total_reads, torn_reads]
    result_arr = multiprocessing.Array("q", NUM_READERS * 2, lock=False)

    start = time.perf_counter()

    # Start readers first
    readers = []
    for r in range(NUM_READERS):
        p = multiprocessing.Process(
            target=reader_process,
            args=(md, done_flag, result_arr, r),
        )
        readers.append(p)
        p.start()

    # Start writer
    writer = multiprocessing.Process(
        target=writer_process, args=(md, NUM_PUBLISHES, done_flag)
    )
    writer.start()
    writer.join()

    for p in readers:
        p.join(timeout=5)
        if p.is_alive():
            p.terminate()

    elapsed = time.perf_counter() - start

    total_reads = sum(result_arr[r * 2] for r in range(NUM_READERS))
    torn_reads = sum(result_arr[r * 2 + 1] for r in range(NUM_READERS))
    throughput = total_reads / elapsed if elapsed > 0 else 0

    result = {
        "total_publishes": NUM_PUBLISHES,
        "total_reads": total_reads,
        "torn_reads": torn_reads,
        "reader_throughput": round(throughput, 0),
    }

    print("  SeqLock Market Data Publisher Results:")
    print(f"    Publishes:          {result['total_publishes']:>12,}")
    print(f"    Total reads:        {result['total_reads']:>12,}")
    print(f"    Torn reads:         {result['torn_reads']:>12}")
    print(f"    Reader throughput:  {result['reader_throughput']:>12,.0f} reads/sec")
    print(f"    Elapsed:            {elapsed:>12.3f} sec")
    print(f"    Readers:            {NUM_READERS}")
    if torn_reads == 0:
        print("    ** SeqLock correctness VERIFIED: zero torn reads **")
    else:
        print(f"    !! WARNING: {torn_reads} torn reads detected !!")
        print("    (In CPython, the GIL provides some accidental safety,")
        print("     but multiprocessing can still expose races in shared mem)")

    print("\n  Design Notes for HFT:")
    print("    - Sequence counter on its own cache line prevents false")
    print("      sharing between the 'is there new data?' check and the")
    print("      actual data payload.")
    print("    - Readers never write to shared memory, so they never")
    print("      generate invalidations. N readers can all hold the data")
    print("      cache line in Shared state simultaneously.")
    print("    - Only the writer generates coherence traffic, and only")
    print("      twice per update (seq increment + data write).")
    print("    - In C/C++, you would use atomic_store_explicit with")
    print("      memory_order_release for the sequence counter and")
    print("      atomic_load_explicit with memory_order_acquire for reads.")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 30: CACHE COHERENCE")
    print("=" * 60)

    print("\n--- Solution 1: MESI State Machine (2 Cores) ---")
    solution_1()

    print("\n--- Solution 2: 4-Core MESI with Bus Transactions ---")
    solution_2()

    print("\n--- Solution 3: Read vs Write Sharing Benchmark ---")
    solution_3()

    print("\n--- Solution 4: Coherence Bottleneck Analysis ---")
    solution_4()

    print("\n--- Solution 5: SeqLock Market Data Publisher ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
