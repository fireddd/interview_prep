"""
Day 18: ICMP — Internet Control Message Protocol
==================================================

Topics Covered:
    1. ICMP's role in the IP ecosystem
    2. ICMP header format and message types
    3. Ping (Echo Request / Echo Reply)
    4. Traceroute (TTL expiry and Time Exceeded)
    5. Path MTU Discovery (PMTUD)

=============================================================================
SECTION 1: ICMP's ROLE
=============================================================================

ICMP is the error-reporting and diagnostic protocol for IP (Layer 3).
When a router cannot forward a packet, or a host is unreachable, or a
packet's TTL expires, the reporting mechanism is ICMP. It does NOT carry
application data — it exists solely to communicate control information
about the network layer back to the sender.

Key facts:
    - ICMP is encapsulated directly inside IP datagrams (IP protocol = 1).
    - ICMP is NOT a transport protocol; it lives at Layer 3 alongside IP.
    - Every IP implementation MUST support ICMP (RFC 792).
    - ICMP messages often include the IP header + first 8 bytes of the
      original datagram that triggered the error, so the sender can
      identify which flow caused the problem.

    +---------------------------+
    | Ethernet Header (14B)     |
    +---------------------------+
    | IP Header (20B min)       |  <-- Protocol field = 1 (ICMP)
    +---------------------------+
    | ICMP Header (8B min)      |
    +---------------------------+
    | ICMP Payload (variable)   |
    +---------------------------+
    | Ethernet FCS (4B)         |
    +---------------------------+


=============================================================================
SECTION 2: ICMP HEADER FORMAT
=============================================================================

All ICMP messages share a common 8-byte header:

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |     Type      |     Code      |          Checksum             |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                  Rest of Header (varies)                      |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Type (1 byte)     — Identifies the ICMP message type.
    Code (1 byte)     — Sub-type, provides further detail.
    Checksum (2 bytes) — One's complement checksum over the entire
                         ICMP message (header + data).
    Rest of Header (4 bytes) — Meaning depends on Type/Code.

For Echo Request/Reply the "Rest of Header" is split into:
    Identifier (2 bytes) + Sequence Number (2 bytes)

    struct format:  "!BBHHH"
        B = Type, B = Code, H = Checksum, H = Identifier, H = Sequence

For Destination Unreachable (Type 3) the "Rest of Header" is:
    Unused (2 bytes) + Next-Hop MTU (2 bytes)  [Code 4 only; else all zero]

    struct format:  "!BBHHH"
        B = Type, B = Code, H = Checksum, H = Unused, H = Next-Hop MTU

    Followed by: Original IP Header + first 8 bytes of original datagram.


=============================================================================
SECTION 3: KEY ICMP MESSAGE TYPES
=============================================================================

    +------+------+--------------------------------------------------+
    | Type | Code | Description                                      |
    +------+------+--------------------------------------------------+
    |  0   |  0   | Echo Reply (response to ping)                    |
    |  3   |  0   | Destination Unreachable — Network Unreachable    |
    |  3   |  1   | Destination Unreachable — Host Unreachable       |
    |  3   |  3   | Destination Unreachable — Port Unreachable       |
    |  3   |  4   | Fragmentation Needed & DF Set (PMTUD!)           |
    |  5   |  0   | Redirect — Network                               |
    |  5   |  1   | Redirect — Host                                   |
    |  8   |  0   | Echo Request (ping)                              |
    | 11   |  0   | Time Exceeded — TTL expired in transit           |
    | 11   |  1   | Time Exceeded — Fragment reassembly time exceeded|
    +------+------+--------------------------------------------------+


=============================================================================
SECTION 4: PING — Echo Request / Echo Reply
=============================================================================

Ping measures round-trip time (RTT) between two hosts:

    1. Sender constructs ICMP Echo Request (Type 8, Code 0) with an
       identifier (usually PID) and a sequence number.
    2. Sender records the timestamp and sends the packet.
    3. Destination receives the request, swaps Type to 0 (Echo Reply),
       copies identifier and sequence number, recalculates checksum,
       and sends it back.
    4. Sender receives the reply, checks identifier/sequence to match
       the original request, and calculates RTT = t_recv - t_send.

    Sender                          Destination
      |                                  |
      |--- Echo Request (Type 8) ------->|
      |     id=0x1234, seq=1             |
      |                                  |
      |<-- Echo Reply (Type 0) ----------|
      |     id=0x1234, seq=1             |
      |                                  |
      RTT = t_reply_recv - t_request_send

    HFT relevance: ping to an exchange measures base RTT. Sub-millisecond
    pings indicate proximity. HFT firms track ping times continuously to
    detect network degradation before it affects trading.


=============================================================================
SECTION 5: TRACEROUTE
=============================================================================

Traceroute discovers the path (sequence of routers) between source and
destination by exploiting TTL (Time To Live):

    1. Send a packet with TTL=1. The first router decrements TTL to 0,
       drops the packet, and sends back ICMP Time Exceeded (Type 11, Code 0).
    2. Send a packet with TTL=2. The second router does the same.
    3. Continue incrementing TTL until the destination is reached.
       The destination responds with Echo Reply (Type 0) or, in UDP-based
       traceroute, with Port Unreachable (Type 3, Code 3).

    TTL=1:  Sender --X--> Router1 (sends back Type 11)
    TTL=2:  Sender -----> Router1 --X--> Router2 (sends back Type 11)
    TTL=3:  Sender -----> Router1 -----> Router2 --X--> Router3 (Type 11)
    TTL=4:  Sender -----> Router1 -----> Router2 -----> Destination (Type 0)

    Standard output format (3 probes per hop):
        1  router1.isp.net (10.0.0.1)  0.452 ms  0.389 ms  0.401 ms
        2  router2.isp.net (10.0.1.1)  1.023 ms  0.998 ms  1.012 ms
        3  exchange-gw.cme.com (192.168.1.1)  0.112 ms  0.108 ms  0.115 ms

    HFT relevance: traceroute reveals every hop between the trading server
    and the exchange. Each hop adds latency. Firms use this to verify they
    are on the shortest path and to detect routing changes that add hops.


=============================================================================
SECTION 6: PATH MTU DISCOVERY (PMTUD)
=============================================================================

PMTUD finds the largest packet size that can traverse the entire path
without fragmentation:

    1. Sender sends packets with the DF (Don't Fragment) bit set in the
       IP header.
    2. If a router along the path has a link with MTU smaller than the
       packet, it CANNOT fragment (because DF is set). Instead it drops
       the packet and sends back ICMP Destination Unreachable with
       Type 3, Code 4 ("Fragmentation Needed and DF Set").
    3. The ICMP message includes the Next-Hop MTU — the MTU of the
       link that could not forward the packet.
    4. The sender reduces its packet size to that MTU and retries.
    5. Repeat until the packet reaches the destination.

    Sender              Router A            Router B          Dest
    (MTU=1500)          (MTU=1500)          (MTU=1280)
      |                    |                    |               |
      |-- 1500B, DF=1 ---->|                    |               |
      |                    |-- 1500B, DF=1 ---->|               |
      |                    |                    X (too big!)    |
      |<--- Type 3 Code 4, Next-Hop MTU=1280 --|               |
      |                    |                    |               |
      |-- 1280B, DF=1 ---->|                    |               |
      |                    |-- 1280B, DF=1 ---->|               |
      |                    |                    |-- 1280B ----->|
      |<-------------- Echo Reply / ACK ----------------------|

    HFT relevance: Fragmentation is a latency killer. If a market data
    packet is fragmented, the receiver must wait for ALL fragments before
    processing. PMTUD ensures packets are sized correctly to avoid this.
    Some HFT networks use jumbo frames (MTU=9000) on internal links but
    must negotiate MTU at exchange boundaries. Blocking ICMP Type 3 Code 4
    breaks PMTUD and can cause mysterious "black hole" connections where
    large packets silently disappear.


=============================================================================
SECTION 7: HFT RELEVANCE SUMMARY
=============================================================================

    - Traceroute: map hop-by-hop latency to the exchange, verify shortest
      path, detect routing changes that add microseconds of latency.
    - PMTUD: avoid fragmentation on market data feeds. Fragmented packets
      add reassembly latency and increase jitter.
    - ICMP Unreachable: debug connectivity issues to exchange gateways.
      A burst of "Host Unreachable" or "Port Unreachable" can indicate
      a gateway failover or a firewall change.
    - Security tradeoff: some firms disable ICMP responses to reduce their
      attack surface, but must ensure Type 3 Code 4 is still permitted
      for PMTUD to function. Blocking it causes PMTUD black holes.
    - Monitoring: continuous ping to the exchange feed handler detects
      latency spikes. Any increase in RTT above baseline triggers alerts.


=============================================================================
INTERVIEW QUESTIONS
=============================================================================

Q1: How does traceroute work using ICMP?
A1: Traceroute sends packets with incrementing TTL values starting at 1.
    Each router along the path decrements the TTL. When it reaches 0, the
    router drops the packet and sends back an ICMP Time Exceeded message
    (Type 11, Code 0) to the sender. The sender records the source IP of
    each Time Exceeded message — this is the router at that hop. When the
    TTL is high enough to reach the destination, the destination responds
    with an Echo Reply (ICMP traceroute) or Port Unreachable (UDP traceroute).
    By sending 3 probes per hop, traceroute also measures per-hop latency.

Q2: What is Path MTU Discovery and why is it critical for HFT?
A2: PMTUD discovers the maximum packet size that can traverse a path without
    fragmentation. It works by sending packets with the Don't Fragment (DF)
    bit set. If a router encounters a link with a smaller MTU, it sends back
    ICMP Type 3 Code 4 (Fragmentation Needed) with the next-hop MTU. The
    sender reduces its packet size accordingly. In HFT, fragmentation adds
    reassembly latency and jitter — PMTUD ensures market data packets are
    sized to avoid fragmentation entirely. Breaking PMTUD (by blocking ICMP)
    can cause large packets to silently disappear ("black hole" connections).

Q3: What happens if you block all ICMP — what breaks?
A3: Blocking all ICMP breaks multiple critical functions:
    (1) PMTUD fails — large packets are silently dropped, creating black holes.
    (2) Ping stops working — no way to check basic host reachability.
    (3) Traceroute stops working — cannot map network paths.
    (4) Hosts cannot receive Destination Unreachable messages, so applications
        may hang waiting for responses that will never come.
    (5) Redirect messages are blocked, potentially causing suboptimal routing.
    Best practice: block ICMP selectively. Always allow Type 3 (especially
    Code 4 for PMTUD) and Type 11 (for traceroute/debugging).

Q4: Why is ICMP Type 3 Code 4 important?
A4: Type 3 Code 4 is "Fragmentation Needed and Don't Fragment was Set."
    It is the foundation of Path MTU Discovery. When a router cannot forward
    a packet because the outgoing link MTU is smaller than the packet and
    the DF bit prevents fragmentation, it sends this message including the
    next-hop MTU. Without this message, the sender has no way to learn the
    path MTU, and large packets are silently dropped. This is especially
    critical in networks mixing standard (1500B) and jumbo (9000B) MTU links.

Q5: How does ping calculate round-trip time?
A5: The sender records a high-resolution timestamp just before sending the
    ICMP Echo Request (Type 8). When the matching Echo Reply (Type 0) is
    received (matched by identifier and sequence number), the sender records
    another timestamp. RTT = t_reply_received - t_request_sent. Modern
    implementations often embed the send timestamp in the Echo Request payload,
    so the receiver echoes it back and the sender can extract it directly.
    After all pings complete, statistics are computed: min, avg, max, and
    standard deviation (mdev) of all RTT values.

Q6: What is the difference between ICMP Type 11 Code 0 and Code 1?
A6: Type 11 Code 0 is "TTL expired in transit" — a router decremented the
    TTL to 0 and dropped the packet. This is the mechanism traceroute uses.
    Type 11 Code 1 is "Fragment reassembly time exceeded" — a host received
    some (but not all) fragments of a datagram and the reassembly timer
    expired before the remaining fragments arrived. Code 0 is by far more
    common and is the one relevant to traceroute. Code 1 indicates packet
    loss on the network, since some fragments were lost.
"""

import struct
import random
import time
import math


# =============================================================================
# HELPER: ICMP CHECKSUM
# =============================================================================

def icmp_checksum(data: bytes) -> int:
    """
    Compute the ICMP checksum using the one's complement algorithm.

    This is the same algorithm used for IP header checksums (RFC 1071):
        1. Treat the data as a sequence of 16-bit words.
        2. Sum all words using one's complement addition.
        3. Take the one's complement of the result.

    The checksum field itself must be zeroed before computation.

    HFT note: NIC hardware offloads checksum computation in production,
    but understanding the algorithm matters for packet inspection and
    debugging with raw sockets.
    """
    if len(data) % 2 == 1:
        data += b'\x00'  # Pad to even length

    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        total += word

    # Fold 32-bit sum into 16 bits (add carry bits back)
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)

    return ~total & 0xFFFF


# =============================================================================
# ICMP TYPE/CODE LOOKUP TABLE
# =============================================================================

ICMP_TYPE_CODE_TABLE = {
    (0, 0): "Echo Reply",
    (3, 0): "Destination Unreachable — Network Unreachable",
    (3, 1): "Destination Unreachable — Host Unreachable",
    (3, 2): "Destination Unreachable — Protocol Unreachable",
    (3, 3): "Destination Unreachable — Port Unreachable",
    (3, 4): "Destination Unreachable — Fragmentation Needed & DF Set",
    (3, 5): "Destination Unreachable — Source Route Failed",
    (3, 6): "Destination Unreachable — Destination Network Unknown",
    (3, 7): "Destination Unreachable — Destination Host Unknown",
    (3, 13): "Destination Unreachable — Communication Administratively Prohibited",
    (5, 0): "Redirect — Redirect for Network",
    (5, 1): "Redirect — Redirect for Host",
    (5, 2): "Redirect — Redirect for ToS and Network",
    (5, 3): "Redirect — Redirect for ToS and Host",
    (8, 0): "Echo Request",
    (11, 0): "Time Exceeded — TTL Expired in Transit",
    (11, 1): "Time Exceeded — Fragment Reassembly Time Exceeded",
}


def lookup_icmp_type_code(icmp_type: int, code: int) -> str:
    """Return human-readable meaning for an ICMP type/code pair."""
    return ICMP_TYPE_CODE_TABLE.get((icmp_type, code), f"Unknown (Type={icmp_type}, Code={code})")


# =============================================================================
# DEMO 1: BUILD AND PARSE ICMP PACKETS
# =============================================================================

def demo_build_parse_icmp():
    """
    Construct ICMP Echo Request and Echo Reply packets using struct.pack,
    compute checksums, and parse them back.

    Echo format: "!BBHHH"
        Type (1B) | Code (1B) | Checksum (2B) | Identifier (2B) | Sequence (2B)
    Total header: 8 bytes, plus optional payload.

    HFT relevance: understanding raw packet construction is essential for
    kernel-bypass networking (DPDK, Solarflare OpenOnload) where the
    application builds packets directly in userspace.
    """
    print("=" * 70)
    print("DEMO 1: Build and Parse ICMP Echo Request / Reply")
    print("=" * 70)

    identifier = 0x1A2B  # Simulated PID
    sequence = 1
    payload = b"HFT_PING_DATA_12345678"  # 22 bytes of payload

    # --- Build Echo Request (Type 8, Code 0) ---
    # Step 1: pack with checksum = 0
    echo_req_no_cksum = struct.pack("!BBHHH", 8, 0, 0, identifier, sequence) + payload
    # Step 2: compute checksum
    cksum = icmp_checksum(echo_req_no_cksum)
    # Step 3: re-pack with correct checksum
    echo_request = struct.pack("!BBHHH", 8, 0, cksum, identifier, sequence) + payload

    print(f"\n--- ICMP Echo Request (Type 8) ---")
    print(f"  Raw bytes ({len(echo_request)}B): {echo_request.hex()}")
    print(f"  Type:       8 (Echo Request)")
    print(f"  Code:       0")
    print(f"  Checksum:   0x{cksum:04x}")
    print(f"  Identifier: 0x{identifier:04x}")
    print(f"  Sequence:   {sequence}")
    print(f"  Payload:    {payload.decode()} ({len(payload)} bytes)")

    # Verify checksum: checksum of entire message (including checksum field) should be 0
    verify = icmp_checksum(echo_request)
    print(f"  Checksum verification: 0x{verify:04x} ({'PASS' if verify == 0 else 'FAIL'})")

    # --- Build Echo Reply (Type 0, Code 0) — what the destination sends back ---
    echo_rep_no_cksum = struct.pack("!BBHHH", 0, 0, 0, identifier, sequence) + payload
    cksum_reply = icmp_checksum(echo_rep_no_cksum)
    echo_reply = struct.pack("!BBHHH", 0, 0, cksum_reply, identifier, sequence) + payload

    print(f"\n--- ICMP Echo Reply (Type 0) ---")
    print(f"  Raw bytes ({len(echo_reply)}B): {echo_reply.hex()}")
    print(f"  Type:       0 (Echo Reply)")
    print(f"  Code:       0")
    print(f"  Checksum:   0x{cksum_reply:04x}")
    print(f"  Identifier: 0x{identifier:04x}")
    print(f"  Sequence:   {sequence}")

    # --- Parse a raw ICMP packet back ---
    print(f"\n--- Parsing raw Echo Request bytes ---")
    parsed_type, parsed_code, parsed_cksum, parsed_id, parsed_seq = struct.unpack(
        "!BBHHH", echo_request[:8]
    )
    parsed_payload = echo_request[8:]
    print(f"  Type:       {parsed_type} ({lookup_icmp_type_code(parsed_type, parsed_code)})")
    print(f"  Code:       {parsed_code}")
    print(f"  Checksum:   0x{parsed_cksum:04x}")
    print(f"  Identifier: 0x{parsed_id:04x}")
    print(f"  Sequence:   {parsed_seq}")
    print(f"  Payload:    {parsed_payload.decode()}")

    # --- Build a Destination Unreachable (Type 3, Code 4) with Next-Hop MTU ---
    # Format: "!BBHHH" -> Type, Code, Checksum, Unused(0), Next-Hop MTU
    # Followed by original IP header (simulated 20B) + first 8B of original datagram
    next_hop_mtu = 1280
    fake_original_ip_header = b'\x45' + b'\x00' * 19  # Simulated 20-byte IP header
    fake_original_payload = b'\xDE\xAD\xBE\xEF' * 2   # First 8 bytes of original

    unreachable_no_cksum = struct.pack("!BBHHH", 3, 4, 0, 0, next_hop_mtu)
    unreachable_no_cksum += fake_original_ip_header + fake_original_payload
    cksum_unreach = icmp_checksum(unreachable_no_cksum)
    unreachable = struct.pack("!BBHHH", 3, 4, cksum_unreach, 0, next_hop_mtu)
    unreachable += fake_original_ip_header + fake_original_payload

    print(f"\n--- ICMP Destination Unreachable (Type 3, Code 4) ---")
    print(f"  Raw bytes ({len(unreachable)}B): {unreachable.hex()}")
    print(f"  Type:         3 (Destination Unreachable)")
    print(f"  Code:         4 (Fragmentation Needed & DF Set)")
    print(f"  Checksum:     0x{cksum_unreach:04x}")
    print(f"  Next-Hop MTU: {next_hop_mtu}")
    print(f"  Original IP header + 8B included: {len(fake_original_ip_header) + len(fake_original_payload)} bytes")
    print()


# =============================================================================
# DEMO 2: PING SIMULATOR
# =============================================================================

def demo_ping_simulator():
    """
    Simulate a ping session: construct echo requests with incrementing
    sequence numbers, simulate replies with random RTT values appropriate
    for HFT (0.1 - 2.0 ms), display output in real ping format, and
    compute min/avg/max/stddev statistics.

    HFT relevance: HFT firms continuously ping exchange gateways and
    feed handlers. RTT baseline for co-located servers is typically
    0.05-0.5 ms. Any spike above baseline triggers investigation.
    A 1 ms increase can mean a routing change or switch issue.
    """
    print("=" * 70)
    print("DEMO 2: Ping Simulator (HFT Latency Context)")
    print("=" * 70)

    target_ip = "10.128.0.1"  # Simulated exchange gateway
    identifier = 0x3E7F
    num_pings = 8
    payload_size = 56  # Standard ping payload

    print(f"\nPING {target_ip} ({target_ip}): {payload_size} data bytes")

    rtt_values = []
    random.seed(42)  # Reproducible results

    for seq in range(1, num_pings + 1):
        # Build Echo Request
        payload = struct.pack("!d", time.time()) + b'\x00' * (payload_size - 8)
        echo_req = struct.pack("!BBHHH", 8, 0, 0, identifier, seq) + payload
        cksum = icmp_checksum(echo_req)
        echo_req = struct.pack("!BBHHH", 8, 0, cksum, identifier, seq) + payload

        # Simulate RTT: HFT-grade latency (0.08 - 1.5 ms)
        # Mostly clustered around 0.1-0.4 ms with occasional spikes
        if random.random() < 0.85:
            rtt = random.uniform(0.08, 0.40)  # Normal: co-located latency
        else:
            rtt = random.uniform(0.80, 1.50)  # Spike: would trigger HFT alert

        rtt_values.append(rtt)

        # Build Echo Reply (what the destination would send back)
        echo_rep = struct.pack("!BBHHH", 0, 0, 0, identifier, seq) + payload
        cksum_rep = icmp_checksum(echo_rep)
        # (In real life, we'd receive this from the network)

        total_size = len(echo_req) + 20  # ICMP + IP header
        ttl = 64  # Common Linux default TTL

        # HFT alert flag for high latency
        alert = " *** HFT ALERT: latency spike!" if rtt > 0.5 else ""
        print(f"  {total_size} bytes from {target_ip}: icmp_seq={seq} ttl={ttl} "
              f"time={rtt:.3f} ms{alert}")

    # Compute statistics
    rtt_min = min(rtt_values)
    rtt_max = max(rtt_values)
    rtt_avg = sum(rtt_values) / len(rtt_values)
    rtt_stddev = math.sqrt(sum((r - rtt_avg) ** 2 for r in rtt_values) / len(rtt_values))

    print(f"\n--- {target_ip} ping statistics ---")
    print(f"  {num_pings} packets transmitted, {num_pings} received, 0% packet loss")
    print(f"  rtt min/avg/max/mdev = {rtt_min:.3f}/{rtt_avg:.3f}/{rtt_max:.3f}/{rtt_stddev:.3f} ms")

    # HFT-specific analysis
    print(f"\n  [HFT Analysis]")
    print(f"  Baseline RTT (p50):   {sorted(rtt_values)[len(rtt_values)//2]:.3f} ms")
    print(f"  Tail latency (p99):   {sorted(rtt_values)[int(len(rtt_values)*0.99)]:.3f} ms")
    spikes = sum(1 for r in rtt_values if r > 0.5)
    print(f"  Latency spikes (>0.5ms): {spikes}/{num_pings}")
    if spikes > 0:
        print(f"  WARNING: {spikes} spike(s) detected. Investigate routing/switch.")
    print()


# =============================================================================
# DEMO 3: TRACEROUTE SIMULATOR
# =============================================================================

def demo_traceroute_simulator():
    """
    Simulate traceroute: for each TTL (1 to N), show the router that
    responds with Time Exceeded (Type 11, Code 0), with simulated
    latency. Final destination responds with Echo Reply (Type 0).
    Display in standard traceroute format with 3 probes per hop.

    HFT relevance: every hop adds latency. HFT firms use traceroute to
    verify they are on the optimal path to the exchange. A new hop
    appearing can indicate a routing change that adds microseconds.
    """
    print("=" * 70)
    print("DEMO 3: Traceroute Simulator (Path to Exchange)")
    print("=" * 70)

    destination = "198.51.100.10"
    destination_name = "matching-engine.exchange.com"

    # Simulated network path with hop names, IPs, and base latency (ms)
    hops = [
        ("trading-server-gw.local",     "10.0.0.1",      0.02),   # Local gateway
        ("core-switch-1.datacenter",    "10.1.0.1",      0.05),   # DC core switch
        ("xconn-peer.datacenter",       "10.2.0.1",      0.08),   # Cross-connect
        ("exchange-edge-router.cme",    "198.51.100.1",   0.11),   # Exchange edge
        (destination_name,               destination,      0.13),   # Matching engine
    ]

    print(f"\ntraceroute to {destination_name} ({destination}), 30 hops max, 60 byte packets")

    random.seed(7)  # Reproducible

    for ttl, (hostname, ip, base_latency) in enumerate(hops, start=1):
        # 3 probes per hop (standard traceroute behavior)
        probe_times = []
        for _ in range(3):
            jitter = random.uniform(-0.005, 0.015)
            rtt = base_latency + jitter
            if rtt < 0.005:
                rtt = 0.005
            probe_times.append(rtt)

        # Build the ICMP Time Exceeded message that the router would send
        if ttl < len(hops):
            # Intermediate router: Type 11, Code 0 (TTL expired)
            icmp_type, icmp_code = 11, 0
        else:
            # Final destination: Type 0, Code 0 (Echo Reply)
            icmp_type, icmp_code = 0, 0

        time_exceeded = struct.pack("!BBHHH", icmp_type, icmp_code, 0, 0, 0)
        cksum = icmp_checksum(time_exceeded)
        time_exceeded = struct.pack("!BBHHH", icmp_type, icmp_code, cksum, 0, 0)

        # Format output in standard traceroute style
        times_str = "  ".join(f"{t:.3f} ms" for t in probe_times)
        icmp_desc = "TTL expired" if icmp_type == 11 else "Echo Reply (destination reached)"
        print(f"  {ttl:2d}  {hostname} ({ip})  {times_str}  [{icmp_desc}]")

    # HFT analysis
    total_latency = sum(h[2] for h in hops)
    print(f"\n  [HFT Path Analysis]")
    print(f"  Total hops:            {len(hops)}")
    print(f"  Estimated one-way:     {total_latency:.3f} ms")
    print(f"  Estimated RTT:         {total_latency * 2:.3f} ms")
    print(f"  Biggest single hop:    hop {max(range(len(hops)), key=lambda i: hops[i][2]) + 1} "
          f"({hops[max(range(len(hops)), key=lambda i: hops[i][2])][0]})")

    # Show incremental latency per hop
    print(f"\n  Per-hop incremental latency:")
    prev = 0.0
    for i, (name, ip, lat) in enumerate(hops, 1):
        delta = lat - prev
        bar = "#" * int(delta * 1000)  # 1 char per microsecond
        print(f"    Hop {i}: +{delta * 1000:6.1f} us  {bar}  {name}")
        prev = lat
    print()


# =============================================================================
# DEMO 4: PATH MTU DISCOVERY SIMULATOR
# =============================================================================

def demo_pmtud_simulator():
    """
    Simulate Path MTU Discovery: start with 1500-byte packet, encounter
    "Fragmentation Needed" (Type 3, Code 4) with next-hop MTU, reduce
    size, and retry until the path MTU is found.

    HFT relevance: fragmentation adds reassembly latency and jitter.
    Market data feeds using UDP multicast can hit MTU mismatches at
    exchange boundaries. PMTUD ensures packets fit without fragmentation.
    Blocking ICMP Type 3 Code 4 causes PMTUD black holes — large packets
    silently disappear, and TCP connections stall.
    """
    print("=" * 70)
    print("DEMO 4: Path MTU Discovery Simulator")
    print("=" * 70)

    # Simulated path with decreasing MTU values at certain links
    # Format: (router_name, ip, link_mtu)
    path_links = [
        ("local-switch",        "10.0.0.1",      9000),   # Jumbo frames in DC
        ("dc-core-router",      "10.1.0.1",      9000),   # Still jumbo
        ("isp-edge-router",     "172.16.0.1",     1500),   # ISP standard MTU
        ("exchange-border",     "198.51.100.1",   1400),   # Exchange uses smaller MTU
        ("matching-engine",     "198.51.100.10",  1400),   # Destination
    ]

    source_mtu = 9000  # Starting MTU (jumbo frames on local network)
    current_packet_size = source_mtu

    print(f"\n  Source MTU: {source_mtu} bytes (jumbo frames)")
    print(f"  Destination: {path_links[-1][1]} ({path_links[-1][0]})")
    print(f"  Initial packet size: {current_packet_size} bytes, DF=1")
    print()

    attempt = 0
    discovered_mtu = source_mtu

    while True:
        attempt += 1
        print(f"  --- Attempt {attempt}: sending {current_packet_size}B packet with DF=1 ---")

        # Check each link along the path
        blocked = False
        for router_name, router_ip, link_mtu in path_links:
            if current_packet_size > link_mtu:
                # This link can't forward the packet — send Type 3, Code 4
                # Build the ICMP message
                # "!BBHHH" -> Type=3, Code=4, Checksum=0, Unused=0, Next-Hop MTU
                icmp_no_cksum = struct.pack("!BBHHH", 3, 4, 0, 0, link_mtu)
                # Add original IP header + first 8 bytes (simulated)
                orig_ip = struct.pack("!BBHHHBBH4s4s",
                    0x45, 0, current_packet_size,  # ver/ihl, tos, total length
                    0x1234, 0x4000,                  # id, flags+offset (DF set)
                    64, 1, 0,                        # TTL, protocol(ICMP), checksum
                    b'\x0a\x00\x00\x02',             # src IP 10.0.0.2
                    b'\xc6\x33\x64\x0a')             # dst IP 198.51.100.10
                orig_8bytes = b'\x08\x00\x00\x00\x00\x01\x00\x01'  # First 8B of ICMP
                icmp_data = icmp_no_cksum + orig_ip + orig_8bytes
                cksum = icmp_checksum(icmp_data)
                icmp_msg = struct.pack("!BBHHH", 3, 4, cksum, 0, link_mtu) + orig_ip + orig_8bytes

                # Parse back to demonstrate
                p_type, p_code, p_cksum, p_unused, p_mtu = struct.unpack("!BBHHH", icmp_msg[:8])

                print(f"    BLOCKED at {router_name} ({router_ip})")
                print(f"    Received ICMP: Type={p_type} Code={p_code} "
                      f"({lookup_icmp_type_code(p_type, p_code)})")
                print(f"    Next-Hop MTU: {p_mtu} bytes")
                print(f"    ICMP message: {icmp_msg[:8].hex()} (header only)")

                current_packet_size = link_mtu
                discovered_mtu = link_mtu
                blocked = True
                break
            else:
                print(f"    OK at {router_name} ({router_ip}), link MTU={link_mtu}")

        if not blocked:
            print(f"\n  Packet reached destination successfully!")
            print(f"  Path MTU discovered: {discovered_mtu} bytes")
            break

        print()

    # Summary
    print(f"\n  [PMTUD Summary]")
    print(f"  Attempts:       {attempt}")
    print(f"  Starting MTU:   {source_mtu}")
    print(f"  Path MTU:       {discovered_mtu}")
    print(f"  Bytes saved from fragmentation per packet: "
          f"{source_mtu - discovered_mtu}")
    print(f"\n  [HFT Impact]")
    print(f"  Without PMTUD, a {source_mtu}B packet would be fragmented into "
          f"{math.ceil(source_mtu / discovered_mtu)} fragments.")
    print(f"  Fragment reassembly adds ~2-10 us of latency per packet.")
    print(f"  On a 10 Gbps market data feed with 100K packets/sec,")
    print(f"  that is 0.2 - 1.0 seconds of cumulative reassembly delay per second.")
    print()


# =============================================================================
# DEMO 5: ICMP MESSAGE DECODER
# =============================================================================

def demo_icmp_message_decoder():
    """
    Given raw bytes of various ICMP messages, decode the type, code, and
    human-readable meaning. Demonstrates parsing the common ICMP message
    types encountered in production networks.

    HFT relevance: when debugging network issues with tcpdump or packet
    captures, engineers must rapidly decode ICMP messages to identify
    whether the issue is a routing problem, MTU mismatch, or firewall block.
    """
    print("=" * 70)
    print("DEMO 5: ICMP Message Decoder")
    print("=" * 70)

    # Build a collection of ICMP messages to decode
    test_messages = []

    # 1. Echo Request (Type 8, Code 0)
    msg = struct.pack("!BBHHH", 8, 0, 0, 0xABCD, 42) + b"ping_payload"
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHHH", 8, 0, cksum, 0xABCD, 42) + b"ping_payload"
    test_messages.append(("Echo Request", msg))

    # 2. Echo Reply (Type 0, Code 0)
    msg = struct.pack("!BBHHH", 0, 0, 0, 0xABCD, 42) + b"ping_payload"
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHHH", 0, 0, cksum, 0xABCD, 42) + b"ping_payload"
    test_messages.append(("Echo Reply", msg))

    # 3. Destination Unreachable - Network (Type 3, Code 0)
    msg = struct.pack("!BBHI", 3, 0, 0, 0) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 3, 0, cksum, 0) + b'\x45' + b'\x00' * 27
    test_messages.append(("Dest Unreachable - Network", msg))

    # 4. Destination Unreachable - Host (Type 3, Code 1)
    msg = struct.pack("!BBHI", 3, 1, 0, 0) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 3, 1, cksum, 0) + b'\x45' + b'\x00' * 27
    test_messages.append(("Dest Unreachable - Host", msg))

    # 5. Destination Unreachable - Port (Type 3, Code 3)
    msg = struct.pack("!BBHI", 3, 3, 0, 0) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 3, 3, cksum, 0) + b'\x45' + b'\x00' * 27
    test_messages.append(("Dest Unreachable - Port", msg))

    # 6. Fragmentation Needed (Type 3, Code 4) with next-hop MTU = 1280
    msg = struct.pack("!BBHHH", 3, 4, 0, 0, 1280) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHHH", 3, 4, cksum, 0, 1280) + b'\x45' + b'\x00' * 27
    test_messages.append(("Fragmentation Needed (MTU=1280)", msg))

    # 7. Redirect - Host (Type 5, Code 1)
    gateway_ip = struct.unpack("!I", bytes([192, 168, 1, 254]))[0]
    msg = struct.pack("!BBHI", 5, 1, 0, gateway_ip) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 5, 1, cksum, gateway_ip) + b'\x45' + b'\x00' * 27
    test_messages.append(("Redirect - Host", msg))

    # 8. Time Exceeded - TTL expired (Type 11, Code 0)
    msg = struct.pack("!BBHI", 11, 0, 0, 0) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 11, 0, cksum, 0) + b'\x45' + b'\x00' * 27
    test_messages.append(("Time Exceeded - TTL expired", msg))

    # 9. Time Exceeded - Fragment reassembly (Type 11, Code 1)
    msg = struct.pack("!BBHI", 11, 1, 0, 0) + b'\x45' + b'\x00' * 27
    cksum = icmp_checksum(msg)
    msg = struct.pack("!BBHI", 11, 1, cksum, 0) + b'\x45' + b'\x00' * 27
    test_messages.append(("Time Exceeded - Reassembly", msg))

    # Decode each message
    print(f"\n  Decoding {len(test_messages)} ICMP messages:\n")
    print(f"  {'#':<4} {'Expected':<35} {'Type':>4} {'Code':>4}   {'Decoded Meaning'}")
    print(f"  {'-'*4} {'-'*35} {'-'*4} {'-'*4}   {'-'*50}")

    for i, (label, raw) in enumerate(test_messages, 1):
        icmp_type = raw[0]
        icmp_code = raw[1]
        parsed_cksum = struct.unpack("!H", raw[2:4])[0]
        meaning = lookup_icmp_type_code(icmp_type, icmp_code)

        # Verify checksum
        cksum_ok = icmp_checksum(raw) == 0

        print(f"  {i:<4} {label:<35} {icmp_type:>4} {icmp_code:>4}   {meaning}")

        # Extra details for specific types
        if icmp_type == 8 or icmp_type == 0:
            _, _, _, ident, seq = struct.unpack("!BBHHH", raw[:8])
            print(f"       Detail: id=0x{ident:04x} seq={seq}, "
                  f"checksum=0x{parsed_cksum:04x} ({'valid' if cksum_ok else 'INVALID'})")
        elif icmp_type == 3 and icmp_code == 4:
            _, _, _, unused, mtu = struct.unpack("!BBHHH", raw[:8])
            print(f"       Detail: next-hop MTU={mtu}, "
                  f"checksum=0x{parsed_cksum:04x} ({'valid' if cksum_ok else 'INVALID'})")
        elif icmp_type == 5:
            _, _, _, gw = struct.unpack("!BBHI", raw[:8])
            gw_bytes = struct.pack("!I", gw)
            gw_str = ".".join(str(b) for b in gw_bytes)
            print(f"       Detail: redirect to gateway {gw_str}, "
                  f"checksum=0x{parsed_cksum:04x} ({'valid' if cksum_ok else 'INVALID'})")
        else:
            print(f"       Detail: checksum=0x{parsed_cksum:04x} "
                  f"({'valid' if cksum_ok else 'INVALID'})")

    # Show raw hex of one message for learning
    print(f"\n  --- Raw hex breakdown of Echo Request ---")
    raw = test_messages[0][1]
    print(f"  Full hex: {raw.hex()}")
    print(f"  Byte-by-byte:")
    print(f"    [0]    Type:       0x{raw[0]:02x} ({raw[0]})")
    print(f"    [1]    Code:       0x{raw[1]:02x} ({raw[1]})")
    print(f"    [2:4]  Checksum:   0x{raw[2]:02x}{raw[3]:02x}")
    print(f"    [4:6]  Identifier: 0x{raw[4]:02x}{raw[5]:02x}")
    print(f"    [6:8]  Sequence:   0x{raw[6]:02x}{raw[7]:02x}")
    print(f"    [8:]   Payload:    {raw[8:].hex()} ({raw[8:].decode('ascii', errors='replace')})")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 18: ICMP — INTERNET CONTROL MESSAGE PROTOCOL")
    print("=" * 70 + "\n")

    demo_build_parse_icmp()
    demo_ping_simulator()
    demo_traceroute_simulator()
    demo_pmtud_simulator()
    demo_icmp_message_decoder()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. ICMP is IP's error-reporting protocol (protocol number 1). It does
       not carry application data — it reports problems and provides
       diagnostics (ping, traceroute, PMTUD).

    2. All ICMP messages share an 8-byte header: Type (1B), Code (1B),
       Checksum (2B), and a 4-byte type-specific field. The checksum
       uses the same one's complement algorithm as the IP header checksum.

    3. Ping uses Echo Request (Type 8) and Echo Reply (Type 0) to measure
       RTT. The identifier and sequence number match requests to replies.

    4. Traceroute exploits TTL: by sending packets with incrementing TTL
       values, each router along the path reveals itself via Time Exceeded
       (Type 11, Code 0). This maps the complete path and per-hop latency.

    5. Path MTU Discovery uses the DF bit + ICMP Type 3 Code 4 to find the
       largest packet size that avoids fragmentation. Blocking this ICMP
       type causes PMTUD black holes — one of the most common network
       misconfigurations in production.

    6. HFT applications: (a) traceroute to verify shortest path to exchange,
       (b) PMTUD to avoid fragmentation latency on market data feeds,
       (c) continuous ping to detect latency spikes, (d) ICMP unreachable
       to debug exchange gateway connectivity issues.

    7. Security vs. functionality: blocking all ICMP breaks PMTUD and
       diagnostics. Best practice is selective filtering — always allow
       Type 3 (especially Code 4) and Type 11.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 792 — Internet Control Message Protocol — Echo, Time Exceeded,
#   and Destination Unreachable message formats behind ping/traceroute —
#   https://www.rfc-editor.org/rfc/rfc792
# - RFC 1191 — Path MTU Discovery — how "Fragmentation Needed" ICMP
#   messages let a sender learn the path MTU without fragmenting —
#   https://www.rfc-editor.org/rfc/rfc1191
# =============================================================================
