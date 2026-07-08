#!/usr/bin/env python3
"""
==============================================================================
BONUS 08 - NVMe & STORAGE PERFORMANCE FOR HIGH-FREQUENCY TRADING
==============================================================================

NVMe (Non-Volatile Memory Express) is the storage protocol designed for
flash and next-generation solid-state drives. Unlike legacy SATA/SAS, NVMe
was built from the ground up for parallelism, low latency, and direct
CPU-to-storage communication over PCIe. For HFT systems, understanding NVMe
architecture is critical -- trade logging, market data persistence, and
replay from disk all depend on storage performance.

Topics Covered:
    - NVMe submission/completion queue architecture
    - NVMe vs SATA/SAS comparison
    - SPDK (Storage Performance Development Kit) -- kernel bypass for storage
    - Persistent Memory (PMEM) and CXL-attached memory
    - The storage latency ladder from registers to HDD
    - HFT storage concerns: trade logging, O_DIRECT, fsync, write amplification

==============================================================================
SECTION 1: NVMe ARCHITECTURE -- SUBMISSION & COMPLETION QUEUES
==============================================================================

NVMe uses a command-based model with paired submission and completion
queues -- the same pattern as io_uring! This is no coincidence: io_uring
was inspired by NVMe's queue architecture.

    HOST (CPU / Application)                  NVMe CONTROLLER (SSD)
    ========================                  =====================

    Admin Queue Pair (QID 0)                  Admin Queue Processing
    +---------------------------+             +---------------------------+
    | Admin Submission Queue    | --------->  | Controller processes      |
    | (create I/O queues,       |  PCIe MMIO  | admin commands            |
    |  identify, set features)  |             |                           |
    +---------------------------+             +---------------------------+
    | Admin Completion Queue    | <---------  | Returns admin results     |
    +---------------------------+  MSI-X IRQ  +---------------------------+

    I/O Queue Pair 1 (Core 0)                 I/O Processing Engine 1
    +---------------------------+             +---------------------------+
    | I/O Submission Queue 1    | --------->  | Controller reads SQ       |
    |  [cmd][cmd][cmd][cmd]     |  Doorbell   | Executes read/write       |
    |  Host writes commands     |  Register   | to NAND flash             |
    +---------------------------+             +---------------------------+
    | I/O Completion Queue 1    | <---------  | Posts completion entry     |
    +---------------------------+  MSI-X #1   +---------------------------+

    I/O Queue Pair 2 (Core 1)                 I/O Processing Engine 2
    +---------------------------+             +---------------------------+
    | I/O Submission Queue 2    | --------->  | Controller reads SQ       |
    |  [cmd][cmd][cmd][cmd]     |  Doorbell   | Executes read/write       |
    +---------------------------+  Register   +---------------------------+
    | I/O Completion Queue 2    | <---------  | Posts completion entry     |
    +---------------------------+  MSI-X #2   +---------------------------+

    ... up to 65,535 I/O queue pairs!

  COMMAND FLOW:
  =============
    1. Host writes command to Submission Queue (SQ) tail
    2. Host writes new tail to Doorbell Register (MMIO write to PCIe BAR)
    3. Controller fetches command via PCIe DMA read
    4. Controller executes I/O (read/write to NAND flash)
    5. Controller writes completion entry to Completion Queue (CQ)
    6. Controller sends MSI-X interrupt to the specific CPU core
    7. Host reads CQ entry, processes result
    8. Host writes new CQ head to Doorbell Register (ACK)

  KEY DESIGN POINTS:
  - Each CPU core gets its own queue pair -> no locking between cores
  - MSI-X delivers interrupts to the correct core -> no IPI overhead
  - Up to 64K queues with 64K entries each -> massive parallelism
  - Doorbell registers are memory-mapped -> just a store instruction

==============================================================================
SECTION 2: NVMe vs SATA/SAS -- WHY NVMe WINS
==============================================================================

    +-------------------+---------------------------+---------------------------+
    | Feature           | SATA (AHCI)               | NVMe (PCIe)               |
    +-------------------+---------------------------+---------------------------+
    | Interface         | SATA controller (AHCI)    | Direct PCIe bus           |
    |                   | Extra hop through chipset  | CPU <-> SSD directly      |
    +-------------------+---------------------------+---------------------------+
    | Queue Depth       | 1 queue, 32 entries (NCQ)  | 65,535 queues x 65,536   |
    |                   |                           | entries each               |
    +-------------------+---------------------------+---------------------------+
    | Parallelism       | Single command queue       | Per-core queue pairs      |
    |                   | Contention under load     | Lock-free per core        |
    +-------------------+---------------------------+---------------------------+
    | Interrupts        | Single interrupt line      | MSI-X per queue/core      |
    |                   | (shared, requires routing) | (direct, no sharing)      |
    +-------------------+---------------------------+---------------------------+
    | Protocol Overhead | ~6,000 CPU cycles/IO       | ~2,500 CPU cycles/IO      |
    |                   | (AHCI register reads)     | (streamlined commands)    |
    +-------------------+---------------------------+---------------------------+
    | Max Bandwidth     | ~600 MB/s (SATA III)       | ~7,000+ MB/s (PCIe 4.0)  |
    |                   |                           | ~14,000 MB/s (PCIe 5.0)  |
    +-------------------+---------------------------+---------------------------+
    | IOPS              | ~100K (limited by NCQ 32)  | ~1M+ (enterprise NVMe)   |
    +-------------------+---------------------------+---------------------------+
    | Latency           | ~100 us                    | ~10 us (flash) + ~2 us   |
    |                   |                           | protocol overhead         |
    +-------------------+---------------------------+---------------------------+

    Architecture Comparison:

    SATA Path (many hops):
    CPU -> Memory Controller -> PCH/Chipset -> SATA Controller -> AHCI -> SSD
          ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
                    All of these add latency!

    NVMe Path (direct):
    CPU -> PCIe Root Complex -> NVMe SSD
          ~~~~~~~~~~~~~~~~~~~~
            Minimal hops!

==============================================================================
SECTION 3: SPDK -- KERNEL BYPASS FOR STORAGE
==============================================================================

    SPDK (Storage Performance Development Kit) does for storage what DPDK
    does for networking: it moves the NVMe driver entirely into userspace,
    eliminating kernel involvement on the I/O path.

    TRADITIONAL KERNEL NVMe DRIVER:        SPDK USERSPACE NVMe DRIVER:
    ==============================         ==============================

    +-------------------+                  +-------------------+
    | Application       |                  | Application       |
    +-------------------+                  |   + SPDK Library  |
    | libc (syscalls)   |                  |   + NVMe Driver   |
    +-------------------+                  |   + Memory Mgmt   |
           |                               +-------------------+
           | read()/write()                        |
           | context switch!                       | Direct MMIO
           v                                       | (no syscall!)
    +-------------------+                          v
    | VFS Layer         |                  +-------------------+
    +-------------------+                  | NVMe Device       |
    | Filesystem (ext4) |                  | (bound to UIO or  |
    +-------------------+                  |  VFIO driver)     |
    | Block Layer       |                  +-------------------+
    +-------------------+
    | NVMe Driver       |                  Advantages:
    +-------------------+                  - Zero context switches
    | NVMe Device       |                  - Zero interrupt overhead
    +-------------------+                    (polls CQ instead)
                                           - Zero kernel lock contention
    Overhead per I/O:                      - Predictable latency
    - 2 context switches                   - ~2us per I/O (vs ~10us)
    - Interrupt handling
    - VFS + filesystem                     Tradeoffs:
    - Block layer scheduling               - Device exclusively owned
    - ~10-20us per I/O                     - No filesystem (raw block)
                                           - Burns CPU core (polling)
                                           - Complex memory management

    SPDK Key Concepts:
    1. Device Unbinding: NVMe device unbound from kernel driver,
       bound to UIO or VFIO for userspace access
    2. Polling: Instead of interrupts, SPDK polls completion queues
       in a tight loop -- same as DPDK poll-mode for NICs
    3. Hugepages: Uses 2MB/1GB hugepages for DMA buffers to
       minimize TLB misses during data transfer
    4. Lockless Design: Each reactor (thread) owns its queue pairs,
       no cross-thread synchronization needed

==============================================================================
SECTION 4: PERSISTENT MEMORY (PMEM) & CXL
==============================================================================

    THE STORAGE/MEMORY CONVERGENCE:

    Traditional hierarchy:
    CPU Registers -> L1 -> L2 -> L3 -> DRAM ----gap---- NVMe -> HDD
                                                  ^
                                        PMEM fills this gap!

    +-------------------+--------------------------------------------------+
    | Technology        | Characteristics                                  |
    +-------------------+--------------------------------------------------+
    | Intel Optane PMEM | Byte-addressable (load/store, not block I/O)     |
    | (3D XPoint)       | Sits on DDR memory bus (DIMM slot)               |
    |                   | ~300ns latency (vs ~100ns DRAM, ~10us NVMe)      |
    |                   | Persistent (survives power loss)                 |
    |                   | 128GB-512GB per DIMM                             |
    +-------------------+--------------------------------------------------+
    | CXL Memory        | PCIe-based memory expansion                      |
    | (Compute Express  | Type 1: accelerator with cache                   |
    |  Link)            | Type 2: accelerator with host-managed memory     |
    |                   | Type 3: memory expander (what we care about)     |
    |                   | ~200-400ns latency depending on topology          |
    +-------------------+--------------------------------------------------+

    DAX (Direct Access) Filesystem:
    - Maps PMEM directly into process address space
    - Bypasses page cache entirely (data IS memory)
    - mmap() a file on PMEM -> load/store directly to persistent storage
    - No read()/write() syscalls needed for data access
    - Use clflush/clwb + sfence for persistence guarantees

    HFT Use Cases for PMEM:
    - Trade log: write trading decisions with load/store, not write()
    - Order book snapshots: persistent in-memory data structure
    - Market data ring buffer: survives process restart
    - Recovery: instant restart, no replay from disk

==============================================================================
SECTION 5: THE STORAGE LATENCY LADDER
==============================================================================

    Access               Latency        Relative    Notes
    =========================================================
    CPU Register         ~0.3 ns        1x          On-die, zero wait
    L1 Cache             ~1 ns          3x          Per-core, 32-64KB
    L2 Cache             ~3 ns          10x         Per-core, 256KB-1MB
    L3 Cache             ~10 ns         33x         Shared, 8-64MB
    DRAM                 ~100 ns        333x        Main memory
    PMEM / Optane        ~300 ns        1,000x      Persistent memory
    NVMe SSD (4KB)       ~10 us         33,000x     PCIe flash
    SATA SSD (4KB)       ~100 us        333,000x    AHCI flash
    HDD (random)         ~10 ms         33,000,000x Spinning rust

    Visual Scale (logarithmic):

    0.3ns  1ns   3ns  10ns  100ns  300ns   10us    100us     10ms
    |      |     |    |     |      |       |       |         |
    REG    L1    L2   L3    DRAM   PMEM    NVMe    SATA      HDD
    [=]    [==]  [===][====][======][=======]        |         |
                                                    |         |
                                    <-- nanoseconds | microseconds -->
                                                              |
                                                    milliseconds -->

    KEY INSIGHT FOR HFT:
    - Every level is ~3-10x slower than the previous
    - NVMe is 100x faster than SATA -- this matters for trade logging
    - PMEM is 33x faster than NVMe -- for latency-critical persistence
    - The jump from DRAM to any storage is the biggest cliff
    - Design systems to keep hot data in cache/DRAM, cold data on NVMe

==============================================================================
SECTION 6: HFT STORAGE CONCERNS
==============================================================================

    1. TRADE LOGGING WITHOUT LATENCY IMPACT
       Problem: Regulatory requirement to log every trade decision
       Solution: Async I/O to separate NVMe device
       - Dedicated NVMe for logs (isolate from market data I/O)
       - io_uring or SPDK for async writes
       - Batch log entries in userspace buffer, flush periodically
       - Use O_DIRECT to bypass page cache (predictable latency)

    2. FSYNC LATENCY -- THE DURABILITY TAX
       - fsync() forces data to persistent storage -> ~10-100us on NVMe
       - fdatasync() skips metadata update -> slightly faster
       - For HFT: batch writes and fsync once per batch
       - Or: use O_DSYNC flag to get per-write durability
       - Trade-off: durability vs latency

    3. O_DIRECT -- BYPASSING THE PAGE CACHE
       - Normal I/O: App -> Page Cache -> Disk (double copy)
       - O_DIRECT:   App -> Disk (single copy, DMA)
       - Eliminates page cache pollution from bulk writes
       - Requires aligned buffers (typically 4KB alignment)
       - HFT use: trade logs, market data capture

    4. WRITE AMPLIFICATION
       - SSD writes in pages (4KB) but erases in blocks (256KB-1MB)
       - Writing 1 byte -> read block, modify page, erase block, write block
       - Write amplification factor (WAF) = actual writes / logical writes
       - WAF > 1 means SSD does MORE writes than requested
       - Garbage collection causes latency spikes (tail latency!)
       - HFT mitigation: sequential writes, overprovisioning, enterprise SSDs

    5. MARKET DATA REPLAY FROM DISK
       - Capture all market data to NVMe during trading
       - Replay for backtesting, debugging, compliance
       - Sequential read performance matters: NVMe ~7 GB/s vs SATA ~500 MB/s
       - Use large I/O sizes (1MB+) for maximum throughput
       - io_uring read-ahead with fixed buffers

==============================================================================
INTERVIEW QUESTIONS & ANSWERS (ACTIVE RECALL)
==============================================================================

Q1: "Your trading log writes are adding 50us of latency to the critical
     path. How do you fix it?"

A1: Multiple approaches, layered from simplest to most aggressive:
    1. Move logging off the critical path: fire-and-forget to a ring buffer,
       a background thread drains to disk via io_uring or SPDK.
    2. Use O_DIRECT to bypass page cache -- avoids double-copy and page cache
       lock contention. Requires 4KB-aligned buffers.
    3. Dedicate a separate NVMe device for trade logs so log writes don't
       contend with market data I/O.
    4. Batch multiple log entries and fsync once per batch (e.g., every 100us)
       instead of per-entry fsync.
    5. Use SPDK for kernel-bypass direct NVMe writes if even io_uring overhead
       is too much.
    6. If you have PMEM, use DAX mmap and store-flush -- ~300ns per write.

Q2: "Compare NVMe's queue architecture to io_uring."

A2: Both use the submission/completion queue pattern:
    - NVMe: Host writes commands to Submission Queue, rings doorbell (MMIO),
      controller processes, writes result to Completion Queue, sends MSI-X.
    - io_uring: App writes SQEs to SQ ring (shared memory), optionally calls
      io_uring_enter(), kernel processes, writes CQEs to CQ ring.
    Key parallel: both achieve parallelism through multiple queue pairs
    (NVMe: per-core hardware queues, io_uring: can create multiple rings).
    Both use doorbell/notification mechanisms (NVMe: MMIO doorbell register,
    io_uring: io_uring_enter() or SQPOLL polling).
    io_uring was directly inspired by NVMe's design -- Jens Axboe (io_uring
    creator) explicitly cited NVMe's queue model as motivation.

Q3: "When would you use SPDK vs the kernel NVMe driver?"

A3: SPDK for dedicated storage applications needing the absolute lowest
    latency: trade logging appliances, market data capture boxes, storage
    servers. SPDK gives ~2us per I/O vs ~10us with the kernel driver.
    Kernel NVMe driver for shared/general-purpose systems where multiple
    applications need filesystem access, where you need POSIX semantics,
    or where burning a CPU core for polling is unacceptable.
    In HFT: SPDK on dedicated capture/logging boxes, kernel driver on
    general strategy servers (with io_uring for low-overhead access).

Q4: "How does write amplification affect SSD performance in HFT?"

A4: Write amplification occurs because SSDs cannot overwrite -- they must
    erase entire blocks (256KB-1MB) before rewriting. Frequent small random
    writes cause the worst amplification. In HFT, this creates two problems:
    1. Reduced SSD lifespan: more physical writes than logical writes means
       faster NAND wear-out.
    2. Tail latency spikes: when the SSD runs garbage collection to reclaim
       blocks, I/O latency can spike from 10us to 1ms+. This is devastating
       for latency-sensitive trading.
    Mitigations: write sequentially (append-only logs), use enterprise SSDs
    with high overprovisioning (28-50%), avoid small random writes, monitor
    WAF via NVMe SMART attributes.

==============================================================================
KEY TAKEAWAYS FOR HFT
==============================================================================

1. NVMe QUEUE ARCHITECTURE mirrors io_uring: submission queues, completion
   queues, doorbells/notifications. Understanding one helps with the other.
   Up to 64K queues with 64K entries -- massive parallelism vs SATA's 1x32.

2. SPDK IS DPDK FOR STORAGE: userspace NVMe driver, poll-mode, kernel
   bypass. ~2us per I/O vs ~10us kernel path. Use for dedicated storage
   applications where you can dedicate cores and devices.

3. THE LATENCY LADDER: Registers (0.3ns) -> L1 (1ns) -> L2 (3ns) ->
   L3 (10ns) -> DRAM (100ns) -> PMEM (300ns) -> NVMe (10us) -> SATA
   (100us) -> HDD (10ms). Design to keep hot data in cache/DRAM.

4. TRADE LOGGING STRATEGY: async I/O (io_uring/SPDK), dedicated NVMe
   device, O_DIRECT, batched fsync, append-only patterns. Never let
   logging add latency to the trading critical path.

5. WRITE AMPLIFICATION causes tail latency spikes during SSD garbage
   collection. Use sequential writes, enterprise SSDs with high
   overprovisioning, and monitor WAF via SMART attributes.

6. PMEM/CXL bridges the DRAM-NVMe gap at ~300ns. Byte-addressable,
   persistent, on the memory bus. Ideal for trade logs and order book
   snapshots that need instant recovery.
==============================================================================
"""

import os
import sys
import time
import struct
import random
import platform
import tempfile
import threading
import collections
import math
import mmap
from typing import List, Dict, Tuple, Optional, NamedTuple


# =============================================================================
# PLATFORM DETECTION
# =============================================================================
IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def platform_note():
    """Print platform compatibility note."""
    print(f"  [Platform] {platform.system()} {platform.release()}")
    print(f"  [Python]   {sys.version.split()[0]}")
    if IS_LINUX:
        print("  [Note]     NVMe devices may be available at /dev/nvme*")
    else:
        print("  [Note]     NVMe demos run as simulations on this platform.")
    print()


# =============================================================================
# DEMO 1: BENCHMARK SEQUENTIAL vs RANDOM I/O PATTERNS
# =============================================================================
def demo_1_sequential_vs_random_io():
    """
    Benchmark sequential vs random I/O to demonstrate why access patterns
    matter enormously for NVMe (and even more for SATA/HDD).

    Sequential I/O hits the SSD's read-ahead and internal parallelism.
    Random I/O defeats both, exposing raw NAND latency.
    """
    print("=" * 78)
    print("DEMO 1: Sequential vs Random I/O Patterns")
    print("=" * 78)
    print()
    print("  NVMe SSDs can do ~7 GB/s sequential but random 4KB reads expose")
    print("  per-I/O latency. For HFT, access pattern determines throughput.")
    print()

    block_size = 4096
    num_blocks = 2000
    file_size = block_size * num_blocks

    tmpdir = tempfile.mkdtemp(prefix="nvme_bench_")
    filepath = os.path.join(tmpdir, "bench.dat")

    try:
        # Write test data
        data = os.urandom(block_size)
        with open(filepath, "wb") as f:
            for _ in range(num_blocks):
                f.write(data)

        # Sequential read
        start = time.perf_counter()
        with open(filepath, "rb") as f:
            for _ in range(num_blocks):
                f.read(block_size)
        seq_time = time.perf_counter() - start

        # Random read
        offsets = list(range(num_blocks))
        random.shuffle(offsets)
        start = time.perf_counter()
        with open(filepath, "rb") as f:
            for off in offsets:
                f.seek(off * block_size)
                f.read(block_size)
        rand_time = time.perf_counter() - start

        seq_mbps = (file_size / seq_time) / (1024 * 1024)
        rand_mbps = (file_size / rand_time) / (1024 * 1024)
        ratio = rand_time / seq_time if seq_time > 0 else float("inf")

        print(f"  File size:    {file_size / 1024:.0f} KB ({num_blocks} x {block_size}B blocks)")
        print(f"  Sequential:   {seq_time * 1000:.2f} ms  ({seq_mbps:.1f} MB/s)")
        print(f"  Random:       {rand_time * 1000:.2f} ms  ({rand_mbps:.1f} MB/s)")
        print(f"  Random/Seq:   {ratio:.2f}x slower")
        print()
        print("  Takeaway: Sequential I/O is always faster. HFT trade logs should")
        print("  be append-only (sequential) to maximize throughput and minimize")
        print("  write amplification.")

    finally:
        try:
            os.remove(filepath)
            os.rmdir(tmpdir)
        except OSError:
            pass


# =============================================================================
# DEMO 2: MEASURE fsync LATENCY (CRITICAL FOR TRADE LOG DURABILITY)
# =============================================================================
def demo_2_fsync_latency():
    """
    Measure fsync latency -- the cost of guaranteeing data hits persistent
    storage. Every fsync is a durability checkpoint, but it comes with a
    latency tax that HFT systems must carefully manage.
    """
    print("=" * 78)
    print("DEMO 2: fsync Latency -- The Durability Tax")
    print("=" * 78)
    print()
    print("  fsync() forces all buffered writes to persistent storage.")
    print("  On NVMe: ~10-50us. On SATA: ~100-500us. On HDD: ~5-15ms.")
    print("  For HFT: batch writes and fsync once per batch to amortize cost.")
    print()

    tmpdir = tempfile.mkdtemp(prefix="fsync_bench_")
    filepath = os.path.join(tmpdir, "fsync_test.dat")
    num_syncs = 200
    write_size = 64  # Typical trade log entry size

    try:
        fd = os.open(filepath, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
        data = b"T" * write_size

        latencies = []
        for _ in range(num_syncs):
            os.write(fd, data)
            start = time.perf_counter()
            os.fsync(fd)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)

        os.close(fd)

        latencies_us = [t * 1_000_000 for t in latencies]
        latencies_us.sort()

        avg = sum(latencies_us) / len(latencies_us)
        p50 = latencies_us[len(latencies_us) // 2]
        p99 = latencies_us[int(len(latencies_us) * 0.99)]
        p999 = latencies_us[int(len(latencies_us) * 0.999)]
        mn = latencies_us[0]
        mx = latencies_us[-1]

        print(f"  Samples:     {num_syncs} fsync calls ({write_size}B write + fsync each)")
        print(f"  Mean:        {avg:.1f} us")
        print(f"  Median (p50):{p50:.1f} us")
        print(f"  p99:         {p99:.1f} us")
        print(f"  p99.9:       {p999:.1f} us")
        print(f"  Min:         {mn:.1f} us")
        print(f"  Max:         {mx:.1f} us")
        print()

        # Show batching benefit
        batch_sizes = [1, 10, 50, 100]
        print("  Amortized fsync cost per entry (batching):")
        print(f"  {'Batch Size':<15} {'fsync/entry (us)':<20} {'Speedup vs 1'}")
        print(f"  {'-'*15} {'-'*20} {'-'*15}")
        for bs in batch_sizes:
            cost_per_entry = avg / bs
            speedup = bs
            print(f"  {bs:<15} {cost_per_entry:<20.2f} {speedup:.0f}x")

        print()
        print("  Takeaway: Batch 50-100 entries per fsync to amortize the cost.")
        print("  A single fsync per trade adds ~10-50us -- unacceptable for HFT.")

    finally:
        try:
            os.remove(filepath)
            os.rmdir(tmpdir)
        except OSError:
            pass


# =============================================================================
# DEMO 3: BUFFERED vs O_DIRECT-STYLE I/O PATTERNS
# =============================================================================
def demo_3_buffered_vs_direct_io():
    """
    Compare buffered I/O (through page cache) with direct-style I/O patterns.
    True O_DIRECT requires aligned buffers and OS support; we simulate the
    key difference: page cache involvement vs bypass.
    """
    print("=" * 78)
    print("DEMO 3: Buffered vs Direct I/O Patterns")
    print("=" * 78)
    print()
    print("  Buffered I/O:  App -> Page Cache -> Disk (kernel manages caching)")
    print("  O_DIRECT:      App -> Disk (bypass page cache, DMA direct)")
    print()
    print("  For HFT: O_DIRECT avoids page cache pollution and gives")
    print("  predictable latency (no writeback storms). Requires aligned buffers.")
    print()

    tmpdir = tempfile.mkdtemp(prefix="direct_bench_")
    block_size = 4096
    num_writes = 500
    data = b"D" * block_size

    # Buffered write + fsync
    path_buf = os.path.join(tmpdir, "buffered.dat")
    start = time.perf_counter()
    with open(path_buf, "wb") as f:
        for _ in range(num_writes):
            f.write(data)
        f.flush()
        os.fsync(f.fileno())
    buffered_time = time.perf_counter() - start

    # "Direct" write (simulate O_DIRECT characteristics with unbuffered I/O)
    # On macOS, O_DIRECT is not available; on Linux we would use os.O_DIRECT
    path_direct = os.path.join(tmpdir, "direct.dat")
    flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC
    if IS_LINUX:
        # On Linux, attempt O_DIRECT if available
        try:
            flags |= os.O_DIRECT
        except AttributeError:
            pass

    start = time.perf_counter()
    fd = os.open(path_direct, flags, 0o644)
    try:
        for _ in range(num_writes):
            os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    direct_time = time.perf_counter() - start

    buf_mbps = (num_writes * block_size / buffered_time) / (1024 * 1024)
    dir_mbps = (num_writes * block_size / direct_time) / (1024 * 1024)

    print(f"  Write size:   {block_size}B x {num_writes} = {num_writes * block_size / 1024:.0f} KB")
    print(f"  Buffered:     {buffered_time * 1000:.2f} ms  ({buf_mbps:.1f} MB/s)")
    print(f"  Direct-style: {direct_time * 1000:.2f} ms  ({dir_mbps:.1f} MB/s)")
    print()
    if IS_LINUX:
        print("  [Linux] Attempted O_DIRECT for true page cache bypass.")
    else:
        print("  [macOS] O_DIRECT not available; used os.write() without buffering.")
        print("  On Linux with O_DIRECT, latency is more predictable (no page cache")
        print("  writeback interference) at the cost of slightly lower throughput.")
    print()
    print("  When to use O_DIRECT in HFT:")
    print("  - Trade logging: predictable write latency, no cache pollution")
    print("  - Market data capture: streaming writes, data won't be reread soon")
    print("  - Replay: large sequential reads with app-managed buffering")

    # Cleanup
    try:
        os.remove(path_buf)
        os.remove(path_direct)
        os.rmdir(tmpdir)
    except OSError:
        pass


# =============================================================================
# DEMO 4: NVMe SUBMISSION/COMPLETION QUEUE SIMULATOR
# =============================================================================
def demo_4_nvme_queue_simulator():
    """
    Simulate NVMe's submission/completion queue architecture.
    Shows how commands flow through SQ -> Controller -> CQ with doorbell
    notifications, mimicking real NVMe hardware behavior.
    """
    print("=" * 78)
    print("DEMO 4: NVMe Submission/Completion Queue Simulator")
    print("=" * 78)
    print()

    NVMeCommand = collections.namedtuple(
        "NVMeCommand", ["opcode", "nsid", "lba", "num_blocks", "cmd_id"]
    )
    NVMeCompletion = collections.namedtuple(
        "NVMeCompletion", ["cmd_id", "status", "sq_head", "sq_id"]
    )

    class NVMeQueuePair:
        """Simulates an NVMe I/O Submission/Completion Queue pair."""

        def __init__(self, qid, sq_depth=64, cq_depth=64):
            self.qid = qid
            self.sq_depth = sq_depth
            self.cq_depth = cq_depth
            self.sq = []          # Submission queue entries
            self.cq = []          # Completion queue entries
            self.sq_tail = 0      # Where host writes next command
            self.sq_head = 0      # Where controller reads next command
            self.cq_tail = 0      # Where controller writes next completion
            self.cq_head = 0      # Where host reads next completion
            self.doorbell_rings = 0
            self.completions_posted = 0

        def submit_command(self, cmd):
            """Host writes command to SQ and rings doorbell."""
            if len(self.sq) >= self.sq_depth:
                return False
            self.sq.append(cmd)
            self.sq_tail += 1
            self.doorbell_rings += 1  # Doorbell write (MMIO)
            return True

        def controller_process(self):
            """Controller fetches commands from SQ, processes, writes CQ."""
            processed = []
            while self.sq:
                cmd = self.sq.pop(0)
                self.sq_head += 1
                # Simulate I/O processing
                status = 0  # Success
                cqe = NVMeCompletion(
                    cmd_id=cmd.cmd_id,
                    status=status,
                    sq_head=self.sq_head,
                    sq_id=self.qid,
                )
                self.cq.append(cqe)
                self.cq_tail += 1
                self.completions_posted += 1
                processed.append(cmd.cmd_id)
            return processed

        def host_reap_completions(self):
            """Host reads completions from CQ, advances CQ head."""
            reaped = []
            while self.cq:
                cqe = self.cq.pop(0)
                self.cq_head += 1
                reaped.append(cqe)
            return reaped

    # Create multiple queue pairs (one per simulated CPU core)
    num_cores = 4
    queue_pairs = [NVMeQueuePair(qid=i + 1) for i in range(num_cores)]
    num_commands = 100

    print(f"  Simulating {num_cores} NVMe I/O queue pairs (1 per CPU core)")
    print(f"  Submitting {num_commands} commands distributed across queues")
    print()

    # Distribute commands round-robin across queue pairs
    for i in range(num_commands):
        qp = queue_pairs[i % num_cores]
        cmd = NVMeCommand(
            opcode="READ" if i % 3 != 0 else "WRITE",
            nsid=1,
            lba=i * 8,  # Each command reads/writes 8 blocks (4KB each = 32KB)
            num_blocks=8,
            cmd_id=i,
        )
        qp.submit_command(cmd)

    # Controller processes all queues (in real hardware, this is parallel)
    total_processed = 0
    for qp in queue_pairs:
        processed = qp.controller_process()
        total_processed += len(processed)

    # Host reaps completions
    total_reaped = 0
    for qp in queue_pairs:
        reaped = qp.host_reap_completions()
        total_reaped += len(reaped)

    print(f"  {'Queue':<10} {'Submitted':<12} {'Processed':<12} {'Doorbells':<12}")
    print(f"  {'-'*10} {'-'*12} {'-'*12} {'-'*12}")
    for qp in queue_pairs:
        cmds = num_commands // num_cores + (1 if qp.qid <= num_commands % num_cores else 0)
        print(f"  QP {qp.qid:<6} {cmds:<12} {qp.completions_posted:<12} {qp.doorbell_rings:<12}")

    print(f"\n  Total:     {num_commands} submitted, {total_processed} processed, "
          f"{total_reaped} reaped")
    print()

    # Compare with SATA
    sata_queue_depth = 32
    nvme_iops_per_queue = 100000
    sata_iops = nvme_iops_per_queue  # Same per-queue performance assumed
    nvme_total_iops = nvme_iops_per_queue * num_cores

    print("  NVMe vs SATA Queue Architecture:")
    print(f"    SATA:  1 queue x 32 depth  = {sata_iops:>10,} IOPS (single queue bottleneck)")
    print(f"    NVMe:  {num_cores} queues x 64 depth = {nvme_total_iops:>10,} IOPS (per-core scaling)")
    print(f"    Advantage: {nvme_total_iops / sata_iops:.0f}x more IOPS with {num_cores} cores")


# =============================================================================
# DEMO 5: STORAGE LATENCY LADDER VISUALIZATION
# =============================================================================
def demo_5_latency_ladder():
    """
    Visualize the storage latency hierarchy from CPU registers to HDD.
    Shows the relative scale that makes storage optimization critical for HFT.
    """
    print("=" * 78)
    print("DEMO 5: Storage Latency Ladder Visualization")
    print("=" * 78)
    print()

    # (name, latency_ns, description)
    tiers = [
        ("CPU Register", 0.3, "On-die flip-flops"),
        ("L1 Cache", 1.0, "Per-core, 32-64KB, SRAM"),
        ("L2 Cache", 3.0, "Per-core, 256KB-1MB, SRAM"),
        ("L3 Cache", 10.0, "Shared, 8-64MB, SRAM"),
        ("DRAM", 100.0, "Main memory, DDR4/DDR5"),
        ("PMEM/Optane", 300.0, "Persistent memory, 3D XPoint"),
        ("NVMe SSD", 10_000.0, "PCIe flash, ~10us"),
        ("SATA SSD", 100_000.0, "AHCI flash, ~100us"),
        ("HDD (random)", 10_000_000.0, "Spinning disk, ~10ms"),
    ]

    # Text-based bar chart (log scale)
    max_bar = 60
    max_log = math.log10(tiers[-1][1])
    min_log = math.log10(tiers[0][1])
    log_range = max_log - min_log

    print(f"  {'Tier':<16} {'Latency':>12} {'Relative':>10}   Bar (log scale)")
    print(f"  {'-'*16} {'-'*12} {'-'*10}   {'-'*max_bar}")

    base_ns = tiers[0][1]
    for name, ns, desc in tiers:
        relative = ns / base_ns
        log_val = math.log10(ns) - min_log
        bar_len = int((log_val / log_range) * max_bar)
        bar = "#" * max(bar_len, 1)

        if ns < 1000:
            lat_str = f"{ns:.1f} ns"
        elif ns < 1_000_000:
            lat_str = f"{ns / 1000:.0f} us"
        else:
            lat_str = f"{ns / 1_000_000:.0f} ms"

        if relative < 1000:
            rel_str = f"{relative:.0f}x"
        elif relative < 1_000_000:
            rel_str = f"{relative / 1000:.0f}Kx"
        else:
            rel_str = f"{relative / 1_000_000:.0f}Mx"

        print(f"  {name:<16} {lat_str:>12} {rel_str:>10}   {bar}")

    print()
    print("  Key Observations for HFT:")
    print("  1. DRAM -> NVMe = 100x jump  (the biggest cliff for 'fast' storage)")
    print("  2. NVMe -> SATA = 10x jump   (why HFT mandates NVMe)")
    print("  3. SATA -> HDD  = 100x jump  (HDD is irrelevant for HFT)")
    print("  4. PMEM at 300ns bridges the DRAM-NVMe gap for persistent data")
    print()

    # Practical impact calculation
    trades_per_sec = 100_000
    log_entry_bytes = 128
    print(f"  Practical Impact: Logging {trades_per_sec:,} trades/sec ({log_entry_bytes}B each)")
    print()

    for name, ns, desc in tiers[4:8]:  # DRAM through SATA
        time_per_trade_us = ns / 1000
        total_time_ms = (trades_per_sec * ns) / 1_000_000_000 * 1000
        feasible = "YES" if total_time_ms < 1000 else "NO"
        print(f"    {name:<16}: {time_per_trade_us:>8.1f} us/write -> "
              f"{total_time_ms:>8.1f} ms total -> Feasible at 100K/s: {feasible}")


# =============================================================================
# MAIN
# =============================================================================
def main():
    demos = [
        ("Demo 1: Sequential vs Random I/O", demo_1_sequential_vs_random_io),
        ("Demo 2: fsync Latency", demo_2_fsync_latency),
        ("Demo 3: Buffered vs Direct I/O", demo_3_buffered_vs_direct_io),
        ("Demo 4: NVMe Queue Simulator", demo_4_nvme_queue_simulator),
        ("Demo 5: Storage Latency Ladder", demo_5_latency_ladder),
    ]

    print("\n" + "=" * 78)
    print("  BONUS 08: NVMe & STORAGE PERFORMANCE FOR HFT")
    print("=" * 78)
    platform_note()

    for i, (name, func) in enumerate(demos):
        try:
            func()
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()
        if i < len(demos) - 1:
            print()

    print()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - SPDK, "NVMe Driver" — submission/completion queue pairs, doorbell
#   registers, and lockless polled-mode completion in user space —
#   https://spdk.io/doc/nvme.html
# - SPDK, "User Space Drivers" — why polling beats interrupts for NVMe,
#   DDIO cache placement, and kernel-bypass storage I/O —
#   https://spdk.io/doc/userspace.html
# - LWN, "io_uring passthrough support" — issuing raw NVMe commands via
#   io_uring to skip the generic block layer —
#   https://lwn.net/Articles/849751/
# =============================================================================
