"""
Exercise -- Day 44: Block I/O
===============================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_44.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In an HFT system using NVMe SSDs, which I/O scheduler is typically
    recommended and why?
    A) BFQ -- it ensures fair bandwidth allocation across trading threads
    B) mq-deadline -- its latency guarantees match order execution deadlines
    C) none/noop -- NVMe has negligible seek time, so reordering adds
       overhead without benefit
    D) CFQ -- the Completely Fair Queuing ensures no thread starves

Q2: The block layer receives two I/O requests: one for sectors 100-107
    and another for sectors 108-115. What optimization can it perform?
    A) Deduplication -- it detects the requests read the same data
    B) Back merge -- the second request is appended to the first,
       creating one request for sectors 100-115
    C) Compression -- the block layer compresses both requests together
    D) Prefetching -- it speculatively reads sectors 116-123 as well

Q3: What is the key difference between mq-deadline and BFQ schedulers?
    A) mq-deadline uses a single queue; BFQ uses multiple queues
    B) mq-deadline focuses on per-request latency bounds; BFQ focuses
       on proportional bandwidth allocation among processes
    C) mq-deadline is for SSDs only; BFQ is for HDDs only
    D) mq-deadline merges requests; BFQ does not

Q4: Queue plugging in the block layer means:
    A) Blocking all I/O when the device queue is full
    B) Temporarily holding back I/O submissions to accumulate requests
       for merging and better scheduling, then flushing them together
    C) Disconnecting a block device when it stops responding
    D) Preventing writes to a read-only filesystem

Q5: On a traditional spinning HDD, sequential I/O can be 50-100x faster
    than random I/O. On a modern NVMe SSD, this ratio is approximately:
    A) Still 50-100x -- the physics are the same
    B) 2-4x -- sequential is still faster due to readahead and internal
       parallelism, but the gap is dramatically smaller
    C) 1:1 -- there is zero difference between sequential and random
    D) Random is faster because the SSD controller optimizes for it

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  NVMe SSDs have sub-10us access times with no seek penalty. I/O
        schedulers add CPU overhead for request reordering that provides
        no benefit when the device has no mechanical head to optimize.
        The "none" scheduler simply uses a FIFO, minimizing latency.
        In HFT, every microsecond of added latency matters.

Q2 = B  Back merge occurs when a new request's starting sector is
        contiguous with an existing request's ending sector. The block
        layer combines them into a single larger request, reducing the
        number of I/O operations sent to the device. Front merge is the
        reverse (new request's end is contiguous with existing start).

Q3 = B  mq-deadline assigns each request a deadline (read: 500ms,
        write: 5s by default) and prioritizes deadline-expired requests
        while still batching by direction. BFQ tracks per-process
        bandwidth consumption and schedules I/O proportionally, which
        is better for mixed workloads but adds more overhead.

Q4 = B  When code submits many small I/Os in a loop, the block layer
        "plugs" the queue (bio_plug/blk_start_plug) to accumulate
        requests. When unplugged (blk_finish_plug), the accumulated
        requests can be sorted, merged, and dispatched efficiently.
        This batching is crucial for HDD performance and still helps
        SSDs by enabling merge opportunities.

Q5 = B  NVMe SSDs have no seek time, but sequential I/O still benefits
        from: OS readahead populating page cache, internal SSD
        parallelism across NAND channels, and reduced FTL overhead.
        Typical ratios are 2-4x for throughput. For latency-sensitive
        HFT, the gap is even smaller because requests are small.
"""

import os
import sys
import time
import random
import platform
import subprocess
import tempfile
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: I/O Scheduler Simulator
# =============================================================================
def exercise_1(requests=None):
    """
    TODO: Implement three I/O scheduling algorithms and compare their
    total seek distances on the same workload.

    Parameters:
        requests: list of integer sector numbers to service.
                  If None, use: [98, 183, 37, 122, 14, 124, 65, 67]
                  Assume the disk head starts at sector 53.

    Implement these algorithms (each returns an ordered list of sectors
    in the order they would be serviced):

    1. FIFO (none/noop): Service requests in arrival order.
       Total seek = sum of |current - next| for each step.

    2. SCAN (elevator): Move the head in one direction (toward higher
       sectors first), servicing requests along the way. When no more
       requests exist in that direction, reverse. Like an elevator.
       Assume initial direction = ascending.

    3. C-SCAN (circular SCAN): Like SCAN but only services requests in
       one direction (ascending). When reaching the highest request,
       jump back to the lowest pending request without servicing
       anything during the return sweep.

    For each algorithm, compute:
      - Service order: list of sectors in the order visited
      - Total seek distance: sum of absolute differences between
        consecutive positions (including from start position)

    Return a dict with:
        "fifo": {"order": [...], "total_seek": int},
        "scan": {"order": [...], "total_seek": int},
        "cscan": {"order": [...], "total_seek": int},
        "start_position": int
    """
    pass


# =============================================================================
# EXERCISE 2: I/O Merge Simulator
# =============================================================================
def exercise_2(requests=None, merge_threshold=8):
    """
    TODO: Simulate the block layer's I/O merging optimization.

    Parameters:
        requests: list of (start_sector, num_sectors) tuples.
                  If None, use:
                  [(100, 8), (108, 8), (200, 4), (204, 4), (208, 4),
                   (300, 8), (116, 4), (50, 8), (58, 2)]
        merge_threshold: maximum gap (in sectors) between two requests
                         that still allows merging. Default 8 means
                         requests within 8 sectors of each other merge.
                         A gap of 0 means only strictly contiguous
                         requests merge.

    Algorithm:
      1. Sort requests by start_sector.
      2. Iterate through sorted requests. For each:
         - If it is contiguous with or within merge_threshold of the
           previous request's end, merge (extend the previous request).
           This is a "back merge."
         - Otherwise, start a new merged request.
      3. Count: original request count, merged request count, number of
         merges performed.

    Return a dict with:
        "original_requests": list of (start, count) tuples (input),
        "merged_requests": list of (start, count) tuples (after merging),
        "original_count": int,
        "merged_count": int,
        "merges_performed": int,
        "merge_ratio": float (original_count / merged_count)
    """
    pass


# =============================================================================
# EXERCISE 3: Sequential vs Random I/O Benchmark
# =============================================================================
def exercise_3(file_size_mb=32, block_size=4096, num_reads=2000):
    """
    TODO: Benchmark sequential vs random read performance to demonstrate
    why I/O schedulers matter more for HDDs than SSDs.

    Steps:
      1. Create a temporary file of file_size_mb megabytes filled with
         random data (or zeros). Use tempfile.mkstemp().
      2. Sequential read benchmark:
         - Open the file, read block_size bytes at a time sequentially
           for num_reads blocks (or until EOF, whichever comes first).
         - Measure total time and compute MB/s throughput.
      3. Random read benchmark:
         - Open the file, perform num_reads reads of block_size bytes
           each at random offsets (use os.lseek to random positions).
         - Measure total time and compute MB/s throughput.
      4. Compute the sequential-to-random throughput ratio.
      5. Clean up the temporary file.

    Use os.open/os.read/os.lseek for raw I/O (bypass Python buffering).
    Use os.O_RDONLY. On macOS, that is sufficient. On Linux, consider
    mentioning O_DIRECT (but don't use it as it requires aligned buffers).

    Return a dict with:
        "file_size_mb": int,
        "block_size": int,
        "sequential_mb_per_sec": float,
        "random_mb_per_sec": float,
        "seq_to_random_ratio": float,
        "num_reads": int
    """
    pass


# =============================================================================
# EXERCISE 4: Read System I/O Parameters
# =============================================================================
def exercise_4():
    """
    TODO: Read and display block I/O parameters from the system.

    Gather information about block devices and their I/O configuration.

    On Linux, for each block device (e.g., sda, nvme0n1):
      - Scheduler: /sys/block/<dev>/queue/scheduler
      - Queue depth (nr_requests): /sys/block/<dev>/queue/nr_requests
      - Read-ahead: /sys/block/<dev>/queue/read_ahead_kb
      - Rotational: /sys/block/<dev>/queue/rotational (0=SSD, 1=HDD)
      - Max sectors per request: /sys/block/<dev>/queue/max_sectors_kb
      - Logical block size: /sys/block/<dev>/queue/logical_block_size
      List block devices from /sys/block/ (skip loop*, ram*, dm-*).

    On macOS, block device info is limited. Use:
      - diskutil list (parse output for device names)
      - diskutil info <device> (get media type, block size)
      - Or simply report that sysfs is not available and show what
        system_profiler SPStorageDataType or diskutil provides.

    Return a list of dicts, each with:
        {"device": str, "scheduler": str, "queue_depth": int,
         "read_ahead_kb": int, "rotational": bool,
         "block_size": int}
    Use "N/A" or 0 for unavailable fields.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _compute_seek_distance(order, start):
    """Helper: compute total seek distance for a sequence of sectors."""
    if not order:
        return 0
    total = abs(order[0] - start)
    for i in range(1, len(order)):
        total += abs(order[i] - order[i - 1])
    return total


def solution_1(requests=None):
    """I/O scheduler simulator: FIFO, SCAN, C-SCAN."""
    if requests is None:
        requests = [98, 183, 37, 122, 14, 124, 65, 67]
    start = 53

    # --- FIFO ---
    fifo_order = list(requests)
    fifo_seek = _compute_seek_distance(fifo_order, start)

    # --- SCAN (elevator, ascending first) ---
    ascending = sorted([r for r in requests if r >= start])
    descending = sorted([r for r in requests if r < start], reverse=True)
    scan_order = ascending + descending
    scan_seek = _compute_seek_distance(scan_order, start)

    # --- C-SCAN (circular, ascending only) ---
    ascending_cscan = sorted([r for r in requests if r >= start])
    wraparound = sorted([r for r in requests if r < start])
    cscan_order = ascending_cscan + wraparound
    cscan_seek = _compute_seek_distance(cscan_order, start)

    result = {
        "fifo": {"order": fifo_order, "total_seek": fifo_seek},
        "scan": {"order": scan_order, "total_seek": scan_seek},
        "cscan": {"order": cscan_order, "total_seek": cscan_seek},
        "start_position": start,
    }

    # Display
    print(f"  I/O Scheduler Simulator (head starts at sector {start})")
    print(f"  Request queue: {requests}")
    print()

    for name, data in [("FIFO", result["fifo"]),
                        ("SCAN", result["scan"]),
                        ("C-SCAN", result["cscan"])]:
        order = data["order"]
        seek = data["total_seek"]
        print(f"    {name}:")
        print(f"      Service order: {order}")
        # Show step-by-step seeks
        prev = start
        steps = []
        for s in order:
            steps.append(f"|{prev}->{s}|={abs(s - prev)}")
            prev = s
        print(f"      Seek steps:   {', '.join(steps[:4])}")
        if len(steps) > 4:
            print(f"                    {', '.join(steps[4:])}")
        print(f"      Total seek:   {seek} sectors")
        print()

    # Summary
    best = min(result.items(), key=lambda x: x[1]["total_seek"]
               if isinstance(x[1], dict) and "total_seek" in x[1]
               else float("inf"))
    print(f"  Best algorithm for this workload: {best[0].upper()} "
          f"(seek={best[1]['total_seek']})")
    print("  Note: SCAN/C-SCAN shine on HDDs. For NVMe, FIFO (none) is")
    print("  preferred because scheduling overhead > seek savings.")

    return result


def solution_2(requests=None, merge_threshold=8):
    """I/O merge simulator."""
    if requests is None:
        requests = [
            (100, 8), (108, 8), (200, 4), (204, 4), (208, 4),
            (300, 8), (116, 4), (50, 8), (58, 2),
        ]

    original_count = len(requests)

    # Sort by start sector
    sorted_reqs = sorted(requests, key=lambda x: x[0])

    # Merge pass
    merged = []
    for start, count in sorted_reqs:
        if merged:
            prev_start, prev_count = merged[-1]
            prev_end = prev_start + prev_count
            # Check if this request can be merged (back merge)
            if start <= prev_end + merge_threshold:
                # Extend the previous request
                new_end = max(prev_end, start + count)
                merged[-1] = (prev_start, new_end - prev_start)
                continue
        merged.append((start, count))

    merged_count = len(merged)
    merges_performed = original_count - merged_count

    result = {
        "original_requests": requests,
        "merged_requests": merged,
        "original_count": original_count,
        "merged_count": merged_count,
        "merges_performed": merges_performed,
        "merge_ratio": original_count / merged_count if merged_count > 0 else 0,
    }

    # Display
    print(f"  I/O Merge Simulator (threshold={merge_threshold} sectors)")
    print()
    print(f"    Original requests ({original_count}):")
    for start, count in sorted_reqs:
        end = start + count - 1
        bar = "#" * min(count, 30)
        print(f"      sectors {start:>4}-{end:>4} ({count:>3} sectors)  {bar}")

    print()
    print(f"    After merging ({merged_count} requests, "
          f"{merges_performed} merges):")
    for start, count in merged:
        end = start + count - 1
        bar = "#" * min(count, 30)
        print(f"      sectors {start:>4}-{end:>4} ({count:>3} sectors)  {bar}")

    print()
    print(f"    Merge ratio: {result['merge_ratio']:.1f}x "
          f"({original_count} -> {merged_count} requests)")
    print("    Fewer, larger I/Os reduce per-request overhead and improve")
    print("    throughput. The block layer does this automatically.")

    return result


def solution_3(file_size_mb=32, block_size=4096, num_reads=2000):
    """Sequential vs random I/O benchmark."""
    print(f"  Sequential vs Random I/O Benchmark")
    print(f"    File size: {file_size_mb} MB, block size: {block_size} bytes, "
          f"reads: {num_reads}")
    print()

    # Step 1: create temp file
    fd_tmp, tmp_path = tempfile.mkstemp(prefix="bio_bench_")
    file_size = file_size_mb * 1024 * 1024

    print("    Creating test file...", end="", flush=True)
    # Write in chunks to avoid huge memory allocation
    chunk_size = 1024 * 1024  # 1 MB
    zeros = b"\x00" * chunk_size
    written = 0
    while written < file_size:
        to_write = min(chunk_size, file_size - written)
        os.write(fd_tmp, zeros[:to_write])
        written += to_write
    os.fsync(fd_tmp)
    os.close(fd_tmp)
    print(" done.")

    max_offset = file_size - block_size
    if max_offset < 0:
        max_offset = 0

    # Step 2: Sequential read
    print("    Running sequential read benchmark...", end="", flush=True)
    fd = os.open(tmp_path, os.O_RDONLY)
    start_time = time.perf_counter()
    bytes_read_seq = 0
    for _ in range(num_reads):
        data = os.read(fd, block_size)
        if not data:
            os.lseek(fd, 0, os.SEEK_SET)  # wrap around
            data = os.read(fd, block_size)
        bytes_read_seq += len(data)
    seq_elapsed = time.perf_counter() - start_time
    os.close(fd)
    seq_mbps = (bytes_read_seq / (1024 * 1024)) / seq_elapsed if seq_elapsed > 0 else 0
    print(f" {seq_elapsed:.3f}s, {seq_mbps:.1f} MB/s")

    # Step 3: Random read
    print("    Running random read benchmark...", end="", flush=True)
    fd = os.open(tmp_path, os.O_RDONLY)
    # Pre-generate random offsets to avoid timing random.randint
    offsets = [random.randint(0, max_offset) for _ in range(num_reads)]
    start_time = time.perf_counter()
    bytes_read_rnd = 0
    for offset in offsets:
        os.lseek(fd, offset, os.SEEK_SET)
        data = os.read(fd, block_size)
        bytes_read_rnd += len(data)
    rnd_elapsed = time.perf_counter() - start_time
    os.close(fd)
    rnd_mbps = (bytes_read_rnd / (1024 * 1024)) / rnd_elapsed if rnd_elapsed > 0 else 0
    print(f" {rnd_elapsed:.3f}s, {rnd_mbps:.1f} MB/s")

    # Step 4: Compute ratio
    ratio = seq_mbps / rnd_mbps if rnd_mbps > 0 else float("inf")

    print()
    print(f"    Results:")
    print(f"      Sequential: {seq_mbps:>8.1f} MB/s  ({seq_elapsed:.3f}s)")
    print(f"      Random:     {rnd_mbps:>8.1f} MB/s  ({rnd_elapsed:.3f}s)")
    print(f"      Seq/Random: {ratio:>8.1f}x")
    print()
    if ratio < 5:
        print("    Low ratio suggests SSD or cached data (typical for NVMe).")
        print("    HFT implication: 'none' scheduler is optimal since there")
        print("    is little benefit to reordering requests.")
    else:
        print("    High ratio suggests HDD or cold cache.")
        print("    I/O schedulers like SCAN/mq-deadline help by reducing")
        print("    seek distances for HDDs.")

    # Cleanup
    os.unlink(tmp_path)

    return {
        "file_size_mb": file_size_mb,
        "block_size": block_size,
        "sequential_mb_per_sec": round(seq_mbps, 2),
        "random_mb_per_sec": round(rnd_mbps, 2),
        "seq_to_random_ratio": round(ratio, 2),
        "num_reads": num_reads,
    }


def solution_4():
    """Read system I/O parameters."""
    results = []
    system_name = platform.system()

    print("  System Block I/O Parameters:")
    print()

    if system_name == "Linux":
        sys_block = "/sys/block"
        skip_prefixes = ("loop", "ram", "dm-")
        try:
            devices = sorted(os.listdir(sys_block))
        except OSError:
            devices = []
            print("    Cannot read /sys/block/")

        for dev in devices:
            if any(dev.startswith(p) for p in skip_prefixes):
                continue

            dev_path = os.path.join(sys_block, dev, "queue")
            if not os.path.isdir(dev_path):
                continue

            info = {"device": dev, "scheduler": "N/A", "queue_depth": 0,
                    "read_ahead_kb": 0, "rotational": True, "block_size": 0}

            param_files = {
                "scheduler": "scheduler",
                "queue_depth": "nr_requests",
                "read_ahead_kb": "read_ahead_kb",
                "rotational": "rotational",
                "block_size": "logical_block_size",
            }

            for key, filename in param_files.items():
                fpath = os.path.join(dev_path, filename)
                try:
                    with open(fpath) as f:
                        val = f.read().strip()
                    if key == "scheduler":
                        # Format: "none [mq-deadline] kyber bfq"
                        # Active scheduler is in brackets
                        if "[" in val:
                            active = val.split("[")[1].split("]")[0]
                            info[key] = active
                        else:
                            info[key] = val
                    elif key == "rotational":
                        info[key] = val == "1"
                    else:
                        info[key] = int(val)
                except (OSError, ValueError, IndexError):
                    pass

            results.append(info)
            dev_type = "HDD" if info["rotational"] else "SSD/NVMe"
            print(f"    /dev/{dev} ({dev_type}):")
            print(f"      Scheduler:       {info['scheduler']}")
            print(f"      Queue depth:     {info['queue_depth']}")
            print(f"      Read-ahead:      {info['read_ahead_kb']} KB")
            print(f"      Block size:      {info['block_size']} bytes")
            print()

    elif system_name == "Darwin":
        print("    macOS does not expose sysfs-style I/O parameters.")
        print("    Gathering info via diskutil and system_profiler...\n")

        # Get basic disk info
        try:
            result = subprocess.run(
                ["diskutil", "list"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                # Parse device names (lines starting with /dev/disk)
                for line in result.stdout.splitlines():
                    line = line.strip()
                    if line.startswith("/dev/disk"):
                        dev_name = line.split()[0].replace("/dev/", "")
                        # Get detailed info for this device
                        info = {"device": dev_name, "scheduler": "N/A",
                                "queue_depth": 0, "read_ahead_kb": 0,
                                "rotational": False, "block_size": 0}
                        try:
                            detail = subprocess.run(
                                ["diskutil", "info", dev_name],
                                capture_output=True, text=True, timeout=10
                            )
                            if detail.returncode == 0:
                                for dline in detail.stdout.splitlines():
                                    if "Device Block Size" in dline:
                                        parts = dline.split(":")
                                        if len(parts) > 1:
                                            val = parts[1].strip().split()[0]
                                            try:
                                                info["block_size"] = int(val)
                                            except ValueError:
                                                pass
                                    elif "Solid State" in dline:
                                        if "Yes" in dline:
                                            info["rotational"] = False
                                        elif "No" in dline:
                                            info["rotational"] = True
                        except (subprocess.TimeoutExpired, FileNotFoundError):
                            pass

                        results.append(info)
                        dev_type = "HDD" if info["rotational"] else "SSD/NVMe"
                        print(f"    {dev_name} ({dev_type}):")
                        print(f"      Block size: {info['block_size']} bytes")
                        print(f"      Scheduler:  {info['scheduler']} "
                              f"(macOS uses its own I/O scheduling)")
                        print()
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("    diskutil not available.")

        if not results:
            print("    No block device info could be gathered.")
            print("    On macOS, I/O scheduling is handled internally")
            print("    by the IOKit framework, not via pluggable schedulers.")

    print("  HFT tuning recommendations:")
    print("    - NVMe: use 'none' scheduler (echo none > scheduler)")
    print("    - Increase nr_requests for high-throughput workloads")
    print("    - Set read_ahead_kb=0 for random-access patterns")
    print("    - For market data logging: high read_ahead_kb for sequential")
    print("    - Check with: cat /sys/block/<dev>/queue/scheduler")

    return results


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 44: BLOCK I/O")
    print("=" * 60)

    print("\n--- Solution 1: I/O Scheduler Simulator ---")
    solution_1()

    print("\n--- Solution 2: I/O Merge Simulator ---")
    solution_2()

    print("\n--- Solution 3: Sequential vs Random I/O Benchmark ---")
    print("  (This may take a few seconds...)")
    solution_3()

    print("\n--- Solution 4: System I/O Parameters ---")
    solution_4()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
