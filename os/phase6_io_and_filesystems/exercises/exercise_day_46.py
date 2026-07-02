"""
Exercise -- Day 46: Direct I/O & Sync Semantics
==================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_46.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the fundamental difference between O_DIRECT and O_SYNC?
    A) O_DIRECT forces writes to disk immediately; O_SYNC bypasses cache
    B) O_DIRECT bypasses the page cache (DMA to/from user buffer);
       O_SYNC ensures data reaches stable storage before write() returns
    C) O_DIRECT is Linux-only; O_SYNC is POSIX-standard
    D) They are functionally identical -- both bypass cache and sync

Q2: O_DIRECT requires the user buffer, file offset, and transfer size
    to be aligned to the block size (typically 512 bytes or 4096 bytes).
    Why?
    A) The file system driver uses alignment to detect O_DIRECT requests
    B) DMA controllers transfer data directly between device and user
       memory, and DMA requires naturally-aligned addresses
    C) It is an arbitrary POSIX requirement with no hardware reason
    D) Aligned buffers are faster because they avoid TLB misses

Q3: An HFT logging system overwrites a pre-allocated log file in-place.
    Which flush call is cheapest while still guaranteeing data durability?
    A) fsync() -- flushes data and all metadata
    B) fdatasync() -- flushes data and only essential metadata (skips
       mtime/atime update), cheaper than fsync for in-place overwrites
    C) close() -- closing the file descriptor flushes all pending data
    D) os.sync() -- syncs all file systems globally

Q4: An HFT system writes trade logs that are read once weeks later for
    audit. Why use O_DIRECT for these writes?
    A) O_DIRECT provides stronger durability guarantees
    B) To avoid polluting the page cache with log data that displaces
       hot trading data (order books, configs) from cache
    C) O_DIRECT writes are always faster than buffered writes
    D) O_DIRECT allows writing without file system permissions

Q5: What does combining O_DIRECT | O_SYNC give you?
    A) They cancel each other out -- the result is normal buffered I/O
    B) Bypass page cache AND guarantee data is on stable storage before
       write() returns -- maximum durability with no caching
    C) The combination is invalid and returns EINVAL
    D) O_SYNC is ignored when O_DIRECT is set

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  O_DIRECT bypasses the kernel page cache, issuing DMA directly
        between the user-space buffer and the block device. Data may
        still be in the device's volatile write cache. O_SYNC ensures
        the data reaches non-volatile storage (it may still go through
        the page cache). They address orthogonal concerns: caching vs
        durability.

Q2 = B  O_DIRECT uses DMA (Direct Memory Access) to transfer data
        between the block device and user memory without an intermediate
        kernel buffer. DMA hardware requires that source/destination
        addresses and transfer sizes are aligned to the device's block
        size (typically 512B for HDDs, 4096B for modern SSDs/NVMe).
        Unaligned requests would require the kernel to bounce through
        an aligned buffer, defeating the purpose of O_DIRECT.

Q3 = B  fdatasync() flushes file data and only "essential" metadata --
        the metadata needed to retrieve the data (e.g., file size if it
        changed). It skips non-essential metadata like mtime and atime.
        For in-place overwrites of a pre-allocated file, the file size
        does not change, so fdatasync() skips the metadata write
        entirely, saving one disk I/O (~50-200 us on SSD).

Q4 = B  Log writes are fire-and-forget -- the data will not be read
        again soon. Without O_DIRECT, each log write loads pages into
        the page cache, potentially evicting pages for the order book
        or market data structures. O_DIRECT keeps the page cache clean
        for latency-critical data. Durability is handled separately
        with fdatasync() if needed.

Q5 = B  O_DIRECT | O_SYNC gives you both: no page cache involvement
        AND data on stable storage before write() returns. This is the
        maximum-durability, zero-cache-pollution configuration. The
        cost is high per-write latency (each write waits for the device
        to confirm persistence), so it is typically used only for
        critical audit logs, not high-throughput data paths.
"""

import os
import sys
import time
import mmap
import ctypes
import struct
import tempfile
import platform
import subprocess
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Aligned Buffer Creation
# =============================================================================
def exercise_1(alignment=4096, buffer_size=4096):
    """
    TODO: Demonstrate multiple techniques for creating aligned memory buffers
    suitable for O_DIRECT I/O.

    Technique 1 -- mmap.mmap(-1, size):
        - mmap with fd=-1 creates an anonymous mapping
        - The kernel always returns page-aligned memory (4096-byte aligned)
        - Show that the buffer address is divisible by `alignment`

    Technique 2 -- ctypes aligned allocation:
        - Allocate buffer_size + alignment bytes
        - Find the first address within that allocation that is aligned
        - Create a ctypes array starting at that aligned address
        - Note: this is how posix_memalign works internally

    Technique 3 -- bytearray with manual alignment:
        - Create a bytearray of size buffer_size + alignment
        - Compute the aligned offset within the bytearray
        - Use memoryview to slice from the aligned offset

    For each technique, return and print:
        - The buffer's base address (using ctypes.addressof or id())
        - Whether the address is aligned (addr % alignment == 0)
        - The usable buffer size

    Return a list of dicts with keys:
        - "technique": name string
        - "address": int (memory address)
        - "aligned": bool
        - "usable_size": int
    """
    pass


# =============================================================================
# EXERCISE 2: Buffered vs Direct I/O Write Benchmark
# =============================================================================
def exercise_2(file_size_mb=20, block_size=4096):
    """
    TODO: Benchmark buffered writes vs direct I/O writes.

    Buffered writes:
        1. Open a temp file normally (no special flags).
        2. Write `file_size_mb` MB in `block_size` byte chunks.
        3. Close the file (triggers writeback but does not wait for disk).
        4. Measure wall-clock time.

    Direct I/O writes:
        1. Open a temp file with O_DIRECT (Linux) or F_NOCACHE (macOS).
           - Linux: os.open(path, os.O_WRONLY | os.O_CREAT | os.O_DIRECT)
           - macOS: open normally, then fcntl(fd, F_NOCACHE, 1) where
             F_NOCACHE = 48
        2. Create an aligned write buffer (use mmap.mmap(-1, block_size)).
        3. Write `file_size_mb` MB in `block_size` byte aligned chunks.
        4. Measure wall-clock time.

    Return a dict:
        - "buffered_ms": buffered write time in ms
        - "direct_ms": direct I/O write time in ms
        - "buffered_mbps": buffered throughput in MB/s
        - "direct_mbps": direct throughput in MB/s
        - "file_size_mb": file size
        - "block_size": block size

    Expected: Buffered writes appear faster because write() returns as
    soon as data is copied to the page cache. Direct I/O writes may be
    slower because each write goes to the device (no caching). But
    buffered writes have a hidden cost: writeback storms later.
    """
    pass


# =============================================================================
# EXERCISE 3: fsync vs fdatasync Performance Comparison
# =============================================================================
def exercise_3(num_writes=500, write_size=4096):
    """
    TODO: Compare the cost of fsync() vs fdatasync() on a pre-allocated file.

    Steps:
        1. Create a temp file and pre-allocate it to num_writes * write_size
           bytes (write zeros, then fsync, then seek back to 0).
        2. Overwrite the file `num_writes` times, each time:
           a) Write `write_size` bytes at sequential offsets.
           b) Call fsync(). Measure time per fsync.
        3. Repeat step 2 but call fdatasync() instead.
        4. Compute average, min, max, p99 for each.

    Return a dict:
        - "fsync_avg_us": average fsync latency in microseconds
        - "fdatasync_avg_us": average fdatasync latency in microseconds
        - "fsync_p99_us": 99th percentile fsync latency
        - "fdatasync_p99_us": 99th percentile fdatasync latency
        - "savings_pct": (fsync_avg - fdatasync_avg) / fsync_avg * 100
        - "num_writes": number of writes performed

    Expected: fdatasync should be measurably cheaper because the file
    size does not change on in-place overwrites, so the metadata write
    (inode update) is skipped.

    Note: On macOS, fdatasync flushes to the drive's write cache but
    not necessarily to platters. F_FULLFSYNC (fcntl flag 51) is needed
    for full durability. Measure F_FULLFSYNC too if on macOS.
    """
    pass


# =============================================================================
# EXERCISE 4: O_SYNC Write Cost Measurement
# =============================================================================
def exercise_4(num_writes=200, write_size=512):
    """
    TODO: Measure the per-write cost of O_SYNC vs normal buffered writes.

    Steps:
        1. Buffered writes: open file normally, write `num_writes` times
           with `write_size` bytes each. Measure total time and per-write
           average.
        2. O_SYNC writes:
           - Linux: open with os.O_WRONLY | os.O_CREAT | os.O_SYNC
           - macOS: O_SYNC is available but may not be fully supported;
             use os.O_WRONLY | os.O_CREAT | os.O_SYNC, or fall back to
             per-write fsync.
           Write `num_writes` times with `write_size` bytes each.
           Each write() blocks until data is on stable storage.
        3. Compute the overhead ratio: sync_avg / buffered_avg.

    Return a dict:
        - "buffered_avg_us": average per-write latency (buffered)
        - "sync_avg_us": average per-write latency (O_SYNC)
        - "overhead_ratio": sync / buffered
        - "num_writes": number of writes
        - "write_size": write size in bytes
        - "buffered_total_ms": total buffered time in ms
        - "sync_total_ms": total O_SYNC time in ms

    Expected: O_SYNC writes are 10-100x slower per-write because each
    write waits for the device to confirm persistence. Buffered writes
    just memcpy into the page cache.
    """
    pass


# =============================================================================
# EXERCISE 5: Direct I/O Alignment Requirement Tester
# =============================================================================
def exercise_5(block_size=4096):
    """
    TODO: Experimentally verify O_DIRECT alignment requirements.

    Test matrix (for both Linux and macOS equivalents):
        1. Aligned buffer + aligned offset + aligned size    -> should SUCCEED
        2. Unaligned buffer + aligned offset + aligned size   -> should FAIL
        3. Aligned buffer + unaligned offset + aligned size   -> should FAIL
        4. Aligned buffer + aligned offset + unaligned size   -> should FAIL
        5. All unaligned                                      -> should FAIL

    For each test case:
        - Attempt to write using O_DIRECT (Linux) or F_NOCACHE (macOS)
        - Record whether it succeeded or raised an error
        - Record the error type and message if it failed

    Platform notes:
        - Linux O_DIRECT strictly enforces all three alignment requirements
          and returns EINVAL for violations.
        - macOS F_NOCACHE is advisory and does NOT enforce alignment; it
          just tells the kernel not to cache the data. So on macOS, all
          test cases may "succeed" -- document this difference.

    Return a list of dicts with keys:
        - "test": description string
        - "buf_aligned": bool
        - "offset_aligned": bool
        - "size_aligned": bool
        - "success": bool
        - "error": str or None
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(alignment=4096, buffer_size=4096):
    """Aligned buffer creation techniques."""
    results = []

    # --- Technique 1: mmap anonymous mapping ---
    print("  Technique 1: mmap.mmap(-1, size)")
    buf1 = mmap.mmap(-1, buffer_size)
    # Get the address of the mmap buffer
    # ctypes can extract the address from the mmap object's internal buffer
    addr1 = ctypes.addressof(ctypes.c_char.from_buffer(buf1))
    aligned1 = (addr1 % alignment) == 0

    results.append({
        "technique": "mmap(-1, size)",
        "address": addr1,
        "aligned": aligned1,
        "usable_size": buffer_size,
    })
    print(f"    Address:  0x{addr1:016x}")
    print(f"    Aligned:  {aligned1} (addr % {alignment} = {addr1 % alignment})")
    print(f"    Size:     {buffer_size} bytes")
    buf1.close()

    # --- Technique 2: ctypes over-allocation + alignment ---
    print("\n  Technique 2: ctypes over-allocation + manual alignment")
    # Allocate extra space so we can find an aligned start
    raw_size = buffer_size + alignment
    RawArrayType = ctypes.c_char * raw_size
    raw_buf = RawArrayType()
    raw_addr = ctypes.addressof(raw_buf)

    # Find the next aligned address
    remainder = raw_addr % alignment
    offset = (alignment - remainder) % alignment
    aligned_addr = raw_addr + offset

    # Create a ctypes array at the aligned address
    AlignedArrayType = ctypes.c_char * buffer_size
    aligned_buf = AlignedArrayType.from_address(aligned_addr)
    addr2 = ctypes.addressof(aligned_buf)
    aligned2 = (addr2 % alignment) == 0

    results.append({
        "technique": "ctypes over-alloc + align",
        "address": addr2,
        "aligned": aligned2,
        "usable_size": buffer_size,
    })
    print(f"    Raw addr: 0x{raw_addr:016x} (remainder: {remainder})")
    print(f"    Offset:   {offset} bytes to reach alignment")
    print(f"    Aligned:  0x{addr2:016x}")
    print(f"    Verified: {aligned2} (addr % {alignment} = {addr2 % alignment})")

    # --- Technique 3: bytearray + memoryview alignment ---
    print("\n  Technique 3: bytearray + memoryview slicing")
    raw_ba = bytearray(buffer_size + alignment)
    # Get address of the bytearray's internal buffer
    ba_addr = ctypes.addressof(ctypes.c_char.from_buffer(raw_ba))
    ba_remainder = ba_addr % alignment
    ba_offset = (alignment - ba_remainder) % alignment

    # Create a memoryview starting at the aligned offset
    mv = memoryview(raw_ba)[ba_offset:ba_offset + buffer_size]
    # Verify alignment of the memoryview
    mv_addr = ctypes.addressof(ctypes.c_char.from_buffer(mv))
    aligned3 = (mv_addr % alignment) == 0

    results.append({
        "technique": "bytearray + memoryview",
        "address": mv_addr,
        "aligned": aligned3,
        "usable_size": len(mv),
    })
    print(f"    BA addr:  0x{ba_addr:016x} (remainder: {ba_remainder})")
    print(f"    Offset:   {ba_offset} bytes")
    print(f"    MV addr:  0x{mv_addr:016x}")
    print(f"    Aligned:  {aligned3} (addr % {alignment} = {mv_addr % alignment})")
    print(f"    Size:     {len(mv)} bytes")

    print(f"\n  Summary: all techniques produce {alignment}-byte aligned buffers")
    print(f"  suitable for O_DIRECT / DMA transfers.")
    for r in results:
        status = "OK" if r["aligned"] else "FAIL"
        print(f"    [{status}] {r['technique']:<30} -> 0x{r['address']:016x}")

    return results


def solution_2(file_size_mb=20, block_size=4096):
    """Buffered vs direct I/O write benchmark."""
    file_size = file_size_mb * 1024 * 1024
    num_blocks = file_size // block_size
    is_macos = platform.system() == "Darwin"

    buf_path = tempfile.mktemp(prefix="buf_write_", suffix=".bin")
    dio_path = tempfile.mktemp(prefix="dio_write_", suffix=".bin")

    # Prepare write data
    write_data = os.urandom(block_size)

    try:
        # --- Buffered writes ---
        print(f"  Buffered writes: {file_size_mb} MB in {block_size}-byte blocks")
        start = time.perf_counter_ns()
        with open(buf_path, "wb") as f:
            for _ in range(num_blocks):
                f.write(write_data)
        buf_ns = time.perf_counter_ns() - start
        buf_ms = buf_ns / 1_000_000
        buf_mbps = file_size_mb / (buf_ns / 1_000_000_000) if buf_ns > 0 else 0

        # --- Direct I/O writes ---
        print(f"  Direct I/O writes: {file_size_mb} MB in {block_size}-byte blocks")

        # Create an aligned buffer using mmap
        aligned_buf = mmap.mmap(-1, block_size)
        aligned_buf[:] = write_data

        dio_ms = 0
        dio_mbps = 0
        dio_error = None

        try:
            if is_macos:
                # macOS: use F_NOCACHE
                fd = os.open(dio_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
                import fcntl
                fcntl.fcntl(fd, 48, 1)  # F_NOCACHE = 48
            else:
                # Linux: use O_DIRECT
                flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
                if hasattr(os, "O_DIRECT"):
                    flags |= os.O_DIRECT
                fd = os.open(dio_path, flags, 0o644)

            start = time.perf_counter_ns()
            for _ in range(num_blocks):
                os.write(fd, aligned_buf[:])
            os.close(fd)
            dio_ns = time.perf_counter_ns() - start
            dio_ms = dio_ns / 1_000_000
            dio_mbps = file_size_mb / (dio_ns / 1_000_000_000) if dio_ns > 0 else 0

        except OSError as e:
            dio_error = str(e)
            print(f"  Direct I/O error: {e}")
            print("  Falling back to F_NOCACHE / advisory non-caching")
            # Fallback: regular write with fsync per block
            fd = os.open(dio_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            start = time.perf_counter_ns()
            for _ in range(num_blocks):
                os.write(fd, write_data)
            os.fsync(fd)
            os.close(fd)
            dio_ns = time.perf_counter_ns() - start
            dio_ms = dio_ns / 1_000_000
            dio_mbps = file_size_mb / (dio_ns / 1_000_000_000) if dio_ns > 0 else 0

        aligned_buf.close()

        result = {
            "buffered_ms": round(buf_ms, 2),
            "direct_ms": round(dio_ms, 2),
            "buffered_mbps": round(buf_mbps, 1),
            "direct_mbps": round(dio_mbps, 1),
            "file_size_mb": file_size_mb,
            "block_size": block_size,
        }

        print(f"\n  {'Mode':<20} {'Time (ms)':>12} {'MB/s':>10}")
        print("  " + "-" * 44)
        print(f"  {'Buffered':<20} {buf_ms:>12.2f} {buf_mbps:>10.1f}")
        print(f"  {'Direct I/O':<20} {dio_ms:>12.2f} {dio_mbps:>10.1f}")
        print()
        print("  Why buffered appears faster:")
        print("    - write() just copies data to page cache and returns")
        print("    - Actual disk I/O happens later via writeback threads")
        print("    - The TRUE cost is hidden -- it hits later as writeback")
        print("  Why direct I/O is used in HFT despite appearing slower:")
        print("    - Deterministic latency -- no surprise writeback storms")
        print("    - No cache pollution -- hot trading data stays cached")
        if dio_error:
            print(f"  Note: O_DIRECT failed ({dio_error}), used fallback")

        return result

    finally:
        for p in [buf_path, dio_path]:
            if os.path.exists(p):
                os.unlink(p)


def solution_3(num_writes=500, write_size=4096):
    """fsync vs fdatasync performance comparison."""
    tmp_path = tempfile.mktemp(prefix="sync_bench_", suffix=".bin")
    total_size = num_writes * write_size
    write_data = os.urandom(write_size)
    is_macos = platform.system() == "Darwin"

    def percentile(sorted_list, pct):
        idx = int(len(sorted_list) * pct / 100)
        idx = min(idx, len(sorted_list) - 1)
        return sorted_list[idx]

    try:
        # Pre-allocate the file
        print(f"  Pre-allocating {total_size // 1024} KB file...")
        with open(tmp_path, "wb") as f:
            f.write(b"\x00" * total_size)
            f.flush()
            os.fsync(f.fileno())

        # --- fsync benchmark ---
        print(f"  Benchmarking fsync() over {num_writes} in-place overwrites...")
        fsync_times = []
        with open(tmp_path, "r+b") as f:
            for i in range(num_writes):
                offset = (i % num_writes) * write_size
                if offset + write_size > total_size:
                    offset = 0
                f.seek(offset)
                f.write(write_data)
                f.flush()
                start = time.perf_counter_ns()
                os.fsync(f.fileno())
                elapsed = time.perf_counter_ns() - start
                fsync_times.append(elapsed)

        # --- fdatasync benchmark ---
        print(f"  Benchmarking fdatasync() over {num_writes} in-place overwrites...")
        fdsync_times = []
        with open(tmp_path, "r+b") as f:
            for i in range(num_writes):
                offset = (i % num_writes) * write_size
                if offset + write_size > total_size:
                    offset = 0
                f.seek(offset)
                f.write(write_data)
                f.flush()
                start = time.perf_counter_ns()
                os.fdatasync(f.fileno()) if hasattr(os, "fdatasync") else os.fsync(f.fileno())
                elapsed = time.perf_counter_ns() - start
                fdsync_times.append(elapsed)

        # Compute stats
        fsync_times.sort()
        fdsync_times.sort()

        fsync_avg = sum(fsync_times) / len(fsync_times) / 1000  # us
        fdsync_avg = sum(fdsync_times) / len(fdsync_times) / 1000
        fsync_p99 = percentile(fsync_times, 99) / 1000
        fdsync_p99 = percentile(fdsync_times, 99) / 1000
        fsync_min = fsync_times[0] / 1000
        fdsync_min = fdsync_times[0] / 1000
        fsync_max = fsync_times[-1] / 1000
        fdsync_max = fdsync_times[-1] / 1000

        savings = ((fsync_avg - fdsync_avg) / fsync_avg * 100
                   if fsync_avg > 0 else 0)

        result = {
            "fsync_avg_us": round(fsync_avg, 1),
            "fdatasync_avg_us": round(fdsync_avg, 1),
            "fsync_p99_us": round(fsync_p99, 1),
            "fdatasync_p99_us": round(fdsync_p99, 1),
            "savings_pct": round(savings, 1),
            "num_writes": num_writes,
        }

        print(f"\n  {'Metric':<20} {'fsync (us)':>12} {'fdatasync (us)':>14}")
        print("  " + "-" * 48)
        print(f"  {'Average':<20} {fsync_avg:>12.1f} {fdsync_avg:>14.1f}")
        print(f"  {'Min':<20} {fsync_min:>12.1f} {fdsync_min:>14.1f}")
        print(f"  {'P99':<20} {fsync_p99:>12.1f} {fdsync_p99:>14.1f}")
        print(f"  {'Max':<20} {fsync_max:>12.1f} {fdsync_max:>14.1f}")
        print(f"  {'Savings':<20} {savings:>12.1f}%")
        print()
        print("  Why fdatasync is cheaper for in-place overwrites:")
        print("    - fsync flushes data + ALL metadata (mtime, ctime, etc.)")
        print("    - fdatasync flushes data + only essential metadata")
        print("    - For in-place overwrites, file size does not change,")
        print("      so the essential metadata (size, block pointers) is unchanged")
        print("    - fdatasync can skip the metadata journal write entirely")

        if is_macos:
            # macOS F_FULLFSYNC benchmark
            print("\n  macOS F_FULLFSYNC (flush through device write cache):")
            try:
                import fcntl
                fullfsync_times = []
                with open(tmp_path, "r+b") as f:
                    for i in range(min(num_writes, 100)):
                        offset = (i * write_size) % total_size
                        f.seek(offset)
                        f.write(write_data)
                        f.flush()
                        start = time.perf_counter_ns()
                        fcntl.fcntl(f.fileno(), 51)  # F_FULLFSYNC = 51
                        elapsed = time.perf_counter_ns() - start
                        fullfsync_times.append(elapsed)
                fullfsync_times.sort()
                fullfsync_avg = sum(fullfsync_times) / len(fullfsync_times) / 1000
                fullfsync_p99 = percentile(fullfsync_times, 99) / 1000
                print(f"    F_FULLFSYNC avg: {fullfsync_avg:.1f} us  p99: {fullfsync_p99:.1f} us")
                print(f"    F_FULLFSYNC is the only way on macOS to guarantee")
                print(f"    data has reached the physical disk platters/NAND.")
                result["fullfsync_avg_us"] = round(fullfsync_avg, 1)
            except Exception as e:
                print(f"    F_FULLFSYNC failed: {e}")

        return result

    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def solution_4(num_writes=200, write_size=512):
    """O_SYNC write cost measurement."""
    buf_path = tempfile.mktemp(prefix="osync_buf_", suffix=".bin")
    sync_path = tempfile.mktemp(prefix="osync_sync_", suffix=".bin")
    write_data = os.urandom(write_size)
    is_macos = platform.system() == "Darwin"

    try:
        # --- Buffered writes ---
        print(f"  Buffered writes: {num_writes} x {write_size} bytes")
        buf_times = []
        fd = os.open(buf_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        for _ in range(num_writes):
            start = time.perf_counter_ns()
            os.write(fd, write_data)
            elapsed = time.perf_counter_ns() - start
            buf_times.append(elapsed)
        os.close(fd)

        buf_total_ns = sum(buf_times)
        buf_avg_us = (buf_total_ns / num_writes) / 1000
        buf_total_ms = buf_total_ns / 1_000_000

        # --- O_SYNC writes ---
        print(f"  O_SYNC writes: {num_writes} x {write_size} bytes")
        sync_times = []
        sync_error = None

        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
            if hasattr(os, "O_SYNC"):
                flags |= os.O_SYNC
            fd = os.open(sync_path, flags, 0o644)

            for _ in range(num_writes):
                start = time.perf_counter_ns()
                os.write(fd, write_data)
                elapsed = time.perf_counter_ns() - start
                sync_times.append(elapsed)
            os.close(fd)

        except OSError as e:
            sync_error = str(e)
            print(f"  O_SYNC error: {e}, falling back to write+fsync")
            fd = os.open(sync_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            for _ in range(num_writes):
                start = time.perf_counter_ns()
                os.write(fd, write_data)
                os.fsync(fd)
                elapsed = time.perf_counter_ns() - start
                sync_times.append(elapsed)
            os.close(fd)

        sync_total_ns = sum(sync_times)
        sync_avg_us = (sync_total_ns / num_writes) / 1000
        sync_total_ms = sync_total_ns / 1_000_000
        overhead = sync_avg_us / buf_avg_us if buf_avg_us > 0 else float("inf")

        result = {
            "buffered_avg_us": round(buf_avg_us, 2),
            "sync_avg_us": round(sync_avg_us, 2),
            "overhead_ratio": round(overhead, 1),
            "num_writes": num_writes,
            "write_size": write_size,
            "buffered_total_ms": round(buf_total_ms, 2),
            "sync_total_ms": round(sync_total_ms, 2),
        }

        print(f"\n  {'Metric':<25} {'Buffered':>12} {'O_SYNC':>12}")
        print("  " + "-" * 50)
        print(f"  {'Avg per-write (us)':<25} {buf_avg_us:>12.2f} {sync_avg_us:>12.2f}")
        print(f"  {'Total (ms)':<25} {buf_total_ms:>12.2f} {sync_total_ms:>12.2f}")
        print(f"  {'Overhead ratio':<25} {'1.0x':>12} {overhead:>11.1f}x")
        print()
        print("  Why O_SYNC is so much more expensive:")
        print("    - Each write() must wait for data to reach stable storage")
        print("    - A buffered write just memcpys to the page cache (~0.1 us)")
        print("    - An O_SYNC write issues a disk I/O and waits (~50-200 us SSD)")
        print("    - This is per-WRITE overhead, not per-file")
        print()
        print("  HFT strategy:")
        print("    - Use buffered writes + periodic fdatasync() for throughput")
        print("    - Use O_SYNC only for critical audit records (trade confirmations)")
        print("    - Pre-allocate log files to avoid metadata updates")
        if sync_error:
            print(f"  Note: O_SYNC failed ({sync_error}), used write+fsync fallback")

        return result

    finally:
        for p in [buf_path, sync_path]:
            if os.path.exists(p):
                os.unlink(p)


def solution_5(block_size=4096):
    """Direct I/O alignment requirement tester."""
    is_macos = platform.system() == "Darwin"
    is_linux = platform.system() == "Linux"
    results = []

    test_cases = [
        {
            "test": "Aligned buffer + aligned offset + aligned size",
            "buf_aligned": True,
            "offset_aligned": True,
            "size_aligned": True,
        },
        {
            "test": "Unaligned buffer + aligned offset + aligned size",
            "buf_aligned": False,
            "offset_aligned": True,
            "size_aligned": True,
        },
        {
            "test": "Aligned buffer + unaligned offset + aligned size",
            "buf_aligned": True,
            "offset_aligned": False,
            "size_aligned": True,
        },
        {
            "test": "Aligned buffer + aligned offset + unaligned size",
            "buf_aligned": True,
            "offset_aligned": True,
            "size_aligned": False,
        },
        {
            "test": "All unaligned",
            "buf_aligned": False,
            "offset_aligned": False,
            "size_aligned": False,
        },
    ]

    tmp_path = tempfile.mktemp(prefix="align_test_", suffix=".bin")

    try:
        # Pre-create a file large enough for all tests
        with open(tmp_path, "wb") as f:
            f.write(b"\x00" * (block_size * 16))

        for tc in test_cases:
            # Prepare buffer
            if tc["buf_aligned"]:
                buf = mmap.mmap(-1, block_size)
                buf[:block_size] = b"A" * block_size
                write_buf = buf[:]
                buf.close()
            else:
                # Create an unaligned buffer by slicing a bytearray at offset 1
                write_buf = b"A" * (block_size if tc["size_aligned"] else block_size + 7)

            # Determine write size
            if tc["size_aligned"]:
                write_size = block_size
            else:
                write_size = block_size + 7  # not a multiple of block_size

            # Determine file offset
            if tc["offset_aligned"]:
                offset = 0
            else:
                offset = 13  # not aligned to block_size

            # Prepare the actual write buffer
            actual_buf = b"A" * write_size

            success = False
            error_msg = None

            try:
                if is_linux and hasattr(os, "O_DIRECT"):
                    fd = os.open(tmp_path, os.O_WRONLY | os.O_DIRECT)
                elif is_macos:
                    fd = os.open(tmp_path, os.O_WRONLY)
                    import fcntl
                    fcntl.fcntl(fd, 48, 1)  # F_NOCACHE = 48
                else:
                    fd = os.open(tmp_path, os.O_WRONLY)

                try:
                    if tc["buf_aligned"]:
                        # Use mmap for aligned buffer
                        aligned_mm = mmap.mmap(-1, write_size if write_size % block_size == 0 else block_size)
                        fill_size = min(write_size, len(aligned_mm))
                        aligned_mm[:fill_size] = b"A" * fill_size
                        actual_write = aligned_mm[:fill_size]
                    else:
                        # Deliberately unaligned: use bytes from odd position
                        raw = bytearray(write_size + 64)
                        # Slice from offset 1 to guarantee unalignment
                        actual_write = bytes(raw[1:1 + write_size])

                    os.lseek(fd, offset, os.SEEK_SET)
                    os.write(fd, actual_write)
                    success = True

                    if tc["buf_aligned"]:
                        aligned_mm.close()

                finally:
                    os.close(fd)

            except OSError as e:
                error_msg = f"{e.__class__.__name__}: {e}"
            except Exception as e:
                error_msg = f"{e.__class__.__name__}: {e}"

            result = {
                "test": tc["test"],
                "buf_aligned": tc["buf_aligned"],
                "offset_aligned": tc["offset_aligned"],
                "size_aligned": tc["size_aligned"],
                "success": success,
                "error": error_msg,
            }
            results.append(result)

        # Print results table
        print(f"  Direct I/O Alignment Tests (block_size={block_size}):")
        print(f"  Platform: {platform.system()}")
        if is_macos:
            print(f"  Note: macOS F_NOCACHE is advisory -- it does NOT enforce alignment.")
            print(f"  On Linux with O_DIRECT, unaligned operations return EINVAL.\n")
        print(f"  {'Test Case':<55} {'Result':>8} {'Error'}")
        print("  " + "-" * 90)
        for r in results:
            status = "OK" if r["success"] else "FAIL"
            err = r["error"] or ""
            if len(err) > 30:
                err = err[:30] + "..."
            print(f"  {r['test']:<55} {status:>8} {err}")

        print()
        if is_linux:
            print("  Linux O_DIRECT enforces THREE alignment requirements:")
            print("    1. Buffer memory address must be block-aligned (DMA requirement)")
            print("    2. File offset must be block-aligned")
            print("    3. Transfer size must be a multiple of block size")
            print("    Violation of ANY requirement returns EINVAL.")
        elif is_macos:
            print("  macOS F_NOCACHE does NOT enforce alignment:")
            print("    - F_NOCACHE is a hint to avoid caching, not a DMA mode")
            print("    - All writes go through the kernel buffer layer regardless")
            print("    - For true O_DIRECT behavior on macOS, use raw disk devices")
        print()
        print("  HFT implication: always use aligned buffers and aligned file offsets")
        print("  when writing with O_DIRECT. Pre-allocate log files at block-aligned")
        print("  sizes. Use mmap(-1, size) for guaranteed page-aligned buffers.")

        return results

    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("DAY 46 EXERCISES: Direct I/O & Sync Semantics")
    print("=" * 70)

    print("\n--- Solution 1: Aligned Buffer Creation ---\n")
    solution_1()

    print("\n--- Solution 2: Buffered vs Direct I/O Write Benchmark ---\n")
    solution_2()

    print("\n--- Solution 3: fsync vs fdatasync Comparison ---\n")
    solution_3()

    print("\n--- Solution 4: O_SYNC Write Cost Measurement ---\n")
    solution_4()

    print("\n--- Solution 5: Direct I/O Alignment Requirement Tester ---\n")
    solution_5()

    print("\n" + "=" * 70)
    print("DAY 46 COMPLETE: Direct I/O & Sync Semantics")
    print("=" * 70)
    print("""
Key Takeaways for HFT Interviews:

1. O_DIRECT bypasses page cache (DMA to user buffer); O_SYNC guarantees
   durability. They are orthogonal: O_DIRECT is about CACHING, O_SYNC
   is about PERSISTENCE.
2. O_DIRECT requires buffer, offset, and size to be block-aligned because
   DMA hardware cannot handle unaligned transfers.
3. fdatasync() is cheaper than fsync() for in-place overwrites because
   it skips non-essential metadata (mtime). Use pre-allocated files +
   fdatasync for optimal HFT logging.
4. O_SYNC adds ~50-200 us per write (SSD) vs ~0.1 us for buffered.
   Only use for critical audit records.
5. HFT logging pattern: pre-allocate file, O_DIRECT writes with aligned
   buffers, periodic fdatasync. No cache pollution, deterministic latency,
   and data reaches disk.
6. macOS uses F_NOCACHE (advisory, no alignment enforcement) instead of
   O_DIRECT. F_FULLFSYNC (not fsync) is needed for true durability.

Interview question: "Design a low-latency trade logger for an HFT system."
Answer: Pre-allocate a large log file (avoids metadata updates). Open with
O_DIRECT to avoid page cache pollution. Use aligned 4KB buffers allocated
via mmap(-1, size). Write sequentially. Call fdatasync() every N writes
(amortize sync cost). This gives deterministic write latency with no
writeback storms and no cache pollution for trading-critical data.
""")
