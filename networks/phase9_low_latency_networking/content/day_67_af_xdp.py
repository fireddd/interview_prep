"""
================================================================================
  DAY 67 - XDP (eXpress Data Path) AND AF_XDP SOCKETS
================================================================================

XDP is a Linux kernel technology that allows eBPF programs to run at the
earliest possible point in the network receive path -- inside the NIC driver
itself, BEFORE the kernel allocates an sk_buff. AF_XDP is the socket family
that lets userspace participate in this fast path via shared-memory rings.

Together they deliver near-DPDK performance while keeping the kernel in the
loop (no full kernel bypass).

================================================================================
  WHY XDP MATTERS FOR HFT
================================================================================

Traditional path:  NIC -> driver -> sk_buff alloc -> netfilter -> TCP/IP -> socket
XDP path:          NIC -> driver -> eBPF program (decision in ~100 ns)
AF_XDP path:       NIC -> driver -> eBPF -> UMEM -> userspace (< 2 us)

For market data appliances, risk gateways, and order-entry colocation boxes,
XDP provides kernel-integrated packet steering at wire speed without giving
up kernel networking entirely (unlike DPDK).

================================================================================
  XDP HOOK POINT -- WHERE IT ATTACHES
================================================================================

    +----------------------------------------------------------+
    |                      USER SPACE                          |
    |  +------------+   +------------+   +------------------+  |
    |  | Trading App|   | AF_XDP Sock|   | Normal Sockets   |  |
    |  +------+-----+   +------+-----+   +--------+---------+  |
    |         |                |                   |            |
    +=========|================|===================|============+
    |         |          KERNEL SPACE               |            |
    |         |                |                   |            |
    |    +----v----+     +-----v------+    +-------v--------+  |
    |    | eBPF    |     | UMEM Rings |    | TCP/IP Stack   |  |
    |    | Maps    |     +-----+------+    +-------+--------+  |
    |    +----+----+           |                   |            |
    |         |                |                   |            |
    |    +----v----------------v-------------------v--------+  |
    |    |              XDP HOOK (in NIC driver)             |  |
    |    |    Runs eBPF program on raw frame (xdp_buff)     |  |
    |    +--------------------------+-----------------------+  |
    |                               |                          |
    +===============================|==========================+
                                    |
                          +---------v----------+
                          |    NIC Hardware     |
                          |  (RX queue / ring)  |
                          +--------------------+

XDP programs execute BEFORE sk_buff allocation, which is the most expensive
part of the Linux network stack (~200-400 ns saved per packet).

================================================================================
  XDP ACTIONS (return codes from eBPF program)
================================================================================

  +-------------+--------------------------------------------------+
  | Action      | Meaning                                          |
  +-------------+--------------------------------------------------+
  | XDP_PASS    | Continue normal kernel processing (sk_buff alloc)|
  | XDP_DROP    | Drop packet immediately (fastest firewall)       |
  | XDP_TX      | Bounce packet back out same NIC (hairpin)        |
  | XDP_REDIRECT| Send to different NIC, CPU, or AF_XDP socket     |
  | XDP_ABORTED | Error path -- drop + trace point for debugging   |
  +-------------+--------------------------------------------------+

For HFT:
  - XDP_DROP:     Filter unwanted multicast groups at line rate
  - XDP_REDIRECT: Steer specific symbols/feeds to AF_XDP for fast-path
  - XDP_PASS:     Let management traffic through normal kernel stack
  - XDP_TX:       Hardware-accelerated echo/ping for latency measurement

================================================================================
  AF_XDP ARCHITECTURE -- UMEM AND RING BUFFERS
================================================================================

AF_XDP uses four lock-free single-producer/single-consumer (SPSC) rings
shared between kernel and userspace via mmap:

    KERNEL (producer)             USER SPACE (consumer)
    +----------------+           +-------------------+
    |   NIC Driver   |           |  AF_XDP Socket    |
    |                |           |                   |
    |  FILL Ring  <--+-----------+-- (user posts     |
    |  (addrs of     |           |    empty bufs)    |
    |   free bufs)   |           |                   |
    |                |           |                   |
    |  RX Ring    ---+---------->|  (kernel posts    |
    |  (filled       |           |    received pkts) |
    |   descriptors) |           |                   |
    |                |           |                   |
    |  TX Ring    <--+-----------+-- (user posts     |
    |  (pkts to      |           |    pkts to send)  |
    |   transmit)    |           |                   |
    |                |           |                   |
    |  COMP Ring  ---+---------->|  (kernel confirms |
    |  (completed    |           |    TX done)       |
    |   TX addrs)    |           |                   |
    +----------------+           +-------------------+
           |                              |
           +---------- UMEM -------------+
           |   (shared memory region)     |
           |   mmap'd into both spaces    |
           |   divided into equal-size    |
           |   frames (e.g. 4096 bytes)   |
           +------------------------------+

UMEM (User Memory):
  - Contiguous memory region divided into fixed-size frames
  - Frame size typically 2048 or 4096 bytes
  - Shared between kernel and userspace via mmap
  - Addresses in rings are offsets into this region

Ring flow for RX:
  1. User puts frame addresses on FILL ring ("here are empty buffers")
  2. Kernel receives packet, writes to UMEM frame, posts descriptor on RX ring
  3. User reads RX ring, processes packet from UMEM
  4. User recycles frame address back to FILL ring

Ring flow for TX:
  1. User writes packet data into UMEM frame
  2. User posts descriptor (addr + len) on TX ring
  3. Kernel transmits from UMEM, posts address on COMPLETION ring
  4. User reads COMPLETION ring, recycles frame address

================================================================================
  ZERO-COPY vs COPY MODE
================================================================================

Copy Mode (fallback):
  - Works with any NIC driver
  - Kernel copies packet data between driver buffers and UMEM
  - Still faster than regular sockets (~5-10 us per packet)

Zero-Copy Mode:
  - NIC DMA writes directly into UMEM frames
  - No data copies at all -- true zero-copy
  - Requires driver support (i40e, ixgbe, mlx5, ice, etc.)
  - Latency: ~1-2 us per packet

  Copy Mode:
    NIC -> DMA -> Driver buf -> memcpy -> UMEM -> userspace
                                  ^
                              extra copy

  Zero-Copy Mode:
    NIC -> DMA -> UMEM -> userspace
                   ^
              NIC DMA targets UMEM directly

================================================================================
  XDP vs DPDK -- TRADEOFFS FOR HFT
================================================================================

  +-------------------+----------------------------+-------------------------+
  | Aspect            | XDP / AF_XDP               | DPDK                    |
  +-------------------+----------------------------+-------------------------+
  | Kernel bypass     | Partial (eBPF in driver)   | Full (UIO/VFIO)         |
  | Latency           | ~1-2 us (zero-copy)        | ~0.5-1 us               |
  | CPU isolation     | Works with kernel sched    | Dedicated poll cores    |
  | Management plane  | Kernel stack available     | Must rebuild in user    |
  | Deployment        | No special drivers needed  | Requires DPDK drivers   |
  | Debugging         | bpftool, tcpdump works     | Custom tooling needed   |
  | Hot-reload        | Atomic eBPF program swap   | Process restart         |
  | NIC support       | Growing (major NICs)       | Broad                   |
  | Community         | Linux kernel upstream      | DPDK/Intel ecosystem    |
  +-------------------+----------------------------+-------------------------+

HFT view:
  - Ultra-low-latency (< 1 us): DPDK or Solarflare OpenOnload
  - Low-latency with manageability (1-3 us): AF_XDP
  - Market data fanout / filtering: XDP (eBPF filtering at NIC driver)
  - Risk gateway / firewall: XDP_DROP at line rate

================================================================================
  eBPF PROGRAMS FOR XDP
================================================================================

XDP programs are written in restricted C, compiled to eBPF bytecode,
verified by the kernel verifier, then JIT-compiled to native instructions.

  Typical XDP program structure (pseudo-C):

    SEC("xdp")
    int xdp_filter(struct xdp_md *ctx) {
        void *data = (void *)(long)ctx->data;
        void *data_end = (void *)(long)ctx->data_end;

        struct ethhdr *eth = data;
        if ((void *)(eth + 1) > data_end)
            return XDP_ABORTED;

        if (eth->h_proto != htons(ETH_P_IP))
            return XDP_PASS;  // non-IP goes to kernel

        struct iphdr *ip = (void *)(eth + 1);
        if ((void *)(ip + 1) > data_end)
            return XDP_ABORTED;

        // Redirect multicast market data to AF_XDP
        if (IN_MULTICAST(ntohl(ip->daddr)))
            return bpf_redirect_map(&xsks_map, ctx->rx_queue_index, 0);

        return XDP_PASS;  // everything else to kernel
    }

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: What is the difference between XDP and AF_XDP?
A1: XDP is the hook point in the NIC driver where an eBPF program runs on
    every incoming packet BEFORE sk_buff allocation. AF_XDP is a socket
    address family that lets userspace receive packets steered by XDP via
    shared-memory ring buffers (UMEM). XDP decides what to do with each
    packet; AF_XDP is the mechanism to deliver packets to userspace when
    the XDP program returns XDP_REDIRECT to an AF_XDP socket map.

Q2: Why is XDP faster than iptables/nftables for packet filtering?
A2: iptables/nftables operate on sk_buff objects after full kernel network
    stack processing. XDP runs BEFORE sk_buff allocation (saving ~200-400 ns
    per packet), operates on raw xdp_buff with direct data pointers, and is
    JIT-compiled to native code. For a simple drop rule, XDP can process
    packets at line rate (100 Gbps) while iptables saturates CPU well before.

Q3: Explain the four AF_XDP rings and their roles.
A3: FILL ring (user->kernel): user supplies addresses of empty UMEM frames
    for kernel to fill with received data. RX ring (kernel->user): kernel
    posts descriptors of received packets. TX ring (user->kernel): user
    posts packets to transmit. COMPLETION ring (kernel->user): kernel
    confirms transmitted packets so user can recycle frames. All rings are
    lock-free SPSC queues in shared memory.

Q4: When would you choose AF_XDP over DPDK for an HFT system?
A4: Choose AF_XDP when: (a) you need kernel networking for management/SSH/
    monitoring alongside the fast path; (b) you want hot-reloadable filtering
    logic (atomic eBPF swap without process restart); (c) you want standard
    Linux debugging tools (tcpdump, bpftool); (d) latency budget of 1-3 us
    is acceptable. Choose DPDK when sub-microsecond latency is non-negotiable
    and you can dedicate cores + NIC ports exclusively.

Q5: What is UMEM and why is it shared?
A5: UMEM is a contiguous memory region (often 64-256 MB) divided into
    fixed-size frames. It is mmap'd into both kernel and userspace address
    spaces. In zero-copy mode, the NIC DMA engine writes directly into UMEM
    frames, and userspace reads from the same physical memory -- no copies.
    Frame addresses circulate through the four rings as "tokens" that grant
    access to specific UMEM slots.

Q6: What does zero-copy mode require and what is the performance difference?
A6: Zero-copy requires NIC driver support (e.g., Intel i40e, ice, mlx5).
    The NIC's DMA engine must be able to target UMEM frames directly. In
    copy mode, the kernel does a memcpy from driver DMA buffers to UMEM,
    adding ~1-3 us latency and consuming memory bandwidth. Zero-copy
    eliminates this copy, achieving ~1-2 us packet delivery to userspace.

Q7: How does XDP handle multi-queue NICs for RSS + AF_XDP?
A7: Modern NICs have multiple RX queues with RSS (Receive Side Scaling).
    Each AF_XDP socket binds to a specific queue ID. The XDP program uses
    ctx->rx_queue_index to redirect to the correct AF_XDP socket via an
    XSKMAP (BPF map type). This allows per-queue AF_XDP sockets pinned
    to specific CPUs, eliminating cross-core traffic.

Q8: Can XDP modify packets? Give an HFT use case.
A8: Yes, XDP can modify packet data in-place before returning XDP_TX or
    XDP_REDIRECT. HFT use case: a latency measurement appliance that
    timestamps packets in the XDP program (using bpf_ktime_get_ns()),
    modifies a header field, and bounces back via XDP_TX -- achieving
    hardware-like timestamping precision with software flexibility.

================================================================================
"""

import socket
import struct
import os
import ctypes
import mmap
import time
import errno

# ---------------------------------------------------------------------------
#  CONSTANTS -- mirror kernel definitions
# ---------------------------------------------------------------------------

AF_XDP = 44                    # Address family for XDP sockets
SOL_XDP = 283                  # Socket option level
XDP_UMEM_REG = 1               # Register UMEM region
XDP_UMEM_FILL_RING = 2         # Set fill ring size
XDP_UMEM_COMPLETION_RING = 3   # Set completion ring size
XDP_RX_RING = 4                # Set RX ring size
XDP_TX_RING = 5                # Set TX ring size
XDP_MMAP_OFFSETS = 1           # Getsockopt: get mmap offsets

# XDP actions (return codes)
XDP_ABORTED = 0
XDP_DROP = 1
XDP_PASS = 2
XDP_TX = 3
XDP_REDIRECT = 4

# Typical UMEM config
UMEM_FRAME_SIZE = 4096
UMEM_NUM_FRAMES = 4096
UMEM_SIZE = UMEM_FRAME_SIZE * UMEM_NUM_FRAMES

RING_SIZE = 2048               # must be power of 2


def demo_xdp_action_simulator():
    """
    DEMO 1: Simulate XDP action decision logic.

    In real XDP, an eBPF program inspects raw packet bytes and returns an
    action code. Here we simulate the decision logic in Python to show
    how different packet types map to XDP actions.
    """
    print("=" * 70)
    print("DEMO 1: XDP Action Decision Simulator")
    print("=" * 70)

    def build_eth_ip_udp(src_ip, dst_ip, dst_port):
        """Build a minimal Ethernet + IP + UDP header."""
        # Ethernet: dst(6) + src(6) + type(2)
        eth = b'\xff\xff\xff\xff\xff\xff'  # dst MAC
        eth += b'\x00\x11\x22\x33\x44\x55'  # src MAC
        eth += struct.pack('!H', 0x0800)  # IPv4

        # IP header (20 bytes, no options)
        ip_hdr = struct.pack('!BBHHHBBH4s4s',
                             0x45, 0, 20 + 8,  # ver/ihl, tos, total_len
                             0, 0,              # id, frag
                             64, 17, 0,         # ttl, proto=UDP, checksum
                             socket.inet_aton(src_ip),
                             socket.inet_aton(dst_ip))

        # UDP header (8 bytes)
        udp_hdr = struct.pack('!HHHH', 12345, dst_port, 8, 0)
        return eth + ip_hdr + udp_hdr

    def xdp_decision(packet):
        """
        Simulated XDP eBPF program logic.
        Returns (action_code, action_name, reason).
        """
        if len(packet) < 14:
            return XDP_ABORTED, "XDP_ABORTED", "Packet too short for Ethernet"

        eth_type = struct.unpack('!H', packet[12:14])[0]
        if eth_type != 0x0800:
            return XDP_PASS, "XDP_PASS", "Non-IPv4, pass to kernel stack"

        if len(packet) < 34:
            return XDP_ABORTED, "XDP_ABORTED", "Packet too short for IP header"

        dst_ip_bytes = packet[30:34]
        dst_ip = socket.inet_ntoa(dst_ip_bytes)
        first_octet = dst_ip_bytes[0]

        # Multicast check (224.0.0.0/4)
        if 224 <= first_octet <= 239:
            dst_port = struct.unpack('!H', packet[36:38])[0] if len(packet) >= 38 else 0

            # Market data multicast on known ports -> redirect to AF_XDP
            if dst_port in (14310, 14311, 14312):
                return XDP_REDIRECT, "XDP_REDIRECT", \
                    f"Market data multicast {dst_ip}:{dst_port} -> AF_XDP"

            # Unknown multicast -> drop (noise reduction)
            return XDP_DROP, "XDP_DROP", \
                f"Unwanted multicast {dst_ip} dropped at NIC driver"

        # ICMP echo -> bounce back via XDP_TX (latency probe)
        protocol = packet[23]
        if protocol == 1:  # ICMP
            return XDP_TX, "XDP_TX", "ICMP echo bounced back (latency probe)"

        # Everything else -> normal kernel stack
        return XDP_PASS, "XDP_PASS", f"Unicast to {dst_ip}, pass to kernel"

    test_packets = [
        ("Market data feed", build_eth_ip_udp("10.0.1.1", "239.1.2.3", 14310)),
        ("Unwanted multicast", build_eth_ip_udp("10.0.1.1", "239.255.0.1", 5000)),
        ("Normal unicast", build_eth_ip_udp("10.0.1.1", "10.0.2.50", 8080)),
        ("Too-short packet", b'\xff\xff\xff\xff'),
    ]

    # Build an ICMP-like packet
    icmp_pkt = b'\xff\xff\xff\xff\xff\xff'
    icmp_pkt += b'\x00\x11\x22\x33\x44\x55'
    icmp_pkt += struct.pack('!H', 0x0800)
    icmp_pkt += struct.pack('!BBHHHBBH4s4s',
                            0x45, 0, 28, 0, 0, 64, 1, 0,
                            socket.inet_aton("10.0.1.1"),
                            socket.inet_aton("10.0.2.1"))
    icmp_pkt += struct.pack('!BBH', 8, 0, 0)  # Echo request
    test_packets.insert(3, ("ICMP echo request", icmp_pkt))

    for name, pkt in test_packets:
        code, action, reason = xdp_decision(pkt)
        print(f"\n  Packet: {name}")
        print(f"    Size:   {len(pkt)} bytes")
        print(f"    Action: {action} (code={code})")
        print(f"    Reason: {reason}")

    print()


def demo_umem_frame_allocator():
    """
    DEMO 2: UMEM frame address allocator.

    UMEM is divided into fixed-size frames. Addresses circulate through
    the fill/rx/tx/completion rings. This demonstrates the frame management
    logic that an AF_XDP application must implement.
    """
    print("=" * 70)
    print("DEMO 2: UMEM Frame Allocator and Ring Simulation")
    print("=" * 70)

    class UmemAllocator:
        """Manages UMEM frame addresses for AF_XDP rings."""

        def __init__(self, num_frames, frame_size):
            self.frame_size = frame_size
            self.num_frames = num_frames
            # Free list: all frame base addresses
            self.free_frames = list(range(0, num_frames * frame_size, frame_size))
            self.allocated = 0
            self.recycled = 0
            print(f"  UMEM initialized: {num_frames} frames x {frame_size} bytes "
                  f"= {num_frames * frame_size} bytes")
            print(f"  Address range: 0x{0:08x} - "
                  f"0x{(num_frames - 1) * frame_size:08x}")

        def alloc_frame(self):
            """Pop a frame address from free list (for fill ring)."""
            if not self.free_frames:
                return None
            addr = self.free_frames.pop()
            self.allocated += 1
            return addr

        def free_frame(self, addr):
            """Return a frame address to free list (after processing)."""
            if addr % self.frame_size != 0:
                raise ValueError(f"Misaligned frame address: 0x{addr:08x}")
            self.free_frames.append(addr)
            self.recycled += 1

        def stats(self):
            return {
                "total_frames": self.num_frames,
                "free": len(self.free_frames),
                "in_use": self.num_frames - len(self.free_frames),
                "total_allocated": self.allocated,
                "total_recycled": self.recycled,
            }

    class SpscRing:
        """Single-producer/single-consumer ring buffer (simplified)."""

        def __init__(self, name, capacity):
            self.name = name
            self.capacity = capacity
            self.ring = [None] * capacity
            self.producer_idx = 0
            self.consumer_idx = 0
            self.count = 0

        def produce(self, item):
            if self.count >= self.capacity:
                return False
            self.ring[self.producer_idx % self.capacity] = item
            self.producer_idx += 1
            self.count += 1
            return True

        def consume(self):
            if self.count == 0:
                return None
            item = self.ring[self.consumer_idx % self.capacity]
            self.consumer_idx += 1
            self.count -= 1
            return item

        def __len__(self):
            return self.count

    # Create UMEM with 16 frames for demonstration
    umem = UmemAllocator(num_frames=16, frame_size=4096)

    # Create the four AF_XDP rings
    fill_ring = SpscRing("FILL", 8)
    rx_ring = SpscRing("RX", 8)
    tx_ring = SpscRing("TX", 8)
    comp_ring = SpscRing("COMPLETION", 8)

    print("\n  --- RX Path Simulation ---")

    # Step 1: User fills FILL ring with empty buffer addresses
    print("\n  Step 1: User posts 4 frame addresses to FILL ring")
    for i in range(4):
        addr = umem.alloc_frame()
        fill_ring.produce(addr)
        print(f"    FILL ring <- frame addr 0x{addr:08x}")

    # Step 2: Kernel "receives" packets -- moves from FILL to RX
    print("\n  Step 2: Kernel receives packets, posts to RX ring")
    for i in range(3):
        addr = fill_ring.consume()
        if addr is not None:
            # In real AF_XDP, kernel writes packet data at this addr in UMEM
            pkt_len = 64 + i * 100  # simulated packet length
            descriptor = {"addr": addr, "len": pkt_len}
            rx_ring.produce(descriptor)
            print(f"    RX ring <- {{addr: 0x{addr:08x}, len: {pkt_len}}}")

    # Step 3: User processes packets from RX ring
    print("\n  Step 3: User reads RX ring and processes packets")
    while len(rx_ring) > 0:
        desc = rx_ring.consume()
        print(f"    Processing packet at 0x{desc['addr']:08x} "
              f"({desc['len']} bytes)")
        # Recycle frame
        umem.free_frame(desc["addr"])
        print(f"    Recycled frame 0x{desc['addr']:08x} to free list")

    print(f"\n  UMEM stats: {umem.stats()}")

    # TX path
    print("\n  --- TX Path Simulation ---")
    print("\n  Step 4: User prepares TX packets")
    for i in range(2):
        addr = umem.alloc_frame()
        pkt_len = 128 + i * 64
        tx_ring.produce({"addr": addr, "len": pkt_len})
        print(f"    TX ring <- {{addr: 0x{addr:08x}, len: {pkt_len}}}")

    print("\n  Step 5: Kernel transmits, posts to COMPLETION ring")
    while len(tx_ring) > 0:
        desc = tx_ring.consume()
        comp_ring.produce(desc["addr"])
        print(f"    COMPLETION ring <- 0x{desc['addr']:08x} (TX done)")

    print("\n  Step 6: User recycles completed TX frames")
    while len(comp_ring) > 0:
        addr = comp_ring.consume()
        umem.free_frame(addr)
        print(f"    Recycled frame 0x{addr:08x}")

    print(f"\n  Final UMEM stats: {umem.stats()}")
    print()


def demo_xdp_vs_dpdk_latency_model():
    """
    DEMO 3: Comparative latency model for XDP vs DPDK vs kernel stack.

    Models the per-packet processing cost at each stage of the network
    path for all three approaches.
    """
    print("=" * 70)
    print("DEMO 3: Latency Model -- Kernel Stack vs XDP vs DPDK")
    print("=" * 70)

    # Approximate stage latencies in nanoseconds
    stages = {
        "kernel_stack": [
            ("NIC DMA to driver buffer", 100),
            ("Interrupt / NAPI poll", 200),
            ("sk_buff allocation", 300),
            ("Netfilter traversal", 150),
            ("IP routing lookup", 100),
            ("TCP/UDP processing", 200),
            ("Socket buffer copy to user", 400),
            ("Context switch to user", 150),
        ],
        "af_xdp_zerocopy": [
            ("NIC DMA to UMEM (zero-copy)", 100),
            ("XDP eBPF program", 80),
            ("Ring descriptor update", 50),
            ("Userspace poll/wakeup", 200),
        ],
        "af_xdp_copy": [
            ("NIC DMA to driver buffer", 100),
            ("XDP eBPF program", 80),
            ("memcpy to UMEM", 250),
            ("Ring descriptor update", 50),
            ("Userspace poll/wakeup", 200),
        ],
        "dpdk": [
            ("NIC DMA to hugepage mbuf", 100),
            ("PMD poll (no interrupt)", 20),
            ("Descriptor read + prefetch", 30),
        ],
    }

    for path_name, path_stages in stages.items():
        total = sum(ns for _, ns in path_stages)
        print(f"\n  {path_name.upper().replace('_', ' ')} (total: {total} ns)")
        print(f"  {'Stage':<40} {'Latency':>10}")
        print(f"  {'-' * 40} {'-' * 10}")

        cumulative = 0
        for stage, ns in path_stages:
            cumulative += ns
            bar = '#' * (ns // 20)
            print(f"  {stage:<40} {ns:>7} ns  {bar}")
        print(f"  {'TOTAL':<40} {total:>7} ns")

    # Throughput comparison at 100 Gbps
    print("\n  --- Throughput at 100 Gbps (64-byte packets) ---")
    line_rate_pps = 100e9 / (64 + 20) / 8  # ~148.8 Mpps
    print(f"  Line rate: {line_rate_pps / 1e6:.1f} Mpps")

    for path_name, path_stages in stages.items():
        total_ns = sum(ns for _, ns in path_stages)
        max_pps = 1e9 / total_ns  # single core
        cores_needed = line_rate_pps / max_pps
        print(f"  {path_name:<25} {max_pps / 1e6:>6.1f} Mpps/core  "
              f"(~{cores_needed:.0f} cores for line rate)")

    print()


def demo_xsk_socket_creation():
    """
    DEMO 4: AF_XDP socket creation sequence.

    Demonstrates the exact system call sequence needed to create an AF_XDP
    socket, register UMEM, and configure rings. We show the logic even on
    systems where AF_XDP may not be available.
    """
    print("=" * 70)
    print("DEMO 4: AF_XDP Socket Creation Sequence")
    print("=" * 70)

    steps = [
        {
            "step": 1,
            "name": "Create AF_XDP socket",
            "call": "socket(AF_XDP, SOCK_RAW, 0)",
            "detail": "Creates an unbound AF_XDP socket. AF_XDP = 44.",
        },
        {
            "step": 2,
            "name": "Allocate UMEM region",
            "call": "mmap(NULL, size, PROT_READ|PROT_WRITE, "
                    "MAP_PRIVATE|MAP_ANONYMOUS, -1, 0)",
            "detail": f"Allocate {UMEM_SIZE // 1024 // 1024} MB contiguous "
                      f"region ({UMEM_NUM_FRAMES} frames x {UMEM_FRAME_SIZE} bytes).",
        },
        {
            "step": 3,
            "name": "Register UMEM",
            "call": "setsockopt(fd, SOL_XDP, XDP_UMEM_REG, &umem_reg, ...)",
            "detail": "Tell kernel about UMEM: base address, size, frame size, "
                      "headroom. Kernel validates alignment.",
        },
        {
            "step": 4,
            "name": "Configure FILL ring size",
            "call": "setsockopt(fd, SOL_XDP, XDP_UMEM_FILL_RING, &size, ...)",
            "detail": f"Ring size must be power of 2. Using {RING_SIZE}.",
        },
        {
            "step": 5,
            "name": "Configure COMPLETION ring size",
            "call": "setsockopt(fd, SOL_XDP, XDP_UMEM_COMPLETION_RING, &size, ...)",
            "detail": f"Same size as fill ring: {RING_SIZE}.",
        },
        {
            "step": 6,
            "name": "Configure RX ring size",
            "call": "setsockopt(fd, SOL_XDP, XDP_RX_RING, &size, ...)",
            "detail": f"Size: {RING_SIZE}. Only needed if receiving.",
        },
        {
            "step": 7,
            "name": "Configure TX ring size",
            "call": "setsockopt(fd, SOL_XDP, XDP_TX_RING, &size, ...)",
            "detail": f"Size: {RING_SIZE}. Only needed if transmitting.",
        },
        {
            "step": 8,
            "name": "Get mmap offsets",
            "call": "getsockopt(fd, SOL_XDP, XDP_MMAP_OFFSETS, &offsets, ...)",
            "detail": "Kernel returns offsets for mmap'ing each ring into userspace.",
        },
        {
            "step": 9,
            "name": "mmap each ring",
            "call": "mmap(NULL, size, PROT_READ|PROT_WRITE, MAP_SHARED|MAP_POPULATE, "
                    "fd, offset)",
            "detail": "Map fill, rx, tx, completion rings into process address space.",
        },
        {
            "step": 10,
            "name": "Bind to NIC queue",
            "call": "bind(fd, {family=AF_XDP, ifindex, queue_id, flags}, ...)",
            "detail": "Bind socket to specific NIC + queue. Flags: "
                      "XDP_ZEROCOPY or XDP_COPY.",
        },
        {
            "step": 11,
            "name": "Populate FILL ring",
            "call": "Write frame addresses to fill ring",
            "detail": "Post initial batch of UMEM frame addresses so kernel can "
                      "receive packets.",
        },
        {
            "step": 12,
            "name": "Enter poll loop",
            "call": "poll(fd, POLLIN) or busy-poll",
            "detail": "Busy-poll for lowest latency (HFT), or epoll for efficiency.",
        },
    ]

    for s in steps:
        print(f"\n  Step {s['step']:2d}: {s['name']}")
        print(f"          Call:   {s['call']}")
        print(f"          Detail: {s['detail']}")

    # Attempt actual socket creation (Linux only, may require root)
    print("\n  --- Attempting actual AF_XDP socket creation ---")
    try:
        fd = socket.socket(AF_XDP, socket.SOCK_RAW, 0)
        print(f"  SUCCESS: AF_XDP socket created, fd={fd.fileno()}")
        fd.close()
        print("  Socket closed.")
    except OSError as e:
        if e.errno == errno.EAFNOSUPPORT:
            print(f"  AF_XDP not supported on this system (errno={e.errno})")
            print("  This is expected on non-Linux or older kernels.")
        elif e.errno == errno.EPERM:
            print(f"  Permission denied (errno={e.errno})")
            print("  AF_XDP typically requires CAP_NET_ADMIN or root.")
        else:
            print(f"  Socket creation failed: {e}")
    except Exception as e:
        print(f"  Not available on this platform: {e}")

    print()


def demo_ebpf_xdp_program_structure():
    """
    DEMO 5: eBPF XDP program analysis and bytecode structure.

    Shows the structure of an XDP eBPF program, its sections, maps,
    and how it interacts with AF_XDP via XSKMAP.
    """
    print("=" * 70)
    print("DEMO 5: eBPF XDP Program Structure and Maps")
    print("=" * 70)

    # Simulate eBPF program sections
    program = {
        "name": "xdp_market_data_filter",
        "license": "GPL",
        "sections": [
            {
                "name": "xdp/filter",
                "type": "BPF_PROG_TYPE_XDP",
                "insn_count": 47,
                "description": "Main XDP entry point -- classifies packets",
            },
        ],
        "maps": [
            {
                "name": "xsks_map",
                "type": "BPF_MAP_TYPE_XSKMAP",
                "key_size": 4,
                "value_size": 4,
                "max_entries": 64,
                "description": "Maps RX queue index -> AF_XDP socket fd",
            },
            {
                "name": "stats_map",
                "type": "BPF_MAP_TYPE_PERCPU_ARRAY",
                "key_size": 4,
                "value_size": 8,
                "max_entries": 5,
                "description": "Per-CPU packet counters for each XDP action",
            },
            {
                "name": "mcast_filter",
                "type": "BPF_MAP_TYPE_HASH",
                "key_size": 8,
                "value_size": 1,
                "max_entries": 256,
                "description": "Multicast group+port -> allow/deny lookup",
            },
        ],
        "helpers_used": [
            "bpf_redirect_map",
            "bpf_xdp_adjust_head",
            "bpf_ktime_get_ns",
        ],
    }

    print(f"\n  Program: {program['name']}")
    print(f"  License: {program['license']}")

    print(f"\n  Sections ({len(program['sections'])}):")
    for sec in program["sections"]:
        print(f"    [{sec['name']}]")
        print(f"      Type:         {sec['type']}")
        print(f"      Instructions: {sec['insn_count']}")
        print(f"      Description:  {sec['description']}")

    print(f"\n  BPF Maps ({len(program['maps'])}):")
    for m in program["maps"]:
        print(f"    {m['name']}:")
        print(f"      Type:        {m['type']}")
        print(f"      Key size:    {m['key_size']} bytes")
        print(f"      Value size:  {m['value_size']} bytes")
        print(f"      Max entries: {m['max_entries']}")
        print(f"      Purpose:     {m['description']}")

    print(f"\n  BPF Helpers Used ({len(program['helpers_used'])}):")
    helper_docs = {
        "bpf_redirect_map": "Redirect packet to entry in XSKMAP/DEVMAP",
        "bpf_xdp_adjust_head": "Move packet data pointer (add/remove headers)",
        "bpf_ktime_get_ns": "Read kernel monotonic clock (for timestamping)",
    }
    for h in program["helpers_used"]:
        print(f"    {h}:")
        print(f"      {helper_docs.get(h, 'No description')}")

    # Simulate XDP program decision flow
    print("\n  --- Simulated XDP Program Flow ---")
    print("""
    Packet arrives at NIC
         |
         v
    [Parse Ethernet header]
         |
         +-- Non-IPv4? --> XDP_PASS (let kernel handle ARP, IPv6, etc.)
         |
         v
    [Parse IP header]
         |
         +-- Multicast (224.0.0.0/4)?
         |       |
         |       v
         |   [Lookup in mcast_filter map]
         |       |
         |       +-- Found? --> bpf_redirect_map(xsks_map, queue_id)
         |       |               returns XDP_REDIRECT
         |       +-- Not found? --> XDP_DROP (unwanted multicast)
         |
         +-- ICMP? --> XDP_TX (bounce for latency probe)
         |
         +-- Otherwise --> XDP_PASS (normal kernel path)
         |
         v
    [Update stats_map counter for chosen action]
    """)

    # Show XSKMAP population
    print("  --- XSKMAP Population (maps queue -> AF_XDP socket) ---")
    print(f"  {'Queue ID':<12} {'Socket FD':<12} {'CPU Affinity':<15}")
    print(f"  {'-' * 12} {'-' * 12} {'-' * 15}")
    for q in range(4):
        fd = 10 + q  # simulated fd
        cpu = q * 2  # even CPUs
        print(f"  {q:<12} {fd:<12} CPU {cpu}")

    print()


# ---------------------------------------------------------------------------
#  KEY TAKEAWAYS
# ---------------------------------------------------------------------------

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS -- DAY 67: XDP AND AF_XDP
================================================================================

1. XDP runs eBPF programs INSIDE the NIC driver, before sk_buff allocation,
   saving ~200-400 ns per packet compared to the normal kernel path.

2. Five XDP actions: XDP_PASS (kernel), XDP_DROP (fastest filter), XDP_TX
   (hairpin), XDP_REDIRECT (AF_XDP/other NIC), XDP_ABORTED (error).

3. AF_XDP uses four SPSC rings (FILL, RX, TX, COMPLETION) over shared
   UMEM memory to deliver packets to userspace with zero or one copy.

4. Zero-copy AF_XDP requires NIC driver support but eliminates all memcpy
   operations -- NIC DMA writes directly into UMEM frames (~1-2 us total).

5. For HFT: XDP is ideal for line-rate multicast filtering and steering.
   AF_XDP provides 1-3 us packet delivery while keeping kernel networking
   for management. DPDK still wins for sub-microsecond requirements.

6. eBPF programs can be atomically swapped at runtime -- no process restart
   needed to update filtering logic, unlike DPDK applications.
================================================================================
"""

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <linux/if_xdp.h>
#include <bpf/xsk.h>
#include <sys/mman.h>

// AF_XDP socket setup -- replaces Python's XSK simulation.
// Uses libbpf's xsk helper functions for socket creation.

#define NUM_FRAMES  4096
#define FRAME_SIZE  XSK_UMEM__DEFAULT_FRAME_SIZE  // 4096

// 1. Allocate UMEM (shared memory region for packet DMA)
void* umem_area = mmap(NULL, NUM_FRAMES * FRAME_SIZE,
                       PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB, -1, 0);

// 2. Create UMEM object
struct xsk_umem_config cfg = {
    .fill_size      = XSK_RING_PROD__DEFAULT_NUM_DESCS,
    .comp_size      = XSK_RING_CONS__DEFAULT_NUM_DESCS,
    .frame_size     = FRAME_SIZE,
    .frame_headroom = 0,
    .flags          = 0
};
struct xsk_umem* umem;
struct xsk_ring_prod fill_ring;
struct xsk_ring_cons comp_ring;
xsk_umem__create(&umem, umem_area, NUM_FRAMES * FRAME_SIZE,
                 &fill_ring, &comp_ring, &cfg);

// 3. Create XSK socket bound to interface + queue
struct xsk_socket_config xsk_cfg = {
    .rx_size = XSK_RING_CONS__DEFAULT_NUM_DESCS,
    .tx_size = XSK_RING_PROD__DEFAULT_NUM_DESCS,
    .bind_flags = XDP_ZEROCOPY,  // zero-copy mode (NIC must support)
};
struct xsk_socket* xsk;
struct xsk_ring_cons rx_ring;
struct xsk_ring_prod tx_ring;
xsk_socket__create(&xsk, "eth0", 0 /* queue */,
                   umem, &rx_ring, &tx_ring, &xsk_cfg);

// 4. Receive loop: poll RX ring for packets
// uint32_t idx;
// unsigned int rcvd = xsk_ring_cons__peek(&rx_ring, BATCH, &idx);
// for (int i = 0; i < rcvd; i++) {
//     uint64_t addr = *xsk_ring_cons__rx_desc(&rx_ring, idx + i)->addr;
//     char* pkt = xsk_umem__get_data(umem_area, addr);
//     // parse pkt...
// }
// xsk_ring_cons__release(&rx_ring, rcvd);

// KEY: NIC DMAs directly into UMEM frames -- zero copy to userspace.
// Four SPSC rings (FILL, RX, TX, COMPLETION) coordinate the handoff.
"""

if __name__ == "__main__":
    demo_xdp_action_simulator()
    demo_umem_frame_allocator()
    demo_xdp_vs_dpdk_latency_model()
    demo_xsk_socket_creation()
    demo_ebpf_xdp_program_structure()
    print(KEY_TAKEAWAYS)
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs — AF_XDP: UMEM, the FILL/RX/TX/COMPLETION rings,
#   bind flags, and zero-copy vs copy mode —
#   https://docs.kernel.org/networking/af_xdp.html
# - xdp-project — hands-on XDP tutorial: writing/loading eBPF XDP
#   programs and redirecting to AF_XDP sockets via XSKMAP —
#   https://github.com/xdp-project/xdp-tutorial
# - Cilium — BPF and XDP reference guide: the XDP driver hook, program
#   types, maps, and the verifier —
#   https://docs.cilium.io/en/stable/bpf/
# =============================================================================
