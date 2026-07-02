"""
Exercise -- Bonus 08: NVMe & Storage Performance
==================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_08.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary architectural advantage of NVMe over SATA/AHCI
    that enables near-linear scaling with CPU cores?
    A) NVMe uses a faster serial bus than SATA
    B) NVMe supports up to 65,535 submission/completion queue pairs,
       allowing per-core queues with no locking
    C) NVMe drives have faster NAND flash cells than SATA drives
    D) NVMe uses a simpler command set that requires fewer CPU cycles

Q2: Why does SPDK (Storage Performance Development Kit) achieve lower
    per-I/O latency than the kernel NVMe driver?
    A) SPDK uses a proprietary NVMe protocol extension that is faster
    B) SPDK compresses data before writing to reduce transfer time
    C) SPDK bypasses the kernel entirely, maps device registers to
       userspace, and uses poll-mode instead of interrupts (~2us vs ~10us)
    D) SPDK batches all I/O into large sequential writes internally

Q3: What is the approximate latency ratio between DRAM access and an
    NVMe SSD random read?
    A) DRAM is about 2x faster than NVMe
    B) DRAM is about 10x faster than NVMe
    C) DRAM is about 100x faster than NVMe (100ns vs ~10us)
    D) DRAM is about 10,000x faster than NVMe

Q4: In HFT trade logging, what is the primary benefit of using O_DIRECT
    (bypassing the kernel page cache) when writing trade records?
    A) O_DIRECT makes writes faster by using DMA transfers
    B) O_DIRECT provides deterministic write latency by avoiding
       page cache eviction storms and writeback scheduling jitter
    C) O_DIRECT allows writing to multiple drives simultaneously
    D) O_DIRECT compresses data automatically before writing

Q5: How does write amplification on SSDs impact tail latency for
    latency-sensitive applications?
    A) Write amplification has no impact on read latency
    B) Write amplification only affects sequential write throughput
    C) Garbage collection triggered by write amplification causes
       unpredictable pauses (100us-10ms), inflating p99/p999 latency
    D) Write amplification improves tail latency by spreading writes
       across more NAND cells

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  NVMe supports up to 65,535 I/O queue pairs (one submission queue +
        one completion queue per pair). Each CPU core gets its own queue
        pair, eliminating lock contention. SATA/AHCI has a single command
        queue with depth 32, requiring a global lock. NVMe doorbells are
        per-queue MMIO registers, and each queue can have its own MSI-X
        interrupt vector for direct core-to-core completion notification.

Q2 = C  SPDK moves the NVMe driver into userspace via VFIO/UIO, mapping
        PCIe BAR registers directly into the application's address space.
        It replaces interrupt-driven completion with a poll-mode loop that
        busy-spins on the completion queue. This eliminates: (1) syscall
        overhead (~1us), (2) context switch cost (~2-5us), (3) interrupt
        handling latency (~1-3us). The result is ~2us per I/O vs ~10us
        through the kernel path. The tradeoff is dedicating CPU cores to
        polling, which is acceptable when storage performance is critical.

Q3 = C  DRAM random access is ~100ns. NVMe SSD random 4KB read is ~10us
        (10,000ns). That is roughly a 100x difference. This gap is why
        caching strategies matter enormously -- a cache miss that hits
        NVMe instead of DRAM costs two orders of magnitude more. For
        reference, the full storage latency ladder:
        Register ~0.3ns, L1 ~1ns, L2 ~3ns, L3 ~10ns, DRAM ~100ns,
        PMEM ~300ns, NVMe ~10us, SATA SSD ~100us, HDD ~10ms.

Q4 = B  O_DIRECT bypasses the kernel page cache, sending I/O directly to
        the device. For HFT trade logging, the key benefit is latency
        determinism, not raw throughput. The page cache introduces jitter
        from: (1) dirty page writeback storms when the cache fills,
        (2) page reclamation under memory pressure, (3) background pdflush
        scheduling. With O_DIRECT, each write goes straight to the NVMe
        controller with predictable latency. The tradeoff is that the
        application must manage its own buffering and alignment (typically
        512-byte or 4KB aligned buffers).

Q5 = C  Write amplification occurs when the SSD's flash translation layer
        must read, erase, and rewrite entire NAND blocks (256KB-4MB) to
        reclaim space for new writes. This garbage collection (GC) process
        competes with foreground I/O for the flash channel bandwidth and
        internal controller resources. During GC, read latency can spike
        from ~10us to 100us-10ms, creating tail latency outliers at p99
        and p999. Over-provisioning (leaving 10-28% of capacity unused)
        reduces GC frequency and severity. Enterprise NVMe drives use
        larger over-provisioning and deterministic GC scheduling.
"""

import os
import sys
import time
import random
import array
import struct
import math
import collections
import tempfile
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Sequential vs Random I/O Benchmark
# =============================================================================
def exercise_1():
    """
    TODO: Write a test file and measure sequential read vs random read
    throughput to demonstrate the I/O access pattern performance gap.

    Steps:
        1. Create a temporary file of 8 MB filled with random bytes.
           Use os.urandom() to generate data in 4 KB blocks (2048 blocks).

        2. Sequential read benchmark:
           - Open the file with os.open() using O_RDONLY.
           - Read the entire file sequentially in 4 KB blocks.
           - Time the operation (5 trials, report median).

        3. Random read benchmark:
           - Open the file with os.open() using O_RDONLY.
           - Generate 2048 random block-aligned offsets within the file.
           - Use os.lseek() + os.read() to read 4 KB at each random offset.
           - Time the operation (5 trials, report median).

        4. Clean up the temporary file.

    Return: {
        "file_size_mb": 8,
        "block_size": 4096,
        "num_blocks": 2048,
        "sequential_ms": float,     # median time in ms
        "random_ms": float,         # median time in ms
        "seq_throughput_mbps": float,
        "rand_throughput_mbps": float,
        "speedup": float,           # sequential throughput / random throughput
    }

    NOTE: On modern NVMe SSDs, the ratio may be modest since random 4K
    reads are fast. On HDDs, expect 100x+ difference. On SSDs cached by
    the OS page cache, both may be very fast. The exercise demonstrates
    the measurement methodology.
    """
    pass


# =============================================================================
# EXERCISE 2: fsync Latency Measurement with Batching
# =============================================================================
def exercise_2():
    """
    TODO: Measure per-fsync cost and show how batching N writes per fsync
    amortizes the durability overhead.

    fsync() forces the OS to flush all modified data and metadata for a
    file descriptor to the storage device. This is critical for durability
    (e.g., trade logs) but expensive (~50-200us on NVMe, ~1-5ms on SATA).

    Steps:
        1. Create a temporary file.

        2. Measure per-write fsync cost (fsync after every write):
           - Write 500 records of 128 bytes each.
           - Call os.fsync() after each write.
           - Record individual fsync latencies in a list.

        3. Measure batched fsync cost for batch sizes [1, 5, 10, 50, 100]:
           - Write 500 records of 128 bytes each.
           - Call os.fsync() every N writes.
           - Record the total time and compute amortized per-write cost.

        4. Compute latency percentiles (p50, p99, p999) from the
           per-fsync measurements in step 2.

        5. Clean up the temporary file.

    Return: {
        "num_records": 500,
        "record_size": 128,
        "p50_fsync_us": float,      # median fsync latency in microseconds
        "p99_fsync_us": float,
        "p999_fsync_us": float,
        "amortized_costs": {
            1:   float,  # amortized per-write cost in us (batch=1, same as p50)
            5:   float,
            10:  float,
            50:  float,
            100: float,
        },
    }
    """
    pass


# =============================================================================
# EXERCISE 3: NVMe Queue Simulator
# =============================================================================
def exercise_3():
    """
    TODO: Implement a simulator for NVMe submission/completion queue pairs
    that demonstrates per-core queue isolation and doorbell-driven I/O.

    NVMe Architecture (simplified):
        - Each queue pair has a Submission Queue (SQ) and Completion Queue (CQ).
        - Host writes commands to SQ tail, rings SQ doorbell (MMIO write).
        - Controller reads commands from SQ, processes them, writes
          completions to CQ tail, sends MSI-X interrupt.
        - Host reads completions from CQ head, rings CQ doorbell.

    Implement these classes/functions:

        class NVMeCommand:
            Fields: cmd_id (int), opcode (str: "read"/"write"),
                    lba (int), num_blocks (int), submit_time (float)

        class NVMeCompletion:
            Fields: cmd_id (int), status (int: 0=success),
                    completion_time (float), latency_us (float)

        class NVMeQueuePair:
            __init__(self, qid, sq_depth=64, cq_depth=64):
                Initialize SQ and CQ as lists, doorbell counters, stats.

            submit_command(self, cmd) -> bool:
                Add command to SQ if not full. Increment SQ tail doorbell.
                Return True if submitted, False if queue full.

            controller_process(self, latency_us=10.0):
                Process all pending commands in SQ:
                - Remove from SQ head.
                - Create completion with simulated latency.
                - Add to CQ.
                Use time.perf_counter() for timing, but add the simulated
                latency_us offset to completion_time.

            host_reap(self) -> list[NVMeCompletion]:
                Read all completions from CQ, increment CQ head doorbell.
                Return list of completions.

            get_stats(self) -> dict:
                Return {"qid": int, "submitted": int, "completed": int,
                        "sq_doorbell_rings": int, "cq_doorbell_rings": int}

    Main simulation:
        1. Create 4 queue pairs (simulating 4 CPU cores).
        2. Generate 1000 random I/O commands (mix of read/write).
        3. Distribute commands round-robin across queue pairs.
        4. Process all queues.
        5. Reap all completions.

    Return: {
        "num_queues": 4,
        "total_commands": 1000,
        "per_queue_stats": [stats_dict_for_each_queue],
        "total_completions": int,
        "total_doorbell_rings": int,  # sum of all SQ + CQ doorbell rings
    }
    """
    pass


# =============================================================================
# EXERCISE 4: Storage Latency Ladder Visualization
# =============================================================================
def exercise_4():
    """
    TODO: Build a data structure representing the full storage latency
    ladder from CPU registers to HDD, compute relative scales, and
    format a visual display. Then calculate practical throughput impact.

    Latency tiers (use these exact values):
        "register":  0.3    (nanoseconds)
        "L1_cache":  1.0
        "L2_cache":  3.0
        "L3_cache":  10.0
        "DRAM":      100.0
        "PMEM":      300.0
        "NVMe_SSD":  10_000.0    (10 us)
        "SATA_SSD":  100_000.0   (100 us)
        "HDD":       10_000_000.0  (10 ms)

    Steps:
        1. Store the tiers in an OrderedDict or list of tuples preserving
           the order above.

        2. Compute relative latency vs DRAM for each tier:
           relative = tier_ns / dram_ns

        3. Format a log-scale ASCII bar chart. For each tier, display:
           - Name (left-aligned, 12 chars)
           - Absolute latency (right-aligned with unit: ns/us/ms)
           - Relative to DRAM (e.g., "0.003x", "1.0x", "100x")
           - A bar of '#' characters proportional to log10(latency_ns).
             Scale: 1 '#' per 0.5 of log10 value (so 0.3ns -> ~-1 -> 0 chars,
             100ns -> 2 -> 4 chars, 10ms -> 7 -> 14 chars).
             Minimum 1 '#' for all tiers.

        4. Compute trade logging throughput impact:
           For a system that must persist each trade to storage (1 write
           per trade, 256-byte record), compute max trades/sec achievable
           at each storage tier:
               trades_per_sec = 1_000_000_000 / tier_ns
           (This assumes fully serialized, one-at-a-time writes. Real
           systems use batching and pipelining to exceed this.)

    Return: {
        "tiers": {name: latency_ns for each tier},
        "relative_to_dram": {name: ratio for each tier},
        "max_serial_trades_per_sec": {name: float for each tier},
        "display_lines": [str],  # the formatted ASCII chart lines
    }
    """
    pass


# =====================================================================
# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================
# =====================================================================


def solution_1():
    """Sequential vs random I/O benchmark."""
    FILE_SIZE = 8 * 1024 * 1024  # 8 MB
    BLOCK_SIZE = 4096
    NUM_BLOCKS = FILE_SIZE // BLOCK_SIZE

    # Step 1: Create test file
    tmpdir = tempfile.gettempdir()
    test_path = os.path.join(tmpdir, "nvme_bench_test.dat")

    # Write test data
    fd = os.open(test_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        for _ in range(NUM_BLOCKS):
            os.write(fd, os.urandom(BLOCK_SIZE))
    finally:
        os.close(fd)

    # Step 2: Sequential read benchmark
    def sequential_read():
        fd = os.open(test_path, os.O_RDONLY)
        try:
            for _ in range(NUM_BLOCKS):
                data = os.read(fd, BLOCK_SIZE)
                if len(data) == 0:
                    break
        finally:
            os.close(fd)

    # Step 3: Random read benchmark
    random.seed(42)
    random_offsets = [random.randint(0, NUM_BLOCKS - 1) * BLOCK_SIZE
                      for _ in range(NUM_BLOCKS)]

    def random_read():
        fd = os.open(test_path, os.O_RDONLY)
        try:
            for offset in random_offsets:
                os.lseek(fd, offset, os.SEEK_SET)
                os.read(fd, BLOCK_SIZE)
        finally:
            os.close(fd)

    def median_time(func, trials=5, warmup=2):
        for _ in range(warmup):
            func()
        times = []
        for _ in range(trials):
            t0 = time.perf_counter_ns()
            func()
            t1 = time.perf_counter_ns()
            times.append((t1 - t0) / 1_000_000)  # ms
        return sorted(times)[trials // 2]

    seq_ms = median_time(sequential_read)
    rand_ms = median_time(random_read)

    file_mb = FILE_SIZE / (1024 * 1024)
    seq_mbps = (file_mb / seq_ms) * 1000 if seq_ms > 0 else float("inf")
    rand_mbps = (file_mb / rand_ms) * 1000 if rand_ms > 0 else float("inf")
    speedup = seq_mbps / rand_mbps if rand_mbps > 0 else float("inf")

    # Step 4: Clean up
    os.unlink(test_path)

    result = {
        "file_size_mb": 8,
        "block_size": BLOCK_SIZE,
        "num_blocks": NUM_BLOCKS,
        "sequential_ms": round(seq_ms, 2),
        "random_ms": round(rand_ms, 2),
        "seq_throughput_mbps": round(seq_mbps, 1),
        "rand_throughput_mbps": round(rand_mbps, 1),
        "speedup": round(speedup, 2),
    }

    print("  Sequential vs Random I/O Benchmark:")
    print(f"    File size:           {file_mb:.0f} MB ({NUM_BLOCKS} x {BLOCK_SIZE} blocks)")
    print(f"    Sequential read:     {seq_ms:>10.2f} ms  ({seq_mbps:>8.1f} MB/s)")
    print(f"    Random read:         {rand_ms:>10.2f} ms  ({rand_mbps:>8.1f} MB/s)")
    print(f"    Seq/Rand throughput: {speedup:>10.2f}x")
    print()
    print("    Why the difference:")
    print("    - Sequential: prefetcher active, full cache line utilization,")
    print("      NVMe controller read-ahead fills internal DRAM buffer.")
    print("    - Random: each 4K read may cross NAND page boundaries,")
    print("      no prefetch benefit, FTL lookup per access.")
    print("    - On NVMe SSD: expect ~2-5x (small file cached in DRAM)")
    print("    - On HDD: expect ~100-500x (mechanical seek dominates)")
    print("    - On page-cached data: both near-identical (DRAM speed)")

    return result


def solution_2():
    """fsync latency measurement with batching amortization."""
    NUM_RECORDS = 500
    RECORD_SIZE = 128
    record_data = os.urandom(RECORD_SIZE)

    tmpdir = tempfile.gettempdir()
    test_path = os.path.join(tmpdir, "fsync_bench_test.dat")

    # Step 2: Measure per-write fsync cost
    fsync_latencies_ns = []
    fd = os.open(test_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        for _ in range(NUM_RECORDS):
            os.write(fd, record_data)
            t0 = time.perf_counter_ns()
            os.fsync(fd)
            t1 = time.perf_counter_ns()
            fsync_latencies_ns.append(t1 - t0)
    finally:
        os.close(fd)

    # Step 4: Compute percentiles
    sorted_latencies = sorted(fsync_latencies_ns)
    n = len(sorted_latencies)

    def percentile(sorted_data, p):
        idx = int(len(sorted_data) * p / 100.0)
        idx = min(idx, len(sorted_data) - 1)
        return sorted_data[idx] / 1000.0  # ns -> us

    p50 = percentile(sorted_latencies, 50)
    p99 = percentile(sorted_latencies, 99)
    p999 = percentile(sorted_latencies, 99.9)

    # Step 3: Measure batched fsync cost
    batch_sizes = [1, 5, 10, 50, 100]
    amortized_costs = {}

    for batch_size in batch_sizes:
        os.unlink(test_path) if os.path.exists(test_path) else None
        fd = os.open(test_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        total_ns = 0
        try:
            for i in range(NUM_RECORDS):
                os.write(fd, record_data)
                if (i + 1) % batch_size == 0:
                    t0 = time.perf_counter_ns()
                    os.fsync(fd)
                    t1 = time.perf_counter_ns()
                    total_ns += (t1 - t0)
            # Final fsync for any remaining writes
            if NUM_RECORDS % batch_size != 0:
                t0 = time.perf_counter_ns()
                os.fsync(fd)
                t1 = time.perf_counter_ns()
                total_ns += (t1 - t0)
        finally:
            os.close(fd)

        amortized_us = (total_ns / NUM_RECORDS) / 1000.0  # per-write in us
        amortized_costs[batch_size] = round(amortized_us, 2)

    # Clean up
    if os.path.exists(test_path):
        os.unlink(test_path)

    result = {
        "num_records": NUM_RECORDS,
        "record_size": RECORD_SIZE,
        "p50_fsync_us": round(p50, 2),
        "p99_fsync_us": round(p99, 2),
        "p999_fsync_us": round(p999, 2),
        "amortized_costs": amortized_costs,
    }

    print("  fsync Latency Measurement:")
    print(f"    Records: {NUM_RECORDS}, Record size: {RECORD_SIZE} bytes")
    print(f"    Per-fsync latency:")
    print(f"      p50:  {p50:>10.2f} us")
    print(f"      p99:  {p99:>10.2f} us")
    print(f"      p999: {p999:>10.2f} us")
    print()
    print(f"    Batched fsync amortized cost (per-write):")
    print(f"    {'Batch Size':>12} {'Amortized (us)':>16} {'vs Batch=1':>12}")
    print(f"    {'-'*12} {'-'*16} {'-'*12}")
    base = amortized_costs[1]
    for bs in batch_sizes:
        cost = amortized_costs[bs]
        ratio = base / cost if cost > 0 else float("inf")
        print(f"    {bs:>12} {cost:>16.2f} {ratio:>11.1f}x")
    print()
    print("    HFT implication: at batch=1, fsync dominates write cost.")
    print("    Batching 10-50 writes per fsync reduces amortized cost by")
    print("    10-50x while bounding worst-case data loss to N records.")
    print("    A typical HFT system batches per ~100us window, accumulating")
    print("    all trades within that window before a single fsync.")

    return result


def solution_3():
    """NVMe queue pair simulator with per-core distribution."""

    class NVMeCommand:
        """Represents an NVMe submission queue entry."""
        __slots__ = ("cmd_id", "opcode", "lba", "num_blocks", "submit_time")

        def __init__(self, cmd_id, opcode, lba, num_blocks):
            self.cmd_id = cmd_id
            self.opcode = opcode
            self.lba = lba
            self.num_blocks = num_blocks
            self.submit_time = time.perf_counter()

    class NVMeCompletion:
        """Represents an NVMe completion queue entry."""
        __slots__ = ("cmd_id", "status", "completion_time", "latency_us")

        def __init__(self, cmd_id, status, completion_time, latency_us):
            self.cmd_id = cmd_id
            self.status = status
            self.completion_time = completion_time
            self.latency_us = latency_us

    class NVMeQueuePair:
        """Simulates an NVMe Submission Queue / Completion Queue pair."""

        def __init__(self, qid, sq_depth=64, cq_depth=64):
            self.qid = qid
            self.sq_depth = sq_depth
            self.cq_depth = cq_depth
            self.sq = []  # Submission queue
            self.cq = []  # Completion queue
            self.sq_tail_doorbell = 0
            self.cq_head_doorbell = 0
            self.total_submitted = 0
            self.total_completed = 0
            self.sq_doorbell_rings = 0
            self.cq_doorbell_rings = 0

        def submit_command(self, cmd):
            """Submit a command to the SQ. Returns True if accepted."""
            if len(self.sq) >= self.sq_depth:
                return False  # Queue full
            self.sq.append(cmd)
            self.sq_tail_doorbell += 1
            self.sq_doorbell_rings += 1
            self.total_submitted += 1
            return True

        def controller_process(self, latency_us=10.0):
            """Controller processes all pending SQ entries, writes to CQ."""
            while self.sq:
                cmd = self.sq.pop(0)  # Process from head (FIFO)
                now = time.perf_counter()
                # Simulate processing latency
                simulated_latency = latency_us + random.uniform(0, latency_us * 0.2)
                completion = NVMeCompletion(
                    cmd_id=cmd.cmd_id,
                    status=0,  # Success
                    completion_time=now,
                    latency_us=simulated_latency,
                )
                self.cq.append(completion)

        def host_reap(self):
            """Host reads all completions from CQ. Returns list."""
            completions = list(self.cq)
            self.cq.clear()
            if completions:
                self.cq_head_doorbell += len(completions)
                self.cq_doorbell_rings += 1  # One doorbell ring per reap batch
            self.total_completed += len(completions)
            return completions

        def get_stats(self):
            """Return queue pair statistics."""
            return {
                "qid": self.qid,
                "submitted": self.total_submitted,
                "completed": self.total_completed,
                "sq_doorbell_rings": self.sq_doorbell_rings,
                "cq_doorbell_rings": self.cq_doorbell_rings,
            }

    # Main simulation
    NUM_QUEUES = 4
    TOTAL_COMMANDS = 1000
    random.seed(42)

    # Step 1: Create queue pairs (one per simulated core)
    queue_pairs = [NVMeQueuePair(qid=i) for i in range(NUM_QUEUES)]

    # Step 2: Generate I/O commands
    commands = []
    for i in range(TOTAL_COMMANDS):
        opcode = "read" if random.random() < 0.7 else "write"
        lba = random.randint(0, 1_000_000)
        num_blocks = random.choice([1, 2, 4, 8])
        commands.append(NVMeCommand(cmd_id=i, opcode=opcode,
                                     lba=lba, num_blocks=num_blocks))

    # Step 3: Distribute round-robin across queue pairs
    all_completions = []
    for i, cmd in enumerate(commands):
        qp = queue_pairs[i % NUM_QUEUES]
        success = qp.submit_command(cmd)
        if not success:
            # Queue full -- process and retry
            qp.controller_process(latency_us=10.0)
            all_completions.extend(qp.host_reap())
            qp.submit_command(cmd)

    # Step 4: Process all queues
    for qp in queue_pairs:
        qp.controller_process(latency_us=10.0)

    # Step 5: Reap remaining completions
    for qp in queue_pairs:
        completions = qp.host_reap()
        all_completions.extend(completions)

    per_queue_stats = [qp.get_stats() for qp in queue_pairs]
    total_doorbell_rings = sum(
        s["sq_doorbell_rings"] + s["cq_doorbell_rings"]
        for s in per_queue_stats
    )

    result = {
        "num_queues": NUM_QUEUES,
        "total_commands": TOTAL_COMMANDS,
        "per_queue_stats": per_queue_stats,
        "total_completions": len(all_completions),
        "total_doorbell_rings": total_doorbell_rings,
    }

    print("  NVMe Queue Pair Simulator:")
    print(f"    Queue pairs (cores):  {NUM_QUEUES}")
    print(f"    Total commands:       {TOTAL_COMMANDS}")
    print(f"    Total completions:    {len(all_completions)}")
    print(f"    Total doorbell rings: {total_doorbell_rings}")
    print()
    print(f"    {'QID':>4} {'Submitted':>10} {'Completed':>10} "
          f"{'SQ Doorbells':>13} {'CQ Doorbells':>13}")
    print(f"    {'-'*4} {'-'*10} {'-'*10} {'-'*13} {'-'*13}")
    for s in per_queue_stats:
        print(f"    {s['qid']:>4} {s['submitted']:>10} {s['completed']:>10} "
              f"{s['sq_doorbell_rings']:>13} {s['cq_doorbell_rings']:>13}")
    print()
    print("    NVMe vs SATA/AHCI comparison:")
    print(f"    NVMe:  {NUM_QUEUES} independent queues, 0 lock contentions")
    print(f"    SATA:  1 queue (depth 32), {TOTAL_COMMANDS} lock acquisitions needed")
    print()
    print("    Key insight: with per-core queues, each CPU core submits")
    print("    I/O without touching any shared data structure. The doorbell")
    print("    is a per-queue MMIO register write -- no cache line bouncing.")
    print("    SATA's single queue forces all cores through one lock,")
    print("    creating serialization and cache coherence traffic.")

    return result


def solution_4():
    """Storage latency ladder visualization with throughput impact."""

    # Step 1: Define tiers (preserving order)
    tiers = collections.OrderedDict([
        ("register",  0.3),
        ("L1_cache",  1.0),
        ("L2_cache",  3.0),
        ("L3_cache",  10.0),
        ("DRAM",      100.0),
        ("PMEM",      300.0),
        ("NVMe_SSD",  10_000.0),
        ("SATA_SSD",  100_000.0),
        ("HDD",       10_000_000.0),
    ])

    dram_ns = tiers["DRAM"]

    # Step 2: Compute relative to DRAM
    relative_to_dram = {}
    for name, ns in tiers.items():
        relative_to_dram[name] = ns / dram_ns

    # Step 3: Format log-scale ASCII bar chart
    def format_latency(ns):
        """Format latency with appropriate unit."""
        if ns < 1000:
            return f"{ns:>8.1f} ns"
        elif ns < 1_000_000:
            return f"{ns / 1000:>8.1f} us"
        else:
            return f"{ns / 1_000_000:>8.1f} ms"

    display_lines = []
    header = (f"  {'Tier':<12} {'Latency':>11}  {'vs DRAM':>8}  "
              f"{'Trades/s':>14}  Bar (log scale)")
    display_lines.append(header)
    display_lines.append("  " + "-" * 75)

    for name, ns in tiers.items():
        rel = relative_to_dram[name]
        # Log-scale bar: 1 '#' per 0.5 of log10(ns)
        log_val = math.log10(ns) if ns > 0 else 0
        bar_len = max(1, int(log_val / 0.5))
        bar = "#" * bar_len

        # Relative string
        if rel < 1.0:
            rel_str = f"{rel:.3f}x"
        elif rel < 10.0:
            rel_str = f"{rel:.1f}x"
        else:
            rel_str = f"{rel:.0f}x"

        lat_str = format_latency(ns)

        # Trades per second (serialized)
        trades_per_sec = 1_000_000_000.0 / ns
        if trades_per_sec >= 1_000_000:
            tps_str = f"{trades_per_sec / 1_000_000:.0f}M"
        elif trades_per_sec >= 1_000:
            tps_str = f"{trades_per_sec / 1_000:.0f}K"
        else:
            tps_str = f"{trades_per_sec:.0f}"

        line = f"  {name:<12} {lat_str}  {rel_str:>8}  {tps_str:>14}  {bar}"
        display_lines.append(line)

    # Step 4: Compute max serial trades/sec
    max_serial_trades = {}
    for name, ns in tiers.items():
        max_serial_trades[name] = 1_000_000_000.0 / ns

    result = {
        "tiers": dict(tiers),
        "relative_to_dram": relative_to_dram,
        "max_serial_trades_per_sec": max_serial_trades,
        "display_lines": display_lines,
    }

    print("  Storage Latency Ladder:")
    print()
    for line in display_lines:
        print(line)

    print()
    print("  Key observations:")
    print("  - DRAM to NVMe is a 100x jump: the biggest cliff in the ladder.")
    print("    This is why caching is the single most important optimization.")
    print("  - PMEM (Intel Optane DC) at 300ns fills the gap between DRAM")
    print("    and NVMe. Byte-addressable via DAX, no page cache needed.")
    print("  - HDD is 100,000x slower than DRAM. A single HDD seek costs")
    print("    the same as 100,000 DRAM accesses -- this is why databases")
    print("    use B-trees (minimize seeks) not binary trees (random access).")
    print()
    print("  HFT practical impact:")
    print("  - At DRAM speed: 10M trades/sec logging (in-memory ring buffer)")
    print("  - At NVMe speed: 100K trades/sec serialized (with fsync)")
    print("  - Real systems batch 100-1000 trades per fsync, achieving")
    print("    effective rates of 1-10M trades/sec with NVMe persistence.")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 08: NVMe & STORAGE PERFORMANCE")
    print("=" * 60)

    print("\n--- Solution 1: Sequential vs Random I/O ---")
    solution_1()

    print("\n--- Solution 2: fsync Latency with Batching ---")
    solution_2()

    print("\n--- Solution 3: NVMe Queue Simulator ---")
    solution_3()

    print("\n--- Solution 4: Storage Latency Ladder ---")
    solution_4()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
