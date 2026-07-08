"""
Day 51: Socket Internals
========================

Topics Covered:
    - The socket layer architecture in Unix/Linux
    - sk_buff structure and socket buffers
    - Protocol registration and the network stack layers
    - The full packet journey from NIC to userspace recv()
    - Socket file descriptors and the VFS integration
    - Socket options and buffer tuning for low latency

=============================================================================
SECTION 1: THE SOCKET LAYER ARCHITECTURE
=============================================================================

A socket is the fundamental abstraction for network I/O. From userspace
it looks like a file descriptor, but inside the kernel it is backed by
a rich set of structures spanning multiple protocol layers.

    USERSPACE
    +---------------------------------------------------------+
    |  Application: fd = socket(AF_INET, SOCK_STREAM, 0)      |
    |  send(fd, data, len, 0)   /   recv(fd, buf, len, 0)     |
    +---------------------------------------------------------+
                            |  syscall
    ========================|==================================
                            v
    KERNEL -- VFS LAYER
    +---------------------------------------------------------+
    |  struct file  ->  struct socket  ->  struct sock (sk)    |
    |                                                          |
    |  file->f_op = &socket_file_ops   (read/write/poll/ioctl) |
    |  socket->ops = &inet_stream_ops  (connect/accept/bind)   |
    |  sk->sk_prot = &tcp_prot         (protocol operations)   |
    +---------------------------------------------------------+
                            |
    TRANSPORT LAYER (TCP/UDP)
    +---------------------------------------------------------+
    |  tcp_sendmsg() / tcp_recvmsg()                           |
    |  Segmentation, flow control, congestion control          |
    |  sk->sk_receive_queue  (incoming sk_buff chain)          |
    |  sk->sk_write_queue    (outgoing sk_buff chain)          |
    +---------------------------------------------------------+
                            |
    NETWORK LAYER (IP)
    +---------------------------------------------------------+
    |  ip_queue_xmit() / ip_rcv()                              |
    |  Routing, fragmentation, IP header construction          |
    +---------------------------------------------------------+
                            |
    LINK LAYER (Device Driver)
    +---------------------------------------------------------+
    |  dev_queue_xmit() / netif_receive_skb()                  |
    |  NIC ring buffers, DMA, interrupt handling               |
    +---------------------------------------------------------+

Key insight: the socket() syscall creates THREE linked structures:
  1. struct file   -- VFS layer, gives you the fd
  2. struct socket -- BSD socket interface (protocol-independent)
  3. struct sock    -- protocol-specific state (the "sk")


=============================================================================
SECTION 2: THE sk_buff STRUCTURE
=============================================================================

sk_buff (socket buffer) is THE central data structure for all network
packets in the Linux kernel. Every packet -- incoming or outgoing --
is represented by an sk_buff.

    struct sk_buff (simplified)
    +------------------------------------------------------------------+
    |  struct sk_buff *next, *prev     -- doubly-linked list pointers   |
    +------------------------------------------------------------------+
    |  struct sock *sk                 -- owning socket                  |
    +------------------------------------------------------------------+
    |  struct net_device *dev          -- NIC device                     |
    +------------------------------------------------------------------+
    |  unsigned char *head             -- start of allocated buffer      |
    |  unsigned char *data             -- start of current packet data   |
    |  unsigned char *tail             -- end of current packet data     |
    |  unsigned char *end              -- end of allocated buffer        |
    +------------------------------------------------------------------+
    |  unsigned int len                -- bytes of packet data           |
    |  unsigned int data_len           -- bytes in fragments (scatter)   |
    +------------------------------------------------------------------+
    |  __u16 protocol                  -- ETH_P_IP, ETH_P_ARP, etc.     |
    |  __u16 transport_header          -- offset to L4 header            |
    |  __u16 network_header            -- offset to L3 header            |
    |  __u16 mac_header                -- offset to L2 header            |
    +------------------------------------------------------------------+

    Buffer Layout:

    head                data               tail                end
     |                   |                   |                   |
     v                   v                   v                   v
     +-------------------+-------------------+-------------------+
     |    headroom       |   PACKET DATA     |    tailroom       |
     |  (for prepending  |  (L2+L3+L4+app)  |  (for appending   |
     |   headers)        |                   |   trailers)       |
     +-------------------+-------------------+-------------------+

    WHY headroom/tailroom?
    - When building a packet (TX), headers are PREPENDED layer by layer.
      Application data is placed first, then TCP header is prepended,
      then IP header, then Ethernet header. Headroom avoids copying.
    - skb_push(skb, len) moves data pointer LEFT (prepend header)
    - skb_put(skb, len)  moves tail pointer RIGHT (append data)
    - skb_pull(skb, len) moves data pointer RIGHT (strip header on RX)
    - skb_reserve(skb, len) moves both data+tail RIGHT (reserve headroom)


=============================================================================
SECTION 3: PACKET JOURNEY -- NIC TO recv()
=============================================================================

    1. PACKET ARRIVES AT NIC
       +----------------------------------------------------------+
       |  NIC receives electrical/optical signal                   |
       |  DMA engine copies frame into pre-allocated ring buffer   |
       |  NIC raises hardware interrupt (IRQ)                      |
       +----------------------------------------------------------+
                              |
    2. DRIVER INTERRUPT HANDLER (top half)
       +----------------------------------------------------------+
       |  Acknowledges interrupt, disables further NIC interrupts  |
       |  Schedules NAPI poll (bottom half / softirq)              |
       +----------------------------------------------------------+
                              |
    3. NAPI POLL (softirq / bottom half)
       +----------------------------------------------------------+
       |  Driver allocates sk_buff, copies/maps DMA data           |
       |  Calls netif_receive_skb(skb) -- enters network stack     |
       |  Polls up to budget packets before re-enabling interrupts |
       +----------------------------------------------------------+
                              |
    4. NETWORK CORE (netif_receive_skb)
       +----------------------------------------------------------+
       |  Determines protocol from skb->protocol (ETH_P_IP, etc.) |
       |  Passes to registered protocol handler (ip_rcv for IPv4)  |
       |  Packet filtering (netfilter/iptables) hooks fire here    |
       +----------------------------------------------------------+
                              |
    5. IP LAYER (ip_rcv -> ip_local_deliver)
       +----------------------------------------------------------+
       |  Validates IP header checksum                              |
       |  Reassembles fragments if needed                           |
       |  Routing decision: local delivery vs forwarding            |
       |  Strips IP header: skb_pull(skb, ip_hdr_len)              |
       |  Passes to transport protocol handler (tcp_v4_rcv)         |
       +----------------------------------------------------------+
                              |
    6. TCP LAYER (tcp_v4_rcv -> tcp_rcv_established)
       +----------------------------------------------------------+
       |  Validates TCP checksum                                    |
       |  Looks up socket by (src_ip, src_port, dst_ip, dst_port)  |
       |  Processes TCP state machine (ACK, sequence numbers)       |
       |  Enqueues sk_buff onto sk->sk_receive_queue                |
       |  Wakes up any process blocked in recv()                    |
       +----------------------------------------------------------+
                              |
    7. SOCKET LAYER (recv / recvmsg)
       +----------------------------------------------------------+
       |  tcp_recvmsg() dequeues sk_buffs from receive queue        |
       |  Copies data from kernel sk_buff to user buffer            |
       |  Frees sk_buff (kfree_skb)                                 |
       |  Returns number of bytes to userspace                      |
       +----------------------------------------------------------+

    Total latency for this path: typically 5-50+ microseconds
    HFT bypass: DPDK/RDMA skip steps 2-6, going NIC -> userspace directly


=============================================================================
SECTION 4: PROTOCOL REGISTRATION
=============================================================================

The kernel uses a registration model so protocol modules can be loaded
dynamically. Key registration points:

    1. Socket families:  sock_register(&inet_family_ops)
       - Maps AF_INET -> inet_create() for socket() syscall

    2. Protocol handlers: dev_add_pack(&ip_packet_type)
       - Maps ETH_P_IP -> ip_rcv() for incoming packets

    3. Transport protocols: inet_add_protocol(&tcp_protocol)
       - Maps IPPROTO_TCP -> tcp_v4_rcv() for IP-delivered packets

    4. Socket types: inet_register_protosw(&inetsw[])
       - Maps (AF_INET, SOCK_STREAM) -> tcp_prot operations

This layered registration is what makes the kernel extensible but also
what adds overhead. Every registration adds an indirection. HFT kernel
bypass eliminates all these layers.


INTERVIEW QUESTIONS & ANSWERS
=============================

Q1: What happens inside the kernel when you call socket(AF_INET, SOCK_STREAM, 0)?
A1: The kernel (1) allocates a struct file and assigns an fd in the process's
    fd table, (2) allocates a struct socket linked to that file, (3) looks up
    AF_INET in the registered socket families to find inet_create(), (4) inet_create()
    maps SOCK_STREAM to TCP and allocates a struct sock (the "sk") with tcp_prot
    operations, (5) initializes send/receive queues, buffer sizes, default socket
    options. The fd is returned to userspace. No network activity occurs at this point.

Q2: Why does the sk_buff structure have headroom and tailroom?
A2: To avoid memory copies when adding/removing protocol headers. On transmit,
    application data is placed in the buffer first. As the packet moves down the
    stack, each layer PREPENDS its header using skb_push() which just moves the
    data pointer left into headroom -- zero copy. On receive, each layer STRIPS
    its header using skb_pull() which moves the data pointer right. Without
    headroom/tailroom, every layer would need to allocate a new buffer and copy.

Q3: In an HFT context, what is the main overhead of the standard socket path?
A3: The standard path involves: (1) at least one interrupt + context switch for
    packet arrival, (2) NAPI softirq scheduling with potential deferral, (3)
    multiple protocol handler lookups and function pointer indirections, (4)
    sk_buff allocation and management per packet, (5) data copy from kernel to
    user buffer in recv(). Together these add 5-50+ microseconds of latency.
    Kernel bypass (DPDK, Solarflare OpenOnload, RDMA) eliminates most of these
    by mapping NIC memory directly into userspace and polling with busy-wait.

Q4: How do SO_RCVBUF and SO_SNDBUF affect performance?
A4: SO_RCVBUF sets the maximum size of the socket's receive queue (kernel doubles
    the value to account for sk_buff overhead). If the queue fills up, the kernel
    drops incoming packets (UDP) or applies TCP backpressure. SO_SNDBUF limits how
    much unsent data can be queued. For HFT: larger receive buffers prevent drops
    during bursts, but too large wastes memory and increases worst-case latency
    (stale data sits in buffer). Tuning depends on expected burst size and
    processing speed.

Q5: What is NAPI and why does it matter for packet processing?
A5: NAPI (New API) is the Linux mechanism that switches between interrupt-driven
    and polling-driven packet processing. When packet rate is low, each packet
    triggers an interrupt. When packet rate is high, NAPI disables interrupts and
    polls the NIC in a softirq loop, processing up to a "budget" of packets per
    poll cycle. This prevents interrupt livelock at high packet rates. HFT systems
    often bypass NAPI entirely with userspace polling (DPDK) for deterministic latency.


KEY TAKEAWAYS FOR HFT
=====================
- Every layer in the kernel network stack (driver, IP, TCP, socket) adds latency
  through indirections, sk_buff management, and data copies
- The sk_buff headroom/tailroom design avoids copies between layers but still
  requires one final copy from kernel to userspace buffer
- Socket buffer sizes (SO_RCVBUF/SO_SNDBUF) need tuning for burst absorption
- Kernel bypass (DPDK, OpenOnload) skips the entire sk_buff path for sub-microsecond
  latency
- Understanding the standard path is essential to know WHAT you are bypassing
  and WHERE each microsecond is spent
"""

import socket
import struct
import time
import sys
import os
import subprocess


# =============================================================================
# Demo 1: Create Various Socket Types and Inspect Their File Descriptors
# =============================================================================
def demo_1_socket_types():
    """Create TCP, UDP, and RAW sockets and inspect their properties."""
    print("Creating various socket types and inspecting file descriptors...\n")

    socket_configs = [
        ("TCP (SOCK_STREAM)", socket.AF_INET, socket.SOCK_STREAM, 0),
        ("UDP (SOCK_DGRAM)", socket.AF_INET, socket.SOCK_DGRAM, 0),
        ("TCP IPv6", socket.AF_INET6, socket.SOCK_STREAM, 0),
        ("UDP IPv6", socket.AF_INET6, socket.SOCK_DGRAM, 0),
        ("Unix Domain Stream", socket.AF_UNIX, socket.SOCK_STREAM, 0),
        ("Unix Domain Datagram", socket.AF_UNIX, socket.SOCK_DGRAM, 0),
    ]

    sockets = []
    for name, family, stype, proto in socket_configs:
        try:
            s = socket.socket(family, stype, proto)
            fd = s.fileno()
            print(f"  {name:30s}  fd={fd:3d}  family={family}  type={stype}")
            sockets.append(s)
        except (OSError, PermissionError) as e:
            print(f"  {name:30s}  FAILED: {e}")

    # Try RAW socket (requires root usually)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
        print(f"  {'RAW (ICMP)':30s}  fd={s.fileno():3d}  (requires root)")
        sockets.append(s)
    except PermissionError:
        print(f"  {'RAW (ICMP)':30s}  FAILED: requires root/CAP_NET_RAW")

    print(f"\n  File descriptors are sequential: "
          f"{[s.fileno() for s in sockets]}")
    print("  Each socket fd is backed by struct file -> struct socket -> struct sock")

    # Show fd info on macOS/Linux
    if sockets:
        test_fd = sockets[0].fileno()
        if sys.platform == "linux":
            fd_path = f"/proc/self/fd/{test_fd}"
            try:
                link = os.readlink(fd_path)
                print(f"\n  /proc/self/fd/{test_fd} -> {link}")
                print("  (Kernel represents sockets as 'socket:[inode]' in procfs)")
            except OSError:
                pass

    for s in sockets:
        s.close()


# =============================================================================
# Demo 2: Socket Buffer Sizes -- Read and Modify SO_RCVBUF / SO_SNDBUF
# =============================================================================
def demo_2_socket_buffers():
    """Show default buffer sizes and the effect of modifying them."""
    print("Socket buffer sizes (SO_RCVBUF / SO_SNDBUF)...\n")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Read defaults
    rcvbuf_default = s.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    sndbuf_default = s.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    print(f"  Default SO_RCVBUF: {rcvbuf_default:>10,} bytes ({rcvbuf_default/1024:.0f} KB)")
    print(f"  Default SO_SNDBUF: {sndbuf_default:>10,} bytes ({sndbuf_default/1024:.0f} KB)")

    if sys.platform == "linux":
        print("\n  Note: Linux DOUBLES the value you set (for sk_buff overhead)")
        print("  The actual buffer = 2 * setsockopt value")

    # Modify buffer sizes
    test_sizes = [4096, 65536, 262144, 1048576, 4194304]
    print(f"\n  {'Requested':>12s}  {'Actual RCVBUF':>14s}  {'Actual SNDBUF':>14s}")
    print(f"  {'-'*12}  {'-'*14}  {'-'*14}")

    for size in test_sizes:
        ts = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            ts.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
            ts.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, size)
            actual_rcv = ts.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
            actual_snd = ts.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
            print(f"  {size:>12,}  {actual_rcv:>14,}  {actual_snd:>14,}")
        except OSError as e:
            print(f"  {size:>12,}  ERROR: {e}")
        ts.close()

    if sys.platform == "linux":
        # Show system limits
        print("\n  System-wide buffer limits (Linux):")
        for param in ["net.core.rmem_max", "net.core.wmem_max",
                       "net.core.rmem_default", "net.core.wmem_default"]:
            try:
                val = open(f"/proc/sys/{'/' .join(param.split('.'))}").read().strip()
                print(f"    {param}: {val}")
            except FileNotFoundError:
                pass

    s.close()
    print("\n  HFT note: Tune buffers to absorb market data bursts without overflow")


# =============================================================================
# Demo 3: Network Statistics from /proc/net or netstat
# =============================================================================
def demo_3_network_stats():
    """Explore socket statistics from the system."""
    print("System socket/network statistics...\n")

    if sys.platform == "linux":
        # /proc/net/sockstat
        try:
            with open("/proc/net/sockstat") as f:
                print("  /proc/net/sockstat:")
                for line in f:
                    print(f"    {line.strip()}")
        except FileNotFoundError:
            print("  /proc/net/sockstat not available")

        print()

        # /proc/net/tcp (show first few entries)
        try:
            with open("/proc/net/tcp") as f:
                lines = f.readlines()
                print(f"  /proc/net/tcp ({len(lines)-1} TCP connections):")
                print(f"    {lines[0].strip()}")
                for line in lines[1:4]:
                    print(f"    {line.strip()}")
                if len(lines) > 4:
                    print(f"    ... ({len(lines)-4} more entries)")
        except FileNotFoundError:
            print("  /proc/net/tcp not available")

        # /proc/net/snmp for TCP stats
        print()
        try:
            with open("/proc/net/snmp") as f:
                lines = f.readlines()
                for i in range(0, len(lines), 2):
                    if lines[i].startswith("Tcp:"):
                        print("  TCP Protocol Statistics (/proc/net/snmp):")
                        keys = lines[i].strip().split()
                        vals = lines[i+1].strip().split()
                        for k, v in zip(keys[1:], vals[1:]):
                            print(f"    {k:25s}: {v}")
                        break
        except FileNotFoundError:
            pass

    else:
        # macOS / BSD: use netstat
        print("  Using netstat for socket statistics...\n")
        try:
            result = subprocess.run(
                ["netstat", "-s", "-p", "tcp"],
                capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split('\n')
            print("  TCP Statistics (netstat -s -p tcp):")
            for line in lines[:20]:
                print(f"    {line}")
            if len(lines) > 20:
                print(f"    ... ({len(lines)-20} more lines)")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("  netstat not available")

        # Show current connections summary
        print()
        try:
            result = subprocess.run(
                ["netstat", "-an", "-p", "tcp"],
                capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split('\n')
            # Count states
            states = {}
            for line in lines:
                parts = line.split()
                if parts and parts[-1] in ("ESTABLISHED", "LISTEN", "TIME_WAIT",
                                            "CLOSE_WAIT", "SYN_SENT", "FIN_WAIT_2"):
                    states[parts[-1]] = states.get(parts[-1], 0) + 1
            if states:
                print("  TCP Connection States:")
                for state, count in sorted(states.items()):
                    bar = "#" * min(count, 40)
                    print(f"    {state:15s}: {count:5d}  {bar}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass


# =============================================================================
# Demo 4: Measure Socket Creation Overhead
# =============================================================================
def demo_4_socket_creation_overhead():
    """Benchmark how long it takes to create and close sockets."""
    print("Measuring socket creation and teardown overhead...\n")

    iterations = 5000

    configs = [
        ("TCP IPv4", socket.AF_INET, socket.SOCK_STREAM, 0),
        ("UDP IPv4", socket.AF_INET, socket.SOCK_DGRAM, 0),
        ("TCP IPv6", socket.AF_INET6, socket.SOCK_STREAM, 0),
        ("Unix Stream", socket.AF_UNIX, socket.SOCK_STREAM, 0),
    ]

    print(f"  Creating and closing {iterations} sockets of each type...\n")
    print(f"  {'Type':20s}  {'Total (ms)':>12s}  {'Per socket (us)':>16s}  {'Rate (/sec)':>12s}")
    print(f"  {'-'*20}  {'-'*12}  {'-'*16}  {'-'*12}")

    for name, family, stype, proto in configs:
        # Warm up
        for _ in range(100):
            s = socket.socket(family, stype, proto)
            s.close()

        start = time.perf_counter()
        for _ in range(iterations):
            s = socket.socket(family, stype, proto)
            s.close()
        elapsed = time.perf_counter() - start

        per_socket_us = (elapsed / iterations) * 1e6
        rate = iterations / elapsed
        print(f"  {name:20s}  {elapsed*1000:12.2f}  {per_socket_us:16.2f}  {rate:12,.0f}")

    # Also measure just the syscall overhead by timing fileno()
    print(f"\n  Comparison -- creating socket vs getting fd:")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    start = time.perf_counter()
    for _ in range(iterations):
        _ = s.fileno()
    elapsed_fd = time.perf_counter() - start
    s.close()
    print(f"    fileno() call: {elapsed_fd/iterations*1e6:.3f} us per call")
    print(f"    (shows that socket() creation itself is the expensive part)")

    print(f"\n  HFT note: pre-create and reuse sockets; never create in hot path")


# =============================================================================
# Demo 5: Socket Options and Their Meanings
# =============================================================================
def demo_5_socket_options():
    """Query and display various socket options across levels."""
    print("Socket options at different levels...\n")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # SOL_SOCKET level options
    sol_socket_opts = [
        ("SO_RCVBUF", socket.SO_RCVBUF, "int"),
        ("SO_SNDBUF", socket.SO_SNDBUF, "int"),
        ("SO_REUSEADDR", socket.SO_REUSEADDR, "bool"),
        ("SO_KEEPALIVE", socket.SO_KEEPALIVE, "bool"),
        ("SO_LINGER", socket.SO_LINGER, "linger"),
        ("SO_ERROR", socket.SO_ERROR, "int"),
        ("SO_TYPE", socket.SO_TYPE, "int"),
    ]

    if hasattr(socket, "SO_REUSEPORT"):
        sol_socket_opts.append(("SO_REUSEPORT", socket.SO_REUSEPORT, "bool"))

    print("  SOL_SOCKET level options:")
    print(f"  {'Option':20s}  {'Value':>15s}  {'Description'}")
    print(f"  {'-'*20}  {'-'*15}  {'-'*40}")

    descriptions = {
        "SO_RCVBUF": "Receive buffer size in bytes",
        "SO_SNDBUF": "Send buffer size in bytes",
        "SO_REUSEADDR": "Allow reuse of local addresses",
        "SO_KEEPALIVE": "Send keepalive probes on idle connections",
        "SO_LINGER": "Linger on close if data present",
        "SO_ERROR": "Pending error code (read and clear)",
        "SO_TYPE": "Socket type (STREAM=1, DGRAM=2)",
        "SO_REUSEPORT": "Allow multiple sockets on same port",
    }

    for name, opt, fmt in sol_socket_opts:
        try:
            if fmt == "linger":
                raw = s.getsockopt(socket.SOL_SOCKET, opt, 8)
                onoff, secs = struct.unpack("ii", raw)
                val_str = f"on={onoff},sec={secs}"
            elif fmt == "bool":
                val = s.getsockopt(socket.SOL_SOCKET, opt)
                val_str = "ON" if val else "OFF"
            else:
                val = s.getsockopt(socket.SOL_SOCKET, opt)
                val_str = f"{val:,}"
            desc = descriptions.get(name, "")
            print(f"  {name:20s}  {val_str:>15s}  {desc}")
        except OSError as e:
            print(f"  {name:20s}  {'ERROR':>15s}  {e}")

    # IPPROTO_TCP level options
    print("\n  IPPROTO_TCP level options:")
    tcp_opts = [
        ("TCP_NODELAY", socket.TCP_NODELAY, "Disable Nagle (HFT: ALWAYS ON)"),
    ]
    if hasattr(socket, "TCP_KEEPIDLE"):
        tcp_opts.append(("TCP_KEEPIDLE", socket.TCP_KEEPIDLE, "Idle time before keepalive"))
    if hasattr(socket, "TCP_KEEPINTVL"):
        tcp_opts.append(("TCP_KEEPINTVL", socket.TCP_KEEPINTVL, "Interval between keepalives"))
    if hasattr(socket, "TCP_KEEPCNT"):
        tcp_opts.append(("TCP_KEEPCNT", socket.TCP_KEEPCNT, "Number of keepalive probes"))
    if hasattr(socket, "TCP_QUICKACK"):
        tcp_opts.append(("TCP_QUICKACK", socket.TCP_QUICKACK, "Send ACKs immediately (Linux)"))

    print(f"  {'Option':20s}  {'Value':>15s}  {'Description'}")
    print(f"  {'-'*20}  {'-'*15}  {'-'*40}")

    for name, opt, desc in tcp_opts:
        try:
            val = s.getsockopt(socket.IPPROTO_TCP, opt)
            val_str = "ON" if val else "OFF"
            hft_note = " <<<" if name == "TCP_NODELAY" and not val else ""
            print(f"  {name:20s}  {val_str:>15s}  {desc}{hft_note}")
        except OSError as e:
            print(f"  {name:20s}  {'N/A':>15s}  {desc} ({e})")

    # IP level options
    print("\n  IPPROTO_IP level options:")
    ip_opts = [
        ("IP_TTL", socket.IP_TTL, "Time-to-live"),
        ("IP_TOS", socket.IP_TOS, "Type of service / DSCP"),
    ]
    if hasattr(socket, "IP_MULTICAST_TTL"):
        ip_opts.append(("IP_MULTICAST_TTL", socket.IP_MULTICAST_TTL, "Multicast TTL"))

    print(f"  {'Option':20s}  {'Value':>15s}  {'Description'}")
    print(f"  {'-'*20}  {'-'*15}  {'-'*40}")

    for name, opt, desc in ip_opts:
        try:
            val = s.getsockopt(socket.IPPROTO_IP, opt)
            print(f"  {name:20s}  {val:>15d}  {desc}")
        except OSError as e:
            print(f"  {name:20s}  {'N/A':>15s}  {desc} ({e})")

    s.close()
    print("\n  HFT critical options: TCP_NODELAY=1, SO_RCVBUF tuned, SO_REUSEADDR=1")


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("  Day 51: Socket Internals")
    print("=" * 70)

    print("\n[Demo 1: Socket Types and File Descriptors]")
    demo_1_socket_types()

    print("\n" + "-" * 70)
    print("\n[Demo 2: Socket Buffer Sizes]")
    demo_2_socket_buffers()

    print("\n" + "-" * 70)
    print("\n[Demo 3: Network Statistics]")
    demo_3_network_stats()

    print("\n" + "-" * 70)
    print("\n[Demo 4: Socket Creation Overhead]")
    demo_4_socket_creation_overhead()

    print("\n" + "-" * 70)
    print("\n[Demo 5: Socket Options]")
    demo_5_socket_options()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - socket() creates file + socket + sock structures in the kernel")
    print("  - sk_buff is the universal packet container with headroom/tailroom")
    print("  - Packet path: NIC -> IRQ -> NAPI -> IP -> TCP -> socket -> recv()")
    print("  - Each layer adds latency; kernel bypass skips all of them")
    print("  - Buffer sizes (SO_RCVBUF/SO_SNDBUF) must be tuned for bursts")
    print("  - Socket creation is expensive (~5-20us); never do it in hot path")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - packagecloud, "Monitoring and Tuning the Linux Networking Stack:
#   Receiving Data" — the full NIC -> IRQ -> NAPI -> sk_buff -> socket ->
#   recv() journey, annotated against real kernel source.
#   https://blog.packagecloud.io/monitoring-tuning-linux-networking-stack-receiving-data/
# - Kernel docs, "struct sk_buff" — the anatomy of the universal packet
#   buffer: headroom/tailroom, linear vs paged data, and cloning.
#   https://docs.kernel.org/networking/skbuff.html
# - socket(7) — the SOL_SOCKET options (SO_RCVBUF, SO_REUSEADDR,
#   SO_RCVLOWAT) that tune the socket layer described here.
#   https://man7.org/linux/man-pages/man7/socket.7.html
# =============================================================================
