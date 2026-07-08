#!/usr/bin/env python3
"""
================================================================================
DAY 34: MULTICAST CONCEPTS - FOUNDATIONS FOR HIGH-FREQUENCY MARKET DATA
================================================================================

SECTION 1: MULTICAST OVERVIEW - ONE TO MANY
============================================

Multicast is a network delivery model where a single source sends data to a
GROUP of interested receivers simultaneously. Unlike unicast (one-to-one) or
broadcast (one-to-all), multicast delivers one-to-many ONLY to subscribers.

    Unicast (1:1)              Broadcast (1:ALL)          Multicast (1:N)
    +--------+                 +--------+                 +--------+
    | Source |                 | Source |                 | Source |
    +---+----+                 +---+----+                 +---+----+
        |                          |                          |
        v                      +---+---+               +-----+-----+
    +--------+                 |       |               |           |
    | Host A |              +--+--+ +--+--+         +--+--+     +--+--+
    +--------+              |All  | |All  |         |Sub A|     |Sub B|
                            |hosts| |hosts|         |(joined)   |(joined)
                            +-----+ +-----+         +-----+     +-----+
                                                    Host C: not joined,
                                                    never receives traffic

In HFT environments, exchanges like CME, NYSE ARCA, and NASDAQ use multicast
to distribute market data feeds. A single feed handler at the exchange sends
price updates once, and hundreds of trading firms receive them simultaneously
with minimal additional network load.

Why multicast matters for trading:
  - Latency:    One packet serves all subscribers (no per-client copy overhead)
  - Fairness:   All subscribers receive data at the same time
  - Bandwidth:  Exchange sends N updates once, not once per subscriber
  - Scalability: Adding a new trading firm does not increase exchange load

INTERVIEW: Q: Why do exchanges use multicast instead of TCP for market data?
           A: Multicast enables simultaneous delivery to all participants with
              a single transmission, ensuring fairness (no subscriber gets data
              before another due to connection ordering). TCP would require the
              exchange to maintain thousands of individual connections and send
              each update thousands of times, increasing latency variance and
              bandwidth consumption. Additionally, UDP multicast avoids TCP
              head-of-line blocking -- a stale quote should never delay the
              next one.

INTERVIEW: Q: What is the fundamental difference between broadcast and multicast?
           A: Broadcast (255.255.255.255 or subnet broadcast) reaches ALL hosts
              on the network segment, forcing every NIC to process the frame.
              Multicast reaches only hosts that have explicitly joined the group
              via IGMP. Non-subscribers discard multicast frames at the NIC level
              (hardware filtering), saving CPU cycles.


SECTION 2: CLASS D ADDRESS SPACE
=================================

IPv4 reserves the Class D range for multicast: 224.0.0.0 through 239.255.255.255.
The first four bits of a Class D address are always 1110.

    Bit layout of a Class D address:
    +----+----+----+----+----+----+----+----+---...---+
    | 1  | 1  | 1  | 0  |        28-bit Group ID     |
    +----+----+----+----+----+----+----+----+---...---+
     \________/          \___________________________/
      Class D               2^28 = 268 million groups
      prefix

    IANA Multicast Address Allocation:
    +------------------+----------------------------------------------+
    | Range            | Purpose                                      |
    +------------------+----------------------------------------------+
    | 224.0.0.0/24     | Local Network Control (TTL=1, not forwarded) |
    |   224.0.0.1      |   All Hosts on this subnet                   |
    |   224.0.0.2      |   All Multicast Routers                      |
    |   224.0.0.5      |   OSPF All Routers                           |
    |   224.0.0.6      |   OSPF Designated Routers                    |
    |   224.0.0.22     |   IGMPv3                                     |
    +------------------+----------------------------------------------+
    | 224.0.1.0/24     | Internetwork Control (can be forwarded)      |
    |   224.0.1.1      |   NTP                                        |
    +------------------+----------------------------------------------+
    | 232.0.0.0/8      | Source-Specific Multicast (SSM)              |
    +------------------+----------------------------------------------+
    | 233.0.0.0/8      | GLOP Addressing (AS-based)                   |
    +------------------+----------------------------------------------+
    | 239.0.0.0/8      | Administratively Scoped (private/internal)   |
    +------------------+----------------------------------------------+

    HFT-relevant: Exchanges typically use 239.x.x.x (administratively scoped)
    for their market data feeds within their network. Example groups:
      - CME Group market data: 224.0.28.x range
      - Many proprietary feeds use 239.x.x.x for internal distribution

INTERVIEW: Q: A candidate says "239.1.1.1 is a multicast address." How do you
              verify this programmatically?
           A: Check that the first octet is in range [224, 239] inclusive, or
              equivalently, that (ip >> 28) == 0xE (the top 4 bits are 1110).
              In Python: (first_octet & 0xF0) == 0xE0.

INTERVIEW: Q: What is the 239.0.0.0/8 range used for and why is it relevant
              to trading infrastructure?
           A: 239.0.0.0/8 is the administratively scoped range, analogous to
              RFC 1918 private unicast addresses. Organizations use this range
              for internal multicast without risk of conflict with globally
              assigned groups. Trading firms use it for internal market data
              redistribution, risk broadcasts, and position updates.


SECTION 3: MULTICAST MAC ADDRESS MAPPING
==========================================

When a multicast IP packet hits the Ethernet layer, it must be mapped to a
multicast MAC address. IEEE reserved the OUI prefix 01:00:5E for this purpose.
However, only 23 of the 28 group ID bits are mapped into the MAC -- the upper
5 bits are lost, creating a 32:1 address ambiguity.

    IPv4 Multicast Address (32 bits):
    +----+---+------------------------+
    |1110| 5 |     23-bit group ID    |
    +----+---+------------------------+
         |   |                        |
         |   | LOST (not in MAC)      |
         |   v                        |
    +----+---+------------------------+
    |01:00:5E|0+    23 bits           |
    +--------+------------------------+
    Multicast MAC Address (48 bits)

    Mapping example:
      IP:  239.1.1.1     = 1110 1111.0000 0001.0000 0001.0000 0001
      MAC: 01:00:5E:01:01:01
                          (lower 23 bits: 000 0001.0000 0001.0000 0001)

    Ambiguity example -- these two IPs map to the SAME MAC:
      IP:  239.1.1.1     -> 01:00:5E:01:01:01
      IP:  239.129.1.1   -> 01:00:5E:01:01:01
      (differ only in bit 24, which is in the lost 5 bits)

    This means a NIC subscribed to 239.1.1.1 will also receive frames
    destined for 239.129.1.1. The IP layer must filter out unwanted groups.

INTERVIEW: Q: Explain the multicast MAC address ambiguity problem. Why does
              it matter in a trading environment?
           A: Only 23 of 28 multicast group bits are encoded in the Ethernet
              MAC address, so 32 different multicast groups map to the same
              MAC. The NIC cannot distinguish them at the hardware level and
              passes all 32 groups up to the IP stack. In a high-throughput
              market data environment with many multicast groups, this causes
              unnecessary CPU load as the kernel must discard packets for
              groups the application did not join. Network architects must be
              aware of this when assigning multicast addresses to avoid
              collisions in the lower 23 bits.


SECTION 4: TTL AND ADMINISTRATIVE SCOPING
===========================================

The TTL (Time To Live) field in the IP header controls how far a multicast
packet can travel. Each router decrements the TTL; when it reaches 0, the
packet is discarded.

    +-------+----------------------------------------------------+
    | TTL   | Scope                                              |
    +-------+----------------------------------------------------+
    |   0   | Restricted to same host (loopback)                 |
    |   1   | Restricted to same subnet (link-local)             |
    |  <32  | Restricted to same site/organization               |
    |  <64  | Restricted to same region                          |
    | <128  | Restricted to same continent                       |
    | <255  | Unrestricted (global, but practically limited)     |
    +-------+----------------------------------------------------+

Administrative scoping (RFC 2365) uses address ranges rather than TTL to
define scope boundaries. The 239.0.0.0/8 range is divided into:
  - 239.255.0.0/16: Site-local scope
  - 239.192.0.0/14: Organization-local scope
  - 239.0.0.0/10:   Local scope (reserved)

For HFT: Market data feeds are typically scoped to TTL=1 or TTL=32 to keep
traffic within the exchange network or the firm's data center. A feed handler
receiving CME data would re-multicast it internally with TTL=1 so it stays
on the local segment.

INTERVIEW: Q: Why would a trading firm set TTL=1 on internal multicast feeds?
           A: TTL=1 ensures the multicast packet never leaves the local subnet.
              This provides network isolation (market data does not leak to
              other segments), reduces unnecessary router processing, and is
              a defense-in-depth measure. In colocation environments with
              multiple tenants on shared infrastructure, TTL scoping prevents
              accidental data leakage.


SECTION 5: DELIVERY MODELS - ASM AND SSM
==========================================

Any-Source Multicast (ASM):
  - The original model (RFC 1112)
  - Any host can send to a multicast group
  - Receivers join a group (*,G) without specifying the source
  - Requires a Rendezvous Point (RP) for source discovery (PIM-SM)
  - Group address alone identifies the session

Source-Specific Multicast (SSM):
  - Defined in RFC 4607, uses 232.0.0.0/8
  - Receivers join a (S,G) channel: specific source + group
  - No RP needed; the source is known a priori
  - Eliminates source spoofing attacks
  - More efficient: no shared tree construction

    ASM Join:                        SSM Join:
    +----------+                     +----------+
    | Receiver |                     | Receiver |
    | join(*,G)|                     |join(S,G) |
    +----+-----+                     +----+-----+
         |                                |
         v                                v
    Any source can                   Only source S
    send to group G                  can send to (S,G)

For HFT: SSM is preferred for exchange feeds because the source (exchange
feed handler) is always known. SSM prevents unauthorized sources from
injecting data into the multicast group, which is critical for market data
integrity. CME and other exchanges publish their source IPs for SSM joins.

INTERVIEW: Q: Why is SSM preferred over ASM for exchange market data feeds?
           A: SSM binds the multicast channel to a specific source address,
              so only the exchange's authorized feed handler can send data
              to that channel. This prevents spoofing attacks where a
              malicious actor could inject false quotes into an ASM group.
              SSM also eliminates the need for Rendezvous Points, reducing
              join latency and protocol complexity. The receiver specifies
              (Source, Group) directly via IGMPv3.


SECTION 6: HFT AND MULTICAST
==============================

Market data distribution architecture at a typical exchange:

    +------------------+
    | Matching Engine   |
    +--------+---------+
             |
    +--------v---------+
    | Feed Handler      |  Encodes trades/quotes into multicast UDP
    +--------+---------+
             |
    +--------v---------+     239.x.x.x : Group A (Equities)
    | Multicast Network | --> 239.x.x.y : Group B (Options)
    +---+----+----+----+     239.x.x.z : Group C (Futures)
        |    |    |
    +---v-+--v-+--v---+
    |Firm1|Firm2|Firm3 |     All receive simultaneously
    +-----+----+------+

Key design considerations for HFT multicast:
  1. Kernel bypass: Firms use DPDK, Solarflare OpenOnload, or Mellanox VMA
     to receive multicast directly in userspace, bypassing the kernel stack
  2. NIC hardware filtering: Modern NICs can filter multicast groups in
     hardware (perfect filtering vs hash-based filtering)
  3. Feed arbitration: Exchanges send data on A and B feeds (redundant
     multicast groups). The receiver arbitrates between them, taking the
     first copy of each sequence-numbered message
  4. Gap detection: Sequence numbers in market data detect dropped packets;
     gaps trigger retransmission requests via TCP

INTERVIEW: Q: What is feed arbitration and why do exchanges use A/B feeds?
           A: Exchanges multicast identical market data on two separate
              multicast groups (A feed and B feed) for redundancy. The
              receiver monitors both feeds simultaneously, tracking sequence
              numbers. For each message, it accepts whichever copy arrives
              first. If a gap is detected on one feed, the other feed may
              fill it. This provides resilience against packet loss on any
              single multicast path without the latency cost of
              retransmission.

INTERVIEW: Q: How does kernel bypass improve multicast receive performance?
           A: Standard multicast reception traverses: NIC -> driver ->
              kernel IP stack -> socket buffer -> userspace read(). Kernel
              bypass (e.g., Solarflare OpenOnload) maps the NIC's receive
              ring directly into userspace memory. The application polls the
              ring buffer directly, eliminating context switches, interrupt
              overhead, and memory copies. This can reduce median latency
              from ~10us to ~1us for market data reception.

================================================================================
"""

import socket
import struct
import threading
import time
import sys


# ---------------------------------------------------------------------------
# DEMO 1: Multicast Address Analysis
# ---------------------------------------------------------------------------

def demo_1_multicast_address_analysis():
    """Classify IPv4 addresses: unicast, multicast, broadcast. Validate ranges."""
    print("\n" + "=" * 70)
    print("DEMO 1: Multicast Address Analysis")
    print("=" * 70)

    def ip_to_int(ip_str):
        """Convert dotted-decimal IP to 32-bit integer."""
        parts = [int(p) for p in ip_str.split(".")]
        return (parts[0] << 24) | (parts[1] << 16) | (parts[2] << 8) | parts[3]

    def is_multicast(ip_str):
        """Check if address is in Class D range (224.0.0.0 - 239.255.255.255)."""
        first_octet = int(ip_str.split(".")[0])
        return 224 <= first_octet <= 239

    def classify_address(ip_str):
        """Classify an IPv4 address by type."""
        first_octet = int(ip_str.split(".")[0])
        ip_int = ip_to_int(ip_str)

        if ip_int == 0xFFFFFFFF:
            return "LIMITED BROADCAST"
        elif first_octet == 0:
            return "THIS NETWORK"
        elif first_octet == 127:
            return "LOOPBACK"
        elif 1 <= first_octet <= 126:
            return "CLASS A UNICAST"
        elif 128 <= first_octet <= 191:
            return "CLASS B UNICAST"
        elif 192 <= first_octet <= 223:
            return "CLASS C UNICAST"
        elif 224 <= first_octet <= 239:
            return "CLASS D MULTICAST"
        else:
            return "CLASS E RESERVED"

    def multicast_subrange(ip_str):
        """Identify the IANA sub-range for a multicast address."""
        if not is_multicast(ip_str):
            return "NOT MULTICAST"
        ip_int = ip_to_int(ip_str)
        first_octet = int(ip_str.split(".")[0])

        if ip_int & 0xFFFFFF00 == 0xE0000000:  # 224.0.0.0/24
            return "Local Network Control Block (link-local, TTL=1)"
        elif ip_int & 0xFFFFFF00 == 0xE0000100:  # 224.0.1.0/24
            return "Internetwork Control Block (can be forwarded)"
        elif first_octet == 232:
            return "Source-Specific Multicast (SSM, RFC 4607)"
        elif first_octet == 233:
            return "GLOP Addressing (AS-based, RFC 3180)"
        elif first_octet == 239:
            return "Administratively Scoped (private, RFC 2365)"
        else:
            return "IANA assigned / transient groups"

    test_addresses = [
        "10.0.0.1",
        "192.168.1.1",
        "224.0.0.1",
        "224.0.0.5",
        "224.0.1.1",
        "232.1.1.1",
        "233.5.5.5",
        "239.1.1.1",
        "239.255.255.250",
        "240.0.0.1",
        "255.255.255.255",
    ]

    print(f"\n  {'Address':<22} {'Classification':<22} {'Multicast Sub-range'}")
    print("  " + "-" * 80)
    for addr in test_addresses:
        cls = classify_address(addr)
        sub = multicast_subrange(addr) if is_multicast(addr) else "--"
        print(f"  {addr:<22} {cls:<22} {sub}")

    # Validate the Class D prefix bit pattern
    print("\n  Verifying Class D bit pattern (top 4 bits = 1110):")
    for addr in ["224.0.0.0", "239.255.255.255", "240.0.0.0"]:
        ip_int = ip_to_int(addr)
        top4 = (ip_int >> 28) & 0xF
        is_class_d = top4 == 0xE
        print(f"    {addr:<20} top 4 bits = {top4:#04x} ({top4:04b})  Class D: {is_class_d}")


# ---------------------------------------------------------------------------
# DEMO 2: Multicast MAC Address Mapping
# ---------------------------------------------------------------------------

def demo_2_multicast_mac_mapping():
    """Map multicast IPs to Ethernet MAC addresses, showing 23-bit ambiguity."""
    print("\n" + "=" * 70)
    print("DEMO 2: Multicast MAC Address Mapping (IP -> 01:00:5E:xx:xx:xx)")
    print("=" * 70)

    def ip_to_multicast_mac(ip_str):
        """Convert multicast IP to its IEEE 802.3 MAC address."""
        parts = [int(p) for p in ip_str.split(".")]
        # Take lower 23 bits of the IP address
        # Byte 2 of IP (parts[1]) contributes its lower 7 bits
        # Bytes 3 and 4 (parts[2], parts[3]) contribute all 8 bits each
        mac_byte3 = parts[1] & 0x7F  # mask off the top bit (bit 24)
        mac_byte4 = parts[2]
        mac_byte5 = parts[3]
        return f"01:00:5E:{mac_byte3:02X}:{mac_byte4:02X}:{mac_byte5:02X}"

    def show_bit_mapping(ip_str):
        """Show the bit-level mapping from IP to MAC."""
        parts = [int(p) for p in ip_str.split(".")]
        ip_int = (parts[0] << 24) | (parts[1] << 16) | (parts[2] << 8) | parts[3]
        lower_23 = ip_int & 0x7FFFFF
        lost_5 = (ip_int >> 23) & 0x1F
        return lower_23, lost_5

    print("\n  Standard mappings:")
    print(f"  {'Multicast IP':<22} {'Mapped MAC':<22} {'Lower 23 bits':<16} {'Lost 5 bits'}")
    print("  " + "-" * 75)

    test_ips = [
        "224.0.0.1",      # All Hosts
        "224.0.0.5",      # OSPF All Routers
        "224.0.0.22",     # IGMPv3
        "239.1.1.1",      # Admin scoped
        "239.255.255.250", # SSDP-like
        "232.10.20.30",   # SSM range
    ]

    for ip in test_ips:
        mac = ip_to_multicast_mac(ip)
        lower23, lost5 = show_bit_mapping(ip)
        print(f"  {ip:<22} {mac:<22} 0x{lower23:06X}          0b{lost5:05b}")

    # Demonstrate the ambiguity problem
    print("\n  --- Ambiguity Demonstration ---")
    print("  These multicast IPs all map to the SAME MAC address:")
    print()

    base_lower23 = 0x010101  # target: lower 23 bits
    colliding_ips = []
    for lost_bits in range(32):
        full_28 = (lost_bits << 23) | base_lower23
        ip_int = (0xE << 28) | full_28  # prepend 1110
        o1 = (ip_int >> 24) & 0xFF
        o2 = (ip_int >> 16) & 0xFF
        o3 = (ip_int >> 8) & 0xFF
        o4 = ip_int & 0xFF
        colliding_ips.append(f"{o1}.{o2}.{o3}.{o4}")

    target_mac = ip_to_multicast_mac(colliding_ips[0])
    print(f"  Target MAC: {target_mac}")
    print(f"  Total colliding IPs: {len(colliding_ips)}")
    for i, ip in enumerate(colliding_ips[:8]):
        print(f"    [{i+1:2d}] {ip}")
    print(f"    ... and {len(colliding_ips) - 8} more")

    print("\n  [HFT Impact] In a dense market data environment with many groups,")
    print("  MAC-level collisions force the kernel to filter unwanted packets,")
    print("  wasting CPU cycles. Network architects must check lower-23-bit")
    print("  uniqueness when assigning multicast group addresses.")


# ---------------------------------------------------------------------------
# DEMO 3: TTL Scoping Demonstration
# ---------------------------------------------------------------------------

def demo_3_ttl_scoping():
    """Show TTL-based scoping for multicast packets."""
    print("\n" + "=" * 70)
    print("DEMO 3: TTL Scoping for Multicast")
    print("=" * 70)

    scoping_table = [
        (0,   "Host-local",        "Same host only (loopback)"),
        (1,   "Link-local",        "Same subnet, not forwarded by any router"),
        (15,  "Site-local",        "Within an organization's site boundary"),
        (31,  "Site-local (max)",  "Conventional site boundary limit"),
        (32,  "Region-local",      "Can cross site boundaries within a region"),
        (63,  "Region-local (max)","Conventional region boundary limit"),
        (64,  "Continent-local",   "Can cross regional boundaries"),
        (127, "Continent (max)",   "Conventional continental limit"),
        (128, "Global",            "Can cross continental boundaries"),
        (255, "Unrestricted",      "Maximum hop count, global reach"),
    ]

    print(f"\n  {'TTL':<6} {'Scope Name':<22} {'Description'}")
    print("  " + "-" * 70)
    for ttl, scope, desc in scoping_table:
        print(f"  {ttl:<6} {scope:<22} {desc}")

    # Demonstrate setting TTL on a socket
    print("\n  --- Socket TTL Configuration ---")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for ttl_val in [1, 16, 32, 128, 255]:
            ttl_packed = struct.pack("B", ttl_val)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, ttl_packed)
            actual_ttl = struct.unpack(
                "B", sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            )[0]
            print(f"  Set TTL={ttl_val:<4} -> Confirmed: {actual_ttl}")
    finally:
        sock.close()

    # Administrative scoping ranges
    print("\n  --- Administrative Scoping (RFC 2365) ---")
    admin_ranges = [
        ("239.0.0.0/10",   "Local Scope",         "Reserved, not yet assigned"),
        ("239.192.0.0/14", "Organization-Local",   "Internal to an organization"),
        ("239.255.0.0/16", "Site-Local Scope",     "Within a single site"),
    ]
    print(f"\n  {'Range':<20} {'Scope':<24} {'Usage'}")
    print("  " + "-" * 65)
    for rng, scope, usage in admin_ranges:
        print(f"  {rng:<20} {scope:<24} {usage}")

    print("\n  [HFT Note] Trading firms typically use TTL=1 for internal feeds")
    print("  and 239.255.x.x (site-local) addresses for market data redistribution")
    print("  within a single data center. This keeps traffic strictly contained.")


# ---------------------------------------------------------------------------
# DEMO 4: Multicast Group Join and Communication
# ---------------------------------------------------------------------------

def demo_4_multicast_join_and_send():
    """Join a multicast group via IP_ADD_MEMBERSHIP, send and receive data."""
    print("\n" + "=" * 70)
    print("DEMO 4: Multicast Group Join (IP_ADD_MEMBERSHIP)")
    print("=" * 70)

    MCAST_GROUP = "239.255.42.99"
    MCAST_PORT = 15042
    MESSAGES = [
        b"TRADE|AAPL|150.25|100|BUY",
        b"QUOTE|MSFT|310.50|310.55|200x300",
        b"TRADE|GOOG|2801.00|50|SELL",
    ]

    received_messages = []
    receiver_ready = threading.Event()
    done = threading.Event()

    def receiver_thread():
        """Receive multicast messages after joining the group."""
        recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)

        recv_sock.bind(("", MCAST_PORT))

        # Join the multicast group on the loopback interface
        # struct ip_mreq: multicast_group (4 bytes) + interface (4 bytes)
        mreq = struct.pack(
            "4s4s",
            socket.inet_aton(MCAST_GROUP),
            socket.inet_aton("127.0.0.1"),
        )
        recv_sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        recv_sock.settimeout(3.0)

        receiver_ready.set()

        while not done.is_set():
            try:
                data, addr = recv_sock.recvfrom(1024)
                received_messages.append((data, addr))
                if len(received_messages) >= len(MESSAGES):
                    break
            except socket.timeout:
                break

        # Leave the group
        recv_sock.setsockopt(socket.IPPROTO_IP, socket.IP_DROP_MEMBERSHIP, mreq)
        recv_sock.close()

    # Start receiver
    t = threading.Thread(target=receiver_thread, daemon=True)
    t.start()
    receiver_ready.wait(timeout=2.0)

    # Send messages
    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    # Set TTL=1 (link-local) and enable loopback so we receive our own packets
    send_sock.setsockopt(
        socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, struct.pack("B", 1)
    )
    send_sock.setsockopt(
        socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, struct.pack("B", 1)
    )
    # Bind to loopback interface for sending
    send_sock.setsockopt(
        socket.IPPROTO_IP,
        socket.IP_MULTICAST_IF,
        socket.inet_aton("127.0.0.1"),
    )

    print(f"\n  Multicast Group:   {MCAST_GROUP}")
    print(f"  Port:              {MCAST_PORT}")
    print(f"  Interface:         127.0.0.1 (loopback)")
    print(f"  TTL:               1 (link-local)")
    print()

    print("  --- Sending Messages ---")
    for i, msg in enumerate(MESSAGES):
        send_sock.sendto(msg, (MCAST_GROUP, MCAST_PORT))
        print(f"  Sent [{i+1}]: {msg.decode()}")
        time.sleep(0.05)

    send_sock.close()

    # Wait for receiver
    done.set()
    t.join(timeout=3.0)

    print("\n  --- Received Messages ---")
    if received_messages:
        for i, (data, addr) in enumerate(received_messages):
            print(f"  Recv [{i+1}] from {addr[0]}:{addr[1]}: {data.decode()}")
    else:
        print("  (No messages received -- multicast loopback may be disabled")
        print("   on this system. This is expected in some environments.)")

    print("\n  Socket options used:")
    print("    IP_ADD_MEMBERSHIP  - Join the multicast group (IGMP join)")
    print("    IP_DROP_MEMBERSHIP - Leave the multicast group (IGMP leave)")
    print("    IP_MULTICAST_TTL   - Set TTL for outgoing multicast packets")
    print("    IP_MULTICAST_LOOP  - Enable/disable loopback of own packets")
    print("    IP_MULTICAST_IF    - Set outgoing interface for multicast")


# ---------------------------------------------------------------------------
# DEMO 5: Multicast Address Space Map with IANA Allocations
# ---------------------------------------------------------------------------

def demo_5_multicast_address_space_map():
    """Visualize the multicast address space and IANA allocations."""
    print("\n" + "=" * 70)
    print("DEMO 5: Multicast Address Space Map (IANA Allocations)")
    print("=" * 70)

    allocations = [
        (224, 224, "Local Network Control",    "Link-local, TTL=1, OSPF/VRRP/IGMP"),
        (225, 231, "IANA Assigned / Transient", "Various protocols and applications"),
        (232, 232, "Source-Specific Multicast", "SSM (RFC 4607), known source required"),
        (233, 233, "GLOP Addressing",          "AS-number embedded (RFC 3180)"),
        (234, 238, "IANA Assigned / Transient", "Various, some reserved for protocols"),
        (239, 239, "Admin Scoped (Private)",   "Like RFC1918 for multicast, HFT feeds"),
    ]

    print("\n  MULTICAST ADDRESS SPACE: 224.0.0.0 -- 239.255.255.255")
    print("  " + "=" * 66)

    bar_width = 48
    total_range = 16  # 224-239

    for start, end, name, desc in allocations:
        span = end - start + 1
        bar_len = max(1, int((span / total_range) * bar_width))
        offset = int(((start - 224) / total_range) * bar_width)

        range_str = f"{start}.x.x.x" if start == end else f"{start}-{end}.x.x.x"

        print(f"\n  {range_str:<16} {name}")
        bar = " " * offset + "[" + "#" * bar_len + "]"
        print(f"  {bar}")
        print(f"  {'':>16} {desc}")

    # Scale bar
    print("\n  " + "-" * 66)
    scale = "  "
    for i in range(224, 240):
        scale += f"{i:<3} "
    print(scale)
    print("  " + "^" * 48)
    print("  " + "Class D Multicast Range (first octet)")

    # HFT-relevant group assignments
    print("\n  --- Typical Exchange Multicast Group Assignments ---")
    print()
    exchange_groups = [
        ("CME Group (Globex)",   "224.0.28.x / 224.0.31.x", "Market data, incremental + snapshot"),
        ("NYSE Arca",            "224.0.59.x",               "OpenBook Ultra, integrated feed"),
        ("NASDAQ ITCH",          "233.54.12.x",              "TotalView ITCH market data"),
        ("OPRA (Options)",       "233.43.202.x",             "Options price reporting"),
        ("Internal (Firm)",      "239.192.x.x",              "Organization-local redistribution"),
    ]

    print(f"  {'Exchange':<24} {'Group Range':<26} {'Usage'}")
    print("  " + "-" * 72)
    for exch, grp, usage in exchange_groups:
        print(f"  {exch:<24} {grp:<26} {usage}")

    print("\n  [HFT Design Pattern] Feed Architecture:")
    print("    1. Exchange publishes on assigned multicast groups (e.g., 224.0.28.x)")
    print("    2. Colo feed handler receives raw feed, normalizes it")
    print("    3. Handler re-publishes on internal groups (239.x.x.x, TTL=1)")
    print("    4. Trading engines subscribe to internal groups for low latency")
    print("    5. A/B feed arbitration ensures no message gaps")


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 34: MULTICAST CONCEPTS")
    print("  Targeting: HRT, Jane Street, Jump Trading Interviews")
    print("=" * 70)

    demo_1_multicast_address_analysis()
    demo_2_multicast_mac_mapping()
    demo_3_ttl_scoping()
    demo_4_multicast_join_and_send()
    demo_5_multicast_address_space_map()

    print("\n" + "=" * 70)
    print("  KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. Multicast (Class D: 224.0.0.0 - 239.255.255.255) delivers one-to-many
     to subscribed receivers only, unlike broadcast which hits all hosts.
     Exchanges use it for fair, simultaneous market data distribution.

  2. Multicast MAC mapping uses 01:00:5E + lower 23 bits of the group IP.
     Five bits are lost, causing 32:1 address ambiguity at the Ethernet
     layer. NICs may receive unwanted groups sharing the same lower 23 bits.

  3. TTL scoping (0=host, 1=link, <32=site) and administrative scoping
     (239.0.0.0/8) control multicast reach. HFT systems use TTL=1 and
     239.x.x.x to keep market data within the local network segment.

  4. SSM (Source-Specific Multicast, 232.0.0.0/8) binds channels to known
     sources, preventing spoofing. Exchanges publish source IPs for SSM
     joins, ensuring only authorized feed handlers can send market data.

  5. IP_ADD_MEMBERSHIP (IGMP join) subscribes a socket to a multicast
     group. The kernel sends an IGMP report to the local router, which
     updates its multicast forwarding table to deliver traffic to this host.

  6. Exchange A/B feed arbitration uses two redundant multicast groups with
     sequence-numbered messages. The receiver takes the first copy of each
     message from either feed, providing resilience without retransmission
     latency. Kernel bypass (DPDK, OpenOnload) further reduces receive path
     to sub-microsecond latency.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1112 — Host Extensions for IP Multicasting: the multicast
#   service model, group membership, and 224.0.0.0/4 addressing —
#   https://www.rfc-editor.org/rfc/rfc1112
# - RFC 5771 — IANA Guidelines for IPv4 Multicast Address Assignments:
#   how the multicast range is carved into link-local, GLOP, SSM, etc —
#   https://www.rfc-editor.org/rfc/rfc5771
# - RFC 2365 — Administratively Scoped IP Multicast: the private
#   239.0.0.0/8 scope used for internal (e.g. exchange) feeds —
#   https://www.rfc-editor.org/rfc/rfc2365
# =============================================================================
