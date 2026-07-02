"""
Exercise -- Day 55: Zero-Copy Networking
==========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_55.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: How many data copies occur in the traditional read()+send() path
    (disk -> NIC)?
    A) 2 copies (disk to page cache, page cache to NIC)
    B) 3 copies (disk to page cache, page cache to user buffer, user to NIC)
    C) 4 copies (disk to page cache, page cache to user buffer,
       user buffer to socket buffer, socket buffer to NIC)
    D) 1 copy (disk directly to NIC via DMA)

Q2: How does sendfile() reduce the number of copies compared to
    read()+send()?
    A) It uses a faster memcpy implementation in the kernel
    B) Data stays in kernel space -- it goes from page cache directly to
       socket buffer, never crossing to userspace
    C) It compresses data before copying to reduce transfer size
    D) It uses multiple CPU cores to parallelize the copy operations

Q3: Why is memoryview slicing O(1) while bytes slicing is O(n)?
    A) memoryview uses faster memory allocation algorithms
    B) memoryview creates a new view referencing the same underlying buffer
       without copying, while bytes slicing allocates and copies into a
       new bytes object
    C) memoryview compresses the slice data for faster access
    D) bytes objects are immutable so they require extra validation

Q4: When is zero-copy networking NOT worth the complexity in HFT?
    A) When sending large market data snapshots (>1MB)
    B) When streaming video feeds from exchange cameras
    C) When sending small order messages (<1KB) where copy overhead
       is negligible compared to other latencies
    D) When using 10Gbps network interfaces

Q5: Why does memcpy hurt performance beyond just the time spent copying?
    A) It triggers kernel mode switches for each byte copied
    B) It causes cache pollution (evicting hot data), consumes memory
       bandwidth, and increases TLB pressure from touching new pages
    C) It requires locks that block other threads
    D) It forces the garbage collector to run more frequently

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  The traditional path involves 4 copies:
        1) DMA copy from disk to kernel page cache
        2) CPU copy from page cache to user buffer (read syscall)
        3) CPU copy from user buffer to kernel socket buffer (send syscall)
        4) DMA copy from socket buffer to NIC
        Two of these are CPU copies that waste cycles and bandwidth.

Q2 = B  sendfile() eliminates the round-trip through userspace. Data goes
        from page cache to socket buffer inside the kernel (2 copies total
        instead of 4). With DMA scatter-gather support on the NIC, it can
        go to just 1 CPU copy or even true zero-copy where DMA reads
        directly from the page cache.

Q3 = B  memoryview wraps an existing buffer and slicing creates a new
        memoryview that references a sub-region of the same memory -- no
        bytes are copied. bytes slicing allocates a brand new bytes object
        and copies the slice contents into it, making it O(n) in slice size.

Q4 = C  For small HFT order messages (typically 50-200 bytes), the overhead
        of memcpy is in the single-digit nanosecond range -- negligible
        compared to network latency (~1-5us) and serialization costs.
        Zero-copy adds code complexity and is only worthwhile for large
        bulk transfers like market data replay or drop copy feeds.

Q5 = B  Beyond the raw copy time, memcpy pollutes CPU caches by loading
        source and destination data into L1/L2/L3, evicting hot working-set
        data. It saturates memory bandwidth (important on NUMA systems),
        and touching new pages causes TLB misses and page-table walks.
        In HFT, cache pollution from a large memcpy can spike latency on
        the next order by hundreds of nanoseconds.
"""

import os
import sys
import time
import mmap
import struct
import socket
import tempfile
import threading
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Traditional File-to-Socket Transfer Benchmark
# =============================================================================
def exercise_1():
    """TODO: Simulate the traditional 4-copy file-to-socket transfer path.

    Requirements:
    - Create a temporary file with known data (e.g., 4MB of random-ish bytes).
    - Simulate the read()+send() loop:
        Step 1: "DMA" from disk to page cache (os.read from file)
        Step 2: Copy from page cache to user buffer (this happens in the
                read syscall -- already done by os.read)
        Step 3: Copy user buffer to socket buffer (simulate with bytearray copy)
        Step 4: "DMA" from socket buffer to NIC (simulate with a pass)
    - Track the number of copies and total bytes moved.
    - Measure wall-clock time for the entire transfer.
    - Use a chunk size of 4096 bytes (typical page size).
    - Print statistics: total bytes, copy count, time elapsed.
    """
    pass


# =============================================================================
# EXERCISE 2: sendfile()-Based Transfer Benchmark
# =============================================================================
def exercise_2():
    """TODO: Use os.sendfile() to transfer a file and compare with exercise 1.

    Requirements:
    - Create a temporary file with the same data size as exercise 1 (4MB).
    - Set up a real socketpair (or connected TCP sockets via loopback).
    - Transfer the file using os.sendfile() which keeps data in kernel space.
    - Measure wall-clock time.
    - Compare with the traditional approach from exercise 1:
        - Print both times
        - Print the number of user/kernel boundary crossings avoided
        - Note: sendfile does 2 copies (page cache -> socket buf -> NIC)
          vs 4 in the traditional path.
    - Clean up the temp file and sockets.
    """
    pass


# =============================================================================
# EXERCISE 3: mmap vs read() for File Processing
# =============================================================================
def exercise_3():
    """TODO: Compare mmap-based file access vs regular read() for processing.

    Requirements:
    - Create a temporary file with 4MB of structured data (e.g., packed
      integers using struct.pack).
    - Method 1 (read): read entire file into a bytes object, then iterate
      through it using struct.unpack_from at each offset to sum all integers.
    - Method 2 (mmap): memory-map the file and use struct.unpack_from on
      the mmap object directly to sum all integers.
    - Measure and compare times for both methods.
    - Explain the tradeoff: read() copies all data to userspace up front;
      mmap() sets up page table entries and faults pages in on demand
      (lazy, no user buffer copy).
    - Verify both methods produce the same sum.
    """
    pass


# =============================================================================
# EXERCISE 4: memoryview Zero-Copy Slicing Benchmark
# =============================================================================
def exercise_4():
    """TODO: Benchmark memoryview slicing vs bytes slicing to demonstrate
    O(1) vs O(n) behavior.

    Requirements:
    - Create a large bytes buffer (e.g., 16MB).
    - Benchmark bytes slicing: take 10,000 slices of various sizes from the
      buffer (small=64B, medium=4KB, large=64KB). Time each batch.
    - Benchmark memoryview slicing: same 10,000 slices at same offsets/sizes.
    - For each slice size category, compare times and compute speedup.
    - Demonstrate that memoryview time is constant regardless of slice size,
      while bytes time grows linearly with slice size.
    - Show memory usage difference: bytes slices allocate new memory,
      memoryview slices do not.
    """
    pass


# =============================================================================
# EXERCISE 5: Simulate 4-Copy vs 2-Copy Path Comparison
# =============================================================================
def exercise_5():
    """TODO: Build a detailed simulation comparing the 4-copy (traditional)
    and 2-copy (sendfile) data paths with instrumented copy tracking.

    Requirements:
    - Create a DataPath simulator class with:
        - A simulated "disk" (bytearray)
        - A simulated "page cache" (bytearray)
        - A simulated "user buffer" (bytearray)
        - A simulated "socket buffer" (bytearray)
        - A simulated "NIC buffer" (bytearray)
    - Method traditional_transfer(size):
        Copy 1: disk -> page cache (DMA)
        Copy 2: page cache -> user buffer (CPU, crosses kernel/user boundary)
        Copy 3: user buffer -> socket buffer (CPU, crosses user/kernel boundary)
        Copy 4: socket buffer -> NIC (DMA)
    - Method sendfile_transfer(size):
        Copy 1: disk -> page cache (DMA)
        Copy 2: page cache -> socket buffer (CPU, stays in kernel)
        Copy 3: socket buffer -> NIC (DMA)
        (Note: with scatter-gather DMA, copy 2 can be eliminated)
    - Track for each transfer:
        - Number of CPU copies vs DMA copies
        - Number of kernel/user boundary crossings (context switches)
        - Total bytes moved by CPU (not counting DMA)
    - Run both paths for multiple sizes (1KB, 64KB, 1MB, 16MB) and compare.
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """Traditional 4-copy file-to-socket transfer simulation."""
    file_size = 4 * 1024 * 1024  # 4MB
    chunk_size = 4096
    data = bytes(range(256)) * (file_size // 256)

    tmp_fd, tmp_path = tempfile.mkstemp()
    try:
        os.write(tmp_fd, data)
        os.close(tmp_fd)

        total_bytes_moved = 0
        copy_count = 0

        start = time.perf_counter()

        fd = os.open(tmp_path, os.O_RDONLY)
        try:
            while True:
                # Copy 1+2: DMA disk->page cache, then page cache->user buffer
                # (os.read does both -- the DMA is implicit)
                user_buffer = os.read(fd, chunk_size)
                if not user_buffer:
                    break

                chunk_len = len(user_buffer)
                copy_count += 2  # DMA copy + CPU copy to userspace
                total_bytes_moved += chunk_len * 2

                # Copy 3: user buffer -> socket buffer (CPU copy)
                socket_buffer = bytearray(chunk_len)
                socket_buffer[:] = user_buffer
                copy_count += 1
                total_bytes_moved += chunk_len

                # Copy 4: socket buffer -> NIC (DMA, simulated)
                _ = bytes(socket_buffer)  # simulate DMA read
                copy_count += 1
                total_bytes_moved += chunk_len

        finally:
            os.close(fd)

        elapsed = time.perf_counter() - start

        print(f"  File size:           {file_size:,} bytes")
        print(f"  Chunk size:          {chunk_size} bytes")
        print(f"  Total copies:        {copy_count} "
              f"({copy_count // (file_size // chunk_size)} per chunk)")
        print(f"  Total bytes moved:   {total_bytes_moved:,} "
              f"({total_bytes_moved / file_size:.0f}x file size)")
        print(f"  Time elapsed:        {elapsed * 1000:.2f} ms")
        print(f"  Context switches:    2 per chunk "
              f"(user->kernel for read, kernel->user return, "
              f"user->kernel for send)")

    finally:
        os.unlink(tmp_path)


def solution_2():
    """sendfile()-based transfer vs traditional."""
    file_size = 4 * 1024 * 1024  # 4MB
    data = bytes(range(256)) * (file_size // 256)

    tmp_fd, tmp_path = tempfile.mkstemp()
    os.write(tmp_fd, data)
    os.close(tmp_fd)

    try:
        # --- Traditional approach timing ---
        start_trad = time.perf_counter()
        chunk_size = 4096
        trad_copies = 0

        fd = os.open(tmp_path, os.O_RDONLY)
        sock_a, sock_b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        sock_b.setblocking(False)

        # Drain thread to prevent socket buffer from filling
        received = []
        done_event = threading.Event()

        def drain():
            while not done_event.is_set():
                try:
                    chunk = sock_b.recv(65536)
                    if chunk:
                        received.append(len(chunk))
                except BlockingIOError:
                    time.sleep(0.0001)
                except OSError:
                    break

        t = threading.Thread(target=drain, daemon=True)
        t.start()

        while True:
            buf = os.read(fd, chunk_size)
            if not buf:
                break
            sock_a.sendall(buf)
            trad_copies += 4  # 4 copies per chunk

        os.close(fd)
        sock_a.close()
        done_event.set()
        t.join(timeout=1)
        sock_b.close()
        elapsed_trad = time.perf_counter() - start_trad

        # --- sendfile approach timing ---
        start_sf = time.perf_counter()

        fd = os.open(tmp_path, os.O_RDONLY)
        sock_a2, sock_b2 = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        sock_b2.setblocking(False)

        received2 = []
        done_event2 = threading.Event()

        def drain2():
            while not done_event2.is_set():
                try:
                    chunk = sock_b2.recv(65536)
                    if chunk:
                        received2.append(len(chunk))
                except BlockingIOError:
                    time.sleep(0.0001)
                except OSError:
                    break

        t2 = threading.Thread(target=drain2, daemon=True)
        t2.start()

        total_sent = 0
        while total_sent < file_size:
            sent = os.sendfile(sock_a2.fileno(), fd, total_sent,
                               file_size - total_sent)
            if sent == 0:
                break
            total_sent += sent

        os.close(fd)
        sock_a2.close()
        done_event2.set()
        t2.join(timeout=1)
        sock_b2.close()
        elapsed_sf = time.perf_counter() - start_sf

        sf_copies = 2  # page cache -> socket buf (CPU), socket buf -> NIC (DMA)

        print(f"  File size:             {file_size:,} bytes")
        print(f"  Traditional time:      {elapsed_trad * 1000:.2f} ms "
              f"(4 copies, 2 context switches per chunk)")
        print(f"  sendfile() time:       {elapsed_sf * 1000:.2f} ms "
              f"({sf_copies} copies total, data stays in kernel)")
        if elapsed_sf > 0:
            speedup = elapsed_trad / elapsed_sf
            print(f"  Speedup:               {speedup:.2f}x")
        print(f"  Boundary crossings:    Traditional=2/chunk, sendfile=1 total")
        print(f"  Total received (trad): {sum(received):,} bytes")
        print(f"  Total received (sf):   {sum(received2):,} bytes")

    finally:
        os.unlink(tmp_path)


def solution_3():
    """mmap vs read() for file processing."""
    num_ints = 1024 * 1024  # 1M integers = 4MB
    int_size = 4

    tmp_fd, tmp_path = tempfile.mkstemp()
    try:
        # Write packed integers
        buf = bytearray(num_ints * int_size)
        for i in range(num_ints):
            struct.pack_into('<I', buf, i * int_size, i % (2**32))
        os.write(tmp_fd, bytes(buf))
        os.close(tmp_fd)

        # --- Method 1: read() entire file then process ---
        start_read = time.perf_counter()
        with open(tmp_path, 'rb') as f:
            file_data = f.read()
        sum_read = 0
        for i in range(num_ints):
            val, = struct.unpack_from('<I', file_data, i * int_size)
            sum_read += val
        elapsed_read = time.perf_counter() - start_read

        # --- Method 2: mmap and process ---
        start_mmap = time.perf_counter()
        with open(tmp_path, 'rb') as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                sum_mmap = 0
                for i in range(num_ints):
                    val, = struct.unpack_from('<I', mm, i * int_size)
                    sum_mmap += val
        elapsed_mmap = time.perf_counter() - start_mmap

        assert sum_read == sum_mmap, "Sums differ -- bug in implementation"

        print(f"  Integers processed:  {num_ints:,} ({num_ints * int_size / 1024 / 1024:.0f} MB)")
        print(f"  read() + process:    {elapsed_read * 1000:.2f} ms")
        print(f"  mmap + process:      {elapsed_mmap * 1000:.2f} ms")
        print(f"  Both sums match:     {sum_read == sum_mmap}")
        print(f"  Tradeoff: read() copies ALL data to userspace upfront.")
        print(f"            mmap() sets up page tables; pages fault in on demand.")
        print(f"            For sequential access, read() may prefetch better.")
        print(f"            For random/sparse access, mmap() avoids reading unused pages.")

    finally:
        os.unlink(tmp_path)


def solution_4():
    """memoryview zero-copy slicing benchmark."""
    buf_size = 16 * 1024 * 1024  # 16MB
    num_slices = 10000
    data = bytes(range(256)) * (buf_size // 256)
    mv = memoryview(data)

    slice_sizes = [
        ("small (64B)", 64),
        ("medium (4KB)", 4096),
        ("large (64KB)", 65536),
    ]

    print(f"  Buffer size: {buf_size / 1024 / 1024:.0f} MB, "
          f"Slices per test: {num_slices}")
    print()

    for label, size in slice_sizes:
        max_offset = buf_size - size

        # Pre-compute random-ish offsets (deterministic for fairness)
        offsets = [(i * 1259) % max_offset for i in range(num_slices)]

        # -- bytes slicing --
        start = time.perf_counter()
        bytes_slices = []
        for off in offsets:
            s = data[off:off + size]
            bytes_slices.append(s)
        elapsed_bytes = time.perf_counter() - start

        # -- memoryview slicing --
        start = time.perf_counter()
        mv_slices = []
        for off in offsets:
            s = mv[off:off + size]
            mv_slices.append(s)
        elapsed_mv = time.perf_counter() - start

        # Verify correctness: first and last slice should match
        assert bytes(mv_slices[0]) == bytes_slices[0]
        assert bytes(mv_slices[-1]) == bytes_slices[-1]

        speedup = elapsed_bytes / elapsed_mv if elapsed_mv > 0 else float('inf')
        print(f"  {label}:")
        print(f"    bytes slicing:       {elapsed_bytes * 1000:.2f} ms")
        print(f"    memoryview slicing:  {elapsed_mv * 1000:.2f} ms")
        print(f"    Speedup:             {speedup:.1f}x")
        print(f"    bytes allocates {num_slices} new objects of {size} bytes each "
              f"= {num_slices * size / 1024 / 1024:.1f} MB")
        print(f"    memoryview allocates {num_slices} view objects "
              f"(~72 bytes each) = {num_slices * 72 / 1024:.1f} KB")
        print()

    # Release memoryview slices
    del mv_slices
    del mv


def solution_5():
    """Simulate and compare 4-copy vs 2-copy data paths with instrumentation."""

    class DataPathSimulator:
        """Simulates data movement through the network stack."""

        def __init__(self, size):
            self.size = size
            self.disk = bytearray(range(256)) * (size // 256 + 1)
            self.disk = bytearray(self.disk[:size])
            self.page_cache = bytearray(size)
            self.user_buffer = bytearray(size)
            self.socket_buffer = bytearray(size)
            self.nic_buffer = bytearray(size)

            self.cpu_copies = 0
            self.dma_copies = 0
            self.boundary_crossings = 0  # kernel/user boundary
            self.cpu_bytes_moved = 0

        def reset_counters(self):
            self.cpu_copies = 0
            self.dma_copies = 0
            self.boundary_crossings = 0
            self.cpu_bytes_moved = 0

        def traditional_transfer(self):
            """4-copy path: read() + send()."""
            self.reset_counters()

            # Copy 1: DMA from disk to page cache
            self.page_cache[:self.size] = self.disk[:self.size]
            self.dma_copies += 1

            # Copy 2: CPU copy from page cache to user buffer (read syscall)
            self.user_buffer[:self.size] = self.page_cache[:self.size]
            self.cpu_copies += 1
            self.cpu_bytes_moved += self.size
            self.boundary_crossings += 1  # kernel -> user

            # Copy 3: CPU copy from user buffer to socket buffer (send syscall)
            self.socket_buffer[:self.size] = self.user_buffer[:self.size]
            self.cpu_copies += 1
            self.cpu_bytes_moved += self.size
            self.boundary_crossings += 1  # user -> kernel

            # Copy 4: DMA from socket buffer to NIC
            self.nic_buffer[:self.size] = self.socket_buffer[:self.size]
            self.dma_copies += 1

            return {
                "method": "traditional (read+send)",
                "cpu_copies": self.cpu_copies,
                "dma_copies": self.dma_copies,
                "total_copies": self.cpu_copies + self.dma_copies,
                "boundary_crossings": self.boundary_crossings,
                "cpu_bytes_moved": self.cpu_bytes_moved,
            }

        def sendfile_transfer(self):
            """2-copy path (with scatter-gather, could be 0 CPU copies)."""
            self.reset_counters()

            # Copy 1: DMA from disk to page cache
            self.page_cache[:self.size] = self.disk[:self.size]
            self.dma_copies += 1

            # Copy 2: CPU copy from page cache to socket buffer
            # (stays in kernel, no user/kernel boundary crossing)
            self.socket_buffer[:self.size] = self.page_cache[:self.size]
            self.cpu_copies += 1
            self.cpu_bytes_moved += self.size
            # NOTE: no boundary crossing -- both are kernel buffers

            # Copy 3: DMA from socket buffer to NIC
            self.nic_buffer[:self.size] = self.socket_buffer[:self.size]
            self.dma_copies += 1

            return {
                "method": "sendfile",
                "cpu_copies": self.cpu_copies,
                "dma_copies": self.dma_copies,
                "total_copies": self.cpu_copies + self.dma_copies,
                "boundary_crossings": self.boundary_crossings,
                "cpu_bytes_moved": self.cpu_bytes_moved,
            }

        def scatter_gather_transfer(self):
            """True zero-copy with DMA scatter-gather (best case)."""
            self.reset_counters()

            # Copy 1: DMA from disk to page cache
            self.page_cache[:self.size] = self.disk[:self.size]
            self.dma_copies += 1

            # No CPU copy -- NIC DMA engine reads directly from page cache
            # using scatter-gather descriptors (only the fd, offset, length
            # are copied to socket buffer, not the actual data)

            # Copy 2: DMA scatter-gather from page cache to NIC
            self.nic_buffer[:self.size] = self.page_cache[:self.size]
            self.dma_copies += 1

            return {
                "method": "sendfile + scatter-gather DMA",
                "cpu_copies": self.cpu_copies,
                "dma_copies": self.dma_copies,
                "total_copies": self.cpu_copies + self.dma_copies,
                "boundary_crossings": self.boundary_crossings,
                "cpu_bytes_moved": self.cpu_bytes_moved,
            }

    sizes = [
        ("1 KB", 1024),
        ("64 KB", 65536),
        ("1 MB", 1048576),
        ("16 MB", 16 * 1024 * 1024),
    ]

    header = (f"  {'Size':>8s} | {'Method':<30s} | {'CPU':>4s} | {'DMA':>4s} | "
              f"{'Total':>5s} | {'Crossings':>9s} | {'CPU Bytes':>12s} | {'Time ms':>8s}")
    print(header)
    print("  " + "-" * (len(header) - 2))

    for label, size in sizes:
        sim = DataPathSimulator(size)
        methods = [
            sim.traditional_transfer,
            sim.sendfile_transfer,
            sim.scatter_gather_transfer,
        ]
        for method in methods:
            start = time.perf_counter()
            for _ in range(10):
                result = method()
            elapsed = (time.perf_counter() - start) / 10

            print(f"  {label:>8s} | {result['method']:<30s} | "
                  f"{result['cpu_copies']:>4d} | {result['dma_copies']:>4d} | "
                  f"{result['total_copies']:>5d} | "
                  f"{result['boundary_crossings']:>9d} | "
                  f"{result['cpu_bytes_moved']:>10,d} B | "
                  f"{elapsed * 1000:>7.3f}")

    print()
    print("  Key insight: Traditional path moves data through CPU twice")
    print("  (2x CPU bytes vs file size). sendfile cuts that in half.")
    print("  Scatter-gather DMA eliminates CPU copies entirely.")
    print("  For HFT: small orders (<1KB) -- overhead is negligible.")
    print("  For bulk market data replay -- zero-copy saves real bandwidth.")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 55: ZERO-COPY NETWORKING")
    print("=" * 60)

    print("\n--- Solution 1: Traditional 4-Copy Transfer ---")
    solution_1()

    print("\n--- Solution 2: sendfile() vs Traditional ---")
    solution_2()

    print("\n--- Solution 3: mmap vs read() ---")
    solution_3()

    print("\n--- Solution 4: memoryview Zero-Copy Slicing ---")
    solution_4()

    print("\n--- Solution 5: 4-Copy vs 2-Copy Path Simulation ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
