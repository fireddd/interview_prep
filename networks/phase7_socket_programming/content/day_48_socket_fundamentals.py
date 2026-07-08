"""
Day 48: Socket Programming Fundamentals
========================================

Topics Covered:
    - socket(), bind(), listen(), accept(), connect(), send(), recv()
    - Address families: AF_INET, AF_INET6, AF_UNIX
    - Socket types: SOCK_STREAM, SOCK_DGRAM, SOCK_RAW
    - Byte ordering: htons(), ntohs(), htonl(), ntohl()
    - Socket file descriptors and their relationship to the OS
    - Socket address structures (sockaddr_in, sockaddr_in6, sockaddr_un)

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
1. THE SOCKET API -- UNIX'S GREATEST ABSTRACTION
=============================================================================

A socket is a file descriptor that represents one endpoint of a network
communication channel. The POSIX socket API was introduced in 4.2BSD (1983)
and remains the foundation of all network programming today.

The key insight: sockets unify file I/O and network I/O under a single
abstraction. read/write/close work on sockets just as they work on files.
This is the "everything is a file descriptor" philosophy.

    INTERVIEW: Why are sockets file descriptors?
    Because the Unix kernel multiplexes I/O through a unified descriptor
    table. This allows select/poll/epoll to monitor sockets alongside
    files, pipes, and timers using a single mechanism. For HFT, this
    means a single event loop can handle market data, order entry, and
    logging through one epoll instance.

SOCKET LIFECYCLE (TCP):

    Server Side                          Client Side
    ============                         ===========
    socket()                             socket()
        |                                    |
    bind()                                   |
        |                                    |
    listen()                                 |
        |                                    |
    accept() <----------- SYN ---------- connect()
        |   ----------- SYN+ACK -------->    |
        |   <----------- ACK -----------     |
        |                                    |
    recv()  <---------- data ----------- send()
    send()  ----------- data ----------> recv()
        |                                    |
    close()  ----------- FIN ----------> close()
        |   <----------- FIN -----------     |
        |   ----------- ACK ---------->      |


=============================================================================
2. ADDRESS FAMILIES
=============================================================================

Address families specify the protocol domain for a socket:

    +-------------+----------+-------------------------------------------+
    | Family      | Domain   | Description                               |
    +-------------+----------+-------------------------------------------+
    | AF_INET     | IPv4     | 32-bit addresses, struct sockaddr_in      |
    | AF_INET6    | IPv6     | 128-bit addresses, struct sockaddr_in6    |
    | AF_UNIX     | Local    | Filesystem path, struct sockaddr_un       |
    | AF_PACKET   | Raw L2   | Direct Ethernet access (Linux only)       |
    +-------------+----------+-------------------------------------------+

    INTERVIEW: When would you use AF_UNIX in an HFT system?
    For inter-process communication between co-located processes on
    the same machine (e.g., risk engine <-> order gateway). AF_UNIX
    avoids the entire TCP/IP stack -- no checksum, no routing, no
    segmentation. Typical latency: ~1-2us vs ~5-10us for AF_INET
    loopback. Some firms use shared memory instead for sub-microsecond
    IPC, but AF_UNIX provides a familiar socket API with less complexity.


=============================================================================
3. SOCKET TYPES
=============================================================================

    +---------------+----------+-----+------+---------------------------+
    | Type          | Protocol | Rel | Ord  | Description               |
    +---------------+----------+-----+------+---------------------------+
    | SOCK_STREAM   | TCP      | Yes | Yes  | Reliable byte stream      |
    | SOCK_DGRAM    | UDP      | No  | No   | Unreliable datagrams      |
    | SOCK_RAW      | Any      | -   | -    | Raw protocol access       |
    | SOCK_SEQPACKET| SCTP     | Yes | Yes  | Reliable message stream   |
    +---------------+----------+-----+------+---------------------------+

    SOCK_STREAM (TCP): Provides a reliable, ordered byte stream. The
    kernel handles segmentation, retransmission, and flow control.
    There are NO message boundaries -- two send() calls may arrive
    as one recv() or vice versa.

    SOCK_DGRAM (UDP): Each sendto() produces exactly one recvfrom().
    Message boundaries are preserved. No connection setup overhead.
    But packets may be lost, duplicated, or reordered.

    INTERVIEW: Why do HFT market data feeds use UDP multicast?
    1. One sender, many receivers -- multicast scales without per-client
       connections (exchanges serve thousands of participants)
    2. No retransmission delay -- TCP retransmits add unpredictable
       latency spikes. With UDP, the app can request retransmits from
       a separate recovery channel or skip stale data
    3. No head-of-line blocking -- one lost packet does not stall
       delivery of subsequent packets
    4. Lower kernel overhead -- no connection state, no congestion
       control, no ACK processing


=============================================================================
4. BYTE ORDERING -- THE ENDIANNESS TRAP
=============================================================================

Network byte order is BIG-ENDIAN (most significant byte first).
Most modern CPUs (x86, x86_64) are LITTLE-ENDIAN.

    Value: 0x1234 (decimal 4660)

    Big-Endian (Network):      Little-Endian (Host/x86):
    +------+------+            +------+------+
    | 0x12 | 0x34 |            | 0x34 | 0x12 |
    +------+------+            +------+------+
    addr    addr+1             addr    addr+1

    Conversion Functions:
    htons() -- Host TO Network Short (16-bit): port numbers
    htonl() -- Host TO Network Long  (32-bit): IP addresses
    ntohs() -- Network TO Host Short (16-bit)
    ntohl() -- Network TO Host Long  (32-bit)

    INTERVIEW: What happens if you forget htons() on a port number?
    If you bind to port 80 (0x0050) without htons() on a little-endian
    machine, the kernel interprets it as 0x5000 = port 20480. Your
    server listens on the wrong port. This is a classic bug.

    INTERVIEW: Do you need byte order conversion for data payloads?
    Only for binary protocols. Text-based protocols (HTTP, FIX in
    tag=value form) are byte-order agnostic. Binary market data feeds
    (e.g., CME MDP3, ITCH) define their byte order in the spec --
    typically little-endian for x86 performance, avoiding conversion
    overhead on the hot path.


=============================================================================
5. SOCKET FILE DESCRIPTORS -- KERNEL INTERNALS
=============================================================================

When you call socket(), the kernel:

    1. Allocates a struct socket + struct sock in kernel memory
    2. Allocates an entry in the process file descriptor table
    3. Returns the integer fd to userspace

    Process FD Table             Kernel
    +-----+--------+            +------------------+
    | fd  | *file  | ---------> | struct file      |
    +-----+--------+            | .f_op = sock_ops |
    | 0   | stdin  |            | .private = sock  |--+
    | 1   | stdout |            +------------------+  |
    | 2   | stderr |                                  v
    | 3   | socket |--+        +------------------+
    +-----+--------+  |        | struct socket     |
                       +------->| .type = STREAM   |
                               | .sk = struct sock |--+
                               +------------------+   |
                                                      v
                               +------------------+
                               | struct sock       |
                               | .sk_rcv_buf      |
                               | .sk_snd_buf      |
                               | .sk_prot = tcp   |
                               | .sk_state        |
                               +------------------+

    INTERVIEW: Why does socket() return a small integer?
    Because it is an index into the per-process file descriptor table
    (a simple array in task_struct->files->fd_array). Small integers
    are cheap to pass around and to use with select() (which uses a
    bitmap indexed by fd number). The kernel enforces a per-process
    limit (ulimit -n, default 1024 on many systems).

    HFT INSIGHT: With kernel bypass (DPDK, Solarflare ef_vi), there is
    NO file descriptor. The application maps NIC memory directly into
    userspace. This eliminates syscall overhead (~200-500ns per
    send/recv) but gives up the unified fd abstraction. You cannot use
    epoll on a kernel-bypass "socket."


=============================================================================
6. HFT RELEVANCE -- WHY SOCKET CHOICE MATTERS FOR LATENCY
=============================================================================

    +---------------------+------------------+---------------------------+
    | Decision            | Latency Impact   | HFT Best Practice         |
    +---------------------+------------------+---------------------------+
    | AF_INET vs AF_UNIX  | ~5us vs ~1us IPC | AF_UNIX for local IPC     |
    | TCP vs UDP          | SYN/ACK overhead | UDP for market data       |
    | Kernel vs bypass    | ~5us vs ~0.5us   | ef_vi/DPDK for hot path   |
    | Nagle algorithm     | Up to 200ms wait | TCP_NODELAY always on     |
    | SO_SNDBUF/RCVBUF    | Throughput cap   | Tune to match data rate   |
    | Socket per symbol   | FD overhead      | Multiplex over fewer FDs  |
    +---------------------+------------------+---------------------------+

    KEY NUMBERS:
    - socket() syscall:          ~1-2us
    - connect() (TCP, loopback): ~20-50us (3-way handshake)
    - send()/recv() syscall:     ~0.2-0.5us overhead per call
    - Kernel bypass send:        ~0.1-0.3us (no syscall)
    - epoll_wait (event ready):  ~0.1-0.5us


=============================================================================
KEY TAKEAWAYS
=============================================================================

    1. A socket is a file descriptor -- the kernel routes I/O through
       the unified VFS layer, enabling multiplexing with epoll.

    2. AF_INET (IPv4), AF_INET6 (IPv6), AF_UNIX (local) serve different
       domains. AF_UNIX avoids the full TCP/IP stack for local IPC.

    3. SOCK_STREAM (TCP) gives reliable byte streams; SOCK_DGRAM (UDP)
       gives unreliable but boundary-preserving datagrams.

    4. Always convert port numbers and addresses between host and network
       byte order using htons/htonl/ntohs/ntohl.

    5. HFT systems push socket performance to the limit, then abandon
       sockets entirely for kernel bypass when microseconds matter.

    6. Understanding the socket API deeply is prerequisite to understanding
       kernel bypass -- you must know what you are bypassing and why.
"""

import os
import platform
import socket
import struct
import sys
import threading
import time

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


# =============================================================================
# DEMO 1: Create TCP and UDP Sockets, Inspect File Descriptors
# =============================================================================

def demo_1_socket_file_descriptors():
    """
    Create TCP and UDP sockets and inspect their file descriptors.
    Shows that sockets are just integers (indices into the fd table)
    and how the kernel assigns them sequentially.
    """
    print("=" * 70)
    print("DEMO 1: SOCKET FILE DESCRIPTORS")
    print("=" * 70)

    # Create several socket types and inspect their fds
    sockets = []
    descriptions = [
        (socket.AF_INET, socket.SOCK_STREAM, "TCP/IPv4"),
        (socket.AF_INET, socket.SOCK_DGRAM,  "UDP/IPv4"),
        (socket.AF_INET6, socket.SOCK_STREAM, "TCP/IPv6"),
        (socket.AF_INET6, socket.SOCK_DGRAM,  "UDP/IPv6"),
    ]

    # AF_UNIX only on Unix-like systems
    if hasattr(socket, "AF_UNIX"):
        descriptions.append(
            (socket.AF_UNIX, socket.SOCK_STREAM, "UNIX Stream")
        )
        descriptions.append(
            (socket.AF_UNIX, socket.SOCK_DGRAM,  "UNIX Datagram")
        )

    print(f"\n  {'Type':<18} {'FD':>4}  {'Family':<12} {'SockType':<14}")
    print(f"  {'-'*18} {'-'*4}  {'-'*12} {'-'*14}")

    for family, socktype, desc in descriptions:
        try:
            s = socket.socket(family, socktype)
            fd = s.fileno()
            fam_name = {
                socket.AF_INET: "AF_INET",
                socket.AF_INET6: "AF_INET6",
            }
            if hasattr(socket, "AF_UNIX"):
                fam_name[socket.AF_UNIX] = "AF_UNIX"

            type_name = {
                socket.SOCK_STREAM: "SOCK_STREAM",
                socket.SOCK_DGRAM: "SOCK_DGRAM",
            }

            print(f"  {desc:<18} {fd:>4}  "
                  f"{fam_name.get(family, str(family)):<12} "
                  f"{type_name.get(socktype, str(socktype)):<14}")
            sockets.append(s)
        except OSError as e:
            print(f"  {desc:<18}  N/A  (Error: {e})")

    # Show that fds are sequential small integers
    fds = [s.fileno() for s in sockets]
    print(f"\n  File descriptors allocated: {fds}")
    print(f"  Note: FDs are small integers, assigned sequentially.")
    print(f"  FDs 0,1,2 are reserved for stdin, stdout, stderr.")

    # Clean up
    for s in sockets:
        s.close()

    # Show that closed fd is reclaimed
    new_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    print(f"\n  After closing all sockets, new socket gets fd={new_sock.fileno()}")
    print(f"  (Kernel reuses the lowest available fd)")
    new_sock.close()

    print()


# =============================================================================
# DEMO 2: Address Family Differences
# =============================================================================

def demo_2_address_families():
    """
    Demonstrate the differences between AF_INET, AF_INET6, and AF_UNIX
    address families, including their address structures and binding.
    """
    print("=" * 70)
    print("DEMO 2: ADDRESS FAMILY DIFFERENCES")
    print("=" * 70)

    # --- AF_INET (IPv4) ---
    print("\n  --- AF_INET (IPv4) ---")
    s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s4.bind(("127.0.0.1", 0))  # Bind to any available port
    addr4 = s4.getsockname()
    print(f"  Bound to: {addr4}")
    print(f"  Address format: (host, port) = ('{addr4[0]}', {addr4[1]})")
    print(f"  Packed IPv4: {socket.inet_aton(addr4[0]).hex()}")
    s4.close()

    # --- AF_INET6 (IPv6) ---
    print("\n  --- AF_INET6 (IPv6) ---")
    try:
        s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s6.bind(("::1", 0))
        addr6 = s6.getsockname()
        print(f"  Bound to: {addr6}")
        print(f"  Address format: (host, port, flowinfo, scope_id)")
        print(f"    host='{addr6[0]}', port={addr6[1]}, "
              f"flowinfo={addr6[2]}, scope_id={addr6[3]}")
        packed = socket.inet_pton(socket.AF_INET6, addr6[0])
        print(f"  Packed IPv6 (16 bytes): {packed.hex()}")
        s6.close()
    except OSError as e:
        print(f"  IPv6 not available: {e}")

    # --- AF_UNIX (local IPC) ---
    if hasattr(socket, "AF_UNIX"):
        print("\n  --- AF_UNIX (Local IPC) ---")
        sock_path = "/tmp/demo_socket_day48.sock"
        # Remove stale socket file
        if os.path.exists(sock_path):
            os.unlink(sock_path)

        su = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        su.bind(sock_path)
        addr_u = su.getsockname()
        print(f"  Bound to: '{addr_u}'")
        print(f"  Socket file exists: {os.path.exists(sock_path)}")
        print(f"  Address is a filesystem path, not IP:port")
        su.close()
        os.unlink(sock_path)

    # Compare address sizes
    print("\n  ADDRESS SIZE COMPARISON:")
    print(f"  {'Family':<12} {'Address Size':>14} {'Components':<30}")
    print(f"  {'-'*12} {'-'*14} {'-'*30}")
    print(f"  {'AF_INET':<12} {'4+2 = 6 B':>14} {'32-bit IP + 16-bit port':<30}")
    print(f"  {'AF_INET6':<12} {'16+2+8 = 26 B':>14} {'128-bit IP + port + flow + scope':<30}")
    print(f"  {'AF_UNIX':<12} {'up to 108 B':>14} {'filesystem path string':<30}")

    print()


# =============================================================================
# DEMO 3: Byte Ordering Functions (Network Byte Order)
# =============================================================================

def demo_3_byte_ordering():
    """
    Demonstrate network byte order conversion using htons, htonl,
    ntohs, ntohl. Show what happens when you forget to convert.
    """
    print("=" * 70)
    print("DEMO 3: BYTE ORDERING (NETWORK BYTE ORDER)")
    print("=" * 70)

    # Detect host byte order
    if sys.byteorder == "little":
        print("\n  Host byte order: LITTLE-ENDIAN (x86/x86_64)")
    else:
        print("\n  Host byte order: BIG-ENDIAN")

    # --- Port number conversion (16-bit) ---
    print("\n  --- Port Number Conversion (16-bit) ---")
    ports = [80, 443, 8080, 9000]
    print(f"  {'Port':<8} {'Host Hex':<12} {'Network Hex':<12} {'Network Dec':<12}")
    print(f"  {'-'*8} {'-'*12} {'-'*12} {'-'*12}")

    for port in ports:
        net_port = socket.htons(port)
        host_bytes = struct.pack("=H", port)    # Native byte order
        net_bytes = struct.pack("!H", port)      # Network byte order
        print(f"  {port:<8} 0x{host_bytes.hex():<10} 0x{net_bytes.hex():<10} {net_port:<12}")

    # --- IP address conversion (32-bit) ---
    print("\n  --- IP Address Conversion (32-bit) ---")
    ips = ["127.0.0.1", "192.168.1.1", "10.0.0.1", "255.255.255.0"]
    print(f"  {'IP Address':<18} {'Packed (hex)':<14} {'ntohl Value':<14}")
    print(f"  {'-'*18} {'-'*14} {'-'*14}")

    for ip in ips:
        packed = socket.inet_aton(ip)
        as_int = struct.unpack("!I", packed)[0]
        print(f"  {ip:<18} 0x{packed.hex():<12} {as_int:<14}")

    # --- The Bug: forgetting htons ---
    print("\n  --- THE BUG: Forgetting htons() ---")
    port = 80
    wrong_port = port  # No conversion
    correct_port = socket.htons(port)
    print(f"  Intended port: {port}")
    print(f"  Without htons: kernel sees {socket.ntohs(port)} "
          f"(bytes: 0x{struct.pack('=H', port).hex()})")
    print(f"  With htons:    kernel sees {port} "
          f"(bytes: 0x{struct.pack('!H', port).hex()})")
    if sys.byteorder == "little":
        # On little-endian, forgetting htons swaps the bytes
        swapped = struct.unpack("!H", struct.pack("=H", port))[0]
        print(f"  On little-endian x86: port 80 becomes port {swapped}!")

    # --- struct module for binary protocol parsing ---
    print("\n  --- struct Module for Binary Protocols ---")
    print("  Packing a fake market data message (symbol + price + qty):")
    # Simulate a binary market data header
    symbol_id = 12345
    price = 15025      # Price in cents: $150.25
    quantity = 100

    # Network byte order (big-endian)
    big_endian = struct.pack("!IIH", symbol_id, price, quantity)
    # Little-endian (as used by some exchange protocols like ITCH)
    little_endian = struct.pack("<IIH", symbol_id, price, quantity)

    print(f"  symbol_id={symbol_id}, price={price}, qty={quantity}")
    print(f"  Big-endian (network):  {big_endian.hex()}")
    print(f"  Little-endian (ITCH):  {little_endian.hex()}")
    print(f"  Size: {len(big_endian)} bytes")

    # Unpack and verify
    s_id, p, q = struct.unpack("!IIH", big_endian)
    print(f"  Unpacked (big-endian): symbol={s_id}, price={p}, qty={q}")

    print()


# =============================================================================
# DEMO 4: Simple TCP Echo Server/Client (Threaded, Single Process)
# =============================================================================

def demo_4_tcp_echo():
    """
    Run a TCP echo server and client in the same process using threads.
    Demonstrates the full socket lifecycle: socket, bind, listen, accept,
    connect, send, recv, close.
    """
    print("=" * 70)
    print("DEMO 4: TCP ECHO SERVER/CLIENT (THREADED)")
    print("=" * 70)

    server_ready = threading.Event()
    server_port = [0]  # Mutable container for port

    def echo_server():
        """Simple echo server: accepts one client, echoes back data."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        server_port[0] = srv.getsockname()[1]
        srv.listen(5)
        print(f"\n  [Server] Listening on 127.0.0.1:{server_port[0]}")
        print(f"  [Server] Backlog queue size: 5")
        print(f"  [Server] Socket fd: {srv.fileno()}")
        server_ready.set()

        conn, addr = srv.accept()
        print(f"  [Server] Accepted connection from {addr}")
        print(f"  [Server] Client socket fd: {conn.fileno()}")

        while True:
            data = conn.recv(1024)
            if not data:
                print(f"  [Server] Client disconnected")
                break
            print(f"  [Server] Received {len(data)} bytes: {data!r}")
            conn.sendall(data)
            print(f"  [Server] Echoed back {len(data)} bytes")

        conn.close()
        srv.close()

    def echo_client():
        """Client: connects, sends messages, receives echoes."""
        server_ready.wait()
        time.sleep(0.05)  # Brief pause for server accept

        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        print(f"\n  [Client] Socket fd: {cli.fileno()}")

        t0 = time.perf_counter_ns()
        cli.connect(("127.0.0.1", server_port[0]))
        t1 = time.perf_counter_ns()
        print(f"  [Client] Connected to server "
              f"(connect latency: {(t1 - t0) / 1000:.1f} us)")

        messages = [b"Hello HFT!", b"Low latency", b"Market data"]
        for msg in messages:
            cli.sendall(msg)
            response = cli.recv(1024)
            print(f"  [Client] Sent: {msg!r}, Received: {response!r}")
            assert response == msg, "Echo mismatch!"

        print(f"  [Client] All {len(messages)} echo tests passed")
        cli.close()

    # Run server and client in threads
    server_thread = threading.Thread(target=echo_server, daemon=True)
    client_thread = threading.Thread(target=echo_client, daemon=True)

    server_thread.start()
    client_thread.start()

    client_thread.join(timeout=5)
    server_thread.join(timeout=5)

    print()


# =============================================================================
# DEMO 5: Socket Address Structure Inspection
# =============================================================================

def demo_5_address_structures():
    """
    Inspect socket address structures and demonstrate how Python
    exposes the underlying C sockaddr structures. Show getaddrinfo()
    for DNS resolution and address structure creation.
    """
    print("=" * 70)
    print("DEMO 5: SOCKET ADDRESS STRUCTURE INSPECTION")
    print("=" * 70)

    # --- getaddrinfo: the modern way to resolve addresses ---
    print("\n  --- getaddrinfo() Results ---")
    print("  Resolving 'localhost' for TCP connections:\n")
    results = socket.getaddrinfo(
        "localhost", 80,
        family=socket.AF_UNSPEC,      # Any address family
        type=socket.SOCK_STREAM,      # TCP
    )

    print(f"  {'#':<4} {'Family':<12} {'Type':<14} {'Proto':<8} "
          f"{'Canonical':<16} {'Address'}")
    print(f"  {'-'*4} {'-'*12} {'-'*14} {'-'*8} {'-'*16} {'-'*20}")

    family_names = {
        socket.AF_INET: "AF_INET",
        socket.AF_INET6: "AF_INET6",
    }
    type_names = {
        socket.SOCK_STREAM: "SOCK_STREAM",
        socket.SOCK_DGRAM: "SOCK_DGRAM",
    }

    for i, (fam, typ, proto, canon, addr) in enumerate(results):
        print(f"  {i:<4} {family_names.get(fam, str(fam)):<12} "
              f"{type_names.get(typ, str(typ)):<14} {proto:<8} "
              f"{(canon or '(none)'):<16} {addr}")

    # --- Demonstrate inet_pton / inet_ntop ---
    print("\n  --- inet_pton / inet_ntop (Address Conversion) ---")
    test_addrs = [
        (socket.AF_INET, "192.168.1.100"),
        (socket.AF_INET, "10.0.0.1"),
        (socket.AF_INET6, "::1"),
        (socket.AF_INET6, "fe80::1"),
        (socket.AF_INET6, "::ffff:192.168.1.1"),  # IPv4-mapped IPv6
    ]

    print(f"  {'Family':<10} {'Address':<24} {'Binary (hex)':<36} {'Round-trip'}")
    print(f"  {'-'*10} {'-'*24} {'-'*36} {'-'*24}")

    for fam, addr in test_addrs:
        try:
            packed = socket.inet_pton(fam, addr)
            unpacked = socket.inet_ntop(fam, packed)
            print(f"  {family_names.get(fam, '?'):<10} {addr:<24} "
                  f"{packed.hex():<36} {unpacked}")
        except OSError as e:
            print(f"  {family_names.get(fam, '?'):<10} {addr:<24} Error: {e}")

    # --- Socket options inspection ---
    print("\n  --- Default Socket Buffer Sizes ---")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    rcvbuf = s.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    sndbuf = s.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"  SO_RCVBUF (receive buffer): {rcvbuf:>10} bytes ({rcvbuf/1024:.0f} KB)")
    print(f"  SO_SNDBUF (send buffer):    {sndbuf:>10} bytes ({sndbuf/1024:.0f} KB)")

    # Check TCP_NODELAY
    nodelay = s.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    print(f"  TCP_NODELAY:                {'ON' if nodelay else 'OFF (Nagle enabled)'}")
    print(f"  (HFT systems ALWAYS set TCP_NODELAY to 1)")

    s.close()

    # --- gethostname / getfqdn ---
    print(f"\n  --- Host Information ---")
    print(f"  Hostname:       {socket.gethostname()}")
    try:
        print(f"  FQDN:           {socket.getfqdn()}")
    except Exception:
        pass

    print()


# =============================================================================
# TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("""
  ==========================================================================
  KEY TAKEAWAYS FOR HFT INTERVIEWS
  ==========================================================================

  1. SOCKET = FILE DESCRIPTOR: Sockets are just fd integers. The kernel
     routes I/O through the VFS layer, enabling epoll to multiplex
     network, file, and timer events in a single thread.

  2. ADDRESS FAMILIES MATTER: AF_UNIX avoids the entire TCP/IP stack for
     local IPC (~1us vs ~5us for loopback). Use it between co-located
     processes (risk engine, order gateway).

  3. SOCK_STREAM vs SOCK_DGRAM: TCP gives reliable byte streams (no
     message boundaries). UDP preserves boundaries but is unreliable.
     HFT market data uses UDP multicast for scalability and to avoid
     head-of-line blocking.

  4. BYTE ORDER IS A REAL BUG SOURCE: Always use htons/htonl for socket
     addresses. For application data, match the protocol spec (many
     exchange feeds use little-endian for x86 performance).

  5. KERNEL BYPASS MOTIVATION: Every socket syscall costs ~200-500ns.
     A typical send/recv path traverses socket layer -> TCP/IP stack ->
     device driver -> NIC. Kernel bypass (DPDK, ef_vi) cuts this to
     ~100-300ns by eliminating ALL kernel involvement.

  6. KNOW YOUR NUMBERS:
     - socket() syscall:      ~1-2us
     - connect() loopback:    ~20-50us
     - send()/recv() syscall: ~0.2-0.5us each
     - AF_UNIX round-trip:    ~1-2us
     - Kernel bypass send:    ~0.1-0.3us
""")


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("=" * 70)
    print("  DAY 48: SOCKET PROGRAMMING FUNDAMENTALS")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 70)

    demos = [
        ("Demo 1: Socket File Descriptors",       demo_1_socket_file_descriptors),
        ("Demo 2: Address Family Differences",     demo_2_address_families),
        ("Demo 3: Byte Ordering",                  demo_3_byte_ordering),
        ("Demo 4: TCP Echo Server/Client",         demo_4_tcp_echo),
        ("Demo 5: Socket Address Structures",      demo_5_address_structures),
    ]

    for name, func in demos:
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    print_takeaways()


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Beej's Guide, "System Calls or Bust" — how socket/bind/listen/
#   accept/connect/send/recv fit together —
#   https://beej.us/guide/bgnet/html/#system-calls-or-bust
# - socket(2) — Linux man page: address families, socket types, and
#   the fd it returns —
#   https://man7.org/linux/man-pages/man2/socket.2.html
# - Beej's Guide, "IP Addresses, structs, and Data Munging" —
#   sockaddr_in/in6/un layout and htons/ntohs byte ordering —
#   https://beej.us/guide/bgnet/html/#ip-addresses-structs-and-data-munging
# =============================================================================
