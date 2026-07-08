"""
Day 6: Addressing Fundamentals
===============================
Computer Networks for HFT -- Phase 1 Fundamentals

Topics Covered:
    1. MAC Addresses (Layer 2)
    2. IP Addresses (Layer 3) -- IPv4 and IPv6
    3. Port Numbers (Layer 4)
    4. ARP (Address Resolution Protocol)
    5. Subnetting and CIDR

=============================================================================
SECTION 1: MAC ADDRESSES (Layer 2 -- Data Link)
=============================================================================

Format: 6 bytes (48 bits), written as hex pairs separated by colons or dashes.
    Example: 00:1A:2B:3C:4D:5E

    +------------------------+------------------------+
    |   OUI (3 bytes)        |   NIC-specific (3 bytes)|
    |   Organizationally     |   Assigned by vendor    |
    |   Unique Identifier    |                         |
    +------------------------+------------------------+
    Byte 0   Byte 1  Byte 2   Byte 3  Byte 4  Byte 5

    Bit 0 of Byte 0 (LSB):
        0 = Unicast
        1 = Multicast

    Bit 1 of Byte 0:
        0 = Globally unique (OUI enforced)
        1 = Locally administered

    Special addresses:
        FF:FF:FF:FF:FF:FF = Broadcast (all hosts on LAN)
        01:00:5E:xx:xx:xx = IPv4 multicast
        33:33:xx:xx:xx:xx = IPv6 multicast

HFT relevance:
    - Kernel bypass (DPDK, Solarflare OpenOnload) often requires configuring
      MAC filters directly. Know how to parse and validate MACs.
    - Multicast MACs are critical for market data feeds (UDP multicast).
    - NIC teaming/bonding uses locally-administered MACs.

=============================================================================
SECTION 2: IP ADDRESSES (Layer 3 -- Network)
=============================================================================

IPv4: 32 bits, dotted decimal notation.
    Example: 192.168.1.100
    Network part + Host part, separated by subnet mask.

    +--------+--------+--------+--------+
    |  Octet 1 | Octet 2 | Octet 3 | Octet 4 |
    +--------+--------+--------+--------+
    192      . 168     . 1       . 100

    CIDR notation: 192.168.1.0/24
        /24 means first 24 bits are network, last 8 bits are host.
        Subnet mask: 255.255.255.0

    Private ranges (RFC 1918):
        10.0.0.0/8       (10.0.0.0 - 10.255.255.255)
        172.16.0.0/12    (172.16.0.0 - 172.31.255.255)
        192.168.0.0/16   (192.168.0.0 - 192.168.255.255)

IPv6: 128 bits, hex colon notation.
    Example: 2001:0db8:85a3:0000:0000:8a2e:0370:7334
    Compressed: 2001:db8:85a3::8a2e:370:7334

HFT relevance:
    - Most HFT networks use private IPv4 with careful subnetting.
    - Multicast group IPs (224.0.0.0/4) are used for market data distribution.
    - Understanding CIDR is essential for firewall rules, routing tables,
      and network segmentation between trading and non-trading traffic.

=============================================================================
SECTION 3: PORT NUMBERS (Layer 4 -- Transport)
=============================================================================

16-bit unsigned integer: 0-65535

    +------------------+------------------+
    | Source Port       | Destination Port  |
    | (ephemeral)       | (well-known/app)  |
    +------------------+------------------+

    Ranges:
        0-1023:       Well-known (privileged, require root)
        1024-49151:   Registered (assigned by IANA)
        49152-65535:  Ephemeral/dynamic (OS-assigned for client connections)

    Key ports for trading systems:
        22   = SSH (remote access to trading servers)
        53   = DNS
        80   = HTTP
        443  = HTTPS (REST APIs for some venues)
        123  = NTP (time sync -- critical for HFT)
        319  = PTP event messages (IEEE 1588 precision time)
        320  = PTP general messages
        4789 = VXLAN (overlay networks in DC)

    The (src_ip, src_port, dst_ip, dst_port, protocol) 5-tuple uniquely
    identifies a network flow. This is what ECMP hashes on for load
    balancing across spine switches.

=============================================================================
SECTION 4: ARP (Address Resolution Protocol)
=============================================================================

ARP resolves IPv4 addresses to MAC addresses on the local network.
Required because Ethernet frames need destination MAC, but applications
only know destination IP.

ARP Request/Reply Process:

    Host A (10.0.0.1)                          Host B (10.0.0.2)
    MAC: AA:AA:AA:AA:AA:AA                     MAC: BB:BB:BB:BB:BB:BB

    1. A wants to send to 10.0.0.2 but does not know B's MAC.

    2. A sends ARP Request (broadcast):
       +--------------------------------------------------+
       | Dst MAC: FF:FF:FF:FF:FF:FF (broadcast)           |
       | Src MAC: AA:AA:AA:AA:AA:AA                       |
       | EtherType: 0x0806 (ARP)                          |
       |  Operation: REQUEST (1)                          |
       |  Sender MAC: AA:AA:AA:AA:AA:AA                   |
       |  Sender IP:  10.0.0.1                            |
       |  Target MAC: 00:00:00:00:00:00 (unknown)         |
       |  Target IP:  10.0.0.2                            |
       +--------------------------------------------------+
       -----> Broadcast to all hosts on LAN

    3. All hosts receive; only B (10.0.0.2) replies.

    4. B sends ARP Reply (unicast):
       +--------------------------------------------------+
       | Dst MAC: AA:AA:AA:AA:AA:AA (A's MAC)             |
       | Src MAC: BB:BB:BB:BB:BB:BB                       |
       | EtherType: 0x0806 (ARP)                          |
       |  Operation: REPLY (2)                            |
       |  Sender MAC: BB:BB:BB:BB:BB:BB                   |
       |  Sender IP:  10.0.0.2                            |
       |  Target MAC: AA:AA:AA:AA:AA:AA                   |
       |  Target IP:  10.0.0.1                            |
       +--------------------------------------------------+
       -----> Unicast directly to A

    5. A caches: 10.0.0.2 -> BB:BB:BB:BB:BB:BB in ARP table.
       Future packets to 10.0.0.2 use cached MAC (no ARP needed).

ARP Packet Format (28 bytes for IPv4-over-Ethernet):

    Offset  Size   Field
    0       2      Hardware type (1 = Ethernet)
    2       2      Protocol type (0x0800 = IPv4)
    4       1      Hardware address length (6 for Ethernet)
    5       1      Protocol address length (4 for IPv4)
    6       2      Operation (1 = request, 2 = reply)
    8       6      Sender hardware address (MAC)
    14      4      Sender protocol address (IP)
    18      6      Target hardware address (MAC)
    24      4      Target protocol address (IP)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why is ARP a security risk?
A1: ARP has NO authentication. Any host can send unsolicited ARP replies
    (gratuitous ARP) claiming to own any IP address. This enables:
    - ARP spoofing/poisoning: attacker sends fake ARP replies mapping the
      gateway IP to the attacker's MAC, becoming a man-in-the-middle.
    - ARP flood: overwhelm switch CAM table, causing it to broadcast
      (fail-open), enabling passive sniffing.
    Mitigations: Dynamic ARP Inspection (DAI), static ARP entries,
    802.1X port authentication, VLAN segmentation.

Q2: What happens when the ARP cache is cold (empty)?
A2: The first packet to a new destination triggers an ARP request broadcast.
    The packet is either queued (waiting for ARP reply) or dropped (depends
    on OS). This adds ~1ms of latency for the first packet -- called the
    "ARP penalty." In HFT, ARP caches are pre-warmed and entries are set
    to never expire (static ARP entries) to eliminate this jitter source.

Q3: How does a host determine whether a destination is on the local network?
A3: The host ANDs the destination IP with its own subnet mask. If the
    result matches the host's own network address, the destination is
    local -- ARP directly. Otherwise, the host ARPs for the default
    gateway's MAC and sends the packet to the gateway for routing.

Q4: Why do HFT systems use static ARP entries?
A4: Dynamic ARP entries have a timeout (typically 20-300 seconds depending
    on OS). When an entry expires, the next packet triggers an ARP request,
    adding unpredictable latency (ARP penalty). Static entries never
    expire, eliminating this jitter. They also prevent ARP spoofing
    attacks since the mapping cannot be overwritten by ARP replies.

Q5: What is the relationship between IP multicast addresses and MAC addresses?
A5: IPv4 multicast IPs (224.0.0.0/4) map to multicast MACs by taking the
    lower 23 bits of the IP and prepending 01:00:5E. This means 32 IPs map
    to the same MAC (since 28 - 23 = 5 bits are lost). This ambiguity
    requires IGMP snooping at the switch level to avoid flooding multicast
    to all ports.

Q6: What is an ephemeral port and why does it matter for ECMP?
A6: An ephemeral port is a temporary, OS-assigned source port for outgoing
    connections (typically 49152-65535). Since ECMP hashes the 5-tuple
    (src IP, dst IP, src port, dst port, protocol), different ephemeral
    ports cause flows to hash to different spine switches, providing
    load balancing. HFT systems sometimes pin source ports to control
    which path traffic takes.

Q7: Explain gratuitous ARP and its legitimate uses.
A7: Gratuitous ARP is an ARP reply sent without a request, or an ARP
    request for the sender's own IP. Legitimate uses:
    - IP failover/VRRP: backup server announces it now owns the VIP
    - Duplicate IP detection: host checks if anyone else has its IP
    - MAC change notification: after NIC replacement, update neighbors
    In HFT, gratuitous ARP is used for fast failover of trading IPs
    between primary and backup servers.
"""

import ipaddress
import struct
import socket
import random
import collections


# ===================================================================
# DEMO 1: MAC Address Parsing and Validation
# ===================================================================

def demo_mac_address_parsing():
    print("=" * 60)
    print("DEMO 1: MAC Address Parsing and Validation")
    print("=" * 60)

    def parse_mac(mac_str: str) -> bytes:
        """Parse MAC address string to 6 bytes. Supports : and - separators."""
        mac_str = mac_str.strip().upper()
        # Normalize separators
        for sep in (":", "-", "."):
            mac_str = mac_str.replace(sep, "")
        if len(mac_str) != 12:
            raise ValueError(f"Invalid MAC length: {mac_str}")
        try:
            return bytes.fromhex(mac_str)
        except ValueError:
            raise ValueError(f"Invalid hex in MAC: {mac_str}")

    def mac_to_str(mac_bytes: bytes) -> str:
        """Format 6 bytes as MAC address string."""
        return ":".join(f"{b:02X}" for b in mac_bytes)

    def analyze_mac(mac_bytes: bytes) -> dict:
        """Extract OUI, type flags, and properties from MAC."""
        oui = mac_bytes[:3]
        nic = mac_bytes[3:]
        first_byte = mac_bytes[0]
        return {
            "oui": ":".join(f"{b:02X}" for b in oui),
            "nic": ":".join(f"{b:02X}" for b in nic),
            "is_multicast": bool(first_byte & 0x01),
            "is_local": bool(first_byte & 0x02),
            "is_broadcast": mac_bytes == b"\xFF" * 6,
            "is_ipv4_multicast": (mac_bytes[:3] == b"\x01\x00\x5E"
                                  and not (mac_bytes[3] & 0x80)),
        }

    test_macs = [
        "00:1A:2B:3C:4D:5E",     # Normal unicast
        "FF:FF:FF:FF:FF:FF",     # Broadcast
        "01:00:5E:01:02:03",     # IPv4 multicast
        "33:33:00:00:00:01",     # IPv6 multicast
        "02:42:AC:11:00:02",     # Locally administered (Docker)
        "00-1B-63-84-45-E6",     # Dash-separated format
    ]

    for mac_str in test_macs:
        mac_bytes = parse_mac(mac_str)
        info = analyze_mac(mac_bytes)
        canonical = mac_to_str(mac_bytes)
        print(f"\n  MAC: {canonical}")
        print(f"    OUI (vendor):      {info['oui']}")
        print(f"    NIC (device):      {info['nic']}")
        print(f"    Unicast/Multicast: {'Multicast' if info['is_multicast'] else 'Unicast'}")
        print(f"    Global/Local:      {'Locally administered' if info['is_local'] else 'Globally unique (OUI)'}")
        if info["is_broadcast"]:
            print(f"    ** BROADCAST address **")
        if info["is_ipv4_multicast"]:
            print(f"    ** IPv4 Multicast MAC **")

    # Demonstrate multicast IP -> MAC mapping
    print(f"\n--- IPv4 Multicast IP to MAC Mapping ---")
    mcast_ips = ["224.0.0.1", "239.192.10.5", "239.255.255.250"]
    for ip_str in mcast_ips:
        ip_bytes = socket.inet_aton(ip_str)
        # Lower 23 bits of IP -> MAC
        mac = bytearray([0x01, 0x00, 0x5E,
                         ip_bytes[1] & 0x7F,
                         ip_bytes[2],
                         ip_bytes[3]])
        print(f"  {ip_str:>20} -> {mac_to_str(bytes(mac))}")


# ===================================================================
# DEMO 2: IP Address Operations with ipaddress Module
# ===================================================================

def demo_ip_addressing():
    print("\n" + "=" * 60)
    print("DEMO 2: IP Address Operations (Subnetting, CIDR)")
    print("=" * 60)

    # Basic IPv4 network operations
    print("\n--- IPv4 Network Analysis ---")
    networks = [
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.1.0/24",
        "192.168.1.0/28",
        "10.3.2.0/23",
    ]

    for net_str in networks:
        net = ipaddress.IPv4Network(net_str, strict=True)
        print(f"\n  Network: {net}")
        print(f"    Network address:   {net.network_address}")
        print(f"    Broadcast address: {net.broadcast_address}")
        print(f"    Subnet mask:       {net.netmask}")
        print(f"    Wildcard mask:     {net.hostmask}")
        print(f"    Prefix length:     /{net.prefixlen}")
        print(f"    Total addresses:   {net.num_addresses}")
        print(f"    Usable hosts:      {max(0, net.num_addresses - 2)}")
        if net.num_addresses <= 16:
            hosts = list(net.hosts())
            print(f"    Host range:        {hosts[0]} - {hosts[-1]}")

    # Subnet containment and overlap
    print(f"\n--- Subnet Containment Checks ---")
    parent = ipaddress.IPv4Network("10.0.0.0/8")
    test_ips = ["10.1.2.3", "172.16.0.1", "10.255.255.254", "192.168.1.1"]
    for ip_str in test_ips:
        ip = ipaddress.IPv4Address(ip_str)
        contains = ip in parent
        print(f"  {ip_str:>16} in {parent}: {contains}")

    # Subnetting: split a /24 into /26s
    print(f"\n--- Subnetting: Split 192.168.1.0/24 into /26 subnets ---")
    base = ipaddress.IPv4Network("192.168.1.0/24")
    subnets = list(base.subnets(prefixlen_diff=2))
    for sn in subnets:
        hosts = list(sn.hosts())
        print(f"  {str(sn):<22} hosts: {hosts[0]} - {hosts[-1]}"
              f" ({len(hosts)} usable)")

    # Supernetting: aggregate contiguous /24s
    print(f"\n--- Supernetting: Aggregate contiguous subnets ---")
    nets_to_merge = [
        ipaddress.IPv4Network("10.1.0.0/24"),
        ipaddress.IPv4Network("10.1.1.0/24"),
        ipaddress.IPv4Network("10.1.2.0/24"),
        ipaddress.IPv4Network("10.1.3.0/24"),
    ]
    collapsed = list(ipaddress.collapse_addresses(nets_to_merge))
    print(f"  Input:  {[str(n) for n in nets_to_merge]}")
    print(f"  Output: {[str(n) for n in collapsed]}")

    # IPv6 basics
    print(f"\n--- IPv6 Basics ---")
    ipv6_addrs = [
        "2001:0db8:85a3:0000:0000:8a2e:0370:7334",
        "::1",
        "fe80::1",
        "ff02::1",
    ]
    for addr_str in ipv6_addrs:
        addr = ipaddress.IPv6Address(addr_str)
        print(f"  Full:       {addr.exploded}")
        print(f"  Compressed: {addr.compressed}")
        print(f"  Is link-local: {addr.is_link_local},"
              f"  Is multicast: {addr.is_multicast}")
        print()


# ===================================================================
# DEMO 3: ARP Request/Reply Simulation with struct
# ===================================================================

def demo_arp_simulation():
    print("=" * 60)
    print("DEMO 3: ARP Request/Reply Simulation (struct-packed)")
    print("=" * 60)

    # ARP packet format for IPv4-over-Ethernet:
    # Hardware type (2) + Protocol type (2) + HW addr len (1) +
    # Proto addr len (1) + Operation (2) + Sender MAC (6) +
    # Sender IP (4) + Target MAC (6) + Target IP (4) = 28 bytes
    ARP_FORMAT = "!HHBBH6s4s6s4s"

    def build_arp_packet(operation: int,
                         sender_mac: bytes, sender_ip: str,
                         target_mac: bytes, target_ip: str) -> bytes:
        """Build a raw ARP packet (28 bytes)."""
        return struct.pack(
            ARP_FORMAT,
            1,                              # Hardware type: Ethernet
            0x0800,                         # Protocol type: IPv4
            6,                              # Hardware address length
            4,                              # Protocol address length
            operation,                      # 1=request, 2=reply
            sender_mac,                     # Sender MAC
            socket.inet_aton(sender_ip),    # Sender IP
            target_mac,                     # Target MAC
            socket.inet_aton(target_ip),    # Target IP
        )

    def parse_arp_packet(data: bytes) -> dict:
        """Parse a raw ARP packet into fields."""
        fields = struct.unpack(ARP_FORMAT, data)
        return {
            "hw_type": fields[0],
            "proto_type": f"0x{fields[1]:04X}",
            "hw_len": fields[2],
            "proto_len": fields[3],
            "operation": "REQUEST" if fields[4] == 1 else "REPLY",
            "sender_mac": ":".join(f"{b:02X}" for b in fields[5]),
            "sender_ip": socket.inet_ntoa(fields[6]),
            "target_mac": ":".join(f"{b:02X}" for b in fields[7]),
            "target_ip": socket.inet_ntoa(fields[8]),
        }

    def build_ethernet_frame(dst_mac: bytes, src_mac: bytes,
                             ethertype: int, payload: bytes) -> bytes:
        """Build Ethernet frame header + payload (no FCS)."""
        return struct.pack("!6s6sH", dst_mac, src_mac, ethertype) + payload

    # Simulate ARP exchange
    host_a_mac = bytes.fromhex("AAAAAAAAAAAA")
    host_b_mac = bytes.fromhex("BBBBBBBBBBBB")
    broadcast_mac = b"\xFF" * 6
    zero_mac = b"\x00" * 6

    host_a_ip = "10.0.0.1"
    host_b_ip = "10.0.0.2"

    print(f"\n  Host A: MAC={':'.join(f'{b:02X}' for b in host_a_mac)},"
          f" IP={host_a_ip}")
    print(f"  Host B: MAC={':'.join(f'{b:02X}' for b in host_b_mac)},"
          f" IP={host_b_ip}")

    # Step 1: ARP Request
    print(f"\n--- Step 1: Host A sends ARP Request (broadcast) ---")
    arp_request = build_arp_packet(1, host_a_mac, host_a_ip,
                                   zero_mac, host_b_ip)
    eth_request = build_ethernet_frame(broadcast_mac, host_a_mac,
                                       0x0806, arp_request)
    print(f"  Ethernet frame: {len(eth_request)} bytes")
    print(f"  ARP payload:    {len(arp_request)} bytes")
    parsed = parse_arp_packet(arp_request)
    for k, v in parsed.items():
        print(f"    {k:<15}: {v}")

    # Step 2: ARP Reply
    print(f"\n--- Step 2: Host B sends ARP Reply (unicast to A) ---")
    arp_reply = build_arp_packet(2, host_b_mac, host_b_ip,
                                 host_a_mac, host_a_ip)
    eth_reply = build_ethernet_frame(host_a_mac, host_b_mac,
                                     0x0806, arp_reply)
    print(f"  Ethernet frame: {len(eth_reply)} bytes")
    parsed = parse_arp_packet(arp_reply)
    for k, v in parsed.items():
        print(f"    {k:<15}: {v}")

    # Verify raw bytes
    print(f"\n--- Raw ARP Request bytes (hex) ---")
    hex_str = arp_request.hex()
    # Print in groups of 4 with offset
    for i in range(0, len(hex_str), 8):
        chunk = hex_str[i:i + 8]
        spaced = " ".join(chunk[j:j + 2] for j in range(0, len(chunk), 2))
        print(f"  {i // 2:4d}: {spaced}")


# ===================================================================
# DEMO 4: Port Allocation and Ephemeral Port Ranges
# ===================================================================

def demo_port_allocation():
    print("\n" + "=" * 60)
    print("DEMO 4: Port Allocation and Ephemeral Port Ranges")
    print("=" * 60)

    # Well-known ports relevant to trading
    well_known = {
        22: ("SSH", "Remote server management"),
        53: ("DNS", "Name resolution"),
        80: ("HTTP", "Venue REST APIs (some)"),
        123: ("NTP", "Time synchronization"),
        319: ("PTP Event", "IEEE 1588 precision time events"),
        320: ("PTP General", "IEEE 1588 precision time general"),
        443: ("HTTPS", "Secure venue APIs, FIX-over-TLS"),
        4789: ("VXLAN", "Data center overlay networks"),
    }

    print(f"\n--- Well-Known Ports for Trading Infrastructure ---")
    print(f"  {'Port':<8} {'Protocol':<15} {'Usage'}")
    print(f"  {'-' * 8} {'-' * 15} {'-' * 35}")
    for port, (proto, usage) in sorted(well_known.items()):
        print(f"  {port:<8} {proto:<15} {usage}")

    # Port ranges
    print(f"\n--- Port Number Ranges ---")
    ranges = [
        (0, 1023, "Well-known", "Require root/admin"),
        (1024, 49151, "Registered", "IANA-assigned for services"),
        (49152, 65535, "Ephemeral", "OS-assigned for client connections"),
    ]
    for lo, hi, name, desc in ranges:
        count = hi - lo + 1
        print(f"  {lo:>5} - {hi:<5}  {name:<12}  ({count:,} ports) {desc}")

    # Simulate ephemeral port allocation
    print(f"\n--- Simulating Ephemeral Port Allocation ---")
    print(f"  (OS allocates source ports for outgoing connections)\n")

    allocated = set()
    ephemeral_lo, ephemeral_hi = 49152, 65535
    rng = random.Random(42)

    connections = []
    for i in range(8):
        while True:
            port = rng.randint(ephemeral_lo, ephemeral_hi)
            if port not in allocated:
                allocated.add(port)
                break
        dst_port = 443 if i % 2 == 0 else 80
        connections.append((port, dst_port))
        print(f"  Connection {i + 1}: 10.0.0.1:{port} -> 203.0.113.1:{dst_port}")

    # 5-tuple demonstration
    print(f"\n--- 5-Tuple Flow Identification ---")
    print(f"  ECMP hashes on the 5-tuple to select spine switch:\n")
    print(f"  {'Src IP':<16} {'Src Port':<10} {'Dst IP':<16}"
          f" {'Dst Port':<10} {'Proto':<8} {'Hash':>6}")
    print(f"  {'-' * 16} {'-' * 10} {'-' * 16} {'-' * 10} {'-' * 8}"
          f" {'-' * 6}")

    n_spines = 4
    for src_port, dst_port in connections:
        # Simplified hash (real ECMP uses CRC or similar)
        flow = f"10.0.0.1{src_port}203.0.113.1{dst_port}TCP"
        h = hash(flow) % n_spines
        print(f"  {'10.0.0.1':<16} {src_port:<10} {'203.0.113.1':<16}"
              f" {dst_port:<10} {'TCP':<8} S{h:>4}")

    spine_counts = collections.Counter()
    for src_port, dst_port in connections:
        flow = f"10.0.0.1{src_port}203.0.113.1{dst_port}TCP"
        h = hash(flow) % n_spines
        spine_counts[h] += 1
    print(f"\n  Flows per spine: {dict(sorted(spine_counts.items()))}")


# ===================================================================
# DEMO 5: ARP Table Simulation and Lookups
# ===================================================================

def demo_arp_table():
    print("\n" + "=" * 60)
    print("DEMO 5: ARP Table Simulation and Lookups")
    print("=" * 60)

    class ARPTable:
        """Simulates an OS ARP cache with timeout and static entries."""

        def __init__(self, default_ttl: int = 300):
            # ip -> (mac, ttl_remaining, is_static)
            self._entries = {}
            self._default_ttl = default_ttl
            self._stats = {"hits": 0, "misses": 0, "broadcasts": 0}

        def add_dynamic(self, ip: str, mac: str, ttl: int = None):
            """Add or update a dynamic ARP entry."""
            if ttl is None:
                ttl = self._default_ttl
            self._entries[ip] = (mac, ttl, False)

        def add_static(self, ip: str, mac: str):
            """Add a static ARP entry (never expires)."""
            self._entries[ip] = (mac, -1, True)

        def lookup(self, ip: str) -> str:
            """
            Look up MAC for given IP.
            Returns MAC string or None (cache miss -> ARP broadcast needed).
            """
            entry = self._entries.get(ip)
            if entry and (entry[2] or entry[1] > 0):  # static or valid TTL
                self._stats["hits"] += 1
                return entry[0]
            self._stats["misses"] += 1
            self._stats["broadcasts"] += 1
            return None

        def tick(self, seconds: int = 1):
            """Advance time, decrementing TTLs on dynamic entries."""
            expired = []
            for ip, (mac, ttl, is_static) in self._entries.items():
                if not is_static:
                    new_ttl = ttl - seconds
                    if new_ttl <= 0:
                        expired.append(ip)
                    else:
                        self._entries[ip] = (mac, new_ttl, False)
            for ip in expired:
                del self._entries[ip]
            return expired

        def display(self):
            """Print the ARP table."""
            print(f"\n  {'IP Address':<18} {'MAC Address':<20}"
                  f" {'TTL':>6} {'Type':<8}")
            print(f"  {'-' * 18} {'-' * 20} {'-' * 6} {'-' * 8}")
            for ip in sorted(self._entries.keys(),
                             key=lambda x: tuple(int(o) for o in x.split("."))):
                mac, ttl, is_static = self._entries[ip]
                ttl_str = "STATIC" if is_static else f"{ttl}s"
                type_str = "static" if is_static else "dynamic"
                print(f"  {ip:<18} {mac:<20} {ttl_str:>6} {type_str:<8}")

        def display_stats(self):
            """Print cache hit/miss stats."""
            total = self._stats["hits"] + self._stats["misses"]
            hit_rate = (self._stats["hits"] / total * 100) if total > 0 else 0
            print(f"\n  ARP Cache Stats:")
            print(f"    Hits:       {self._stats['hits']}")
            print(f"    Misses:     {self._stats['misses']}")
            print(f"    Broadcasts: {self._stats['broadcasts']}")
            print(f"    Hit rate:   {hit_rate:.1f}%")

    # Simulate ARP table operations
    arp = ARPTable(default_ttl=120)

    # Pre-warm with static entries (HFT best practice)
    print(f"\n--- Pre-warming ARP table with static entries ---")
    arp.add_static("10.0.0.1", "00:1A:2B:00:00:01")  # Gateway
    arp.add_static("10.0.0.2", "00:1A:2B:00:00:02")  # Matching engine

    # Add dynamic entries (learned from ARP replies)
    arp.add_dynamic("10.0.0.10", "00:1A:2B:00:00:10")
    arp.add_dynamic("10.0.0.11", "00:1A:2B:00:00:11")
    arp.add_dynamic("10.0.0.12", "00:1A:2B:00:00:12", ttl=30)

    arp.display()

    # Simulate lookups
    print(f"\n--- Performing lookups ---")
    lookup_ips = [
        "10.0.0.1",   # static - hit
        "10.0.0.2",   # static - hit
        "10.0.0.10",  # dynamic - hit
        "10.0.0.99",  # not in cache - miss (triggers ARP broadcast)
        "10.0.0.1",   # static - hit again
        "10.0.0.50",  # not in cache - miss
    ]

    for ip in lookup_ips:
        mac = arp.lookup(ip)
        if mac:
            print(f"  Lookup {ip:<16} -> {mac} (cache hit)")
        else:
            print(f"  Lookup {ip:<16} -> MISS (ARP broadcast required!)")
            # Simulate learning from ARP reply
            fake_mac = f"00:1A:2B:00:00:{random.randint(50, 99):02X}"
            arp.add_dynamic(ip, fake_mac)
            print(f"    -> Learned {ip} -> {fake_mac} via ARP reply")

    arp.display_stats()

    # Simulate TTL expiry
    print(f"\n--- Simulating time passage (TTL expiry) ---")
    print(f"  Advancing 35 seconds...")
    expired = arp.tick(35)
    if expired:
        print(f"  Expired entries: {expired}")
    else:
        print(f"  No entries expired yet.")

    print(f"  Advancing another 90 seconds...")
    expired = arp.tick(90)
    if expired:
        print(f"  Expired entries: {expired}")

    arp.display()
    print(f"\n  Note: Static entries for gateway ({arp.lookup('10.0.0.1')})"
          f" and matching engine")
    print(f"  ({arp.lookup('10.0.0.2')}) never expire."
          f" This is critical for HFT --")
    print(f"  no ARP penalty on the hot path to the exchange.")

    # Demonstrate the ARP penalty cost
    print(f"\n--- ARP Penalty Impact ---")
    print(f"  Typical ARP round-trip: ~0.5 - 2 ms on local LAN")
    print(f"  HFT order-to-fill time target: < 10 microseconds")
    print(f"  ARP penalty is 100-400x the entire latency budget!")
    print(f"  Solution: static ARP + pre-warmed caches + kernel bypass")


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 6: ADDRESSING FUNDAMENTALS")
    print("=" * 60 + "\n")

    demo_mac_address_parsing()
    demo_ip_addressing()
    demo_arp_simulation()
    demo_port_allocation()
    demo_arp_table()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
1. THREE LAYERS OF ADDRESSING: MAC (Layer 2, local delivery), IP (Layer 3,
   routing), Port (Layer 4, application multiplexing). The 5-tuple
   (src_ip, src_port, dst_ip, dst_port, protocol) uniquely identifies
   a flow and is used for ECMP hashing.

2. ARP IS A LATENCY LAND MINE: Cold ARP cache adds 0.5-2ms to the
   first packet -- catastrophic for HFT where the entire budget is
   microseconds. Always use static ARP entries on trading paths and
   pre-warm caches during initialization.

3. ARP HAS ZERO AUTHENTICATION: Any host can claim any IP by sending
   gratuitous ARP. Mitigate with Dynamic ARP Inspection, static
   entries, and VLAN segmentation. In HFT, static ARP entries also
   serve as a security control.

4. SUBNETTING CONTROLS BROADCAST DOMAINS: Every ARP request is a
   broadcast that hits every host on the subnet. Smaller subnets
   mean fewer hosts interrupted by ARP broadcasts. Trading systems
   should be on isolated, small subnets.

5. MULTICAST MAC MAPPING LOSES BITS: IPv4 multicast IPs map to MACs
   by taking only the lower 23 bits, meaning 32 different multicast
   groups can map to the same MAC. IGMP snooping at the switch is
   essential to prevent unwanted multicast flooding. This directly
   affects market data feed delivery in HFT.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 791 — Internet Protocol: IPv4 address format and header —
#   https://www.rfc-editor.org/rfc/rfc791
# - RFC 826 — Address Resolution Protocol: how ARP maps an IPv4 address to a
#   MAC address on the local link — https://www.rfc-editor.org/rfc/rfc826
# - RFC 1918 — Address Allocation for Private Internets: the reserved private
#   IPv4 ranges — https://www.rfc-editor.org/rfc/rfc1918
# - RFC 4632 — Classless Inter-Domain Routing (CIDR): the address strategy
#   behind subnetting and prefix aggregation —
#   https://www.rfc-editor.org/rfc/rfc4632
# =============================================================================
