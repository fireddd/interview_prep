"""
Day 20: Routing Fundamentals
==============================

Topics Covered:
    1. Routing Table Structure
    2. Longest Prefix Match (LPM) Algorithm
    3. Default Route (0.0.0.0/0)
    4. Directly Connected Routes
    5. Static vs Dynamic Routing
    6. Routing Metrics (hop count, bandwidth, delay, cost)
    7. Administrative Distance
    8. Routing Table Lookup Process
    9. ECMP (Equal-Cost Multi-Path)

=============================================================================
SECTION 1: ROUTING TABLE STRUCTURE
=============================================================================

A routing table is the data structure routers use to decide where to forward
packets. Every IP packet that arrives at a router triggers a lookup in the
routing table. The table maps destination networks to next-hop addresses.

Each entry in a routing table contains:

    +------------------+----------+----------+-----------+--------+-------+
    | Dest Network     | Netmask  | Next Hop | Interface | Metric | AD    |
    +------------------+----------+----------+-----------+--------+-------+
    | 10.0.0.0         | /8       | 10.1.1.1 | eth0      | 10     | 120   |
    | 192.168.1.0      | /24      | Direct   | eth1      | 0      | 0     |
    | 172.16.0.0       | /16      | 10.1.1.2 | eth0      | 20     | 110   |
    | 0.0.0.0          | /0       | 10.1.1.1 | eth0      | 1      | 1     |
    +------------------+----------+----------+-----------+--------+-------+

    - Destination Network: The network address this route matches against
    - Netmask/Prefix Length: Defines how many bits are the "network" portion
    - Next Hop: IP address of the next router (or "Direct" for connected)
    - Interface: The local interface to send packets out of
    - Metric: Cost of using this route (lower is better)
    - AD (Administrative Distance): Trustworthiness of the route source

    HFT RELEVANCE: Every packet a trading system sends traverses at least
    one routing table lookup. In kernel-bypass setups (DPDK, ef_vi), the
    application itself must implement its own routing logic -- understanding
    routing table structure is essential for building custom network stacks.


=============================================================================
SECTION 2: LONGEST PREFIX MATCH (LPM) ALGORITHM
=============================================================================

When a packet arrives, the router must decide which routing table entry
to use. Multiple entries may match the destination IP. LPM selects the
entry with the most specific (longest) prefix match.

Example: Destination IP = 10.1.2.100

    Route 1:  10.0.0.0/8       (matches -- 8 bits match)
    Route 2:  10.1.0.0/16      (matches -- 16 bits match)
    Route 3:  10.1.2.0/24      (matches -- 24 bits match)   <-- WINNER
    Route 4:  10.1.3.0/24      (does NOT match)
    Route 5:  0.0.0.0/0        (matches -- 0 bits, default)

    LPM Lookup Process:
    +------------------------------------------------------+
    |  Destination IP: 10.1.2.100                          |
    |                                                      |
    |  Step 1: Convert to binary                           |
    |    00001010.00000001.00000010.01100100                |
    |                                                      |
    |  Step 2: AND with each route's netmask               |
    |    10.0.0.0/8   -> mask 11111111.00000000...         |
    |    10.1.0.0/16  -> mask 11111111.11111111.00...      |
    |    10.1.2.0/24  -> mask 11111111.11111111.11111111.0 |
    |                                                      |
    |  Step 3: Check if (IP AND mask) == network address   |
    |    /8:  10.0.0.0  == 10.0.0.0   -> MATCH             |
    |    /16: 10.1.0.0  == 10.1.0.0   -> MATCH             |
    |    /24: 10.1.2.0  == 10.1.2.0   -> MATCH (longest!)  |
    |                                                      |
    |  Step 4: Select longest prefix -> /24 wins           |
    +------------------------------------------------------+

    HFT RELEVANCE: LPM is a classic interview question at trading firms.
    Hardware-based LPM (TCAM in switches) achieves O(1) lookup. Software
    LPM implementations use tries (Patricia/radix trees) for O(W) lookup
    where W = address width (32 for IPv4). For ultra-low-latency routing,
    some firms flatten routes into a direct-indexed array for O(1) lookups
    at the cost of memory.


=============================================================================
SECTION 3: DEFAULT ROUTE (0.0.0.0/0)
=============================================================================

The default route (0.0.0.0/0) is the "catch-all" -- it matches every
destination IP because its prefix length is 0 (zero bits to match).

    - Used when no more specific route exists for a destination
    - Acts as the "gateway of last resort"
    - Without a default route, packets to unknown destinations are dropped
    - In LPM, the default route always loses to any more specific route

    Typical use: Host -> Default Gateway -> Internet
    A host usually has just one route: the default route pointing at its
    gateway router. The router then has the full routing table.

    HFT RELEVANCE: Trading servers typically have simple routing tables
    with a default route to the upstream router, plus specific routes for
    the exchange network segments. Fewer routes = faster lookup = lower
    per-packet overhead. Static routes to exchange subnets ensure traffic
    never takes an unexpected path.


=============================================================================
SECTION 4: DIRECTLY CONNECTED ROUTES
=============================================================================

When a router interface is configured with an IP address and brought up,
a "directly connected" route is automatically added to the routing table.

    Example: Interface eth0 configured with 192.168.1.1/24
    -> Route added: 192.168.1.0/24 via eth0 (Connected, metric 0)

    These routes have:
    - Administrative Distance: 0 (most trusted -- it is directly observed)
    - Metric: 0 (no cost -- the network is right here)
    - Next Hop: none needed (destination is on the same L2 segment)

    HFT RELEVANCE: Trading servers are typically on the same L2 segment as
    the exchange gateway. Directly connected routes mean zero routing hops
    between the server and the exchange, eliminating router forwarding
    latency entirely. This is why co-location matters: it puts your server
    on the same switch/subnet as the exchange matching engine.


=============================================================================
SECTION 5: STATIC VS DYNAMIC ROUTING
=============================================================================

Static Routing:
    - Routes manually configured by an administrator
    - Do not change unless manually updated
    - No protocol overhead (no routing protocol messages)
    - Predictable, deterministic forwarding path
    - Does NOT adapt to link failures automatically

Dynamic Routing:
    - Routes learned automatically via routing protocols
    - Protocols: RIP, OSPF, EIGRP, BGP, IS-IS
    - Adapts to topology changes (link failures, new paths)
    - Protocol overhead: periodic updates consume bandwidth and CPU
    - Convergence time: delay before all routers agree on new topology

    +-------------------+------------------+------------------------+
    | Attribute         | Static           | Dynamic                |
    +-------------------+------------------+------------------------+
    | Configuration     | Manual           | Automatic (protocol)   |
    | Adaptability      | None             | Adapts to changes      |
    | Overhead          | Zero             | Protocol messages      |
    | Scalability       | Poor (large net) | Good                   |
    | Predictability    | Deterministic    | Depends on convergence |
    | Failure recovery  | Manual fix       | Automatic rerouting    |
    +-------------------+------------------+------------------------+

    HFT RELEVANCE: Trading networks almost always use STATIC routes within
    the data center. Why? Deterministic latency. Dynamic routing protocols
    introduce jitter during convergence events. A static route guarantees
    the packet always takes the same path. For WAN links between data
    centers, BGP is used but heavily tuned with static-like policies.

INTERVIEW: Q: What is the difference between static and dynamic routing?
           A: Static routes are manually configured and never change unless
              an admin modifies them. They offer zero protocol overhead and
              deterministic forwarding. Dynamic routes are learned via
              protocols (OSPF, BGP, etc.) that exchange topology information
              and automatically adapt to changes. In HFT, static routing is
              preferred within the data center for predictable latency,
              while dynamic routing (BGP) handles inter-datacenter paths.

INTERVIEW: Q: What is the default route and when is it used?
           A: The default route is 0.0.0.0/0, which matches any destination.
              It is used as the "gateway of last resort" when no more
              specific route matches the destination IP. In LPM, it has
              prefix length 0 so it always loses to any other matching
              route. Hosts typically have only a default route pointing at
              their gateway router.


=============================================================================
SECTION 6: ROUTING METRICS
=============================================================================

Routing metrics determine the "cost" of a path. When multiple routes exist
to the same destination, the metric decides which route is preferred (lower
metric = better).

Different routing protocols use different metrics:

    +----------+------------------+---------------------------------------+
    | Protocol | Metric           | Description                           |
    +----------+------------------+---------------------------------------+
    | RIP      | Hop count        | Number of routers to traverse         |
    | OSPF     | Cost (bandwidth) | 10^8 / bandwidth (bps), lower=better |
    | EIGRP    | Composite        | Bandwidth + delay (+ load, reliability|
    | BGP      | AS path length   | Number of AS hops + policy attrs      |
    +----------+------------------+---------------------------------------+

    Metric comparison for the same topology:

                  [A]---10G---[B]---10G---[D]
                   |                       |
                   +---1G---[C]---1G------+

    Path A->B->D:  RIP=2 hops,  OSPF cost=10+10=20
    Path A->C->D:  RIP=2 hops,  OSPF cost=100+100=200

    RIP: Both paths equal (2 hops each) -> load balance
    OSPF: A->B->D wins (cost 20 < 200) -> picks faster path

    HFT RELEVANCE: Hop count is a terrible metric for latency-sensitive
    trading. A 2-hop path over 10G links is vastly faster than a 2-hop
    path over 1G links. OSPF's bandwidth-based cost better reflects actual
    performance. Trading firms often manually set OSPF costs to engineer
    traffic over the lowest-latency paths.

INTERVIEW: Q: How do routing metrics affect path selection?
           A: Metrics quantify path cost. Lower metric = preferred path.
              RIP uses hop count (number of routers), which ignores link
              speed. OSPF uses bandwidth-inverse cost, so faster links are
              preferred. EIGRP uses a composite of bandwidth and delay.
              When two paths to the same destination have equal metrics,
              the router can load-balance across them (ECMP). In HFT,
              metrics are often manually tuned so traffic flows over the
              lowest-latency physical path.


=============================================================================
SECTION 7: ADMINISTRATIVE DISTANCE
=============================================================================

Administrative Distance (AD) determines which routing SOURCE is most
trustworthy when multiple protocols provide routes to the same destination.
It is NOT the same as the metric -- AD selects between routing protocols,
while metric selects between routes within the same protocol.

    +----------------------------+-----+
    | Route Source                | AD  |
    +----------------------------+-----+
    | Directly connected         |  0  |
    | Static route               |  1  |
    | EIGRP (summary)            |  5  |
    | eBGP                       | 20  |
    | EIGRP (internal)           | 90  |
    | OSPF                       | 110 |
    | IS-IS                      | 115 |
    | RIP                        | 120 |
    | EIGRP (external)           | 170 |
    | iBGP                       | 200 |
    +----------------------------+-----+

    Lower AD = more trusted. If OSPF (AD=110) and RIP (AD=120) both
    advertise a route to 10.0.0.0/8, the OSPF route wins because 110 < 120.

INTERVIEW: Q: What is administrative distance?
           A: Administrative distance is a value (0-255) that ranks the
              trustworthiness of different routing sources. When multiple
              protocols offer routes to the same destination, the route
              with the lowest AD is installed in the routing table. For
              example, a directly connected route (AD=0) always beats an
              OSPF route (AD=110), which beats a RIP route (AD=120).
              AD selects between protocols; metrics select within a protocol.


=============================================================================
SECTION 8: ROUTING TABLE LOOKUP PROCESS
=============================================================================

When a packet arrives at a router, the following process occurs:

    1. Extract destination IP from the IP header
    2. Search routing table for all matching entries (prefix matches)
    3. Apply Longest Prefix Match to find the best entry
    4. If multiple entries with same prefix length, compare AD
    5. If same AD, compare metric
    6. If same metric, ECMP load-balance (if supported)
    7. If no match at all, use default route (0.0.0.0/0)
    8. If no default route, drop the packet (ICMP Dest Unreachable)

    +-------------------------------------------------------------------+
    |  Packet arrives: Dst IP = 10.1.2.100                              |
    |                                                                   |
    |  Routing Table:                                                   |
    |    10.0.0.0/8    via 192.168.1.1  [120/3]  (RIP, 3 hops)         |
    |    10.1.0.0/16   via 192.168.1.2  [110/20] (OSPF, cost 20)       |
    |    10.1.2.0/24   via 192.168.1.3  [110/10] (OSPF, cost 10)       |
    |    10.1.2.0/24   via 192.168.1.4  [110/10] (OSPF, cost 10)       |
    |    0.0.0.0/0     via 192.168.1.1  [1/0]   (Static default)       |
    |                                                                   |
    |  Step 1: LPM -> /24 beats /16 beats /8 beats /0                  |
    |  Step 2: Two /24 routes, same AD (110), same metric (10)          |
    |  Step 3: ECMP -> load-balance between 192.168.1.3 & 192.168.1.4  |
    +-------------------------------------------------------------------+

    Notation: [AD/metric] e.g. [110/10] = OSPF with cost 10

    HFT RELEVANCE: The routing table lookup is per-packet overhead. In
    the Linux kernel, the FIB (Forwarding Information Base) uses an
    LC-trie for O(log n) lookups. With kernel bypass, the application
    must implement its own lookup. For a small number of routes (typical
    in HFT), a flat array with linear search is often faster than a trie
    due to better cache behavior.


=============================================================================
SECTION 9: ECMP (EQUAL-COST MULTI-PATH)
=============================================================================

ECMP allows a router to load-balance traffic across multiple paths that
have the same prefix length, AD, and metric. This increases aggregate
bandwidth and provides redundancy.

    ECMP Load Distribution:

    +--------+          Path 1: via R2 (cost 10)          +--------+
    |        |============================================|        |
    |   R1   |          Path 2: via R3 (cost 10)          |   R4   |
    |        |============================================|        |
    |        |          Path 3: via R5 (cost 10)          |        |
    |        |============================================|        |
    +--------+                                            +--------+

    ECMP distribution methods:
    - Per-packet round-robin: Simple but causes packet reordering (bad!)
    - Per-flow hashing: Hash on (src_ip, dst_ip, src_port, dst_port, proto)
      to assign each flow to a consistent path (no reordering)
    - Weighted ECMP: Distribute proportionally based on link capacity

    Per-flow hash ensures all packets of the same TCP connection take the
    same path, preventing reordering while still distributing load across
    different flows.

    HFT RELEVANCE: ECMP is used in data center fabrics (Clos/leaf-spine)
    to distribute traffic across multiple uplinks. For trading, per-flow
    hashing is critical -- packet reordering triggers TCP retransmissions
    and adds latency. Some firms avoid ECMP entirely on trading paths,
    preferring a single deterministic route for predictable latency. ECMP
    can also cause asymmetric paths where request and response take
    different routes, complicating latency measurement.

INTERVIEW: Q: How does longest prefix match work and why is it used?
           A: LPM compares the destination IP against all routing table
              entries by ANDing the IP with each entry's netmask and
              checking if the result equals the network address. Among all
              matches, the entry with the longest prefix (most specific
              netmask) wins. It is used because more specific routes
              represent more precise knowledge about where to send traffic.
              For example, a /24 route to a specific subnet should override
              a /8 route that covers a broader range.

INTERVIEW: Q: How does ECMP distribute traffic?
           A: ECMP uses a hash function over packet header fields (typically
              a 5-tuple: src IP, dst IP, src port, dst port, protocol) to
              assign each flow to one of the equal-cost paths. This ensures
              all packets in the same TCP connection follow the same path,
              preventing reordering. Different flows get distributed across
              paths for aggregate bandwidth. Per-packet round-robin is
              simpler but causes reordering and is rarely used in practice.
"""

import struct
import socket
import hashlib


# =============================================================================
# DEMO 1: Build a Routing Table and Perform LPM Lookups
# =============================================================================

def demo_routing_table_lpm():
    """Build a routing table and demonstrate longest prefix match lookups."""
    print("=" * 70)
    print("DEMO 1: Routing Table and Longest Prefix Match (LPM)")
    print("=" * 70)

    # Routing table: list of (network_addr, prefix_len, next_hop, interface, metric, ad, source)
    # We store network addresses as 32-bit integers for efficient bitwise comparison
    routing_table = [
        # (network_int,   prefix_len, next_hop,       interface, metric, AD,  source)
        (_ip_to_int("10.0.0.0"),       8,  "192.168.1.1",  "eth0",    3,  120, "RIP"),
        (_ip_to_int("10.1.0.0"),      16,  "192.168.1.2",  "eth0",   20,  110, "OSPF"),
        (_ip_to_int("10.1.2.0"),      24,  "192.168.1.3",  "eth1",   10,  110, "OSPF"),
        (_ip_to_int("172.16.0.0"),    16,  "192.168.1.5",  "eth0",   30,  110, "OSPF"),
        (_ip_to_int("172.16.5.0"),    24,  "192.168.1.6",  "eth2",    5,   90, "EIGRP"),
        (_ip_to_int("192.168.1.0"),   24,  "Direct",       "eth0",    0,    0, "Connected"),
        (_ip_to_int("192.168.2.0"),   24,  "Direct",       "eth1",    0,    0, "Connected"),
        (_ip_to_int("0.0.0.0"),        0,  "192.168.1.1",  "eth0",    1,    1, "Static"),
    ]

    # Display the routing table
    print(f"\n{'Destination':<18} {'Mask':<6} {'Next Hop':<16} {'Iface':<7} "
          f"{'Metric':<7} {'AD':<5} {'Source'}")
    print("-" * 78)
    for net_int, prefix, nh, iface, metric, ad, source in routing_table:
        net_str = _int_to_ip(net_int)
        print(f"{net_str:<18} /{prefix:<4} {nh:<16} {iface:<7} "
              f"{metric:<7} {ad:<5} {source}")

    # Perform LPM lookups for several destination IPs
    test_ips = [
        "10.1.2.100",     # Should match 10.1.2.0/24
        "10.1.3.50",      # Should match 10.1.0.0/16
        "10.5.0.1",       # Should match 10.0.0.0/8
        "172.16.5.99",    # Should match 172.16.5.0/24
        "172.16.10.1",    # Should match 172.16.0.0/16
        "192.168.1.50",   # Should match 192.168.1.0/24 (connected)
        "8.8.8.8",        # Should match default route 0.0.0.0/0
    ]

    print(f"\n--- LPM Lookup Results ---\n")
    print(f"{'Destination IP':<18} {'Matched Route':<20} {'Next Hop':<16} "
          f"{'Iface':<7} {'Source'}")
    print("-" * 78)

    for ip_str in test_ips:
        ip_int = _ip_to_int(ip_str)
        best_match = _lpm_lookup(routing_table, ip_int)
        if best_match:
            net_int, prefix, nh, iface, metric, ad, source = best_match
            net_str = f"{_int_to_ip(net_int)}/{prefix}"
            print(f"{ip_str:<18} {net_str:<20} {nh:<16} {iface:<7} {source}")
        else:
            print(f"{ip_str:<18} {'NO MATCH':<20} {'DROP':<16}")

    print()


def _ip_to_int(ip_str):
    """Convert dotted-decimal IP string to 32-bit integer using struct."""
    # socket.inet_aton returns 4 bytes in network byte order
    packed = socket.inet_aton(ip_str)
    # Unpack as big-endian unsigned 32-bit integer
    return struct.unpack("!I", packed)[0]


def _int_to_ip(ip_int):
    """Convert 32-bit integer back to dotted-decimal IP string."""
    packed = struct.pack("!I", ip_int)
    return socket.inet_ntoa(packed)


def _prefix_to_mask(prefix_len):
    """Convert prefix length to 32-bit mask integer.

    Example: prefix_len=24 -> 0xFFFFFF00 (255.255.255.0)
    """
    if prefix_len == 0:
        return 0
    return (0xFFFFFFFF << (32 - prefix_len)) & 0xFFFFFFFF


def _lpm_lookup(routing_table, dst_ip_int):
    """Perform Longest Prefix Match lookup.

    Returns the routing table entry with the longest matching prefix.
    This is the core algorithm routers use for every packet forwarded.
    """
    best_match = None
    best_prefix_len = -1

    for entry in routing_table:
        net_int, prefix_len, nh, iface, metric, ad, source = entry
        mask = _prefix_to_mask(prefix_len)

        # Check: does (dst_ip AND mask) equal the network address?
        if (dst_ip_int & mask) == (net_int & mask):
            # Longer prefix = more specific = better match
            if prefix_len > best_prefix_len:
                best_prefix_len = prefix_len
                best_match = entry

    return best_match


# =============================================================================
# DEMO 2: Why Longest Prefix Wins -- Prefix Match Comparison
# =============================================================================

def demo_prefix_match_comparison():
    """Show step-by-step why longest prefix match selects the most specific route."""
    print("=" * 70)
    print("DEMO 2: Why Longest Prefix Wins -- Step-by-Step Comparison")
    print("=" * 70)

    dst_ip_str = "10.1.2.100"
    dst_ip_int = _ip_to_int(dst_ip_str)

    # Pack and unpack to show binary representation
    dst_bytes = struct.pack("!I", dst_ip_int)
    dst_binary = format(dst_ip_int, '032b')

    print(f"\n  Destination IP: {dst_ip_str}")
    print(f"  Hex:            0x{dst_ip_int:08x}")
    print(f"  Binary:         {_format_binary(dst_binary)}")
    print(f"  Packed bytes:   {' '.join(f'0x{b:02x}' for b in dst_bytes)}")

    # Routes to compare
    routes = [
        ("10.0.0.0",     8, "Gateway-A"),
        ("10.1.0.0",    16, "Gateway-B"),
        ("10.1.2.0",    24, "Gateway-C"),
        ("10.1.3.0",    24, "Gateway-X"),   # Does NOT match
        ("0.0.0.0",      0, "Default-GW"),
    ]

    print(f"\n  {'Route':<18} {'Mask (binary)':<37} {'Match?':<8} {'Bits'}")
    print("  " + "-" * 75)

    for net_str, prefix, gw in routes:
        net_int = _ip_to_int(net_str)
        mask = _prefix_to_mask(prefix)
        mask_binary = format(mask, '032b')

        # Perform the AND operation
        result = dst_ip_int & mask
        network = net_int & mask
        matches = (result == network)

        # Show the masked portions
        mask_display = _format_binary(mask_binary).replace('0', '.')
        match_str = f"YES ({prefix}b)" if matches else "NO"

        print(f"  {net_str + '/' + str(prefix):<18} {mask_display:<37} "
              f"{match_str:<8} {gw}")

        if matches:
            result_binary = format(result, '032b')
            net_binary = format(network, '032b')
            # Show the AND result
            print(f"    IP & mask = {_int_to_ip(result):<15}  "
                  f"net & mask = {_int_to_ip(network):<15}  -> EQUAL")

    print(f"\n  Winner: 10.1.2.0/24 via Gateway-C (longest prefix = 24 bits)")
    print(f"  The /24 route is the most specific match -- it knows exactly")
    print(f"  which /24 subnet the destination belongs to.")

    # HFT context
    print(f"\n  HFT NOTE: In hardware (TCAM), all prefix comparisons happen")
    print(f"  in parallel in a single clock cycle. In software, a linear scan")
    print(f"  of N routes is O(N). A Patricia trie achieves O(W) where W=32")
    print(f"  for IPv4. For small route tables (<100 entries), linear scan")
    print(f"  with CPU cache prefetch can beat trie lookups.")
    print()


def _format_binary(binary_str):
    """Format a 32-bit binary string with dots between octets."""
    return f"{binary_str[0:8]}.{binary_str[8:16]}.{binary_str[16:24]}.{binary_str[24:32]}"


# =============================================================================
# DEMO 3: ECMP Path Selection Simulation
# =============================================================================

def demo_ecmp_simulation():
    """Simulate ECMP load distribution using hashing and round-robin."""
    print("=" * 70)
    print("DEMO 3: ECMP Path Selection -- Hashing vs Round-Robin")
    print("=" * 70)

    # Three equal-cost paths to 10.0.0.0/8
    ecmp_paths = [
        {"next_hop": "192.168.1.1", "interface": "eth0", "via": "Router-B"},
        {"next_hop": "192.168.1.2", "interface": "eth1", "via": "Router-C"},
        {"next_hop": "192.168.1.3", "interface": "eth2", "via": "Router-D"},
    ]

    print(f"\n  ECMP Topology:")
    print(f"                     +----[Router-B]----+")
    print(f"                     |   cost=10, eth0  |")
    print(f"  [Source]---[R1]----+----[Router-C]----+----[R4]---[Dest]")
    print(f"                     |   cost=10, eth1  |")
    print(f"                     +----[Router-D]----+")
    print(f"                         cost=10, eth2")

    # Simulated flows: (src_ip, dst_ip, src_port, dst_port, protocol)
    flows = [
        ("192.168.1.100", "10.0.0.50",  12345, 80,   6),   # TCP HTTP
        ("192.168.1.100", "10.0.0.50",  12346, 80,   6),   # TCP HTTP (diff src port)
        ("192.168.1.101", "10.0.0.50",  54321, 443,  6),   # TCP HTTPS
        ("192.168.1.100", "10.0.1.50",  12345, 80,   6),   # Same src, diff dst
        ("192.168.1.102", "10.0.0.51",  33333, 8080, 6),   # Different flow
        ("192.168.1.103", "10.0.2.10",  44444, 9000, 17),  # UDP
        ("192.168.1.100", "10.0.0.50",  12345, 80,   6),   # Repeat of flow 1
        ("192.168.1.104", "10.0.3.20",  55555, 443,  6),   # Another HTTPS
    ]

    num_paths = len(ecmp_paths)

    # --- Method 1: Per-flow hashing (standard ECMP) ---
    print(f"\n  --- Method 1: Per-Flow Hash (5-tuple) ---")
    print(f"  {'Flow (src -> dst:port)':<40} {'Hash':<12} {'Path':<10} {'Via'}")
    print("  " + "-" * 72)

    path_counts_hash = [0] * num_paths
    for src_ip, dst_ip, src_port, dst_port, proto in flows:
        # Build 5-tuple and hash it
        # Pack the 5-tuple into bytes using struct for consistent hashing
        five_tuple = struct.pack("!4s4sHHB",
                                 socket.inet_aton(src_ip),
                                 socket.inet_aton(dst_ip),
                                 src_port, dst_port, proto)
        hash_val = int(hashlib.md5(five_tuple).hexdigest(), 16)
        path_idx = hash_val % num_paths
        path_counts_hash[path_idx] += 1

        flow_str = f"{src_ip}:{src_port} -> {dst_ip}:{dst_port}"
        proto_str = "TCP" if proto == 6 else "UDP"
        print(f"  {flow_str:<40} {hash_val % 1000:>4}...   "
              f"Path {path_idx + 1:<4} {ecmp_paths[path_idx]['via']}")

    print(f"\n  Distribution: ", end="")
    for i, count in enumerate(path_counts_hash):
        print(f"Path {i+1}: {count} flows  ", end="")
    print()

    # Show that the same flow always hashes to the same path (consistency)
    print(f"\n  KEY PROPERTY: Flow 1 and Flow 7 are identical -> same path!")
    print(f"  Per-flow hashing ensures no packet reordering within a flow.")

    # --- Method 2: Round-robin (for comparison -- rarely used) ---
    print(f"\n  --- Method 2: Round-Robin (per-packet, NOT recommended) ---")
    path_counts_rr = [0] * num_paths
    print(f"  {'Packet #':<12} {'Path':<10} {'Via'}")
    print("  " + "-" * 32)
    for i in range(8):
        path_idx = i % num_paths
        path_counts_rr[path_idx] += 1
        print(f"  Packet {i+1:<5} Path {path_idx + 1:<5} {ecmp_paths[path_idx]['via']}")

    print(f"\n  Distribution: ", end="")
    for i, count in enumerate(path_counts_rr):
        print(f"Path {i+1}: {count} pkts  ", end="")
    print()

    print(f"\n  WARNING: Round-robin causes packet reordering within flows!")
    print(f"  Packets of the same TCP connection may arrive out of order,")
    print(f"  triggering duplicate ACKs and retransmissions. Always use")
    print(f"  per-flow hashing in production.")

    # --- ECMP load distribution visualization ---
    print(f"\n  --- ECMP Load Distribution (1000 random flows) ---")
    path_counts_sim = [0] * num_paths
    for i in range(1000):
        # Simulate random 5-tuple
        five_tuple = struct.pack("!IIHHb", i * 7 + 1, i * 13 + 7,
                                 (i * 31) % 65535, 80, 6)
        hash_val = int(hashlib.md5(five_tuple).hexdigest(), 16)
        path_idx = hash_val % num_paths
        path_counts_sim[path_idx] += 1

    total = sum(path_counts_sim)
    print(f"  Path 1 (Router-B): {path_counts_sim[0]:>4} flows "
          f"({path_counts_sim[0]/total*100:.1f}%) "
          f"{'#' * (path_counts_sim[0] // 20)}")
    print(f"  Path 2 (Router-C): {path_counts_sim[1]:>4} flows "
          f"({path_counts_sim[1]/total*100:.1f}%) "
          f"{'#' * (path_counts_sim[1] // 20)}")
    print(f"  Path 3 (Router-D): {path_counts_sim[2]:>4} flows "
          f"({path_counts_sim[2]/total*100:.1f}%) "
          f"{'#' * (path_counts_sim[2] // 20)}")
    print(f"  Ideal:             {total//3:>4} flows (33.3%) each")
    print()


# =============================================================================
# DEMO 4: Routing Metrics Comparison
# =============================================================================

def demo_routing_metrics():
    """Show how different metrics pick different paths for the same topology."""
    print("=" * 70)
    print("DEMO 4: Routing Metrics -- How Different Protocols Choose Paths")
    print("=" * 70)

    # Topology:
    #   A ---10G--- B ---10G--- D
    #   |                       |
    #   +---1G--- C ---1G------+
    #   |                       |
    #   +---10G-- E --100M-- F -+

    print(f"\n  Network Topology:")
    print(f"")
    print(f"     [A]----10G----[B]----10G----[D]")
    print(f"      |                           |")
    print(f"      +-----1G----[C]-----1G-----+")
    print(f"      |                           |")
    print(f"      +----10G----[E]---100M---[F]+")
    print(f"")
    print(f"  Goal: Find best path from A to D")

    # Define paths with their link properties
    paths = [
        {
            "name": "A -> B -> D",
            "hops": 2,
            "links": [
                {"from": "A", "to": "B", "bw_gbps": 10, "delay_us": 5},
                {"from": "B", "to": "D", "bw_gbps": 10, "delay_us": 5},
            ],
        },
        {
            "name": "A -> C -> D",
            "hops": 2,
            "links": [
                {"from": "A", "to": "C", "bw_gbps": 1, "delay_us": 10},
                {"from": "C", "to": "D", "bw_gbps": 1, "delay_us": 10},
            ],
        },
        {
            "name": "A -> E -> F -> D",
            "hops": 3,
            "links": [
                {"from": "A", "to": "E", "bw_gbps": 10, "delay_us": 3},
                {"from": "E", "to": "F", "bw_gbps": 0.1, "delay_us": 50},
                {"from": "F", "to": "D", "bw_gbps": 0.1, "delay_us": 2},  # short link but slow
            ],
        },
    ]

    # Calculate metrics for each path
    print(f"\n  {'Path':<22} {'Hops':<6} {'OSPF Cost':<12} {'Min BW':<10} "
          f"{'Total Delay':<14} {'Bottleneck'}")
    print("  " + "-" * 72)

    results = []
    for path in paths:
        hops = path["hops"]
        # OSPF cost = sum of (reference_bw / link_bw) for each link
        # Reference bandwidth = 100 Gbps (common modern default)
        ref_bw = 100  # Gbps
        ospf_cost = sum(int(ref_bw / link["bw_gbps"]) for link in path["links"])
        min_bw = min(link["bw_gbps"] for link in path["links"])
        total_delay = sum(link["delay_us"] for link in path["links"])
        bottleneck = min(path["links"], key=lambda l: l["bw_gbps"])
        bottleneck_str = f"{bottleneck['from']}->{bottleneck['to']} ({bottleneck['bw_gbps']}G)"

        results.append((path["name"], hops, ospf_cost, min_bw, total_delay, bottleneck_str))
        print(f"  {path['name']:<22} {hops:<6} {ospf_cost:<12} {min_bw:<10.1f} "
              f"{total_delay:<14} {bottleneck_str}")

    # Show which protocol picks which path
    print(f"\n  --- Protocol Decisions ---")

    # RIP: lowest hop count
    rip_winner = min(results, key=lambda r: r[1])
    print(f"  RIP (hop count):    {rip_winner[0]} ({rip_winner[1]} hops)")

    # Note: RIP sees A->B->D and A->C->D as equal (both 2 hops)
    rip_ties = [r for r in results if r[1] == rip_winner[1]]
    if len(rip_ties) > 1:
        tie_names = " and ".join(r[0] for r in rip_ties)
        print(f"    TIE: {tie_names} both have {rip_winner[1]} hops -> ECMP!")
        print(f"    Problem: A->C->D uses 1G links while A->B->D uses 10G links.")
        print(f"    RIP cannot distinguish -- it sends traffic over the slow path too!")

    # OSPF: lowest cost (bandwidth-based)
    ospf_winner = min(results, key=lambda r: r[2])
    print(f"\n  OSPF (cost):        {ospf_winner[0]} (cost {ospf_winner[2]})")
    print(f"    OSPF correctly picks the path with the highest bandwidth.")

    # EIGRP-like: composite (bandwidth + delay)
    # Simplified: metric = (10^7 / min_bw_kbps) + sum_delay_us
    eigrp_metrics = []
    for r in results:
        name, hops, _, min_bw, total_delay, _ = r
        min_bw_kbps = min_bw * 1_000_000  # Convert Gbps to Kbps
        eigrp_metric = int(10_000_000 / min_bw_kbps) + total_delay
        eigrp_metrics.append((name, eigrp_metric))

    eigrp_winner = min(eigrp_metrics, key=lambda r: r[1])
    print(f"\n  EIGRP (composite):  {eigrp_winner[0]} (metric {eigrp_winner[1]})")
    for name, metric in eigrp_metrics:
        marker = " <-- best" if name == eigrp_winner[0] else ""
        print(f"    {name}: metric = {metric}{marker}")

    # Latency-optimized (what HFT cares about)
    latency_winner = min(results, key=lambda r: r[4])
    print(f"\n  Latency-optimized:  {latency_winner[0]} ({latency_winner[4]} us)")
    print(f"    HFT firms would manually set OSPF costs or use static routes")
    print(f"    to force traffic over the lowest-latency path, regardless of")
    print(f"    what the default metric calculation produces.")
    print()


# =============================================================================
# DEMO 5: Full Routing Table Implementation (Add/Delete/Lookup)
# =============================================================================

class RoutingTable:
    """A complete routing table implementation with add, delete, and LPM lookup.

    This simulates what a router or a kernel-bypass application must implement.
    Uses a simple sorted list for O(N) lookup. Production implementations use
    Patricia tries or LC-tries for better asymptotic performance.

    HFT NOTE: For small tables (<50 routes), sorted-list with linear scan
    often outperforms tree structures due to CPU cache locality. The entire
    table fits in L1/L2 cache.
    """

    def __init__(self):
        self.routes = []  # List of route entries (sorted by prefix_len descending)

    def add_route(self, network_str, prefix_len, next_hop, interface,
                  metric=0, ad=1, source="Static"):
        """Add a route to the routing table."""
        net_int = _ip_to_int(network_str)
        mask = _prefix_to_mask(prefix_len)
        # Normalize: ensure network address is properly masked
        net_int = net_int & mask

        # Check for duplicate route (same network + prefix + source)
        for i, route in enumerate(self.routes):
            if (route["network"] == net_int and
                    route["prefix_len"] == prefix_len and
                    route["source"] == source):
                # Update existing route
                self.routes[i] = {
                    "network": net_int, "prefix_len": prefix_len,
                    "mask": mask, "next_hop": next_hop,
                    "interface": interface, "metric": metric,
                    "ad": ad, "source": source,
                }
                return f"Updated: {network_str}/{prefix_len}"

        entry = {
            "network": net_int, "prefix_len": prefix_len,
            "mask": mask, "next_hop": next_hop,
            "interface": interface, "metric": metric,
            "ad": ad, "source": source,
        }
        self.routes.append(entry)
        # Sort by prefix_len descending for efficient LPM (check longest first)
        self.routes.sort(key=lambda r: r["prefix_len"], reverse=True)
        return f"Added: {network_str}/{prefix_len} via {next_hop}"

    def delete_route(self, network_str, prefix_len, source="Static"):
        """Delete a route from the routing table."""
        net_int = _ip_to_int(network_str)
        mask = _prefix_to_mask(prefix_len)
        net_int = net_int & mask

        for i, route in enumerate(self.routes):
            if (route["network"] == net_int and
                    route["prefix_len"] == prefix_len and
                    route["source"] == source):
                self.routes.pop(i)
                return f"Deleted: {network_str}/{prefix_len} ({source})"
        return f"Not found: {network_str}/{prefix_len} ({source})"

    def lookup(self, dst_ip_str):
        """Perform LPM lookup. Returns best matching route or None.

        Since routes are sorted by prefix_len descending, the first match
        is the longest prefix match.
        """
        dst_int = _ip_to_int(dst_ip_str)

        # Collect all matches, then pick by prefix_len -> AD -> metric
        matches = []
        for route in self.routes:
            if (dst_int & route["mask"]) == route["network"]:
                matches.append(route)

        if not matches:
            return None

        # Best match: longest prefix, then lowest AD, then lowest metric
        best = max(matches, key=lambda r: (r["prefix_len"], -r["ad"], -r["metric"]))
        # For ECMP: find all routes with same prefix_len, AD, and metric
        ecmp_routes = [
            r for r in matches
            if (r["prefix_len"] == best["prefix_len"] and
                r["ad"] == best["ad"] and
                r["metric"] == best["metric"])
        ]

        return ecmp_routes  # Returns list (ECMP if > 1)

    def display(self):
        """Display the routing table in standard format."""
        print(f"  {'Destination':<18} {'Next Hop':<16} {'Iface':<7} "
              f"{'[AD/Metric]':<14} {'Source'}")
        print("  " + "-" * 65)
        for r in self.routes:
            net_str = f"{_int_to_ip(r['network'])}/{r['prefix_len']}"
            ad_metric = f"[{r['ad']}/{r['metric']}]"
            print(f"  {net_str:<18} {r['next_hop']:<16} {r['interface']:<7} "
                  f"{ad_metric:<14} {r['source']}")


def demo_full_routing_table():
    """Demonstrate a complete routing table with add, delete, and lookup operations."""
    print("=" * 70)
    print("DEMO 5: Full Routing Table -- Add / Delete / Lookup Operations")
    print("=" * 70)

    rt = RoutingTable()

    # --- Build the table ---
    print(f"\n  --- Building Routing Table ---")
    operations = [
        ("add", "192.168.1.0", 24, "Direct",       "eth0", 0,  0,   "Connected"),
        ("add", "192.168.2.0", 24, "Direct",       "eth1", 0,  0,   "Connected"),
        ("add", "10.0.0.0",     8, "192.168.1.1",  "eth0", 3,  120, "RIP"),
        ("add", "10.0.0.0",     8, "192.168.1.1",  "eth0", 20, 110, "OSPF"),
        ("add", "10.1.0.0",    16, "192.168.1.2",  "eth0", 10, 110, "OSPF"),
        ("add", "10.1.2.0",    24, "192.168.1.3",  "eth1", 5,  110, "OSPF"),
        ("add", "10.1.2.0",    24, "192.168.1.4",  "eth2", 5,  110, "OSPF-2"),  # ECMP
        ("add", "0.0.0.0",      0, "192.168.1.1",  "eth0", 1,  1,   "Static"),
    ]

    for op in operations:
        result = rt.add_route(op[1], op[2], op[3], op[4], op[5], op[6], op[7])
        print(f"  {result}")

    print(f"\n  --- Current Routing Table ---")
    rt.display()

    # --- Lookup demonstrations ---
    print(f"\n  --- Lookup Operations ---")
    test_cases = [
        ("10.1.2.100",   "Should match 10.1.2.0/24 (ECMP -- two equal routes)"),
        ("10.1.5.1",     "Should match 10.1.0.0/16"),
        ("10.5.0.1",     "Should match 10.0.0.0/8 (OSPF wins over RIP: AD 110 < 120)"),
        ("192.168.1.50", "Should match 192.168.1.0/24 (directly connected)"),
        ("8.8.8.8",      "Should match 0.0.0.0/0 (default route)"),
    ]

    for dst_ip, description in test_cases:
        result = rt.lookup(dst_ip)
        print(f"\n  Lookup: {dst_ip}")
        print(f"  Expect: {description}")
        if result:
            if len(result) > 1:
                print(f"  Result: ECMP across {len(result)} paths:")
                for r in result:
                    net_str = f"{_int_to_ip(r['network'])}/{r['prefix_len']}"
                    print(f"    -> {net_str} via {r['next_hop']} [{r['ad']}/{r['metric']}] "
                          f"({r['source']})")
            else:
                r = result[0]
                net_str = f"{_int_to_ip(r['network'])}/{r['prefix_len']}"
                print(f"  Result: {net_str} via {r['next_hop']} "
                      f"[{r['ad']}/{r['metric']}] ({r['source']})")
        else:
            print(f"  Result: NO MATCH -> packet dropped")

    # --- Delete a route and show the effect ---
    print(f"\n  --- Delete Operation ---")
    result = rt.delete_route("10.1.2.0", 24, "OSPF")
    print(f"  {result}")

    print(f"\n  Lookup 10.1.2.100 AFTER deleting one /24 OSPF route:")
    result = rt.lookup("10.1.2.100")
    if result:
        r = result[0]
        net_str = f"{_int_to_ip(r['network'])}/{r['prefix_len']}"
        print(f"  Result: {net_str} via {r['next_hop']} [{r['ad']}/{r['metric']}] "
              f"({r['source']})")
        print(f"  ECMP gone -- only one /24 route remains.")

    # Delete the remaining /24 route too
    result = rt.delete_route("10.1.2.0", 24, "OSPF-2")
    print(f"\n  {result}")
    print(f"  Lookup 10.1.2.100 AFTER deleting ALL /24 routes:")
    result = rt.lookup("10.1.2.100")
    if result:
        r = result[0]
        net_str = f"{_int_to_ip(r['network'])}/{r['prefix_len']}"
        print(f"  Result: {net_str} via {r['next_hop']} [{r['ad']}/{r['metric']}] "
              f"({r['source']})")
        print(f"  Falls back to the /16 route now that the /24 is gone.")

    # --- Struct usage: pack a routing table entry into binary ---
    print(f"\n  --- Binary Route Entry (struct.pack) ---")
    # Pack a single route as a compact binary record:
    # network (4 bytes) + mask (1 byte prefix) + next_hop (4 bytes) + metric (2 bytes) + ad (1 byte)
    sample_route = rt.routes[0]
    packed_route = struct.pack("!IB4sHB",
                               sample_route["network"],
                               sample_route["prefix_len"],
                               socket.inet_aton(sample_route["next_hop"])
                               if sample_route["next_hop"] != "Direct"
                               else socket.inet_aton("0.0.0.0"),
                               sample_route["metric"],
                               sample_route["ad"])
    print(f"  Route: {_int_to_ip(sample_route['network'])}/{sample_route['prefix_len']} "
          f"via {sample_route['next_hop']}")
    print(f"  Packed ({len(packed_route)} bytes): "
          f"{' '.join(f'0x{b:02x}' for b in packed_route)}")

    # Unpack it back
    net_u, prefix_u, nh_bytes, metric_u, ad_u = struct.unpack("!IB4sHB", packed_route)
    print(f"  Unpacked: network={_int_to_ip(net_u)}/{prefix_u} "
          f"next_hop={socket.inet_ntoa(nh_bytes)} "
          f"metric={metric_u} AD={ad_u}")
    print(f"\n  A compact binary format like this is used in kernel FIB entries")
    print(f"  and in kernel-bypass routing table implementations for cache efficiency.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 20: ROUTING FUNDAMENTALS")
    print("=" * 70 + "\n")

    demo_routing_table_lpm()
    demo_prefix_match_comparison()
    demo_ecmp_simulation()
    demo_routing_metrics()
    demo_full_routing_table()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. The routing table maps destination networks to next-hop addresses.
       Every packet triggers a lookup. Entries contain: destination network,
       netmask, next hop, interface, metric, and administrative distance.

    2. Longest Prefix Match (LPM) selects the most specific route. A /24
       always beats a /16 which always beats a /8, regardless of metrics.
       In hardware, TCAM performs this in O(1). In software, Patricia tries
       give O(W) where W=32 for IPv4.

    3. The default route (0.0.0.0/0) is the catch-all with prefix length 0.
       It matches everything but always loses to any more specific route.
       Trading servers use it for general internet traffic while static
       routes handle exchange-specific subnets.

    4. Administrative Distance selects between routing SOURCES (protocols).
       Connected=0 > Static=1 > OSPF=110 > RIP=120. Metrics select between
       routes within the SAME source.

    5. ECMP distributes traffic across equal-cost paths using per-flow
       hashing (5-tuple). This prevents packet reordering while balancing
       load. In HFT, ECMP adds latency variance -- some firms disable it
       on trading paths for deterministic latency.

    6. Routing metrics matter: RIP's hop count ignores link speed (bad for
       HFT), OSPF's bandwidth-based cost is better, but manual cost tuning
       or static routes give the most control over latency-sensitive paths.

    7. For kernel-bypass (DPDK/ef_vi), the application implements its own
       routing table. Understanding these fundamentals is essential for
       building custom network stacks in ultra-low-latency systems.
    """)


# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1812 — Requirements for IP Version 4 Routers — the canonical spec
#   for the forwarding table, longest-prefix match, and route selection —
#   https://www.rfc-editor.org/rfc/rfc1812
# - RFC 2992 — Analysis of an Equal-Cost Multi-Path Algorithm — how ECMP
#   hashes the 5-tuple to spread flows without reordering packets —
#   https://www.rfc-editor.org/rfc/rfc2992
# =============================================================================
