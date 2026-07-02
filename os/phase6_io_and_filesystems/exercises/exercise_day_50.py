#!/usr/bin/env python3
"""
Exercise -- Day 50: IPC Mechanisms
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_50.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which IPC mechanism has the lowest latency after initial setup, and why?

    A) Unix domain socket -- single kernel copy is fastest
    B) Pipe -- the kernel optimizes pipe buffer access with zero-copy
    C) Shared memory -- after mmap setup, communication requires zero
       syscalls and zero kernel copies; just load/store to RAM (~100ns)
    D) TCP loopback -- the kernel short-circuits the full TCP stack

Q2: Why do Unix domain sockets outperform TCP loopback for local IPC?

    A) Unix sockets use UDP internally which is faster than TCP
    B) Unix sockets skip the full TCP/IP stack (no checksumming, no
       routing, no congestion control), use a single kernel buffer copy,
       and can pass file descriptors via SCM_RIGHTS
    C) TCP loopback allocates more memory per connection
    D) Unix sockets are implemented entirely in userspace

Q3: What is the main downside of using shared memory for IPC?

    A) It is slower than pipes because mmap has high overhead
    B) Only related (forked) processes can use it
    C) You must manage all synchronization yourself -- the kernel provides
       no ordering guarantees on reads/writes to shared pages
    D) Shared memory is limited to 4KB on most systems

Q4: What is eventfd used for in high-performance systems?

    A) Passing file descriptors between processes
    B) Sending large data buffers between threads without copying
    C) Lightweight signaling -- an 8-byte counter that can be
       read/written atomically and integrates with epoll/select
    D) Creating anonymous temporary files in RAM

Q5: How many kernel-space copies occur in: pipe, Unix domain socket,
    and shared memory, respectively?

    A) 1, 1, 0
    B) 2, 1, 0
    C) 1, 2, 1
    D) 0, 0, 0

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Shared memory is the fastest IPC mechanism.  After the initial
        mmap/shm_open setup, processes read and write directly to mapped
        pages with normal load/store instructions.  No syscalls, no
        kernel copies, no context switches.  Typical latency ~100ns.
        HFT systems use SPSC ring buffers over shared memory for
        market data distribution.

Q2 = B  Unix domain sockets bypass the entire TCP/IP networking stack.
        No IP routing, no TCP checksums, no congestion window, no
        Nagle algorithm.  Data is copied once through a kernel buffer.
        They also support SCM_RIGHTS for passing open file descriptors
        between unrelated processes -- critical for process-per-core
        architectures.

Q3 = C  The kernel maps the same physical pages into both processes'
        address spaces but provides zero synchronization.  You must
        use your own atomics, memory barriers, futexes, or lock-free
        structures to coordinate access.  Getting this wrong causes
        torn reads, stale data, or corruption.  This is also its
        strength: no kernel involvement means no overhead.

Q4 = C  eventfd creates a kernel object backed by a single uint64
        counter.  write() adds to the counter, read() reads-and-resets
        it.  It integrates with epoll, making it ideal for waking up
        an event loop from another thread or signaling between
        producer/consumer without pipes.  Lower overhead than a pipe
        (no buffer management, single 8-byte read/write).

Q5 = B  Pipe: two kernel copies (writer userspace -> kernel buffer,
        kernel buffer -> reader userspace).  Unix domain socket: one
        kernel copy (data passes through a single kernel buffer).
        Shared memory: zero copies (both processes access the same
        physical pages directly).  This copy count is why shared
        memory is fastest and pipes are slowest of the three.
"""

import os
import sys
import time
import socket
import struct
import mmap
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =====================================================================
# EXERCISE 1: Pipe Round-Trip Latency Benchmark
# =====================================================================

def exercise_1_pipe_latency():
    """
    Measure pipe round-trip latency using fork and two pipes.

    Steps:
        1. Create two pipes: parent_to_child and child_to_parent.
        2. Fork a child process.
        3. Parent writes a timestamp (8-byte double) into pipe 1.
        4. Child reads from pipe 1, immediately writes back into pipe 2.
        5. Parent reads from pipe 2 and computes round-trip time.
        6. Repeat N times (e.g., 10000) and compute min/avg/p99 RTT.

    Use os.read/os.write with struct.pack/unpack for the 8-byte payload.
    Warm up with 1000 iterations before measuring.

    Expected: ~2-5us per round trip on Linux, ~5-15us on macOS.
    """
    pass


# =====================================================================
# EXERCISE 2: Unix Domain Socket Round-Trip Benchmark
# =====================================================================

def exercise_2_unix_socket_latency():
    """
    Measure Unix domain socket round-trip latency using socketpair.

    Steps:
        1. Create a socketpair (AF_UNIX, SOCK_STREAM).
        2. Fork a child process.
        3. Parent sends an 8-byte timestamp on its socket.
        4. Child receives, immediately echoes back.
        5. Parent receives and computes round-trip time.
        6. Repeat N times, compute min/avg/p99 RTT.

    Use socket.socketpair() for convenience.
    Compare with the pipe benchmark to see single-copy advantage.

    Expected: ~1-5us per round trip on Linux, often faster than pipe.
    """
    pass


# =====================================================================
# EXERCISE 3: Shared Memory Round-Trip Benchmark
# =====================================================================

def exercise_3_shared_memory_latency():
    """
    Measure shared memory round-trip latency using mmap and spin-wait.

    Steps:
        1. Create an anonymous shared mmap region (e.g., 4096 bytes).
           Use mmap.mmap(-1, size) for anonymous mapping.
        2. Layout: byte 0 = flag (0=idle, 1=parent_wrote, 2=child_wrote),
           bytes 8-15 = timestamp (8-byte double).
        3. Fork a child process.
        4. Parent writes timestamp + sets flag=1, then spin-waits for flag=2.
        5. Child spin-waits for flag=1, reads timestamp, sets flag=2.
        6. Parent reads flag=2, computes RTT.
        7. Repeat N times, compute min/avg/p99 RTT.

    Use struct.pack_into / struct.unpack_from for the timestamp.
    Spin-wait is intentional here -- it gives the lowest latency
    (no syscall overhead) at the cost of CPU.

    Expected: ~100-500ns per round trip -- dramatically faster than
    pipe or socket because there are zero syscalls in the hot path.
    """
    pass


# =====================================================================
# EXERCISE 4: IPC Comparison
# =====================================================================

def exercise_4_ipc_comparison():
    """
    Run all three IPC benchmarks and display a comparison table.

    Steps:
        1. Run exercise_1 (pipe), exercise_2 (Unix socket), exercise_3
           (shared memory) with the same iteration count.
        2. Collect min/avg/p99 RTT from each.
        3. Print a formatted comparison table:
           Mechanism  | Min RTT | Avg RTT | P99 RTT | Kernel Copies
           pipe       | X.Xus   | X.Xus   | X.Xus   | 2
           unix sock  | X.Xus   | X.Xus   | X.Xus   | 1
           shm        | X.Xus   | X.Xus   | X.Xus   | 0
        4. Compute speedup ratios (pipe/shm, socket/shm).

    This directly demonstrates the IPC latency hierarchy that HFT
    interviewers ask about.
    """
    pass


# =====================================================================
# EXERCISE 5: File Descriptor Passing via SCM_RIGHTS
# =====================================================================

def exercise_5_fd_passing():
    """
    Send an open file descriptor from one process to another over a
    Unix domain socket using SCM_RIGHTS ancillary messages.

    Steps:
        1. Create a Unix domain socketpair.
        2. Fork a child process.
        3. In the parent: open a temporary file, write some data to it,
           then send the file descriptor to the child via sendmsg()
           with SCM_RIGHTS ancillary data.
        4. In the child: receive the fd via recvmsg(), read the file
           contents using the received fd, print them, and verify
           correctness.
        5. Clean up: close fds, remove temp file.

    Use socket.socket.sendmsg() and socket.socket.recvmsg() with
    ancillary data: [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct...)].

    This mechanism is used in process-per-core architectures where a
    master process opens a listening socket and passes it to workers,
    or in container runtimes passing fds between namespaces.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _compute_stats(samples):
    """Helper: compute min, avg, p50, p99, max from a list of values."""
    if not samples:
        return {"min": 0, "avg": 0, "p50": 0, "p99": 0, "max": 0}
    s = sorted(samples)
    n = len(s)
    return {
        "min": s[0],
        "avg": sum(s) / n,
        "p50": s[n // 2],
        "p99": s[int(n * 0.99)],
        "max": s[-1],
    }


def _run_ipc_bench(name, setup_fn, iters=10000, warmup=1000):
    """Generic IPC round-trip benchmark driver."""
    send_fn, recv_fn, cleanup_fn = setup_fn()
    samples = []
    for i in range(warmup + iters):
        t_start = time.monotonic()
        send_fn()
        recv_fn()
        t_end = time.monotonic()
        if i >= warmup:
            samples.append((t_end - t_start) * 1_000_000)
    cleanup_fn()
    stats = _compute_stats(samples)
    print(f"  {name} RTT ({iters} iterations):")
    print(f"    Min: {stats['min']:.2f} us  Avg: {stats['avg']:.2f} us  "
          f"P99: {stats['p99']:.2f} us")
    return stats


def solution_1_pipe_latency():
    """Pipe round-trip latency benchmark."""
    WARMUP, ITERS, MSG = 1000, 10000, 8
    p2c_r, p2c_w = os.pipe()
    c2p_r, c2p_w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(p2c_w); os.close(c2p_r)
        for _ in range(WARMUP + ITERS):
            os.write(c2p_w, os.read(p2c_r, MSG))
        os.close(p2c_r); os.close(c2p_w)
        os._exit(0)
    else:
        os.close(p2c_r); os.close(c2p_w)
        samples = []
        for i in range(WARMUP + ITERS):
            payload = struct.pack("d", time.monotonic())
            os.write(p2c_w, payload)
            t0 = time.monotonic()
            os.read(c2p_r, MSG)
            if i >= WARMUP:
                samples.append((time.monotonic() - t0) * 1e6)
        os.close(p2c_w); os.close(c2p_r)
        os.waitpid(pid, 0)
        stats = _compute_stats(samples)
        print(f"  Pipe RTT ({ITERS} iters): min={stats['min']:.2f}us "
              f"avg={stats['avg']:.2f}us p99={stats['p99']:.2f}us  [2 copies]")
        return stats


def solution_2_unix_socket_latency():
    """Unix domain socket round-trip latency benchmark."""
    WARMUP, ITERS, MSG = 1000, 10000, 8
    ps, cs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    pid = os.fork()
    if pid == 0:
        ps.close()
        for _ in range(WARMUP + ITERS):
            cs.sendall(cs.recv(MSG))
        cs.close()
        os._exit(0)
    else:
        cs.close()
        samples = []
        for i in range(WARMUP + ITERS):
            t0 = time.monotonic()
            ps.sendall(struct.pack("d", t0))
            ps.recv(MSG)
            if i >= WARMUP:
                samples.append((time.monotonic() - t0) * 1e6)
        ps.close()
        os.waitpid(pid, 0)
        stats = _compute_stats(samples)
        print(f"  Unix Socket RTT ({ITERS} iters): min={stats['min']:.2f}us "
              f"avg={stats['avg']:.2f}us p99={stats['p99']:.2f}us  [1 copy]")
        return stats


def solution_3_shared_memory_latency():
    """Shared memory round-trip latency with spin-wait flag."""
    WARMUP, ITERS = 1000, 10000
    IDLE, P_WROTE, C_WROTE = 0, 1, 2
    shm = mmap.mmap(-1, 4096)
    pid = os.fork()
    if pid == 0:
        for _ in range(WARMUP + ITERS):
            while struct.unpack_from("B", shm, 0)[0] != P_WROTE:
                pass
            struct.pack_into("B", shm, 0, C_WROTE)
        shm.close()
        os._exit(0)
    else:
        samples = []
        for i in range(WARMUP + ITERS):
            struct.pack_into("B", shm, 0, IDLE)
            t0 = time.monotonic()
            struct.pack_into("d", shm, 8, t0)
            struct.pack_into("B", shm, 0, P_WROTE)
            while struct.unpack_from("B", shm, 0)[0] != C_WROTE:
                pass
            if i >= WARMUP:
                samples.append((time.monotonic() - t0) * 1e6)
        os.waitpid(pid, 0)
        shm.close()
        stats = _compute_stats(samples)
        print(f"  Shared Mem RTT ({ITERS} iters): min={stats['min']:.2f}us "
              f"avg={stats['avg']:.2f}us p99={stats['p99']:.2f}us  [0 copies]")
        return stats


def solution_4_ipc_comparison():
    """Run all benchmarks and print comparison table."""
    print("  Running pipe benchmark...")
    pipe = solution_1_pipe_latency()
    print("  Running Unix socket benchmark...")
    sock = solution_2_unix_socket_latency()
    print("  Running shared memory benchmark...")
    shm = solution_3_shared_memory_latency()

    print(f"\n  {'=' * 60}")
    print(f"  IPC ROUND-TRIP LATENCY COMPARISON")
    print(f"  {'=' * 60}")
    print(f"  {'Mechanism':<16} {'Min':>8} {'Avg':>8} {'P99':>8} {'Copies':>7}")
    print(f"  {'-' * 60}")
    for name, s, c in [("Pipe", pipe, 2), ("Unix Socket", sock, 1),
                        ("Shared Memory", shm, 0)]:
        print(f"  {name:<16} {s['min']:>7.2f}us {s['avg']:>7.2f}us "
              f"{s['p99']:>7.2f}us {c:>7}")
    print(f"  {'-' * 60}")
    if shm["avg"] > 0:
        print(f"  Pipe is {pipe['avg']/shm['avg']:.1f}x slower than shm (avg)")
        print(f"  Socket is {sock['avg']/shm['avg']:.1f}x slower than shm (avg)")
    print(f"\n  HFT: shared memory + SPSC ring buffer is the gold standard.")


def solution_5_fd_passing():
    """Pass a file descriptor over a Unix domain socket via SCM_RIGHTS."""
    import tempfile
    tmp_path = None
    try:
        fd_tmp, tmp_path = tempfile.mkstemp(prefix="ipc_fdpass_")
        test_data = b"Hello from fd-passing! Written by parent process.\n"
        os.write(fd_tmp, test_data)
        os.lseek(fd_tmp, 0, os.SEEK_SET)

        ps, cs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        pid = os.fork()

        if pid == 0:
            ps.close()
            os.close(fd_tmp)
            msg, ancdata, flags, addr = cs.recvmsg(
                256, socket.CMSG_SPACE(struct.calcsize("i")))
            received_fd = None
            for level, typ, data in ancdata:
                if level == socket.SOL_SOCKET and typ == socket.SCM_RIGHTS:
                    received_fd = struct.unpack("i", data[:4])[0]
            if received_fd is not None:
                data = os.read(received_fd, 4096)
                os.write(sys.stdout.fileno(),
                         f"  [child] Got fd {received_fd}, "
                         f"read {len(data)} bytes: {data.decode().strip()}\n"
                         .encode())
                os.write(sys.stdout.fileno(),
                         f"  [child] Data matches: {data == test_data}\n".encode())
                os.close(received_fd)
            cs.close()
            os._exit(0)
        else:
            cs.close()
            ancillary = [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                          struct.pack("i", fd_tmp))]
            ps.sendmsg([b"fd-passing-demo"], ancillary)
            print(f"  [parent] Sent fd {fd_tmp} via SCM_RIGHTS")
            ps.close()
            os.close(fd_tmp)
            os.waitpid(pid, 0)
            print("  Use cases: pass listen sockets to workers, privilege")
            print("  separation, zero-downtime restarts, container runtimes.")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


# =====================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 50: IPC Mechanisms")
    print("=" * 70)

    print("\n--- Solution 1: Pipe Round-Trip Latency ---\n")
    solution_1_pipe_latency()

    print("\n--- Solution 2: Unix Socket Round-Trip Latency ---\n")
    solution_2_unix_socket_latency()

    print("\n--- Solution 3: Shared Memory Round-Trip Latency ---\n")
    solution_3_shared_memory_latency()

    print("\n--- Solution 4: IPC Comparison ---\n")
    solution_4_ipc_comparison()

    print("\n--- Solution 5: File Descriptor Passing via SCM_RIGHTS ---\n")
    solution_5_fd_passing()

    print("\n" + "=" * 70)
    print("DAY 50 COMPLETE: IPC Mechanisms")
    print("=" * 70)
    print("""
Key Takeaways for HFT Interviews:

1. IPC latency hierarchy: shared memory (~100ns) >> Unix socket (~1-5us)
   > pipe (~2-5us) >> TCP loopback (~10-50us).  Know WHY each step is
   slower (kernel copies, syscalls, protocol overhead).

2. Shared memory is king for ultra-low-latency: after mmap setup, the
   hot path is pure load/store -- zero syscalls, zero copies.  But you
   must handle synchronization yourself (SPSC ring buffers, atomics).

3. Unix domain sockets beat TCP loopback because they skip the entire
   TCP/IP stack (no checksums, no routing, no congestion control).
   They also support SCM_RIGHTS fd-passing.

4. Kernel copy count matters: pipe=2, Unix socket=1, shared memory=0.
   Each kernel copy adds ~500ns-1us of latency.

5. PIPE_BUF atomicity: writes up to PIPE_BUF bytes (4KB Linux, 512B
   POSIX minimum) are guaranteed atomic.  Larger writes may interleave.

6. eventfd: lightweight 8-byte counter for signaling between threads
   or processes, integrates with epoll.  Lower overhead than a pipe for
   pure wake-up signaling.
""")
