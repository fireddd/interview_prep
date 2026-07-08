#!/usr/bin/env python3
"""
Day 23 - Memory-Mapped Files (mmap)
=====================================

Map files or anonymous memory directly into a process's virtual address space,
bypassing the read/write system call overhead and leveraging the kernel's page
cache for zero-copy access.

CORE CONCEPTS
-------------

1. The mmap() System Call
   mmap(addr, length, prot, flags, fd, offset) -> pointer

   - addr:   Hint address (usually NULL / 0 => kernel chooses)
   - length: How many bytes to map
   - prot:   PROT_READ | PROT_WRITE | PROT_EXEC | PROT_NONE
   - flags:  MAP_SHARED | MAP_PRIVATE | MAP_ANONYMOUS | MAP_POPULATE ...
   - fd:     File descriptor (-1 for anonymous mappings)
   - offset: Offset into the file (must be page-aligned)

2. Shared vs Private Mappings (MAP_SHARED vs MAP_PRIVATE)

   MAP_SHARED:
     - Changes are visible to other processes mapping the same region
     - Changes are written through to the underlying file (for file-backed)
     - Used for IPC and persistent storage

   MAP_PRIVATE:
     - Copy-on-write semantics: writes create private copies of pages
     - Changes are NOT visible to other processes
     - Changes are NOT written to the underlying file
     - Used for loading executables, private scratch memory

3. File-backed vs Anonymous Mappings

   File-backed (fd >= 0):
     - Maps a file's contents into memory
     - Reads/writes go through the page cache
     - Changes persist (MAP_SHARED) or are private (MAP_PRIVATE)

   Anonymous (MAP_ANONYMOUS, fd = -1):
     - Not backed by any file; initialized to zero
     - Used for heap memory, shared memory between fork()'d processes
     - MAP_SHARED|MAP_ANONYMOUS => shared between parent and child

4. Related System Calls

   msync(addr, length, flags):
     - MS_SYNC:  synchronous flush to disk
     - MS_ASYNC: schedule async flush
     Force dirty pages to be written to the backing file.

   munmap(addr, length):
     - Unmap a previously mapped region. Pages become inaccessible.

   madvise(addr, length, advice):
     - MADV_SEQUENTIAL: expect sequential access => aggressive readahead
     - MADV_RANDOM:     expect random access => disable readahead
     - MADV_DONTNEED:   pages not needed soon => kernel can free them
     - MADV_WILLNEED:   pages will be needed soon => trigger readahead
     - MADV_HUGEPAGE:   eligible for transparent huge pages (Linux)

   MAP_POPULATE:
     - Pre-fault all pages at mmap time (avoid later page faults)
     - Critical for latency-sensitive applications

   MAP_HUGETLB:
     - Use huge pages (2MB or 1GB) for the mapping
     - Reduces TLB misses for large allocations


VIRTUAL ADDRESS SPACE AND MMAP
-------------------------------

    Process Virtual Address Space            Physical Memory / File
    +--------------------------+
    |        Stack             |
    |          |               |
    |          v               |
    +--------------------------+
    |                          |
    |   mmap'd region (file)  -----+
    |   [0x7f0000000000]       |   |      +------------------+
    +--------------------------+   +----> | File on disk     |
    |                          |          | (page cache)     |
    |   mmap'd region (anon)  -----+      +------------------+
    |   [0x7efff0000000]       |   |
    +--------------------------+   +----> [ Anonymous pages ]
    |          ^               |          [ (zero-filled)   ]
    |          |               |
    |        Heap (brk)        |
    +--------------------------+
    |   .bss / .data / .text   |
    +--------------------------+

    On access (page fault):
    1. CPU raises fault -> kernel page fault handler
    2. Kernel looks up VMA (vm_area_struct) for the address
    3. For file-backed: read page from disk into page cache, map it
    4. For anonymous:   allocate zeroed page, map it
    5. Update PTE, return to userspace (transparent to the process)


HFT RELEVANCE
--------------
- Shared memory IPC: Fastest IPC mechanism. Two processes mmap the same
  region; one writes market data, the other reads. No syscall overhead
  for each message, no kernel copy.
- Market data replay: mmap an entire capture file, access it like an
  array. Kernel handles paging automatically.
- Pre-faulting with MAP_POPULATE: Eliminate page fault latency during
  trading. All pages resident before first access.
- Huge pages via MAP_HUGETLB: Reduce TLB pressure for large shared
  memory segments holding order books.
- madvise(MADV_SEQUENTIAL): Hint to kernel when scanning market data
  files sequentially => enables aggressive prefetch.


INTERVIEW Q&A
-------------

Q: "What's the difference between MAP_SHARED and MAP_PRIVATE?"
A: MAP_SHARED makes changes visible to all processes mapping the same
   region and propagates writes to the backing file. MAP_PRIVATE uses
   copy-on-write: the first write to a page creates a private copy, so
   changes are invisible to other processes and never reach the file.
   MAP_SHARED is used for IPC and persistent storage; MAP_PRIVATE is
   used for loading executables and private scratch data.

Q: "When would you use mmap vs read/write?"
A: mmap wins when you need random access to large files (no seek+read
   overhead), when multiple processes share the same file (single page
   cache copy), or when you want zero-copy access. read/write wins for
   small sequential reads, when you need precise control over I/O
   timing, or when the file is on a network filesystem where mmap
   semantics are murky. In HFT, mmap is preferred for shared memory IPC
   and market data replay; read/write for small config files.

Q: "How is mmap used for IPC in HFT systems?"
A: Two (or more) processes mmap the same shared memory region (either a
   file in /dev/shm or MAP_SHARED|MAP_ANONYMOUS after fork). The
   producer writes market data or order state into the region; the
   consumer reads it directly. No system call per message, no kernel
   buffer copy. Combined with lock-free data structures (SPSC ring
   buffers), this gives sub-microsecond IPC latency. The shared region
   is often backed by huge pages and pre-faulted with MAP_POPULATE.
"""

import mmap
import os
import sys
import time
import struct
import tempfile
import multiprocessing


def demo_file_mmap_read_write():
    """Demo 1: mmap a file for reading and writing, show changes persist."""
    print("=" * 70)
    print("DEMO 1: File-backed mmap - Read/Write with Persistence")
    print("=" * 70)

    # Create a temporary file with known content
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dat")
    tmp_path = tmp.name
    original = b"Hello, mmap world! This is the original content.\n"
    tmp.write(original)
    tmp.write(b"\x00" * (4096 - len(original)))  # Pad to a full page
    tmp.close()

    print(f"[1] Created temp file: {tmp_path}")
    print(f"    Original content: {original[:50]}")

    # Open and mmap the file for read/write
    fd = os.open(tmp_path, os.O_RDWR)
    mm = mmap.mmap(fd, 4096, access=mmap.ACCESS_WRITE)

    print(f"\n[2] mmap'd file (size={mm.size()} bytes)")
    print(f"    Read from mmap: {mm[:len(original)]}")

    # Modify through mmap
    replacement = b"MODIFIED via mmap!"
    mm[:len(replacement)] = replacement
    mm.flush()  # msync equivalent

    print(f"\n[3] Wrote via mmap: {replacement}")
    print(f"    mmap now reads: {mm[:50]}")

    # Close mmap and reopen file to prove persistence
    mm.close()
    os.close(fd)

    with open(tmp_path, "rb") as f:
        persisted = f.read(50)
    print(f"\n[4] After close, file reads: {persisted}")
    print(f"    Changes persisted to disk: {persisted.startswith(replacement)}")

    os.unlink(tmp_path)
    print()


def demo_shared_memory_ipc():
    """Demo 2: Shared memory between two processes using mmap."""
    print("=" * 70)
    print("DEMO 2: Shared Memory IPC between Processes")
    print("=" * 70)

    # We use a temp file for portability (MAP_ANONYMOUS + fork is
    # Linux-specific in the C API; Python's mmap uses files on all platforms)
    tmp_path = tempfile.mktemp(suffix=".shm")
    shm_size = 4096

    # Create the shared memory file
    with open(tmp_path, "wb") as f:
        f.write(b"\x00" * shm_size)

    def writer_process(path, size):
        """Child process: writes market data ticks into shared memory."""
        fd = os.open(path, os.O_RDWR)
        mm = mmap.mmap(fd, size, access=mmap.ACCESS_WRITE)
        for i in range(10):
            # Write a "tick": 8-byte sequence number + 8-byte price
            offset = 0
            data = struct.pack("Qd", i, 100.0 + i * 0.25)
            mm[offset:offset + len(data)] = data
            mm.flush()
            time.sleep(0.05)
        # Signal done
        mm[0:8] = struct.pack("Q", 0xFFFFFFFFFFFFFFFF)
        mm.flush()
        mm.close()
        os.close(fd)

    # Start writer in a child process
    p = multiprocessing.Process(target=writer_process, args=(tmp_path, shm_size))
    p.start()

    # Parent reads from shared memory
    fd = os.open(tmp_path, os.O_RDONLY)
    mm = mmap.mmap(fd, shm_size, access=mmap.ACCESS_READ)

    print("[Producer writes ticks, Consumer reads from shared mmap region]")
    last_seq = -1
    reads = 0
    while reads < 20:
        seq, price = struct.unpack("Qd", mm[0:16])
        if seq == 0xFFFFFFFFFFFFFFFF:
            print(f"  Consumer: received DONE signal")
            break
        if seq != last_seq:
            print(f"  Consumer: seq={seq:3d}  price={price:.2f}")
            last_seq = seq
        reads += 1
        time.sleep(0.03)

    mm.close()
    os.close(fd)
    p.join()
    os.unlink(tmp_path)
    print()


def demo_mmap_vs_read_performance():
    """Demo 3: Performance comparison - mmap vs read() for file access."""
    print("=" * 70)
    print("DEMO 3: Performance Comparison - mmap vs read()")
    print("=" * 70)

    # Create a test file (8 MB)
    file_size = 8 * 1024 * 1024
    tmp_path = tempfile.mktemp(suffix=".bench")

    print(f"[1] Creating {file_size // (1024*1024)} MB test file...")
    with open(tmp_path, "wb") as f:
        # Write structured data: 8-byte integers
        chunk = struct.pack("Q" * 1024, *range(1024))
        for _ in range(file_size // len(chunk)):
            f.write(chunk)

    num_iterations = 5

    # Method 1: Sequential read with read()
    total_read = 0
    for _ in range(num_iterations):
        start = time.perf_counter()
        checksum = 0
        with open(tmp_path, "rb") as f:
            while True:
                data = f.read(4096)
                if not data:
                    break
                # Sum first 8 bytes of each chunk as a simple checksum
                if len(data) >= 8:
                    checksum += struct.unpack("Q", data[:8])[0]
        elapsed = time.perf_counter() - start
        total_read += elapsed
    avg_read = total_read / num_iterations

    # Method 2: mmap access
    total_mmap = 0
    for _ in range(num_iterations):
        start = time.perf_counter()
        fd = os.open(tmp_path, os.O_RDONLY)
        mm = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)
        checksum = 0
        for offset in range(0, len(mm), 4096):
            end = min(offset + 8, len(mm))
            if end - offset >= 8:
                checksum += struct.unpack("Q", mm[offset:offset + 8])[0]
        mm.close()
        os.close(fd)
        elapsed = time.perf_counter() - start
        total_mmap += elapsed
    avg_mmap = total_mmap / num_iterations

    print(f"\n  Sequential read() avg: {avg_read*1000:.2f} ms")
    print(f"  mmap access avg:      {avg_mmap*1000:.2f} ms")
    ratio = avg_read / avg_mmap if avg_mmap > 0 else float('inf')
    print(f"  Ratio (read/mmap):    {ratio:.2f}x")
    print(f"\n  Note: On warm cache, mmap avoids syscall-per-read overhead.")
    print(f"  On cold cache, both trigger disk I/O; mmap wins on random access.")

    os.unlink(tmp_path)
    print()


def demo_madvise_hints():
    """Demo 4: madvise usage - sequential vs random access hints."""
    print("=" * 70)
    print("DEMO 4: madvise() Hints - MADV_SEQUENTIAL vs MADV_RANDOM")
    print("=" * 70)

    file_size = 4 * 1024 * 1024  # 4 MB
    tmp_path = tempfile.mktemp(suffix=".adv")

    with open(tmp_path, "wb") as f:
        f.write(os.urandom(file_size))

    import random

    def sequential_scan(mm):
        """Read every page sequentially."""
        total = 0
        for off in range(0, len(mm), 4096):
            total += mm[off]
        return total

    def random_scan(mm, num_accesses=1000):
        """Read random pages."""
        total = 0
        max_off = len(mm) - 1
        for _ in range(num_accesses):
            off = random.randint(0, max_off)
            total += mm[off]
        return total

    # Test sequential access with MADV_SEQUENTIAL hint
    fd = os.open(tmp_path, os.O_RDONLY)
    mm = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)

    # Python's mmap.madvise is available in Python 3.8+
    has_madvise = hasattr(mm, 'madvise')

    if has_madvise:
        print("[1] Sequential scan with MADV_SEQUENTIAL hint:")
        mm.madvise(mmap.MADV_SEQUENTIAL)
        start = time.perf_counter()
        sequential_scan(mm)
        seq_time = time.perf_counter() - start
        print(f"    Time: {seq_time*1000:.2f} ms")

        print("\n[2] Sequential scan with MADV_RANDOM hint (suboptimal):")
        mm.madvise(mmap.MADV_RANDOM)
        start = time.perf_counter()
        sequential_scan(mm)
        rand_time = time.perf_counter() - start
        print(f"    Time: {rand_time*1000:.2f} ms")

        print(f"\n    MADV_SEQUENTIAL speedup: {rand_time/seq_time:.2f}x")
        print("    (MADV_SEQUENTIAL enables kernel readahead for sequential scans)")

        print("\n[3] Random scan with MADV_RANDOM hint:")
        mm.madvise(mmap.MADV_RANDOM)
        start = time.perf_counter()
        random_scan(mm)
        r_rand = time.perf_counter() - start
        print(f"    Time: {r_rand*1000:.2f} ms")

        print("\n[4] Random scan with MADV_SEQUENTIAL hint (suboptimal):")
        mm.madvise(mmap.MADV_SEQUENTIAL)
        start = time.perf_counter()
        random_scan(mm)
        r_seq = time.perf_counter() - start
        print(f"    Time: {r_seq*1000:.2f} ms")

        print(f"\n    MADV_RANDOM advantage: {r_seq/r_rand:.2f}x")
        print("    (MADV_RANDOM disables readahead, avoiding wasted I/O for random access)")

        # MADV_DONTNEED demo
        print("\n[5] MADV_DONTNEED - release pages back to kernel:")
        mm.madvise(mmap.MADV_DONTNEED)
        print("    Pages released. Next access will re-fault from page cache/disk.")
    else:
        print("    mmap.madvise() not available (requires Python 3.8+)")
        print("    Demonstrating access patterns without kernel hints:")
        start = time.perf_counter()
        sequential_scan(mm)
        print(f"    Sequential scan: {(time.perf_counter()-start)*1000:.2f} ms")
        start = time.perf_counter()
        random_scan(mm)
        print(f"    Random scan (1000 accesses): {(time.perf_counter()-start)*1000:.2f} ms")

    mm.close()
    os.close(fd)
    os.unlink(tmp_path)
    print()


def demo_map_populate():
    """Demo 5: MAP_POPULATE - pre-faulted vs lazy mmap page faults."""
    print("=" * 70)
    print("DEMO 5: Pre-faulted (MAP_POPULATE) vs Lazy mmap")
    print("=" * 70)

    file_size = 8 * 1024 * 1024  # 8 MB
    tmp_path = tempfile.mktemp(suffix=".pop")

    with open(tmp_path, "wb") as f:
        f.write(os.urandom(file_size))

    is_linux = sys.platform.startswith("linux")

    # Lazy mmap: pages faulted on first access
    print("[1] Lazy mmap (default) - measuring first-access latency:")
    fd = os.open(tmp_path, os.O_RDONLY)
    mm = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)

    # Measure time to touch every page (triggers page faults)
    start = time.perf_counter()
    total = 0
    for off in range(0, len(mm), 4096):
        total += mm[off]
    lazy_time = time.perf_counter() - start
    print(f"    First full scan (lazy): {lazy_time*1000:.2f} ms")

    # Second scan: pages already resident
    start = time.perf_counter()
    total = 0
    for off in range(0, len(mm), 4096):
        total += mm[off]
    warm_time = time.perf_counter() - start
    print(f"    Second scan (warm):     {warm_time*1000:.2f} ms")
    print(f"    Warm cache speedup:     {lazy_time/warm_time:.1f}x")

    mm.close()
    os.close(fd)

    if is_linux:
        # On Linux, we can use MAP_POPULATE via mmap flags
        print("\n[2] Pre-faulted mmap (MAP_POPULATE) - all pages loaded at mmap time:")
        MAP_POPULATE = 0x008000
        fd = os.open(tmp_path, os.O_RDONLY)

        start_map = time.perf_counter()
        mm = mmap.mmap(fd, 0, flags=mmap.MAP_SHARED | MAP_POPULATE,
                       prot=mmap.PROT_READ)
        map_time = time.perf_counter() - start_map
        print(f"    mmap+populate time: {map_time*1000:.2f} ms (pages pre-faulted)")

        start = time.perf_counter()
        total = 0
        for off in range(0, len(mm), 4096):
            total += mm[off]
        scan_time = time.perf_counter() - start
        print(f"    First scan after populate: {scan_time*1000:.2f} ms")
        print(f"    Total (map+scan): {(map_time+scan_time)*1000:.2f} ms")
        print(f"\n    MAP_POPULATE moves page fault cost to mmap() time,")
        print(f"    making subsequent access deterministic (no surprise faults).")

        mm.close()
        os.close(fd)
    else:
        print(f"\n[2] MAP_POPULATE is Linux-specific (current platform: {sys.platform})")
        print("    On macOS, use madvise(MADV_WILLNEED) to pre-fault pages:")

        fd = os.open(tmp_path, os.O_RDONLY)
        mm = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)

        if hasattr(mm, 'madvise') and hasattr(mmap, 'MADV_WILLNEED'):
            start = time.perf_counter()
            mm.madvise(mmap.MADV_WILLNEED)
            advise_time = time.perf_counter() - start
            print(f"    madvise(MADV_WILLNEED) time: {advise_time*1000:.2f} ms")
            time.sleep(0.1)  # Give kernel time to prefetch

            start = time.perf_counter()
            total = 0
            for off in range(0, len(mm), 4096):
                total += mm[off]
            scan_time = time.perf_counter() - start
            print(f"    Scan after WILLNEED:         {scan_time*1000:.2f} ms")
        else:
            print("    madvise not available; skipping prefetch demo.")

        mm.close()
        os.close(fd)

    os.unlink(tmp_path)

    print(f"""
    KEY INSIGHT (HFT):
    - Lazy mmap: first access to each page triggers a page fault (~1-5 us each)
    - With 1GB of shared memory, that's 262,144 faults at 4KB pages
    - MAP_POPULATE or madvise(WILLNEED) pre-faults all pages at startup
    - During trading: zero page fault latency, fully deterministic access
    """)


# ─────────────────────────────────────────────────────────────
# KEY TAKEAWAYS
# ─────────────────────────────────────────────────────────────
KEY_TAKEAWAYS = """
KEY TAKEAWAYS - mmap
=====================

1. mmap maps files or anonymous memory into virtual address space,
   enabling zero-copy access through the page cache.

2. MAP_SHARED propagates writes to the file and other processes;
   MAP_PRIVATE uses copy-on-write for isolation.

3. Anonymous mmap (MAP_ANONYMOUS) provides zero-initialized memory
   not backed by any file - used for heap and shared-memory IPC.

4. madvise() tells the kernel your access pattern so it can optimize
   readahead (SEQUENTIAL), disable it (RANDOM), or pre-fault (WILLNEED).

5. MAP_POPULATE pre-faults all pages at mmap time, eliminating page
   fault latency during critical execution paths.

6. For HFT: mmap + shared memory is the fastest IPC mechanism.
   Combined with MAP_POPULATE, huge pages, and lock-free structures,
   it enables sub-microsecond producer-consumer communication.

7. msync() flushes dirty pages to disk; without it, data may be lost
   if the process crashes before the kernel writes back.
"""

if __name__ == "__main__":
    print(__doc__)
    demo_file_mmap_read_write()
    demo_shared_memory_ipc()
    demo_mmap_vs_read_performance()
    demo_madvise_hints()
    demo_map_populate()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - mmap(2) -- anonymous vs file-backed maps, MAP_SHARED/PRIVATE,
#   MAP_POPULATE, and page-cache-backed access.
#   https://man7.org/linux/man-pages/man2/mmap.2.html
# - madvise(2) -- MADV_SEQUENTIAL/WILLNEED/DONTNEED access hints that steer
#   readahead and reclaim for a mapping.
#   https://man7.org/linux/man-pages/man2/madvise.2.html
# =============================================================================
