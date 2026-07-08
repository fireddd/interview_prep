"""
Bonus 07: XDP Deep Dive (eXpress Data Path)
============================================

XDP is the fastest programmable packet processing framework in the Linux
kernel. It runs eBPF programs at the earliest point in the network stack --
inside the NIC driver's receive path, BEFORE the kernel allocates an sk_buff
structure. This means zero memory allocation, zero context switches, and
packet decisions made in nanoseconds rather than microseconds.

For HFT firms, XDP provides a middle ground between the full kernel stack
(too slow) and DPDK (too invasive). XDP lets you filter, redirect, or
modify packets at line rate while keeping the rest of the kernel networking
stack intact for non-critical traffic.

Topics Covered:
    1. XDP overview and architecture
    2. XDP actions (PASS, DROP, TX, REDIRECT, ABORTED)
    3. XDP modes (native, generic, offloaded)
    4. AF_XDP zero-copy packet delivery with UMEM ring buffers
    5. XDP vs DPDK comparison for HFT workloads
    6. BPF maps for XDP state management

=============================================================================
SECTION 1: XDP Overview
=============================================================================

XDP (eXpress Data Path) attaches an eBPF program to the NIC driver's
receive hook. When a packet arrives, the XDP program runs BEFORE any
kernel data structures are allocated:

    No sk_buff allocation (saves ~300 ns per packet)
    No socket buffer management
    No protocol stack traversal for dropped/redirected packets
    Decision made at driver level = earliest possible point

Complete Packet Path with XDP Hook:

    ┌─────────────┐
    │   Network   │
    │   (wire)    │
    └──────┬──────┘
           │ packet arrives
           ▼
    ┌─────────────┐
    │     NIC     │    Hardware receives frame
    │  (hardware) │    DMA into ring buffer
    └──────┬──────┘
           │ DMA complete, driver interrupt
           ▼
    ┌─────────────────────────────────────────────────────┐
    │              NIC DRIVER (receive path)               │
    │                                                      │
    │    ┌──────────────────────────────────────────┐      │
    │    │         ★ XDP HOOK POINT ★                │      │
    │    │    eBPF program runs HERE on raw packet   │      │
    │    │    (before sk_buff allocation)             │      │
    │    └──────┬───────┬───────┬───────┬──────┬────┘      │
    │           │       │       │       │      │           │
    │      XDP_DROP  XDP_TX  XDP_PASS  │  XDP_ABORTED    │
    │        │       │       │     XDP_REDIRECT  │        │
    │        ▼       ▼       │         │         ▼        │
    │     discard  bounce    │         │     drop+trace   │
    │     (done)   back out  │         │     (error)      │
    │             same NIC   │         ▼                   │
    │             (done)     │    ┌──────────┐             │
    │                        │    │ AF_XDP   │             │
    │                        │    │ socket / │             │
    │                        │    │ other NIC│             │
    │                        │    └──────────┘             │
    └────────────────────────┼────────────────────────────┘
                             │ XDP_PASS only
                             ▼
    ┌──────────────────────────────────────────────────────┐
    │  Normal Kernel Network Stack                          │
    │  sk_buff allocation -> protocol processing ->         │
    │  socket delivery -> userspace copy                    │
    └──────────────────────────────────────────────────────┘

=============================================================================
SECTION 2: XDP Actions
=============================================================================

Every XDP program returns one of five actions:

    XDP_PASS     = 2   Let packet continue to normal kernel stack
                       sk_buff is allocated AFTER this point
                       Use for: traffic you want processed normally

    XDP_DROP     = 1   Drop packet immediately at driver level
                       10-20x faster than iptables DROP
                       Use for: DDoS mitigation, unwanted multicast

    XDP_TX       = 3   Bounce packet back out the SAME NIC
                       "Hairpin" mode -- useful for load balancers
                       Packet can be modified before TX
                       Use for: L4 load balancing, packet reflection

    XDP_REDIRECT = 4   Send packet to another destination:
                       - Different NIC (cross-NIC forwarding)
                       - Different CPU (RSS steering)
                       - AF_XDP socket (kernel bypass to userspace)
                       Use for: smart forwarding, AF_XDP fast path

    XDP_ABORTED  = 0   Error case -- drop packet + generate trace event
                       Should never be returned intentionally
                       Used for debugging XDP program failures

=============================================================================
SECTION 3: XDP Modes
=============================================================================

    ┌───────────────┬────────────────┬────────────────┬─────────────────┐
    │               │    Native      │    Generic     │    Offloaded    │
    │               │   (Driver)     │    (SKB)       │   (Hardware)    │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ Runs where    │ NIC driver     │ After sk_buff  │ On NIC itself   │
    │               │ (pre-skb)      │ allocation     │ (SmartNIC)      │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ Performance   │ ~24 Mpps       │ ~5 Mpps        │ ~40+ Mpps       │
    │ (single core) │ (best SW)      │ (slower)       │ (best overall)  │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ NIC support   │ Requires       │ Any NIC        │ Netronome,      │
    │               │ driver patch   │ (fallback)     │ Mellanox        │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ Zero-copy     │ Yes            │ No             │ Yes             │
    │ AF_XDP        │                │ (copy mode)    │                 │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ CPU cost      │ Low            │ Medium         │ None (offload)  │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ Attach flag   │ XDP_FLAGS_DRV  │ XDP_FLAGS_SKB  │ XDP_FLAGS_HW    │
    ├───────────────┼────────────────┼────────────────┼─────────────────┤
    │ HFT use       │ Primary choice │ Dev/test only  │ Ideal but       │
    │               │ for production │                │ limited HW      │
    └───────────────┴────────────────┴────────────────┴─────────────────┘

    Native mode: eBPF program runs in driver NAPI poll loop, before any
    sk_buff allocation. Best software-only performance.

    Generic mode: kernel creates sk_buff first, THEN runs XDP program.
    Defeats the purpose (no allocation savings) but works everywhere.
    Useful for development and testing.

    Offloaded mode: eBPF program is JIT-compiled to NIC hardware
    instructions. Packet never touches the CPU for DROP/TX decisions.
    Only available on SmartNICs (Netronome Agilio, some Mellanox).

=============================================================================
SECTION 4: AF_XDP -- Zero-Copy Packet Delivery
=============================================================================

AF_XDP delivers packets from the XDP hook directly to userspace via shared
memory (UMEM) and ring buffers -- no kernel copies needed.

    ┌────────────────────────────────────────────────────────────┐
    │                      USERSPACE                             │
    │                                                            │
    │   ┌──────────────┐    ┌──────────────────────────────┐    │
    │   │  Application │    │     UMEM (shared memory)      │    │
    │   │   (trading   │◄──►│  ┌──────┬──────┬──────┬────┐ │    │
    │   │    engine)   │    │  │frame │frame │frame │... │ │    │
    │   └──────┬───────┘    │  │  0   │  1   │  2   │    │ │    │
    │          │            │  └──────┴──────┴──────┴────┘ │    │
    │          ▼            └──────────────────────────────┘    │
    │   ┌────────────────────────────────────────────────┐      │
    │   │              Ring Buffers                       │      │
    │   │                                                │      │
    │   │  Fill Ring ──────────►  (user -> kernel)        │      │
    │   │  "empty frames for you to fill"                │      │
    │   │                                                │      │
    │   │  RX Ring ◄────────────  (kernel -> user)        │      │
    │   │  "these frames have packets now"               │      │
    │   │                                                │      │
    │   │  TX Ring ──────────►  (user -> kernel)          │      │
    │   │  "transmit these frames please"                │      │
    │   │                                                │      │
    │   │  Completion Ring ◄──  (kernel -> user)          │      │
    │   │  "TX done, reuse these frames"                 │      │
    │   └──────────┬────────────────────┬────────────────┘      │
    └──────────────┼────────────────────┼────────────────────────┘
    ───────────────┼────────────────────┼────────────────────────
    ┌──────────────┼────────────────────┼────────────────────────┐
    │  KERNEL      ▼                    ▼                        │
    │   ┌────────────────────────────────────────────────┐       │
    │   │  XDP Program (eBPF)                            │       │
    │   │  if (should_bypass) return XDP_REDIRECT;       │       │
    │   │  else return XDP_PASS;                         │       │
    │   └───────────────────┬────────────────────────────┘       │
    │                       │                                    │
    │   ┌───────────────────▼────────────────────────────┐       │
    │   │                NIC Driver                       │       │
    │   └───────────────────┬────────────────────────────┘       │
    └───────────────────────┼────────────────────────────────────┘
                     ┌──────▼──────┐
                     │     NIC     │
                     └─────────────┘

    Frame lifecycle (RX path):
    1. Userspace pushes empty frame addresses to Fill Ring
    2. Kernel (via XDP REDIRECT) fills frames via DMA, pushes to RX Ring
    3. Userspace reads from RX Ring, processes packet data from UMEM
    4. Userspace recycles frame address back to Fill Ring

    Frame lifecycle (TX path):
    1. Userspace writes packet data into UMEM frame
    2. Userspace pushes frame descriptor to TX Ring
    3. Kernel transmits, pushes frame address to Completion Ring
    4. Userspace reclaims frame from Completion Ring

=============================================================================
SECTION 5: XDP vs DPDK
=============================================================================

    ┌─────────────────┬───────────────────┬───────────────────────┐
    │                 │       XDP         │        DPDK           │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Bypass level    │ Partial (XDP      │ Full (NIC unbound     │
    │                 │ hook in driver)   │ from kernel driver)   │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Latency (typ.)  │ 2-5 us            │ 1-2 us                │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Throughput      │ ~24 Mpps/core     │ ~40 Mpps/core         │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Kernel tools    │ Yes (tcpdump, tc) │ No (NIC invisible     │
    │                 │ still work        │ to kernel)            │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Dedicated cores │ No (can share)    │ Yes (poll-mode        │
    │                 │                   │ drivers burn cores)   │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Deployment      │ Just load eBPF    │ Rebuild app against   │
    │                 │ program           │ DPDK libraries        │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Coexistence     │ Other apps share  │ NIC dedicated to      │
    │                 │ the NIC normally  │ DPDK application      │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ Program model   │ eBPF (restricted, │ C/C++ (full language, │
    │                 │ verified safe)    │ no restrictions)      │
    ├─────────────────┼───────────────────┼───────────────────────┤
    │ HFT best for    │ Selective fast    │ Dedicated market data │
    │                 │ path + normal net │ feed handlers         │
    └─────────────────┴───────────────────┴───────────────────────┘

    XDP wins when:
    - You need kernel networking alongside bypass (e.g., SSH, monitoring)
    - You want selective fast-path for specific traffic only
    - Lighter deployment (no rebuild, no dedicated cores)
    - You need kernel observability tools (tcpdump, BPF tracing)

    DPDK wins when:
    - Absolute lowest latency is required (sub-2 us)
    - Full NIC control (custom RSS, flow director, timestamping)
    - Mature ecosystem for packet processing (Mellanox, Intel NICs)
    - You can dedicate cores and NICs to the application

=============================================================================
SECTION 6: BPF Maps for XDP State
=============================================================================

XDP programs (eBPF) use BPF maps to maintain state across packets:

    BPF_MAP_TYPE_PERCPU_ARRAY   Per-CPU counters (no locking needed)
                                Use for: packet/byte counters per action
                                Each CPU has its own copy of the array

    BPF_MAP_TYPE_HASH           General hash table
                                Use for: flow tracking (5-tuple -> state)
                                Supports arbitrary key/value sizes

    BPF_MAP_TYPE_LRU_HASH       Hash with automatic LRU eviction
                                Use for: connection tables, rate limiting
                                Bounded memory, oldest entries evicted

    BPF_MAP_TYPE_XSKMAP         Maps queue_id -> AF_XDP socket
                                Use for: XDP_REDIRECT to AF_XDP sockets
                                Multiple sockets on different queues

    BPF_MAP_TYPE_DEVMAP         Maps index -> network device
                                Use for: XDP_REDIRECT to other NICs
                                Cross-NIC forwarding at XDP speed

INTERVIEW QUESTIONS & ANSWERS
==============================

Q1: Compare XDP and DPDK for market data processing in an HFT system.
A1: XDP is lighter weight -- it runs eBPF programs at the NIC driver level
    to filter/redirect specific market data feeds to AF_XDP sockets, while
    letting all other traffic (admin, logging, monitoring) use the normal
    kernel stack. DPDK provides full kernel bypass with lower raw latency
    (1-2 us vs 2-5 us) but requires dedicated CPU cores for poll-mode
    drivers and the NIC becomes invisible to kernel tools like tcpdump.
    For a pure market data feed handler where every nanosecond matters,
    DPDK wins. For a system that needs selective fast-path alongside normal
    networking, XDP is the better architectural choice.

Q2: How does AF_XDP achieve zero-copy packet delivery to userspace?
A2: AF_XDP uses UMEM -- a contiguous memory region shared between kernel
    and userspace (same physical pages mapped into both address spaces).
    The NIC's DMA engine writes packets directly into UMEM frames. Four
    ring buffers exchange frame descriptors (addresses), not packet data:
    Fill Ring (user provides empty frames), RX Ring (kernel signals filled
    frames), TX Ring (user submits outgoing frames), Completion Ring
    (kernel returns sent frames). Since only addresses move through rings,
    the actual packet data is never copied -- it is read in place from
    the shared UMEM.

Q3: When would you choose XDP over DPDK for a trading system?
A3: Choose XDP when: (1) you need to maintain normal kernel networking
    alongside the fast path -- SSH access, monitoring agents, and system
    tools must continue working; (2) you want selective bypass -- only
    specific multicast groups or instrument feeds get the fast path;
    (3) lighter deployment -- loading an eBPF program is simpler than
    rebuilding against DPDK libraries; (4) you cannot dedicate entire
    CPU cores to poll-mode drivers. XDP gives roughly 80% of DPDK
    performance at 30% of the operational complexity.

Q4: What are the limitations of XDP?
A4: XDP programs are eBPF, which means: (1) limited program size -- the
    verifier enforces a maximum instruction count (1 million on modern
    kernels); (2) restricted helper functions -- only a subset of kernel
    helpers are available; (3) no unbounded loops (older kernels <5.3
    had no loop support at all; newer kernels allow bounded loops);
    (4) single packet at a time -- XDP processes one packet per
    invocation, cannot batch or coalesce; (5) limited header access --
    program must manually parse headers (no kernel protocol dissection);
    (6) not all drivers support native XDP -- must fall back to generic
    (slower) mode on unsupported hardware.

Q5: How do BPF maps enable stateful XDP packet processing?
A5: BPF maps persist across XDP program invocations, allowing state to
    be maintained across packets. Per-CPU arrays provide lock-free counters
    (each CPU has its own copy). Hash maps enable flow tracking by mapping
    5-tuples to connection state. LRU hash maps provide bounded connection
    tables with automatic eviction. XSKMAP maps NIC queue IDs to AF_XDP
    sockets for XDP_REDIRECT. Userspace can also read/write these maps,
    enabling configuration changes and statistics collection without
    reloading the XDP program.

KEY TAKEAWAYS FOR HFT
======================
- XDP processes packets at the NIC driver level, BEFORE sk_buff allocation
- XDP_DROP is 10-20x faster than iptables for filtering unwanted traffic
- AF_XDP provides zero-copy delivery via shared UMEM + ring buffers
- XDP coexists with kernel networking -- selective fast path only
- DPDK has lower absolute latency but requires dedicated cores and NICs
- BPF maps enable stateful per-flow processing without kernel locks
- Native XDP mode is required for production HFT (generic is too slow)
- XDP is ideal for filtering market data feeds to specific instruments
"""

import time
import struct
import random
import hashlib
import threading
from collections import deque, defaultdict

# =============================================================================
# Demo 1: XDP Packet Processing Pipeline with Action Decisions
# =============================================================================

def demo_1_xdp_packet_pipeline():
    """Simulate the XDP packet processing pipeline.

    Shows how an XDP program inspects raw packet headers and returns
    one of five actions. Demonstrates the decision logic a real XDP
    program uses to route market data traffic.
    """

    # XDP action codes
    XDP_ABORTED  = 0
    XDP_DROP     = 1
    XDP_PASS     = 2
    XDP_TX       = 3
    XDP_REDIRECT = 4

    ACTION_NAMES = {
        XDP_ABORTED: "XDP_ABORTED",
        XDP_DROP: "XDP_DROP",
        XDP_PASS: "XDP_PASS",
        XDP_TX: "XDP_TX",
        XDP_REDIRECT: "XDP_REDIRECT",
    }

    # Simulated packet headers
    class PacketHeader:
        def __init__(self, src_ip, dst_ip, proto, dst_port, payload_type):
            self.src_ip = src_ip
            self.dst_ip = dst_ip
            self.proto = proto          # "TCP" or "UDP"
            self.dst_port = dst_port
            self.payload_type = payload_type  # "market_data", "order", "admin", etc.
            self.size = random.randint(64, 1500)

        def __repr__(self):
            return (f"{self.src_ip} -> {self.dst_ip}:{self.dst_port} "
                    f"({self.proto}) [{self.payload_type}]")

    # XDP program: decides action based on packet inspection
    def xdp_program(pkt):
        """Simulate an XDP eBPF program that classifies packets.

        Real XDP programs parse raw ethernet/IP/UDP headers via
        direct memory access into the packet buffer.
        """
        # Market data on multicast -> redirect to AF_XDP socket
        if pkt.proto == "UDP" and pkt.dst_port == 9000 and pkt.payload_type == "market_data":
            return XDP_REDIRECT

        # Order acknowledgments on specific port -> redirect
        if pkt.proto == "TCP" and pkt.dst_port == 9100 and pkt.payload_type == "order_ack":
            return XDP_REDIRECT

        # Known bad source -> drop immediately
        if pkt.src_ip.startswith("10.99."):
            return XDP_DROP

        # Heartbeat reflection -> bounce back (TX)
        if pkt.proto == "UDP" and pkt.dst_port == 9999 and pkt.payload_type == "heartbeat":
            return XDP_TX

        # Everything else -> pass to normal kernel stack
        return XDP_PASS

    # Generate test traffic
    test_packets = [
        PacketHeader("10.0.1.1", "239.1.1.1", "UDP", 9000, "market_data"),
        PacketHeader("10.0.1.1", "239.1.1.2", "UDP", 9000, "market_data"),
        PacketHeader("10.0.2.1", "10.0.3.1", "TCP", 9100, "order_ack"),
        PacketHeader("10.99.1.1", "10.0.3.1", "TCP", 80, "unknown"),
        PacketHeader("10.99.2.5", "10.0.3.1", "UDP", 443, "probe"),
        PacketHeader("10.0.1.1", "10.0.3.1", "UDP", 9999, "heartbeat"),
        PacketHeader("10.0.5.1", "10.0.3.1", "TCP", 22, "ssh"),
        PacketHeader("10.0.1.1", "239.1.1.3", "UDP", 9000, "market_data"),
        PacketHeader("10.0.4.1", "10.0.3.1", "TCP", 8080, "admin"),
        PacketHeader("10.0.1.1", "10.0.3.1", "TCP", 9100, "order_ack"),
    ]

    # Action counters (like BPF per-CPU array in real XDP)
    action_counts = defaultdict(int)
    action_bytes = defaultdict(int)

    print("  === XDP Packet Processing Pipeline ===")
    print()
    print(f"  {'Packet':<50} {'Action':<15} {'Reason'}")
    print(f"  {'-'*80}")

    reasons = {
        XDP_REDIRECT: "fast-path to AF_XDP",
        XDP_DROP: "blocked source",
        XDP_TX: "hairpin reflection",
        XDP_PASS: "normal kernel stack",
        XDP_ABORTED: "error",
    }

    for pkt in test_packets:
        action = xdp_program(pkt)
        action_counts[action] += 1
        action_bytes[action] += pkt.size
        print(f"  {str(pkt):<50} {ACTION_NAMES[action]:<15} {reasons[action]}")

    print()
    print("  Action summary:")
    print(f"  {'Action':<15} {'Packets':>8} {'Bytes':>10}")
    print(f"  {'-'*35}")
    for action in sorted(action_counts.keys()):
        print(f"  {ACTION_NAMES[action]:<15} {action_counts[action]:>8} "
              f"{action_bytes[action]:>10}")

    total = sum(action_counts.values())
    bypassed = action_counts[XDP_REDIRECT] + action_counts[XDP_DROP] + action_counts[XDP_TX]
    print()
    print(f"  Packets bypassing kernel stack: {bypassed}/{total} "
          f"({100*bypassed/total:.0f}%)")
    print("  Only XDP_PASS packets incur sk_buff allocation cost!")


# =============================================================================
# Demo 2: XDP Firewall Rule Engine (Packet Filtering)
# =============================================================================

def demo_2_xdp_firewall():
    """Simulate an XDP-based packet filter (firewall rule engine).

    Demonstrates how XDP can replace iptables with 10-20x better
    performance for DROP rules. Rules are checked in priority order.
    """

    class FirewallRule:
        def __init__(self, priority, src_net=None, dst_port=None,
                     proto=None, action="DROP", name=""):
            self.priority = priority
            self.src_net = src_net       # "10.99." prefix match
            self.dst_port = dst_port
            self.proto = proto
            self.action = action
            self.name = name
            self.hit_count = 0

        def matches(self, src_ip, dst_port, proto):
            if self.src_net and not src_ip.startswith(self.src_net):
                return False
            if self.dst_port is not None and dst_port != self.dst_port:
                return False
            if self.proto and proto != self.proto:
                return False
            return True

    # Define firewall rules (like BPF map entries in real XDP)
    rules = [
        FirewallRule(1, src_net="10.99.", action="DROP",
                     name="block_suspicious_subnet"),
        FirewallRule(2, dst_port=22, proto="TCP", action="PASS",
                     name="allow_ssh"),
        FirewallRule(3, dst_port=9000, proto="UDP", action="REDIRECT",
                     name="market_data_fast_path"),
        FirewallRule(4, dst_port=9100, proto="TCP", action="REDIRECT",
                     name="order_ack_fast_path"),
        FirewallRule(5, dst_port=80, proto="TCP", action="DROP",
                     name="block_http"),
        FirewallRule(10, action="PASS",
                     name="default_allow"),
    ]

    # Generate random traffic
    random.seed(42)
    traffic = []
    subnets = ["10.0.1.", "10.0.2.", "10.0.3.", "10.99.", "10.99."]
    protocols = ["TCP", "UDP"]
    ports = [22, 80, 443, 9000, 9100, 8080, 3306]

    for _ in range(1000):
        src = random.choice(subnets) + str(random.randint(1, 254))
        dst_port = random.choice(ports)
        proto = random.choice(protocols)
        traffic.append((src, dst_port, proto))

    # Process traffic through firewall
    action_stats = defaultdict(int)
    start = time.perf_counter()

    for src_ip, dst_port, proto in traffic:
        for rule in sorted(rules, key=lambda r: r.priority):
            if rule.matches(src_ip, dst_port, proto):
                rule.hit_count += 1
                action_stats[rule.action] += 1
                break

    elapsed = time.perf_counter() - start

    print("  === XDP Firewall Rule Engine ===")
    print()
    print(f"  Processed {len(traffic)} packets in {elapsed*1e6:.0f} us")
    print()

    print("  Rule hit statistics:")
    print(f"  {'Priority':>8} {'Rule Name':<30} {'Action':<10} {'Hits':>6}")
    print(f"  {'-'*58}")
    for rule in sorted(rules, key=lambda r: r.priority):
        print(f"  {rule.priority:>8} {rule.name:<30} {rule.action:<10} "
              f"{rule.hit_count:>6}")

    print()
    print("  Action distribution:")
    for action, count in sorted(action_stats.items()):
        pct = 100 * count / len(traffic)
        bar = "#" * int(pct / 2)
        print(f"    {action:<10} {count:>5} ({pct:>5.1f}%) {bar}")

    # Compare with iptables latency estimates
    xdp_ns_per_pkt = 50     # ~50 ns for XDP DROP
    iptables_ns_per_pkt = 800  # ~800 ns for iptables DROP
    dropped = action_stats.get("DROP", 0)

    print()
    print("  Latency comparison (DROP packets only):")
    print(f"    XDP DROP:     {dropped * xdp_ns_per_pkt:>8} ns total "
          f"({xdp_ns_per_pkt} ns/pkt)")
    print(f"    iptables DROP: {dropped * iptables_ns_per_pkt:>8} ns total "
          f"({iptables_ns_per_pkt} ns/pkt)")
    print(f"    XDP advantage: {iptables_ns_per_pkt / xdp_ns_per_pkt:.0f}x faster")


# =============================================================================
# Demo 3: AF_XDP Ring Buffer Operations (UMEM Lifecycle)
# =============================================================================

def demo_3_af_xdp_rings():
    """Simulate AF_XDP UMEM ring buffer operations.

    Models the complete lifecycle of frames flowing through:
      Fill Ring -> Kernel RX -> RX Ring -> App -> recycle to Fill Ring
      App -> TX Ring -> Kernel TX -> Completion Ring -> recycle
    """

    class UMEM:
        """Shared memory region divided into fixed-size frames."""
        def __init__(self, num_frames, frame_size):
            self.num_frames = num_frames
            self.frame_size = frame_size
            self.frames = [bytearray(frame_size) for _ in range(num_frames)]
            self.frame_usage = [0] * num_frames  # track reuse count

        def write(self, frame_idx, data):
            length = min(len(data), self.frame_size)
            self.frames[frame_idx][:length] = data[:length]
            return length

        def read(self, frame_idx, length):
            return bytes(self.frames[frame_idx][:length])

    class AFXDPSocket:
        """Simulated AF_XDP socket with four ring buffers."""
        def __init__(self, umem):
            self.umem = umem
            self.fill_ring = deque()        # user -> kernel: empty frame addrs
            self.rx_ring = deque()          # kernel -> user: filled frame descs
            self.tx_ring = deque()          # user -> kernel: frames to send
            self.completion_ring = deque()  # kernel -> user: sent frame addrs
            self.free_pool = list(range(umem.num_frames))

            # Statistics
            self.rx_packets = 0
            self.tx_packets = 0
            self.rx_bytes = 0
            self.tx_bytes = 0

        def provide_frames(self, count):
            """Userspace: push empty frame addresses to Fill Ring."""
            provided = 0
            while self.free_pool and provided < count:
                addr = self.free_pool.pop(0)
                self.fill_ring.append(addr)
                provided += 1
            return provided

        def kernel_rx(self, data):
            """Kernel side: receive a packet via DMA into UMEM frame."""
            if not self.fill_ring:
                return False  # No frames available -- drop!
            addr = self.fill_ring.popleft()
            length = self.umem.write(addr, data)
            self.rx_ring.append((addr, length))
            self.rx_packets += 1
            self.rx_bytes += length
            return True

        def poll_rx(self):
            """Userspace: read received packets from RX Ring."""
            if not self.rx_ring:
                return None
            addr, length = self.rx_ring.popleft()
            data = self.umem.read(addr, length)
            self.umem.frame_usage[addr] += 1
            # Recycle frame immediately
            self.fill_ring.append(addr)
            return data

        def send(self, data):
            """Userspace: write packet to UMEM and push to TX Ring."""
            if not self.free_pool:
                return False
            addr = self.free_pool.pop(0)
            length = self.umem.write(addr, data)
            self.tx_ring.append((addr, length))
            self.tx_packets += 1
            self.tx_bytes += length
            return True

        def kernel_tx(self):
            """Kernel side: transmit packets from TX Ring."""
            transmitted = 0
            while self.tx_ring:
                addr, length = self.tx_ring.popleft()
                # Simulate NIC transmission...
                self.completion_ring.append(addr)
                transmitted += 1
            return transmitted

        def reclaim_completed(self):
            """Userspace: reclaim frames from Completion Ring."""
            reclaimed = 0
            while self.completion_ring:
                addr = self.completion_ring.popleft()
                self.free_pool.append(addr)
                reclaimed += 1
            return reclaimed

    # Setup
    umem = UMEM(num_frames=8, frame_size=2048)
    xsk = AFXDPSocket(umem)

    print("  === AF_XDP Ring Buffer Operations ===")
    print(f"  UMEM: {umem.num_frames} frames x {umem.frame_size} bytes")
    print()

    # Step 1: Provide frames to kernel
    n = xsk.provide_frames(4)
    print(f"  [1] Provided {n} frames to Fill Ring: {list(xsk.fill_ring)}")

    # Step 2: Kernel receives packets (simulating NIC DMA)
    incoming = [
        b"MKT|AAPL|150.25|100",
        b"MKT|GOOG|2800.50|50",
        b"MKT|MSFT|310.75|200",
    ]
    print("  [2] Kernel receives 3 packets via DMA:")
    for pkt in incoming:
        ok = xsk.kernel_rx(pkt)
        status = "OK" if ok else "DROPPED (no frames)"
        print(f"      {pkt.decode():<30} -> {status}")

    # Step 3: Userspace polls RX ring
    print("  [3] Userspace polls RX Ring:")
    while True:
        data = xsk.poll_rx()
        if data is None:
            break
        print(f"      Received: {data.decode()}")

    # Step 4: Userspace sends responses
    print("  [4] Userspace sends order responses via TX Ring:")
    responses = [b"ORD|BUY|AAPL|100|150.25", b"ORD|BUY|GOOG|50|2800.50"]
    for resp in responses:
        ok = xsk.send(resp)
        print(f"      {resp.decode():<30} -> {'queued' if ok else 'FAILED'}")

    # Step 5: Kernel transmits
    n = xsk.kernel_tx()
    print(f"  [5] Kernel transmitted {n} packets")

    # Step 6: Reclaim completed frames
    n = xsk.reclaim_completed()
    print(f"  [6] Reclaimed {n} frames from Completion Ring")

    # Statistics
    print()
    print("  Statistics:")
    print(f"    RX: {xsk.rx_packets} packets, {xsk.rx_bytes} bytes")
    print(f"    TX: {xsk.tx_packets} packets, {xsk.tx_bytes} bytes")
    print(f"    Free frames: {len(xsk.free_pool)}")
    print(f"    Fill ring depth: {len(xsk.fill_ring)}")
    print()
    print("  Frame reuse counts:")
    for i, count in enumerate(umem.frame_usage):
        if count > 0:
            print(f"    Frame {i}: reused {count} time(s)")
    print()
    print("  Key: ZERO copies made -- only frame addresses exchanged via rings!")


# =============================================================================
# Demo 4: XDP Architecture Comparison (Throughput & Latency Estimates)
# =============================================================================

def demo_4_architecture_comparison():
    """Compare XDP modes and DPDK with estimated performance characteristics.

    Shows throughput and latency tradeoffs for different packet processing
    architectures relevant to HFT systems.
    """

    architectures = {
        "Kernel Stack": {
            "desc": "Full kernel networking (socket API)",
            "latency_us": 15.0,
            "mpps_per_core": 2.0,
            "needs_dedicated_core": False,
            "kernel_tools": True,
            "zero_copy": False,
            "deployment": "Standard",
        },
        "XDP Generic": {
            "desc": "XDP on any NIC (sk_buff mode)",
            "latency_us": 8.0,
            "mpps_per_core": 5.0,
            "needs_dedicated_core": False,
            "kernel_tools": True,
            "zero_copy": False,
            "deployment": "Load eBPF program",
        },
        "XDP Native": {
            "desc": "XDP in NIC driver (pre-sk_buff)",
            "latency_us": 3.0,
            "mpps_per_core": 24.0,
            "needs_dedicated_core": False,
            "kernel_tools": True,
            "zero_copy": True,
            "deployment": "Load eBPF program",
        },
        "XDP Offloaded": {
            "desc": "XDP on SmartNIC hardware",
            "latency_us": 1.0,
            "mpps_per_core": 40.0,
            "needs_dedicated_core": False,
            "kernel_tools": True,
            "zero_copy": True,
            "deployment": "Load to SmartNIC",
        },
        "DPDK": {
            "desc": "Full kernel bypass (PMD)",
            "latency_us": 1.5,
            "mpps_per_core": 40.0,
            "needs_dedicated_core": True,
            "kernel_tools": False,
            "zero_copy": True,
            "deployment": "Rebuild application",
        },
    }

    print("  === XDP Architecture Comparison ===")
    print()

    # Table header
    header = (f"  {'Architecture':<16} {'Latency':>8} {'Mpps/core':>10} "
              f"{'Ded.Core':>9} {'Kern.Tools':>11} {'Zero-copy':>10}")
    print(header)
    print(f"  {'-'*66}")

    for name, info in architectures.items():
        print(f"  {name:<16} {info['latency_us']:>7.1f}us {info['mpps_per_core']:>9.1f} "
              f"{'Yes' if info['needs_dedicated_core'] else 'No':>9} "
              f"{'Yes' if info['kernel_tools'] else 'No':>11} "
              f"{'Yes' if info['zero_copy'] else 'No':>10}")

    # Simulate processing 10M packets through each architecture
    total_packets = 10_000_000
    print()
    print(f"  Processing {total_packets:,} packets:")
    print(f"  {'Architecture':<16} {'Time (s)':>10} {'Cores needed':>13} {'Total latency':>14}")
    print(f"  {'-'*55}")

    for name, info in architectures.items():
        time_s = total_packets / (info["mpps_per_core"] * 1_000_000)
        cores = 1 if not info["needs_dedicated_core"] else 1
        total_lat = total_packets * info["latency_us"]
        print(f"  {name:<16} {time_s:>9.2f}s {cores:>13} "
              f"{total_lat/1e6:>13.1f}s")

    # HFT scenario analysis
    print()
    print("  HFT Scenario Analysis:")
    print("  -" * 30)
    print("  Scenario: Market data feed with 5M pps, need <5 us latency")
    print()

    for name, info in architectures.items():
        can_handle = info["mpps_per_core"] >= 5.0
        meets_latency = info["latency_us"] <= 5.0
        verdict = "SUITABLE" if (can_handle and meets_latency) else "NOT SUITABLE"
        reasons = []
        if not can_handle:
            reasons.append(f"throughput {info['mpps_per_core']} < 5 Mpps")
        if not meets_latency:
            reasons.append(f"latency {info['latency_us']}us > 5us")
        reason_str = f" ({', '.join(reasons)})" if reasons else ""
        print(f"    {name:<16} -> {verdict}{reason_str}")


# =============================================================================
# Demo 5: Flow Tracker Using Simulated BPF Maps
# =============================================================================

def demo_5_bpf_map_flow_tracker():
    """Simulate BPF maps for stateful XDP packet processing.

    Demonstrates per-CPU counters, hash-based flow tracking, and LRU
    eviction -- the core state management primitives for XDP programs.
    """

    class PerCPUArray:
        """BPF_MAP_TYPE_PERCPU_ARRAY: each CPU has its own copy."""
        def __init__(self, size, num_cpus=4):
            self.num_cpus = num_cpus
            self.arrays = [[0] * size for _ in range(num_cpus)]

        def increment(self, cpu_id, index, value=1):
            self.arrays[cpu_id][index] += value

        def get_total(self, index):
            return sum(self.arrays[cpu][index] for cpu in range(self.num_cpus))

        def get_all_cpus(self, index):
            return [self.arrays[cpu][index] for cpu in range(self.num_cpus)]

    class BPFHashMap:
        """BPF_MAP_TYPE_HASH: general key-value hash table."""
        def __init__(self, max_entries):
            self.max_entries = max_entries
            self.data = {}

        def update(self, key, value):
            if len(self.data) >= self.max_entries and key not in self.data:
                return False  # Map full
            self.data[key] = value
            return True

        def lookup(self, key):
            return self.data.get(key)

        def delete(self, key):
            return self.data.pop(key, None) is not None

        def __len__(self):
            return len(self.data)

    class LRUHashMap:
        """BPF_MAP_TYPE_LRU_HASH: hash with automatic LRU eviction."""
        def __init__(self, max_entries):
            self.max_entries = max_entries
            self.data = {}
            self.access_order = deque()  # Most recent at right

        def _touch(self, key):
            if key in self.access_order:
                self.access_order.remove(key)
            self.access_order.append(key)

        def update(self, key, value):
            if key in self.data:
                self.data[key] = value
                self._touch(key)
                return None  # No eviction

            evicted = None
            if len(self.data) >= self.max_entries:
                # Evict LRU entry
                lru_key = self.access_order.popleft()
                evicted = (lru_key, self.data.pop(lru_key))

            self.data[key] = value
            self.access_order.append(key)
            return evicted

        def lookup(self, key):
            val = self.data.get(key)
            if val is not None:
                self._touch(key)
            return val

        def __len__(self):
            return len(self.data)

    # --- Simulate XDP flow tracking ---

    # Counter indices
    IDX_TOTAL = 0
    IDX_TCP = 1
    IDX_UDP = 2
    IDX_DROPPED = 3
    IDX_REDIRECTED = 4

    # Per-CPU packet counters (no locking needed -- each CPU has its own)
    counters = PerCPUArray(size=5, num_cpus=4)

    # Flow table: 5-tuple -> flow state
    flow_table = LRUHashMap(max_entries=8)  # Small for demo

    print("  === BPF Map Flow Tracker ===")
    print()

    # Generate simulated packet stream
    random.seed(123)
    flows = [
        ("10.0.1.1", "10.0.2.1", 9000, "UDP"),  # Market data
        ("10.0.1.2", "10.0.2.1", 9000, "UDP"),  # Market data
        ("10.0.3.1", "10.0.2.1", 9100, "TCP"),  # Orders
        ("10.0.3.2", "10.0.2.1", 9100, "TCP"),  # Orders
        ("10.0.4.1", "10.0.2.1", 22, "TCP"),    # SSH
        ("10.0.5.1", "10.0.2.1", 80, "TCP"),    # HTTP (drop)
    ]

    num_packets = 100

    print(f"  Processing {num_packets} packets across {len(flows)} flows...")
    print(f"  (LRU flow table capacity: {flow_table.max_entries} entries)")
    print()

    evictions = 0

    for i in range(num_packets):
        # Distribute across CPUs (round-robin, like RSS)
        cpu = i % 4
        flow = flows[i % len(flows)]
        src, dst, port, proto = flow
        flow_key = f"{src}->{dst}:{port}/{proto}"

        # Update per-CPU counters
        counters.increment(cpu, IDX_TOTAL)
        if proto == "TCP":
            counters.increment(cpu, IDX_TCP)
        else:
            counters.increment(cpu, IDX_UDP)

        # Look up or create flow entry
        state = flow_table.lookup(flow_key)
        if state is None:
            state = {"packets": 0, "bytes": 0, "first_seen": i}

        state["packets"] += 1
        state["bytes"] += random.randint(64, 1500)
        state["last_seen"] = i

        evicted = flow_table.update(flow_key, state)
        if evicted:
            evictions += 1

        # Decide action based on flow
        if port == 9000 or port == 9100:
            counters.increment(cpu, IDX_REDIRECTED)
        elif port == 80:
            counters.increment(cpu, IDX_DROPPED)

    # Report results
    print("  Per-CPU counter totals:")
    labels = ["Total", "TCP", "UDP", "Dropped", "Redirected"]
    print(f"  {'Counter':<12} {'CPU0':>6} {'CPU1':>6} {'CPU2':>6} {'CPU3':>6} {'Total':>7}")
    print(f"  {'-'*45}")
    for idx, label in enumerate(labels):
        cpus = counters.get_all_cpus(idx)
        total = counters.get_total(idx)
        print(f"  {label:<12} {cpus[0]:>6} {cpus[1]:>6} {cpus[2]:>6} {cpus[3]:>6} {total:>7}")

    print()
    print(f"  Active flows in LRU table: {len(flow_table)}/{flow_table.max_entries}")
    print(f"  Total evictions: {evictions}")
    print()

    print("  Flow table contents:")
    print(f"  {'Flow Key':<35} {'Packets':>8} {'Bytes':>8} {'Last':>6}")
    print(f"  {'-'*60}")
    for key in list(flow_table.access_order):
        state = flow_table.data[key]
        print(f"  {key:<35} {state['packets']:>8} {state['bytes']:>8} "
              f"{state['last_seen']:>6}")

    print()
    print("  Key insights:")
    print("    - Per-CPU arrays: no locking, each CPU updates its own copy")
    print("    - LRU eviction: bounded memory, stale flows automatically removed")
    print("    - Userspace can read these maps for monitoring without stopping XDP")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Bonus 07: XDP Deep Dive (eXpress Data Path)")
    print("=" * 70)

    print("\n[Demo 1: XDP Packet Processing Pipeline]")
    demo_1_xdp_packet_pipeline()

    print("\n" + "-" * 70)
    print("\n[Demo 2: XDP Firewall Rule Engine]")
    demo_2_xdp_firewall()

    print("\n" + "-" * 70)
    print("\n[Demo 3: AF_XDP Ring Buffer Operations]")
    demo_3_af_xdp_rings()

    print("\n" + "-" * 70)
    print("\n[Demo 4: XDP Architecture Comparison]")
    demo_4_architecture_comparison()

    print("\n" + "-" * 70)
    print("\n[Demo 5: BPF Map Flow Tracker]")
    demo_5_bpf_map_flow_tracker()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - XDP processes packets at NIC driver level, before sk_buff alloc")
    print("  - XDP_DROP is 10-20x faster than iptables for filtering")
    print("  - AF_XDP provides zero-copy via shared UMEM + 4 ring buffers")
    print("  - BPF maps enable stateful per-flow processing without locks")
    print("  - XDP Native is the production choice; Generic is for dev/test")
    print("  - DPDK gives lower raw latency but requires dedicated cores")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Høiland-Jørgensen et al., "The eXpress Data Path" (ACM CoNEXT 2018)
#   — the XDP fast path, driver hook, and performance vs DPDK, in depth —
#   https://dl.acm.org/doi/10.1145/3281411.3281443
# - Cilium, "BPF and XDP Reference Guide" — XDP program types, actions,
#   native vs generic driver modes, and BPF maps —
#   https://docs.cilium.io/en/stable/reference-guides/bpf/
# - Linux kernel docs, "AF_XDP" — zero-copy UMEM rings, XDP_ZEROCOPY vs
#   XDP_COPY, and fill/completion queue mechanics —
#   https://docs.kernel.org/networking/af_xdp.html
# =============================================================================
