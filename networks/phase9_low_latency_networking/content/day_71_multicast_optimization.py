"""
Day 71: Multicast Optimization for Low-Latency Networking
==========================================================

Topics Covered:
    1. Kernel Bypass for Multicast
    2. Hardware Multicast Filtering (NIC-level IGMP)
    3. NIC Multicast Group Limits
    4. Multicast MAC Address Mapping (IP to Ethernet)
    5. Multicast Receive Path Optimization
    6. PGM (Pragmatic General Multicast)
    7. Multicast in HFT (Market Data Feeds)
    8. Avoiding Head-of-Line Blocking

=============================================================================
SECTION 1: MULTICAST IP TO MAC ADDRESS MAPPING
=============================================================================

Multicast IP addresses (224.0.0.0 - 239.255.255.255) map to Ethernet
multicast MAC addresses using a fixed rule defined in RFC 1112. The
Ethernet multicast OUI is 01:00:5E, and only the lower 23 bits of
the 28-bit multicast group ID are placed into the MAC address.

Since 28 bits of group ID are mapped into 23 bits, the top 5 bits are
lost. This means 2^5 = 32 different multicast IP addresses map to the
SAME Ethernet MAC address.

    Multicast IP Address:  239.  1.  2.  3
    Binary:                1110 1111 . 0000 0001 . 0000 0010 . 0000 0011
                           ^^^^                    (class D prefix = 1110)
                                ^^^^^ (these 5 bits are LOST in mapping)
                                     ^ ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                                     |<-------- 23 bits kept --------->|

    Ethernet MAC:  01:00:5E:01:02:03
    Fixed prefix:  01:00:5E (with high bit of 4th octet = 0)
    Lower 23 bits:          0|000 0001 . 0000 0010 . 0000 0011

    The 23-bit overlap collision:
    +------------------------------------------------------------------+
    |  IP Multicast Group ID (28 bits)                                 |
    |  [5 bits LOST] [23 bits mapped to MAC]                           |
    |                                                                  |
    |  239.1.2.3   -> 01:00:5E:01:02:03                                |
    |  239.129.2.3 -> 01:00:5E:01:02:03  (SAME MAC! collision!)        |
    |  238.1.2.3   -> 01:00:5E:01:02:03  (SAME MAC! collision!)        |
    |  224.1.2.3   -> 01:00:5E:01:02:03  (SAME MAC! collision!)        |
    |                                                                  |
    |  32 IPs share each multicast MAC address                         |
    +------------------------------------------------------------------+


=============================================================================
SECTION 2: KERNEL VS KERNEL-BYPASS MULTICAST RECEIVE PATH
=============================================================================

Traditional kernel path:
    +-------+    +---------+    +---------+    +--------+    +----------+
    | Wire  |--->|  NIC    |--->| Driver  |--->| Kernel |--->| Userspace|
    |       |    | (DMA to |    | (IRQ /  |    | IP/UDP |    | recvfrom |
    |       |    |  ring   |    |  NAPI)  |    | stack  |    | (copy)   |
    |       |    |  buffer)|    |         |    |        |    |          |
    +-------+    +---------+    +---------+    +--------+    +----------+
      ~ wire       ~ DMA        ~ 1-5 us      ~ 2-5 us      ~ 1-3 us
      latency      latency      (interrupt     (protocol     (buffer
                                 coalesce)     processing)   copy)

                         Total: ~5-15 microseconds

    Bottlenecks:
    - Interrupt handling and context switches
    - Socket buffer allocation and copying
    - Kernel lock contention under high packet rates
    - Protocol processing (IP checksum, UDP demux)

Kernel-bypass path (e.g., Solarflare ef_vi, Exanic, DPDK):
    +-------+    +---------+    +------------------------------------+
    | Wire  |--->|  NIC    |--->| Userspace application              |
    |       |    | (DMA to |    | (polls ring buffer directly,       |
    |       |    |  user   |    |  parses raw frames, no syscalls)   |
    |       |    |  memory)|    |                                    |
    +-------+    +---------+    +------------------------------------+
      ~ wire       ~ DMA          ~ 0.3-1 us (poll + parse)
      latency      latency

                         Total: ~0.5-2 microseconds

    Advantages:
    - Zero kernel involvement (no interrupts, no context switches)
    - Zero-copy: NIC DMAs directly into application memory
    - Busy-poll: no interrupt latency, deterministic processing
    - Application parses only the fields it needs from raw frames


=============================================================================
SECTION 3: HARDWARE MULTICAST FILTERING AT THE NIC
=============================================================================

NICs support hardware-level multicast filtering to avoid delivering
unwanted multicast traffic to the host CPU. Without filtering, the NIC
would deliver ALL multicast frames to the kernel, wasting CPU cycles.

    +------------------------------------------------------------------+
    | NIC Hardware Multicast Filter                                    |
    |                                                                  |
    |  Incoming Frame                                                  |
    |       |                                                          |
    |       v                                                          |
    |  +------------------+                                            |
    |  | Destination MAC  |                                            |
    |  | 01:00:5E:xx:xx:xx|                                            |
    |  +--------+---------+                                            |
    |           |                                                      |
    |           v                                                      |
    |  +------------------+     +------------------+                   |
    |  | Exact Match      |---->| Perfect filter   |---> DMA to host  |
    |  | Filter Table     |     | (NIC stores each |     (accepted)   |
    |  | (limited slots)  |     |  subscribed MAC) |                   |
    |  +--------+---------+     +------------------+                   |
    |           | (table full)                                         |
    |           v                                                      |
    |  +------------------+     +------------------+                   |
    |  | Hash-based       |---->| Imperfect filter |---> DMA to host  |
    |  | Filter (fallback)|     | (hash collisions |     (may include |
    |  |                  |     |  cause false pos) |     unwanted)    |
    |  +--------+---------+     +------------------+                   |
    |           | (all-multi mode)                                     |
    |           v                                                      |
    |  +------------------+                                            |
    |  | Promiscuous      |---> DMA ALL multicast to host              |
    |  | Multicast Mode   |     (worst case: CPU processes everything) |
    |  +------------------+                                            |
    +------------------------------------------------------------------+

    NIC Multicast Group Limits (typical):
    +---------------------+------------------------------------------+
    | NIC Model           | Exact Match Filter Slots                 |
    +---------------------+------------------------------------------+
    | Intel X710          | 4096 per port                            |
    | Intel E810          | 4096 per port                            |
    | Mellanox CX-5/6     | Varies, typically 256-1024              |
    | Solarflare X2522    | 512 per port (with ef_vi)               |
    | Commodity 1GbE      | 32-128                                  |
    +---------------------+------------------------------------------+

    Exceeding the limit forces the NIC into "all-multi" or hash-based
    mode. In HFT, this causes unwanted packets to reach the application,
    wasting CPU cycles on filtering in software.


=============================================================================
SECTION 4: MARKET DATA FEED ARCHITECTURE WITH MULTICAST
=============================================================================

    Exchange/Venue
    +------------------------------------------------------------------+
    |  Matching Engine                                                  |
    |       |                                                          |
    |       v                                                          |
    |  +--------------+    +----------------+    +------------------+  |
    |  | Feed Handler |--->| Multicast Pub  |--->| Network (switch) |  |
    |  | (sequenced   |    | Line A (primary|    | IGMP snooping    |  |
    |  |  messages)   |    | 239.1.1.1:30001|    | enabled          |  |
    |  |              |--->| Line B (backup)|    |                  |  |
    |  |              |    | 239.1.1.2:30001|    |                  |  |
    |  +--------------+    +----------------+    +--------+---------+  |
    +------------------------------------------------------------------+
                                                          |
                        +---------------------------------+
                        |                |                |
                        v                v                v
                 +------------+   +------------+   +------------+
                 | HFT Firm A |   | HFT Firm B |   | HFT Firm C |
                 | ef_vi recv |   | DPDK recv  |   | Kernel recv|
                 | ~0.5 us    |   | ~0.8 us    |   | ~8 us      |
                 +------------+   +------------+   +------------+

    Key design elements:
    - Dual-feed (Line A / Line B) for redundancy with arbitration
    - Sequenced messages: each message has a sequence number for gap
      detection and recovery
    - Separate multicast groups per instrument class (options, equities,
      futures) to reduce bandwidth per subscriber
    - Snapshot/recovery channel: separate multicast group for full book
      state, used to rebuild after gaps


=============================================================================
SECTION 5: HEAD-OF-LINE BLOCKING SCENARIO
=============================================================================

Head-of-line (HOL) blocking in multicast occurs when slow processing
of one multicast group delays processing of subsequent groups on the
same receive path.

    Single-threaded receiver (HOL blocking):
    +---------------------------------------------------------------+
    | NIC Ring Buffer (arrival order)                                |
    |                                                                |
    |  [Group A] [Group A] [Group B] [Group A] [Group C] [Group B]  |
    |     ^                                                          |
    |     |  Processing stuck on Group A (complex message)           |
    |     |  Group B and C messages waiting behind it                |
    |                                                                |
    |  Time --->                                                     |
    |  t=0    t=1us  t=2us  t=3us  t=4us  t=5us                     |
    |  [A]    [A]    [B]    [A]    [C]    [B]                        |
    |  proc   proc   WAIT   WAIT   WAIT   WAIT                      |
    |  1us    1us    blocked until A is done                         |
    +---------------------------------------------------------------+

    Solutions to avoid HOL blocking:

    1. Separate NIC queues per multicast group (RSS / Flow Director)
       +-------+     +--Queue 0 (Group A)--> Thread 0
       |  NIC  |---->+--Queue 1 (Group B)--> Thread 1
       |       |     +--Queue 2 (Group C)--> Thread 2
       +-------+
       Each group has its own ring buffer; no cross-group blocking.

    2. Multiple NICs: dedicate a physical NIC per critical feed.

    3. Prioritized processing: parse the message type first, fast-path
       order book updates, slow-path reference data.

    4. Lock-free handoff: receive thread does minimal parsing, hands
       off to worker threads via SPSC ring buffers.


=============================================================================
SECTION 6: PGM (PRAGMATIC GENERAL MULTICAST)
=============================================================================

PGM (RFC 3208) is a reliable multicast transport protocol that adds
NAK-based reliability on top of IP multicast.

    How PGM works:
    - Sender transmits sequenced data via multicast
    - Receivers detect gaps in sequence numbers
    - Receivers send NAKs (Negative ACKs) to request retransmission
    - Sender (or Designated Local Repairer) retransmits missing data
    - NAKs are rate-limited and suppressed to avoid NAK storms

    PGM timeline:
    Sender:   [Pkt 1] [Pkt 2] [Pkt 3] [Pkt 4] [Pkt 5] [Pkt 6]
    Receiver:  Pkt 1   Pkt 2  (lost)   Pkt 4   --> detects gap!
                                                --> sends NAK for Pkt 3
    Sender:                                     --> retransmits Pkt 3
    Receiver:                          Pkt 3 (recovered)

    HFT perspective on PGM:
    - Pro: Guarantees eventual delivery, handles packet loss gracefully
    - Con: NAK/retransmit adds unpredictable latency (microseconds+)
    - Con: Recovery path is SLOWER than just using the backup Line B
    - Reality: Most HFT firms do NOT use PGM. They use:
      (a) Dual-feed arbitration (A/B lines) for redundancy
      (b) Sequence-number gap detection with TCP recovery channel
      (c) Snapshot channels for full state rebuild
    - PGM is more common in non-latency-sensitive multicast systems
      (e.g., financial data distribution to back-office systems)


=============================================================================
SECTION 7: HFT INTERVIEW Q&A
=============================================================================

Q1: How does multicast MAC address mapping cause collisions, and why
    does this matter for HFT?
A1: Only 23 of the 28-bit multicast group ID are encoded in the Ethernet
    MAC address (RFC 1112). The upper 5 bits are lost, so 32 different
    IP multicast groups share the same MAC address. For example,
    239.1.2.3 and 239.129.2.3 both map to 01:00:5E:01:02:03. This
    means the NIC cannot distinguish them at the hardware level -- it
    will deliver frames for both groups to the host. The kernel (or
    userspace with kernel bypass) must filter out the unwanted group.
    In HFT, this wastes precious CPU cycles. Firms carefully choose
    multicast group addresses to avoid collisions across their
    subscribed feeds.

Q2: What happens when you exceed the NIC multicast group limit?
A2: NICs have a finite number of exact-match multicast filter slots
    (typically 32-4096 depending on the NIC). When exceeded, the NIC
    falls back to hash-based filtering (which has false positives) or
    promiscuous multicast mode (all multicast traffic delivered to host).
    In HFT, exceeding the limit means the CPU receives and must discard
    multicast traffic for groups the application does not care about.
    This increases processing load, cache pollution, and jitter. Firms
    monitor their multicast group count and may use multiple NICs to
    distribute groups across hardware filters.

Q3: How does kernel bypass improve multicast latency?
A3: The kernel multicast receive path involves: interrupt handling,
    driver processing (NAPI), IP/UDP protocol stack, socket buffer
    allocation, and a copy to userspace via recvfrom(). This totals
    roughly 5-15 microseconds. Kernel bypass (ef_vi, DPDK, Exanic)
    eliminates all kernel involvement: the NIC DMAs frames directly
    into userspace memory, and the application polls the ring buffer
    in a busy loop. No interrupts, no context switches, no buffer
    copies. This reduces multicast receive latency to under 1
    microsecond. The application parses raw Ethernet frames directly,
    extracting only the fields it needs.

Q4: What is PGM and why might HFT firms use or avoid it?
A4: PGM (Pragmatic General Multicast, RFC 3208) is a NAK-based reliable
    multicast protocol. Receivers detect sequence gaps and send NAKs
    to request retransmission. HFT firms generally AVOID PGM because:
    (a) the retransmit/NAK path adds variable latency that is
    unacceptable for latency-sensitive trading; (b) dual-feed
    arbitration (Line A + Line B) provides faster recovery -- if a
    packet is lost on Line A, the receiver uses Line B's copy
    immediately, with zero recovery delay; (c) for larger gaps,
    a TCP-based recovery or snapshot channel provides deterministic
    rebuild. PGM is more suitable for non-latency-critical multicast
    distribution (e.g., distributing reference data).

Q5: How do you avoid head-of-line blocking with multicast?
A5: HOL blocking occurs when slow processing of one multicast group
    delays processing of other groups sharing the same receive path.
    Solutions include: (1) Use RSS (Receive Side Scaling) or Flow
    Director to steer each multicast group to a separate NIC hardware
    queue, each serviced by a dedicated CPU core. (2) Dedicate a
    physical NIC per critical feed (e.g., one NIC for options feed,
    another for equities). (3) In the receive thread, do minimal
    parsing (just extract sequence number and message type) and hand
    off to worker threads via lock-free SPSC queues. (4) Prioritize
    fast-path processing: order book updates are parsed inline,
    while reference data and statistics are deferred.

Q6: How are market data feeds typically distributed?
A6: Exchanges distribute market data via UDP multicast on dedicated
    network segments. Key architectural elements: (a) Dual redundant
    feeds (Line A and Line B) carry identical sequenced data; the
    receiver arbitrates between them. (b) Each instrument class
    (equities, options, futures) typically has its own multicast
    group to let firms subscribe only to relevant data. (c) A
    separate snapshot/refresh channel provides full order book state
    for recovery after sequence gaps. (d) Messages carry monotonic
    sequence numbers for gap detection. (e) In HFT, receivers use
    kernel bypass to process these feeds with sub-microsecond latency.
    Examples: CME MDP 3.0, OPRA, Nasdaq ITCH.

Q7: What is IGMP snooping and how does it affect multicast in the
    data center?
A7: IGMP snooping is a Layer 2 switch feature where the switch
    inspects IGMP join/leave messages to learn which ports need
    which multicast groups. Without IGMP snooping, the switch floods
    multicast to all ports (like broadcast), wasting bandwidth. With
    it, multicast is delivered only to interested ports. In HFT data
    centers, IGMP snooping must be enabled, and the IGMP querier must
    be correctly configured. Misconfiguration can cause multicast
    traffic to flood or, worse, to be silently dropped. Firms
    typically use IGMPv2 for simplicity and fast convergence.

Q8: What is the difference between source-specific multicast (SSM)
    and any-source multicast (ASM)?
A8: ASM (traditional model) allows any sender to transmit to a
    multicast group. SSM (RFC 4607, using IGMPv3) allows receivers
    to specify which source(s) they want to receive from, using
    (S,G) joins instead of (*,G). In HFT, SSM is preferred because:
    (a) it prevents unwanted sources from injecting traffic into a
    group; (b) it simplifies switch forwarding state; (c) it avoids
    the need for rendezvous points (RP) in PIM-SM. Exchange feeds
    are inherently single-source, making SSM a natural fit.
"""

import struct
import socket
import time
import random
import threading


# =============================================================================
# DEMO 1: Multicast IP to MAC Address Mapping Calculator
# =============================================================================

def demo_multicast_ip_to_mac():
    """Calculate the Ethernet multicast MAC address for any multicast IP.

    Demonstrates the 23-bit overlap and collision potential.
    """
    print("=" * 70)
    print("DEMO 1: Multicast IP to MAC Address Mapping Calculator")
    print("=" * 70)

    def ip_to_multicast_mac(ip_str):
        """Convert a multicast IP address to its Ethernet MAC address.

        Per RFC 1112:
        - MAC prefix: 01:00:5E
        - Lower 23 bits of the IP address are mapped into the MAC
        - The high bit of the 4th MAC octet is always 0
        """
        octets = [int(x) for x in ip_str.split(".")]
        if octets[0] < 224 or octets[0] > 239:
            return None, "Not a multicast address (must be 224.0.0.0-239.255.255.255)"

        # Extract lower 23 bits of the IP address
        ip_int = (octets[0] << 24) | (octets[1] << 16) | (octets[2] << 8) | octets[3]
        lower_23 = ip_int & 0x7FFFFF  # mask with 23 bits

        # Build MAC: 01:00:5E + lower 23 bits (with high bit of octet 4 = 0)
        mac_bytes = [0x01, 0x00, 0x5E,
                     (lower_23 >> 16) & 0x7F,
                     (lower_23 >> 8) & 0xFF,
                     lower_23 & 0xFF]

        mac_str = ":".join(f"{b:02x}" for b in mac_bytes)
        return mac_str, None

    # Test with several multicast addresses
    test_ips = [
        "239.1.2.3",
        "239.129.2.3",    # collision with 239.1.2.3
        "238.1.2.3",      # collision with 239.1.2.3
        "224.1.2.3",      # collision with 239.1.2.3
        "224.0.0.1",      # all-hosts
        "239.255.255.255", # administratively scoped
        "233.1.1.1",
    ]

    print(f"\n{'Multicast IP':<20} {'Ethernet MAC':<20} {'Notes'}")
    print("-" * 70)

    mac_to_ips = {}
    for ip in test_ips:
        mac, err = ip_to_multicast_mac(ip)
        if err:
            print(f"{ip:<20} {'ERROR':<20} {err}")
            continue

        notes = ""
        if mac in mac_to_ips:
            notes = f"COLLISION with {mac_to_ips[mac][0]}"
        else:
            mac_to_ips[mac] = []
        mac_to_ips[mac].append(ip)

        print(f"{ip:<20} {mac:<20} {notes}")

    # Show all collisions
    print(f"\n--- Collision Summary ---")
    collision_count = 0
    for mac, ips in mac_to_ips.items():
        if len(ips) > 1:
            collision_count += 1
            print(f"  MAC {mac} is shared by: {', '.join(ips)}")
    if collision_count == 0:
        print("  No collisions among test addresses.")

    # Show the bit-level mapping for one address
    print(f"\n--- Bit-Level Mapping for 239.1.2.3 ---")
    ip_int = (239 << 24) | (1 << 16) | (2 << 8) | 3
    print(f"  IP (binary):  {ip_int:032b}")
    print(f"  Class D bits: {ip_int >> 28:04b} (1110 = class D)")
    print(f"  Group ID:     {(ip_int & 0x0FFFFFFF):028b} (28 bits)")
    print(f"  Lost bits:    {(ip_int >> 23) & 0x1F:05b} (upper 5 of group ID)")
    print(f"  Mapped bits:  {ip_int & 0x7FFFFF:023b} (lower 23 bits)")
    print()


# =============================================================================
# DEMO 2: Multicast Group Membership (Join/Leave Simulation)
# =============================================================================

def demo_multicast_group_membership():
    """Simulate IGMP join/leave operations and show socket-level setup.

    Shows the actual setsockopt calls used to join multicast groups.
    """
    print("=" * 70)
    print("DEMO 2: Multicast Group Membership (Join/Leave Simulation)")
    print("=" * 70)

    # Simulate the sequence of operations for multicast subscription
    operations = [
        ("JOIN",  "239.1.1.1", "Feed: CME ES Futures Top-of-Book"),
        ("JOIN",  "239.1.1.2", "Feed: CME ES Futures Depth"),
        ("JOIN",  "239.1.2.1", "Feed: CME NQ Futures Top-of-Book"),
        ("JOIN",  "239.1.2.2", "Feed: CME NQ Futures Depth"),
        ("JOIN",  "239.2.1.1", "Feed: OPRA Options (partition 1)"),
        ("JOIN",  "239.2.1.2", "Feed: OPRA Options (partition 2)"),
        ("LEAVE", "239.1.1.2", "Unsubscribe ES Depth (not needed)"),
        ("JOIN",  "239.3.1.1", "Feed: Nasdaq ITCH Equities"),
    ]

    active_groups = {}
    group_counter = 0

    print(f"\n{'Op':<6} {'Group IP':<16} {'Description':<40} {'Active'}")
    print("-" * 70)

    for op, group_ip, description in operations:
        if op == "JOIN":
            group_counter += 1
            active_groups[group_ip] = description

            # Show the actual setsockopt that would be used
            mreq_ip = socket.inet_aton(group_ip)
            mreq_iface = socket.inet_aton("0.0.0.0")  # INADDR_ANY
            mreq_packed = mreq_ip + mreq_iface

            print(f"{'JOIN':<6} {group_ip:<16} {description:<40} {len(active_groups)}")
            print(f"       setsockopt(IP_ADD_MEMBERSHIP, "
                  f"mreq={group_ip}+0.0.0.0)")

        elif op == "LEAVE":
            if group_ip in active_groups:
                del active_groups[group_ip]
            print(f"{'LEAVE':<6} {group_ip:<16} {description:<40} {len(active_groups)}")
            print(f"       setsockopt(IP_DROP_MEMBERSHIP, "
                  f"mreq={group_ip}+0.0.0.0)")

    print(f"\n--- Active Group Summary ---")
    print(f"  Total groups joined: {len(active_groups)}")
    for ip, desc in sorted(active_groups.items()):
        print(f"    {ip:<16} {desc}")

    # Show the code pattern for joining a multicast group
    print(f"\n--- Socket Setup Pattern (for reference) ---")
    print("""
    # Create UDP socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('', 30001))

    # Join multicast group
    mreq = struct.pack('4s4s',
                       socket.inet_aton('239.1.1.1'),   # group address
                       socket.inet_aton('10.0.0.1'))     # interface address
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

    # For kernel bypass (ef_vi), the join is done differently:
    # ef_filter_spec_set_multicast_all(&filter_spec)
    # or steering specific flows via ef_filter_spec_set_ip4_local()
    """)
    print()


# =============================================================================
# DEMO 3: NIC Multicast Filter Simulation
# =============================================================================

def demo_nic_multicast_filter():
    """Simulate NIC hardware multicast filtering with limited slots.

    Shows exact-match, hash-based fallback, and promiscuous modes.
    """
    print("=" * 70)
    print("DEMO 3: NIC Multicast Filter Simulation")
    print("=" * 70)

    class NICMulticastFilter:
        """Simulates a NIC with limited exact-match multicast filter slots."""

        def __init__(self, max_exact_slots=8, hash_table_size=64):
            self.max_exact_slots = max_exact_slots
            self.hash_table_size = hash_table_size
            self.exact_filters = set()
            self.hash_table = [False] * hash_table_size
            self.mode = "exact"  # exact, hash, all-multi
            self.stats = {
                "accepted_exact": 0,
                "accepted_hash": 0,
                "accepted_all_multi": 0,
                "rejected": 0,
                "false_positives": 0,
            }

        def _mac_hash(self, mac_str):
            """Simple hash function simulating NIC CRC-based hash."""
            mac_bytes = bytes(int(x, 16) for x in mac_str.split(":"))
            h = 0
            for b in mac_bytes:
                h = ((h << 5) + h + b) & 0xFFFFFFFF
            return h % self.hash_table_size

        def add_group(self, mac_str):
            """Add a multicast MAC to the filter."""
            if len(self.exact_filters) < self.max_exact_slots:
                self.exact_filters.add(mac_str)
                return "exact"
            else:
                if self.mode == "exact":
                    self.mode = "hash"
                    # Move all exact filters to hash table
                    for existing_mac in self.exact_filters:
                        idx = self._mac_hash(existing_mac)
                        self.hash_table[idx] = True
                idx = self._mac_hash(mac_str)
                self.hash_table[idx] = True
                return "hash"

        def filter_frame(self, dst_mac):
            """Decide whether to accept or reject a frame."""
            if self.mode == "exact":
                if dst_mac in self.exact_filters:
                    self.stats["accepted_exact"] += 1
                    return True, "exact-match"
                else:
                    self.stats["rejected"] += 1
                    return False, "rejected"
            elif self.mode == "hash":
                idx = self._mac_hash(dst_mac)
                if self.hash_table[idx]:
                    # Could be a false positive
                    is_subscribed = dst_mac in self.exact_filters
                    if is_subscribed:
                        self.stats["accepted_hash"] += 1
                        return True, "hash-match"
                    else:
                        self.stats["false_positives"] += 1
                        return True, "FALSE POSITIVE (hash collision)"
                else:
                    self.stats["rejected"] += 1
                    return False, "rejected"
            else:
                self.stats["accepted_all_multi"] += 1
                return True, "all-multi (no filtering)"

    # Simulate with a small filter (8 slots) to show overflow behavior
    nic = NICMulticastFilter(max_exact_slots=8, hash_table_size=32)

    # Subscribed groups (will exceed the 8-slot limit)
    subscribed_groups = [
        f"01:00:5e:{i:02x}:01:01" for i in range(12)
    ]

    print(f"\nNIC filter capacity: {nic.max_exact_slots} exact-match slots")
    print(f"Subscribing to {len(subscribed_groups)} multicast groups...\n")

    print(f"{'#':<4} {'MAC Address':<20} {'Filter Mode':<12} {'NIC Mode'}")
    print("-" * 55)
    for i, mac in enumerate(subscribed_groups):
        result = nic.add_group(mac)
        print(f"{i+1:<4} {mac:<20} {result:<12} {nic.mode}")

    # Now simulate incoming traffic
    print(f"\n--- Incoming Frame Filtering ---")
    incoming_frames = (
        # Subscribed traffic
        [(subscribed_groups[0], True),
         (subscribed_groups[5], True),
         (subscribed_groups[11], True)]
        +
        # Unsubscribed traffic (should be rejected or false positive)
        [("01:00:5e:ff:01:01", False),
         ("01:00:5e:fe:02:03", False),
         ("01:00:5e:fd:04:05", False),
         ("01:00:5e:fc:06:07", False)]
    )

    print(f"\n{'MAC Address':<20} {'Subscribed?':<12} {'NIC Decision':<15} {'Reason'}")
    print("-" * 70)
    for mac, is_subscribed in incoming_frames:
        accepted, reason = nic.filter_frame(mac)
        decision = "ACCEPT" if accepted else "REJECT"
        print(f"{mac:<20} {'Yes' if is_subscribed else 'No':<12} {decision:<15} {reason}")

    print(f"\n--- Filter Statistics ---")
    for stat, count in nic.stats.items():
        print(f"  {stat:<25} {count}")
    if nic.stats["false_positives"] > 0:
        print(f"\n  WARNING: {nic.stats['false_positives']} false positives detected!")
        print(f"  In HFT, each false positive wastes ~100-500 ns of CPU time")
        print(f"  on software filtering.")
    print()


# =============================================================================
# DEMO 4: Head-of-Line Blocking Simulation
# =============================================================================

def demo_hol_blocking():
    """Simulate head-of-line blocking with single vs multi-queue receive.

    Shows how a slow multicast group delays processing of other groups
    when sharing a single receive queue.
    """
    print("=" * 70)
    print("DEMO 4: Head-of-Line Blocking Simulation")
    print("=" * 70)

    random.seed(42)

    class Message:
        def __init__(self, group, seq, processing_time_us):
            self.group = group
            self.seq = seq
            self.processing_time_us = processing_time_us
            self.arrival_time_us = 0
            self.start_processing_us = 0
            self.done_processing_us = 0

    # Generate interleaved messages from 3 groups
    groups = {
        "A (Equities)":  {"count": 0, "base_proc_us": 0.5},
        "B (Options)":   {"count": 0, "base_proc_us": 2.0},  # slower
        "C (Futures)":   {"count": 0, "base_proc_us": 0.3},
    }

    messages = []
    arrival = 0.0
    for i in range(18):
        group_name = list(groups.keys())[i % 3]
        groups[group_name]["count"] += 1
        proc_time = groups[group_name]["base_proc_us"]
        # Add some variance
        proc_time *= (1.0 + random.uniform(-0.2, 0.2))
        msg = Message(group_name, groups[group_name]["count"], proc_time)
        msg.arrival_time_us = arrival
        arrival += 0.2  # messages arrive every 0.2 us
        messages.append(msg)

    # ---- Single Queue (HOL blocking) ----
    print(f"\n--- Scenario 1: Single Receive Queue (HOL blocking) ---")
    current_time = 0.0
    single_queue_results = []
    for msg in messages:
        msg.start_processing_us = max(current_time, msg.arrival_time_us)
        msg.done_processing_us = msg.start_processing_us + msg.processing_time_us
        current_time = msg.done_processing_us
        wait_time = msg.start_processing_us - msg.arrival_time_us
        single_queue_results.append((msg.group, msg.seq, msg.arrival_time_us,
                                     wait_time, msg.processing_time_us))

    print(f"\n{'Group':<16} {'Seq':<5} {'Arrive(us)':<12} {'Wait(us)':<12} "
          f"{'Proc(us)':<10}")
    print("-" * 60)
    total_wait_single = 0
    for group, seq, arrive, wait, proc in single_queue_results:
        total_wait_single += wait
        marker = " <-- blocked" if wait > 0.3 else ""
        print(f"{group:<16} {seq:<5} {arrive:<12.1f} {wait:<12.2f} "
              f"{proc:<10.2f}{marker}")

    avg_wait_single = total_wait_single / len(single_queue_results)
    print(f"\n  Average wait time: {avg_wait_single:.2f} us")
    max_wait_single = max(r[3] for r in single_queue_results)
    print(f"  Max wait time:     {max_wait_single:.2f} us")

    # ---- Multi-Queue (no HOL blocking) ----
    print(f"\n--- Scenario 2: Separate Queue per Group (no HOL blocking) ---")
    queue_times = {g: 0.0 for g in groups}
    multi_queue_results = []
    for msg in messages:
        start = max(queue_times[msg.group], msg.arrival_time_us)
        done = start + msg.processing_time_us
        queue_times[msg.group] = done
        wait = start - msg.arrival_time_us
        multi_queue_results.append((msg.group, msg.seq, msg.arrival_time_us,
                                    wait, msg.processing_time_us))

    print(f"\n{'Group':<16} {'Seq':<5} {'Arrive(us)':<12} {'Wait(us)':<12} "
          f"{'Proc(us)':<10}")
    print("-" * 60)
    total_wait_multi = 0
    for group, seq, arrive, wait, proc in multi_queue_results:
        total_wait_multi += wait
        print(f"{group:<16} {seq:<5} {arrive:<12.1f} {wait:<12.2f} "
              f"{proc:<10.2f}")

    avg_wait_multi = total_wait_multi / len(multi_queue_results)
    print(f"\n  Average wait time: {avg_wait_multi:.2f} us")
    max_wait_multi = max(r[3] for r in multi_queue_results)
    print(f"  Max wait time:     {max_wait_multi:.2f} us")

    # Comparison
    if avg_wait_single > 0:
        improvement = ((avg_wait_single - avg_wait_multi) / avg_wait_single) * 100
    else:
        improvement = 0
    print(f"\n--- Comparison ---")
    print(f"  Single queue avg wait: {avg_wait_single:.2f} us")
    print(f"  Multi-queue avg wait:  {avg_wait_multi:.2f} us")
    print(f"  Wait time reduction:   {improvement:.1f}%")
    print(f"  Multi-queue eliminates cross-group HOL blocking entirely.")
    print()


# =============================================================================
# DEMO 5: Market Data Feed Simulator (Multicast Publisher/Subscriber)
# =============================================================================

def demo_market_data_feed():
    """Simulate a dual-feed multicast market data distribution system.

    Demonstrates sequenced messages, gap detection, and A/B line
    arbitration -- the core pattern used by exchanges like CME, Nasdaq.
    """
    print("=" * 70)
    print("DEMO 5: Market Data Feed Simulator (Dual-Feed Arbitration)")
    print("=" * 70)

    class MarketDataMessage:
        """A single market data message with sequence number."""
        def __init__(self, seq_num, symbol, msg_type, price, qty, timestamp_us):
            self.seq_num = seq_num
            self.symbol = symbol
            self.msg_type = msg_type  # "TRADE", "BBO", "DEPTH"
            self.price = price
            self.qty = qty
            self.timestamp_us = timestamp_us

        def __repr__(self):
            return (f"Seq={self.seq_num} {self.msg_type:<6} {self.symbol:<6} "
                    f"px={self.price:.2f} qty={self.qty} t={self.timestamp_us}us")

    class FeedPublisher:
        """Simulates an exchange multicast publisher with dual feeds."""
        def __init__(self):
            self.seq_num = 0
            self.symbols = ["AAPL", "MSFT", "GOOG", "AMZN", "TSLA"]

        def generate_messages(self, count):
            """Generate a stream of sequenced market data messages."""
            messages = []
            base_prices = {"AAPL": 185.50, "MSFT": 420.30, "GOOG": 175.20,
                           "AMZN": 195.80, "TSLA": 255.10}
            for i in range(count):
                self.seq_num += 1
                sym = self.symbols[i % len(self.symbols)]
                msg_type = ["TRADE", "BBO", "DEPTH"][i % 3]
                price = base_prices[sym] * (1 + random.uniform(-0.001, 0.001))
                qty = random.randint(100, 10000)
                timestamp = i * 50  # 50 us between messages
                msg = MarketDataMessage(self.seq_num, sym, msg_type, price,
                                        qty, timestamp)
                messages.append(msg)
            return messages

    class DualFeedReceiver:
        """Receives from Line A and Line B, performing arbitration."""
        def __init__(self):
            self.expected_seq = 1
            self.processed = []
            self.gaps_detected = 0
            self.recovered_from_b = 0
            self.line_a_used = 0
            self.line_b_used = 0

        def receive(self, line_a_msgs, line_b_msgs):
            """Process dual-feed with arbitration.

            For each expected sequence number, try Line A first.
            If missing from A, use Line B. If missing from both, record gap.
            """
            # Index messages by sequence number
            a_by_seq = {m.seq_num: m for m in line_a_msgs}
            b_by_seq = {m.seq_num: m for m in line_b_msgs}

            max_seq = max(
                max((m.seq_num for m in line_a_msgs), default=0),
                max((m.seq_num for m in line_b_msgs), default=0),
            )

            while self.expected_seq <= max_seq:
                seq = self.expected_seq
                if seq in a_by_seq:
                    self.processed.append(("A", a_by_seq[seq]))
                    self.line_a_used += 1
                elif seq in b_by_seq:
                    self.processed.append(("B", b_by_seq[seq]))
                    self.line_b_used += 1
                    self.recovered_from_b += 1
                else:
                    self.gaps_detected += 1
                    self.processed.append(("GAP", None))
                self.expected_seq += 1

    # Generate messages
    random.seed(123)
    publisher = FeedPublisher()
    all_messages = publisher.generate_messages(20)

    # Simulate network conditions: Line A loses some packets
    line_a_drop_indices = {3, 7, 12}  # these sequence numbers lost on A
    line_b_drop_indices = {15}         # this one lost on B

    line_a = [m for m in all_messages if m.seq_num not in line_a_drop_indices]
    line_b = [m for m in all_messages if m.seq_num not in line_b_drop_indices]

    print(f"\n--- Feed Publisher ---")
    print(f"  Total messages generated: {len(all_messages)}")
    print(f"  Line A delivered: {len(line_a)} (dropped seq: "
          f"{sorted(line_a_drop_indices)})")
    print(f"  Line B delivered: {len(line_b)} (dropped seq: "
          f"{sorted(line_b_drop_indices)})")

    # Receive and arbitrate
    receiver = DualFeedReceiver()
    receiver.receive(line_a, line_b)

    print(f"\n--- Arbitrated Feed (first 15 messages) ---")
    print(f"{'Line':<6} {'Seq':<5} {'Type':<7} {'Symbol':<7} "
          f"{'Price':<10} {'Qty':<7} {'Time(us)'}")
    print("-" * 60)
    for line, msg in receiver.processed[:15]:
        if msg:
            print(f"{line:<6} {msg.seq_num:<5} {msg.msg_type:<7} {msg.symbol:<7} "
                  f"{msg.price:<10.2f} {msg.qty:<7} {msg.timestamp_us}")
        else:
            print(f"{'GAP':<6} {'---':<5} {'---':<7} {'---':<7} "
                  f"{'---':<10} {'---':<7} ---")

    print(f"\n--- Arbitration Statistics ---")
    print(f"  Messages from Line A:    {receiver.line_a_used}")
    print(f"  Recovered from Line B:   {receiver.recovered_from_b}")
    print(f"  Unrecoverable gaps:      {receiver.gaps_detected}")
    print(f"  Total processed:         {len(receiver.processed)}")

    # Show latency advantage of kernel bypass vs kernel for this feed
    msgs_per_sec = 1_000_000 / 50  # 50 us between messages = 20k msg/s
    kernel_latency_us = 8.0
    bypass_latency_us = 0.5

    print(f"\n--- Latency Impact Analysis ---")
    print(f"  Feed rate: {msgs_per_sec:.0f} messages/second")
    print(f"  Kernel receive latency:  {kernel_latency_us:.1f} us/msg "
          f"({kernel_latency_us * msgs_per_sec / 1e6:.1f}s total processing/s)")
    print(f"  Bypass receive latency:  {bypass_latency_us:.1f} us/msg "
          f"({bypass_latency_us * msgs_per_sec / 1e6:.2f}s total processing/s)")
    print(f"  Latency advantage:       {kernel_latency_us - bypass_latency_us:.1f} us "
          f"per message ({kernel_latency_us / bypass_latency_us:.0f}x faster)")
    print(f"  At tick-to-trade: {kernel_latency_us - bypass_latency_us:.1f} us head "
          f"start per message is the difference between")
    print(f"  getting a fill and missing it entirely.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 71: MULTICAST OPTIMIZATION FOR LOW-LATENCY NETWORKING")
    print("=" * 70 + "\n")

    demo_multicast_ip_to_mac()
    demo_multicast_group_membership()
    demo_nic_multicast_filter()
    demo_hol_blocking()
    demo_market_data_feed()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Multicast IP-to-MAC mapping loses 5 bits, causing 32 IP addresses
       to share each MAC. HFT firms must choose group addresses carefully
       to avoid NIC-level collisions that waste CPU cycles on filtering.

    2. NIC hardware multicast filters have limited slots (32-4096).
       Exceeding the limit forces hash-based or promiscuous multicast
       mode, degrading filtering precision and adding software overhead.

    3. Kernel bypass (ef_vi, DPDK, Exanic) reduces multicast receive
       latency from ~5-15 us (kernel path) to ~0.5-2 us by eliminating
       interrupts, context switches, and buffer copies entirely.

    4. Head-of-line blocking occurs when multiple multicast groups share
       a single receive queue. Solutions: RSS/Flow Director per group,
       separate NICs per feed, or lock-free handoff to worker threads.

    5. Market data feeds use dual redundant multicast lines (A/B) with
       sequenced messages. Receivers arbitrate between lines for gap
       recovery. Kernel bypass is essential for competitive latency.

    6. PGM provides reliable multicast but adds NAK/retransmit latency.
       HFT firms prefer dual-feed arbitration and snapshot channels
       over PGM for recovery, as these offer more deterministic timing.

    7. IGMP snooping on switches is critical -- without it, multicast
       floods all ports like broadcast, wasting bandwidth. SSM (IGMPv3)
       is preferred for exchange feeds as they are single-source.

    8. The complete optimization stack for multicast in HFT:
       NIC hardware filters + kernel bypass + per-group queues +
       dedicated cores + careful multicast address selection.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1112 — Host Extensions for IP Multicasting: the 23-bit
#   IP-to-Ethernet multicast MAC mapping (01:00:5E prefix) —
#   https://www.rfc-editor.org/rfc/rfc1112
# - RFC 3208 — PGM Reliable Transport Protocol: NAK-based reliable
#   multicast — https://www.rfc-editor.org/rfc/rfc3208
# - RFC 3376 — IGMPv3: source-filtered group membership powering SSM
#   (S,G) joins — https://www.rfc-editor.org/rfc/rfc3376
# =============================================================================
