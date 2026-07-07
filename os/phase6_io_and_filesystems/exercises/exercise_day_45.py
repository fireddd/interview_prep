"""
Exercise -- Day 45: Page Cache
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_45.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: You read a 100 MB file twice in quick succession. The second read
    completes 10-50x faster. Why?
    A) The SSD controller cached the file in its internal DRAM
    B) The kernel's page cache already holds the file's pages in RAM,
       so the second read is served entirely from memory
    C) Python's file object internally buffers the entire file
    D) The CPU's L3 cache stored the file data after the first read

Q2: A process writes 500 MB to a file using buffered I/O. The write()
    calls return quickly, but the process suddenly stalls for 200 ms.
    What most likely happened?
    A) The disk firmware triggered a garbage collection cycle
    B) The kernel's dirty page ratio hit dirty_ratio, forcing the
       process to perform SYNCHRONOUS writeback before it can continue
    C) Python's garbage collector ran a full collection cycle
    D) The file system journal was being flushed

Q3: An HFT system reads market data from a file using O_DIRECT.
    Why bypass the page cache?
    A) O_DIRECT makes reads faster by using DMA
    B) To avoid polluting the page cache with data that will not be
       re-read, preserving cache for hot data (e.g., order books)
    C) The page cache cannot handle files larger than physical RAM
    D) O_DIRECT provides stronger durability guarantees than buffered I/O

Q4: The kernel's readahead mechanism pre-fetches 128 KB ahead of a
    sequential read. When does readahead HURT performance?
    A) When reading large files sequentially
    B) When reading small files that fit entirely in one readahead window
    C) When the access pattern is random -- prefetched pages are never
       used, wasting memory bandwidth and evicting useful cache pages
    D) When the file system uses journaling

Q5: A process calls mmap() on a 1 GB file and reads from the mapped
    region. How does mmap interact with the page cache?
    A) mmap bypasses the page cache entirely, like O_DIRECT
    B) mmap creates a private copy of the file in anonymous memory
    C) mmap maps the page cache pages directly into the process's
       address space -- reads/writes go through the same cached pages
    D) mmap loads the entire file into RAM before returning

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The kernel's page cache retains recently-read file data in RAM.
        On the second read, the VFS layer finds the pages already in
        cache (a "cache hit") and copies them to userspace without
        issuing any disk I/O. SSD DRAM caches are much smaller and
        would not hold 100 MB. Python's buffer is typically 8 KB.
        The CPU L3 cache is 10-50 MB at most and not file-aware.

Q2 = B  When dirty pages exceed dirty_ratio (default ~20% of RAM), the
        kernel forces the writing process to block and perform writeback
        itself (synchronous throttling). This is the primary source of
        write-path latency spikes in HFT logging. The safer threshold
        is dirty_background_ratio (~10%), where background flusher
        threads (pdflush/flush-*) handle writeback asynchronously.

Q3 = B  O_DIRECT bypasses the page cache so that one-shot reads (like
        loading a replay file) do not evict pages that the trading
        engine needs to stay hot. It is not inherently faster -- in
        fact, O_DIRECT reads may be slower for sequential workloads
        because they skip readahead. The key benefit is cache isolation.

Q4 = C  Readahead assumes sequential access. Under random I/O, the
        prefetched pages are never touched, wasting DRAM and memory
        bandwidth. Worse, those useless pages may evict hot cached
        data (cache pollution). For random workloads, disable readahead
        with posix_fadvise(FADV_RANDOM) or set readahead to 0.

Q5 = C  mmap establishes a virtual address mapping directly to page
        cache pages. A page fault on first access triggers the kernel
        to load the page from disk into the page cache (if not already
        there) and wire the PTE to that cache page. Multiple processes
        mmapping the same file share the same physical cache pages.
        The file is NOT loaded eagerly -- pages are demand-faulted.
"""

import os
import sys
import time
import mmap
import random
import tempfile
import platform
import subprocess
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Page Cache Benchmark -- Cold vs Warm Read
# =============================================================================
def exercise_1(file_size_mb=50, read_size_kb=64):
    """
    TODO: Demonstrate the page cache by comparing cold vs warm file reads.

    Steps:
        1. Create a temporary file of `file_size_mb` megabytes filled with
           random bytes (use os.urandom for chunks).
        2. Flush the OS page cache for this file:
           - macOS: call `purge` (may require sudo) or use F_NOCACHE
           - Linux: write '3' to /proc/sys/vm/drop_caches (requires sudo)
           - If neither is available, note the limitation and proceed.
        3. Read the entire file in `read_size_kb` KB chunks, measuring
           wall-clock time with time.perf_counter_ns(). This is the
           "cold read" (data comes from disk).
        4. Immediately read the file again in the same chunk size.
           This is the "warm read" (data served from page cache).
        5. Clean up the temporary file.

    Return a dict:
        - "file_size_mb": the file size
        - "cold_read_ms": cold read time in milliseconds
        - "warm_read_ms": warm read time in milliseconds
        - "speedup": cold / warm ratio
        - "read_chunk_kb": the chunk size used
    """
    pass


# =============================================================================
# EXERCISE 2: Page Cache Memory Stats Reader
# =============================================================================
def exercise_2():
    """
    TODO: Read and display page cache / memory statistics from the OS.

    Platform-specific approach:
        Linux: Parse /proc/meminfo for:
            - MemTotal, MemFree, MemAvailable
            - Cached (this is the page cache size)
            - Buffers (block device metadata cache)
            - Dirty (pages waiting to be written back)
            - Writeback (pages currently being written)
            - Active, Inactive (LRU page classifications)

        macOS: Run `vm_stat` and parse output for:
            - Pages free, active, inactive, speculative, wired
            - Pages occupied by compressor
            - File-backed pages (approximates page cache)
            - Pageins, Pageouts (disk I/O counters)

    Compute derived metrics:
        - page_cache_pct: page cache as % of total RAM
        - dirty_pct: dirty pages as % of total RAM

    Return a dict with all parsed values and derived metrics.
    Gracefully handle missing fields with None.
    """
    pass


# =============================================================================
# EXERCISE 3: Sequential vs Random Read -- Readahead Benefit
# =============================================================================
def exercise_3(file_size_mb=20, block_size=4096, num_random_reads=5000):
    """
    TODO: Compare sequential and random read performance to show the
    benefit of kernel readahead.

    Steps:
        1. Create a temporary file of `file_size_mb` MB with random data.
        2. Sequential read: read the entire file from start to end in
           `block_size` byte chunks. Measure total time.
        3. Random read: perform `num_random_reads` reads of `block_size`
           bytes at random offsets within the file. Measure total time.
           Use random.seed(42) for reproducibility.
        4. Compute bytes/second for each pattern.
        5. Clean up.

    Return a dict:
        - "sequential_mbps": sequential throughput in MB/s
        - "random_mbps": random read throughput in MB/s
        - "seq_advantage": sequential / random ratio
        - "total_seq_bytes": bytes read sequentially
        - "total_rand_bytes": bytes read randomly
        - "block_size": block size used

    Expected: Sequential should be significantly faster because the
    kernel readahead pre-fetches upcoming pages. Random reads defeat
    readahead -- each read likely triggers a new disk I/O or at
    minimum loses the readahead benefit even from page cache.
    """
    pass


# =============================================================================
# EXERCISE 4: Dirty Page Writeback Tunable Reader
# =============================================================================
def exercise_4():
    """
    TODO: Read and display the kernel's dirty page writeback tunables.

    Linux: Read from /proc/sys/vm/:
        - dirty_ratio           (% RAM -> synchronous writeback threshold)
        - dirty_background_ratio (% RAM -> async writeback starts)
        - dirty_expire_centisecs (age in centisecs before dirty page is eligible)
        - dirty_writeback_centisecs (interval between flusher thread wakeups)
        - dirty_bytes           (absolute bytes version of dirty_ratio)
        - dirty_background_bytes (absolute bytes version of background_ratio)

    macOS: These tunables are not directly exposed. Instead:
        - Read sysctl kern.maxvnodes (max vnode cache entries)
        - Read sysctl vfs.generic.bufsize.maxbufspace
        - Note: macOS uses a unified buffer cache, not the Linux dirty
          page model. Explain the difference.

    For each tunable, explain its HFT relevance:
        - dirty_ratio too high -> massive writeback storms
        - dirty_ratio too low -> too-frequent blocking
        - HFT sweet spot: dirty_background_ratio=5, dirty_ratio=10
          with dirty_expire_centisecs=100 (1 second)

    Return a dict mapping tunable names to their current values (int or str).
    Include a "platform" key with the OS name.
    """
    pass


# =============================================================================
# EXERCISE 5: Page Cache Pollution Simulator
# =============================================================================
def exercise_5(hot_file_size_mb=5, scan_file_size_mb=50, read_chunk_kb=64):
    """
    TODO: Demonstrate how a large sequential scan pollutes the page cache,
    evicting previously-cached "hot" data.

    Steps:
        1. Create a "hot" file of `hot_file_size_mb` MB. Read it fully to
           warm it in the page cache. Measure a warm re-read time -- this
           is the baseline ("hot latency").
        2. Create a "scan" file of `scan_file_size_mb` MB. Read it fully
           once (simulating a log scan, backup, or replay load). This is
           the polluting sequential scan.
        3. Re-read the "hot" file. Measure time again -- compare to
           baseline. On systems with limited RAM or aggressive LRU, the
           hot file's pages may have been evicted by the scan.
        4. Clean up both files.

    Return a dict:
        - "hot_file_mb": size of hot file
        - "scan_file_mb": size of scan file
        - "baseline_read_ms": warm read of hot file before scan
        - "post_scan_read_ms": read of hot file after scan
        - "degradation_pct": ((post - baseline) / baseline) * 100
        - "scan_time_ms": time to read the scan file

    HFT insight: A backup cron job or log rotation that does a large
    sequential read can blow away the page cache entries for your
    trading engine's hot data, causing a burst of cache misses and
    latency spikes. Mitigations: O_DIRECT/FADV_DONTNEED for scans,
    cgroups memory limits, or mlockall for critical processes.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(file_size_mb=50, read_size_kb=64):
    """Page cache benchmark -- cold vs warm read."""
    file_size = file_size_mb * 1024 * 1024
    read_size = read_size_kb * 1024
    is_macos = platform.system() == "Darwin"

    # Create temp file with random data
    tmp_path = tempfile.mktemp(prefix="pagecache_bench_", suffix=".bin")
    try:
        print(f"  Creating {file_size_mb} MB temp file: {tmp_path}")
        with open(tmp_path, "wb") as f:
            written = 0
            chunk = 1024 * 1024  # write 1 MB at a time
            while written < file_size:
                to_write = min(chunk, file_size - written)
                f.write(os.urandom(to_write))
                written += to_write
            f.flush()
            os.fsync(f.fileno())

        # Attempt to drop page cache for this file
        cache_dropped = False
        if is_macos:
            # On macOS, we can use F_NOCACHE on a fresh fd to avoid cache
            # or try `purge` (requires sudo). Best effort.
            try:
                fd = os.open(tmp_path, os.O_RDONLY)
                # F_NOCACHE = 48 on macOS
                import fcntl
                fcntl.fcntl(fd, 48, 1)  # F_NOCACHE
                # Read through with nocache to evict
                while os.read(fd, read_size):
                    pass
                os.close(fd)
                cache_dropped = True
                print("  Cache hint: F_NOCACHE applied (best-effort eviction)")
            except Exception as e:
                print(f"  Cache drop skipped: {e}")
        else:
            # Linux: try drop_caches
            try:
                with open("/proc/sys/vm/drop_caches", "w") as dc:
                    dc.write("3\n")
                cache_dropped = True
                print("  Dropped page cache via /proc/sys/vm/drop_caches")
            except PermissionError:
                print("  Cache drop requires root -- cold read may be warm")

        # --- Cold read ---
        start = time.perf_counter_ns()
        with open(tmp_path, "rb") as f:
            while f.read(read_size):
                pass
        cold_ns = time.perf_counter_ns() - start
        cold_ms = cold_ns / 1_000_000

        # --- Warm read (file is now in page cache) ---
        start = time.perf_counter_ns()
        with open(tmp_path, "rb") as f:
            while f.read(read_size):
                pass
        warm_ns = time.perf_counter_ns() - start
        warm_ms = warm_ns / 1_000_000

        speedup = cold_ms / warm_ms if warm_ms > 0 else float("inf")

        result = {
            "file_size_mb": file_size_mb,
            "cold_read_ms": round(cold_ms, 2),
            "warm_read_ms": round(warm_ms, 2),
            "speedup": round(speedup, 1),
            "read_chunk_kb": read_size_kb,
        }

        print(f"  Cold read:  {cold_ms:>10.2f} ms")
        print(f"  Warm read:  {warm_ms:>10.2f} ms")
        print(f"  Speedup:    {speedup:>10.1f}x")
        if not cache_dropped:
            print("  Note: could not drop cache -- cold read may be partially warm")
        print(f"  The warm read is served entirely from the kernel page cache.")

        return result

    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def solution_2():
    """Page cache memory stats reader."""
    is_linux = platform.system() == "Linux"
    is_macos = platform.system() == "Darwin"
    stats = {"platform": platform.system()}

    if is_linux:
        try:
            with open("/proc/meminfo", "r") as f:
                meminfo = {}
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2:
                        key = parts[0].rstrip(":")
                        # Values are in kB
                        val = int(parts[1])
                        meminfo[key] = val

            fields = [
                "MemTotal", "MemFree", "MemAvailable", "Cached",
                "Buffers", "Dirty", "Writeback", "Active", "Inactive",
                "SwapTotal", "SwapFree",
            ]
            for f in fields:
                stats[f] = meminfo.get(f)

            # Derive metrics
            total = meminfo.get("MemTotal", 1)
            cached = meminfo.get("Cached", 0)
            dirty = meminfo.get("Dirty", 0)
            stats["page_cache_pct"] = round(cached / total * 100, 1)
            stats["dirty_pct"] = round(dirty / total * 100, 3)

            print("  Linux Memory Stats (/proc/meminfo):")
            print(f"  {'Field':<20} {'Value (kB)':>15} {'Value (MB)':>12}")
            print("  " + "-" * 50)
            for f in fields:
                val = stats.get(f)
                if val is not None:
                    print(f"  {f:<20} {val:>15,} {val // 1024:>12,}")
            print(f"\n  Page cache: {stats['page_cache_pct']}% of RAM")
            print(f"  Dirty pages: {stats['dirty_pct']}% of RAM")

        except FileNotFoundError:
            print("  /proc/meminfo not found (not Linux?)")

    elif is_macos:
        try:
            output = subprocess.check_output(["vm_stat"], text=True)
            lines = output.strip().split("\n")

            # First line has page size
            page_size = 4096  # default
            if "page size of" in lines[0]:
                # e.g. "...(page size of 16384 bytes)" -> take the number token
                page_size = int(lines[0].split("page size of")[1].strip().split()[0])

            stats["page_size"] = page_size
            vm = {}
            for line in lines[1:]:
                if ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip()
                    val = val.strip().rstrip(".")
                    try:
                        vm[key] = int(val)
                    except ValueError:
                        pass

            # Map vm_stat fields
            field_map = {
                "Pages free": "free",
                "Pages active": "active",
                "Pages inactive": "inactive",
                "Pages speculative": "speculative",
                "Pages wired down": "wired",
                "Pages occupied by compressor": "compressor",
                "File-backed pages": "file_backed",
                "Anonymous pages": "anonymous",
                "Pageins": "pageins",
                "Pageouts": "pageouts",
            }

            for vm_key, stat_key in field_map.items():
                pages = vm.get(vm_key, 0)
                stats[stat_key] = pages
                stats[f"{stat_key}_mb"] = (pages * page_size) // (1024 * 1024)

            # Total physical RAM
            try:
                hw_mem = subprocess.check_output(
                    ["sysctl", "-n", "hw.memsize"], text=True
                ).strip()
                total_bytes = int(hw_mem)
                stats["total_mb"] = total_bytes // (1024 * 1024)
            except Exception:
                total_bytes = 0
                stats["total_mb"] = 0

            # Page cache approximation (file-backed pages)
            file_backed_bytes = stats.get("file_backed", 0) * page_size
            if total_bytes > 0:
                stats["page_cache_pct"] = round(
                    file_backed_bytes / total_bytes * 100, 1
                )
            else:
                stats["page_cache_pct"] = None

            stats["dirty_pct"] = None  # macOS vm_stat doesn't expose dirty count

            print("  macOS Memory Stats (vm_stat):")
            print(f"  {'Category':<28} {'Pages':>12} {'MB':>10}")
            print("  " + "-" * 52)
            for vm_key, stat_key in field_map.items():
                pages = stats.get(stat_key, 0)
                mb = stats.get(f"{stat_key}_mb", 0)
                print(f"  {vm_key:<28} {pages:>12,} {mb:>10,}")
            print(f"\n  Page size: {page_size} bytes")
            print(f"  Total RAM: {stats['total_mb']:,} MB")
            if stats["page_cache_pct"] is not None:
                print(f"  File-backed (page cache): ~{stats['page_cache_pct']}% of RAM")

        except FileNotFoundError:
            print("  vm_stat not found")
    else:
        print(f"  Unsupported platform: {platform.system()}")

    return stats


def solution_3(file_size_mb=20, block_size=4096, num_random_reads=5000):
    """Sequential vs random read comparison showing readahead benefit."""
    file_size = file_size_mb * 1024 * 1024

    tmp_path = tempfile.mktemp(prefix="readahead_bench_", suffix=".bin")
    try:
        # Create file
        print(f"  Creating {file_size_mb} MB test file...")
        with open(tmp_path, "wb") as f:
            written = 0
            chunk = 1024 * 1024
            while written < file_size:
                to_write = min(chunk, file_size - written)
                f.write(os.urandom(to_write))
                written += to_write

        # Warm the file into page cache with a full sequential read
        with open(tmp_path, "rb") as f:
            while f.read(block_size):
                pass

        # --- Sequential read ---
        start = time.perf_counter_ns()
        total_seq_bytes = 0
        with open(tmp_path, "rb") as f:
            while True:
                data = f.read(block_size)
                if not data:
                    break
                total_seq_bytes += len(data)
        seq_ns = time.perf_counter_ns() - start
        seq_s = seq_ns / 1_000_000_000
        seq_mbps = (total_seq_bytes / (1024 * 1024)) / seq_s if seq_s > 0 else 0

        # --- Random read ---
        random.seed(42)
        max_offset = file_size - block_size
        offsets = [random.randint(0, max_offset) for _ in range(num_random_reads)]

        start = time.perf_counter_ns()
        total_rand_bytes = 0
        with open(tmp_path, "rb") as f:
            for off in offsets:
                f.seek(off)
                data = f.read(block_size)
                total_rand_bytes += len(data)
        rand_ns = time.perf_counter_ns() - start
        rand_s = rand_ns / 1_000_000_000
        rand_mbps = (total_rand_bytes / (1024 * 1024)) / rand_s if rand_s > 0 else 0

        advantage = seq_mbps / rand_mbps if rand_mbps > 0 else float("inf")

        result = {
            "sequential_mbps": round(seq_mbps, 1),
            "random_mbps": round(rand_mbps, 1),
            "seq_advantage": round(advantage, 1),
            "total_seq_bytes": total_seq_bytes,
            "total_rand_bytes": total_rand_bytes,
            "block_size": block_size,
        }

        print(f"  Sequential read: {seq_mbps:>10.1f} MB/s  ({total_seq_bytes:,} bytes)")
        print(f"  Random read:     {rand_mbps:>10.1f} MB/s  ({total_rand_bytes:,} bytes)")
        print(f"  Seq advantage:   {advantage:>10.1f}x")
        print()
        print("  Why sequential is faster (even from page cache):")
        print("    - Sequential access has perfect spatial locality")
        print("    - Kernel readahead pre-fetches upcoming pages")
        print("    - CPU hardware prefetcher detects the stride pattern")
        print("    - Random access defeats readahead, causes TLB misses,")
        print("      and forces per-read lseek syscalls")

        return result

    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def solution_4():
    """Dirty page writeback tunable reader."""
    is_linux = platform.system() == "Linux"
    is_macos = platform.system() == "Darwin"
    tunables = {"platform": platform.system()}

    if is_linux:
        vm_tunables = [
            ("dirty_ratio", "% RAM for synchronous writeback (process BLOCKS)"),
            ("dirty_background_ratio", "% RAM for async writeback (flusher threads)"),
            ("dirty_expire_centisecs", "Age (cs) before dirty page is writeback-eligible"),
            ("dirty_writeback_centisecs", "Flusher thread wakeup interval (cs)"),
            ("dirty_bytes", "Absolute bytes threshold (overrides dirty_ratio if >0)"),
            ("dirty_background_bytes", "Absolute bytes threshold for async writeback"),
        ]

        print("  Linux Dirty Page Writeback Tunables:")
        print(f"  {'Tunable':<30} {'Value':>10}  Description")
        print("  " + "-" * 80)

        for name, desc in vm_tunables:
            path = f"/proc/sys/vm/{name}"
            try:
                with open(path, "r") as f:
                    val = int(f.read().strip())
                tunables[name] = val
                print(f"  {name:<30} {val:>10}  {desc}")
            except (FileNotFoundError, PermissionError):
                tunables[name] = None
                print(f"  {name:<30} {'N/A':>10}  {desc}")

        print()
        print("  HFT Tuning Recommendations:")
        print("    dirty_background_ratio = 5   (start async flush early)")
        print("    dirty_ratio            = 10  (block before too much accumulates)")
        print("    dirty_expire_centisecs = 100 (flush pages older than 1 second)")
        print("    dirty_writeback_centisecs = 100 (wake flusher every 1 second)")
        print()
        print("  Why this matters for HFT:")
        print("    - Default dirty_ratio=20 means 20% of RAM can be dirty before")
        print("      the writing process is forced to block and do writeback itself.")
        print("    - On a 256 GB machine, that is 51 GB of dirty pages!")
        print("    - When the threshold is hit, a write() call that normally takes")
        print("      <1 us can suddenly take 50-200 ms (writeback storm).")
        print("    - Lower thresholds = more frequent but smaller writebacks.")

    elif is_macos:
        sysctl_keys = [
            ("kern.maxvnodes", "Max vnode cache entries"),
            ("kern.maxfilesperproc", "Max open files per process"),
            ("vm.swapusage", "Swap usage statistics"),
        ]

        print("  macOS Dirty Page Tunables (limited exposure):")
        print(f"  {'Sysctl Key':<30} {'Value':>15}  Description")
        print("  " + "-" * 70)

        for key, desc in sysctl_keys:
            try:
                output = subprocess.check_output(
                    ["sysctl", "-n", key], text=True
                ).strip()
                tunables[key] = output
                print(f"  {key:<30} {output:>15}  {desc}")
            except (subprocess.CalledProcessError, FileNotFoundError):
                tunables[key] = None
                print(f"  {key:<30} {'N/A':>15}  {desc}")

        print()
        print("  Note: macOS uses a unified buffer cache (UBC) rather than the")
        print("  Linux dirty-page model. The kernel manages writeback internally")
        print("  without user-tunable dirty_ratio / dirty_background_ratio knobs.")
        print("  On macOS, F_FULLFSYNC (via fcntl) is the closest equivalent to")
        print("  ensuring data durability -- it flushes all the way to disk platter.")

    else:
        print(f"  Unsupported platform: {platform.system()}")

    return tunables


def solution_5(hot_file_size_mb=5, scan_file_size_mb=50, read_chunk_kb=64):
    """Page cache pollution simulator."""
    read_chunk = read_chunk_kb * 1024
    hot_size = hot_file_size_mb * 1024 * 1024
    scan_size = scan_file_size_mb * 1024 * 1024

    hot_path = tempfile.mktemp(prefix="pagecache_hot_", suffix=".bin")
    scan_path = tempfile.mktemp(prefix="pagecache_scan_", suffix=".bin")

    try:
        # Create hot file
        print(f"  Creating {hot_file_size_mb} MB 'hot' file...")
        with open(hot_path, "wb") as f:
            written = 0
            while written < hot_size:
                to_write = min(1024 * 1024, hot_size - written)
                f.write(os.urandom(to_write))
                written += to_write

        # Warm hot file into page cache
        print("  Warming hot file into page cache...")
        with open(hot_path, "rb") as f:
            while f.read(read_chunk):
                pass

        # Baseline: read hot file (should be fully cached)
        start = time.perf_counter_ns()
        with open(hot_path, "rb") as f:
            while f.read(read_chunk):
                pass
        baseline_ns = time.perf_counter_ns() - start
        baseline_ms = baseline_ns / 1_000_000

        # Create and read a large "scan" file (polluting the page cache)
        print(f"  Creating {scan_file_size_mb} MB 'scan' file (polluter)...")
        with open(scan_path, "wb") as f:
            written = 0
            while written < scan_size:
                to_write = min(1024 * 1024, scan_size - written)
                f.write(os.urandom(to_write))
                written += to_write

        print("  Reading scan file (this may evict hot file from cache)...")
        start = time.perf_counter_ns()
        with open(scan_path, "rb") as f:
            while f.read(read_chunk):
                pass
        scan_ns = time.perf_counter_ns() - start
        scan_ms = scan_ns / 1_000_000

        # Re-read hot file -- was it evicted?
        start = time.perf_counter_ns()
        with open(hot_path, "rb") as f:
            while f.read(read_chunk):
                pass
        post_scan_ns = time.perf_counter_ns() - start
        post_scan_ms = post_scan_ns / 1_000_000

        degradation = ((post_scan_ms - baseline_ms) / baseline_ms * 100
                       if baseline_ms > 0 else 0)

        result = {
            "hot_file_mb": hot_file_size_mb,
            "scan_file_mb": scan_file_size_mb,
            "baseline_read_ms": round(baseline_ms, 2),
            "post_scan_read_ms": round(post_scan_ms, 2),
            "degradation_pct": round(degradation, 1),
            "scan_time_ms": round(scan_ms, 2),
        }

        print(f"\n  Results:")
        print(f"    Hot file baseline (cached):  {baseline_ms:>10.2f} ms")
        print(f"    Scan file read:              {scan_ms:>10.2f} ms")
        print(f"    Hot file after scan:         {post_scan_ms:>10.2f} ms")
        print(f"    Degradation:                 {degradation:>10.1f}%")
        print()
        if degradation > 10:
            print("  CACHE POLLUTION DETECTED: hot file was partially evicted!")
        else:
            print("  Minimal pollution (system has enough RAM to hold both files).")
            print("  On a memory-constrained system, degradation would be severe.")
        print()
        print("  HFT Mitigations:")
        print("    - Use O_DIRECT or FADV_DONTNEED for scan-type reads")
        print("    - Use cgroups to limit cache usage per process")
        print("    - Use mlockall() to pin critical process pages in RAM")
        print("    - Schedule scans/backups during low-volatility windows")

        return result

    finally:
        for p in [hot_path, scan_path]:
            if os.path.exists(p):
                os.unlink(p)


# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("DAY 45 EXERCISES: Page Cache")
    print("=" * 70)

    print("\n--- Solution 1: Page Cache Benchmark (Cold vs Warm Read) ---\n")
    solution_1()

    print("\n--- Solution 2: Page Cache Memory Stats ---\n")
    solution_2()

    print("\n--- Solution 3: Sequential vs Random Read (Readahead) ---\n")
    solution_3()

    print("\n--- Solution 4: Dirty Page Writeback Tunables ---\n")
    solution_4()

    print("\n--- Solution 5: Page Cache Pollution Simulator ---\n")
    solution_5()

    print("\n" + "=" * 70)
    print("DAY 45 COMPLETE: Page Cache")
    print("=" * 70)
    print("""
Key Takeaways for HFT Interviews:

1. Page cache sits between userspace and the block device layer --
   buffered reads/writes go through it by default.
2. Second read of a file is 10-50x faster because pages are in RAM.
3. dirty_ratio is the DANGER threshold: when hit, the writing process
   BLOCKS to perform synchronous writeback -- this causes latency spikes.
4. dirty_background_ratio is the SAFE threshold: flusher threads handle
   writeback asynchronously in the background.
5. Readahead helps sequential workloads but wastes bandwidth for random I/O.
6. O_DIRECT and FADV_DONTNEED prevent cache pollution from one-shot scans.
7. mmap maps page cache pages into process virtual memory -- no copy needed.
8. Large sequential scans can evict hot data from page cache (pollution).

Interview question: "Your HFT system's tail latency spikes every 30 seconds.
strace shows write() calls taking 50 ms. What is happening?"
Answer: Dirty pages accumulated past dirty_ratio. The kernel forces the
process to do synchronous writeback. Fix: lower dirty_ratio and
dirty_background_ratio, use O_DIRECT for logging, or pre-allocate log
files and use fdatasync().
""")
