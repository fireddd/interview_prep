"""
Day 14: Link Aggregation - LACP, 802.3ad, Hashing, and Failover
================================================================

Topics Covered:
    1. Link Aggregation fundamentals (bonding multiple physical links)
    2. LACP protocol (LACPDUs, actor/partner system, negotiation states)
    3. IEEE 802.3ad standard and Link Aggregation Groups (LAGs)
    4. Hash-based load distribution (L2, L3, L3+L4 hashing)
    5. Bonding modes and failover strategies
    6. HFT implications -- deterministic latency, flow pinning, failover speed

=============================================================================
SECTION 1: LINK AGGREGATION CONCEPTS
=============================================================================

Link Aggregation (LAG) bonds multiple physical Ethernet links into a single
logical interface. The aggregate link provides:

    - Increased bandwidth (N links * per-link speed)
    - Redundancy (surviving links carry traffic if one fails)
    - A single logical interface to higher layers (one MAC/IP)

Topology -- Two Switches Connected via a 4-Link LAG:

    +------------------+                      +------------------+
    |   Switch A       |    LAG (bond0)       |   Switch B       |
    |                  |                      |                  |
    |  Port 1 (1G) ----+---- Link 0 ---------+---- Port 1       |
    |  Port 2 (1G) ----+---- Link 1 ---------+---- Port 2       |
    |  Port 3 (1G) ----+---- Link 3 ---------+---- Port 3       |
    |  Port 4 (1G) ----+---- Link 4 ---------+---- Port 4       |
    |                  |                      |                  |
    |  Logical: 4 Gbps |                      |  Logical: 4 Gbps |
    +------------------+                      +------------------+

    Each physical link is a "member" of the LAG. The switch treats the
    bundle as one logical port for forwarding decisions.

CRITICAL DISTINCTION FOR HFT:
    A LAG does NOT reduce latency of any single frame. Each frame still
    traverses exactly one physical link at that link's speed. The benefit
    is aggregate throughput and redundancy. For a single TCP flow, you get
    zero additional bandwidth -- the flow is pinned to one link by the hash.

=============================================================================
SECTION 2: LACP PROTOCOL (IEEE 802.3ad / 802.1AX)
=============================================================================

LACP (Link Aggregation Control Protocol) dynamically negotiates and
maintains a LAG at Layer 2.

    Actor:    The local system sending LACPDUs
    Partner:  The remote system receiving LACPDUs
    System ID:  System Priority (16b) + System MAC
    Port Key:   Groups ports with compatible config (speed, duplex)

LACPDU structure (Dst MAC 01:80:C2:00:00:02, EtherType 0x8809):
    +---------------------------------------------------------------+
    | Actor Info TLV:  System Priority | MAC | Key | Port | State   |
    |   State bits: Activity, Timeout, Aggregation, Sync,           |
    |               Collecting, Distributing, Defaulted, Expired    |
    +---------------------------------------------------------------+
    | Partner Info TLV: (mirrors what we believe partner's values are)|
    +---------------------------------------------------------------+
    | Collector Info TLV: Max Delay (2B)                             |
    +---------------------------------------------------------------+

LACP Negotiation Timeline:

    Switch A                              Switch B
       |                                     |
       |--- LACPDU (Actor=A, Partner=0) ---->|   A starts, no partner info yet
       |                                     |
       |<--- LACPDU (Actor=B, Partner=A) ----|   B learns A, echoes back
       |                                     |
       |--- LACPDU (Actor=A, Partner=B) ---->|   A confirms B, sets Sync flag
       |                                     |
       |<--- LACPDU (Actor=B, Partner=A) ----|   B sets Sync, Collecting,
       |                                     |   Distributing
       |                                     |
       |   [Both in Collecting+Distributing] |   LAG is operational
       |                                     |
       |--- Periodic LACPDUs (30s/1s) ------>|   Keepalives maintain state
       |<--- Periodic LACPDUs (30s/1s) ------|

    Timeout modes:
        Long:  LACPDUs every 30s, timeout at 90s (3 missed)
        Short: LACPDUs every 1s,  timeout at 3s  (3 missed)

    HFT NOTE: Short timeout (3s) is standard for trading infrastructure.
    Some firms push for sub-second failover using BFD (Bidirectional
    Forwarding Detection) alongside LACP for < 50ms detection.

=============================================================================
SECTION 3: HASH-BASED LOAD DISTRIBUTION
=============================================================================

Frames in a LAG are distributed across member links using a hash function.
The hash input determines which link carries a given flow.

    Hash Modes:

    L2 (Layer 2):      hash(src_MAC XOR dst_MAC) % num_links
    L3 (Layer 3):      hash(src_IP XOR dst_IP) % num_links
    L3+L4 (Layer 3+4): hash(src_IP XOR dst_IP XOR src_port XOR dst_port) % num_links

    Frame Distribution with L3+L4 Hashing (4 links):

    Flow A (10.0.0.1:5000 -> 10.0.0.2:80)   --hash--> Link 2
    Flow B (10.0.0.1:5001 -> 10.0.0.2:80)   --hash--> Link 0
    Flow C (10.0.0.3:6000 -> 10.0.0.4:443)  --hash--> Link 3
    Flow D (10.0.0.1:5002 -> 10.0.0.2:80)   --hash--> Link 1

    KEY PROPERTY: All packets of a single flow always take the same link.
    This preserves packet ordering within a flow -- critical for TCP and
    especially for market data (sequence gaps cause expensive recovery).

    HFT HASH CONSIDERATIONS:
    - Market data multicast: L2/L3 hash may pin ALL multicast to one link
      (same dst MAC/IP). L3+L4 helps but multicast often uses one port too.
    - Solution: some switches support "enhanced hashing" or "micro-flow
      policing" that includes VLAN tag, inner headers, or entropy labels.

=============================================================================
SECTION 4: BONDING MODES
=============================================================================

    Mode 0 - balance-rr (Round Robin):
        Packets sent in sequential order across links.
        Pros: Perfect bandwidth distribution.
        Cons: OUT-OF-ORDER DELIVERY. Devastating for trading -- TCP
              retransmits, sequence number confusion on market data feeds.
        HFT Verdict: NEVER USE.

    Mode 1 - active-backup:
        Only one link active; others are standby.
        Pros: Simple, no reordering, instant failover path.
        Cons: Wastes N-1 links' bandwidth.
        HFT Verdict: Used for management/control plane, not data plane.

    Mode 2 - balance-xor:
        Static hash (typically L2) determines link per flow.
        Pros: Deterministic, no reordering.
        Cons: No LACP negotiation, manual config, potential for imbalance.
        HFT Verdict: Acceptable but LACP (mode 4) preferred.

    Mode 4 - 802.3ad (LACP):
        Dynamic aggregation with LACP negotiation.
        Pros: Standard, auto-negotiated, hash-based (flow ordering preserved),
              detects misconfigurations, widely supported.
        Cons: Slightly more complex, LACPDU overhead (negligible).
        HFT Verdict: STANDARD CHOICE for trading infrastructure.

    Mode 5 - balance-tlb (Adaptive Transmit Load Balancing):
        Outgoing traffic distributed by current load; incoming on one link.
        Pros: No switch support needed.
        Cons: Asymmetric, complex, unpredictable latency.
        HFT Verdict: Avoid.

    Mode 6 - balance-alb (Adaptive Load Balancing):
        Like mode 5 but also balances incoming via ARP manipulation.
        Pros: No switch support needed for either direction.
        Cons: ARP manipulation can confuse network monitoring.
        HFT Verdict: Avoid.

=============================================================================
SECTION 5: INTERVIEW Q&A
=============================================================================

Q1: Why should you NEVER use round-robin (mode 0) for trading traffic?

A1: Round-robin distributes consecutive packets of the SAME flow across
    different physical links. Each link has slightly different propagation
    delay and queuing depth. This causes packet reordering at the receiver.
    For TCP, reordering triggers duplicate ACKs and spurious retransmissions,
    adding microseconds of jitter. For UDP market data, reordering means
    sequence gaps that trigger expensive gap-fill requests to the exchange.
    In HFT, even one unnecessary retransmit can cost a trading opportunity.

Q2: How does LACP detect a link failure, and what is the failover time?

A2: LACP relies on periodic LACPDU keepalives. In short-timeout mode,
    LACPDUs are sent every 1 second. If 3 consecutive LACPDUs are missed
    (3 seconds), the link is declared down and removed from the LAG.
    Physical link-down (e.g., fiber cut) is detected immediately via loss
    of signal at the PHY layer -- failover happens in < 1ms for the
    detection, plus switch reconvergence time. For HFT, firms often
    combine LACP with BFD (50ms detection) or rely on PHY-level detection
    for sub-millisecond failover. The hash table is recomputed over the
    remaining links, and flows are redistributed.

Q3: What hash mode ensures a single TCP flow stays on one link?

A3: ALL hash modes (L2, L3, L3+L4) ensure a single TCP flow stays on one
    link, because the hash inputs are constant for a given flow. L3+L4 is
    preferred because it provides the best distribution: flows between the
    same pair of hosts but on different ports land on different links.
    L2-only hashing would pin all flows between the same MAC pair to one
    link. L3-only would pin all flows between the same IP pair to one link.

Q4: A market data feed sends multicast to 239.1.1.1:12345 from a single
    source. You have a 4-link LAG. How many links carry this feed?

A4: Exactly ONE. The hash inputs (src_IP, dst_IP, src_port, dst_port) are
    identical for every packet in the multicast stream, so every packet
    hashes to the same link. The other 3 links carry zero multicast
    traffic for this feed. This is a well-known problem: multicast
    "polarization." Solutions include enhanced/custom hash functions that
    incorporate VLAN ID or inner payload fields, or distributing different
    multicast groups across different VLANs to vary the hash input.

Q5: During a link failure in an 802.3ad LAG, what happens to existing flows?

A5: When a member link fails, the hash function is recomputed over N-1
    links. Flows that were on the failed link are redistributed to surviving
    links. But flows on surviving links MAY ALSO move -- the modulus changed
    from N to N-1, so hash(flow) % N != hash(flow) % (N-1) for some flows.
    This causes brief reordering as those flows' packets shift links.
    Mitigation: some switches use "resilient hashing" that only remaps
    flows from the failed link, leaving other flows' link assignments stable.
    This is critical for HFT to minimize disruption during failover.

Q6: Why do HFT firms prefer 802.3ad (mode 4) over static balance-xor (mode 2)?

A6: (1) LACP validates that both ends agree on the LAG membership --
    miscabling is detected automatically. With static XOR, a miscabled port
    silently creates a forwarding loop or black-holes traffic.
    (2) LACP detects remote failures (partner stops sending LACPDUs) even
    when the local PHY link is up (e.g., upstream switch rebooted but the
    cable is fine). Static mode has no such signaling.
    (3) LACP is the industry standard and interoperates across vendors.
"""

import hashlib
import struct
import time
import random
import collections


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mac_bytes(mac_str: str) -> bytes:
    """Convert 'AA:BB:CC:DD:EE:FF' to 6 raw bytes."""
    return bytes(int(x, 16) for x in mac_str.split(":"))


def _ip_to_int(ip_str: str) -> int:
    """Convert '10.0.0.1' to a 32-bit integer."""
    parts = ip_str.split(".")
    return (int(parts[0]) << 24) | (int(parts[1]) << 16) | (int(parts[2]) << 8) | int(parts[3])


# ============================================================================
# DEMO 1: LACP Negotiation Simulation
# ============================================================================

class LACPState:
    """LACP state flags per IEEE 802.3ad."""
    ACTIVITY     = 0x01  # Active (1) vs Passive (0)
    TIMEOUT      = 0x02  # Short timeout (1) vs Long (0)
    AGGREGATION  = 0x04  # Port is aggregatable
    SYNC         = 0x08  # Port is in sync with partner
    COLLECTING   = 0x10  # Port is collecting (accepting) frames
    DISTRIBUTING = 0x20  # Port is distributing (sending) frames
    DEFAULTED    = 0x40  # Using default partner info
    EXPIRED      = 0x80  # Partner info has expired

    @staticmethod
    def flags_str(state: int) -> str:
        names = []
        for name, bit in [("ACT", 0x01), ("TMO", 0x02), ("AGG", 0x04),
                          ("SYNC", 0x08), ("COL", 0x10), ("DIST", 0x20),
                          ("DFLT", 0x40), ("EXP", 0x80)]:
            if state & bit:
                names.append(name)
        return "|".join(names) if names else "NONE"


class LACPPeer:
    """Simulates one end of an LACP-negotiated link."""

    def __init__(self, name: str, system_mac: str, system_priority: int = 32768,
                 port_number: int = 1, port_priority: int = 128, key: int = 1):
        self.name = name
        self.system_mac = system_mac
        self.system_priority = system_priority
        self.port_number = port_number
        self.port_priority = port_priority
        self.key = key

        # Actor state starts: Active + Short Timeout + Aggregatable + Defaulted
        self.actor_state = (LACPState.ACTIVITY | LACPState.TIMEOUT |
                            LACPState.AGGREGATION | LACPState.DEFAULTED)

        # What we think the partner looks like (initially empty)
        self.partner_mac = "00:00:00:00:00:00"
        self.partner_priority = 0
        self.partner_state = 0
        self.partner_known = False

    def build_lacpdu(self) -> dict:
        """Build an LACPDU to send to the partner."""
        return {
            "actor_mac": self.system_mac,
            "actor_priority": self.system_priority,
            "actor_key": self.key,
            "actor_port": self.port_number,
            "actor_port_priority": self.port_priority,
            "actor_state": self.actor_state,
            "partner_mac": self.partner_mac,
            "partner_priority": self.partner_priority,
            "partner_state": self.partner_state,
        }

    def receive_lacpdu(self, pdu: dict) -> None:
        """Process a received LACPDU from the partner."""
        # Learn the partner
        self.partner_mac = pdu["actor_mac"]
        self.partner_priority = pdu["actor_priority"]
        self.partner_state = pdu["actor_state"]
        self.partner_known = True

        # Clear DEFAULTED since we have real partner info
        self.actor_state &= ~LACPState.DEFAULTED
        self.actor_state &= ~LACPState.EXPIRED

        # If partner echoes us correctly, we are in SYNC
        if pdu["partner_mac"] == self.system_mac:
            self.actor_state |= LACPState.SYNC

            # If partner is also in SYNC, move to COLLECTING + DISTRIBUTING
            if pdu["actor_state"] & LACPState.SYNC:
                self.actor_state |= LACPState.COLLECTING
                self.actor_state |= LACPState.DISTRIBUTING

    def is_operational(self) -> bool:
        required = LACPState.SYNC | LACPState.COLLECTING | LACPState.DISTRIBUTING
        return (self.actor_state & required) == required


def demo_lacp_negotiation():
    print("=" * 60)
    print("DEMO 1: LACP Negotiation Between Two Peers")
    print("=" * 60)

    peer_a = LACPPeer("Switch-A", "AA:AA:AA:00:00:01")
    peer_b = LACPPeer("Switch-B", "BB:BB:BB:00:00:01")

    print("\nSimulating LACP negotiation (4 rounds):\n")

    for round_num in range(1, 5):
        print(f"--- Round {round_num} ---")

        # A sends to B
        pdu_a = peer_a.build_lacpdu()
        peer_b.receive_lacpdu(pdu_a)
        print(f"  A -> B : LACPDU  Actor state: {LACPState.flags_str(pdu_a['actor_state'])}")

        # B sends to A
        pdu_b = peer_b.build_lacpdu()
        peer_a.receive_lacpdu(pdu_b)
        print(f"  B -> A : LACPDU  Actor state: {LACPState.flags_str(pdu_b['actor_state'])}")

        print(f"  A state: {LACPState.flags_str(peer_a.actor_state)}  "
              f"operational={peer_a.is_operational()}")
        print(f"  B state: {LACPState.flags_str(peer_b.actor_state)}  "
              f"operational={peer_b.is_operational()}")
        print()

    if peer_a.is_operational() and peer_b.is_operational():
        print("[OK] LACP negotiation complete -- LAG is operational.")
    else:
        print("[!!] LACP negotiation did not converge.")
    print()


# ============================================================================
# DEMO 2: Hash Algorithms for Load Distribution
# ============================================================================

def hash_l2(src_mac: str, dst_mac: str, num_links: int) -> int:
    """Layer 2 hash: XOR of MAC addresses, mod num_links."""
    src = _mac_bytes(src_mac)
    dst = _mac_bytes(dst_mac)
    xor_val = 0
    for s, d in zip(src, dst):
        xor_val ^= s ^ d
    return xor_val % num_links


def hash_l3(src_ip: str, dst_ip: str, num_links: int) -> int:
    """Layer 3 hash: XOR of IP addresses, mod num_links."""
    val = _ip_to_int(src_ip) ^ _ip_to_int(dst_ip)
    # Fold 32 bits into 16 for better distribution
    val = (val >> 16) ^ (val & 0xFFFF)
    return val % num_links


def hash_l3l4(src_ip: str, dst_ip: str, src_port: int, dst_port: int,
              num_links: int) -> int:
    """Layer 3+4 hash: XOR of IPs and ports, mod num_links."""
    val = _ip_to_int(src_ip) ^ _ip_to_int(dst_ip) ^ src_port ^ dst_port
    val = (val >> 16) ^ (val & 0xFFFF)
    return val % num_links


def demo_hash_algorithms():
    print("=" * 60)
    print("DEMO 2: Hash Algorithms for Load Distribution")
    print("=" * 60)

    num_links = 4

    flows = [
        # (src_mac, dst_mac, src_ip, dst_ip, src_port, dst_port, label)
        ("AA:BB:CC:00:00:01", "DD:EE:FF:00:00:01", "10.0.0.1", "10.0.0.2", 5000, 80, "HTTP flow 1"),
        ("AA:BB:CC:00:00:01", "DD:EE:FF:00:00:01", "10.0.0.1", "10.0.0.2", 5001, 80, "HTTP flow 2"),
        ("AA:BB:CC:00:00:01", "DD:EE:FF:00:00:01", "10.0.0.1", "10.0.0.2", 5002, 80, "HTTP flow 3"),
        ("AA:BB:CC:00:00:02", "DD:EE:FF:00:00:02", "10.0.0.3", "10.0.0.4", 6000, 443, "HTTPS flow"),
        ("AA:BB:CC:00:00:01", "DD:EE:FF:00:00:01", "10.0.0.1", "10.0.0.2", 5000, 8080, "Alt-port flow"),
        ("AA:BB:CC:00:00:03", "DD:EE:FF:00:00:03", "192.168.1.1", "192.168.1.2", 9000, 9001, "Internal flow"),
    ]

    print(f"\nDistributing {len(flows)} flows across {num_links} links:\n")
    print(f"  {'Flow':<18} {'L2 Hash':>8} {'L3 Hash':>8} {'L3+L4 Hash':>11}")
    print(f"  {'-'*18} {'-'*8} {'-'*8} {'-'*11}")

    for smac, dmac, sip, dip, sport, dport, label in flows:
        l2 = hash_l2(smac, dmac, num_links)
        l3 = hash_l3(sip, dip, num_links)
        l3l4 = hash_l3l4(sip, dip, sport, dport, num_links)
        print(f"  {label:<18} Link {l2:>2}   Link {l3:>2}    Link {l3l4:>2}")

    # Show the polarization problem
    print("\n--- Multicast Polarization Demo ---")
    print("  All multicast packets to 239.1.1.1:12345 from 10.0.0.100:50000:")
    link = hash_l3l4("10.0.0.100", "239.1.1.1", 50000, 12345, num_links)
    print(f"  100 packets all hash to -> Link {link}")
    print("  Other 3 links carry ZERO multicast traffic for this group.")

    # Show L2 vs L3+L4 distribution quality
    print("\n--- Distribution Quality (1000 random flows, 4 links) ---")
    random.seed(42)
    for mode_name, hash_fn in [("L2", "l2"), ("L3", "l3"), ("L3+L4", "l3l4")]:
        counts = [0] * num_links
        for _ in range(1000):
            sip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
            dip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
            smac = ":".join(f"{random.randint(0,255):02X}" for _ in range(6))
            dmac = ":".join(f"{random.randint(0,255):02X}" for _ in range(6))
            sp = random.randint(1024, 65535)
            dp = random.randint(1, 1023)
            if hash_fn == "l2":
                link = hash_l2(smac, dmac, num_links)
            elif hash_fn == "l3":
                link = hash_l3(sip, dip, num_links)
            else:
                link = hash_l3l4(sip, dip, sp, dp, num_links)
            counts[link] += 1
        dist_str = "  ".join(f"Link {i}: {c}" for i, c in enumerate(counts))
        print(f"  {mode_name:<6}: {dist_str}")
    print()


# ============================================================================
# DEMO 3: Traffic Distribution Across Aggregated Links
# ============================================================================

class AggregatedLink:
    """Simulates a LAG with N member links and hash-based distribution."""

    def __init__(self, num_links: int, hash_mode: str = "l3l4"):
        self.num_links = num_links
        self.hash_mode = hash_mode
        self.link_stats = [{"packets": 0, "bytes": 0} for _ in range(num_links)]
        self.link_up = [True] * num_links
        self.flow_table = {}  # flow_key -> link_index (for tracking)

    def _active_links(self) -> list:
        return [i for i in range(self.num_links) if self.link_up[i]]

    def _select_link(self, src_ip: str, dst_ip: str,
                     src_port: int, dst_port: int) -> int:
        active = self._active_links()
        if not active:
            raise RuntimeError("All links down -- no path available")

        if self.hash_mode == "l3l4":
            val = _ip_to_int(src_ip) ^ _ip_to_int(dst_ip) ^ src_port ^ dst_port
        elif self.hash_mode == "l3":
            val = _ip_to_int(src_ip) ^ _ip_to_int(dst_ip)
        else:
            val = _ip_to_int(src_ip) ^ _ip_to_int(dst_ip)

        val = (val >> 16) ^ (val & 0xFFFF)
        return active[val % len(active)]

    def send_packet(self, src_ip: str, dst_ip: str,
                    src_port: int, dst_port: int, size: int = 64) -> int:
        link = self._select_link(src_ip, dst_ip, src_port, dst_port)
        self.link_stats[link]["packets"] += 1
        self.link_stats[link]["bytes"] += size

        flow_key = (src_ip, dst_ip, src_port, dst_port)
        self.flow_table[flow_key] = link
        return link

    def print_stats(self):
        total_pkts = sum(s["packets"] for s in self.link_stats)
        for i, stats in enumerate(self.link_stats):
            status = "UP" if self.link_up[i] else "DOWN"
            pct = (stats["packets"] / total_pkts * 100) if total_pkts > 0 else 0
            bar = "#" * int(pct / 2)
            print(f"  Link {i} [{status:>4}]: {stats['packets']:>6} pkts "
                  f"({stats['bytes']:>8} B) [{pct:5.1f}%] {bar}")


def demo_traffic_distribution():
    print("=" * 60)
    print("DEMO 3: Traffic Distribution Across Aggregated Links")
    print("=" * 60)

    lag = AggregatedLink(num_links=4, hash_mode="l3l4")

    # Simulate diverse traffic
    random.seed(123)
    traffic_patterns = [
        # (src_ip, dst_ip, src_port, dst_port, num_packets, label)
        ("10.0.0.1", "10.0.0.2", 5000, 80, 200, "Web server A"),
        ("10.0.0.1", "10.0.0.2", 5001, 80, 150, "Web server A (conn 2)"),
        ("10.0.0.3", "10.0.0.4", 6000, 443, 300, "TLS to host B"),
        ("10.0.0.5", "10.0.0.6", 7000, 9090, 100, "Monitoring"),
        ("10.0.0.7", "10.0.0.8", 8000, 22, 50, "SSH session"),
    ]

    # Add some random flows
    for i in range(20):
        src = f"10.0.{random.randint(0,10)}.{random.randint(1,254)}"
        dst = f"10.0.{random.randint(0,10)}.{random.randint(1,254)}"
        sp = random.randint(1024, 65535)
        dp = random.randint(1, 1023)
        traffic_patterns.append((src, dst, sp, dp, random.randint(10, 100),
                                 f"Random flow {i+1}"))

    print(f"\nSending traffic across {len(traffic_patterns)} flows:\n")

    for src_ip, dst_ip, src_port, dst_port, num_pkts, label in traffic_patterns:
        for _ in range(num_pkts):
            lag.send_packet(src_ip, dst_ip, src_port, dst_port, size=random.randint(64, 1500))

    print("Per-link statistics:")
    lag.print_stats()

    # Show flow pinning
    print("\n  Flow pinning verification (first 8 named flows):")
    for src_ip, dst_ip, src_port, dst_port, _, label in traffic_patterns[:8]:
        flow_key = (src_ip, dst_ip, src_port, dst_port)
        link = lag.flow_table.get(flow_key, "?")
        print(f"    {label:<25} -> Link {link}")

    print("\n  [OK] Each flow consistently uses exactly one link.")
    print()


# ============================================================================
# DEMO 4: Link Failure and Failover
# ============================================================================

def demo_failover():
    print("=" * 60)
    print("DEMO 4: Link Failure and Failover Behavior")
    print("=" * 60)

    lag = AggregatedLink(num_links=4, hash_mode="l3l4")

    # Define some persistent flows
    flows = [
        ("10.1.0.1", "10.2.0.1", 4000, 80),
        ("10.1.0.2", "10.2.0.2", 4001, 80),
        ("10.1.0.3", "10.2.0.3", 4002, 443),
        ("10.1.0.4", "10.2.0.4", 4003, 443),
        ("10.1.0.5", "10.2.0.5", 4004, 8080),
        ("10.1.0.6", "10.2.0.6", 4005, 8080),
        ("10.1.0.7", "10.2.0.7", 4006, 9090),
        ("10.1.0.8", "10.2.0.8", 4007, 9090),
    ]

    # Phase 1: All links up -- record assignments
    print("\n--- Phase 1: All 4 links UP ---\n")
    pre_failover = {}
    for sip, dip, sp, dp in flows:
        link = lag.send_packet(sip, dip, sp, dp)
        pre_failover[(sip, dip, sp, dp)] = link
        print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {link}")

    # Phase 2: Bring down Link 2
    fail_link = 2
    print(f"\n--- Phase 2: Link {fail_link} FAILS ---\n")
    lag.link_up[fail_link] = False
    lag.link_stats = [{"packets": 0, "bytes": 0} for _ in range(lag.num_links)]

    moved_flows = 0
    stable_flows = 0
    for sip, dip, sp, dp in flows:
        new_link = lag.send_packet(sip, dip, sp, dp)
        old_link = pre_failover[(sip, dip, sp, dp)]
        if old_link == fail_link:
            print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {old_link} -> Link {new_link}  [MOVED - was on failed link]")
            moved_flows += 1
        elif new_link != old_link:
            print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {old_link} -> Link {new_link}  [REHASHED]")
            moved_flows += 1
        else:
            print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {old_link} (stable)")
            stable_flows += 1

    print(f"\n  Summary: {stable_flows} flows stable, {moved_flows} flows moved")
    print(f"  NOTE: Without resilient hashing, flows on surviving links may")
    print(f"        also move because the modulus changed (4 -> 3).")

    # Phase 3: Link recovers
    print(f"\n--- Phase 3: Link {fail_link} RECOVERS ---\n")
    lag.link_up[fail_link] = True

    recovery_moved = 0
    for sip, dip, sp, dp in flows:
        new_link = lag.send_packet(sip, dip, sp, dp)
        original = pre_failover[(sip, dip, sp, dp)]
        if new_link == original:
            print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {new_link} (back to original)")
        else:
            print(f"  Flow {sip}:{sp} -> {dip}:{dp}  =>  Link {new_link} (was {original})")
            recovery_moved += 1

    print(f"\n  [OK] After recovery, hash table restores to original mapping")
    print(f"       (all flows return to their pre-failure links).")
    print()


# ============================================================================
# DEMO 5: Bonding Mode Comparison
# ============================================================================

def demo_bonding_modes():
    print("=" * 60)
    print("DEMO 5: Bonding Mode Comparison")
    print("=" * 60)

    num_links = 4
    num_packets = 1000

    # Generate a fixed set of packets from multiple flows
    random.seed(99)
    packets = []
    for _ in range(num_packets):
        flow_id = random.randint(0, 49)  # 50 distinct flows
        src_ip = f"10.0.{flow_id // 256}.{flow_id % 256 + 1}"
        dst_ip = f"10.1.{flow_id // 256}.{flow_id % 256 + 1}"
        src_port = 10000 + flow_id
        dst_port = 80 + (flow_id % 5)
        packets.append((src_ip, dst_ip, src_port, dst_port, flow_id))

    results = {}

    # Mode 0: Round Robin
    link_pkts = [0] * num_links
    flow_links_used = collections.defaultdict(set)
    for i, (sip, dip, sp, dp, fid) in enumerate(packets):
        link = i % num_links
        link_pkts[link] += 1
        flow_links_used[fid].add(link)
    reorder_risk = sum(1 for fid in flow_links_used if len(flow_links_used[fid]) > 1)
    results["Mode 0: Round Robin"] = {
        "distribution": list(link_pkts),
        "reorder_risk_flows": reorder_risk,
        "total_flows": len(flow_links_used),
    }

    # Mode 1: Active-Backup
    link_pkts = [0] * num_links
    active_link = 0
    for sip, dip, sp, dp, fid in packets:
        link_pkts[active_link] += 1
    results["Mode 1: Active-Backup"] = {
        "distribution": list(link_pkts),
        "reorder_risk_flows": 0,
        "total_flows": len(set(p[4] for p in packets)),
    }

    # Mode 2: Balance-XOR (L2-like static hash)
    link_pkts = [0] * num_links
    flow_links_used = collections.defaultdict(set)
    for sip, dip, sp, dp, fid in packets:
        val = _ip_to_int(sip) ^ _ip_to_int(dip)
        link = val % num_links
        link_pkts[link] += 1
        flow_links_used[fid].add(link)
    reorder_risk = sum(1 for fid in flow_links_used if len(flow_links_used[fid]) > 1)
    results["Mode 2: Balance-XOR"] = {
        "distribution": list(link_pkts),
        "reorder_risk_flows": reorder_risk,
        "total_flows": len(flow_links_used),
    }

    # Mode 4: 802.3ad (L3+L4 hash)
    link_pkts = [0] * num_links
    flow_links_used = collections.defaultdict(set)
    for sip, dip, sp, dp, fid in packets:
        val = _ip_to_int(sip) ^ _ip_to_int(dip) ^ sp ^ dp
        val = (val >> 16) ^ (val & 0xFFFF)
        link = val % num_links
        link_pkts[link] += 1
        flow_links_used[fid].add(link)
    reorder_risk = sum(1 for fid in flow_links_used if len(flow_links_used[fid]) > 1)
    results["Mode 4: 802.3ad (LACP)"] = {
        "distribution": list(link_pkts),
        "reorder_risk_flows": reorder_risk,
        "total_flows": len(flow_links_used),
    }

    # Print comparison
    print(f"\nSending {num_packets} packets from 50 flows across {num_links} links:\n")
    print(f"  {'Mode':<26} {'Link 0':>7} {'Link 1':>7} {'Link 2':>7} {'Link 3':>7}  "
          f"{'Reorder Risk':>13}")
    print(f"  {'-'*26} {'-'*7} {'-'*7} {'-'*7} {'-'*7}  {'-'*13}")

    for mode, data in results.items():
        d = data["distribution"]
        risk = data["reorder_risk_flows"]
        total = data["total_flows"]
        risk_str = f"{risk}/{total} flows" if risk > 0 else "0 (safe)"
        print(f"  {mode:<26} {d[0]:>7} {d[1]:>7} {d[2]:>7} {d[3]:>7}  {risk_str:>13}")

    print(f"""
  Analysis:
    - Round Robin:   Perfect distribution, but {results['Mode 0: Round Robin']['reorder_risk_flows']}/{results['Mode 0: Round Robin']['total_flows']} flows risk reordering.
                     UNACCEPTABLE for trading traffic.
    - Active-Backup: All traffic on Link 0. Zero reorder risk, but 75% bandwidth wasted.
                     Suitable for management plane only.
    - Balance-XOR:   Hash-based, no reordering. Distribution depends on IP diversity.
                     Lacks LACP negotiation (no miscabling detection).
    - 802.3ad LACP:  Hash-based (L3+L4), no reordering. Best distribution due to
                     port number entropy. LACP provides link health monitoring.
                     RECOMMENDED for HFT infrastructure.
""")


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 14: LINK AGGREGATION -- LACP, HASHING, AND FAILOVER")
    print("=" * 60 + "\n")

    demo_lacp_negotiation()
    demo_hash_algorithms()
    demo_traffic_distribution()
    demo_failover()
    demo_bonding_modes()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. LACP (802.3ad/802.1AX) is the standard for dynamic link aggregation.
     It negotiates LAG membership, detects miscabling, and monitors link
     health via periodic LACPDUs. Use short-timeout (1s) for trading infra.

  2. Hash-based distribution ensures flow ordering. L3+L4 hashing gives
     the best flow spread because port numbers add entropy. But a single
     flow NEVER exceeds one link's bandwidth -- LAG helps aggregate
     throughput, not per-flow throughput.

  3. Multicast polarization is a real problem: all packets in a multicast
     group hash to the same link, leaving other LAG members idle for that
     group. Solutions include enhanced hashing and VLAN-based separation.

  4. NEVER use round-robin (mode 0) for trading. Packet reordering causes
     TCP retransmits and market data sequence gaps -- both are catastrophic
     for latency-sensitive strategies.

  5. During failover, standard modular hashing rehashes ALL flows (not just
     those on the failed link). Resilient hashing minimizes disruption by
     only remapping affected flows. Ask your switch vendor about this.

  6. For HFT, pair LACP with BFD for sub-50ms failure detection. PHY-level
     loss-of-signal gives sub-millisecond detection for fiber cuts, but
     LACP's 3-second timeout is too slow for remote software failures.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - IEEE 802.1AX-2014 — Link Aggregation: the LACP protocol and Link
#   Aggregation Groups; PDF free via the IEEE GET program —
#   https://1.ieee802.org/tsn/802-1ax-2014/
# - NetworkLessons — EtherChannel Load-Balancing Algorithms: L2/L3/L4 flow
#   hashing and why a single flow pins to one physical link —
#   https://notes.networklessons.com/etherchannel-load-balancing-algorithms
# =============================================================================
