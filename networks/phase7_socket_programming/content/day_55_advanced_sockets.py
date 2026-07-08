"""
================================================================================
DAY 55 - ADVANCED SOCKETS: UNIX DOMAIN SOCKETS, SCATTER-GATHER I/O, FD PASSING
================================================================================

Phase 7: Socket Programming | Advanced Socket Mechanisms

OVERVIEW
========
Beyond basic TCP/UDP sockets lies a set of advanced mechanisms that enable
high-performance IPC, zero-copy data transfer, and runtime socket migration.
These are the building blocks of production trading systems where processes
on the same machine must communicate with minimal overhead.

=============================================================================
1. UNIX DOMAIN SOCKETS (AF_UNIX)
=============================================================================

Unix domain sockets provide IPC between processes on the same host. They
use the filesystem namespace (or abstract namespace on Linux) instead of
IP addresses and ports.

    Network Socket (AF_INET):
    +----------+     TCP/IP stack     +----------+
    | Process A| --> [headers,routing] --> | Process B|
    +----------+     checksum, etc    +----------+
    Overhead: ~10 us per message

    Unix Socket (AF_UNIX):
    +----------+     kernel buffer    +----------+
    | Process A| --> [direct copy] ------> | Process B|
    +----------+     no network stack +----------+
    Overhead: ~1-2 us per message

Key advantages over TCP loopback (127.0.0.1):
    - No TCP/IP protocol overhead (no checksums, no headers, no routing)
    - No port number management
    - Supports file descriptor passing (SCM_RIGHTS)
    - Filesystem-based access control (permissions on socket file)
    - ~5-10x lower latency than TCP loopback

Two socket types supported:
    SOCK_STREAM  -- reliable, ordered byte stream (like TCP)
    SOCK_DGRAM   -- unreliable, message-preserving datagrams (like UDP,
                    but on Unix sockets, datagrams are actually reliable
                    since there is no network to drop them)

    Filesystem path socket:
    /tmp/my_app.sock  (visible in ls, limited to 108 characters)

    Abstract namespace socket (Linux only):
    \0my_app_socket   (not visible in filesystem, no cleanup needed,
                       automatically removed when all references close)

INTERVIEW: Why are Unix sockets faster than TCP loopback?
    TCP loopback (127.0.0.1) still traverses the full TCP/IP stack:
    segmentation, checksumming, sequence numbers, congestion control.
    Unix sockets skip ALL of this -- data is copied directly between
    kernel buffers. On Linux, measurements show 2-5us for Unix sockets
    vs 10-20us for TCP loopback on the same machine.

INTERVIEW: When would you still use TCP loopback over Unix sockets?
    - When the architecture might later span multiple machines
    - When you need TCP-specific features (e.g., monitoring via tcpdump)
    - When processes run in different containers/namespaces without
      shared filesystem access
    - When you want to use the same code path for local and remote

HFT RELEVANCE:
    Co-located services (risk checker, position manager, order router)
    on the same server use Unix sockets to shave microseconds off
    inter-process communication. The market data feed handler might
    distribute ticks to multiple strategy processes via Unix sockets.

=============================================================================
2. SCATTER-GATHER I/O (readv/writev CONCEPT)
=============================================================================

Traditional I/O requires a contiguous buffer. Scatter-gather I/O reads
into (scatter) or writes from (gather) multiple non-contiguous buffers
in a single syscall:

    Traditional write (3 syscalls, 3 context switches):
    write(fd, header, 20)     --> [syscall]
    write(fd, payload, 1000)  --> [syscall]
    write(fd, trailer, 10)    --> [syscall]

    Alternative: copy to contiguous buffer (1 syscall, 1 memcpy):
    buffer = header + payload + trailer  --> [memcpy overhead]
    write(fd, buffer, 1030)              --> [syscall]

    writev (1 syscall, no copy):
    writev(fd, [header, payload, trailer])  --> [single syscall]
    Kernel gathers data from all buffers into one transmission

    +----------+     +------------+     +----------+
    | header   |     |  payload   |     | trailer  |
    | (20 B)   |     |  (1000 B)  |     | (10 B)   |
    +----------+     +------------+     +----------+
         \                |                /
          \               |               /
           +-------- writev() -----------+
                          |
                    [single syscall]
                          |
                  [kernel sends 1030 B]

Python does not expose readv/writev directly, but socket.sendmsg() and
socket.recvmsg() provide similar scatter-gather capabilities.

INTERVIEW: Why is scatter-gather I/O important for network protocols?
    Network messages typically have a fixed header followed by variable
    payload. Without scatter-gather, you must either: (a) make multiple
    write() calls (more syscalls = more latency), or (b) copy the header
    and payload into a contiguous buffer (memcpy overhead). Scatter-gather
    avoids both costs.

HFT RELEVANCE:
    FIX protocol messages have a header + body + checksum structure.
    Scatter-gather writes send the complete message in a single syscall
    without allocating a temporary contiguous buffer. At scale (millions
    of messages/day), this reduces CPU utilization measurably.

=============================================================================
3. sendmsg/recvmsg AND ANCILLARY DATA (cmsg)
=============================================================================

sendmsg() and recvmsg() are the most powerful socket I/O functions. Beyond
normal data, they can carry "ancillary data" (also called control messages
or cmsg) through the kernel:

    Regular send/recv:
    [Application Data] --> kernel --> [Application Data]

    sendmsg/recvmsg:
    [Application Data] + [Ancillary Data (cmsg)] --> kernel -->
    [Application Data] + [Ancillary Data (cmsg)]

Common ancillary data types:
    SCM_RIGHTS      -- pass file descriptors between processes
    SCM_CREDENTIALS -- pass process credentials (pid, uid, gid)
    SCM_TIMESTAMP   -- kernel-generated receive timestamp
    IP_PKTINFO      -- destination address of received packet

    cmsg structure:
    +------------------+------------------+
    | cmsg_level       | cmsg_type        |
    | (e.g., SOL_SOCKET)| (e.g., SCM_RIGHTS)|
    +------------------+------------------+
    | cmsg_data                           |
    | (e.g., file descriptor integers)    |
    +-------------------------------------+

Python API:
    socket.sendmsg([data], [(level, type, ancdata)])
    data, ancdata, flags, addr = socket.recvmsg(bufsize, ancbufsize)

INTERVIEW: What is the difference between send/recv and sendmsg/recvmsg?
    send/recv handle only application data bytes. sendmsg/recvmsg also
    handle ancillary data (cmsg), which travels through the kernel
    alongside the data but in a separate control channel. This enables
    passing file descriptors, timestamps, and credentials.

=============================================================================
4. SCM_RIGHTS -- FILE DESCRIPTOR PASSING
=============================================================================

SCM_RIGHTS allows one process to send an open file descriptor to another
process over a Unix domain socket. The kernel duplicates the fd into the
receiver's fd table:

    Process A (fd=5 -> TCP socket to exchange)
         |
         | sendmsg(unix_sock, data, [(SOL_SOCKET, SCM_RIGHTS, [5])])
         |
    [Kernel: dup fd 5 from A's table into B's table as fd=8]
         |
         v
    Process B (fd=8 -> same TCP socket to exchange!)

    Use cases:
    - Zero-downtime restart: old process passes listening socket to new
    - Connection hand-off: accept() in one process, handle in another
    - Privilege separation: privileged process opens port 80, passes fd
      to unprivileged worker

INTERVIEW: How does fd passing enable zero-downtime restarts?
    1. New process starts alongside old process
    2. Old process passes its listening socket fd via SCM_RIGHTS
    3. New process begins accepting connections on the same socket
    4. Old process drains existing connections and exits
    5. No connections are dropped; no listening gap occurs

INTERVIEW: What happens to the original fd after SCM_RIGHTS?
    Both processes now have independent file descriptors pointing to
    the SAME underlying kernel socket/file object. Either can use it.
    Closing the fd in the sender does NOT close it in the receiver.
    The kernel object is freed only when ALL fds referencing it close.

HFT RELEVANCE:
    Trading gateways use fd passing for zero-downtime upgrades. The
    old process hands off exchange connections to the new binary without
    dropping a single order or losing sequence numbers. This is critical
    during trading hours when reconnecting to an exchange takes seconds
    and requires re-authentication.

=============================================================================
5. socketpair() -- BIDIRECTIONAL IPC
=============================================================================

socketpair() creates a pair of connected sockets in a single syscall.
Commonly used for parent-child process communication:

    socketpair(AF_UNIX, SOCK_STREAM, 0) -> (fd_a, fd_b)

    +----------+          +----------+
    | fd_a     |<-------->| fd_b     |
    |          |  kernel  |          |
    | (parent) | buffer   | (child)  |
    +----------+          +----------+

    Typical pattern:
    a, b = socket.socketpair()
    pid = os.fork()
    if pid == 0:  # child
        a.close()
        # use b for communication
    else:  # parent
        b.close()
        # use a for communication

INTERVIEW: Why use socketpair() over pipe()?
    socketpair() is bidirectional (both ends can read AND write).
    pipe() is unidirectional (one end reads, other writes). For
    bidirectional communication, you would need TWO pipes but only
    ONE socketpair. Also, socketpair with SOCK_DGRAM preserves
    message boundaries, unlike pipes.

=============================================================================
6. ABSTRACT NAMESPACE SOCKETS (LINUX)
=============================================================================

Linux supports "abstract" Unix domain socket addresses that live in
a separate namespace, not in the filesystem:

    Path-based:     /var/run/trading.sock  (must unlink, permission issues)
    Abstract:       \0trading_socket       (auto-cleanup, no filesystem)

    The abstract namespace address starts with a null byte (\0).
    Advantages:
    - No filesystem path needed (works in chroot/containers)
    - Automatically cleaned up when socket is closed
    - No unlink() needed before bind()
    - No file permission issues

    On macOS, abstract namespace is NOT supported. Use path-based sockets
    and manually unlink() before bind().

INTERVIEW: What happens if a Unix socket path is not unlinked before bind?
    bind() fails with "Address already in use" because the socket file
    already exists. You must os.unlink() the path before binding.
    Abstract namespace sockets avoid this entirely -- they live in
    kernel memory and are automatically cleaned up.

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Unix domain sockets are 5-10x faster than TCP loopback for IPC on
   the same machine. Use them for all co-located service communication.

2. SCM_RIGHTS (fd passing) enables zero-downtime restarts -- the single
   most important operational technique for live trading systems.

3. sendmsg/recvmsg with ancillary data provide kernel timestamps and
   fd passing capabilities not available through regular send/recv.

4. socketpair() is the simplest way to set up bidirectional IPC between
   a parent and child process.

5. Abstract namespace sockets (Linux) avoid filesystem cleanup issues
   but are not portable to macOS/BSD.

6. Scatter-gather I/O (writev/sendmsg) eliminates buffer copies for
   multi-part messages, reducing latency in protocol implementations.

================================================================================
"""

import socket
import struct
import sys
import os
import time
import threading
import array
import tempfile


# =============================================================================
# DEMO 1: Unix Domain Socket Communication (Stream and Datagram)
# =============================================================================

def demo_unix_domain_sockets():
    """
    Demonstrate Unix domain socket communication using both SOCK_STREAM
    (connection-oriented, like TCP) and SOCK_DGRAM (message-oriented).

    Compare latency against TCP loopback to show the performance advantage.
    """
    print("=" * 70)
    print("DEMO 1: Unix Domain Socket Communication")
    print("=" * 70)

    # --- SOCK_STREAM (connection-oriented) ---
    print("\n[1] SOCK_STREAM Unix domain socket (like TCP, but faster):")

    sock_path = os.path.join(tempfile.gettempdir(), f"demo_stream_{os.getpid()}.sock")

    # Clean up any stale socket file
    if os.path.exists(sock_path):
        os.unlink(sock_path)

    server_ready = threading.Event()

    def stream_server():
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        srv.listen(1)
        server_ready.set()
        conn, _ = srv.accept()
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        except Exception:
            pass
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=stream_server, daemon=True)
    t.start()
    server_ready.wait()

    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(sock_path)

    # Measure latency
    message = b'ORDER|BUY|AAPL|100|150.25'
    warmup = 10
    iterations = 100

    for _ in range(warmup):
        client.sendall(message)
        client.recv(4096)

    latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        client.sendall(message)
        resp = client.recv(4096)
        end = time.perf_counter_ns()
        latencies.append((end - start) / 1000.0)

    client.close()

    avg_unix = sum(latencies) / len(latencies)
    min_unix = min(latencies)
    print(f"    Path: {sock_path}")
    print(f"    Message: {len(message)} bytes")
    print(f"    Iterations: {iterations}")
    print(f"    Avg RTT: {avg_unix:.1f} us")
    print(f"    Min RTT: {min_unix:.1f} us")

    # Clean up socket file
    try:
        os.unlink(sock_path)
    except OSError:
        pass

    # --- TCP loopback comparison ---
    print(f"\n[2] TCP loopback comparison (127.0.0.1):")

    tcp_ready = threading.Event()
    tcp_port = 19880

    def tcp_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        srv.bind(('127.0.0.1', tcp_port))
        srv.listen(1)
        tcp_ready.set()
        conn, _ = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        except Exception:
            pass
        finally:
            conn.close()
            srv.close()

    t2 = threading.Thread(target=tcp_server, daemon=True)
    t2.start()
    tcp_ready.wait()

    tcp_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tcp_client.connect(('127.0.0.1', tcp_port))

    for _ in range(warmup):
        tcp_client.sendall(message)
        tcp_client.recv(4096)

    tcp_latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        tcp_client.sendall(message)
        resp = tcp_client.recv(4096)
        end = time.perf_counter_ns()
        tcp_latencies.append((end - start) / 1000.0)

    tcp_client.close()

    avg_tcp = sum(tcp_latencies) / len(tcp_latencies)
    min_tcp = min(tcp_latencies)
    print(f"    Avg RTT: {avg_tcp:.1f} us")
    print(f"    Min RTT: {min_tcp:.1f} us")

    speedup = avg_tcp / avg_unix if avg_unix > 0 else 0
    print(f"\n[3] Unix socket is ~{speedup:.1f}x faster than TCP loopback")

    # --- SOCK_DGRAM ---
    print(f"\n[4] SOCK_DGRAM Unix domain socket (message-preserving):")
    dgram_path = os.path.join(tempfile.gettempdir(), f"demo_dgram_{os.getpid()}.sock")
    dgram_client_path = os.path.join(
        tempfile.gettempdir(), f"demo_dgram_client_{os.getpid()}.sock"
    )

    for p in [dgram_path, dgram_client_path]:
        if os.path.exists(p):
            os.unlink(p)

    # Datagram server
    dgram_srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    dgram_srv.bind(dgram_path)

    # Datagram client (must bind to receive replies)
    dgram_cli = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    dgram_cli.bind(dgram_client_path)

    # Send individual messages -- each recvfrom returns exactly one message
    messages = [
        b"MSG1:tick|AAPL|150.25",
        b"MSG2:tick|GOOG|2800.50",
        b"MSG3:tick|MSFT|300.10",
    ]

    for msg in messages:
        dgram_cli.sendto(msg, dgram_path)

    print(f"    Sent {len(messages)} datagrams")
    print(f"    Receiving (message boundaries preserved):")

    for i in range(len(messages)):
        data, addr = dgram_srv.recvfrom(4096)
        print(f"      [{i+1}] {data.decode()} (from {addr})")

    dgram_srv.close()
    dgram_cli.close()
    for p in [dgram_path, dgram_client_path]:
        try:
            os.unlink(p)
        except OSError:
            pass

    print(f"\n    TAKEAWAY: Unix SOCK_DGRAM preserves message boundaries")
    print(f"    and is reliable (no network to drop packets).")


# =============================================================================
# DEMO 2: socketpair() for IPC
# =============================================================================

def demo_socketpair():
    """
    Demonstrate socketpair() for bidirectional inter-process communication.

    socketpair() creates two connected sockets in a single syscall -- ideal
    for parent-child communication after fork(), or inter-thread messaging.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: socketpair() for IPC")
    print("=" * 70)

    # --- Basic bidirectional communication ---
    print("\n[1] Basic bidirectional socketpair:")

    sock_a, sock_b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    print(f"    Created socketpair: fd_a={sock_a.fileno()}, fd_b={sock_b.fileno()}")

    # Both sides can send and receive
    sock_a.sendall(b"Hello from A")
    msg = sock_b.recv(4096)
    print(f"    A -> B: {msg.decode()}")

    sock_b.sendall(b"Hello from B")
    msg = sock_a.recv(4096)
    print(f"    B -> A: {msg.decode()}")

    sock_a.close()
    sock_b.close()

    # --- Simulated parent-child IPC ---
    print(f"\n[2] Simulated parent-child IPC (using threads):")

    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    child_results = []

    def child_worker(sock):
        """Simulated child process -- receives orders, sends confirmations."""
        try:
            while True:
                data = sock.recv(4096)
                if not data or data == b"SHUTDOWN":
                    break
                # Simulate processing
                order = data.decode()
                response = f"ACK:{order}:FILLED"
                sock.sendall(response.encode())
                child_results.append(order)
        finally:
            sock.close()

    child_thread = threading.Thread(
        target=child_worker, args=(child_sock,), daemon=True
    )
    child_thread.start()

    # Parent sends orders
    orders = ["BUY|AAPL|100", "SELL|GOOG|50", "BUY|MSFT|200"]
    for order in orders:
        parent_sock.sendall(order.encode())
        ack = parent_sock.recv(4096)
        print(f"    Sent: {order} -> Got: {ack.decode()}")

    parent_sock.sendall(b"SHUTDOWN")
    parent_sock.close()
    child_thread.join(timeout=2)

    print(f"    Child processed {len(child_results)} orders")

    # --- SOCK_DGRAM socketpair (message boundaries) ---
    print(f"\n[3] SOCK_DGRAM socketpair (preserves message boundaries):")

    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)

    # Send multiple messages rapidly
    a.send(b"TICK1")
    a.send(b"TICK2")
    a.send(b"TICK3")

    # Each recv gets exactly one message
    for i in range(3):
        msg = b.recv(4096)
        print(f"    Received: {msg.decode()} ({len(msg)} bytes)")

    a.close()
    b.close()

    # --- Latency measurement ---
    print(f"\n[4] socketpair() round-trip latency:")

    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    payload = b'X' * 64

    def echo_thread(sock):
        try:
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                sock.sendall(data)
        except Exception:
            pass
        finally:
            sock.close()

    t = threading.Thread(target=echo_thread, args=(b,), daemon=True)
    t.start()

    # Warmup
    for _ in range(20):
        a.sendall(payload)
        a.recv(64)

    latencies = []
    for _ in range(200):
        start = time.perf_counter_ns()
        a.sendall(payload)
        a.recv(64)
        end = time.perf_counter_ns()
        latencies.append((end - start) / 1000.0)

    a.close()

    latencies.sort()
    avg = sum(latencies) / len(latencies)
    p50 = latencies[len(latencies) // 2]
    p99 = latencies[int(len(latencies) * 0.99)]
    print(f"    Message size: {len(payload)} bytes, iterations: {len(latencies)}")
    print(f"    Avg: {avg:.1f} us, P50: {p50:.1f} us, P99: {p99:.1f} us")
    print(f"\n    TAKEAWAY: socketpair() has minimal overhead -- ideal for")
    print(f"    intra-process communication between trading components.")


# =============================================================================
# DEMO 3: sendmsg/recvmsg with Ancillary Data
# =============================================================================

def demo_sendmsg_recvmsg():
    """
    Demonstrate sendmsg() and recvmsg() for sending data with ancillary
    (control) messages. Shows scatter-gather I/O capability.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: sendmsg/recvmsg with Ancillary Data")
    print("=" * 70)

    # --- Scatter-gather write ---
    print("\n[1] Scatter-gather I/O via sendmsg (multiple buffers, one syscall):")

    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    # Simulate a protocol message with header + payload + checksum
    header  = b'\x01\x00\x00\x20'   # message type + length
    payload = b'BUY AAPL 100 @ 150.25'
    trailer = b'\xff\xfe'            # checksum

    # sendmsg with multiple buffers (scatter-gather)
    bytes_sent = a.sendmsg([header, payload, trailer])
    print(f"    Sent {bytes_sent} bytes in single sendmsg():")
    print(f"      header:  {len(header)} bytes")
    print(f"      payload: {len(payload)} bytes")
    print(f"      trailer: {len(trailer)} bytes")
    print(f"      total:   {len(header) + len(payload) + len(trailer)} bytes")

    # Receive all data
    data, ancdata, flags, addr = b.recvmsg(4096)
    print(f"    Received {len(data)} bytes in single recvmsg()")
    print(f"    Header bytes:  {data[:4].hex()}")
    print(f"    Payload:       {data[4:-2].decode()}")
    print(f"    Trailer bytes: {data[-2:].hex()}")

    a.close()
    b.close()

    # --- Compare syscall counts ---
    print(f"\n[2] Syscall comparison:")
    print(f"    Traditional (3 send calls):")
    print(f"      send(header)  -> 1 syscall + possible Nagle delay")
    print(f"      send(payload) -> 1 syscall + possible coalescing")
    print(f"      send(trailer) -> 1 syscall")
    print(f"      Total: 3 syscalls, non-atomic delivery")
    print(f"")
    print(f"    sendmsg (1 call, scatter-gather):")
    print(f"      sendmsg([header, payload, trailer]) -> 1 syscall")
    print(f"      Total: 1 syscall, atomic delivery")

    # --- Ancillary data with SO_TIMESTAMP (if available) ---
    print(f"\n[3] Ancillary data capabilities (platform-dependent):")

    capabilities = {
        "sendmsg/recvmsg": hasattr(socket.socket, 'sendmsg'),
        "SCM_RIGHTS": hasattr(socket, 'SCM_RIGHTS'),
        "SCM_CREDENTIALS": hasattr(socket, 'SCM_CREDENTIALS'),
    }

    for name, available in capabilities.items():
        status = "available" if available else "not available"
        print(f"    {name:<20} {status}")

    # --- Latency comparison: send vs sendmsg ---
    print(f"\n[4] Latency: send() vs sendmsg() for multi-part messages:")

    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    parts = [b'H' * 8, b'P' * 64, b'T' * 4]  # header, payload, trailer
    combined = b''.join(parts)
    iterations = 500

    def drain(sock, total):
        received = 0
        while received < total:
            data = sock.recv(4096)
            if not data:
                break
            received += len(data)

    # Method 1: Multiple send() calls
    latencies_multi = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        for part in parts:
            a.sendall(part)
        end = time.perf_counter_ns()
        drain(b, sum(len(p) for p in parts))
        latencies_multi.append((end - start) / 1000.0)

    # Method 2: Single sendmsg()
    latencies_single = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        a.sendmsg(parts)
        end = time.perf_counter_ns()
        drain(b, sum(len(p) for p in parts))
        latencies_single.append((end - start) / 1000.0)

    a.close()
    b.close()

    avg_multi = sum(latencies_multi) / len(latencies_multi)
    avg_single = sum(latencies_single) / len(latencies_single)
    print(f"    3x send():     avg {avg_multi:.2f} us")
    print(f"    1x sendmsg():  avg {avg_single:.2f} us")
    if avg_multi > 0:
        improvement = ((avg_multi - avg_single) / avg_multi) * 100
        print(f"    sendmsg saves: {improvement:.1f}% (fewer syscalls)")

    print(f"\n    TAKEAWAY: sendmsg() reduces syscall overhead for multi-part")
    print(f"    protocol messages. Critical path savings in trading systems.")


# =============================================================================
# DEMO 4: File Descriptor Passing over Unix Sockets (SCM_RIGHTS)
# =============================================================================

def demo_fd_passing():
    """
    Demonstrate passing file descriptors between processes via SCM_RIGHTS
    over a Unix domain socket.

    This is the mechanism behind zero-downtime restarts in trading systems:
    the old process passes its exchange connections to the new process.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: File Descriptor Passing (SCM_RIGHTS)")
    print("=" * 70)

    if not hasattr(socket, 'SCM_RIGHTS'):
        print("\n    SCM_RIGHTS not available on this platform.")
        print("    This feature requires Unix domain sockets (Linux/macOS).")
        return

    # Create a socketpair for the control channel
    control_a, control_b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    # --- Pass a file descriptor ---
    print("\n[1] Passing a file descriptor (simulated old -> new process):")

    # Create a temporary file to demonstrate fd passing
    tmpfile = tempfile.NamedTemporaryFile(
        mode='w', suffix='.dat', delete=False, prefix='fd_pass_'
    )
    tmpfile.write("Exchange connection state: SEQ=12345, SESSION=ABC\n")
    tmpfile.flush()
    tmpfile_path = tmpfile.name
    fd_to_pass = tmpfile.fileno()
    print(f"    Created temp file: {tmpfile_path}")
    print(f"    File descriptor to pass: {fd_to_pass}")

    # "Old process" sends the fd via SCM_RIGHTS
    fds = array.array('i', [fd_to_pass])
    control_a.sendmsg(
        [b"TAKEOVER"],  # Application data
        [(socket.SOL_SOCKET, socket.SCM_RIGHTS, fds)]  # Ancillary data
    )
    print(f"    Sent fd={fd_to_pass} via SCM_RIGHTS")

    # "Old process" closes its copy
    tmpfile.close()
    print(f"    Old process closed fd={fd_to_pass}")

    # "New process" receives the fd
    msg, ancdata, flags, addr = control_b.recvmsg(
        1024,  # data buffer size
        socket.CMSG_SPACE(struct.calcsize('i'))  # ancillary buffer size
    )
    print(f"    New process received data: {msg.decode()}")

    received_fd = None
    for cmsg_level, cmsg_type, cmsg_data in ancdata:
        if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
            received_fds = array.array('i')
            received_fds.frombytes(
                cmsg_data[:len(cmsg_data) - (len(cmsg_data) % received_fds.itemsize)]
            )
            received_fd = received_fds[0]
            print(f"    Received fd={received_fd} via SCM_RIGHTS")

    # Use the received fd
    if received_fd is not None:
        with os.fdopen(received_fd, 'r') as f:
            content = f.read()
            print(f"    Read from received fd: {content.strip()}")
    else:
        print("    ERROR: No file descriptor received")

    # Clean up
    try:
        os.unlink(tmpfile_path)
    except OSError:
        pass

    # --- Pass a socket fd ---
    print(f"\n[2] Passing a SOCKET descriptor (zero-downtime restart pattern):")

    # Create a listening socket (simulating an exchange connection)
    listen_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listen_sock.bind(('127.0.0.1', 19882))
    listen_sock.listen(5)
    listen_fd = listen_sock.fileno()
    print(f"    Listening socket fd={listen_fd} on port 19882")

    # Pass the listening socket fd
    fds = array.array('i', [listen_fd])
    control_a.sendmsg(
        [b"LISTEN_SOCKET"],
        [(socket.SOL_SOCKET, socket.SCM_RIGHTS, fds)]
    )
    print(f"    Old process sent listening socket fd={listen_fd}")

    # Receive in "new process"
    msg, ancdata, flags, addr = control_b.recvmsg(
        1024, socket.CMSG_SPACE(struct.calcsize('i'))
    )

    new_listen_fd = None
    for cmsg_level, cmsg_type, cmsg_data in ancdata:
        if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
            received_fds = array.array('i')
            received_fds.frombytes(
                cmsg_data[:len(cmsg_data) - (len(cmsg_data) % received_fds.itemsize)]
            )
            new_listen_fd = received_fds[0]

    if new_listen_fd is not None:
        new_listen_sock = socket.socket(fileno=new_listen_fd)
        local_addr = new_listen_sock.getsockname()
        print(f"    New process received socket fd={new_listen_fd}")
        print(f"    Socket bound to {local_addr}")
        print(f"    New process can now accept() on the SAME port!")

        # Detach so we don't double-close
        new_listen_sock.detach()

    # Close old listening socket (new process still has it)
    listen_sock.close()
    print(f"    Old process closed its listening socket")

    # Close the passed fd in new process side
    if new_listen_fd is not None:
        os.close(new_listen_fd)

    control_a.close()
    control_b.close()

    # --- Zero-downtime restart sequence ---
    print(f"\n[3] Zero-downtime restart sequence (conceptual):")
    print(f"    Step 1: New binary starts, connects to old via Unix socket")
    print(f"    Step 2: Old process sends listening fd via SCM_RIGHTS")
    print(f"    Step 3: New process calls accept() on received fd")
    print(f"    Step 4: Old process stops accepting, drains in-flight orders")
    print(f"    Step 5: Old process exits. No connections dropped!")
    print(f"")
    print(f"    Timeline:")
    print(f"    |-- Old process accepting --|-- drain --|-- exit")
    print(f"                        |-- New process accepting ----------->")
    print(f"                        ^")
    print(f"                    fd passed here")
    print(f"                    (zero gap in accepting)")

    print(f"\n    TAKEAWAY: SCM_RIGHTS enables live binary upgrades without")
    print(f"    dropping exchange connections -- essential for HFT operations.")


# =============================================================================
# DEMO 5: Abstract Namespace vs Path-Based Sockets
# =============================================================================

def demo_namespace_sockets():
    """
    Demonstrate abstract namespace sockets (Linux) and path-based sockets
    (portable). Show the cleanup differences between them.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: Socket Namespace (Abstract vs Path-Based)")
    print("=" * 70)

    # --- Path-based socket ---
    print(f"\n[1] Path-based Unix socket:")

    sock_path = os.path.join(tempfile.gettempdir(), f"demo_path_{os.getpid()}.sock")

    # Show the cleanup problem
    if os.path.exists(sock_path):
        os.unlink(sock_path)

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen(1)
    print(f"    Bound to path: {sock_path}")
    print(f"    File exists: {os.path.exists(sock_path)}")

    # Show stale socket problem
    srv.close()
    print(f"    Socket closed, but file still exists: {os.path.exists(sock_path)}")
    print(f"    Must manually unlink before rebinding!")

    # Try binding without unlink
    srv2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        srv2.bind(sock_path)
        print(f"    Rebind without unlink: succeeded (unexpected)")
    except OSError as e:
        print(f"    Rebind without unlink: FAILED ({e})")
    srv2.close()

    # Proper cleanup and rebind
    os.unlink(sock_path)
    srv3 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv3.bind(sock_path)
    print(f"    After unlink + rebind: succeeded")
    srv3.close()
    os.unlink(sock_path)

    # --- Abstract namespace (Linux only) ---
    print(f"\n[2] Abstract namespace sockets:")

    if sys.platform == 'linux':
        print(f"    Platform: Linux (abstract namespace supported)")

        # Abstract address starts with null byte
        abstract_addr = '\0trading_engine_demo'

        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(abstract_addr)
        srv.listen(1)
        print(f"    Bound to abstract: {repr(abstract_addr)}")
        print(f"    No filesystem entry created!")

        # Can rebind immediately after close (no cleanup needed)
        srv.close()

        srv2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            srv2.bind(abstract_addr)
            print(f"    Rebind after close: succeeded (automatic cleanup!)")
        except OSError as e:
            print(f"    Rebind after close: {e}")
        srv2.close()

        print(f"\n    Abstract namespace advantages:")
        print(f"      - No filesystem path (works in chroot/containers)")
        print(f"      - Automatic cleanup on close")
        print(f"      - No unlink() needed")
        print(f"      - No file permission issues")

    else:
        print(f"    Platform: {sys.platform} (abstract namespace NOT supported)")
        print(f"    Using path-based socket with helper function instead:")

        def safe_bind_unix(sock, path):
            """Safely bind a Unix socket, removing stale files."""
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            sock.bind(path)

        demo_path = os.path.join(
            tempfile.gettempdir(), f"demo_safe_{os.getpid()}.sock"
        )
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        safe_bind_unix(srv, demo_path)
        print(f"    safe_bind_unix() handles cleanup automatically")
        print(f"    Bound to: {demo_path}")
        srv.close()
        try:
            os.unlink(demo_path)
        except OSError:
            pass

    # --- Performance: path-based communication ---
    print(f"\n[3] Path-based socket IPC benchmark:")

    ipc_path = os.path.join(tempfile.gettempdir(), f"demo_bench_{os.getpid()}.sock")
    if os.path.exists(ipc_path):
        os.unlink(ipc_path)

    ready = threading.Event()

    def bench_server():
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(ipc_path)
        srv.listen(1)
        ready.set()
        conn, _ = srv.accept()
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        except Exception:
            pass
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=bench_server, daemon=True)
    t.start()
    ready.wait()

    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(ipc_path)

    sizes = [8, 64, 256, 1024, 4096]
    print(f"    {'Msg Size':>10} {'Avg RTT':>10} {'Throughput':>15}")
    print(f"    {'-'*10} {'-'*10} {'-'*15}")

    for size in sizes:
        payload = b'X' * size
        # Warmup
        for _ in range(20):
            client.sendall(payload)
            client.recv(size)

        lats = []
        for _ in range(200):
            start = time.perf_counter_ns()
            client.sendall(payload)
            client.recv(size)
            end = time.perf_counter_ns()
            lats.append((end - start) / 1000.0)

        avg = sum(lats) / len(lats)
        throughput = (size * 2 * 1000000) / avg if avg > 0 else 0  # bytes/sec
        throughput_mb = throughput / (1024 * 1024)
        print(f"    {size:>8} B {avg:>8.1f} us {throughput_mb:>11.1f} MB/s")

    client.close()
    try:
        os.unlink(ipc_path)
    except OSError:
        pass

    print(f"\n    TAKEAWAY: Unix sockets achieve sub-10us RTT for small messages.")
    print(f"    Use path-based on macOS, abstract namespace on Linux.")


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Run all advanced socket demonstrations."""
    print("Advanced Sockets: Unix Domain, Scatter-Gather, FD Passing")
    print("=" * 70)
    print(f"Platform: {sys.platform}")
    print(f"Python:   {sys.version.split()[0]}")
    print()

    demo_unix_domain_sockets()
    demo_socketpair()
    demo_sendmsg_recvmsg()
    demo_fd_passing()
    demo_namespace_sockets()

    print("\n" + "=" * 70)
    print("ALL DEMOS COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - unix(7) — Linux man page: AF_UNIX domain sockets, pathname vs
#   abstract namespace, and permissions —
#   https://man7.org/linux/man-pages/man7/unix.7.html
# - recvmsg(2) — Linux man page: scatter-gather I/O via msghdr/iovec
#   and ancillary control data —
#   https://man7.org/linux/man-pages/man2/recvmsg.2.html
# - cmsg(3) — Linux man page: SCM_RIGHTS fd passing through control
#   messages —
#   https://man7.org/linux/man-pages/man3/cmsg.3.html
# =============================================================================
