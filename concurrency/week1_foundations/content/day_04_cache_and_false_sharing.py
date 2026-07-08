"""
Day 4: CPU Caches, Cache Lines, and False Sharing
====================================================

HFT firms (HRT, Optiver, Citadel, Tower) routinely ask about cache
behaviour in interviews.  Understanding the cache hierarchy is essential
for reasoning about why concurrent code is slow even without lock
contention.

=============================================================================
1. THE CPU CACHE HIERARCHY
=============================================================================

    CPU registers        ~0.3 ns    ~1 KB per core
         ↕
    L1 cache (per-core)  ~1 ns      32-64 KB  (split: L1i + L1d)
         ↕
    L2 cache (per-core)  ~4-7 ns    256 KB - 1 MB
         ↕
    L3 cache (shared)    ~10-20 ns  8-64 MB (shared across all cores)
         ↕
    Main memory (DRAM)   ~60-100 ns 8-256 GB

    Key numbers:
      L1 hit:   ~1 ns     (~4 CPU cycles)
      L2 hit:   ~5 ns     (~15 cycles)
      L3 hit:   ~15 ns    (~50 cycles)
      DRAM:     ~80 ns    (~250 cycles)

    Every time the CPU reads a value, it first checks L1 → L2 → L3 →
    DRAM.  A cache HIT is fast; a cache MISS cascades to the next level.

=============================================================================
2. CACHE LINES -- THE UNIT OF TRANSFER
=============================================================================

    The CPU doesn't load individual bytes.  It loads entire CACHE LINES,
    typically 64 bytes on x86.  When you read int x at address 0x1000,
    the CPU loads all 64 bytes from 0x1000 to 0x103F into the cache.

    Why this matters for concurrency:
      If two variables share the same 64-byte cache line, and two
      different cores write to them, the cores thrash the line back
      and forth -- even though they're writing to DIFFERENT variables.
      This is FALSE SHARING.

=============================================================================
3. FALSE SHARING -- THE SILENT PERFORMANCE KILLER
=============================================================================

    Two threads on two cores each increment their own counter:

        Core 0: counter_a += 1   (at address 0x1000)
        Core 1: counter_b += 1   (at address 0x1004)

    If counter_a and counter_b are in the same 64-byte cache line:
      1. Core 0 writes counter_a → marks its cache line as Modified.
      2. Core 1 wants to write counter_b (same line!) → must invalidate
         Core 0's copy and fetch the line.
      3. Core 0 writes again → must invalidate Core 1's copy.
      4. This bouncing continues for every single write.

    Performance impact: 10-100x slowdown compared to when counters are
    on separate cache lines.

    Fix: PAD variables so each lives on its own cache line.

        struct PaddedCounter {
            long value;
            char padding[56];  // 64 - 8 = 56 bytes of padding
        };

    In Python, we can demonstrate this with multiprocessing.Array.

=============================================================================
4. CACHE COHERENCE -- THE MESI PROTOCOL
=============================================================================

    When multiple cores have copies of the same cache line, the hardware
    must keep them consistent.  The MESI protocol tracks each line's state:

    M (Modified):  This core has the only copy, and it's dirty (changed).
                   Must write back to memory before another core reads it.

    E (Exclusive): This core has the only copy, and it's clean (unchanged).
                   Can be written without notifying other cores.

    S (Shared):    Multiple cores have clean copies.  Writing requires
                   invalidating all other copies first.

    I (Invalid):   This core's copy is stale / doesn't have the line.

    Transitions:
      Read miss  → fetch line, state = E (if no other copy) or S (if shared)
      Write hit  → if S, send invalidation to all other cores, state = M
      Write miss → fetch line + invalidate others, state = M

    MESI overhead is WHY false sharing is expensive: every write to a
    shared line triggers invalidation messages on the CPU interconnect.

=============================================================================
5. CACHE LINE BOUNCING (a.k.a. Ping-Pong)
=============================================================================

    "Cache line bouncing" is the HFT interview term for what happens when
    two or more cores repeatedly write to the same cache line:

        Core 0 writes → line goes to M state on Core 0, I on Core 1.
        Core 1 writes → line fetched from Core 0, now M on Core 1, I on Core 0.
        Core 0 writes → line fetched from Core 1 again ... (bouncing)

    Each bounce costs ~40-80 ns (cross-core interconnect round trip).
    With millions of operations per second, this kills throughput.

    Cache line bouncing happens in THREE scenarios:
      a) FALSE SHARING: threads write to different variables on the same line.
      b) TRUE SHARING:  threads write to the SAME variable (a shared counter).
      c) LOCK CONTENTION: the lock variable itself bounces between cores.

    Detecting it:
      $ perf c2c record -a -- ./my_program
      $ perf c2c report
      Shows: which cache lines are "hot" (bouncing), which threads cause it,
      and the exact data addresses involved.

    INTERVIEW: "What is cache line bouncing?" → When multiple cores write
    to the same cache line (same or different variables), the line ping-pongs
    between cores via MESI invalidations.  Each bounce costs ~40-80 ns.
    Fix: pad data to separate cache lines (false sharing), use thread-local
    variables (true sharing), or reduce lock scope (lock contention).

=============================================================================
6. BRANCH PREDICTION AND MISPREDICTION
=============================================================================

    Modern CPUs execute ~15-20 pipeline stages.  When a branch (if/else,
    loop condition) is encountered, the CPU GUESSES which way it goes and
    starts executing speculatively.

        if (x > threshold):    # CPU predicts "taken" or "not taken"
            fast_path()        # speculatively executes while waiting for x
        else:
            slow_path()

    If the GUESS IS WRONG (misprediction):
      - Pipeline flush: ~15-20 cycles (~5 ns) of wasted work.
      - All speculative results are discarded.
      - At millions of decisions/sec, this adds up fast.

    Branch prediction accuracy:
      - Predictable patterns (always-true, alternating): >99% accurate.
      - Random/data-dependent branches: ~50% → constant mispredictions.

    WHY THIS MATTERS FOR CONCURRENCY:
      - Lock contention creates unpredictable branches (is the lock free?).
      - Work-stealing queues: "is there work?" is data-dependent.
      - Ring buffer: "is the buffer full/empty?" depends on other threads.

    Branchless techniques (cmov):
      Instead of:  if (a > b) result = a; else result = b;
      Use cmov:    result = a > b ? a : b;   // conditional move, no branch

      cmov is a single instruction that always executes both paths and
      selects the result.  No branch, no prediction, no misprediction.
      Cost: always does both sides of work, but avoids the ~15 cycle
      misprediction penalty.  Worth it when branches are unpredictable.

    In Python:
      result = a if a > b else b        # ternary, still a branch in bytecode
      result = max(a, b)                # may avoid branch depending on C impl
      sorted(data)                      # TimSort: branch-heavy but adaptive

    Measuring branch mispredictions:
      $ perf stat -e branch-misses,branches ./my_program
      Ratio > 5% means branches are hurting performance.

    INTERVIEW: "How does branch misprediction affect latency?" → Pipeline
    flush costs ~15 cycles (~5 ns).  In hot loops processing millions of
    events, mispredictions dominate latency.  Fix: branchless code (cmov),
    sorted/partitioned data, lookup tables, or profile-guided optimization.

=============================================================================
7. IMPLICATIONS FOR CONCURRENT PROGRAMMING
=============================================================================

    1. Shared mutable state on the same cache line = false sharing.
       Thread-local counters, per-thread buffers, and padding fix this.

    2. Read-mostly shared data is fast (S state, no invalidations).
       Write-heavy shared data is slow (M/I transitions on every write).

    3. Lock contention has BOTH software cost (waiting) and hardware cost
       (the lock variable itself bounces between cores in M/I state).

    4. "Embarrassingly parallel" work should keep data in per-core L1/L2
       as much as possible.  Data that fits in L1 runs ~80x faster than
       data that must come from DRAM.

    5. Sequential memory access patterns are faster than random because
       of hardware prefetching: the CPU predicts you'll need the next
       cache line and loads it in advance.

    6. Branch prediction interacts with concurrency: lock acquisition
       branches, empty-queue checks, and CAS retry loops all have
       unpredictable outcomes when contended.

    7. "Cache line bouncing" = the hardware cost of sharing.
       Even a single shared atomic counter bounces its cache line.
       Sharded counters (Day 45) avoid this by giving each core its own line.
"""

import multiprocessing
import ctypes
import time
import os
import sys
import threading


CACHE_LINE_SIZE = 64  # bytes, standard on x86/ARM


# ---------------------------------------------------------------------------
# Demo 1: Cache hierarchy latency measurement
# ---------------------------------------------------------------------------

def demo_cache_hierarchy():
    """Demonstrate the latency difference between sequential (cache-friendly)
    and random (cache-hostile) memory access patterns."""

    print("=" * 65)
    print("DEMO 1: Cache Hierarchy -- Sequential vs Random Access")
    print("=" * 65)

    sizes = [
        (32 * 1024, "32 KB (fits in L1)"),
        (256 * 1024, "256 KB (fits in L2)"),
        (8 * 1024 * 1024, "8 MB (fits in L3)"),
        (64 * 1024 * 1024, "64 MB (exceeds L3 → DRAM)"),
    ]

    for size, label in sizes:
        data = bytearray(size)

        # Sequential access
        t0 = time.perf_counter()
        for i in range(0, size, 64):
            data[i] = 1
        seq_time = time.perf_counter() - t0

        # Strided access (every 4KB -- one per page, cache-hostile)
        t0 = time.perf_counter()
        stride = 4096
        count = 0
        for i in range(0, size, stride):
            data[i] = 2
            count += 1
        stride_time = time.perf_counter() - t0

        # Normalize to ns per access
        seq_accesses = size // 64
        seq_ns = (seq_time / seq_accesses) * 1e9 if seq_accesses > 0 else 0
        stride_ns = (stride_time / count) * 1e9 if count > 0 else 0

        print(f"  {label:30s}  seq: {seq_ns:>6.1f} ns/access  "
              f"stride: {stride_ns:>6.1f} ns/access")

    print(f"""
  TAKEAWAY: As data exceeds each cache level, access latency jumps.
  Sequential access benefits from hardware prefetching; strided access
  causes more cache misses.
""")


# ---------------------------------------------------------------------------
# Demo 2: False sharing demonstration
# ---------------------------------------------------------------------------

def _worker_false_sharing(shared_array, index, iterations):
    """Increment a counter in a shared array. Adjacent indices cause
    false sharing because they're on the same cache line."""
    for _ in range(iterations):
        shared_array[index] += 1


def _worker_padded(shared_array, index, iterations):
    """Increment a counter at a padded index (separated by cache line)."""
    padded_index = index * (CACHE_LINE_SIZE // 8)  # 8 bytes per long
    for _ in range(iterations):
        shared_array[padded_index] += 1


def demo_false_sharing():
    """Show the performance difference between adjacent counters
    (false sharing) and padded counters (no false sharing)."""

    print("=" * 65)
    print("DEMO 2: False Sharing -- Adjacent vs Padded Counters")
    print("=" * 65)

    num_workers = 4
    iterations = 500_000

    # --- Adjacent counters (false sharing) ---
    shared_adjacent = multiprocessing.Array(ctypes.c_long, num_workers, lock=False)

    t0 = time.perf_counter()
    procs = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_worker_false_sharing,
            args=(shared_adjacent, i, iterations)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    adjacent_time = time.perf_counter() - t0

    # --- Padded counters (no false sharing) ---
    # Each counter separated by 64 bytes (8 longs)
    pad_factor = CACHE_LINE_SIZE // 8
    shared_padded = multiprocessing.Array(
        ctypes.c_long, num_workers * pad_factor, lock=False
    )

    t0 = time.perf_counter()
    procs = []
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_worker_padded,
            args=(shared_padded, i, iterations)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    padded_time = time.perf_counter() - t0

    print(f"  Workers: {num_workers}, Iterations: {iterations:,}")
    print(f"  Adjacent counters (false sharing): {adjacent_time:.3f}s")
    print(f"  Padded counters (no sharing):      {padded_time:.3f}s")

    if padded_time > 0:
        ratio = adjacent_time / padded_time
        print(f"  False sharing overhead: {ratio:.1f}x slower")

    print(f"""
  WHY: Adjacent counters share a 64-byte cache line.  When Core 0 writes
  counter[0] and Core 1 writes counter[1], the cache line bounces between
  cores (MESI invalidation).  Padding ensures each counter is on its own
  line -- no bouncing needed.

  Memory layout:
    Adjacent:  [c0|c1|c2|c3|........]   ← all in one cache line
    Padded:    [c0|pad...][c1|pad...][c2|pad...][c3|pad...]
               ← each in its own cache line
""")


# ---------------------------------------------------------------------------
# Demo 3: MESI protocol state transitions
# ---------------------------------------------------------------------------

def demo_mesi_protocol():
    """Walk through MESI state transitions with a textual simulation."""

    print("=" * 65)
    print("DEMO 3: MESI Protocol -- Cache Coherence State Machine")
    print("=" * 65)

    transitions = [
        ("Initial", "Core 0", "Core 1", "Action"),
        ("─" * 12, "─" * 10, "─" * 10, "─" * 40),
        ("", "I", "I", "Line not in any cache"),
        ("Read by C0", "E", "I", "C0 loads from DRAM, exclusive"),
        ("Read by C1", "S", "S", "C1 loads, both shared now"),
        ("Write by C0", "M", "I", "C0 modifies → invalidates C1"),
        ("Read by C1", "S", "S", "C1 reads → C0 writes back, both S"),
        ("Write by C1", "I", "M", "C1 modifies → invalidates C0"),
        ("Write by C0", "M", "I", "C0 modifies → invalidates C1"),
    ]

    for step, c0, c1, action in transitions:
        print(f"  {step:<12s} {c0:^10s} {c1:^10s}  {action}")

    print(f"""
  Each transition between M and I involves a message on the CPU
  interconnect (QPI/UPI on Intel, Infinity Fabric on AMD).

  Cost per invalidation: ~40-70 ns.  In a tight loop with false
  sharing, this happens millions of times per second.

  INTERVIEW QUESTION: "What is the MESI protocol?"
  ANSWER: A cache coherence protocol where each cache line is in one of
  4 states (Modified, Exclusive, Shared, Invalid).  It ensures all cores
  see a consistent view of memory by tracking ownership and sending
  invalidation messages when a core writes to a shared line.
""")


# ---------------------------------------------------------------------------
# Demo 4: Read-sharing is cheap, write-sharing is expensive
# ---------------------------------------------------------------------------

def _reader_worker(shared_val, iterations):
    """Read from shared memory without writing."""
    total = 0
    for _ in range(iterations):
        total += shared_val.value
    return total


def _writer_worker(shared_val, iterations):
    """Write to shared memory."""
    for _ in range(iterations):
        shared_val.value += 1


def demo_read_vs_write_sharing():
    """Benchmark read-only sharing (S state) vs write sharing (M/I)."""

    print("=" * 65)
    print("DEMO 4: Read-Sharing (cheap) vs Write-Sharing (expensive)")
    print("=" * 65)

    num_workers = 4
    iterations = 200_000

    # Read-only sharing
    shared_val = multiprocessing.Value(ctypes.c_long, 42, lock=False)

    t0 = time.perf_counter()
    procs = []
    for _ in range(num_workers):
        p = multiprocessing.Process(
            target=_reader_worker, args=(shared_val, iterations)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    read_time = time.perf_counter() - t0

    # Write sharing (lock=False so we time cache-line bouncing, not lock contention)
    shared_val = multiprocessing.Value(ctypes.c_long, 0, lock=False)

    t0 = time.perf_counter()
    procs = []
    for _ in range(num_workers):
        p = multiprocessing.Process(
            target=_writer_worker, args=(shared_val, iterations)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    write_time = time.perf_counter() - t0

    print(f"  Workers: {num_workers}, Iterations: {iterations:,}")
    print(f"  Read-only sharing: {read_time:.3f}s  (line stays in S state)")
    print(f"  Write sharing:     {write_time:.3f}s  (line bounces M ↔ I)")

    if read_time > 0:
        print(f"  Write/Read ratio:  {write_time / read_time:.1f}x slower")

    print(f"""
  DESIGN LESSON: Favour read-mostly shared data.  Use per-thread
  accumulators and aggregate at the end (reduce pattern) rather
  than having all threads write to a shared counter.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 4: CPU CACHES, CACHE LINES, AND FALSE SHARING")
    print("*" * 65)
    print()

    demo_cache_hierarchy()
    demo_false_sharing()
    demo_mesi_protocol()
    demo_read_vs_write_sharing()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. CACHE LINE = 64 BYTES (the unit of transfer)
       The CPU never loads a single byte.  It loads a full 64-byte
       cache line.  Two variables in the same line are coupled at
       the hardware level.

    2. FALSE SHARING KILLS PERFORMANCE
       Two threads writing to adjacent memory locations (same cache
       line) cause the line to bounce between cores via MESI
       invalidation.  Fix: pad to cache line boundaries.

    3. MESI PROTOCOL: M, E, S, I
       Modified (dirty, exclusive), Exclusive (clean, only copy),
       Shared (clean, multiple copies), Invalid (stale).
       Write to Shared line → invalidate all other copies → M state.

    4. READ-SHARING IS FREE, WRITE-SHARING IS EXPENSIVE
       Multiple cores reading the same line (S state) costs nothing.
       Multiple cores writing to the same line triggers constant
       invalidation traffic.  Design for read-heavy sharing.

    5. CACHE LINE BOUNCING = hardware cost of sharing.
       Any write to a shared cache line (same or different variable)
       triggers MESI invalidation → ~40-80 ns per bounce.
       Detect with: perf c2c (reports HITM events per cache line).

    6. BRANCH PREDICTION: CPU speculates through branches.
       Misprediction = pipeline flush = ~15 cycles (~5 ns).
       Lock acquisition, CAS retries, and empty-queue checks are
       unpredictable branches. Fix: branchless code (cmov), sorted data.

    7. CACHE-FRIENDLY = SEQUENTIAL + SMALL
       Sequential access uses hardware prefetching.  Data that fits
       in L1 (32 KB) runs ~80x faster than data in DRAM.

    8. INTERVIEW-CRITICAL NUMBERS
       L1: ~1 ns, L2: ~5 ns, L3: ~15 ns, DRAM: ~80 ns.
       Cache line: 64 bytes.  False sharing: 10-100x slowdown.
       Branch misprediction: ~15 cycles.  Cache line bounce: ~40-80 ns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ulrich Drepper — 'What Every Programmer Should Know About Memory' — the
#   cache hierarchy and coherency in depth —
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - Martin Thompson — 'False Sharing' — why independent variables on one cache
#   line silently serialize threads —
#   https://mechanical-sympathy.blogspot.com/2011/07/false-sharing.html
# =============================================================================
