#!/usr/bin/env python3
"""
===============================================================================
 DAY 50 - IPC MECHANISMS: Inter-Process Communication for High-Performance Systems
===============================================================================

THEORY
------
IPC (Inter-Process Communication) is how separate processes exchange data and
coordinate. In HFT, the choice of IPC mechanism directly determines latency,
and picking the wrong one can cost microseconds per message -- an eternity
when nanoseconds matter.

IPC MECHANISM OVERVIEW
----------------------

 +---------------------------------------------------------------------------+
 |                     IPC Mechanism Comparison                              |
 +---------------------------------------------------------------------------+
 | Mechanism        | Direction  | Latency    | Kernel Copy? | Persistence  |
 |------------------|------------|------------|--------------|--------------|
 | Pipe             | Unidir     | ~2-5 us    | Yes (2x)     | No (anon)    |
 | FIFO (named pipe)| Unidir     | ~2-5 us    | Yes (2x)     | Filesystem   |
 | Unix Domain Sock | Bidir      | ~1-5 us    | Yes (1x)     | Filesystem   |
 | Shared Memory    | Bidir      | ~100 ns    | No           | Until unlink |
 | TCP Loopback     | Bidir      | ~10-50 us  | Yes (2x+)    | No           |
 | eventfd (Linux)  | Signal     | ~1-2 us    | Minimal      | No           |
 | memfd (Linux)    | Via mmap   | ~100 ns    | No           | No (anon)    |
 +---------------------------------------------------------------------------+

DATA FLOW THROUGH EACH IPC MECHANISM
-------------------------------------

  PIPE (unidirectional, anonymous):
  +----------+                          +----------+
  | Process A| --write()--> [kernel buf] --read()--> | Process B|
  +----------+    fd[1]      (64KB)       fd[0]     +----------+
                  write end               read end
  * Created by pipe(). Parent forks, each closes one end.
  * 64KB default buffer on Linux (macOS varies, typically 16KB).
  * Two kernel copies: user->kernel on write, kernel->user on read.

  FIFO (named pipe):
  +----------+                                        +----------+
  | Process A| --write()--> /tmp/myfifo --read()-->   | Process B|
  +----------+              [kernel buf]              +----------+
  * Created by mkfifo(). Any process can open by name.
  * Persists in filesystem until deleted (unlink).
  * Still unidirectional per FIFO; use two for bidirectional.

  UNIX DOMAIN SOCKET (bidirectional):
  +----------+      +------------------+      +----------+
  | Process A| <--> | Kernel socket buf| <--> | Process B|
  +----------+      +------------------+      +----------+
  * SOCK_STREAM (reliable, ordered) or SOCK_DGRAM (message boundaries).
  * Faster than TCP loopback: no checksums, no congestion control, no routing.
  * Can pass file descriptors between processes (SCM_RIGHTS).

  SHARED MEMORY (fastest):
  +----------+                              +----------+
  | Process A| ---> [Shared Memory Region] <--- | Process B|
  +----------+      Physical RAM pages      +----------+
       |            (mapped into both        |
       +-- mmap() --  address spaces) -- mmap() --+
  * shm_open()/mmap() or sysv shmget()/shmat().
  * After setup, NO kernel involvement. Direct memory read/write.
  * YOU must synchronize: semaphores, futexes, atomics, spin-locks.

  eventfd (Linux-specific):
  +----------+                              +----------+
  | Process A| --write(counter)--> [8-byte] --read()--> | Process B|
  +----------+     eventfd          counter +----------+
  * Lightweight signaling. 8-byte counter, atomically incremented on write.
  * Works with epoll/select -- ideal for event loops.
  * Cheaper than a pipe for pure notification (no data payload).

  memfd_create (Linux-specific):
  +----------+                              +----------+
  | Process A| --> memfd_create() --> fd --> | Process B|
  +----------+     anonymous file           +----------+
  * Anonymous file backed by RAM (no filesystem path).
  * Can be sealed (F_SEAL_WRITE, F_SEAL_SHRINK, etc.) to prevent modification.
  * fd can be shared via Unix domain socket or inherited via fork().

LATENCY HIERARCHY (approximate, modern hardware):
-------------------------------------------------

  |<--- 100ns --->|<--- 1us --->|<--- 5us --->|<--- 50us --->|
  |               |             |             |              |
  |  Shared Mem   | Unix Socket |    Pipe     | TCP Loopback |
  |  (mmap)       | (UDS)       |   (anon)    | (127.0.0.1)  |
  |               |             |             |              |
  +---------------+-------------+-------------+--------------+
  fastest                                             slowest

  Why this ordering:
  - Shared memory: zero syscalls for data transfer after mmap setup
  - Unix socket: one kernel copy, no protocol processing
  - Pipe: two kernel copies (write buffer -> read buffer)
  - TCP loopback: full TCP/IP stack -- checksums, sequence numbers,
    congestion control, ACKs, even though data never leaves the machine


HFT RELEVANCE
-------------
- Market data handler -> strategy process: shared memory ring buffer (SPSC)
  with busy-polling or eventfd notification. Sub-microsecond latency.
- Strategy -> risk checker: shared memory. Risk limits checked before order
  sent, so this must be as fast as physically possible.
- Control plane (config updates, status queries): Unix domain sockets.
  Latency is less critical here, and sockets give reliable delivery.
- Order gateway communication: depends on whether co-located. If same
  machine, shared memory. If across machines, kernel-bypass (DPDK/RDMA).
- eventfd: used in event loops for lightweight signaling. A market data
  thread can poke the strategy thread "new data ready" without a pipe.


INTERVIEW Q&A
=============

Q1: "What's the fastest IPC mechanism and why?"
A1: Shared memory. After the initial mmap() setup, no system calls are needed
    for data transfer. Process A writes to a memory address, Process B reads
    from the same physical page. The only overhead is cache coherency (if the
    processes run on different cores, you pay for a cache line transfer, ~40-80ns
    on modern Intel). The tradeoff: you must implement your own synchronization
    (atomics, memory barriers, lock-free structures).

Q2: "Why use Unix domain sockets over TCP loopback for local IPC?"
A2: Unix domain sockets skip the entire TCP/IP protocol stack. No checksum
    computation, no congestion control, no sequence numbers, no routing
    decisions. The kernel does a single buffer copy. Result: ~5-10x lower
    latency than TCP loopback. Also, Unix domain sockets support passing
    file descriptors (SCM_RIGHTS), which TCP cannot do.

Q3: "How would you design IPC between a market data handler and strategy?"
A3: Shared memory ring buffer, Single-Producer Single-Consumer (SPSC) design.
    The market data handler writes to the ring buffer head. The strategy
    process reads from the tail. Use memory-mapped shared memory (shm_open +
    mmap). For notification, either:
    (a) Busy-poll (spin on the sequence number) -- lowest latency, burns CPU
    (b) eventfd -- slightly higher latency, but CPU-friendly
    Strategy writes orders to a separate shared memory region. All data
    structures are cache-line aligned (64 bytes) to avoid false sharing.

Q4: "What's the downside of shared memory IPC?"
A4: - Must manage synchronization yourself (race conditions, memory ordering).
    - No built-in flow control (producer can overwrite unread data).
    - Complex error handling: if one process crashes, shared memory may be
      left in an inconsistent state (torn writes, corrupted sequence numbers).
    - Harder to debug (no message boundaries, no logging of data flow).
    - Memory ordering differences across architectures (x86 is relatively
      forgiving with TSO, ARM is not).

Q5: "What's eventfd used for?"
A5: eventfd is a Linux-specific lightweight signaling mechanism. It maintains
    an 8-byte (uint64_t) counter. write() adds to the counter, read() returns
    and resets it. It works with epoll, so it fits naturally into event loops.
    In HFT, it is used to signal "new data available" between threads or
    processes without the overhead of a pipe (no data payload, just a poke).
    Can also be used in semaphore mode (EFD_SEMAPHORE) where read() decrements
    by 1 instead of draining the whole counter.

Q6: "What is memfd_create and when would you use it?"
A6: memfd_create() creates an anonymous file backed by RAM (no filesystem
    path). It returns a file descriptor that can be mmap'd or shared with
    other processes via fork() or Unix domain socket fd-passing. The key
    feature is sealing: you can apply F_SEAL_WRITE to make the memory
    read-only, F_SEAL_SHRINK to prevent truncation, etc. Useful for securely
    sharing immutable data between processes without a tmpfs file.

Q7: "How does pipe buffer size affect IPC performance?"
A7: On Linux, the default pipe buffer is 64KB (16 pages). Writes smaller than
    PIPE_BUF (4KB on Linux) are atomic. If the buffer is full, write() blocks
    (or returns EAGAIN in non-blocking mode). For bulk data transfer, the
    buffer size limits throughput because the producer must wait for the
    consumer to drain. You can increase it with fcntl(F_SETPIPE_SZ) up to
    /proc/sys/fs/pipe-max-size (typically 1MB). But for latency-sensitive
    IPC, pipes are the wrong tool -- use shared memory instead.

===============================================================================
"""

import os
import sys
import time
import socket
import struct
import mmap
import signal
import tempfile
import multiprocessing
import ctypes
import ctypes.util
import errno

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------
IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
PLATFORM = "Linux" if IS_LINUX else ("macOS" if IS_MACOS else sys.platform)

# Number of round-trip iterations for benchmarks
NUM_ITERATIONS = 50_000
WARMUP_ITERATIONS = 5_000


def print_header(title: str) -> None:
    """Print a formatted section header."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)


def print_subheader(title: str) -> None:
    """Print a formatted sub-section header."""
    print(f"\n--- {title} ---")


def format_latency(ns: float) -> str:
    """Format nanoseconds into a human-readable string."""
    if ns < 1000:
        return f"{ns:.0f} ns"
    elif ns < 1_000_000:
        return f"{ns / 1000:.2f} us"
    else:
        return f"{ns / 1_000_000:.2f} ms"


# ============================================================================
# DEMO 1: Pipe Latency Benchmark
# ============================================================================
def demo_pipe_latency():
    """
    Benchmark anonymous pipe round-trip latency.

    Creates two pipes for bidirectional communication, forks a child process,
    and measures the time for a byte to make a round trip:
      Parent --write--> pipe1 --read--> Child --write--> pipe2 --read--> Parent

    Each round trip involves 4 system calls and 4 kernel buffer copies.
    """
    print_header("DEMO 1: Pipe Round-Trip Latency Benchmark")
    print(f"Platform: {PLATFORM}")
    print(f"Iterations: {NUM_ITERATIONS} (warmup: {WARMUP_ITERATIONS})")

    # Create two pipes: parent->child and child->parent
    p2c_r, p2c_w = os.pipe()  # parent writes, child reads
    c2p_r, c2p_w = os.pipe()  # child writes, parent reads

    pid = os.fork()

    if pid == 0:
        # --- Child process ---
        os.close(p2c_w)  # close write end of parent-to-child
        os.close(c2p_r)  # close read end of child-to-parent

        # Warm up + benchmark: echo back every byte received
        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            data = os.read(p2c_r, 1)
            if not data:
                break
            os.write(c2p_w, data)

        os.close(p2c_r)
        os.close(c2p_w)
        os._exit(0)

    else:
        # --- Parent process ---
        os.close(p2c_r)  # close read end of parent-to-child
        os.close(c2p_w)  # close write end of child-to-parent

        payload = b"\x42"

        # Warmup phase
        for _ in range(WARMUP_ITERATIONS):
            os.write(p2c_w, payload)
            os.read(c2p_r, 1)

        # Timed benchmark phase
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            os.write(p2c_w, payload)
            os.read(c2p_r, 1)
        elapsed_ns = time.perf_counter_ns() - start

        os.close(p2c_w)
        os.close(c2p_r)
        os.waitpid(pid, 0)

        avg_rtt_ns = elapsed_ns / NUM_ITERATIONS
        avg_one_way_ns = avg_rtt_ns / 2

        print(f"\nResults ({NUM_ITERATIONS} iterations):")
        print(f"  Total time:          {format_latency(elapsed_ns)}")
        print(f"  Avg round-trip:      {format_latency(avg_rtt_ns)}")
        print(f"  Avg one-way:         {format_latency(avg_one_way_ns)}")
        print(f"  Throughput:          {NUM_ITERATIONS * 1e9 / elapsed_ns:.0f} round-trips/sec")

        # Show pipe buffer size if available
        if IS_LINUX:
            try:
                import fcntl
                r, w = os.pipe()
                buf_size = fcntl.fcntl(r, 1032)  # F_GETPIPE_SZ = 1032
                print(f"\n  Pipe buffer size:    {buf_size} bytes ({buf_size // 1024} KB)")
                os.close(r)
                os.close(w)
            except Exception:
                pass
        elif IS_MACOS:
            print(f"\n  Note: macOS pipe buffer is typically 16KB (vs 64KB on Linux)")

        return avg_rtt_ns


# ============================================================================
# DEMO 2: Unix Domain Socket Latency Benchmark
# ============================================================================
def demo_unix_socket_latency():
    """
    Benchmark Unix domain socket round-trip latency.

    Uses a SOCK_STREAM Unix domain socket pair for bidirectional ping-pong.
    Compared to pipes, Unix sockets are bidirectional on a single fd pair
    and only require one kernel buffer copy per direction.
    """
    print_header("DEMO 2: Unix Domain Socket Round-Trip Latency Benchmark")
    print(f"Platform: {PLATFORM}")
    print(f"Iterations: {NUM_ITERATIONS} (warmup: {WARMUP_ITERATIONS})")

    # socketpair gives us a pre-connected bidirectional channel
    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    pid = os.fork()

    if pid == 0:
        # --- Child process ---
        parent_sock.close()

        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            data = child_sock.recv(1)
            if not data:
                break
            child_sock.sendall(data)

        child_sock.close()
        os._exit(0)

    else:
        # --- Parent process ---
        child_sock.close()

        payload = b"\x42"

        # Warmup
        for _ in range(WARMUP_ITERATIONS):
            parent_sock.sendall(payload)
            parent_sock.recv(1)

        # Benchmark
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            parent_sock.sendall(payload)
            parent_sock.recv(1)
        elapsed_ns = time.perf_counter_ns() - start

        parent_sock.close()
        os.waitpid(pid, 0)

        avg_rtt_ns = elapsed_ns / NUM_ITERATIONS
        avg_one_way_ns = avg_rtt_ns / 2

        print(f"\nResults ({NUM_ITERATIONS} iterations):")
        print(f"  Total time:          {format_latency(elapsed_ns)}")
        print(f"  Avg round-trip:      {format_latency(avg_rtt_ns)}")
        print(f"  Avg one-way:         {format_latency(avg_one_way_ns)}")
        print(f"  Throughput:          {NUM_ITERATIONS * 1e9 / elapsed_ns:.0f} round-trips/sec")

        print("\n  Why faster than pipes?")
        print("  - Single kernel buffer copy (vs 2 for pipe)")
        print("  - Bidirectional on one fd pair (no second pipe needed)")
        print("  - No protocol stack overhead (unlike TCP)")

        return avg_rtt_ns


# ============================================================================
# DEMO 3: Shared Memory IPC Benchmark
# ============================================================================
def demo_shared_memory_latency():
    """
    Benchmark shared memory IPC round-trip latency.

    Uses mmap with MAP_SHARED on an anonymous mapping (or a temporary file on
    macOS where MAP_SHARED|MAP_ANONYMOUS may not be fully supported across
    fork). A spin-lock on a shared flag variable serves as synchronization.

    The shared memory layout:
      Byte 0: flag (0 = parent's turn, 1 = child's turn)
      Byte 1: data payload

    This is the fastest IPC mechanism because after mmap setup, no system
    calls are needed. The only cost is cache coherency between cores.
    """
    print_header("DEMO 3: Shared Memory Round-Trip Latency Benchmark")
    print(f"Platform: {PLATFORM}")
    print(f"Iterations: {NUM_ITERATIONS} (warmup: {WARMUP_ITERATIONS})")

    # Allocate shared memory region
    # We use a temporary file + MAP_SHARED which works on both Linux and macOS.
    SHM_SIZE = 4096  # one page

    # Create a temporary file for the shared mapping
    tmp_fd, tmp_path = tempfile.mkstemp(prefix="ipc_shm_")
    os.write(tmp_fd, b"\x00" * SHM_SIZE)
    os.lseek(tmp_fd, 0, os.SEEK_SET)

    # mmap the file as shared
    shm = mmap.mmap(tmp_fd, SHM_SIZE, access=mmap.ACCESS_WRITE)
    os.close(tmp_fd)
    os.unlink(tmp_path)

    # Layout: byte 0 = turn flag, byte 1 = data
    FLAG_OFFSET = 0
    DATA_OFFSET = 1

    # Initialize: parent goes first (flag = 0)
    shm[FLAG_OFFSET] = 0
    shm[DATA_OFFSET] = 0

    pid = os.fork()

    if pid == 0:
        # --- Child process ---
        # Child waits for flag == 1, processes, sets flag = 0
        total = WARMUP_ITERATIONS + NUM_ITERATIONS
        for _ in range(total):
            # Spin-wait for parent to write (flag == 1)
            while shm[FLAG_OFFSET] != 1:
                pass  # busy-wait (spin-lock)
            # Read data, write response, signal parent
            shm[DATA_OFFSET] = shm[DATA_OFFSET]  # echo (read + write)
            shm[FLAG_OFFSET] = 0  # signal parent

        os._exit(0)

    else:
        # --- Parent process ---
        payload = 0x42

        # Warmup
        for _ in range(WARMUP_ITERATIONS):
            shm[DATA_OFFSET] = payload
            shm[FLAG_OFFSET] = 1  # signal child
            while shm[FLAG_OFFSET] != 0:
                pass  # spin-wait for child

        # Benchmark
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            shm[DATA_OFFSET] = payload
            shm[FLAG_OFFSET] = 1  # signal child
            while shm[FLAG_OFFSET] != 0:
                pass  # spin-wait for child
        elapsed_ns = time.perf_counter_ns() - start

        os.waitpid(pid, 0)
        shm.close()

        avg_rtt_ns = elapsed_ns / NUM_ITERATIONS
        avg_one_way_ns = avg_rtt_ns / 2

        print(f"\nResults ({NUM_ITERATIONS} iterations):")
        print(f"  Total time:          {format_latency(elapsed_ns)}")
        print(f"  Avg round-trip:      {format_latency(avg_rtt_ns)}")
        print(f"  Avg one-way:         {format_latency(avg_one_way_ns)}")
        print(f"  Throughput:          {NUM_ITERATIONS * 1e9 / elapsed_ns:.0f} round-trips/sec")

        print("\n  Why fastest?")
        print("  - Zero system calls during data transfer")
        print("  - Direct memory read/write (same physical pages)")
        print("  - Only cost: cache-line transfer between cores (~40-80ns)")
        print("  - Tradeoff: must implement own synchronization (spin-lock here)")

        print("\n  Note on spin-lock synchronization:")
        print("  - This demo uses a simple flag-based spin-lock (busy-wait)")
        print("  - In production HFT: use atomic operations + memory barriers")
        print("  - Burns CPU but gives lowest possible latency")
        print("  - Alternative: eventfd notification (saves CPU, adds ~1us)")

        return avg_rtt_ns


# ============================================================================
# DEMO 4: Side-by-Side IPC Comparison
# ============================================================================
def demo_comparison():
    """
    Run all IPC benchmarks and display a side-by-side comparison with an
    ASCII bar chart showing relative latencies.
    """
    print_header("DEMO 4: Side-by-Side IPC Latency Comparison")
    print(f"Platform: {PLATFORM}")
    print(f"Each test: {NUM_ITERATIONS} round-trips (+ {WARMUP_ITERATIONS} warmup)\n")

    print("Running benchmarks... (this may take a few seconds)\n")
    print("-" * 60)

    # Collect results (suppress individual demo output during comparison)
    results = {}

    # We re-implement inline benchmarks to keep output clean for comparison
    # --- Pipe benchmark ---
    p2c_r, p2c_w = os.pipe()
    c2p_r, c2p_w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(p2c_w)
        os.close(c2p_r)
        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            data = os.read(p2c_r, 1)
            if not data:
                break
            os.write(c2p_w, data)
        os.close(p2c_r)
        os.close(c2p_w)
        os._exit(0)
    else:
        os.close(p2c_r)
        os.close(c2p_w)
        payload = b"\x42"
        for _ in range(WARMUP_ITERATIONS):
            os.write(p2c_w, payload)
            os.read(c2p_r, 1)
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            os.write(p2c_w, payload)
            os.read(c2p_r, 1)
        pipe_ns = time.perf_counter_ns() - start
        os.close(p2c_w)
        os.close(c2p_r)
        os.waitpid(pid, 0)
        results["Pipe"] = pipe_ns / NUM_ITERATIONS
        print(f"  Pipe:                {format_latency(results['Pipe'])} avg RTT")

    # --- Unix domain socket benchmark ---
    ps, cs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    pid = os.fork()
    if pid == 0:
        ps.close()
        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            data = cs.recv(1)
            if not data:
                break
            cs.sendall(data)
        cs.close()
        os._exit(0)
    else:
        cs.close()
        payload = b"\x42"
        for _ in range(WARMUP_ITERATIONS):
            ps.sendall(payload)
            ps.recv(1)
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            ps.sendall(payload)
            ps.recv(1)
        uds_ns = time.perf_counter_ns() - start
        ps.close()
        os.waitpid(pid, 0)
        results["Unix Socket"] = uds_ns / NUM_ITERATIONS
        print(f"  Unix Domain Socket:  {format_latency(results['Unix Socket'])} avg RTT")

    # --- Shared memory benchmark ---
    SHM_SIZE = 4096
    tmp_fd, tmp_path = tempfile.mkstemp(prefix="ipc_cmp_")
    os.write(tmp_fd, b"\x00" * SHM_SIZE)
    os.lseek(tmp_fd, 0, os.SEEK_SET)
    shm = mmap.mmap(tmp_fd, SHM_SIZE, access=mmap.ACCESS_WRITE)
    os.close(tmp_fd)
    os.unlink(tmp_path)
    shm[0] = 0
    shm[1] = 0
    pid = os.fork()
    if pid == 0:
        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            while shm[0] != 1:
                pass
            shm[1] = shm[1]
            shm[0] = 0
        os._exit(0)
    else:
        for _ in range(WARMUP_ITERATIONS):
            shm[1] = 0x42
            shm[0] = 1
            while shm[0] != 0:
                pass
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            shm[1] = 0x42
            shm[0] = 1
            while shm[0] != 0:
                pass
        shm_ns = time.perf_counter_ns() - start
        os.waitpid(pid, 0)
        shm.close()
        results["Shared Memory"] = shm_ns / NUM_ITERATIONS
        print(f"  Shared Memory:       {format_latency(results['Shared Memory'])} avg RTT")

    # --- TCP loopback benchmark ---
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    pid = os.fork()
    if pid == 0:
        server.close()
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.connect(("127.0.0.1", port))
        for _ in range(WARMUP_ITERATIONS + NUM_ITERATIONS):
            data = client.recv(1)
            if not data:
                break
            client.sendall(data)
        client.close()
        os._exit(0)
    else:
        conn, _ = server.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        server.close()
        payload = b"\x42"
        for _ in range(WARMUP_ITERATIONS):
            conn.sendall(payload)
            conn.recv(1)
        start = time.perf_counter_ns()
        for _ in range(NUM_ITERATIONS):
            conn.sendall(payload)
            conn.recv(1)
        tcp_ns = time.perf_counter_ns() - start
        conn.close()
        os.waitpid(pid, 0)
        results["TCP Loopback"] = tcp_ns / NUM_ITERATIONS
        print(f"  TCP Loopback:        {format_latency(results['TCP Loopback'])} avg RTT")

    # --- Display comparison ---
    print("-" * 60)
    print("\n  RELATIVE LATENCY (normalized to shared memory = 1.0x):\n")

    shm_baseline = results.get("Shared Memory", 1)
    # Sort by latency
    sorted_results = sorted(results.items(), key=lambda x: x[1])

    max_bar = 40
    max_latency = max(results.values())

    for name, latency_ns in sorted_results:
        ratio = latency_ns / shm_baseline if shm_baseline > 0 else 0
        bar_len = int((latency_ns / max_latency) * max_bar) if max_latency > 0 else 1
        bar_len = max(bar_len, 1)
        bar = "#" * bar_len
        print(f"  {name:<18s} {format_latency(latency_ns):>10s}  {ratio:>6.1f}x  |{bar}")

    print()
    print("  Key observations:")
    print("  - Shared memory is the clear winner (no kernel involvement)")
    print("  - Unix domain socket beats pipe (single copy vs double)")
    print("  - TCP loopback is slowest (full protocol stack overhead)")
    if IS_MACOS:
        print("  - macOS results may differ from Linux due to kernel differences")

    return results


# ============================================================================
# DEMO 5: File Descriptor Passing over Unix Domain Sockets
# ============================================================================
def demo_fd_passing():
    """
    Demonstrate passing file descriptors between processes via Unix domain
    sockets using SCM_RIGHTS ancillary messages.

    This is a powerful IPC feature: one process can open a file (or create
    shared memory, or accept a network connection) and pass the fd to another
    process that may not have permission to open it directly.

    In HFT, fd passing is used to:
    - Hand off accepted connections from an acceptor process to worker processes
    - Share memfd/shm_open fds between processes for shared memory setup
    - Implement graceful restart (pass listening socket to new process)
    """
    print_header("DEMO 5: File Descriptor Passing via Unix Domain Sockets")
    print(f"Platform: {PLATFORM}")

    # SCM_RIGHTS constants
    SOL_SOCKET_VAL = socket.SOL_SOCKET
    SCM_RIGHTS_VAL = 1  # SCM_RIGHTS is 1 on both Linux and macOS

    def send_fd(sock, fd_to_send, message=b"fd"):
        """Send a file descriptor over a Unix domain socket."""
        # Pack the fd as an integer for the ancillary data
        fd_array = struct.pack("i", fd_to_send)
        # sendmsg with ancillary data containing the fd
        sock.sendmsg(
            [message],  # regular data
            [(SOL_SOCKET_VAL, SCM_RIGHTS_VAL, fd_array)]  # ancillary: SCM_RIGHTS
        )

    def recv_fd(sock):
        """Receive a file descriptor from a Unix domain socket."""
        # recvmsg to get both data and ancillary data
        # ancillary buffer must be large enough for one fd (CMSG_SPACE(sizeof(int)))
        msg, ancdata, flags, addr = sock.recvmsg(
            256,  # data buffer size
            socket.CMSG_SPACE(struct.calcsize("i"))  # ancillary buffer size
        )
        for cmsg_level, cmsg_type, cmsg_data in ancdata:
            if cmsg_level == SOL_SOCKET_VAL and cmsg_type == SCM_RIGHTS_VAL:
                received_fd = struct.unpack("i", cmsg_data[:struct.calcsize("i")])[0]
                return msg, received_fd
        return msg, None

    # Create a socketpair for fd passing
    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    # Create a temporary file that we'll pass to the child
    tmp_fd, tmp_path = tempfile.mkstemp(prefix="ipc_fdpass_")
    secret_message = b"Hello from parent! This file was opened by parent process.\n"
    os.write(tmp_fd, secret_message)
    os.lseek(tmp_fd, 0, os.SEEK_SET)

    print(f"\n  Parent created file: {tmp_path}")
    print(f"  Parent wrote: {secret_message.decode().strip()}")
    print(f"  Parent file descriptor: {tmp_fd}")

    pid = os.fork()

    if pid == 0:
        # --- Child process ---
        parent_sock.close()
        os.close(tmp_fd)  # Child closes its copy of the fd (inherited from fork)

        # Receive the fd from parent via Unix domain socket
        msg, received_fd = recv_fd(child_sock)

        if received_fd is not None:
            # Read the file using the received fd
            data = os.read(received_fd, 1024)
            # Write back confirmation
            response = f"Child (PID {os.getpid()}) received fd {received_fd}, read: {data.decode().strip()}"
            child_sock.sendall(response.encode())
            os.close(received_fd)
        else:
            child_sock.sendall(b"Child: ERROR - no fd received")

        child_sock.close()
        os._exit(0)

    else:
        # --- Parent process ---
        child_sock.close()

        print(f"\n  Parent (PID {os.getpid()}) sending fd {tmp_fd} to child...")

        # Send the file descriptor to the child
        send_fd(parent_sock, tmp_fd, b"here is the fd")

        # Wait for child's response
        response = parent_sock.recv(1024)
        print(f"  {response.decode()}")

        parent_sock.close()
        os.close(tmp_fd)
        os.unlink(tmp_path)
        os.waitpid(pid, 0)

    print("\n  How fd passing works (SCM_RIGHTS):")
    print("  1. Sender calls sendmsg() with ancillary data containing the fd")
    print("  2. Kernel duplicates the fd into the receiver's fd table")
    print("  3. Receiver gets a NEW fd number pointing to the same file description")
    print("  4. The two fds are independent (closing one doesn't affect the other)")
    print()
    print("  Memory layout of cmsg for SCM_RIGHTS:")
    print("  +------------------+------------------+------------------+")
    print("  | cmsg_len         | cmsg_level       | cmsg_type        |")
    print("  | (includes header | (SOL_SOCKET)     | (SCM_RIGHTS)     |")
    print("  |  + data)         |                  |                  |")
    print("  +------------------+------------------+------------------+")
    print("  | fd[0]  (4 bytes) | fd[1] (optional) | ... padding ...  |")
    print("  +------------------+------------------+------------------+")
    print()
    print("  HFT use cases for fd passing:")
    print("  - Acceptor pattern: one process accepts connections, passes fds")
    print("    to worker processes for processing")
    print("  - Shared memory setup: process A creates shm_open/memfd, passes")
    print("    fd to process B which mmap's it")
    print("  - Graceful restart: old process passes listening socket to new")
    print("    process, then exits (zero-downtime upgrade)")


# ============================================================================
# SUPPLEMENTARY: Platform-Specific IPC Notes
# ============================================================================
def print_platform_notes():
    """Print platform-specific notes about IPC mechanisms."""
    print_header("PLATFORM-SPECIFIC IPC NOTES")

    print(f"\n  Current platform: {PLATFORM}")

    if IS_LINUX:
        print("""
  Linux-specific IPC features:
  ----------------------------
  1. eventfd:
     - Created via eventfd(initval, flags)
     - flags: EFD_CLOEXEC, EFD_NONBLOCK, EFD_SEMAPHORE
     - 8-byte counter. write() adds, read() drains (or decrements by 1
       in semaphore mode)
     - Works with epoll, select, poll
     - Syscall: #290 on x86_64
     - Python: os.eventfd(0, os.EFD_NONBLOCK) (Python 3.10+)

  2. memfd_create:
     - Creates anonymous file backed by RAM
     - Returns fd, no filesystem path
     - Can be sealed: F_SEAL_SEAL, F_SEAL_SHRINK, F_SEAL_GROW,
       F_SEAL_WRITE, F_SEAL_FUTURE_WRITE
     - Use case: share immutable data without tmpfs race conditions
     - Python: os.memfd_create("name", os.MFD_CLOEXEC) (Python 3.8+)

  3. Pipe buffer size:
     - Default: 64KB (16 pages)
     - Max: /proc/sys/fs/pipe-max-size (default 1MB)
     - Change with fcntl(fd, F_SETPIPE_SZ, size)
     - PIPE_BUF atomicity guarantee: 4096 bytes

  4. io_uring (Linux 5.1+):
     - Not traditional IPC, but enables async I/O on pipes/sockets
     - Can batch multiple read/write operations
     - Reduces syscall overhead for high-throughput IPC
""")
    elif IS_MACOS:
        print("""
  macOS-specific IPC notes:
  -------------------------
  1. eventfd:
     - NOT available on macOS
     - Alternative: kqueue with EVFILT_USER for inter-thread signaling
     - Alternative: pipe (slightly higher overhead but portable)

  2. memfd_create:
     - NOT available on macOS
     - Alternative: shm_open() + shm_unlink() (immediately unlink for
       anonymous behavior)
     - Alternative: mmap with MAP_ANONYMOUS for fork-inherited mappings

  3. Pipe buffer size:
     - macOS default: typically 16KB (smaller than Linux's 64KB)
     - Not easily tunable (no F_SETPIPE_SZ equivalent)
     - PIPE_BUF atomicity: 512 bytes (vs 4096 on Linux!)

  4. Grand Central Dispatch (GCD):
     - macOS-specific async dispatch mechanism
     - dispatch_source for fd monitoring (alternative to epoll)
     - Not IPC per se, but often used with IPC fds

  5. Mach IPC:
     - macOS kernel-level IPC (Mach ports and messages)
     - Used internally by the OS for many services
     - Higher-level than Unix IPC, but macOS-specific
     - launchd uses Mach ports for service registration
""")


# ============================================================================
# SUPPLEMENTARY: FIFO (Named Pipe) Demonstration
# ============================================================================
def demo_fifo_info():
    """
    Print information about FIFOs (named pipes) with a small demonstration.
    FIFOs are like anonymous pipes but have a filesystem name, so unrelated
    processes can communicate.
    """
    print_header("SUPPLEMENTARY: FIFO (Named Pipe) Overview")

    print("""
  FIFOs vs Anonymous Pipes:
  +-------------------------+------------------+------------------+
  | Property                | Anonymous Pipe   | FIFO (Named)     |
  +-------------------------+------------------+------------------+
  | Creation                | pipe()           | mkfifo()         |
  | Filesystem presence     | No               | Yes (path)       |
  | Unrelated processes     | No (need fork)   | Yes              |
  | Persistence             | Until fds closed | Until unlinked   |
  | Direction               | Unidirectional   | Unidirectional   |
  | Typical use             | Shell pipes (|)  | Daemon comm      |
  +-------------------------+------------------+------------------+
""")

    # Quick FIFO demo
    fifo_path = os.path.join(tempfile.gettempdir(), f"ipc_demo_fifo_{os.getpid()}")
    try:
        os.mkfifo(fifo_path)
        print(f"  Created FIFO: {fifo_path}")

        pid = os.fork()
        if pid == 0:
            # Child: open FIFO for reading (blocks until writer opens)
            fd = os.open(fifo_path, os.O_RDONLY)
            data = os.read(fd, 1024)
            os.close(fd)
            # Report what we read (use a pipe to send back to parent)
            os._exit(0)
        else:
            # Parent: open FIFO for writing
            fd = os.open(fifo_path, os.O_WRONLY)
            message = b"Hello via FIFO!"
            os.write(fd, message)
            os.close(fd)
            os.waitpid(pid, 0)
            print(f"  Parent wrote: {message.decode()}")
            print(f"  Child received the message through the named pipe.")
    finally:
        try:
            os.unlink(fifo_path)
            print(f"  Cleaned up FIFO: {fifo_path}")
        except OSError:
            pass

    print("""
  FIFO usage in shell (for reference):
    $ mkfifo /tmp/myfifo
    $ echo "data" > /tmp/myfifo &   # blocks until reader opens
    $ cat /tmp/myfifo               # reads data, both sides unblock
    $ rm /tmp/myfifo

  FIFO gotchas:
  - Opening for write blocks until a reader opens (and vice versa)
  - Use O_NONBLOCK to avoid blocking, but then handle ENXIO/EAGAIN
  - Like pipes, writes <= PIPE_BUF are atomic
  - Cannot seek in a FIFO (no lseek)
""")


# ============================================================================
# KEY TAKEAWAYS
# ============================================================================
def print_key_takeaways():
    """Print the key takeaways for IPC mechanisms."""
    print_header("KEY TAKEAWAYS")
    print("""
  1. LATENCY HIERARCHY: shared memory (~100ns) > Unix socket (~1-5us)
     > pipe (~2-5us) > TCP loopback (~10-50us). Know this ordering cold.

  2. SHARED MEMORY IS KING IN HFT: After mmap setup, zero syscalls for
     data transfer. The SPSC ring buffer over shared memory is THE
     pattern for market data distribution within a co-located system.

  3. SYNCHRONIZATION IS THE HARD PART: Shared memory gives you speed
     but shifts the correctness burden to you. Atomics, memory barriers,
     cache-line alignment (64B), avoiding false sharing -- all critical.

  4. UNIX DOMAIN SOCKETS for control plane: When you need reliable,
     bidirectional communication with built-in framing but don't need
     the absolute lowest latency. Also supports fd passing (SCM_RIGHTS).

  5. PIPES are simple but limited: Unidirectional, two kernel copies,
     anonymous pipes require fork(). Good for shell plumbing, not for
     high-performance IPC.

  6. eventfd FOR SIGNALING (Linux): Lighter than a pipe when you just
     need to poke another thread/process. Integrates with epoll. An
     8-byte counter, not a data transport mechanism.

  7. memfd_create FOR ANONYMOUS SHARED MEMORY (Linux): Creates a RAM-
     backed fd with no filesystem path. Can be sealed to prevent
     modification. Pass the fd via Unix socket to set up shared memory
     with unrelated processes.

  8. FD PASSING (SCM_RIGHTS): Powerful Unix feature. One process opens
     a resource, passes the fd to another. Used for: acceptor pattern,
     shared memory setup, graceful restarts.

  9. PLATFORM MATTERS: eventfd and memfd_create are Linux-only. macOS
     has smaller pipe buffers (16KB vs 64KB) and different PIPE_BUF
     atomicity (512B vs 4KB). Always have fallback strategies.

  10. IN INTERVIEWS, CONNECT TO HFT:
      - "Market data -> strategy" = shared memory SPSC ring buffer
      - "Control plane" = Unix domain sockets
      - "Signaling" = eventfd (or pipe on macOS)
      - "Cross-machine" = kernel bypass (DPDK, RDMA), not covered here
""")


# ============================================================================
# MAIN
# ============================================================================
def main():
    print("=" * 72)
    print("  DAY 50: IPC MECHANISMS")
    print("  Inter-Process Communication for High-Performance Systems")
    print(f"  Platform: {PLATFORM} | PID: {os.getpid()}")
    print("=" * 72)

    if os.name == "nt":
        print("\nERROR: This program requires Unix (Linux or macOS).")
        print("Windows does not support fork() or Unix domain sockets natively.")
        sys.exit(1)

    demos = {
        "1": ("Pipe Latency Benchmark", demo_pipe_latency),
        "2": ("Unix Domain Socket Latency Benchmark", demo_unix_socket_latency),
        "3": ("Shared Memory Latency Benchmark", demo_shared_memory_latency),
        "4": ("Side-by-Side IPC Comparison", demo_comparison),
        "5": ("File Descriptor Passing (SCM_RIGHTS)", demo_fd_passing),
        "f": ("FIFO (Named Pipe) Overview", demo_fifo_info),
        "p": ("Platform-Specific Notes", print_platform_notes),
        "k": ("Key Takeaways", print_key_takeaways),
        "a": ("Run All Demos", None),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
    else:
        print("\nAvailable demos:")
        for key, (desc, _) in demos.items():
            print(f"  [{key}] {desc}")
        print()
        choice = input("Select demo (1-5, f, p, k, a): ").strip().lower()

    if choice == "a":
        demo_pipe_latency()
        demo_unix_socket_latency()
        demo_shared_memory_latency()
        demo_fifo_info()
        demo_fd_passing()
        print_platform_notes()
        demo_comparison()
        print_key_takeaways()
    elif choice in demos:
        _, func = demos[choice]
        if func:
            func()
    else:
        print(f"Unknown choice: {choice}")
        sys.exit(1)


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - shm_overview(7) — POSIX shared memory (shm_open + mmap), the ~100 ns
#   zero-copy IPC path.
#   https://man7.org/linux/man-pages/man7/shm_overview.7.html
# - pipe(7) — anonymous and named-pipe (FIFO) semantics, atomic writes,
#   and the pipe buffer.
#   https://man7.org/linux/man-pages/man7/pipe.7.html
# - unix(7) — Unix-domain sockets: bidirectional IPC plus fd passing over
#   SCM_RIGHTS ancillary messages.
#   https://man7.org/linux/man-pages/man7/unix.7.html
# - eventfd(2) — a lightweight kernel counter to signal between threads or
#   processes, epoll-friendly.
#   https://man7.org/linux/man-pages/man2/eventfd.2.html
# =============================================================================
