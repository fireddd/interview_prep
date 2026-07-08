#!/usr/bin/env python3
"""
===============================================================================
  DAY 44 - BLOCK I/O LAYER
  Phase 6: I/O and Filesystems
  OS Internals for HFT Systems Engineers
===============================================================================

THEORY
------
The block I/O layer sits between the VFS (Virtual File System) and device
drivers. It transforms file-level read/write operations into optimized
sequences of block-level transfers. Every disk I/O ultimately flows through
this layer unless the application uses kernel bypass (DPDK, SPDK, io_uring
with registered buffers, etc.).


THE BLOCK I/O PATH
==================

  +-----------------+
  |   Application   |   read() / write() / pread() / pwrite()
  +--------+--------+
           |
           v
  +--------+--------+
  |       VFS       |   inode -> page cache -> block mapping
  +--------+--------+
           |
           v
  +--------+--------+
  |   Block Layer   |   BIO creation, merging, sorting
  |  (Generic Block)|
  +--------+--------+
           |
           v
  +--------+--------+
  |  I/O Scheduler  |   mq-deadline / BFQ / none (noop)
  |   (per-queue)   |   reorders, merges, batches
  +--------+--------+
           |
           v
  +--------+--------+
  |  Device Driver   |  SCSI / NVMe / virtio-blk
  +--------+--------+
           |
           v
  +--------+--------+
  |    Hardware      |  SSD / HDD / NVMe controller
  +-----------------+


KEY STRUCTURES
==============

1. BIO (Block I/O)
   +-----------+-------+----------+---------+------------+
   | bi_sector | bi_bdev| bi_opf   | bi_vcnt | bi_io_vec  |
   | (sector#) | (dev) | (RD/WR)  | (count) | (data bufs)|
   +-----------+-------+----------+---------+------------+
   - Kernel's fundamental unit of block I/O
   - Contains: sector number, device reference, direction (read/write),
     and a vector of memory pages (bi_io_vec) holding the actual data
   - Multiple BIOs can be merged into a single "request"

2. Request Queue (blk_mq_hw_ctx)
   +-------------------+
   | Software Queues   |  per-CPU staging areas
   +---------+---------+
             |  dispatch
             v
   +---------+---------+
   | Hardware Queues   |  per-hardware-queue (1 per NVMe queue, etc.)
   +---------+---------+
             |
             v
         [Device]

   - Modern kernels use blk-mq (multi-queue block layer)
   - Software queues: one per CPU, lock-free insertion
   - Hardware queues: mapped to device submission queues
   - Queue depth (nr_requests): how many requests can be in-flight

3. I/O Schedulers (attached to each queue)
   +---------------+------------+----------------------------------+
   | Scheduler     | Best For   | Mechanism                        |
   +---------------+------------+----------------------------------+
   | mq-deadline   | Latency    | Read/write deadline expiry       |
   | BFQ           | Fairness   | Per-process bandwidth budgets    |
   | none (noop)   | NVMe/SSDs  | FIFO, no reordering overhead    |
   | kyber         | Fast SSDs  | Adaptive, token-based throttle   |
   +---------------+------------+----------------------------------+


MERGING AND SORTING
===================

  Before merging:          After merging:
  +------+                 +------+
  | S=10 |                 |      |
  +------+                 | S=10 |  (merged: sectors 10-19)
  | S=11 |                 |      |
  +------+                 +------+
  | S=50 |                 | S=50 |
  +------+                 +------+
  | S=12 |
  +------+

  - Front merge: new request immediately before existing one
  - Back merge:  new request immediately after existing one
  - Reduces total number of I/O operations dispatched to device


PLUGGING / UNPLUGGING
=====================

  Plugged (accumulating):
  +---+---+---+---+---+
  | A | B | C | D | E |  <-- requests pile up
  +---+---+---+---+---+
        queue is PLUGGED (corked)

  Unplugged (dispatch):
  +---+---+---+---+---+  --> merge + sort --> dispatch to driver
  | A | B | C | D | E |
  +---+---+---+---+---+
        queue is UNPLUGGED (flushed)

  - Queue is plugged to let requests accumulate (better merge chances)
  - Unplugged when: explicit unplug, timer expires, or queue full
  - Typical plug window: a few microseconds


HFT RELEVANCE
=============
  - Use "none" scheduler on NVMe drives: zero reordering overhead,
    lowest tail latency for trade logs / market data persistence
  - Tune nr_requests (queue depth) for logging: too low = stalls,
    too high = memory bloat and priority inversion
  - Random I/O on HDD is 100-200x slower than sequential (seek time);
    on NVMe SSD, random is only 2-5x slower (no mechanical seek)
  - Block layer adds 1-5 us per I/O; kernel bypass (SPDK, io_uring)
    can eliminate this entirely for latency-critical paths
  - Direct I/O (O_DIRECT) bypasses page cache but still goes through
    the block layer; only SPDK/userspace NVMe drivers skip it fully


INTERVIEW Q&A
=============
Q1: Why would you choose the "none" I/O scheduler for an HFT system?
A1: NVMe SSDs have no mechanical seek penalty, so reordering adds
    zero benefit. The "none" scheduler is pure FIFO -- it avoids the
    CPU overhead and latency variance of sorting/merging. For HFT,
    deterministic latency matters more than throughput optimization.
    In practice, switching from mq-deadline to "none" on NVMe can
    reduce p99 I/O latency by 5-15%.

Q2: What does I/O merging do and why does it matter?
A2: Merging combines adjacent sector requests into a single larger
    request. Instead of issuing two 4KB reads for sectors 100 and 101,
    the block layer issues one 8KB read. This reduces per-I/O overhead
    (fewer interrupts, fewer DMA setups, fewer queue entries). On HDDs,
    it also avoids redundant seeks. On SSDs, it reduces NVMe command
    overhead. The trade-off: merging adds a tiny delay while waiting
    for adjacent requests to arrive (the plugging window).

Q3: What is the difference between mq-deadline and BFQ?
A3: mq-deadline assigns each I/O request a deadline (e.g., 500ms for
    reads, 5s for writes). It dispatches in sector order but promotes
    any request whose deadline has expired, guaranteeing bounded
    latency. BFQ (Budget Fair Queueing) assigns each process a time
    and sector budget, ensuring fair bandwidth sharing -- useful for
    mixed workloads (e.g., database + backup). For HFT, mq-deadline
    is preferred because fairness matters less than latency bounds.

Q4: How does the block layer affect I/O latency, and how can you bypass it?
A4: The full I/O path (VFS -> page cache -> block layer -> scheduler
    -> driver -> device) adds overhead at each stage:
    - VFS lookup: ~0.5 us
    - Block layer + scheduler: 1-5 us
    - Driver submission: 0.5-2 us
    - Device latency: 10-100 us (NVMe) or 2-10 ms (HDD)
    To bypass: use O_DIRECT to skip page cache (still hits block layer),
    use io_uring for async submission (reduces syscall overhead), or
    use SPDK for full userspace NVMe access (bypasses kernel entirely).

Q5: What is queue plugging and when would you disable it?
A5: Plugging "corks" the request queue for a short window (typically
    a few microseconds) to let multiple I/O requests accumulate. This
    gives the scheduler better merge and sort opportunities. For HFT,
    plugging adds latency to the first request in a batch. You can
    use REQ_NOWAIT or io_uring with IORING_SETUP_IOPOLL to avoid
    plug delays. On NVMe with "none" scheduler, plugging is minimal
    since there is no sorting benefit.

===============================================================================
"""

import os
import sys
import time
import struct
import random
import platform
import subprocess
import tempfile
import statistics
from pathlib import Path
from collections import deque
from typing import List, Tuple, Dict, Optional

PLATFORM = platform.system()  # "Linux" or "Darwin"

SEPARATOR = "=" * 72


def banner(title: str) -> None:
    """Print a section banner."""
    print(f"\n{SEPARATOR}")
    print(f"  {title}")
    print(SEPARATOR)


# ─────────────────────────────────────────────────────────────────────────────
# DEMO 1: Show Current I/O Scheduler
# ─────────────────────────────────────────────────────────────────────────────

def demo_io_scheduler():
    """
    Read /sys/block/*/queue/scheduler (Linux) to show the active I/O
    scheduler for each block device. On macOS, use diskutil info.
    """
    banner("DEMO 1: Current I/O Scheduler")

    if PLATFORM == "Linux":
        print("Reading /sys/block/*/queue/scheduler ...\n")
        sys_block = Path("/sys/block")
        if not sys_block.exists():
            print("[!] /sys/block not found -- not running on Linux?")
            return

        devices_found = False
        for dev_dir in sorted(sys_block.iterdir()):
            sched_path = dev_dir / "queue" / "scheduler"
            if sched_path.exists():
                devices_found = True
                sched_content = sched_path.read_text().strip()
                dev_name = dev_dir.name
                # Active scheduler is enclosed in [brackets]
                active = "unknown"
                for token in sched_content.replace("[", " [").replace("]", "] ").split():
                    if token.startswith("[") and token.endswith("]"):
                        active = token[1:-1]
                        break
                print(f"  {dev_name:12s}  active={active:12s}  available: {sched_content}")

        if not devices_found:
            print("  No block devices with scheduler info found.")

        print("\n  Interpretation:")
        print("  - [none]        : No reordering. Best for NVMe/SSDs. Lowest latency.")
        print("  - [mq-deadline] : Deadline-based. Good latency bounds for mixed R/W.")
        print("  - [bfq]         : Budget fair queuing. Good for desktop/fairness.")
        print("  - [kyber]       : Token-based. Adaptive, good for fast SSDs.")

    elif PLATFORM == "Darwin":
        print("macOS does not expose I/O scheduler via sysfs.")
        print("Using diskutil and system_profiler to show block device info...\n")

        # List disk devices
        try:
            result = subprocess.run(
                ["diskutil", "list"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                # Show first 30 lines to keep output manageable
                for line in lines[:30]:
                    print(f"  {line}")
                if len(lines) > 30:
                    print(f"  ... ({len(lines) - 30} more lines)")
            else:
                print(f"  diskutil failed: {result.stderr.strip()}")
        except FileNotFoundError:
            print("  diskutil not found.")
        except subprocess.TimeoutExpired:
            print("  diskutil timed out.")

        # Show storage controller info
        print("\n  Storage controller info (NVMe / AHCI):")
        try:
            result = subprocess.run(
                ["system_profiler", "SPNVMeDataType"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0 and result.stdout.strip():
                for line in result.stdout.strip().split("\n")[:15]:
                    print(f"    {line}")
            else:
                # Try SATA
                result = subprocess.run(
                    ["system_profiler", "SPSerialATADataType"],
                    capture_output=True, text=True, timeout=10
                )
                if result.returncode == 0 and result.stdout.strip():
                    for line in result.stdout.strip().split("\n")[:15]:
                        print(f"    {line}")
                else:
                    print("    No NVMe or SATA info available.")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    system_profiler not available.")

        print("\n  Note: macOS uses IOKit for block I/O scheduling.")
        print("  Apple's I/O scheduler is not user-configurable like Linux's.")
        print("  On Apple Silicon, the NVMe controller handles scheduling in HW.")

    else:
        print(f"  Unsupported platform: {PLATFORM}")


# ─────────────────────────────────────────────────────────────────────────────
# DEMO 2: Block Device Statistics
# ─────────────────────────────────────────────────────────────────────────────

def demo_block_stats():
    """
    Parse /proc/diskstats (Linux) or iostat (macOS) to show per-device
    I/O statistics. Each field in /proc/diskstats maps to a specific
    block layer counter.
    """
    banner("DEMO 2: Block Device I/O Statistics")

    if PLATFORM == "Linux":
        print("Reading /proc/diskstats ...\n")
        diskstats_path = Path("/proc/diskstats")
        if not diskstats_path.exists():
            print("[!] /proc/diskstats not found.")
            return

        # Field definitions for /proc/diskstats (kernel 4.18+)
        # See: https://www.kernel.org/doc/Documentation/admin-guide/iostats.rst
        field_names = [
            "reads_completed",      # 0: total reads completed
            "reads_merged",         # 1: reads merged (adjacent merged)
            "sectors_read",         # 2: sectors read (512 bytes each)
            "read_time_ms",         # 3: time spent reading (ms)
            "writes_completed",     # 4: total writes completed
            "writes_merged",        # 5: writes merged
            "sectors_written",      # 6: sectors written
            "write_time_ms",        # 7: time spent writing (ms)
            "ios_in_progress",      # 8: I/Os currently in flight
            "io_time_ms",           # 9: total time doing I/O (ms)
            "weighted_io_time_ms",  # 10: weighted time (in-flight * time)
        ]

        content = diskstats_path.read_text()
        for line in content.strip().split("\n"):
            parts = line.split()
            if len(parts) < 14:
                continue
            major, minor, dev_name = parts[0], parts[1], parts[2]
            stats = parts[3:]

            # Skip loop devices and ram devices for cleaner output
            if dev_name.startswith(("loop", "ram")):
                continue

            reads = int(stats[0])
            writes = int(stats[4])
            if reads == 0 and writes == 0:
                continue  # Skip idle devices

            print(f"  Device: {dev_name} (major={major}, minor={minor})")
            for i, name in enumerate(field_names):
                if i < len(stats):
                    val = int(stats[i])
                    print(f"    {name:28s} = {val:>15,}")
            # Derived metrics
            if reads > 0:
                avg_read_size = int(stats[2]) * 512 / reads
                avg_read_time = int(stats[3]) / reads
                print(f"    {'avg_read_size_bytes':28s} = {avg_read_size:>15,.0f}")
                print(f"    {'avg_read_latency_ms':28s} = {avg_read_time:>15.2f}")
            if writes > 0:
                avg_write_size = int(stats[6]) * 512 / writes
                avg_write_time = int(stats[7]) / writes
                print(f"    {'avg_write_size_bytes':28s} = {avg_write_size:>15,.0f}")
                print(f"    {'avg_write_latency_ms':28s} = {avg_write_time:>15.2f}")

            # Merge ratio
            total_ops = reads + writes
            total_merged = int(stats[1]) + int(stats[5])
            if total_ops > 0:
                merge_pct = (total_merged / (total_ops + total_merged)) * 100
                print(f"    {'merge_ratio_pct':28s} = {merge_pct:>14.1f}%")
            print()

        # Also try per-device stat file for deeper info
        print("  Per-device queue stats (from /sys/block):")
        sys_block = Path("/sys/block")
        for dev_dir in sorted(sys_block.iterdir()):
            stat_path = dev_dir / "stat"
            if stat_path.exists():
                dev_name = dev_dir.name
                if dev_name.startswith(("loop", "ram")):
                    continue
                stat_content = stat_path.read_text().strip()
                fields = stat_content.split()
                if len(fields) >= 11 and (int(fields[0]) > 0 or int(fields[4]) > 0):
                    print(f"    {dev_name}: {stat_content}")

    elif PLATFORM == "Darwin":
        print("macOS: Using iostat to show block device statistics...\n")
        try:
            result = subprocess.run(
                ["iostat", "-d", "-c", "2", "-w", "1"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    print(f"  {line}")
            else:
                print(f"  iostat error: {result.stderr.strip()}")
        except FileNotFoundError:
            print("  iostat not found. Install via Xcode command-line tools.")
        except subprocess.TimeoutExpired:
            print("  iostat timed out.")

        print("\n  Field meanings (iostat -d):")
        print("    KB/t  : Kilobytes per transfer (avg I/O size)")
        print("    tps   : Transfers per second")
        print("    MB/s  : Megabytes per second throughput")
        print("\n  For deeper stats on macOS, use: ioreg -c IOBlockStorageDriver")

    else:
        print(f"  Unsupported platform: {PLATFORM}")


# ─────────────────────────────────────────────────────────────────────────────
# DEMO 3: I/O Scheduler Simulation (Elevator / SCAN Algorithm)
# ─────────────────────────────────────────────────────────────────────────────

def demo_io_scheduler_simulation():
    """
    Simulate three I/O scheduling algorithms:
    1. FIFO (none/noop) -- process in arrival order
    2. SCAN (elevator) -- sweep in one direction, reverse at ends
    3. C-SCAN -- sweep in one direction, jump back to start

    Shows total seek distance for each to illustrate why scheduling
    matters for HDDs and why it doesn't for SSDs.
    """
    banner("DEMO 3: I/O Scheduler Simulation")

    # Simulated disk parameters
    MAX_SECTOR = 1000
    INITIAL_HEAD = 500  # Current head position
    NUM_REQUESTS = 15

    # Generate random I/O requests (sector numbers)
    random.seed(44)  # Deterministic for reproducibility
    requests = [random.randint(0, MAX_SECTOR) for _ in range(NUM_REQUESTS)]

    print(f"  Disk: {MAX_SECTOR} sectors, head starts at sector {INITIAL_HEAD}")
    print(f"  Incoming requests ({NUM_REQUESTS}): {requests}")
    print()

    # --- FIFO (none/noop) ---
    def schedule_fifo(reqs: List[int], head: int) -> Tuple[List[int], int]:
        """Process requests in arrival order."""
        order = list(reqs)
        total_seek = 0
        current = head
        for sector in order:
            total_seek += abs(sector - current)
            current = sector
        return order, total_seek

    # --- SCAN (elevator) ---
    def schedule_scan(reqs: List[int], head: int, direction: str = "up") -> Tuple[List[int], int]:
        """
        Elevator algorithm: move in one direction servicing requests,
        reverse at the end.
        """
        below = sorted([r for r in reqs if r <= head], reverse=True)
        above = sorted([r for r in reqs if r > head])

        if direction == "up":
            order = above + list(reversed(below))  # go up first, then down
        else:
            order = below + list(reversed(above))  # go down first, then up

        total_seek = 0
        current = head
        for sector in order:
            total_seek += abs(sector - current)
            current = sector
        return order, total_seek

    # --- C-SCAN (circular scan) ---
    def schedule_cscan(reqs: List[int], head: int) -> Tuple[List[int], int]:
        """
        C-SCAN: sweep up, jump to lowest, sweep up again.
        Provides more uniform wait times than SCAN.
        """
        below = sorted([r for r in reqs if r <= head])
        above = sorted([r for r in reqs if r > head])

        # Go up to max, then jump to lowest and continue up
        order = above + below  # serve above first, then jump to lowest

        total_seek = 0
        current = head
        for sector in order:
            total_seek += abs(sector - current)
            current = sector
        return order, total_seek

    # --- Run all three ---
    fifo_order, fifo_seek = schedule_fifo(requests, INITIAL_HEAD)
    scan_order, scan_seek = schedule_scan(requests, INITIAL_HEAD, "up")
    cscan_order, cscan_seek = schedule_cscan(requests, INITIAL_HEAD)

    print(f"  {'Algorithm':<12s}  {'Total Seek':>12s}  {'Avg Seek':>10s}  Order (first 8)")
    print(f"  {'-'*12}  {'-'*12}  {'-'*10}  {'-'*30}")
    print(f"  {'FIFO':<12s}  {fifo_seek:>12,}  {fifo_seek/NUM_REQUESTS:>10.1f}  {fifo_order[:8]}")
    print(f"  {'SCAN':<12s}  {scan_seek:>12,}  {scan_seek/NUM_REQUESTS:>10.1f}  {scan_order[:8]}")
    print(f"  {'C-SCAN':<12s}  {cscan_seek:>12,}  {cscan_seek/NUM_REQUESTS:>10.1f}  {cscan_order[:8]}")

    # Calculate improvement
    if fifo_seek > 0:
        scan_improvement = ((fifo_seek - scan_seek) / fifo_seek) * 100
        cscan_improvement = ((fifo_seek - cscan_seek) / fifo_seek) * 100
        print(f"\n  SCAN  reduces seek by {scan_improvement:.1f}% vs FIFO")
        print(f"  C-SCAN reduces seek by {cscan_improvement:.1f}% vs FIFO")

    # Simulate merging
    print(f"\n  --- I/O Merging Simulation ---")
    merge_requests = sorted(requests)
    merged = []
    i = 0
    while i < len(merge_requests):
        start = merge_requests[i]
        end = start
        # Merge consecutive or near-adjacent sectors (within 8 sectors)
        while i + 1 < len(merge_requests) and merge_requests[i + 1] - end <= 8:
            i += 1
            end = merge_requests[i]
        merged.append((start, end))
        i += 1

    print(f"  Before merge: {len(requests)} individual requests")
    print(f"  After merge:  {len(merged)} merged requests (proximity threshold: 8 sectors)")
    print(f"  Merged groups:")
    for start, end in merged:
        if start == end:
            print(f"    sector {start}")
        else:
            span = end - start + 1
            print(f"    sectors {start}-{end} ({span} sectors, "
                  f"{span * 512 / 1024:.1f} KB)")

    print("\n  Key insight for HFT:")
    print("  - On HDD: SCAN/C-SCAN dramatically reduce seek overhead")
    print("  - On NVMe SSD: 'seek' is ~0, so FIFO (none) is optimal")
    print("  - Scheduler overhead (CPU cycles) > seek savings on NVMe")


# ─────────────────────────────────────────────────────────────────────────────
# DEMO 4: I/O Queue Depth and Parameters
# ─────────────────────────────────────────────────────────────────────────────

def demo_queue_params():
    """
    Read queue parameters from /sys/block/*/queue/ (Linux) or
    show equivalent macOS info. Key parameters:
    - nr_requests: max requests in queue (queue depth)
    - max_sectors_kb: max size of a single I/O request
    - read_ahead_kb: readahead buffer size
    - rotational: 0 for SSD, 1 for HDD
    - scheduler: active scheduler
    """
    banner("DEMO 4: I/O Queue Depth and Parameters")

    if PLATFORM == "Linux":
        print("Reading /sys/block/*/queue/ parameters...\n")

        sys_block = Path("/sys/block")
        if not sys_block.exists():
            print("[!] /sys/block not found.")
            return

        params_of_interest = [
            ("scheduler",       "Active I/O scheduler"),
            ("nr_requests",     "Max requests in queue (queue depth)"),
            ("max_sectors_kb",  "Max I/O request size (KB)"),
            ("read_ahead_kb",   "Readahead buffer size (KB)"),
            ("rotational",      "1=HDD (rotational), 0=SSD"),
            ("max_hw_sectors_kb", "Hardware max I/O size (KB)"),
            ("nomerges",        "0=merging on, 1=no merge, 2=simple"),
            ("rq_affinity",     "CPU affinity for completion (0/1/2)"),
            ("io_poll",         "1=polling enabled (low-latency)"),
            ("io_poll_delay",   "Poll delay in ns (-1=auto)"),
            ("write_cache",     "Write cache status"),
        ]

        for dev_dir in sorted(sys_block.iterdir()):
            dev_name = dev_dir.name
            if dev_name.startswith(("loop", "ram")):
                continue

            queue_dir = dev_dir / "queue"
            if not queue_dir.exists():
                continue

            # Check if device has any I/O activity
            stat_path = dev_dir / "stat"
            if stat_path.exists():
                fields = stat_path.read_text().strip().split()
                if len(fields) >= 5 and int(fields[0]) == 0 and int(fields[4]) == 0:
                    continue  # Skip idle devices

            print(f"  Device: {dev_name}")
            for param, description in params_of_interest:
                param_path = queue_dir / param
                if param_path.exists():
                    try:
                        value = param_path.read_text().strip()
                        print(f"    {param:22s} = {value:20s}  ({description})")
                    except PermissionError:
                        print(f"    {param:22s} = [permission denied]")
            print()

        print("  HFT tuning recommendations:")
        print("  - nr_requests:    128-256 for NVMe logging (default 256)")
        print("  - read_ahead_kb:  0-128 for random I/O workloads")
        print("  - nomerges:       2 on NVMe if latency > throughput")
        print("  - rq_affinity:    2 (strict) to keep completions on submitting CPU")
        print("  - io_poll:        1 for ultra-low-latency (burns CPU)")

    elif PLATFORM == "Darwin":
        print("macOS: Queue parameters are managed by IOKit, not sysfs.\n")

        # Show what we can discover about the NVMe device
        print("  Attempting to read NVMe queue info via ioreg...\n")
        try:
            result = subprocess.run(
                ["ioreg", "-c", "IONVMeController", "-r", "-d", "2"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0 and result.stdout.strip():
                lines = result.stdout.strip().split("\n")
                interesting_keys = [
                    "Queue Depth", "Max Transfer", "NVMe",
                    "Model", "Serial", "Capacity", "queue",
                    "Physical Block", "Logical Block",
                ]
                for line in lines:
                    stripped = line.strip()
                    if any(key.lower() in stripped.lower() for key in interesting_keys):
                        print(f"    {stripped}")
            else:
                print("    No NVMe controller info found via ioreg.")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    ioreg not available.")

        # Also show diskutil info for the main disk
        print("\n  diskutil info for main disk:")
        try:
            result = subprocess.run(
                ["diskutil", "info", "disk0"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                interesting = [
                    "Device Block Size", "Disk Size", "Solid State",
                    "Device / Media Name", "Protocol", "Medium Type",
                    "SMART Status",
                ]
                for line in result.stdout.strip().split("\n"):
                    if any(key.lower() in line.lower() for key in interesting):
                        print(f"    {line.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    diskutil info not available.")

        print("\n  macOS queue tuning (limited):")
        print("  - sysctl kern.maxvnodes  : max vnode (file handle) count")
        print("  - sysctl kern.aiomax     : max async I/O operations")
        try:
            for param in ["kern.maxvnodes", "kern.aiomax", "kern.aioprocmax"]:
                result = subprocess.run(
                    ["sysctl", param],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    print(f"    {result.stdout.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    else:
        print(f"  Unsupported platform: {PLATFORM}")


# ─────────────────────────────────────────────────────────────────────────────
# DEMO 5: Sequential vs Random I/O Benchmark
# ─────────────────────────────────────────────────────────────────────────────

def demo_sequential_vs_random():
    """
    Benchmark sequential vs random I/O to demonstrate why scheduling
    matters. Uses a temporary file with O_DIRECT-like patterns.
    """
    banner("DEMO 5: Sequential vs Random I/O Benchmark")

    BLOCK_SIZE = 4096          # 4 KB blocks (typical page size)
    NUM_BLOCKS = 2048          # 8 MB total test data
    NUM_OPS = 500              # Number of read operations per test
    FILE_SIZE = BLOCK_SIZE * NUM_BLOCKS

    print(f"  Block size:  {BLOCK_SIZE} bytes")
    print(f"  File size:   {FILE_SIZE / (1024*1024):.1f} MB")
    print(f"  Operations:  {NUM_OPS} reads per pattern")
    print()

    # Create a temporary file with known data
    tmpdir = tempfile.gettempdir()
    tmp_path = os.path.join(tmpdir, "block_io_bench.dat")

    try:
        # Write the test file
        print("  Writing test file...", end="", flush=True)
        data = os.urandom(BLOCK_SIZE)  # One block of random data
        with open(tmp_path, "wb") as f:
            for _ in range(NUM_BLOCKS):
                f.write(data)
        print(" done.")

        # Flush filesystem caches as much as possible
        if PLATFORM == "Darwin":
            try:
                subprocess.run(["sync"], timeout=5, capture_output=True)
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        elif PLATFORM == "Linux":
            try:
                subprocess.run(["sync"], timeout=5, capture_output=True)
                # Try to drop caches (requires root)
                drop_cache = Path("/proc/sys/vm/drop_caches")
                if drop_cache.exists():
                    try:
                        drop_cache.write_text("3")
                    except PermissionError:
                        pass  # Expected if not root
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

        # --- Sequential Read ---
        print("  Running sequential read benchmark...", end="", flush=True)
        seq_latencies = []
        with open(tmp_path, "rb") as f:
            for i in range(NUM_OPS):
                offset = (i % NUM_BLOCKS) * BLOCK_SIZE  # sequential wrap
                t0 = time.perf_counter_ns()
                f.seek(offset)
                _ = f.read(BLOCK_SIZE)
                t1 = time.perf_counter_ns()
                seq_latencies.append(t1 - t0)
        print(" done.")

        # --- Random Read ---
        print("  Running random read benchmark...", end="", flush=True)
        random.seed(44)
        random_offsets = [random.randint(0, NUM_BLOCKS - 1) * BLOCK_SIZE
                         for _ in range(NUM_OPS)]
        rand_latencies = []
        with open(tmp_path, "rb") as f:
            for offset in random_offsets:
                t0 = time.perf_counter_ns()
                f.seek(offset)
                _ = f.read(BLOCK_SIZE)
                t1 = time.perf_counter_ns()
                rand_latencies.append(t1 - t0)
        print(" done.\n")

        # --- Results ---
        def stats_line(name: str, latencies: List[int]) -> None:
            lat_us = [l / 1000.0 for l in latencies]
            avg = statistics.mean(lat_us)
            med = statistics.median(lat_us)
            p50 = sorted(lat_us)[int(len(lat_us) * 0.50)]
            p90 = sorted(lat_us)[int(len(lat_us) * 0.90)]
            p99 = sorted(lat_us)[int(len(lat_us) * 0.99)]
            mn = min(lat_us)
            mx = max(lat_us)
            total_bytes = len(latencies) * BLOCK_SIZE
            total_time_s = sum(latencies) / 1e9
            throughput_mb = (total_bytes / (1024 * 1024)) / total_time_s if total_time_s > 0 else 0

            print(f"  {name}")
            print(f"    Avg:      {avg:>10.2f} us")
            print(f"    Median:   {med:>10.2f} us")
            print(f"    p50:      {p50:>10.2f} us")
            print(f"    p90:      {p90:>10.2f} us")
            print(f"    p99:      {p99:>10.2f} us")
            print(f"    Min:      {mn:>10.2f} us")
            print(f"    Max:      {mx:>10.2f} us")
            print(f"    Throughput: {throughput_mb:>7.1f} MB/s")
            print()

        stats_line("Sequential Read", seq_latencies)
        stats_line("Random Read", rand_latencies)

        # Comparison
        seq_avg = statistics.mean(seq_latencies)
        rand_avg = statistics.mean(rand_latencies)
        if seq_avg > 0:
            ratio = rand_avg / seq_avg
            print(f"  Random/Sequential ratio: {ratio:.2f}x")
            print()
            if ratio > 5:
                print("  Result: Large ratio -- likely an HDD or cold cache.")
                print("  On HDD, I/O scheduling (elevator/SCAN) provides huge gains.")
            elif ratio > 1.5:
                print("  Result: Moderate ratio -- SSD with some cache effects.")
                print("  I/O scheduling helps less; 'none' scheduler is often fine.")
            else:
                print("  Result: Small ratio -- likely SSD/NVMe with warm cache.")
                print("  I/O scheduling overhead > benefit. Use 'none' scheduler.")

        print("\n  HFT implications:")
        print("  - Sequential logging (append-only) is far cheaper than random writes")
        print("  - On NVMe, random I/O penalty is small but nonzero (2-5x)")
        print("  - On HDD (legacy), random I/O can be 100-200x slower (seek penalty)")
        print("  - Pre-allocate log files (fallocate) to keep writes sequential")
        print("  - mmap + madvise(MADV_SEQUENTIAL) hints help prefetching")

    finally:
        # Cleanup
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    print(SEPARATOR)
    print("  DAY 44: BLOCK I/O LAYER")
    print(f"  Platform: {PLATFORM} ({platform.machine()})")
    print(f"  Python:   {sys.version.split()[0]}")
    print(SEPARATOR)

    demos = [
        ("I/O Scheduler",               demo_io_scheduler),
        ("Block Device Stats",           demo_block_stats),
        ("Scheduler Simulation",         demo_io_scheduler_simulation),
        ("Queue Depth & Parameters",     demo_queue_params),
        ("Sequential vs Random I/O",     demo_sequential_vs_random),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except KeyboardInterrupt:
            print(f"\n[!] Demo {i} interrupted.")
            break
        except Exception as e:
            print(f"\n[!] Demo {i} ({name}) failed: {e}")
            import traceback
            traceback.print_exc()

    # ─────────────────────────────────────────────────────────────────────
    # KEY TAKEAWAYS
    # ─────────────────────────────────────────────────────────────────────
    print(f"\n{SEPARATOR}")
    print("  KEY TAKEAWAYS")
    print(SEPARATOR)
    print("""
  1. BIO STRUCTURE: The kernel represents each block I/O as a BIO containing
     sector number, device reference, direction (R/W), and data buffers.
     Multiple BIOs get merged into requests for efficiency.

  2. REQUEST QUEUES: Modern Linux uses blk-mq with per-CPU software queues
     and per-device hardware queues. Queue depth (nr_requests) controls how
     many I/Os can be in-flight simultaneously.

  3. I/O SCHEDULERS:
     - none:        FIFO, zero overhead. Best for NVMe/SSDs.
     - mq-deadline: Deadline-based ordering. Best for latency-sensitive
                    workloads on SATA SSDs or mixed devices.
     - BFQ:         Fair bandwidth sharing. Best for desktops/containers.
     - kyber:       Token-based, auto-tuning. Good for fast SSDs.

  4. MERGING & SORTING: Adjacent sector requests are merged (back-merge,
     front-merge) into larger I/Os. Sorting by sector reduces HDD seek.
     On SSDs, merging still helps (fewer NVMe commands) but sorting is
     wasteful overhead.

  5. PLUGGING: The queue is briefly corked to accumulate requests for
     better merge opportunities. Adds microseconds of latency but can
     significantly reduce total I/O count.

  FOR HFT SYSTEMS:
  - Set scheduler to "none" on NVMe drives:
      echo none > /sys/block/nvmeXnY/queue/scheduler
  - Set rq_affinity=2 to pin completions to submitting CPU core
  - Disable merging if latency > throughput:
      echo 2 > /sys/block/nvmeXnY/queue/nomerges
  - Enable polling for lowest latency (burns CPU):
      echo 1 > /sys/block/nvmeXnY/queue/io_poll
  - For true bypass: use SPDK (userspace NVMe) or io_uring registered
    buffers with SQPOLL
  - The block layer adds ~1-5 us overhead per I/O; kernel bypass
    eliminates this entirely
""")


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - LWN, "The multiqueue block layer" — why the single-queue design failed
#   on high-IOPS SSDs and how blk-mq splits per-CPU submission queues.
#   https://lwn.net/Articles/552904/
# - Kernel docs, "Multi-Queue Block IO Queueing Mechanism (blk-mq)" — the
#   software/hardware staging queues and tag allocation.
#   https://docs.kernel.org/block/blk-mq.html
# - LWN, "Block layer introduction part 2: the request layer" — bio to
#   request translation, merging, and the request queue.
#   https://lwn.net/Articles/738449/
# =============================================================================
