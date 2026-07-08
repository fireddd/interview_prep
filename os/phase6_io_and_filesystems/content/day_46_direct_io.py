#!/usr/bin/env python3
"""
===============================================================================
 Day 46 - Direct I/O & Sync Semantics
 Phase 6: I/O and Filesystems
 OS Internals for HFT Engineers
===============================================================================

THEORY
------
Modern operating systems interpose a page cache between user applications and
persistent storage.  This is great for general workloads (reads are served from
RAM, writes are batched) but introduces *unpredictable latency* -- exactly the
thing an HFT system cannot tolerate.

Direct I/O and explicit sync primitives let the programmer take control of when
and how data reaches the disk, trading throughput for determinism.


KEY CONCEPTS
============

1. O_DIRECT  (Linux) / F_NOCACHE (macOS)
   - Bypasses the kernel page cache entirely.
   - Data is DMA'd directly between a user-space buffer and the storage device.
   - The application becomes responsible for alignment.

2. Alignment requirements (O_DIRECT)
   - Buffer address must be aligned to the logical block size (typically 512 or
     4096 bytes).
   - File offset for each read/write must be a multiple of the block size.
   - Transfer size must be a multiple of the block size.
   - Violation => -EINVAL on Linux.

3. O_SYNC vs O_DSYNC
   - O_SYNC:  every write() blocks until data AND all metadata (timestamps,
     inode, etc.) are persisted on the storage medium.
   - O_DSYNC: every write() blocks until data is persisted; metadata is
     persisted only if it is required for a subsequent data read (i.e., file
     size changes are flushed, but mtime is not).

4. fsync() vs fdatasync()
   - fsync(fd):      flush file data + ALL metadata to disk.
   - fdatasync(fd):  flush file data + metadata only if file size changed.
   - fdatasync is cheaper for in-place overwrites because it skips the extra
     metadata write.

5. When to use what
   +--------------+-----------------------------------+---------------------+
   | Mechanism    | Guarantees                        | Cost                |
   +--------------+-----------------------------------+---------------------+
   | Buffered I/O | None (data may be in page cache)  | Cheapest per-write  |
   | O_DIRECT     | Bypass cache (no caching)         | Alignment overhead  |
   | fdatasync()  | Data durable; metadata if size    | ~1 ms SSD, ~10ms HD |
   | fsync()      | Data + all metadata durable       | Slightly > fdatasync|
   | O_SYNC       | Per-write data+metadata durable   | Most expensive      |
   | O_DSYNC      | Per-write data durable            | Slightly < O_SYNC   |
   +--------------+-----------------------------------+---------------------+


ASCII DIAGRAM: Buffered I/O vs Direct I/O
==========================================

  BUFFERED I/O PATH                       DIRECT I/O PATH
  ==================                      ================

  +------------------+                    +------------------+
  | Application      |                    | Application      |
  | (any buffer)     |                    | (ALIGNED buffer) |
  +--------+---------+                    +--------+---------+
           |                                       |
           v                                       |
  +--------+---------+                             |
  | Page Cache       |  <-- absent in              |
  | (kernel memory)  |      direct I/O             |
  +--------+---------+                             |
           |                                       |
           v                                       v
  +--------+----------------------------------+----+---------+
  |            Block Layer / I/O Scheduler                   |
  +--------+----------------------------------+--------------+
           |                                       |
           v                                       v
  +--------+----------------------------------+----+---------+
  |                  Disk / SSD                              |
  +----------------------------------------------------------+

  Buffered: App -> Page Cache -> (writeback) -> Disk   (async, fast, cached)
  Direct:   App -> Disk                                (sync, deterministic)


SYNC SEMANTICS DIAGRAM
======================

  write()               write() + O_SYNC       write() + fdatasync()
  -------               ----------------       ---------------------
  Data -> Page Cache    Data -> Disk            Data -> Page Cache
  (return immediately)  Metadata -> Disk        then: Data -> Disk
                        (return after both)     (metadata only if size changed)
                                                (return after flush)


HFT RELEVANCE
=============
- Page cache pollution: HFT logging is write-once, read-never during trading.
  Buffered writes pollute the cache, evicting hot data (order books, state).
  O_DIRECT avoids this entirely.

- Deterministic latency: Page cache writeback is triggered by the kernel on its
  own schedule (dirty_ratio, dirty_writeback_centisecs).  A writeback storm can
  stall ALL I/O on the system for milliseconds.  O_DIRECT + fdatasync gives the
  application explicit control.

- Pre-allocated log files: Allocate the log file at startup (fallocate), then
  write with O_DIRECT + fdatasync.  Because the file size never changes,
  fdatasync skips the metadata write -- saving ~50% of sync overhead.

- Cost awareness:
    fsync  on NVMe SSD:  ~0.1-1 ms
    fsync  on SATA SSD:  ~1-5 ms
    fsync  on HDD:       ~5-15 ms
  On the hot path, even 0.1 ms is unacceptable.  Log asynchronously or batch.


INTERVIEW Q&A
=============

Q1: "What is the difference between O_DIRECT and O_SYNC?"
A1: They solve different problems.
    - O_DIRECT controls the DATA PATH: it bypasses the page cache so data moves
      directly between user-space and the storage device via DMA.  It says
      nothing about durability -- the data could be sitting in the disk's
      volatile write cache.
    - O_SYNC controls DURABILITY: every write blocks until the data (and
      metadata) have been committed to persistent storage.  The data still
      flows through the page cache.
    You can combine them: O_DIRECT | O_SYNC gives you cache bypass AND
    per-write durability.

Q2: "Why does O_DIRECT require aligned buffers?"
A2: When the page cache is in the loop, the kernel copies data between the
    user buffer and aligned kernel pages, then DMA's from those pages.  With
    O_DIRECT, the kernel programs the DMA engine to transfer directly to/from
    the user buffer.  DMA controllers require source and destination addresses
    (and lengths) to be aligned to the device's logical block size (512 or 4096
    bytes).  If the user buffer is unaligned, the DMA transfer would cross page
    boundaries unpredictably, so the kernel rejects it with EINVAL.

Q3: "When would an HFT system use O_DIRECT?"
A3: Primarily for logging and market-data recording:
    1. Avoids cache pollution -- write-once log data would evict hot market-data
       pages from the page cache.
    2. Deterministic write latency -- no surprise writeback storms.
    3. Combined with pre-allocated files and fdatasync, it provides crash-safe
       logging with minimal overhead.
    4. Some HFT systems also use O_DIRECT for reading large reference-data
       files at startup to avoid polluting the cache with one-time reads.

Q4: "What is cheaper: fsync or fdatasync?"
A4: fdatasync is cheaper.  fsync flushes data AND all metadata (mtime, atime,
    ctime, etc.) to disk.  fdatasync flushes data and metadata only if the
    file size changed.  For an append-to-preallocated-file workload (common in
    HFT logging), the file size does not change (the space was pre-allocated
    with fallocate), so fdatasync skips the metadata write entirely.  This
    saves one disk I/O per sync -- a ~50% reduction in sync cost on HDDs and
    a measurable improvement on SSDs.

Q5: "How do you create aligned buffers in user space?"
A5: Three common approaches:
    1. posix_memalign() / aligned_alloc() in C -- allocates heap memory with a
       specified alignment.
    2. mmap() with MAP_ANONYMOUS -- returns page-aligned memory (4096-byte
       aligned on most systems), which satisfies any block-size requirement.
    3. In Python, use ctypes to call posix_memalign, or use mmap.mmap(-1, size)
       to get page-aligned anonymous memory.
    The key is that the buffer's starting address modulo the block size must be
    zero.

===============================================================================
"""

import os
import sys
import time
import mmap
import ctypes
import ctypes.util
import tempfile
import struct
import platform
import errno

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------
IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
PLATFORM_NAME = platform.system()
BLOCK_SIZE = 4096  # Most modern disks / filesystems use 4K blocks


def banner(title: str) -> None:
    """Print a visible section banner."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)


def get_temp_path(name: str) -> str:
    """Return a path inside the system temp directory."""
    return os.path.join(tempfile.gettempdir(), f"day46_{name}_{os.getpid()}")


def cleanup(*paths: str) -> None:
    """Remove temp files silently."""
    for p in paths:
        try:
            os.unlink(p)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Helper: create an aligned buffer using mmap (portable)
# ---------------------------------------------------------------------------
def create_aligned_buffer(size: int, fill_byte: int = 0x42) -> mmap.mmap:
    """
    Allocate *size* bytes of page-aligned memory using anonymous mmap.

    mmap always returns page-aligned addresses (4096-byte on most systems),
    which satisfies O_DIRECT alignment requirements for both 512-byte and
    4096-byte logical block sizes.

    Returns an mmap object that supports the buffer protocol.
    """
    buf = mmap.mmap(-1, size)          # anonymous, page-aligned
    buf[:] = bytes([fill_byte]) * size
    return buf


def create_aligned_buffer_ctypes(size: int, alignment: int = 4096,
                                  fill_byte: int = 0x42) -> ctypes.Array:
    """
    Allocate an aligned buffer via ctypes.  On systems that support
    posix_memalign, this is the closest analog to the C call.

    Falls back to over-allocation + manual alignment if posix_memalign
    is unavailable.
    """
    # Try posix_memalign via libc
    libc_name = ctypes.util.find_library("c")
    if libc_name:
        libc = ctypes.CDLL(libc_name, use_errno=True)
        ptr = ctypes.c_void_p()
        ret = libc.posix_memalign(ctypes.byref(ptr), alignment, size)
        if ret == 0 and ptr.value is not None:
            # Wrap the raw pointer in a ctypes array so we can use it
            ArrayType = ctypes.c_char * size
            buf = ArrayType.from_address(ptr.value)
            ctypes.memset(ptr, fill_byte, size)
            # Attach the pointer so it is not garbage-collected
            buf._raw_ptr = ptr
            return buf

    # Fallback: over-allocate and align manually
    raw = (ctypes.c_char * (size + alignment))()
    raw_addr = ctypes.addressof(raw)
    offset = (alignment - (raw_addr % alignment)) % alignment
    ArrayType = ctypes.c_char * size
    buf = ArrayType.from_address(raw_addr + offset)
    ctypes.memset(raw_addr + offset, fill_byte, size)
    buf._raw_storage = raw  # prevent GC
    return buf


# ===================================================================
# DEMO 1: Buffered I/O vs Direct I/O write performance
# ===================================================================
def demo_buffered_vs_direct():
    banner("DEMO 1: Buffered I/O vs Direct I/O Write Performance")

    total_bytes = 4 * 1024 * 1024  # 4 MiB
    chunk_size = BLOCK_SIZE        # write in 4K chunks
    iterations = total_bytes // chunk_size
    path_buffered = get_temp_path("buffered.dat")
    path_direct = get_temp_path("direct.dat")

    print(f"Platform:        {PLATFORM_NAME}")
    print(f"Write size:      {total_bytes // 1024} KiB in {iterations} x {chunk_size}-byte writes")

    # --- Buffered write ---
    data = b"\xAA" * chunk_size
    fd = os.open(path_buffered, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        os.write(fd, data)
    os.fsync(fd)  # ensure everything hits disk for fair comparison
    t1 = time.perf_counter_ns()
    os.close(fd)
    buffered_us = (t1 - t0) / 1_000

    print(f"\nBuffered write:  {buffered_us:,.0f} us  "
          f"({total_bytes / (buffered_us / 1e6) / 1e6:.1f} MB/s)")

    # --- Direct I/O write ---
    buf = create_aligned_buffer(chunk_size, fill_byte=0xBB)

    try:
        if IS_LINUX:
            flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_DIRECT
            fd = os.open(path_direct, flags, 0o644)
        elif IS_MACOS:
            fd = os.open(path_direct, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
            # F_NOCACHE = 48 on macOS -- disable caching for this fd
            import fcntl
            F_NOCACHE = 48
            fcntl.fcntl(fd, F_NOCACHE, 1)
        else:
            print(f"  [SKIP] Direct I/O not demonstrated on {PLATFORM_NAME}")
            cleanup(path_buffered)
            buf.close()
            return

        t0 = time.perf_counter_ns()
        for _ in range(iterations):
            os.write(fd, buf[:chunk_size])
        os.fsync(fd)
        t1 = time.perf_counter_ns()
        os.close(fd)
        direct_us = (t1 - t0) / 1_000

        print(f"Direct write:    {direct_us:,.0f} us  "
              f"({total_bytes / (direct_us / 1e6) / 1e6:.1f} MB/s)")

        ratio = direct_us / buffered_us if buffered_us > 0 else float("inf")
        print(f"\nDirect / Buffered ratio: {ratio:.2f}x")
        print("\nInterpretation:")
        print("  Buffered writes go to the page cache and return immediately.")
        print("  Direct writes bypass the cache and hit the device (or its")
        print("  write-back cache).  Direct I/O is typically slower in raw")
        print("  throughput but offers DETERMINISTIC latency per write -- no")
        print("  surprise writeback storms.")

    except OSError as e:
        print(f"  [ERROR] Direct I/O failed: {e}")
        print("  This can happen in containers or on filesystems that do not")
        print("  support O_DIRECT (e.g., tmpfs).  Try a real filesystem.")

    finally:
        buf.close()
        cleanup(path_buffered, path_direct)


# ===================================================================
# DEMO 2: Alignment requirements -- unaligned vs aligned
# ===================================================================
def demo_alignment_requirements():
    banner("DEMO 2: Alignment Requirements for Direct I/O")

    path = get_temp_path("alignment.dat")
    fd = -1

    print("""
Direct I/O requires THREE alignment constraints:
  1. Buffer address must be aligned to logical block size.
  2. File offset must be a multiple of the block size.
  3. Write size must be a multiple of the block size.

Violating any of these typically yields EINVAL on Linux.
On macOS, F_NOCACHE is more lenient but alignment still helps performance.
""")

    try:
        if IS_LINUX:
            flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_DIRECT
        elif IS_MACOS:
            flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC
        else:
            print(f"  [SKIP] Not supported on {PLATFORM_NAME}")
            return

        fd = os.open(path, flags, 0o644)

        if IS_MACOS:
            import fcntl
            fcntl.fcntl(fd, 48, 1)  # F_NOCACHE

        # --- Test 1: Unaligned buffer ---
        print("[Test 2a] Writing with an UNALIGNED buffer (heap bytes object)...")
        unaligned = b"\xCC" * BLOCK_SIZE  # bytes object -- not guaranteed aligned
        # On Linux with O_DIRECT this will likely fail; on macOS it may succeed.
        try:
            n = os.write(fd, unaligned)
            print(f"  Result: wrote {n} bytes (platform was lenient)")
        except OSError as e:
            print(f"  Result: OS error {e.errno} ({os.strerror(e.errno)})")
            if e.errno == errno.EINVAL:
                print("  => EINVAL -- exactly what we expect for unaligned O_DIRECT!")

        # Reset file position
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)

        # --- Test 2: Aligned buffer ---
        print("\n[Test 2b] Writing with an ALIGNED buffer (mmap-backed)...")
        aligned_buf = create_aligned_buffer(BLOCK_SIZE, fill_byte=0xDD)
        try:
            n = os.write(fd, aligned_buf[:BLOCK_SIZE])
            print(f"  Result: wrote {n} bytes -- success!")
        except OSError as e:
            print(f"  Result: OS error {e.errno} ({os.strerror(e.errno)})")
        finally:
            aligned_buf.close()

        # --- Test 3: Unaligned size ---
        print("\n[Test 2c] Writing aligned buffer but UNALIGNED size (100 bytes)...")
        aligned_buf2 = create_aligned_buffer(BLOCK_SIZE, fill_byte=0xEE)
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        try:
            n = os.write(fd, aligned_buf2[:100])  # 100 is not a multiple of 4096
            print(f"  Result: wrote {n} bytes (platform was lenient)")
        except OSError as e:
            print(f"  Result: OS error {e.errno} ({os.strerror(e.errno)})")
            if e.errno == errno.EINVAL:
                print("  => EINVAL -- size must be a multiple of the block size!")
        finally:
            aligned_buf2.close()

        # --- Test 4: Unaligned offset ---
        print("\n[Test 2d] Writing aligned buffer at UNALIGNED offset (offset=7)...")
        aligned_buf3 = create_aligned_buffer(BLOCK_SIZE, fill_byte=0xFF)
        # First make the file large enough
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        spacer = create_aligned_buffer(BLOCK_SIZE * 2)
        os.write(fd, spacer[:BLOCK_SIZE * 2])
        spacer.close()
        os.lseek(fd, 7, os.SEEK_SET)  # unaligned offset
        try:
            n = os.write(fd, aligned_buf3[:BLOCK_SIZE])
            print(f"  Result: wrote {n} bytes (platform was lenient)")
        except OSError as e:
            print(f"  Result: OS error {e.errno} ({os.strerror(e.errno)})")
            if e.errno == errno.EINVAL:
                print("  => EINVAL -- offset must be aligned to block size!")
        finally:
            aligned_buf3.close()

    except OSError as e:
        print(f"  [ERROR] Could not open file with direct I/O: {e}")

    finally:
        if fd >= 0:
            os.close(fd)
        cleanup(path)


# ===================================================================
# DEMO 3: fsync vs fdatasync performance comparison
# ===================================================================
def demo_fsync_vs_fdatasync():
    banner("DEMO 3: fsync() vs fdatasync() Performance Comparison")

    print("""
fsync()      -- flush data + ALL metadata to persistent storage
fdatasync()  -- flush data + metadata ONLY IF file size changed

For in-place overwrites of a pre-allocated file, fdatasync() is cheaper
because it can skip the metadata (mtime) update on disk.
""")

    if not IS_LINUX and not IS_MACOS:
        print(f"  [SKIP] Not supported on {PLATFORM_NAME}")
        return

    path = get_temp_path("sync_test.dat")
    num_syncs = 200
    chunk = b"\x55" * 512  # small write

    # Pre-allocate the file so appends don't change file size
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    preallocate_size = num_syncs * len(chunk)
    os.write(fd, b"\x00" * preallocate_size)
    os.fsync(fd)
    os.close(fd)

    # --- fsync benchmark ---
    fd = os.open(path, os.O_WRONLY, 0o644)
    os.lseek(fd, 0, os.SEEK_SET)
    t0 = time.perf_counter_ns()
    for i in range(num_syncs):
        os.write(fd, chunk)
        os.fsync(fd)
    t1 = time.perf_counter_ns()
    os.close(fd)
    fsync_us = (t1 - t0) / 1_000
    fsync_per = fsync_us / num_syncs

    print(f"fsync()      x {num_syncs}:  {fsync_us:>10,.0f} us total,  "
          f"{fsync_per:>8,.1f} us/call")

    # --- fdatasync benchmark ---
    fd = os.open(path, os.O_WRONLY, 0o644)
    os.lseek(fd, 0, os.SEEK_SET)
    t0 = time.perf_counter_ns()
    for i in range(num_syncs):
        os.write(fd, chunk)
        os.fdatasync(fd) if IS_LINUX else os.fsync(fd)
        # macOS does not expose fdatasync via os module; we note this below.
    t1 = time.perf_counter_ns()
    os.close(fd)
    fdata_us = (t1 - t0) / 1_000
    fdata_per = fdata_us / num_syncs

    if IS_MACOS:
        print(f"fdatasync()  x {num_syncs}:  (not available in Python os module on macOS)")
        print("  macOS note: fdatasync() exists in libc but Python's os module")
        print("  does not expose it.  You can call it via ctypes:")
        print("    libc = ctypes.CDLL('libSystem.B.dylib')")
        print("    libc.fdatasync(fd)")
        print()
        # Actually call it via ctypes for a real benchmark
        libc = ctypes.CDLL("libSystem.B.dylib", use_errno=True)
        fd = os.open(path, os.O_WRONLY, 0o644)
        os.lseek(fd, 0, os.SEEK_SET)
        t0 = time.perf_counter_ns()
        for i in range(num_syncs):
            os.write(fd, chunk)
            libc.fdatasync(fd)
        t1 = time.perf_counter_ns()
        os.close(fd)
        fdata_us = (t1 - t0) / 1_000
        fdata_per = fdata_us / num_syncs
        print(f"fdatasync()  x {num_syncs} (via ctypes): {fdata_us:>10,.0f} us total,  "
              f"{fdata_per:>8,.1f} us/call")
    else:
        print(f"fdatasync()  x {num_syncs}:  {fdata_us:>10,.0f} us total,  "
              f"{fdata_per:>8,.1f} us/call")

    if fsync_per > 0:
        savings = ((fsync_per - fdata_per) / fsync_per) * 100
        print(f"\nfdatasync savings vs fsync: {savings:+.1f}%")
        print("\nNote: On pre-allocated files (no size change), fdatasync skips")
        print("the metadata flush.  The savings depend on the storage device")
        print("and filesystem.  On journaling filesystems like ext4 with")
        print("'data=ordered', the difference can be significant.")

    cleanup(path)


# ===================================================================
# DEMO 4: O_SYNC writes vs buffered writes
# ===================================================================
def demo_osync_cost():
    banner("DEMO 4: O_SYNC Write Cost vs Buffered Writes")

    print("""
O_SYNC makes every write() block until data AND metadata are on persistent
storage.  This is the most expensive write mode -- essentially an fsync()
after every single write().
""")

    path_buffered = get_temp_path("osync_buf.dat")
    path_sync = get_temp_path("osync_sync.dat")
    num_writes = 200
    chunk = b"\x77" * 512

    # --- Buffered writes ---
    fd = os.open(path_buffered, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    t0 = time.perf_counter_ns()
    for _ in range(num_writes):
        os.write(fd, chunk)
    t1 = time.perf_counter_ns()
    os.close(fd)
    buf_us = (t1 - t0) / 1_000
    buf_per = buf_us / num_writes

    print(f"Buffered     x {num_writes}:  {buf_us:>10,.0f} us total,  "
          f"{buf_per:>8,.1f} us/write")

    # --- O_SYNC writes ---
    try:
        sync_flag = os.O_SYNC  # available on both Linux and macOS
        fd = os.open(path_sync,
                     os.O_CREAT | os.O_WRONLY | os.O_TRUNC | sync_flag, 0o644)
        t0 = time.perf_counter_ns()
        for _ in range(num_writes):
            os.write(fd, chunk)
        t1 = time.perf_counter_ns()
        os.close(fd)
        sync_us = (t1 - t0) / 1_000
        sync_per = sync_us / num_writes

        print(f"O_SYNC       x {num_writes}:  {sync_us:>10,.0f} us total,  "
              f"{sync_per:>8,.1f} us/write")

        if buf_per > 0:
            ratio = sync_per / buf_per
            print(f"\nO_SYNC is {ratio:.0f}x slower per write than buffered.")

        print("\nThis is why HFT systems NEVER use O_SYNC on the hot path.")
        print("Instead, they batch writes and call fdatasync() periodically,")
        print("or use O_DIRECT with explicit fdatasync() at controlled points.")

    except AttributeError:
        print(f"  [SKIP] O_SYNC not available on this Python build")
    except OSError as e:
        print(f"  [ERROR] O_SYNC write failed: {e}")

    finally:
        cleanup(path_buffered, path_sync)


# ===================================================================
# DEMO 5: Creating aligned buffers and performing direct I/O
# ===================================================================
def demo_aligned_buffers():
    banner("DEMO 5: Aligned Buffer Techniques for Direct I/O")

    print("""
Direct I/O requires buffers whose starting address is aligned to the
device's logical block size.  Here we demonstrate three techniques:

  1. mmap.mmap(-1, size)         -- anonymous mmap, always page-aligned
  2. ctypes + posix_memalign     -- explicit alignment via libc
  3. Over-allocate + manual align -- portable fallback
""")

    # ---- Technique 1: mmap ----
    print("[Technique 1] Anonymous mmap")
    size = BLOCK_SIZE * 4  # 16 KiB
    buf_mmap = mmap.mmap(-1, size)
    # Get the address (implementation detail: id() often IS the address in
    # CPython, but we use ctypes for correctness)
    addr_mmap = ctypes.addressof(ctypes.c_char.from_buffer(buf_mmap))
    print(f"  Address:   0x{addr_mmap:016x}")
    print(f"  Aligned to 4096? {'YES' if addr_mmap % 4096 == 0 else 'NO'}")
    print(f"  Aligned to 512?  {'YES' if addr_mmap % 512 == 0 else 'NO'}")

    # ---- Technique 2: posix_memalign via ctypes ----
    print("\n[Technique 2] posix_memalign via ctypes")
    libc_name = ctypes.util.find_library("c")
    if libc_name:
        libc = ctypes.CDLL(libc_name, use_errno=True)
        ptr = ctypes.c_void_p()
        alignment = 4096
        ret = libc.posix_memalign(ctypes.byref(ptr), alignment, size)
        if ret == 0 and ptr.value:
            print(f"  Address:   0x{ptr.value:016x}")
            print(f"  Aligned to {alignment}? "
                  f"{'YES' if ptr.value % alignment == 0 else 'NO'}")
            libc.free(ptr)
        else:
            print(f"  posix_memalign returned error code {ret}")
    else:
        print("  libc not found -- skipping")

    # ---- Technique 3: Over-allocate ----
    print("\n[Technique 3] Over-allocate + manual alignment")
    alignment = 4096
    raw = bytearray(size + alignment)
    raw_addr = ctypes.addressof((ctypes.c_char * len(raw)).from_buffer(raw))
    offset = (alignment - (raw_addr % alignment)) % alignment
    aligned_addr = raw_addr + offset
    print(f"  Raw address:     0x{raw_addr:016x}")
    print(f"  Aligned address: 0x{aligned_addr:016x}  (offset +{offset})")
    print(f"  Aligned to {alignment}? "
          f"{'YES' if aligned_addr % alignment == 0 else 'NO'}")

    # ---- Actually do Direct I/O with the mmap buffer ----
    print("\n[Direct I/O Write using mmap buffer]")
    path = get_temp_path("aligned_dio.dat")
    write_size = BLOCK_SIZE
    buf_mmap[:write_size] = bytes(range(256)) * (write_size // 256)

    try:
        if IS_LINUX:
            flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_DIRECT
            fd = os.open(path, flags, 0o644)
        elif IS_MACOS:
            fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
            import fcntl
            fcntl.fcntl(fd, 48, 1)  # F_NOCACHE
        else:
            print(f"  [SKIP] Not supported on {PLATFORM_NAME}")
            buf_mmap.close()
            return

        n = os.write(fd, buf_mmap[:write_size])
        os.fsync(fd)
        os.close(fd)
        print(f"  Wrote {n} bytes with direct I/O using aligned mmap buffer.")

        # Verify by reading back
        fd = os.open(path, os.O_RDONLY)
        readback = os.read(fd, write_size)
        os.close(fd)
        match = readback == buf_mmap[:write_size]
        print(f"  Read-back verification: {'PASS' if match else 'FAIL'}")

    except OSError as e:
        print(f"  [ERROR] Direct I/O failed: {e}")

    finally:
        buf_mmap.close()
        cleanup(path)


# ===================================================================
# KEY TAKEAWAYS
# ===================================================================
def print_takeaways():
    banner("KEY TAKEAWAYS")
    print("""
1. O_DIRECT bypasses the page cache.  It does NOT guarantee durability.
   You still need fsync/fdatasync to ensure data is on persistent media.

2. O_SYNC/O_DSYNC provide per-write durability.  They are expensive --
   essentially an fsync after every write.  Avoid on the hot path.

3. fdatasync < fsync in cost.  Use fdatasync with pre-allocated files
   to skip unnecessary metadata flushes.

4. Alignment is non-negotiable for O_DIRECT: buffer address, file offset,
   and transfer size must all be multiples of the logical block size.

5. HFT logging pattern:
   - Pre-allocate log file at startup (fallocate)
   - Open with O_DIRECT (bypass cache, avoid pollution)
   - Write with aligned buffers in block-sized chunks
   - Call fdatasync() at controlled intervals (not every write)
   - Result: deterministic latency, crash-safe, no cache pollution

6. macOS uses F_NOCACHE (fcntl flag 48) instead of O_DIRECT.
   It is advisory and less strict about alignment than Linux's O_DIRECT.

7. The page cache is a double-edged sword:
   + Great for repeated reads and bursty writes (throughput)
   - Terrible for latency-sensitive workloads (unpredictable writeback)

8. Combining O_DIRECT | O_SYNC gives you both cache bypass AND
   per-write durability -- the maximum-safety, minimum-performance option.
""")


# ===================================================================
# Main
# ===================================================================
def main():
    print(__doc__)

    demo_buffered_vs_direct()
    demo_alignment_requirements()
    demo_fsync_vs_fdatasync()
    demo_osync_cost()
    demo_aligned_buffers()
    print_takeaways()

    print("\n[All demos complete]\n")


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - LWN, "Ensuring data reaches disk" — the definitive walk-through of
#   O_SYNC, O_DIRECT, fsync/fdatasync, and the layers data must cross.
#   https://lwn.net/Articles/457667/
# - open(2) — buffered vs O_DIRECT (bypassing the page cache), plus O_SYNC
#   and O_DSYNC flag semantics and alignment.
#   https://man7.org/linux/man-pages/man2/open.2.html
# - fsync(2) — forcing file data and metadata to stable storage, and the
#   fdatasync distinction.
#   https://man7.org/linux/man-pages/man2/fsync.2.html
# =============================================================================
