#!/usr/bin/env python3
"""
Day 17: ARP — Address Resolution Protocol

==============================================================================
THE BRIDGE BETWEEN LAYER 3 AND LAYER 2
==============================================================================

ARP solves a fundamental problem in networking: given a destination IP address
(Layer 3), how do we find the corresponding MAC address (Layer 2) needed to
actually put a frame on the wire?

Every host maintains an ARP cache (table) mapping IP -> MAC. When the mapping
is unknown, ARP broadcasts a request to the entire Layer 2 domain, and the
target host replies with its MAC address.


WHY ARP EXISTS
==============================================================================

When Host A wants to send an IP packet to Host B on the same LAN:

  1. Host A knows Host B's IP (e.g., from DNS or application config).
  2. Host A does NOT know Host B's MAC address.
  3. The Ethernet frame REQUIRES a destination MAC to be placed on the wire.
  4. ARP resolves: IP address -> MAC address.

If Host B is on a different subnet, Host A ARPs for its default gateway's MAC
instead, and the router handles forwarding from there.


ARP PACKET FORMAT (28 bytes for IPv4-over-Ethernet)
==============================================================================

    0                   1                   2                   3
    0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |         Hardware Type         |         Protocol Type         |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |  HLEN (6)     |  PLEN (4)     |          Operation            |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                 Sender Hardware Address (SHA)                 |
   +                               +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                               |   Sender Protocol Addr (SPA)  |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |  SPA (cont.)  |        Target Hardware Address (THA)          |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                               |   Target Protocol Addr (TPA)  |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |  TPA (cont.)  |
   +-+-+-+-+-+-+-+-+

   Field Breakdown:
   -----------------------------------------------------------------------
   Hardware Type    2 bytes    1 = Ethernet
   Protocol Type    2 bytes    0x0800 = IPv4
   HLEN             1 byte     6 (MAC address length in bytes)
   PLEN             1 byte     4 (IPv4 address length in bytes)
   Operation        2 bytes    1 = ARP Request, 2 = ARP Reply
   SHA              6 bytes    Sender MAC address
   SPA              4 bytes    Sender IP address
   THA              6 bytes    Target MAC address
   TPA              4 bytes    Target IP address
   -----------------------------------------------------------------------
   Total:          28 bytes


ARP REQUEST vs. ARP REPLY
==============================================================================

  ARP Request (Operation = 1):
    - Encapsulated in an Ethernet frame with dst MAC = ff:ff:ff:ff:ff:ff
      (broadcast — every host on the LAN segment receives it)
    - THA is set to 00:00:00:00:00:00 (unknown — that is what we want)
    - Semantics: "Who has <TPA>? Tell <SPA> at <SHA>"
    - Every host on the LAN receives this, but only the owner of TPA replies

  ARP Reply (Operation = 2):
    - Encapsulated in an Ethernet frame with dst MAC = requester's MAC
      (unicast — only the original requester receives it)
    - THA is set to the requester's MAC, TPA to the requester's IP
    - SHA/SPA contain the answer: the responder's MAC and IP
    - Semantics: "<SPA> is at <SHA>"


ARP CACHE / TABLE
==============================================================================

  - Every host maintains a cache of recently-resolved IP -> MAC mappings
  - Entries have a TTL, typically 60-300 seconds (OS-dependent)
    - Linux default: 60s base, reachable entries can persist up to 300s
    - Windows: 15-45 seconds dynamic entries
  - Cache prevents repeated broadcasts for the same destination
  - Cache is populated by:
    (a) ARP replies we requested
    (b) ARP requests we overheard (optimization — we learn sender's mapping)
    (c) Gratuitous ARP announcements
  - You can view it: `arp -a` or `ip neigh show` on Linux


GRATUITOUS ARP
==============================================================================

  A gratuitous ARP is an ARP packet where the sender queries its OWN IP:
    - SPA = TPA (both set to the sender's IP)
    - THA = 00:00:00:00:00:00 or ff:ff:ff:ff:ff:ff
    - Broadcast on the LAN segment

  Use cases:
    1. IP conflict detection: If someone replies, another host has our IP
    2. Cache update: Forces all hosts on the LAN to update their ARP cache
       entry for this IP (the sender might have a new MAC after NIC change)
    3. Failover / VRRP / HSRP: When a backup server takes over a VIP
       (Virtual IP), it sends a gratuitous ARP so all hosts send traffic
       to the new MAC

  [HFT] Gratuitous ARP is CRITICAL for HFT failover. When the primary
        trading server fails, the backup must claim the VIP instantly.
        A gratuitous ARP updates all switches/hosts in <1ms, far faster
        than waiting for ARP cache TTL to expire.


PROXY ARP
==============================================================================

  Proxy ARP: A router answers ARP requests on behalf of hosts that are on
  a different subnet but reachable through the router.

  Example:
    - Host A (10.0.1.5) sends ARP for 10.0.2.10
    - Router has interfaces on both 10.0.1.0/24 and 10.0.2.0/24
    - Router responds to the ARP with its OWN MAC address
    - Host A sends traffic to router's MAC, router forwards to 10.0.2.10

  Proxy ARP makes separate subnets appear as one flat network. Generally
  considered a legacy technique; modern networks prefer proper routing.


ARP POISONING / SPOOFING
==============================================================================

  ARP has NO authentication. Any host can send an ARP reply at any time,
  even if nobody asked (unsolicited replies are accepted by most OSes).

  Attack scenario:
    1. Attacker wants to intercept traffic between Victim and Gateway
    2. Attacker sends fake ARP reply to Victim: "Gateway IP is at MY MAC"
    3. Attacker sends fake ARP reply to Gateway: "Victim IP is at MY MAC"
    4. Now both Victim and Gateway send traffic to Attacker
    5. Attacker forwards traffic onward (man-in-the-middle)

  Defenses:
    - Static ARP entries (manual, doesn't scale)
    - Dynamic ARP Inspection (DAI) on managed switches
    - ARP rate limiting
    - 802.1X port-based authentication
    - VLAN segmentation to limit broadcast domain size

  [HFT] ARP poisoning in a co-location facility could redirect market
        data or order flow. Co-lo environments use strict VLAN isolation
        and DAI to prevent this. Even accidental ARP storms from
        misconfigured hosts can cause microsecond-level jitter.


HFT RELEVANCE
==============================================================================

  1. ARP storms in dense co-lo environments:
     - Many trading firms on the same L2 segment = lots of ARP broadcasts
     - Each ARP broadcast interrupts every host's NIC/driver
     - Solution: minimize broadcast domain size, use /30 or /31 subnets

  2. Gratuitous ARP for VIP failover:
     - Primary trading server dies, backup takes over the VIP
     - Backup sends gratuitous ARP -> all hosts/switches update instantly
     - Failover measured in single-digit microseconds with kernel bypass

  3. ARP cache warming:
     - Pre-populate ARP cache for all critical destinations at startup
     - Eliminates the ~1ms penalty of first-packet ARP resolution
     - Some firms send periodic ARP requests to keep cache entries fresh

  4. Kernel bypass and ARP:
     - DPDK/RDMA/Solarflare OpenOnload bypass the OS network stack
     - These frameworks must implement their own ARP handling
     - Some use static ARP tables to avoid any ARP traffic entirely

  5. Switch MAC table interactions:
     - ARP traffic updates switch CAM/MAC tables
     - Switch must learn which port a MAC is on before forwarding unicast
     - Gratuitous ARP also forces switch MAC table updates during failover


==============================================================================
INTERVIEW QUESTIONS
==============================================================================

Q1: What happens when a host wants to send to an IP not in its ARP cache?

A1: The host broadcasts an ARP request (Ethernet dst = ff:ff:ff:ff:ff:ff)
    asking "Who has <target IP>? Tell <my IP>". Every host on the L2 segment
    receives the broadcast. The host owning the target IP sends a unicast ARP
    reply back with its MAC address. The original host caches the mapping and
    can now build the Ethernet frame. This adds ~0.5-1ms latency to the first
    packet, which is why HFT systems pre-warm ARP caches.


Q2: Why is ARP broadcast a potential problem in large Layer 2 domains?

A2: ARP requests are broadcast to ALL hosts on the L2 domain. In a large
    flat network with thousands of hosts, ARP traffic can consume significant
    bandwidth and CPU (every host must process every ARP broadcast up to the
    network stack). This creates "ARP storms" that cause jitter and latency
    spikes. Solution: segment into smaller broadcast domains using VLANs,
    use /30 subnets in co-lo environments, or use EVPN/VXLAN to suppress
    ARP in modern data centers.


Q3: What is gratuitous ARP and how is it used in HFT failover?

A3: Gratuitous ARP is an ARP packet where the sender queries its own IP
    (SPA = TPA). It is broadcast on the LAN to force all hosts and switches
    to update their ARP cache and MAC tables. In HFT failover, when the
    primary trading server fails, the backup server sends a gratuitous ARP
    for the Virtual IP (VIP). This instantly redirects all traffic (market
    data feeds, order routing) to the backup server's MAC without waiting
    for ARP cache TTLs to expire. The entire failover can complete in
    single-digit microseconds with kernel-bypass networking.


Q4: How does ARP poisoning work and how do you defend against it?

A4: ARP has no authentication — any host can claim any IP-to-MAC mapping.
    An attacker sends unsolicited ARP replies telling Victim that Gateway's
    IP maps to Attacker's MAC (and vice versa). Both update their caches,
    and all traffic flows through the attacker (man-in-the-middle). Defenses:
    (1) Dynamic ARP Inspection (DAI) on switches validates ARP against DHCP
    snooping bindings, (2) static ARP entries for critical hosts, (3) port
    security / 802.1X, (4) VLAN segmentation to limit blast radius.


Q5: Why does ARP have no authentication?

A5: ARP was designed in 1982 (RFC 826) for small, trusted LANs where every
    host was under the same administrative control. Security was not a design
    goal — simplicity and speed were. Adding authentication would increase
    packet size and processing overhead, conflicting with ARP's role as a
    fast, lightweight resolution mechanism. Modern security is layered on
    top via switch-level features (DAI, port security) rather than changing
    the protocol itself.


Q6: What is proxy ARP and when would you use it?

A6: Proxy ARP is when a router answers ARP requests on behalf of hosts
    that are on a different subnet. The router responds with its own MAC
    address, so traffic destined for the remote host goes to the router,
    which then forwards it. It is used when hosts lack proper default
    gateway configuration or when merging networks without renumbering.
    It is generally avoided in modern networks because it breaks subnet
    boundaries, increases broadcast traffic, and makes troubleshooting
    harder. Proper routing with correct default gateways is preferred.
"""

import struct
import socket
import time
from collections import OrderedDict

# ==============================================================================
# Constants
# ==============================================================================

ARP_HW_TYPE_ETHERNET = 1
ARP_PROTO_TYPE_IPV4 = 0x0800
ARP_HLEN_ETHERNET = 6     # MAC address length
ARP_PLEN_IPV4 = 4         # IPv4 address length
ARP_OP_REQUEST = 1
ARP_OP_REPLY = 2

BROADCAST_MAC = b'\xff\xff\xff\xff\xff\xff'
ZERO_MAC = b'\x00\x00\x00\x00\x00\x00'

# struct format: Hardware Type (H), Protocol Type (H), HLEN (B), PLEN (B),
#                Operation (H), SHA (6s), SPA (4s), THA (6s), TPA (4s)
ARP_FORMAT = '!HHBBH6s4s6s4s'
ARP_PACKET_SIZE = struct.calcsize(ARP_FORMAT)  # 28 bytes

# ==============================================================================
# Helper Functions
# ==============================================================================


def mac_to_str(mac_bytes: bytes) -> str:
    """Convert 6-byte MAC address to human-readable string.

    >>> mac_to_str(b'\\xaa\\xbb\\xcc\\xdd\\xee\\xff')
    'aa:bb:cc:dd:ee:ff'
    """
    return ':'.join(f'{b:02x}' for b in mac_bytes)


def str_to_mac(mac_str: str) -> bytes:
    """Convert 'aa:bb:cc:dd:ee:ff' to 6-byte MAC address.

    >>> str_to_mac('aa:bb:cc:dd:ee:ff')
    b'\\xaa\\xbb\\xcc\\xdd\\xee\\xff'
    """
    return bytes(int(octet, 16) for octet in mac_str.split(':'))


def ip_to_str(ip_bytes: bytes) -> str:
    """Convert 4-byte IP address to dotted-decimal string."""
    return socket.inet_ntoa(ip_bytes)


def str_to_ip(ip_str: str) -> bytes:
    """Convert dotted-decimal string to 4-byte IP address."""
    return socket.inet_aton(ip_str)


def hex_dump(data: bytes, prefix: str = "  ") -> str:
    """Produce a formatted hex dump of raw bytes.

    Shows offset, hex values, and ASCII representation per line.
    """
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        hex_part = ' '.join(f'{b:02x}' for b in chunk)
        ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        lines.append(f"{prefix}{i:04x}  {hex_part:<48s}  |{ascii_part}|")
    return '\n'.join(lines)


def build_arp_packet(operation: int, sha: bytes, spa: bytes,
                     tha: bytes, tpa: bytes) -> bytes:
    """Build a 28-byte ARP packet for IPv4 over Ethernet."""
    return struct.pack(
        ARP_FORMAT,
        ARP_HW_TYPE_ETHERNET,
        ARP_PROTO_TYPE_IPV4,
        ARP_HLEN_ETHERNET,
        ARP_PLEN_IPV4,
        operation,
        sha, spa,
        tha, tpa
    )


def parse_arp_packet(data: bytes) -> dict:
    """Parse a 28-byte ARP packet into a dictionary of fields."""
    if len(data) < ARP_PACKET_SIZE:
        raise ValueError(f"ARP packet too short: {len(data)} < {ARP_PACKET_SIZE}")

    hw_type, proto_type, hlen, plen, operation, sha, spa, tha, tpa = \
        struct.unpack(ARP_FORMAT, data[:ARP_PACKET_SIZE])

    return {
        'hw_type': hw_type,
        'proto_type': proto_type,
        'hlen': hlen,
        'plen': plen,
        'operation': operation,
        'op_name': 'REQUEST' if operation == ARP_OP_REQUEST else 'REPLY',
        'sha': sha,
        'sha_str': mac_to_str(sha),
        'spa': spa,
        'spa_str': ip_to_str(spa),
        'tha': tha,
        'tha_str': mac_to_str(tha),
        'tpa': tpa,
        'tpa_str': ip_to_str(tpa),
    }


def print_arp_fields(parsed: dict, indent: str = "    ") -> None:
    """Pretty-print all parsed ARP fields."""
    print(f"{indent}Hardware Type : {parsed['hw_type']} "
          f"({'Ethernet' if parsed['hw_type'] == 1 else 'Other'})")
    print(f"{indent}Protocol Type : 0x{parsed['proto_type']:04x} "
          f"({'IPv4' if parsed['proto_type'] == 0x0800 else 'Other'})")
    print(f"{indent}HLEN          : {parsed['hlen']}")
    print(f"{indent}PLEN          : {parsed['plen']}")
    print(f"{indent}Operation     : {parsed['operation']} ({parsed['op_name']})")
    print(f"{indent}Sender MAC    : {parsed['sha_str']}")
    print(f"{indent}Sender IP     : {parsed['spa_str']}")
    print(f"{indent}Target MAC    : {parsed['tha_str']}")
    print(f"{indent}Target IP     : {parsed['tpa_str']}")


# ==============================================================================
# Demo 1: Build and Parse ARP Packets
# ==============================================================================

def demo_build_parse_arp_packets():
    """Construct ARP request and reply packets, then parse them back.

    [HFT] Understanding the exact byte layout matters when you implement
    ARP handling in userspace (DPDK, Solarflare OpenOnload) — the kernel
    ARP stack is bypassed, so your code must craft these 28 bytes directly.
    """
    print("=" * 72)
    print("DEMO 1: Build and Parse ARP Packets")
    print("=" * 72)

    # Scenario: Host A (10.0.1.10, MAC aa:11:22:33:44:01) wants to find
    # the MAC of Host B (10.0.1.20)
    host_a_mac = str_to_mac("aa:11:22:33:44:01")
    host_a_ip = str_to_ip("10.0.1.10")
    host_b_ip = str_to_ip("10.0.1.20")
    host_b_mac = str_to_mac("bb:11:22:33:44:02")

    # --- ARP Request ---
    print("\n--- ARP Request (Who has 10.0.1.20? Tell 10.0.1.10) ---")
    request_pkt = build_arp_packet(
        operation=ARP_OP_REQUEST,
        sha=host_a_mac,
        spa=host_a_ip,
        tha=ZERO_MAC,         # unknown — that's what we're asking for
        tpa=host_b_ip
    )
    print(f"  Packet size: {len(request_pkt)} bytes (expected {ARP_PACKET_SIZE})")
    print(f"  Ethernet dst would be: {mac_to_str(BROADCAST_MAC)} (broadcast)")
    print(f"\n  Hex dump:")
    print(hex_dump(request_pkt))

    print(f"\n  Parsed fields:")
    parsed_req = parse_arp_packet(request_pkt)
    print_arp_fields(parsed_req)

    # --- ARP Reply ---
    print("\n--- ARP Reply (10.0.1.20 is at bb:11:22:33:44:02) ---")
    reply_pkt = build_arp_packet(
        operation=ARP_OP_REPLY,
        sha=host_b_mac,       # the answer: Host B's MAC
        spa=host_b_ip,
        tha=host_a_mac,       # directed back to Host A
        tpa=host_a_ip
    )
    print(f"  Packet size: {len(reply_pkt)} bytes")
    print(f"  Ethernet dst would be: {mac_to_str(host_a_mac)} (unicast)")
    print(f"\n  Hex dump:")
    print(hex_dump(reply_pkt))

    print(f"\n  Parsed fields:")
    parsed_rep = parse_arp_packet(reply_pkt)
    print_arp_fields(parsed_rep)

    # Verify round-trip
    assert request_pkt == build_arp_packet(
        ARP_OP_REQUEST, host_a_mac, host_a_ip, ZERO_MAC, host_b_ip)
    assert parsed_req['operation'] == ARP_OP_REQUEST
    assert parsed_rep['operation'] == ARP_OP_REPLY
    assert parsed_rep['sha_str'] == "bb:11:22:33:44:02"
    print("\n  [OK] Round-trip pack/unpack verified.")


# ==============================================================================
# Demo 2: ARP Cache Simulator
# ==============================================================================

class ARPCache:
    """Simulates an OS ARP cache with TTL-based expiration.

    [HFT] In kernel-bypass stacks, you implement your own ARP cache.
    Cache misses on the hot path add ~1ms latency (broadcast + wait for
    reply), so HFT systems pre-warm the cache at startup and refresh
    entries before they expire.
    """

    def __init__(self, default_ttl: float = 300.0):
        self.default_ttl = default_ttl
        # {ip_str: {'mac': mac_str, 'created': time, 'ttl': seconds, 'type': str}}
        self.entries: OrderedDict = OrderedDict()

    def add(self, ip: str, mac: str, ttl: float = None, entry_type: str = "dynamic"):
        """Add or update a cache entry."""
        self.entries[ip] = {
            'mac': mac,
            'created': time.monotonic(),
            'ttl': ttl if ttl is not None else self.default_ttl,
            'type': entry_type,
        }

    def lookup(self, ip: str) -> str | None:
        """Look up a MAC address by IP. Returns None on cache miss."""
        entry = self.entries.get(ip)
        if entry is None:
            return None
        # Static entries never expire
        if entry['type'] == 'static':
            return entry['mac']
        elapsed = time.monotonic() - entry['created']
        if elapsed > entry['ttl']:
            del self.entries[ip]
            return None
        return entry['mac']

    def expire_stale(self, simulated_elapsed: float = 0.0):
        """Remove entries whose TTL has been exceeded.

        simulated_elapsed artificially ages all entries for demo purposes.
        """
        to_remove = []
        for ip, entry in self.entries.items():
            if entry['type'] == 'static':
                continue
            age = (time.monotonic() - entry['created']) + simulated_elapsed
            if age > entry['ttl']:
                to_remove.append(ip)
        for ip in to_remove:
            del self.entries[ip]
        return to_remove

    def display(self, simulated_elapsed: float = 0.0):
        """Print cache contents in a table format."""
        if not self.entries:
            print("    (cache is empty)")
            return
        print(f"    {'IP Address':<18s} {'MAC Address':<20s} {'Type':<10s} {'TTL (s)':<10s}")
        print(f"    {'-'*18} {'-'*20} {'-'*10} {'-'*10}")
        now = time.monotonic()
        for ip, entry in self.entries.items():
            remaining = entry['ttl'] - (now - entry['created']) - simulated_elapsed
            if entry['type'] == 'static':
                remaining_str = "infinite"
            else:
                remaining_str = f"{max(0, remaining):.0f}"
            print(f"    {ip:<18s} {entry['mac']:<20s} {entry['type']:<10s} {remaining_str:<10s}")


def demo_arp_cache_simulator():
    """Simulate ARP cache operations: add, lookup, age, expire.

    [HFT] Cache efficiency directly impacts first-packet latency. Firms
    pre-populate caches with all exchange gateway IPs and co-lo peer IPs
    at process startup to guarantee zero ARP-induced latency on the hot path.
    """
    print("\n" + "=" * 72)
    print("DEMO 2: ARP Cache Simulator")
    print("=" * 72)

    cache = ARPCache(default_ttl=120.0)

    # Step 1: Populate cache
    print("\n  Step 1: Adding entries to cache")
    cache.add("10.0.1.1", "aa:bb:cc:dd:ee:01", ttl=60.0)
    cache.add("10.0.1.2", "aa:bb:cc:dd:ee:02", ttl=120.0)
    cache.add("10.0.1.3", "aa:bb:cc:dd:ee:03", ttl=30.0)
    # [HFT] Static entry for exchange gateway — never expires
    cache.add("10.0.1.254", "00:0c:29:ff:ff:01", entry_type="static")
    cache.display()

    # Step 2: Lookups
    print("\n  Step 2: Cache lookups")
    for ip in ["10.0.1.1", "10.0.1.3", "10.0.1.99"]:
        result = cache.lookup(ip)
        status = result if result else "MISS"
        print(f"    Lookup {ip} -> {status}")

    # Step 3: Simulate time passing (entries with TTL < 60s expire)
    print("\n  Step 3: After 60 seconds (simulated)...")
    expired = cache.expire_stale(simulated_elapsed=60.0)
    if expired:
        print(f"    Expired entries: {', '.join(expired)}")
    cache.display(simulated_elapsed=60.0)

    # Step 4: More time passes (entries with TTL < 130s expire)
    print("\n  Step 4: After 130 seconds (simulated)...")
    expired = cache.expire_stale(simulated_elapsed=130.0)
    if expired:
        print(f"    Expired entries: {', '.join(expired)}")
    cache.display(simulated_elapsed=130.0)

    # Step 5: Static entry survives
    print("\n  Step 5: Static entry for gateway survives all expiration")
    mac = cache.lookup("10.0.1.254")
    print(f"    Lookup 10.0.1.254 -> {mac} (static, never expires)")
    print("    [HFT] Static entries for exchange gateways ensure zero-latency ARP")


# ==============================================================================
# Demo 3: ARP Resolution Process
# ==============================================================================

class SimulatedHost:
    """A simulated network host with MAC, IP, and ARP cache."""

    def __init__(self, name: str, mac: str, ip: str):
        self.name = name
        self.mac = str_to_mac(mac)
        self.mac_str = mac
        self.ip = str_to_ip(ip)
        self.ip_str = ip
        self.arp_cache = {}  # {ip_str: mac_str}

    def receive_arp(self, pkt_bytes: bytes) -> bytes | None:
        """Process an incoming ARP packet, return reply bytes or None."""
        parsed = parse_arp_packet(pkt_bytes)

        # Learn sender's mapping regardless of request/reply
        # (optimization: reduces future ARP broadcasts)
        self.arp_cache[parsed['spa_str']] = parsed['sha_str']

        if parsed['operation'] == ARP_OP_REQUEST:
            # Is this request for our IP?
            if parsed['tpa'] == self.ip:
                # Build ARP reply
                reply = build_arp_packet(
                    operation=ARP_OP_REPLY,
                    sha=self.mac,
                    spa=self.ip,
                    tha=parsed['sha'],
                    tpa=parsed['spa']
                )
                return reply
        elif parsed['operation'] == ARP_OP_REPLY:
            # Already learned the mapping above
            pass

        return None


def demo_arp_resolution_process():
    """Simulate the full ARP resolution flow between multiple hosts.

    [HFT] In co-location environments, the first packet to a new
    destination incurs ARP resolution latency (~0.5-1ms). Pre-warming
    the cache at connection startup eliminates this penalty.
    """
    print("\n" + "=" * 72)
    print("DEMO 3: Full ARP Resolution Process Simulation")
    print("=" * 72)

    # Create hosts on the same LAN segment
    hosts = {
        'A': SimulatedHost("Host_A (Trading Server)",  "aa:00:00:00:00:01", "10.0.1.10"),
        'B': SimulatedHost("Host_B (Exchange Gateway)", "bb:00:00:00:00:02", "10.0.1.20"),
        'C': SimulatedHost("Host_C (Market Data)",      "cc:00:00:00:00:03", "10.0.1.30"),
    }

    print("\n  Network hosts:")
    for label, host in hosts.items():
        print(f"    [{label}] {host.name}: IP={host.ip_str}, MAC={host.mac_str}")

    # --- Scenario 1: Host A wants to reach Host B ---
    print("\n  --- Scenario: Host A wants to send to Host B (10.0.1.20) ---")

    # Step 1: Check cache
    target_ip = "10.0.1.20"
    cached = hosts['A'].arp_cache.get(target_ip)
    print(f"\n  Step 1: Host A checks ARP cache for {target_ip}")
    print(f"    Result: {'HIT -> ' + cached if cached else 'MISS (cache empty)'}")

    # Step 2: Send ARP request (broadcast)
    print(f"\n  Step 2: Host A broadcasts ARP Request")
    arp_request = build_arp_packet(
        operation=ARP_OP_REQUEST,
        sha=hosts['A'].mac,
        spa=hosts['A'].ip,
        tha=ZERO_MAC,
        tpa=str_to_ip(target_ip)
    )
    print(f"    Frame dst: {mac_to_str(BROADCAST_MAC)} (broadcast)")
    print(f"    'Who has {target_ip}? Tell {hosts['A'].ip_str}'")

    # Step 3: All hosts receive the broadcast
    print(f"\n  Step 3: All hosts on LAN receive the broadcast")
    for label, host in hosts.items():
        if label == 'A':
            continue  # sender doesn't process its own broadcast
        reply = host.receive_arp(arp_request)
        if reply is not None:
            parsed_reply = parse_arp_packet(reply)
            print(f"    [{label}] {host.name}: This is for me! Sending ARP Reply")
            print(f"         Reply: '{host.ip_str} is at {host.mac_str}'")
            print(f"         Frame dst: {hosts['A'].mac_str} (unicast to Host A)")

            # Host A receives the reply
            hosts['A'].receive_arp(reply)
        else:
            print(f"    [{label}] {host.name}: Not for me (I am {host.ip_str}), "
                  f"but learned {hosts['A'].ip_str} -> {hosts['A'].mac_str}")

    # Step 4: Host A now has the mapping
    print(f"\n  Step 4: Host A's ARP cache after resolution")
    for ip, mac in hosts['A'].arp_cache.items():
        print(f"    {ip} -> {mac}")

    # --- Scenario 2: Host A sends to Host B again (cache hit) ---
    print(f"\n  --- Scenario: Host A sends to Host B again ---")
    cached = hosts['A'].arp_cache.get(target_ip)
    print(f"  Cache lookup for {target_ip}: HIT -> {cached}")
    print(f"  No ARP broadcast needed! Frame goes directly to {cached}")
    print(f"  [HFT] This cache hit saves ~0.5-1ms vs. a fresh ARP resolution")

    # --- Show all caches ---
    print(f"\n  --- Final ARP caches across all hosts ---")
    for label, host in hosts.items():
        entries = host.arp_cache if host.arp_cache else {"(empty)": ""}
        print(f"    [{label}] {host.name}:")
        for ip, mac in host.arp_cache.items():
            print(f"         {ip} -> {mac}")
        if not host.arp_cache:
            print(f"         (empty)")


# ==============================================================================
# Demo 4: Gratuitous ARP
# ==============================================================================

def demo_gratuitous_arp():
    """Construct gratuitous ARP packets and explain HFT failover usage.

    [HFT] This is the single most important ARP concept for HFT interviews.
    When a primary trading server fails, the backup must claim the VIP
    within microseconds. Gratuitous ARP is the mechanism that makes this
    possible without waiting for ARP cache TTL to expire across the network.
    """
    print("\n" + "=" * 72)
    print("DEMO 4: Gratuitous ARP and HFT Failover")
    print("=" * 72)

    vip = "10.0.1.100"  # Virtual IP shared between primary and backup
    primary_mac = str_to_mac("aa:00:00:00:01:01")
    backup_mac = str_to_mac("aa:00:00:00:01:02")

    print(f"\n  HFT Failover Scenario:")
    print(f"    Virtual IP (VIP) : {vip}")
    print(f"    Primary server   : MAC {mac_to_str(primary_mac)}")
    print(f"    Backup server    : MAC {mac_to_str(backup_mac)}")

    # Before failover: primary owns the VIP
    print(f"\n  --- Before failover ---")
    print(f"  All hosts/switches have: {vip} -> {mac_to_str(primary_mac)}")

    # Primary goes down, backup takes over
    print(f"\n  --- Primary server FAILS ---")
    print(f"  Backup server detects failure and claims the VIP")

    # Build gratuitous ARP from backup
    garp = build_arp_packet(
        operation=ARP_OP_REQUEST,   # Gratuitous ARPs use REQUEST opcode
        sha=backup_mac,             # NEW MAC for the VIP
        spa=str_to_ip(vip),         # Sender IP = VIP
        tha=ZERO_MAC,               # Target MAC = 00:00:00:00:00:00
        tpa=str_to_ip(vip)          # Target IP = VIP (same as sender = gratuitous)
    )

    print(f"\n  Gratuitous ARP packet (sent by backup):")
    parsed = parse_arp_packet(garp)
    print_arp_fields(parsed)
    print(f"\n  Key features of this gratuitous ARP:")
    print(f"    - SPA == TPA ({vip} == {vip}): sender queries its own IP")
    print(f"    - THA is all zeros: not asking anyone specific")
    print(f"    - Broadcast on Ethernet: ff:ff:ff:ff:ff:ff destination")
    print(f"    - SHA is backup's MAC: forces everyone to update their cache")

    print(f"\n  Hex dump:")
    print(hex_dump(garp))

    # After failover: all hosts update
    print(f"\n  --- After gratuitous ARP ---")
    print(f"  All hosts/switches now have: {vip} -> {mac_to_str(backup_mac)}")
    print(f"  Traffic seamlessly flows to the backup server")
    print(f"\n  [HFT] Failover timeline:")
    print(f"    T+0.000ms : Primary heartbeat missed")
    print(f"    T+0.001ms : Backup decides to take over")
    print(f"    T+0.002ms : Backup sends gratuitous ARP")
    print(f"    T+0.003ms : Switch updates MAC table")
    print(f"    T+0.005ms : All hosts have new mapping")
    print(f"    Total failover: ~5 microseconds with kernel bypass")

    # Also show gratuitous ARP for IP conflict detection
    print(f"\n  --- Gratuitous ARP for IP conflict detection ---")
    new_host_mac = str_to_mac("dd:ee:ff:00:11:22")
    new_host_ip = "10.0.1.50"
    garp_detect = build_arp_packet(
        operation=ARP_OP_REQUEST,
        sha=new_host_mac,
        spa=str_to_ip(new_host_ip),
        tha=ZERO_MAC,
        tpa=str_to_ip(new_host_ip)
    )
    print(f"  New host ({mac_to_str(new_host_mac)}) joining with IP {new_host_ip}")
    print(f"  Sends gratuitous ARP: 'Does anyone else have {new_host_ip}?'")
    print(f"  If a reply comes back -> IP conflict detected!")
    print(f"  If no reply -> safe to use this IP")


# ==============================================================================
# Demo 5: ARP Poisoning Simulation
# ==============================================================================

def demo_arp_poisoning_simulation():
    """Simulate ARP poisoning attack and defense with static entries.

    All simulation — no actual network activity.

    [HFT] ARP poisoning in a co-lo could redirect market data feeds or
    order flow to an attacker. This is why exchanges enforce strict VLAN
    isolation and Dynamic ARP Inspection (DAI) on all switch ports.
    """
    print("\n" + "=" * 72)
    print("DEMO 5: ARP Poisoning Attack and Defense Simulation")
    print("=" * 72)

    # Network setup
    victim_mac = "aa:00:00:00:00:01"
    victim_ip = "10.0.1.10"
    gateway_mac = "bb:00:00:00:00:01"
    gateway_ip = "10.0.1.1"
    attacker_mac = "ee:ee:ee:00:00:99"
    attacker_ip = "10.0.1.66"

    print(f"\n  Network participants:")
    print(f"    Victim  : IP={victim_ip}, MAC={victim_mac}")
    print(f"    Gateway : IP={gateway_ip}, MAC={gateway_mac}")
    print(f"    Attacker: IP={attacker_ip}, MAC={attacker_mac}")

    # --- Normal state ---
    print(f"\n  --- Normal state: Victim's ARP cache ---")
    victim_cache = ARPCache(default_ttl=300.0)
    victim_cache.add(gateway_ip, gateway_mac)
    victim_cache.add(attacker_ip, attacker_mac)
    victim_cache.display()

    # --- Attack Phase ---
    print(f"\n  --- ATTACK: Attacker sends fake ARP reply to Victim ---")
    print(f"    Attacker claims: '{gateway_ip} is at {attacker_mac}'")
    poison_pkt = build_arp_packet(
        operation=ARP_OP_REPLY,
        sha=str_to_mac(attacker_mac),   # attacker's real MAC
        spa=str_to_ip(gateway_ip),       # LIES: claims to be the gateway
        tha=str_to_mac(victim_mac),
        tpa=str_to_ip(victim_ip)
    )
    print(f"\n    Poisoned ARP reply packet:")
    parsed_poison = parse_arp_packet(poison_pkt)
    print_arp_fields(parsed_poison, indent="      ")

    # Victim accepts the fake reply (ARP has no authentication!)
    print(f"\n    Victim processes the reply (no authentication check!)...")
    victim_cache.add(gateway_ip, attacker_mac)  # cache is now poisoned

    print(f"\n  --- Victim's POISONED ARP cache ---")
    victim_cache.display()

    print(f"\n  RESULT: Victim now sends all gateway-destined traffic to attacker!")
    print(f"    Victim thinks: {gateway_ip} -> {attacker_mac}")
    print(f"    Reality:       {gateway_ip} -> {gateway_mac}")
    print(f"\n    Attacker can now:")
    print(f"      - Inspect all traffic (man-in-the-middle)")
    print(f"      - Modify packets in transit")
    print(f"      - Drop packets (denial of service)")

    # [HFT] Impact
    print(f"\n  [HFT] Impact in trading environment:")
    print(f"    - Market data redirected -> stale prices -> bad trades")
    print(f"    - Order flow intercepted -> front-running risk")
    print(f"    - Even brief poisoning causes microsecond-level disruption")

    # --- Defense: Static ARP entries ---
    print(f"\n  --- DEFENSE: Static ARP entries ---")
    defended_cache = ARPCache(default_ttl=300.0)
    defended_cache.add(gateway_ip, gateway_mac, entry_type="static")
    defended_cache.add(attacker_ip, attacker_mac)  # dynamic
    print(f"  Cache with static entry for gateway:")
    defended_cache.display()

    print(f"\n  Attacker sends same poison packet...")
    # Static entries cannot be overwritten by dynamic ARP
    print(f"  Static entry for {gateway_ip} CANNOT be overwritten by ARP reply")
    print(f"  Cache remains correct:")
    defended_cache.display()

    # --- Other defenses ---
    print(f"\n  --- Other defenses ---")
    print(f"    1. Dynamic ARP Inspection (DAI):")
    print(f"       Switch validates ARP packets against DHCP snooping table")
    print(f"       Drops ARP packets with mismatched IP-MAC bindings")
    print(f"    2. ARP rate limiting:")
    print(f"       Limits ARP packets per port per second")
    print(f"       Prevents ARP flood/storm attacks")
    print(f"    3. 802.1X port authentication:")
    print(f"       Only authenticated devices can send on the port")
    print(f"    4. VLAN segmentation:")
    print(f"       Isolate trading systems into separate broadcast domains")
    print(f"       Attacker in VLAN 100 cannot ARP-poison hosts in VLAN 200")
    print(f"    5. [HFT] Kernel bypass with static ARP tables:")
    print(f"       DPDK/OpenOnload apps often use hardcoded ARP mappings")
    print(f"       No dynamic ARP = no poisoning surface")


# ==============================================================================
# Main
# ==============================================================================

if __name__ == "__main__":
    print("*" * 72)
    print("*  Day 17: ARP — Address Resolution Protocol")
    print("*  Bridging Layer 3 (IP) to Layer 2 (MAC)")
    print("*" * 72)

    demo_build_parse_arp_packets()
    demo_arp_cache_simulator()
    demo_arp_resolution_process()
    demo_gratuitous_arp()
    demo_arp_poisoning_simulation()

    print("\n" + "=" * 72)
    print("KEY TAKEAWAYS")
    print("=" * 72)
    print("""
  1. ARP maps IP addresses to MAC addresses — essential for putting frames
     on the wire. The packet is only 28 bytes (IPv4/Ethernet).

  2. ARP Request is broadcast (ff:ff:ff:ff:ff:ff), ARP Reply is unicast.
     Broadcasts hit every host on the L2 domain — keep domains small.

  3. ARP cache stores recent mappings with TTL (60-300s). Cache misses
     cost ~0.5-1ms for the broadcast-and-wait cycle.

  4. Gratuitous ARP (SPA == TPA) forces cache updates across the network.
     Critical for HFT failover: backup server claims VIP in microseconds.

  5. ARP has ZERO authentication. Any host can claim any IP-to-MAC mapping.
     Defend with DAI, static entries, VLANs, and 802.1X.

  6. [HFT] Pre-warm ARP caches at startup, use static entries for critical
     paths, minimize broadcast domain size in co-lo, and consider kernel
     bypass with hardcoded ARP tables for the ultimate latency reduction.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 826 — An Ethernet Address Resolution Protocol — the original
#   ARP request/reply mechanism and cache behavior —
#   https://www.rfc-editor.org/rfc/rfc826
# - RFC 5227 — IPv4 Address Conflict Detection — gratuitous ARP and how
#   hosts probe/defend addresses to detect duplicates —
#   https://www.rfc-editor.org/rfc/rfc5227
# =============================================================================
