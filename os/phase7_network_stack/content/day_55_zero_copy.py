"""
Day 55: Zero-Copy Networking
=============================

In traditional network I/O, data travels through an absurd number of copies
before it reaches the wire. Each copy consumes CPU cycles, pollutes cache
lines, and burns memory bandwidth. For HFT systems pushing millions of
messages per second, eliminating even ONE of these copies can shave
microseconds off the critical path.

TRADITIONAL FILE-TO-SOCKET PATH (4 copies, 4 context switches)
===============================================================

    Application calls read():
    ┌──────────┐    DMA copy     ┌──────────────┐   CPU copy    ┌──────────────┐
    │   Disk   │ ──────────────> │  Page Cache   │ ───────────> │  User Buffer │
    │  (HDD/   │                 │  (kernel)     │              │  (userspace) │
    │   SSD)   │                 └──────────────┘              └──────────────┘
    └──────────┘                      copy 1                        copy 2
                                                                     │
    Application calls write()/send():                                │
                                                                     v
    ┌──────────┐    DMA copy     ┌──────────────┐   CPU copy    ┌──────────────┐
    │   NIC    │ <────────────── │ Socket Buffer │ <─────────── │  User Buffer │
    │ (Network │                 │  (kernel)     │              │  (userspace) │
    │  Card)   │                 └──────────────┘              └──────────────┘
    └──────────┘                      copy 4                        copy 3

    Context switches: user->kernel (read), kernel->user (read returns),
                      user->kernel (write), kernel->user (write returns)

SENDFILE PATH (2 copies, 2 context switches)
=============================================

    Application calls sendfile():
    ┌──────────┐    DMA copy     ┌──────────────┐   DMA gather  ┌──────────┐
    │   Disk   │ ──────────────> │  Page Cache   │ ───────────> │   NIC    │
    │  (HDD/   │                 │  (kernel)     │              │ (Network │
    │   SSD)   │                 └──────────────┘              │  Card)   │
    └──────────┘                      copy 1                    └──────────┘
                                                                   copy 2

    Data NEVER enters userspace. Only 2 context switches total.
    With DMA scatter-gather, copy 2 can be eliminated too (true zero-copy).

SPLICE / VMSPLICE (Linux-specific)
===================================

    splice():   Move data between two file descriptors via kernel pipe buffer
                No userspace copy. Works between any fd and a pipe.

    vmsplice(): Map userspace memory into a kernel pipe buffer (zero-copy
                from userspace into kernel pipe).

    tee():      Copy data between two pipe fds without consuming it.

    Pipeline:   socket_in ──splice──> pipe ──splice──> socket_out
                              (all in kernel, zero copies)

MSG_ZEROCOPY (Linux 4.14+)
============================

    send(fd, buf, len, MSG_ZEROCOPY)

    Instead of copying user buffer into socket buffer, the kernel pins
    the user pages and DMAs directly from them. The application gets a
    completion notification via the error queue when the buffer is safe
    to reuse.

    Useful for: large sends (>10KB), high-throughput applications.
    Overhead: notification processing. Not worth it for small messages.

DMA (Direct Memory Access)
============================

    DMA engines transfer data between devices and memory WITHOUT CPU
    involvement. The CPU sets up the transfer (source, destination, length)
    and the DMA controller does the actual copying.

    Scatter-Gather DMA: The NIC can read from multiple non-contiguous
    memory regions and assemble them into a single packet (or vice versa).
    This eliminates the final copy in sendfile -- the NIC reads directly
    from page cache pages.

MMAP + WRITE vs SENDFILE
==========================

    mmap() approach:
        addr = mmap(file)       # Map file into address space (no copy yet)
        write(socket, addr, n)  # Copy from mapped region to socket buffer
        Result: 3 copies (DMA to page cache, CPU to socket buf, DMA to NIC)

    sendfile() approach:
        sendfile(socket, file)  # Kernel handles everything
        Result: 2 copies (DMA to page cache, DMA to NIC)
        Winner for pure file-to-socket transfers.

    mmap advantage: random access to file data, can process before sending.
    sendfile advantage: fewer copies, simpler code, better for streaming.

INTERVIEW QUESTIONS & ANSWERS
==============================

Q1: How does sendfile() achieve zero-copy? What are the limitations?
A1: sendfile() keeps data in kernel space, moving it directly from the page
    cache to the socket buffer (or with scatter-gather DMA, directly to the
    NIC). Limitations: only works for file-to-socket transfers, cannot
    modify data in transit, file must be mmappable (not a pipe), and the
    socket must be a TCP/UDP socket (not a Unix domain socket on older
    kernels).

Q2: In an HFT system, where would you use zero-copy vs. where wouldn't you?
A2: USE zero-copy for: market data distribution (multicast fan-out), log
    shipping, historical data replay, large reference data loading.
    DON'T USE for: order entry (messages are tiny, <100 bytes -- the
    zero-copy setup overhead exceeds the copy cost), any path where you
    need to modify/encrypt the data before sending.

Q3: What role does DMA scatter-gather play in zero-copy networking?
A3: Scatter-gather allows the NIC to read packet headers from one memory
    location and the payload from another (e.g., directly from the page
    cache). This eliminates the CPU copy from page cache to socket buffer
    that would otherwise be needed even with sendfile().

Q4: Compare DPDK's approach to zero-copy with sendfile's approach.
A4: sendfile eliminates userspace copies but still goes through the kernel
    network stack. DPDK eliminates the kernel entirely -- the application
    has direct access to NIC memory via huge-page-backed DMA buffers.
    DPDK achieves true zero-copy for both TX and RX, while sendfile only
    optimizes TX (sending files). For HFT, DPDK is preferred for the
    hot path because it also eliminates syscall overhead and interrupt
    processing.

Q5: Why does memcpy hurt HFT performance beyond just the time it takes?
A5: (1) Cache pollution: memcpy loads source AND destination into L1/L2
    cache, evicting hot data the trading logic needs. (2) Memory bandwidth
    saturation: modern CPUs can be memory-bandwidth-bound, and unnecessary
    copies consume bandwidth needed for actual computation. (3) TLB pressure:
    touching many pages causes TLB misses. (4) Pipeline stalls: large copies
    stall the CPU pipeline waiting for memory.

KEY TAKEAWAYS FOR HFT
======================
- Every memory copy is a latency tax: ~0.3ns per byte at memory bandwidth
- sendfile() is the easy win for file-to-socket (log shipping, data replay)
- For the hot trading path, DPDK-style kernel bypass > sendfile
- Small messages (<1KB): copy overhead is negligible vs. syscall overhead
- Large transfers: zero-copy can save 10-50% of CPU time
- Cache pollution from copies is often worse than the copy time itself
"""

import os
import sys
import time
import mmap
import socket
import struct
import threading
import tempfile


# =============================================================================
# DEMO 1: Traditional File-to-Socket Transfer (read + send loop)
# =============================================================================

def demo_1_traditional_transfer():
    """Demonstrate the traditional read-into-userspace-then-send approach.

    Shows the 4-copy path: disk -> page cache -> user buffer -> socket buffer -> NIC.
    We measure the time and bytes transferred.
    """
    # Create a test file
    test_size = 10 * 1024 * 1024  # 10 MB
    chunk_size = 64 * 1024        # 64 KB chunks (typical)

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = tmp.name
        # Write test data
        data = b'X' * chunk_size
        for _ in range(test_size // chunk_size):
            tmp.write(data)

    try:
        # Set up a socket pair to simulate transfer
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(('127.0.0.1', 0))
        port = server_sock.getsockname()[1]
        server_sock.listen(1)

        received_bytes = [0]

        def receiver():
            conn, _ = server_sock.accept()
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                received_bytes[0] += len(chunk)
            conn.close()

        recv_thread = threading.Thread(target=receiver, daemon=True)
        recv_thread.start()

        client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_sock.connect(('127.0.0.1', port))

        # Traditional approach: read() into user buffer, then send()
        start = time.perf_counter()
        bytes_sent = 0

        with open(tmp_path, 'rb') as f:
            while True:
                # Copy 1 (conceptual): DMA from disk to page cache (OS does this)
                # Copy 2: page cache -> user buffer (this read() call)
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                # Copy 3: user buffer -> socket buffer (this send() call)
                # Copy 4 (conceptual): socket buffer -> NIC via DMA
                client_sock.sendall(chunk)
                bytes_sent += len(chunk)

        client_sock.close()
        recv_thread.join(timeout=5)
        elapsed = time.perf_counter() - start
        server_sock.close()

        throughput_mbps = (bytes_sent / (1024 * 1024)) / elapsed if elapsed > 0 else 0
        print(f"  Traditional transfer: {bytes_sent / (1024*1024):.1f} MB")
        print(f"  Time: {elapsed*1000:.2f} ms")
        print(f"  Throughput: {throughput_mbps:.1f} MB/s")
        print(f"  Copies in path: 4 (DMA->PageCache->UserBuf->SockBuf->DMA)")
        print(f"  Context switches: 4 (user->kern->user->kern->user)")
    finally:
        os.unlink(tmp_path)


# =============================================================================
# DEMO 2: sendfile-Based Transfer (Linux) with Fallback
# =============================================================================

def demo_2_sendfile_transfer():
    """Demonstrate sendfile() which keeps data in kernel space.

    On Linux, os.sendfile() moves data directly from file to socket
    without ever copying into userspace. On macOS, we demonstrate
    the concept with a fallback comparison.
    """
    test_size = 10 * 1024 * 1024  # 10 MB
    chunk_size = 64 * 1024

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = tmp.name
        data = b'Y' * chunk_size
        for _ in range(test_size // chunk_size):
            tmp.write(data)

    try:
        has_sendfile = hasattr(os, 'sendfile')

        # --- Traditional approach for comparison ---
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(('127.0.0.1', 0))
        port = server_sock.getsockname()[1]
        server_sock.listen(1)

        def drain_receiver():
            conn, _ = server_sock.accept()
            while True:
                d = conn.recv(65536)
                if not d:
                    break
            conn.close()

        t = threading.Thread(target=drain_receiver, daemon=True)
        t.start()
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.connect(('127.0.0.1', port))

        start = time.perf_counter()
        with open(tmp_path, 'rb') as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                client.sendall(chunk)
        client.close()
        t.join(timeout=5)
        trad_time = time.perf_counter() - start
        server_sock.close()

        # --- sendfile approach ---
        server_sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock2.bind(('127.0.0.1', 0))
        port2 = server_sock2.getsockname()[1]
        server_sock2.listen(1)

        t2 = threading.Thread(target=lambda: (
            lambda c: [c[0].recv(65536) or None for _ in iter(lambda: c[0].recv(65536), b'')] or c[0].close()
        )((server_sock2.accept()[0],)), daemon=True)

        def drain2():
            conn, _ = server_sock2.accept()
            while True:
                d = conn.recv(65536)
                if not d:
                    break
            conn.close()

        t2 = threading.Thread(target=drain2, daemon=True)
        t2.start()
        client2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client2.connect(('127.0.0.1', port2))

        start = time.perf_counter()

        if has_sendfile:
            with open(tmp_path, 'rb') as f:
                offset = 0
                while offset < test_size:
                    try:
                        if sys.platform == 'linux':
                            sent = os.sendfile(client2.fileno(), f.fileno(),
                                               offset, test_size - offset)
                        else:
                            # macOS sendfile has different signature
                            sent = os.sendfile(f.fileno(), client2.fileno(),
                                               offset, test_size - offset)
                        if sent == 0:
                            break
                        offset += sent
                    except OSError as e:
                        # Some platforms have quirks
                        print(f"  sendfile OSError: {e}, falling back")
                        # Fall back to regular send for remaining
                        f.seek(offset)
                        while True:
                            chunk = f.read(chunk_size)
                            if not chunk:
                                break
                            client2.sendall(chunk)
                        break
            sf_label = "sendfile (real)"
        else:
            # Fallback: simulate what sendfile does conceptually
            with open(tmp_path, 'rb') as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    client2.sendall(chunk)
            sf_label = "sendfile (simulated - not available on this platform)"

        client2.close()
        t2.join(timeout=5)
        sf_time = time.perf_counter() - start
        server_sock2.close()

        print(f"  Traditional (read+send): {trad_time*1000:.2f} ms")
        print(f"  {sf_label}: {sf_time*1000:.2f} ms")
        if trad_time > 0:
            speedup = trad_time / sf_time if sf_time > 0 else float('inf')
            print(f"  Speedup: {speedup:.2f}x")
        print()
        print("  How sendfile works internally:")
        print("    1. Kernel reads file into page cache (DMA, copy 1)")
        print("    2. With scatter-gather: NIC reads directly from page cache")
        print("       Without scatter-gather: kernel copies to socket buffer (copy 2)")
        print("    3. NIC DMAs from socket buffer to wire")
        print("    Result: 0 userspace copies, 0 extra context switches")
    finally:
        os.unlink(tmp_path)


# =============================================================================
# DEMO 3: mmap-Based File Reading vs Regular Read
# =============================================================================

def demo_3_mmap_vs_read():
    """Compare mmap-based file access with regular read().

    mmap avoids one copy for reading (no user-buffer copy needed for
    sequential access -- data is accessed directly from page cache
    via virtual memory mapping). But for send, it still requires a
    copy to the socket buffer.
    """
    test_size = 20 * 1024 * 1024  # 20 MB
    chunk_size = 64 * 1024

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = tmp.name
        data = b'Z' * chunk_size
        for _ in range(test_size // chunk_size):
            tmp.write(data)

    try:
        # --- Regular read ---
        start = time.perf_counter()
        checksum_regular = 0
        with open(tmp_path, 'rb') as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                # Simulate processing: sum first byte of each chunk
                checksum_regular += chunk[0]
        regular_time = time.perf_counter() - start

        # --- mmap read ---
        start = time.perf_counter()
        checksum_mmap = 0
        with open(tmp_path, 'rb') as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                offset = 0
                while offset < test_size:
                    end = min(offset + chunk_size, test_size)
                    # Access via mmap -- data comes from page cache directly
                    # No copy into a separate user buffer
                    checksum_mmap += mm[offset]
                    offset = end
        mmap_time = time.perf_counter() - start

        # --- mmap with sequential hint (madvise) ---
        start = time.perf_counter()
        checksum_mmap2 = 0
        with open(tmp_path, 'rb') as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                if hasattr(mm, 'madvise') and hasattr(mmap, 'MADV_SEQUENTIAL'):
                    mm.madvise(mmap.MADV_SEQUENTIAL)
                offset = 0
                while offset < test_size:
                    end = min(offset + chunk_size, test_size)
                    checksum_mmap2 += mm[offset]
                    offset = end
        mmap_adv_time = time.perf_counter() - start

        print(f"  File size: {test_size / (1024*1024):.0f} MB")
        print(f"  Regular read():        {regular_time*1000:.2f} ms")
        print(f"  mmap:                  {mmap_time*1000:.2f} ms")
        print(f"  mmap + MADV_SEQUENTIAL: {mmap_adv_time*1000:.2f} ms")
        print()
        print("  Why mmap can be faster:")
        print("    - read() copies data from page cache to user buffer")
        print("    - mmap maps page cache pages directly into address space")
        print("    - No copy needed for read access (page fault brings data in)")
        print("  Why mmap can be slower:")
        print("    - Page fault overhead for first access to each page")
        print("    - TLB pressure for large files")
        print("    - read() with readahead can be more efficient for sequential I/O")
    finally:
        os.unlink(tmp_path)


# =============================================================================
# DEMO 4: memoryview Zero-Copy vs bytes Copying
# =============================================================================

def demo_4_memoryview_vs_bytes():
    """Demonstrate memoryview as Python's zero-copy buffer access.

    memoryview allows slicing without copying the underlying data.
    This is Python's closest analog to zero-copy buffer management
    that DPDK and kernel networking use.
    """
    buf_size = 50 * 1024 * 1024  # 50 MB buffer
    num_slices = 10000
    slice_size = 1024  # 1 KB slices

    print(f"  Buffer size: {buf_size / (1024*1024):.0f} MB")
    print(f"  Operations: {num_slices} slices of {slice_size} bytes each")
    print()

    # Create a large buffer
    data = bytearray(buf_size)
    # Fill with some pattern
    for i in range(0, min(buf_size, 1024), 4):
        struct.pack_into('I', data, i, i)

    # --- bytes slicing (copies data) ---
    start = time.perf_counter()
    bytes_data = bytes(data)
    copy_results = []
    for i in range(num_slices):
        offset = (i * 4096) % (buf_size - slice_size)
        # This creates a NEW bytes object -- copies the data
        s = bytes_data[offset:offset + slice_size]
        copy_results.append(len(s))
    bytes_time = time.perf_counter() - start

    # --- memoryview slicing (zero-copy) ---
    start = time.perf_counter()
    mv = memoryview(data)
    view_results = []
    for i in range(num_slices):
        offset = (i * 4096) % (buf_size - slice_size)
        # This creates a VIEW -- no data copy, just pointer + length
        s = mv[offset:offset + slice_size]
        view_results.append(len(s))
    mv_time = time.perf_counter() - start

    speedup = bytes_time / mv_time if mv_time > 0 else float('inf')

    print(f"  bytes slicing (copies):     {bytes_time*1000:.2f} ms")
    print(f"  memoryview slicing (views):  {mv_time*1000:.2f} ms")
    print(f"  Speedup: {speedup:.1f}x")
    print()
    print("  Why this matters for networking:")
    print("    - Network buffers often need to be sliced (headers, payloads)")
    print("    - bytes slicing copies O(n) data per slice")
    print("    - memoryview slicing is O(1) -- just adjusts pointer")
    print("    - DPDK mbuf uses the same concept: rte_pktmbuf_adj/trim")
    print("      adjust data pointers without copying packet data")


# =============================================================================
# DEMO 5: 4-Copy vs 2-Copy Path Simulation
# =============================================================================

def demo_5_copy_path_simulation():
    """Simulate and measure the difference between 4-copy and 2-copy paths.

    We can't truly demonstrate kernel-level zero-copy in Python, but we
    can show the proportional cost of memory copies at different stages.
    """
    data_sizes = [
        (1024, "1 KB (typical order message)"),
        (64 * 1024, "64 KB (typical network chunk)"),
        (1024 * 1024, "1 MB (market data snapshot)"),
        (10 * 1024 * 1024, "10 MB (reference data file)"),
    ]

    print("  Comparing copy overhead at different data sizes:")
    print("  " + "-" * 70)
    print(f"  {'Size':<35} {'4 copies':>12} {'2 copies':>12} {'Saved':>10}")
    print("  " + "-" * 70)

    for size, label in data_sizes:
        source = bytearray(os.urandom(min(size, 4096)) * (size // 4096 + 1))
        source = source[:size]

        # Simulate 4-copy path
        start = time.perf_counter()
        for _ in range(10):
            copy1 = bytes(source)          # DMA to page cache (simulated)
            copy2 = bytearray(copy1)       # Page cache to user buffer
            copy3 = bytes(copy2)           # User buffer to socket buffer
            copy4 = bytearray(copy3)       # Socket buffer to NIC (simulated)
        four_copy_time = (time.perf_counter() - start) / 10

        # Simulate 2-copy path (sendfile: skip userspace entirely)
        start = time.perf_counter()
        for _ in range(10):
            copy1 = bytes(source)          # DMA to page cache
            copy2 = bytearray(copy1)       # Page cache to NIC via DMA
            # No userspace copies!
        two_copy_time = (time.perf_counter() - start) / 10

        saved_pct = ((four_copy_time - two_copy_time) / four_copy_time * 100
                     if four_copy_time > 0 else 0)

        print(f"  {label:<35} {four_copy_time*1e6:>9.1f} us "
              f"{two_copy_time*1e6:>9.1f} us {saved_pct:>8.1f}%")

    print("  " + "-" * 70)
    print()
    print("  Key insight: Copy overhead scales linearly with data size.")
    print("  For small messages (1KB), the savings are negligible (~1us).")
    print("  For large transfers (10MB), savings are substantial (~ms).")
    print("  HFT lesson: Zero-copy matters most for market data distribution")
    print("  and log shipping, NOT for tiny order messages.")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 55: Zero-Copy Networking")
    print("=" * 70)

    print("\n[Demo 1: Traditional File-to-Socket Transfer]")
    demo_1_traditional_transfer()

    print("\n[Demo 2: sendfile-Based Transfer]")
    demo_2_sendfile_transfer()

    print("\n[Demo 3: mmap vs Regular Read]")
    demo_3_mmap_vs_read()

    print("\n[Demo 4: memoryview Zero-Copy vs bytes Copying]")
    demo_4_memoryview_vs_bytes()

    print("\n[Demo 5: 4-Copy vs 2-Copy Path Simulation]")
    demo_5_copy_path_simulation()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - Traditional I/O: 4 copies, 4 context switches per transfer")
    print("  - sendfile: 2 copies, 2 context switches (data stays in kernel)")
    print("  - mmap: Eliminates read() copy but still needs send() copy")
    print("  - memoryview: Python zero-copy slicing (O(1) vs O(n))")
    print("  - For HFT: zero-copy matters for large data, not tiny orders")
    print("  - Cache pollution from copies often hurts more than copy time")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - sendfile(2) — zero-copy file-to-socket transfer via DMA gather.
#   https://man7.org/linux/man-pages/man2/sendfile.2.html
# - Kernel docs, "MSG_ZEROCOPY" — the zero-copy send path, completion
#   notifications, and when the copy avoidance actually pays off.
#   https://docs.kernel.org/networking/msg_zerocopy.html
# - Jonathan Corbet, "Zero-Copy Networking" (LWN, 2017) — the design of
#   MSG_ZEROCOPY, page pinning, and the async completion queue.
#   https://lwn.net/Articles/726917/
# =============================================================================
