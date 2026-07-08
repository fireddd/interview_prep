#!/usr/bin/env python3
"""
Day 30: Cache Coherence - MESI Protocol & Multi-Core Performance

=============================================================================
THEORY: WHY CACHE COHERENCE MATTERS
=============================================================================

In a multi-core system, each core has its own L1/L2 cache. When multiple cores
cache the same memory location, writes by one core can leave other cores with
STALE data. Cache coherence protocols solve this -- but at a cost that dominates
performance in latency-sensitive systems like HFT.

    Core 0           Core 1           Core 2           Core 3
   +-------+        +-------+        +-------+        +-------+
   |  L1$  |        |  L1$  |        |  L1$  |        |  L1$  |
   +---+---+        +---+---+        +---+---+        +---+---+
       |                |                |                |
   +---+---+        +---+---+        +---+---+        +---+---+
   |  L2$  |        |  L2$  |        |  L2$  |        |  L2$  |
   +---+---+        +---+---+        +---+---+        +---+---+
       |                |                |                |
   +---+----------------+----------------+----------------+---+
   |                     Shared Bus / Interconnect              |
   +---+-------------------------------------------------------+
       |
   +---+---+
   |  LLC  |   (Last-Level Cache, shared)
   +---+---+
       |
   +---+---+
   | DRAM  |
   +-------+

=============================================================================
THE MESI PROTOCOL
=============================================================================

Each cache line is in one of four states:

  +----------+----------------------------------------------------------+
  | State    | Meaning                                                  |
  +----------+----------------------------------------------------------+
  | Modified | Only copy, DIRTY (differs from memory). Must write back  |
  |          | before another core can read it.                         |
  +----------+----------------------------------------------------------+
  | Exclusive| Only copy, CLEAN (matches memory). Can be silently       |
  |          | promoted to Modified on a write.                         |
  +----------+----------------------------------------------------------+
  | Shared   | Multiple caches may hold this line. All copies are CLEAN.|
  |          | Must invalidate others before writing.                   |
  +----------+----------------------------------------------------------+
  | Invalid  | Not valid. A miss -- must fetch from memory or another   |
  |          | cache.                                                   |
  +----------+----------------------------------------------------------+

State transition diagram (simplified):

                 BusRd/flush
        +---------- M ----------+
        |          / \\           |
   PrWr/--     PrRd/--    BusRdX/flush
        |          |            |
        v          v            v
        M <------- E --------> I
        ^     PrWr/--     BusRd,BusRdX
        |          |            |
   PrWr/BusRdX    |       PrRd/BusRd
        |     BusRd/--         |
        +--------- S <---------+
                PrRd/--

  Transitions triggered by:
    PrRd   = Processor Read (local core reads)
    PrWr   = Processor Write (local core writes)
    BusRd  = Another core issues a read (snooped on bus)
    BusRdX = Another core issues a read-with-intent-to-modify

=============================================================================
SNOOPING vs. DIRECTORY-BASED COHERENCE
=============================================================================

  Snooping (Bus-Based):
  - Every cache monitors ("snoops") the shared bus for transactions
  - When a core reads/writes, all caches see the bus message
  - Simple, low latency for small core counts (2-8 cores)
  - Does NOT scale: bus bandwidth is shared, O(N) traffic per operation
  - Used in: most desktop/laptop processors

  Directory-Based:
  - A central directory tracks which caches hold each line
  - Only relevant caches are notified (point-to-point messages)
  - Scales to large core counts (16-1000+ cores)
  - Higher base latency (directory lookup) but avoids broadcast storms
  - Used in: server processors, NUMA systems, many-core chips

=============================================================================
HFT RELEVANCE
=============================================================================

  Cache coherence is THE dominant factor in multi-core HFT performance:

  1. CACHE LINE BOUNCING: When two cores repeatedly write to the same cache
     line, ownership ping-pongs between them. Each transition costs ~40-80ns
     (L3 hit) or ~100-300ns (cross-socket NUMA). At 1M events/sec, this
     adds up to tens of milliseconds of pure stall time.

  2. FALSE SHARING: Two unrelated variables on the same 64-byte cache line
     cause coherence traffic even though they don't logically conflict.
     Classic bug: struct { int core0_counter; int core1_counter; }

  3. INVALIDATION STORMS: A single write to a widely-shared cache line
     (e.g., a global flag) forces invalidation of N copies, serializing
     all subsequent accesses. In a 64-core system, this can stall for
     microseconds.

  4. HFT MITIGATION STRATEGIES:
     - Pad structures to cache line boundaries (64 bytes)
     - Use per-core data where possible (thread-local storage)
     - SPSC (single-producer, single-consumer) queues instead of shared
     - Read-mostly patterns with rare updates (RCU-like approaches)
     - Core pinning to avoid cache migration

=============================================================================
INTERVIEW Q&A (HRT / Jane Street / Jump Trading)
=============================================================================

Q1: Explain the MESI protocol states and transitions.
A:  MESI defines four states per cache line:
    - Modified: sole owner, dirty -- must write back on eviction or snoop.
    - Exclusive: sole owner, clean -- can silently transition to Modified
      on a local write (no bus traffic!).
    - Shared: multiple caches hold clean copies. A write requires a BusRdX
      (read-exclusive / invalidate) to transition to Modified.
    - Invalid: line is not present or has been invalidated.
    Key insight: The Exclusive state is an optimization -- it lets a core
    that is the sole reader upgrade to writer without any bus traffic. This
    is why single-threaded code doesn't pay coherence costs.

Q2: What is cache line bouncing?
A:  When two or more cores repeatedly write to the same cache line, ownership
    transfers back and forth via the coherence protocol. Each transfer
    requires an invalidation + data fetch, costing 40-200+ ns depending on
    topology. The line "bounces" between caches. Throughput drops to
    1/(coherence_latency) operations per second per contended line.
    In HFT, this can turn a 5ns operation into a 200ns one -- a 40x
    slowdown that directly impacts order-to-trade latency.

Q3: What is an invalidation storm?
A:  When a core writes to a cache line held in Shared state by many other
    cores, it must send invalidation messages to ALL of them. If 63 other
    cores hold the line, all 63 must process the invalidation, potentially
    stalling any thread that subsequently reads that line. The storm effect:
    (1) bus/interconnect saturated with invalidation messages
    (2) all reading cores miss on next access, causing a thundering herd
    to memory or LLC.
    Example: a global "shutdown" flag read by all threads but written once.
    Even that single write causes a storm. Solution: per-core flags or
    hierarchical notification.

Q4: How does snooping-based coherence differ from directory-based?
A:  Snooping: all caches listen on a shared bus. Every memory transaction is
    broadcast. Pro: simple, low latency for few cores. Con: O(N) bus traffic,
    doesn't scale past ~8 cores.
    Directory: a centralized (or distributed) directory records which caches
    hold each line. Only relevant caches are notified via point-to-point
    messages. Pro: scales to hundreds of cores. Con: directory lookup adds
    latency, more complex hardware.
    Modern Intel uses a hybrid: snoopy filter + directory (Snoop Filter in
    the LLC acts as a directory).

Q5: Why do shared-write patterns hurt multi-core performance?
A:  A shared-write pattern means multiple cores write to data visible to
    other cores. Each write triggers coherence traffic:
    (1) Writer must acquire exclusive ownership (BusRdX) -- invalidates all
        other copies.
    (2) Other cores that later read must re-fetch the line (cache miss).
    (3) If multiple cores write to the SAME line, ownership bounces (O(N^2)
        traffic for N writers).
    This is why lock-free shared counters (e.g., atomic increment) are slow
    under contention -- each increment is a write that invalidates all other
    copies. HFT solution: per-core counters aggregated on demand, or SPSC
    queues where only one core writes to each cache line.
"""

import multiprocessing
import multiprocessing.shared_memory
import time
import struct
import sys
import os
from enum import Enum, auto
from typing import Optional
from collections import defaultdict


# =============================================================================
# DEMO 1: MESI Protocol State Machine Simulator
# =============================================================================

class MESIState(Enum):
    MODIFIED = "M"
    EXCLUSIVE = "E"
    SHARED = "S"
    INVALID = "I"


class BusTransaction(Enum):
    BUS_RD = "BusRd"
    BUS_RDX = "BusRdX"
    FLUSH = "Flush"
    NONE = "None"


class CacheLine:
    """Represents a single cache line in one core's cache."""
    def __init__(self, core_id: int):
        self.core_id = core_id
        self.state = MESIState.INVALID
        self.data: Optional[int] = None

    def __repr__(self):
        return f"Core{self.core_id}[{self.state.value}]"


class MESISimulator:
    """
    Simulates the MESI protocol across multiple cores sharing a single
    memory address. Tracks all state transitions and bus transactions.
    """

    def __init__(self, num_cores: int = 4):
        self.num_cores = num_cores
        self.caches = [CacheLine(i) for i in range(num_cores)]
        self.memory_value = 0
        self.memory_dirty = False
        self.log: list[str] = []
        self.transition_count = 0
        self.bus_transactions = 0

    def _log(self, msg: str):
        self.log.append(msg)

    def _state_summary(self) -> str:
        return " | ".join(f"C{c.core_id}:{c.state.value}" for c in self.caches)

    def _has_exclusive_or_modified(self, exclude_core: int) -> Optional[int]:
        """Check if any other core has this line in M or E state."""
        for c in self.caches:
            if c.core_id != exclude_core and c.state in (MESIState.MODIFIED, MESIState.EXCLUSIVE):
                return c.core_id
        return None

    def _count_shared(self, exclude_core: int) -> int:
        return sum(1 for c in self.caches
                   if c.core_id != exclude_core and c.state == MESIState.SHARED)

    def processor_read(self, core_id: int) -> int:
        """Core issues a read (PrRd)."""
        cache = self.caches[core_id]
        old_state = cache.state

        if cache.state in (MESIState.MODIFIED, MESIState.EXCLUSIVE, MESIState.SHARED):
            # Hit -- no state change, no bus transaction
            self._log(f"  Core {core_id} PrRd: HIT in {old_state.value} state, no bus traffic")
            return cache.data

        # INVALID -- cache miss, issue BusRd
        self.bus_transactions += 1
        self._log(f"  Core {core_id} PrRd: MISS (Invalid), issuing BusRd on bus")

        # Snoop: check other caches
        supplier = self._has_exclusive_or_modified(core_id)
        shared_count = self._count_shared(core_id)

        if supplier is not None:
            supplier_cache = self.caches[supplier]
            if supplier_cache.state == MESIState.MODIFIED:
                # Supplier flushes dirty data to bus and memory
                self.memory_value = supplier_cache.data
                self._log(f"  Core {supplier} snoops BusRd: M -> S (flush to memory, val={self.memory_value})")
                supplier_cache.state = MESIState.SHARED
                cache.state = MESIState.SHARED
                cache.data = self.memory_value
                self.bus_transactions += 1  # flush
            else:
                # Supplier in E, transitions to S
                self._log(f"  Core {supplier} snoops BusRd: E -> S")
                supplier_cache.state = MESIState.SHARED
                cache.state = MESIState.SHARED
                cache.data = supplier_cache.data
        elif shared_count > 0:
            # Other caches have it in S -- memory supplies, new copy also S
            cache.state = MESIState.SHARED
            cache.data = self.memory_value
            self._log(f"  Memory supplies data (other sharers exist), -> S")
        else:
            # No other cache has it -- load from memory as Exclusive
            cache.state = MESIState.EXCLUSIVE
            cache.data = self.memory_value
            self._log(f"  No other caches hold line, memory supplies -> E (exclusive)")

        self.transition_count += 1
        self._log(f"  [{self._state_summary()}]")
        return cache.data

    def processor_write(self, core_id: int, value: int):
        """Core issues a write (PrWr)."""
        cache = self.caches[core_id]
        old_state = cache.state

        if cache.state == MESIState.MODIFIED:
            # Already own it exclusively and dirty -- silent write
            cache.data = value
            self._log(f"  Core {core_id} PrWr({value}): M -> M (silent write, no bus traffic)")

        elif cache.state == MESIState.EXCLUSIVE:
            # Sole clean owner -- silently upgrade to Modified (KEY OPTIMIZATION)
            cache.state = MESIState.MODIFIED
            cache.data = value
            self.transition_count += 1
            self._log(f"  Core {core_id} PrWr({value}): E -> M (silent upgrade! no bus traffic)")

        elif cache.state == MESIState.SHARED:
            # Must invalidate all other sharers -- issue BusRdX
            self.bus_transactions += 1
            invalidated = 0
            for c in self.caches:
                if c.core_id != core_id and c.state == MESIState.SHARED:
                    self._log(f"  Core {c.core_id} snoops BusRdX: S -> I (invalidated)")
                    c.state = MESIState.INVALID
                    c.data = None
                    invalidated += 1
            cache.state = MESIState.MODIFIED
            cache.data = value
            self.transition_count += 1
            self._log(f"  Core {core_id} PrWr({value}): S -> M (issued BusRdX, invalidated {invalidated} copies)")

        else:
            # INVALID -- cache miss + write: issue BusRdX
            self.bus_transactions += 1
            self._log(f"  Core {core_id} PrWr({value}): MISS (Invalid), issuing BusRdX")

            # Snoop: invalidate everyone and get data
            for c in self.caches:
                if c.core_id != core_id:
                    if c.state == MESIState.MODIFIED:
                        self.memory_value = c.data
                        self._log(f"  Core {c.core_id} snoops BusRdX: M -> I (flush + invalidate)")
                        self.bus_transactions += 1
                    elif c.state in (MESIState.EXCLUSIVE, MESIState.SHARED):
                        self._log(f"  Core {c.core_id} snoops BusRdX: {c.state.value} -> I (invalidated)")
                    c.state = MESIState.INVALID
                    c.data = None

            cache.state = MESIState.MODIFIED
            cache.data = value
            self.transition_count += 1

        self._log(f"  [{self._state_summary()}]")

    def run_sequence(self, operations: list[tuple[str, int, Optional[int]]]):
        """
        Run a sequence of operations. Each operation is:
          ('read', core_id, None) or ('write', core_id, value)
        """
        self._log(f"\nInitial state: [{self._state_summary()}]")
        self._log(f"Memory value: {self.memory_value}\n")

        for i, (op, core_id, value) in enumerate(operations):
            if op == 'read':
                self._log(f"Step {i+1}: Core {core_id} READ")
                result = self.processor_read(core_id)
                self._log(f"  -> Read value: {result}\n")
            elif op == 'write':
                self._log(f"Step {i+1}: Core {core_id} WRITE {value}")
                self.processor_write(core_id, value)
                self._log("")

    def print_log(self):
        for line in self.log:
            print(line)
        print(f"\nStatistics: {self.transition_count} state transitions, "
              f"{self.bus_transactions} bus transactions")


def demo_mesi_simulator():
    """Demo 1: MESI protocol state machine simulator."""
    print("=" * 72)
    print("DEMO 1: MESI Protocol State Machine Simulator")
    print("=" * 72)

    sim = MESISimulator(num_cores=4)

    # Scenario: demonstrate key MESI transitions
    operations = [
        # Core 0 reads -- goes from I to E (exclusive, no one else has it)
        ('read',  0, None),
        # Core 1 reads same line -- both go to S (shared)
        ('read',  1, None),
        # Core 2 reads -- also S
        ('read',  2, None),
        # Core 0 writes -- must invalidate Core 1 & 2 (S -> I), Core 0: S -> M
        ('write', 0, 42),
        # Core 1 reads -- Core 0 flushes M data, both go to S
        ('read',  1, None),
        # Core 1 writes -- invalidates Core 0's S copy, Core 1: S -> M
        ('write', 1, 99),
        # Core 3 writes (never had it) -- invalidates Core 1's M, Core 3: I -> M
        ('write', 3, 77),
        # Core 0 reads -- Core 3 flushes, both go to S
        ('read',  0, None),
    ]

    print("\nScenario: Multiple cores reading and writing the same cache line")
    print("Shows how MESI states transition and when bus traffic occurs.\n")

    sim.run_sequence(operations)
    sim.print_log()

    # Highlight the Exclusive optimization
    print("\n--- Key Insight: The Exclusive State Optimization ---")
    sim2 = MESISimulator(num_cores=2)
    print("\nSingle reader then writer (no bus traffic on write!):")
    sim2.run_sequence([
        ('read',  0, None),   # I -> E (only reader)
        ('write', 0, 100),    # E -> M (SILENT -- no bus traffic!)
    ])
    sim2.print_log()
    print("\nThe E->M transition requires ZERO bus traffic. This is why")
    print("single-threaded code pays no coherence overhead.\n")


# =============================================================================
# DEMO 2: Shared-Read vs Shared-Write Performance
# =============================================================================

def _reader_worker(shm_name: str, offset: int, iterations: int, result_offset: int):
    """Worker that repeatedly reads from shared memory."""
    shm = multiprocessing.shared_memory.SharedMemory(name=shm_name)
    total = 0
    start = time.perf_counter_ns()
    for _ in range(iterations):
        val = struct.unpack_from('q', shm.buf, offset)[0]
        total += val  # prevent optimization
    elapsed_ns = time.perf_counter_ns() - start
    # Write result (elapsed time) to our result slot
    struct.pack_into('q', shm.buf, result_offset, elapsed_ns)
    shm.close()


def _writer_worker(shm_name: str, offset: int, iterations: int, result_offset: int):
    """Worker that repeatedly writes to shared memory."""
    shm = multiprocessing.shared_memory.SharedMemory(name=shm_name)
    start = time.perf_counter_ns()
    for i in range(iterations):
        struct.pack_into('q', shm.buf, offset, i)
    elapsed_ns = time.perf_counter_ns() - start
    struct.pack_into('q', shm.buf, result_offset, elapsed_ns)
    shm.close()


def demo_shared_read_vs_write():
    """Demo 2: Shared-read vs shared-write performance comparison."""
    print("=" * 72)
    print("DEMO 2: Shared-Read vs Shared-Write Performance")
    print("=" * 72)

    num_workers = 4
    iterations = 500_000
    # Layout: 8 bytes data + 8 bytes per worker for results = 8 + 32 = 40
    # Use 4096 to be safe with alignment
    shm_size = 4096
    result_base = 2048  # results stored at offset 2048+

    print(f"\nUsing {num_workers} processes, {iterations:,} iterations each.")
    print("All processes access the SAME cache line (offset 0).\n")

    # --- Test 1: All readers (shared-read pattern) ---
    shm = multiprocessing.shared_memory.SharedMemory(create=True, size=shm_size)
    struct.pack_into('q', shm.buf, 0, 12345)  # initial value

    processes = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_reader_worker,
            args=(shm.name, 0, iterations, result_base + i * 8)
        )
        processes.append(p)

    start = time.perf_counter()
    for p in processes:
        p.start()
    for p in processes:
        p.join()
    read_wall = time.perf_counter() - start

    read_times = []
    for i in range(num_workers):
        ns = struct.unpack_from('q', shm.buf, result_base + i * 8)[0]
        read_times.append(ns)
    shm.close()
    shm.unlink()

    avg_read_ns = sum(read_times) / len(read_times)

    # --- Test 2: All writers (shared-write pattern) ---
    shm = multiprocessing.shared_memory.SharedMemory(create=True, size=shm_size)

    processes = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_writer_worker,
            args=(shm.name, 0, iterations, result_base + i * 8)
        )
        processes.append(p)

    start = time.perf_counter()
    for p in processes:
        p.start()
    for p in processes:
        p.join()
    write_wall = time.perf_counter() - start

    write_times = []
    for i in range(num_workers):
        ns = struct.unpack_from('q', shm.buf, result_base + i * 8)[0]
        write_times.append(ns)
    shm.close()
    shm.unlink()

    avg_write_ns = sum(write_times) / len(write_times)

    print("Results:")
    print(f"  Shared-READ  (all readers):  avg {avg_read_ns/1e6:8.2f} ms per worker  "
          f"(wall: {read_wall*1000:.2f} ms)")
    print(f"  Shared-WRITE (all writers):  avg {avg_write_ns/1e6:8.2f} ms per worker  "
          f"(wall: {write_wall*1000:.2f} ms)")

    if avg_write_ns > 0 and avg_read_ns > 0:
        ratio = avg_write_ns / avg_read_ns
        print(f"\n  Write/Read ratio: {ratio:.1f}x slower")
        print(f"\n  Explanation: Shared reads stay in MESI 'Shared' state -- all cores")
        print(f"  can read simultaneously with no coherence traffic. Shared writes")
        print(f"  cause continuous invalidations as each writer must acquire exclusive")
        print(f"  ownership, forcing the cache line to bounce between cores.")
    print()


# =============================================================================
# DEMO 3: Cache Line Bouncing with Multiple Writers
# =============================================================================

def _bounce_writer_same_line(shm_name: str, offset: int, worker_id: int,
                              iterations: int, result_offset: int):
    """All workers write to the SAME offset -- cache line bouncing."""
    shm = multiprocessing.shared_memory.SharedMemory(name=shm_name)
    start = time.perf_counter_ns()
    for i in range(iterations):
        struct.pack_into('q', shm.buf, offset, worker_id * 1000000 + i)
    elapsed = time.perf_counter_ns() - start
    struct.pack_into('q', shm.buf, result_offset, elapsed)
    shm.close()


def _bounce_writer_own_line(shm_name: str, worker_id: int,
                             iterations: int, result_offset: int):
    """Each worker writes to its OWN cache-line-aligned offset -- no bouncing."""
    shm = multiprocessing.shared_memory.SharedMemory(name=shm_name)
    # Each worker gets its own 64-byte-aligned region (cache line = 64 bytes)
    offset = 64 * (worker_id + 1)  # skip first 64 bytes
    start = time.perf_counter_ns()
    for i in range(iterations):
        struct.pack_into('q', shm.buf, offset, worker_id * 1000000 + i)
    elapsed = time.perf_counter_ns() - start
    struct.pack_into('q', shm.buf, result_offset, elapsed)
    shm.close()


def demo_cache_line_bouncing():
    """Demo 3: Cache line bouncing effect with multiple writers."""
    print("=" * 72)
    print("DEMO 3: Cache Line Bouncing Effect")
    print("=" * 72)

    num_workers = 4
    iterations = 500_000
    shm_size = 8192
    result_base = 4096

    print(f"\nComparing {num_workers} writers to SAME cache line vs SEPARATE cache lines.")
    print(f"Each writer performs {iterations:,} writes.\n")

    # --- Test 1: All write to same cache line (BOUNCING) ---
    shm = multiprocessing.shared_memory.SharedMemory(create=True, size=shm_size)
    processes = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_bounce_writer_same_line,
            args=(shm.name, 0, i, iterations, result_base + i * 8)
        )
        processes.append(p)

    start = time.perf_counter()
    for p in processes:
        p.start()
    for p in processes:
        p.join()
    bounce_wall = time.perf_counter() - start

    bounce_times = []
    for i in range(num_workers):
        ns = struct.unpack_from('q', shm.buf, result_base + i * 8)[0]
        bounce_times.append(ns)
    shm.close()
    shm.unlink()

    # --- Test 2: Each writes to own cache line (NO BOUNCING) ---
    shm = multiprocessing.shared_memory.SharedMemory(create=True, size=shm_size)
    processes = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_bounce_writer_own_line,
            args=(shm.name, i, iterations, result_base + i * 8)
        )
        processes.append(p)

    start = time.perf_counter()
    for p in processes:
        p.start()
    for p in processes:
        p.join()
    no_bounce_wall = time.perf_counter() - start

    no_bounce_times = []
    for i in range(num_workers):
        ns = struct.unpack_from('q', shm.buf, result_base + i * 8)[0]
        no_bounce_times.append(ns)
    shm.close()
    shm.unlink()

    avg_bounce = sum(bounce_times) / len(bounce_times)
    avg_no_bounce = sum(no_bounce_times) / len(no_bounce_times)

    print("Results:")
    print(f"  SAME cache line (bouncing):     avg {avg_bounce/1e6:8.2f} ms  "
          f"(wall: {bounce_wall*1000:.2f} ms)")
    print(f"  SEPARATE cache lines (no bounce): avg {avg_no_bounce/1e6:8.2f} ms  "
          f"(wall: {no_bounce_wall*1000:.2f} ms)")

    if avg_no_bounce > 0:
        ratio = avg_bounce / avg_no_bounce
        print(f"\n  Bouncing overhead: {ratio:.1f}x slower")

    print(f"""
  What's happening at the hardware level:

  SAME line scenario (cache line bouncing):
    Core 0 writes -> acquires M state, invalidates all others
    Core 1 writes -> must wait for Core 0's line, acquires M, invalidates
    Core 2 writes -> same ping-pong
    Core 3 writes -> same ping-pong
    Each write costs ~40-200 ns in coherence traffic!

  SEPARATE lines scenario (no bouncing):
    Each core writes to its own cache line in M state
    After initial fetch, ALL writes are cache hits -- ZERO bus traffic
    Writes cost ~1-4 ns each (L1 hit)

  This is exactly why HFT systems pad shared structures to 64-byte
  boundaries and use per-core data wherever possible.
""")


# =============================================================================
# DEMO 4: Read-Mostly vs Write-Mostly Shared Data Patterns
# =============================================================================

def _read_mostly_worker(shm_name: str, worker_id: int, iterations: int,
                         read_pct: float, result_offset: int):
    """Worker with configurable read/write ratio."""
    shm = multiprocessing.shared_memory.SharedMemory(name=shm_name)
    write_threshold = int((1.0 - read_pct) * 1000)
    total = 0
    start = time.perf_counter_ns()
    for i in range(iterations):
        # Use modular arithmetic for deterministic read/write split
        if (i * 7 + worker_id * 13) % 1000 < write_threshold:
            struct.pack_into('q', shm.buf, 0, i)
        else:
            val = struct.unpack_from('q', shm.buf, 0)[0]
            total += val
    elapsed = time.perf_counter_ns() - start
    struct.pack_into('q', shm.buf, result_offset, elapsed)
    shm.close()


def demo_read_vs_write_ratio():
    """Demo 4: Compare read-mostly vs write-mostly shared data patterns."""
    print("=" * 72)
    print("DEMO 4: Read-Mostly vs Write-Mostly Shared Data Patterns")
    print("=" * 72)

    num_workers = 4
    iterations = 400_000
    shm_size = 4096
    result_base = 2048

    ratios = [1.0, 0.99, 0.95, 0.90, 0.50, 0.0]
    results = {}

    print(f"\n{num_workers} processes sharing one cache line, {iterations:,} ops each.")
    print("Varying the read/write ratio to show coherence cost scaling.\n")
    print(f"  {'Read %':>8}  {'Write %':>8}  {'Avg Time (ms)':>14}  {'Relative':>10}")
    print(f"  {'-'*8}  {'-'*8}  {'-'*14}  {'-'*10}")

    baseline = None

    for read_pct in ratios:
        shm = multiprocessing.shared_memory.SharedMemory(create=True, size=shm_size)
        struct.pack_into('q', shm.buf, 0, 0)

        processes = []
        for i in range(num_workers):
            p = multiprocessing.Process(
                target=_read_mostly_worker,
                args=(shm.name, i, iterations, read_pct, result_base + i * 8)
            )
            processes.append(p)

        for p in processes:
            p.start()
        for p in processes:
            p.join()

        times = []
        for i in range(num_workers):
            ns = struct.unpack_from('q', shm.buf, result_base + i * 8)[0]
            times.append(ns)
        shm.close()
        shm.unlink()

        avg_ms = sum(times) / len(times) / 1e6
        if baseline is None:
            baseline = avg_ms

        relative = avg_ms / baseline if baseline > 0 else 1.0
        results[read_pct] = avg_ms

        print(f"  {read_pct*100:7.0f}%  {(1-read_pct)*100:7.0f}%  {avg_ms:13.2f}  {relative:9.1f}x")

    print(f"""
  Analysis:
  - 100% reads: cache lines stay in Shared state, all cores read from L1/L2.
    Essentially zero coherence traffic after warmup.
  - Even 1% writes causes periodic invalidations that force re-fetches.
  - 50/50 and 100% writes: continuous invalidation storms.

  HFT Takeaway:
  - Read-mostly data (e.g., reference data, config) can be safely shared.
  - Write-heavy data MUST be partitioned to avoid coherence overhead.
  - Classic pattern: "publish once, read many" -- writer prepares data on
    one core, then publishes via a single atomic flag. Readers never write
    to the shared data, so lines stay in Shared state.
""")


# =============================================================================
# DEMO 5: MESI State Transition Visualization
# =============================================================================

def demo_mesi_visualization():
    """Demo 5: Visual trace of MESI state transitions for common patterns."""
    print("=" * 72)
    print("DEMO 5: MESI State Transition Visualization")
    print("=" * 72)

    scenarios = [
        (
            "Producer-Consumer Pattern (optimal for HFT)",
            [
                ('write', 0, 10),   # Producer writes
                ('write', 0, 20),   # Producer writes again (stays M, no traffic)
                ('write', 0, 30),   # Producer writes again (stays M)
                ('read',  1, None), # Consumer reads (M->S, flush)
                ('read',  1, None), # Consumer reads again (S hit, no traffic)
                ('write', 0, 40),   # Producer writes (S->M, invalidate consumer)
                ('read',  1, None), # Consumer reads updated value
            ]
        ),
        (
            "Ping-Pong Pattern (worst case for HFT)",
            [
                ('write', 0, 1),    # Core 0 writes
                ('write', 1, 2),    # Core 1 writes -- must steal from Core 0
                ('write', 0, 3),    # Core 0 writes -- must steal from Core 1
                ('write', 1, 4),    # Core 1 writes -- must steal from Core 0
                ('write', 0, 5),    # ping...
                ('write', 1, 6),    # pong...
            ]
        ),
        (
            "Broadcast Read After Single Write (invalidation storm)",
            [
                ('read',  0, None), # Core 0 reads -> E
                ('read',  1, None), # Core 1 reads -> both S
                ('read',  2, None), # Core 2 reads -> all S
                ('read',  3, None), # Core 3 reads -> all S
                ('write', 0, 99),   # Core 0 writes -> invalidates 3 copies!
                ('read',  1, None), # Core 1 must re-fetch
                ('read',  2, None), # Core 2 must re-fetch
                ('read',  3, None), # Core 3 must re-fetch
            ]
        ),
    ]

    for title, ops in scenarios:
        print(f"\n{'- '*36}")
        print(f"Scenario: {title}")
        print(f"{'- '*36}")

        # Build compact timeline showing state after each operation
        print(f"\n  {'Op':<24} {'Core0':>6} {'Core1':>6} {'Core2':>6} {'Core3':>6}  {'Bus Txn':>8}")
        print(f"  {'-'*24} {'-'*6} {'-'*6} {'-'*6} {'-'*6}  {'-'*8}")

        sim = MESISimulator(num_cores=4)
        prev_bus = 0
        for op, core_id, value in ops:
            if op == 'read':
                sim.processor_read(core_id)
                label = f"C{core_id}.read()"
            else:
                sim.processor_write(core_id, value)
                label = f"C{core_id}.write({value})"

            bus_delta = sim.bus_transactions - prev_bus
            prev_bus = sim.bus_transactions
            bus_str = f"+{bus_delta}" if bus_delta > 0 else "0"

            states = [sim.caches[i].state.value for i in range(4)]
            print(f"  {label:<24} {states[0]:>6} {states[1]:>6} {states[2]:>6} {states[3]:>6}  {bus_str:>8}")

        print(f"\n  Total: {sim.bus_transactions} bus transactions, "
              f"{sim.transition_count} state transitions")


# =============================================================================
# MAIN
# =============================================================================

def main():
    print(r"""
    ================================================================
     Day 30: Cache Coherence -- MESI Protocol & Multi-Core Perf
     Target: HFT Systems (HRT, Jane Street, Jump Trading)
    ================================================================
    """)

    platform = sys.platform
    print(f"  Platform: {platform} ({os.uname().machine})")
    print(f"  CPU count: {os.cpu_count()}")
    print(f"  Cache line size: 64 bytes (assumed, standard on x86/ARM)")
    print()

    # Run all demos
    demo_mesi_simulator()
    demo_shared_read_vs_write()
    demo_cache_line_bouncing()
    demo_read_vs_write_ratio()
    demo_mesi_visualization()

    # Final takeaways
    print("=" * 72)
    print("KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 72)
    print("""
    1. MESI PROTOCOL: Four states (Modified, Exclusive, Shared, Invalid)
       govern cache line ownership. The Exclusive state is a critical
       optimization -- it allows a sole reader to become a writer with
       ZERO bus traffic.

    2. CACHE LINE BOUNCING: Multiple writers to the same cache line cause
       ownership to ping-pong, with each transfer costing 40-200+ ns.
       Solution: pad to cache line boundaries, use per-core data.

    3. INVALIDATION STORMS: Writing to a widely-shared line invalidates
       ALL copies simultaneously, causing a thundering herd of cache
       misses. Solution: hierarchical notification, per-core copies.

    4. READ-MOSTLY WINS: Shared data that is rarely written stays in
       MESI Shared state -- all cores read from their local cache with
       no coherence traffic. Even 1% writes degrades performance.

    5. HFT DESIGN RULES:
       - One writer per cache line (SPSC queues, per-core buffers)
       - Pad structs to 64-byte boundaries (prevent false sharing)
       - "Publish once, read many" pattern for shared state
       - Pin threads to cores to prevent cache migration
       - Measure with perf stat (look for L1-dcache-load-misses,
         cache-references, cache-misses)

    6. SNOOPING vs. DIRECTORY: Snooping broadcasts on a bus (simple,
       low latency, doesn't scale). Directory tracks sharers and sends
       point-to-point messages (scales to 1000+ cores, higher base
       latency). Modern CPUs use hybrids.

    7. COST MODEL (approximate, for interviews):
       - L1 hit: ~1-4 ns (no coherence traffic)
       - L2 hit: ~5-12 ns
       - L3 / LLC hit: ~20-40 ns
       - Cross-core (same socket): ~40-80 ns (coherence transfer)
       - Cross-socket (NUMA): ~100-300 ns
       - DRAM: ~60-120 ns
       - Cache line bouncing turns 1ns ops into 100ns+ ops.
    """)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Paul McKenney, "Memory Barriers: a Hardware View for Software
#   Hackers" -- MESI states/messages and why coherence needs store buffers.
#   http://www.rdrop.com/users/paulmck/scalability/paper/whymb.2010.07.23a.pdf
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 3.3.4 -- multi-processor cache coherence and RFO traffic.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - Hennessy & Patterson, "Computer Architecture: A Quantitative
#   Approach" (6th ed., 2017) -- MESI/MOESI coherence protocols.
#   (no stable free URL)
# =============================================================================
