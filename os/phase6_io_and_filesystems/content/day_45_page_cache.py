#!/usr/bin/env python3
"""
Day 45 - Page Cache: The Kernel's Transparent Disk-to-RAM Accelerator

================================================================================
THEORY
================================================================================

The page cache is the kernel's mechanism for caching disk contents in RAM.
Every buffered read and write passes through it. It sits transparently between
userspace and the block device layer, accelerating repeated access and batching
writes for efficiency.

Key concepts:
  - Page: the smallest unit of memory the kernel manages (typically 4 KB).
  - Buffered I/O: the default mode. read()/write() interact with the page cache,
    not the disk directly.
  - Direct I/O (O_DIRECT): bypasses the page cache entirely, going straight to
    disk. Used when deterministic latency matters more than throughput.

How reads work:
  1. Userspace calls read().
  2. Kernel checks page cache for the requested page.
  3. Cache hit  -> copy data from RAM to userspace buffer. Fast.
     Cache miss -> allocate page, read from disk, populate cache, copy to user.
  4. Readahead logic may pre-fetch subsequent pages if sequential access is
     detected.

How writes work:
  1. Userspace calls write().
  2. Kernel writes data into page cache and marks the page "dirty".
  3. Control returns to userspace immediately (write appears instant).
  4. Background writeback threads (pdflush / flush-* kworkers) asynchronously
     flush dirty pages to disk based on tunable thresholds.


                          PAGE CACHE ARCHITECTURE
    ======================================================================

    +------------------+       read()        +---------------------+
    |   Userspace      | ------------------> |                     |
    |   Application    |       write()       |    Page Cache       |
    |   (buffers)      | <------------------ |    (in RAM)         |
    +------------------+                     |                     |
                                             | +------+ +------+  |
                                             | |page 0| |page 1|  |  Readahead
                                             | |clean | |dirty | <--- prefetches
                                             | +------+ +------+  |   upcoming
                                             | +------+ +------+  |   pages
                                             | |page 2| |page 3|  |
                                             | |dirty | |clean |  |
                                             | +------+ +------+  |
                                             +----------+----------+
                                                        |
                                          writeback     |  block I/O
                                          (async flush) |  (read miss)
                                                        v
                                             +---------------------+
                                             |   Block Device      |
                                             |   (SSD / HDD)       |
                                             +---------------------+


    WRITE PATH (detail):
    ~~~~~~~~~~~~~~~~~~~~
    write() --> page cache (mark dirty) --> return to userspace
                      |
                      +---> writeback thread wakes periodically
                      |     flushes oldest dirty pages to disk
                      |
                      +---> if dirty_ratio is hit:
                            SYNCHRONOUS writeback -- process BLOCKS
                            *** THIS CAUSES LATENCY SPIKES ***

READAHEAD: kernel detects sequential access, pre-fetches pages ahead of demand.
Controlled by /sys/block/<dev>/queue/read_ahead_kb (default 128 KB = 32 pages).

WRITEBACK TUNABLES (/proc/sys/vm/):
  dirty_ratio             % RAM before SYNC writeback (process blocks). Def: 20%
  dirty_background_ratio  % RAM before ASYNC writeback starts. Default: 10%
  dirty_expire_centisecs  Max dirty page age before flush. Default: 3000 (30s)
  dirty_writeback_centisecs  Writeback thread wakeup interval. Default: 500 (5s)

DROP CACHES (Linux, requires root):
  echo 1 > /proc/sys/vm/drop_caches   -- free page cache
  echo 2 > /proc/sys/vm/drop_caches   -- free dentries and inodes
  echo 3 > /proc/sys/vm/drop_caches   -- free all of the above


================================================================================
INTERVIEW Q&A
================================================================================

Q1: Why is the second read of a file so much faster than the first?

A1: The first read causes a cache miss -- the kernel must issue I/O to the block
    device, wait for the disk to respond, copy data into a newly allocated page
    cache page, then copy it to userspace. The second read hits the page cache
    (the data is already in RAM), so it is a simple memory-to-memory copy. The
    speed difference is RAM bandwidth (~10-50 GB/s) vs disk bandwidth (SSD:
    ~500 MB/s-7 GB/s, HDD: ~100-200 MB/s). For an HDD, the second read can be
    100x faster.

Q2: What happens when dirty_ratio is reached?

A2: The process performing the write is forced into synchronous writeback. It
    blocks in the kernel, flushing dirty pages to disk until the dirty page
    count drops below the threshold. This is a major source of latency spikes
    in production systems. In HFT, this can cause multi-millisecond stalls in
    logging paths -- catastrophic for strategies requiring sub-microsecond
    determinism.

Q3: When would you want to bypass the page cache entirely?

A3: Three main scenarios:
    (a) Deterministic latency: HFT logging and order entry use O_DIRECT to
        avoid page cache eviction storms and writeback-induced stalls.
    (b) One-shot data: if data is read once and never again (e.g., streaming
        ingest), caching wastes RAM and may evict useful cached pages.
    (c) Application-managed caching: databases (PostgreSQL, MySQL InnoDB) often
        manage their own buffer pools and use O_DIRECT so data is not cached
        twice (once in the DB buffer pool, once in the page cache).

Q4: What is the readahead mechanism and when does it help or hurt?

A4: When the kernel detects sequential reads (consecutive page faults on
    adjacent pages), it issues asynchronous read-ahead I/O for upcoming pages.
    The readahead window starts small and grows as sequential access continues
    (up to read_ahead_kb). This dramatically improves throughput for sequential
    workloads (log replay, market data replay). It hurts for random workloads
    because the pre-fetched pages are never used -- wasting I/O bandwidth and
    polluting the page cache.

Q5: How does the page cache interact with mmap()?

A5: mmap() maps page cache pages directly into the process's virtual address
    space. Reads and writes go through page faults -> the kernel populates page
    cache pages on demand. This avoids the read()/write() copy from kernel
    buffer to userspace buffer. The same dirty-page writeback mechanism applies:
    modified mmap'd pages are marked dirty and flushed asynchronously. This is
    why msync() exists -- to force dirty mmap'd pages to disk.


================================================================================
HFT RELEVANCE
================================================================================

1. First-read penalty: The first read of a market data replay file hits disk.
   Subsequent reads are served from page cache at RAM speed. This means backtests
   can show artificially good I/O performance after the first run unless the
   cache is dropped between runs.

2. Writeback latency spikes: When dirty_ratio is hit, the writing thread blocks
   for synchronous writeback. If your logging thread hits this, your entire
   trading loop stalls. HFT firms tune dirty_ratio and dirty_background_ratio
   aggressively, or bypass the page cache entirely with O_DIRECT.

3. O_DIRECT for deterministic I/O: Many HFT systems open log files with
   O_DIRECT + O_SYNC to get predictable write latency. The trade-off is lower
   throughput, but latency variance drops dramatically.

4. Page cache pollution: Large sequential scans (end-of-day analytics, log
   rotation) can evict hot pages from the cache, causing unexpected latency
   for the trading process. Linux provides fadvise(POSIX_FADV_DONTNEED) to
   hint that pages should be evicted after use.

5. NUMA effects: On multi-socket servers, page cache pages are allocated on
   the NUMA node of the faulting CPU. If trading threads migrate across sockets,
   they may access remote-node page cache pages, adding ~100ns latency per
   access.

================================================================================
"""

import os
import sys
import time
import struct
import random
import platform
import tempfile
import subprocess
import shutil
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def section(title: str) -> None:
    width = 72
    print(f"\n{'=' * width}")
    print(f"  {title}")
    print(f"{'=' * width}\n")


def humanize_bytes(n: int) -> str:
    """Return a human-readable byte string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def read_proc_file(path: str) -> str:
    """Read a /proc or /sys file, return stripped content or None."""
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except (FileNotFoundError, PermissionError):
        return None


# ============================================================================
# DEMO 1: Page Cache Effect -- First Read vs. Second Read
# ============================================================================

def demo_page_cache_effect():
    """
    Create a temp file, read it twice, measure the time difference.

    The first read may or may not come from disk depending on OS caching
    behavior during the write. To make the effect more visible, we flush
    caches between creating the file and the first read (Linux only,
    requires root). On macOS, we use purge if available.

    Even without cache-drop privileges, the second read is typically faster
    because the page cache is fully warm.
    """
    section("DEMO 1: Page Cache Effect -- First vs. Second Read")

    file_size = 64 * 1024 * 1024  # 64 MB
    print(f"Creating a {humanize_bytes(file_size)} test file...")

    tmpdir = tempfile.mkdtemp(prefix="pagecache_demo_")
    filepath = os.path.join(tmpdir, "testfile.bin")

    try:
        # Write the test file
        with open(filepath, "wb") as f:
            # Write in 1 MB chunks
            chunk = os.urandom(1024 * 1024)
            for _ in range(file_size // (1024 * 1024)):
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())

        # Attempt to drop caches so the first read is a true cold read
        cache_dropped = False
        if IS_LINUX:
            try:
                os.sync()
                with open("/proc/sys/vm/drop_caches", "w") as f:
                    f.write("3\n")
                cache_dropped = True
                print("  [Linux] Dropped page cache via /proc/sys/vm/drop_caches")
            except PermissionError:
                print("  [Linux] Cannot drop caches (not root). Results may be muted.")
        elif IS_MACOS:
            if shutil.which("purge"):
                try:
                    subprocess.run(["purge"], check=True, capture_output=True)
                    cache_dropped = True
                    print("  [macOS] Dropped page cache via 'purge'")
                except (subprocess.CalledProcessError, PermissionError):
                    print("  [macOS] Cannot run 'purge'. Results may be muted.")
            else:
                print("  [macOS] 'purge' not found. Results may be muted.")

        buf = bytearray(1024 * 1024)  # 1 MB read buffer

        # First read (cold -- ideally from disk)
        t0 = time.perf_counter_ns()
        with open(filepath, "rb") as f:
            while f.readinto(buf):
                pass
        t1 = time.perf_counter_ns()
        cold_ns = t1 - t0

        # Second read (warm -- from page cache)
        t0 = time.perf_counter_ns()
        with open(filepath, "rb") as f:
            while f.readinto(buf):
                pass
        t1 = time.perf_counter_ns()
        warm_ns = t1 - t0

        cold_ms = cold_ns / 1e6
        warm_ms = warm_ns / 1e6
        speedup = cold_ms / warm_ms if warm_ms > 0 else float("inf")

        print(f"\n  First read  (cold): {cold_ms:>10.2f} ms")
        print(f"  Second read (warm): {warm_ms:>10.2f} ms")
        print(f"  Speedup:            {speedup:>10.1f}x")
        if cache_dropped:
            print(f"\n  The first read went to disk; the second was served from")
            print(f"  page cache (RAM). The {speedup:.1f}x speedup demonstrates the")
            print(f"  page cache's transparent acceleration.")
        else:
            print(f"\n  Note: caches were not dropped, so both reads may have been")
            print(f"  partially cached. On a production system with root access,")
            print(f"  the difference would be much larger.")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ============================================================================
# DEMO 2: Parse Memory Info -- Cached, Dirty, Writeback
# ============================================================================

def demo_memory_info():
    """
    Show page-cache-related memory statistics.
    Linux: parse /proc/meminfo
    macOS: parse vm_stat output
    """
    section("DEMO 2: Page Cache Memory Statistics")

    if IS_LINUX:
        _demo_memory_info_linux()
    elif IS_MACOS:
        _demo_memory_info_macos()
    else:
        print(f"  Unsupported platform: {platform.system()}")


def _demo_memory_info_linux():
    """Parse /proc/meminfo for page cache related fields."""
    print("  Source: /proc/meminfo\n")

    fields_of_interest = [
        "MemTotal",
        "MemFree",
        "MemAvailable",
        "Cached",
        "Buffers",
        "Dirty",
        "Writeback",
        "SwapCached",
        "Active(file)",
        "Inactive(file)",
    ]

    try:
        with open("/proc/meminfo", "r") as f:
            meminfo_lines = f.readlines()
    except FileNotFoundError:
        print("  /proc/meminfo not found (are you on Linux?)")
        return

    meminfo = {}
    for line in meminfo_lines:
        parts = line.split(":")
        if len(parts) == 2:
            key = parts[0].strip()
            val = parts[1].strip()
            meminfo[key] = val

    max_key_len = max(len(k) for k in fields_of_interest)
    for field in fields_of_interest:
        value = meminfo.get(field, "N/A")
        print(f"  {field:<{max_key_len + 2}} {value}")

    # Explain key fields
    cached_str = meminfo.get("Cached", "0 kB")
    dirty_str = meminfo.get("Dirty", "0 kB")
    print(f"\n  Interpretation:")
    print(f"    Cached = {cached_str}")
    print(f"      -> This is RAM used by the page cache for file data.")
    print(f"    Dirty = {dirty_str}")
    print(f"      -> Pages modified in cache but NOT yet written to disk.")
    print(f"      -> These pages represent potential data loss on power failure.")


def _demo_memory_info_macos():
    """Parse vm_stat output for page cache related fields."""
    print("  Source: vm_stat\n")

    try:
        result = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("  Could not run vm_stat.")
        return

    # Parse page size from the first line
    lines = result.stdout.strip().split("\n")
    page_size = 4096  # default
    if "page size of" in lines[0]:
        try:
            page_size = int(lines[0].split("page size of")[1].split("bytes")[0].strip())
        except (ValueError, IndexError):
            pass

    print(f"  Page size: {page_size} bytes\n")

    # Parse all fields
    stats = {}
    for line in lines[1:]:
        if ":" in line:
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip().rstrip(".")
            try:
                stats[key] = int(val)
            except ValueError:
                pass

    fields_display = [
        ("Pages free", "Free RAM"),
        ("Pages active", "Recently accessed pages"),
        ("Pages inactive", "Not recently accessed (eviction candidates)"),
        ("Pages speculative", "Speculatively allocated"),
        ("Pages wired down", "Kernel/locked pages (not evictable)"),
        ("File-backed pages", "Page cache (file data in RAM)"),
        ("Pages purgeable", "Can be reclaimed without I/O"),
        ("Pages occupied by compressor", "Compressed memory"),
    ]

    max_label = max(len(label) for _, label in fields_display)
    for stat_key, label in fields_display:
        pages = stats.get(stat_key, 0)
        size = pages * page_size
        print(f"  {label:<{max_label + 2}} {pages:>12,} pages  ({humanize_bytes(size):>10})")

    file_backed = stats.get("File-backed pages", 0) * page_size
    print(f"\n  Interpretation:")
    print(f"    File-backed pages = {humanize_bytes(file_backed)}")
    print(f"      -> This is the macOS equivalent of Linux 'Cached'.")
    print(f"      -> It is RAM used to cache file contents (the page cache).")


# ============================================================================
# DEMO 3: Monitor Dirty Pages During Writes
# ============================================================================

def demo_dirty_pages():
    """
    Write data continuously and observe dirty page count rising then being
    flushed by writeback threads.
    """
    section("DEMO 3: Monitor Dirty Pages During Writes")

    if not IS_LINUX:
        print("  This demo requires Linux /proc/meminfo to track dirty pages.")
        print("  On macOS, dirty page tracking is not exposed via vm_stat.\n")
        print("  Concept: When you write data, the kernel marks page cache")
        print("  pages as 'dirty'. Background writeback threads flush them")
        print("  to disk periodically. If you write faster than writeback,")
        print("  dirty pages accumulate until dirty_background_ratio triggers")
        print("  async flush, or dirty_ratio triggers synchronous flush.\n")

        # Show a simulated illustration
        print("  Simulated dirty page timeline:")
        print("  +---------+------------+----------------------------------+")
        print("  | Time(s) | Dirty (MB) | Event                            |")
        print("  +---------+------------+----------------------------------+")
        print("  |   0.0   |       0    | Start writing                    |")
        print("  |   1.0   |      50    | Dirty pages accumulating         |")
        print("  |   2.0   |     120    | dirty_background_ratio hit       |")
        print("  |   2.0   |     120    | -> async writeback starts        |")
        print("  |   3.0   |     100    | Writeback draining dirty pages   |")
        print("  |   4.0   |      60    | Still draining                   |")
        print("  |   5.0   |       5    | Mostly flushed                   |")
        print("  |   6.0   |       0    | All clean                        |")
        print("  +---------+------------+----------------------------------+")
        return

    def get_dirty_kb() -> int:
        """Read current dirty page count from /proc/meminfo."""
        content = read_proc_file("/proc/meminfo")
        if content is None:
            return -1
        for line in content.split("\n"):
            if line.startswith("Dirty:"):
                parts = line.split()
                return int(parts[1])  # value in kB
        return -1

    tmpdir = tempfile.mkdtemp(prefix="dirty_demo_")
    filepath = os.path.join(tmpdir, "dirty_test.bin")

    try:
        chunk = os.urandom(4 * 1024 * 1024)  # 4 MB chunks
        write_count = 20  # 80 MB total
        interval = 0.2  # seconds between writes

        print(f"  Writing {write_count} x {humanize_bytes(len(chunk))} chunks with"
              f" {interval}s intervals")
        print(f"  Monitoring /proc/meminfo Dirty field...\n")
        print(f"  {'Chunk':>5}  {'Dirty (kB)':>12}  {'Bar':}")
        print(f"  {'-'*5}  {'-'*12}  {'-'*40}")

        fd = os.open(filepath, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)

        for i in range(write_count):
            os.write(fd, chunk)
            dirty_kb = get_dirty_kb()
            bar_len = min(dirty_kb // 1024, 40)  # 1 char per MB
            bar = "#" * bar_len
            print(f"  {i+1:>5}  {dirty_kb:>12,}  {bar}")
            time.sleep(interval)

        os.close(fd)

        # Wait and watch dirty pages drain
        print(f"\n  Waiting for writeback to flush dirty pages...")
        for i in range(10):
            time.sleep(0.5)
            dirty_kb = get_dirty_kb()
            bar_len = min(dirty_kb // 1024, 40)
            bar = "#" * bar_len
            print(f"  +{(i+1)*0.5:.1f}s  {dirty_kb:>12,}  {bar}")
            if dirty_kb < 100:
                print(f"  Dirty pages flushed.")
                break
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ============================================================================
# DEMO 4: Readahead Effect -- Sequential vs. Random Reads
# ============================================================================

def demo_readahead():
    """
    Compare sequential vs random read performance on the same file.
    Sequential reads benefit from readahead; random reads defeat it.
    """
    section("DEMO 4: Readahead Effect -- Sequential vs. Random Reads")

    file_size = 64 * 1024 * 1024  # 64 MB
    page_size = os.sysconf("SC_PAGESIZE") if hasattr(os, "sysconf") else 4096
    num_pages = file_size // page_size
    read_count = num_pages  # read every page once

    print(f"  File size:  {humanize_bytes(file_size)}")
    print(f"  Page size:  {page_size} bytes")
    print(f"  Pages:      {num_pages:,}")
    print(f"  Read count: {read_count:,} pages (entire file)\n")

    tmpdir = tempfile.mkdtemp(prefix="readahead_demo_")
    filepath = os.path.join(tmpdir, "readahead_test.bin")

    try:
        # Create file
        print("  Creating test file...")
        with open(filepath, "wb") as f:
            chunk = os.urandom(1024 * 1024)
            for _ in range(file_size // (1024 * 1024)):
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())

        # Warm the page cache by reading the entire file once
        print("  Warming page cache...")
        with open(filepath, "rb") as f:
            while f.read(1024 * 1024):
                pass

        # Generate page offsets
        sequential_offsets = list(range(num_pages))
        random_offsets = list(range(num_pages))
        random.shuffle(random_offsets)

        # Sequential read (benefits from readahead and prefetch)
        print("  Running sequential read...")
        buf = bytearray(page_size)
        fd = os.open(filepath, os.O_RDONLY)
        t0 = time.perf_counter_ns()
        for page_idx in sequential_offsets:
            os.pread(fd, page_size, page_idx * page_size)
        t1 = time.perf_counter_ns()
        os.close(fd)
        seq_ns = t1 - t0

        # Random read (defeats readahead, cache hits but bad prefetch)
        print("  Running random read...")
        fd = os.open(filepath, os.O_RDONLY)
        t0 = time.perf_counter_ns()
        for page_idx in random_offsets:
            os.pread(fd, page_size, page_idx * page_size)
        t1 = time.perf_counter_ns()
        os.close(fd)
        rand_ns = t1 - t0

        seq_ms = seq_ns / 1e6
        rand_ms = rand_ns / 1e6
        ratio = rand_ms / seq_ms if seq_ms > 0 else float("inf")

        seq_bw = file_size / (seq_ns / 1e9) if seq_ns > 0 else 0
        rand_bw = file_size / (rand_ns / 1e9) if rand_ns > 0 else 0

        print(f"\n  Results (both from page cache -- same data, different order):")
        print(f"  {'':30} {'Time (ms)':>12} {'Bandwidth':>14}")
        print(f"  {'-'*30} {'-'*12} {'-'*14}")
        print(f"  {'Sequential read':<30} {seq_ms:>12.2f} {humanize_bytes(int(seq_bw)):>11}/s")
        print(f"  {'Random read':<30} {rand_ms:>12.2f} {humanize_bytes(int(rand_bw)):>11}/s")
        print(f"  {'Random / Sequential ratio':<30} {ratio:>12.2f}x slower")

        print(f"\n  Why random is slower even from cache:")
        print(f"    - Sequential access has perfect spatial locality -> CPU cache")
        print(f"      lines and TLB entries are used efficiently.")
        print(f"    - Random access causes TLB misses and CPU cache misses.")
        print(f"    - On cold reads (not from page cache), the effect is much")
        print(f"      larger because readahead pre-fetches pages for sequential")
        print(f"      reads but every random read is a separate disk I/O.")
        print(f"    - HFT lesson: always prefer sequential I/O for market data")
        print(f"      files and log replay.")

        if IS_LINUX:
            ra_path = None
            # Find a block device readahead setting to display
            try:
                for dev in os.listdir("/sys/block"):
                    candidate = f"/sys/block/{dev}/queue/read_ahead_kb"
                    if os.path.exists(candidate):
                        ra_path = candidate
                        break
            except OSError:
                pass

            if ra_path:
                ra_kb = read_proc_file(ra_path)
                print(f"\n  Current readahead setting:")
                print(f"    {ra_path} = {ra_kb} KB")
                print(f"    (That is {int(ra_kb)//4} pages of 4 KB each)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ============================================================================
# DEMO 5: Page Cache Tunables
# ============================================================================

def demo_tunables():
    """
    Display current page cache / writeback tunables.
    Linux: read /proc/sys/vm/dirty_* files
    macOS: show sysctl equivalents
    """
    section("DEMO 5: Page Cache Tunables")

    if IS_LINUX:
        _demo_tunables_linux()
    elif IS_MACOS:
        _demo_tunables_macos()
    else:
        print(f"  Unsupported platform: {platform.system()}")


def _demo_tunables_linux():
    """Read and explain /proc/sys/vm/dirty_* tunables."""
    print("  Source: /proc/sys/vm/\n")

    tunables = [
        (
            "/proc/sys/vm/dirty_ratio",
            "Max % of RAM for dirty pages before SYNC writeback",
            "When hit, the writing process BLOCKS until pages are flushed.\n"
            "                          HFT: set low (5-10%) to avoid latency spikes.",
        ),
        (
            "/proc/sys/vm/dirty_background_ratio",
            "% of RAM before ASYNC writeback starts",
            "Background threads start flushing when dirty pages exceed this.\n"
            "                          HFT: set low (2-5%) to keep dirty pages minimal.",
        ),
        (
            "/proc/sys/vm/dirty_expire_centisecs",
            "Max age of dirty page before writeback (centisecs)",
            "Pages older than this become eligible for flushing.\n"
            "                          Default 3000 = 30 seconds.",
        ),
        (
            "/proc/sys/vm/dirty_writeback_centisecs",
            "Writeback thread wakeup interval (centisecs)",
            "How often the kernel checks for expired dirty pages.\n"
            "                          Default 500 = 5 seconds.",
        ),
        (
            "/proc/sys/vm/dirty_bytes",
            "Absolute bytes limit for dirty pages (overrides ratio)",
            "If non-zero, overrides dirty_ratio with an absolute byte count.\n"
            "                          Useful for fine-grained control.",
        ),
        (
            "/proc/sys/vm/dirty_background_bytes",
            "Absolute bytes for background writeback (overrides ratio)",
            "If non-zero, overrides dirty_background_ratio.",
        ),
    ]

    max_path_len = max(len(t[0]) for t in tunables)

    for path, description, detail in tunables:
        value = read_proc_file(path)
        if value is None:
            value = "(not available)"
        print(f"  {path}")
        print(f"    Value:   {value}")
        print(f"    Meaning: {description}")
        print(f"    Detail:  {detail}")
        print()

    # Also show total memory for context
    memtotal = read_proc_file("/proc/meminfo")
    if memtotal:
        for line in memtotal.split("\n"):
            if line.startswith("MemTotal:"):
                total_kb = int(line.split()[1])
                total_bytes = total_kb * 1024
                dirty_ratio = read_proc_file("/proc/sys/vm/dirty_ratio")
                bg_ratio = read_proc_file("/proc/sys/vm/dirty_background_ratio")
                if dirty_ratio and bg_ratio:
                    sync_threshold = total_bytes * int(dirty_ratio) // 100
                    async_threshold = total_bytes * int(bg_ratio) // 100
                    print(f"  With {humanize_bytes(total_bytes)} total RAM:")
                    print(f"    dirty_ratio={dirty_ratio}% -> sync writeback at"
                          f" {humanize_bytes(sync_threshold)} dirty")
                    print(f"    dirty_background_ratio={bg_ratio}% -> async writeback at"
                          f" {humanize_bytes(async_threshold)} dirty")
                break

    # Show readahead for block devices
    print(f"\n  Readahead settings (per block device):")
    try:
        for dev in sorted(os.listdir("/sys/block")):
            ra_path = f"/sys/block/{dev}/queue/read_ahead_kb"
            ra_val = read_proc_file(ra_path)
            if ra_val is not None:
                print(f"    /sys/block/{dev}: {ra_val} KB")
    except OSError:
        print(f"    (Could not list /sys/block)")


def _demo_tunables_macos():
    """Show macOS equivalent tuning via sysctl."""
    print("  macOS does not expose dirty page tunables via /proc.\n"
          "  Using sysctl to show relevant VM parameters.\n")

    sysctl_keys = [
        "vm.pagesize",
        "vm.pages",
        "vm.page_free_count",
        "kern.maxvnodes",
        "vm.swapusage",
        "kern.memorystatus_level",
    ]

    for key in sysctl_keys:
        try:
            result = subprocess.run(
                ["sysctl", key],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                print(f"  {result.stdout.strip()}")
            else:
                print(f"  {key}: (not available)")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print(f"  {key}: (could not run sysctl)")

    print(f"\n  macOS Unified Buffer Cache (UBC) notes:")
    print(f"    - macOS uses a unified buffer cache similar to Linux's page cache.")
    print(f"    - It is less tunable than Linux. Apple does not expose dirty_ratio")
    print(f"      equivalents.")
    print(f"    - The 'purge' command (sudo purge) forces cache eviction for testing.")
    print(f"    - F_NOCACHE fcntl flag is the macOS equivalent of O_DIRECT.")
    print(f"    - For HFT on macOS (rare), use F_NOCACHE on log file descriptors")
    print(f"      to avoid page cache pollution.")


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("=" * 72)
    print("  Day 45: Page Cache -- The Kernel's Disk-to-RAM Accelerator")
    print("=" * 72)
    print(f"\n  Platform: {platform.system()} {platform.release()}")
    print(f"  Python:   {sys.version.split()[0]}")

    if hasattr(os, "sysconf"):
        page_size = os.sysconf("SC_PAGESIZE")
        phys_pages = os.sysconf("SC_PHYS_PAGES")
        total_ram = page_size * phys_pages
        print(f"  Page size: {page_size} bytes")
        print(f"  Total RAM: {humanize_bytes(total_ram)}")
    else:
        print(f"  Page size: (unknown -- os.sysconf not available)")

    demo_page_cache_effect()
    demo_memory_info()
    demo_dirty_pages()
    demo_readahead()
    demo_tunables()

    # ------------------------------------------------------------------
    # KEY TAKEAWAYS
    # ------------------------------------------------------------------
    section("KEY TAKEAWAYS")

    takeaways = [
        "The page cache sits between userspace and disk. All buffered I/O goes "
        "through it. Second reads are served from RAM, not disk.",

        "Dirty pages are modified cache pages not yet written to disk. Writeback "
        "threads flush them asynchronously, but if dirty_ratio is hit, the writing "
        "process BLOCKS (synchronous writeback) -- a major source of latency spikes.",

        "Readahead pre-fetches pages for sequential access patterns. It boosts "
        "throughput for sequential workloads but wastes I/O and cache space for "
        "random workloads.",

        "O_DIRECT bypasses the page cache entirely. HFT systems use it for "
        "deterministic write latency on logging paths. Trade-off: lower throughput "
        "but minimal latency variance.",

        "Tuning: dirty_background_ratio controls when async writeback starts; "
        "dirty_ratio controls when sync writeback kicks in. HFT systems set both "
        "low to avoid accumulating dirty pages.",

        "Page cache pollution from large sequential scans (analytics, backups) can "
        "evict hot data. Use fadvise(POSIX_FADV_DONTNEED) or O_DIRECT for these "
        "workloads to protect the trading process's cache footprint.",

        "For benchmarking: always drop caches between runs "
        "(sync && echo 3 > /proc/sys/vm/drop_caches) or your results will reflect "
        "cache hits, not true I/O performance.",
    ]

    for i, point in enumerate(takeaways, 1):
        # Word-wrap each takeaway at 68 chars with proper indentation
        words = point.split()
        lines = []
        current = f"  {i}. "
        indent = "     "
        for word in words:
            if len(current) + len(word) + 1 > 72:
                lines.append(current)
                current = indent + word
            else:
                current += (" " if current.strip() else "") + word
        lines.append(current)
        print("\n".join(lines))
        print()


# =============================================================================
# FURTHER READING
# =============================================================================
# - LWN, "A discussion on readahead" — how the kernel detects sequential
#   access and prefetches pages into the page cache.
#   https://lwn.net/Articles/897786/
# - LWN, "Toward less-annoying background writeback" — how dirty pages are
#   flushed back to disk and how writeback throttling works.
#   https://lwn.net/Articles/682582/
# - Kernel docs, "Documentation for /proc/sys/vm" — dirty_ratio,
#   dirty_background_ratio, and drop_caches that tune the page cache.
#   https://docs.kernel.org/admin-guide/sysctl/vm.html
# =============================================================================


if __name__ == "__main__":
    main()
