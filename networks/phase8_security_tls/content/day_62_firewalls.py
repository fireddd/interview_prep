"""
================================================================================
DAY 62 - FIREWALLS: PACKET FILTERING, STATEFUL INSPECTION, AND NAT
================================================================================

Phase 8: Security & TLS | Firewall Architecture Deep Dive
Target: HFT Infrastructure Security Engineers & Network Architects

================================================================================
SECTION 1: PACKET FILTERING (STATELESS FIREWALLS)
================================================================================

Stateless packet filters examine each packet in isolation, matching against
a rule table based on header fields. No connection state is tracked.

    Incoming Packet
         |
         v
    +--------------------+
    | Extract Headers    |
    | - Src/Dst IP       |
    | - Src/Dst Port     |
    | - Protocol (TCP/   |
    |   UDP/ICMP)        |
    | - TCP Flags        |
    +--------------------+
         |
         v
    +--------------------+
    | Match Against      |     Rule Table:
    | Rule Table         |     +------+--------+--------+------+--------+
    | (top to bottom)    |     | Rule | Src IP | Dst IP | Port | Action |
    |                    | --> | 1    | any    | any    | 22   | ALLOW  |
    |                    |     | 2    | 10.0/8 | any    | 80   | ALLOW  |
    |                    |     | 3    | any    | any    | any  | DROP   |
    +--------------------+     +------+--------+--------+------+--------+
         |
         v
    ALLOW / DROP / REJECT

    First match wins. Order matters critically.

Limitations:
    - Cannot track TCP state (allows ACK scans to bypass filters)
    - Cannot associate return traffic with outgoing requests
    - Must explicitly allow return traffic (error-prone)
    - No protection against fragmentation attacks

INTERVIEW: Q: Why do stateless firewalls struggle with FTP?
           A: FTP uses a control channel (port 21) and dynamically negotiated
              data channels. A stateless firewall cannot predict which ports
              FTP will use for data transfer, requiring overly broad rules.
              Stateful firewalls track the PORT/PASV commands and dynamically
              open data channel ports.

================================================================================
SECTION 2: STATEFUL INSPECTION (CONNECTION TRACKING)
================================================================================

Stateful firewalls maintain a connection table (conntrack) that tracks the
state of each network connection.

    Connection States (Linux netfilter):
    +-------------+------------------------------------------------+
    | State       | Description                                    |
    +-------------+------------------------------------------------+
    | NEW         | First packet of a connection (SYN for TCP)     |
    | ESTABLISHED | Part of an already-established connection      |
    | RELATED     | Related to existing connection (ICMP error,    |
    |             | FTP data channel)                              |
    | INVALID     | Does not match any known connection            |
    +-------------+------------------------------------------------+

    Conntrack Table Entry:
    +-------+-------------+-------+-------------+-------+-------+--------+
    | Proto | Src IP      | SPort | Dst IP      | DPort | State | TTL    |
    +-------+-------------+-------+-------------+-------+-------+--------+
    | TCP   | 10.0.0.5    | 52341 | 203.0.113.1 | 443   | ESTAB | 432000 |
    | UDP   | 10.0.0.5    | 41923 | 8.8.8.8     | 53    | ESTAB | 30     |
    | TCP   | 10.0.0.5    | 52342 | 198.51.1.10 | 80    | NEW   | 120    |
    +-------+-------------+-------+-------------+-------+-------+--------+

    Packet Processing with Conntrack:
    1. Packet arrives
    2. Check conntrack table for existing match
    3. If ESTABLISHED/RELATED -> fast path (no rule evaluation)
    4. If NEW -> evaluate against rule table
    5. If INVALID -> drop (configurable)

INTERVIEW: Q: What is the conntrack table exhaustion attack and how does it
              affect HFT systems?
           A: Each tracked connection consumes ~300 bytes in the conntrack
              table. Default max is often 65536 entries. An attacker sending
              packets from many src:port combinations can fill the table,
              causing legitimate connections to be dropped. HFT impact:
              market data feeds and order connections get killed. Defense:
              increase nf_conntrack_max, use raw table to bypass conntrack
              for trusted trading traffic, or use hardware firewalls.

================================================================================
SECTION 3: IPTABLES CHAINS AND NFTABLES
================================================================================

Linux iptables organizes rules into tables and chains:

    Tables:
    +----------+---------------------------------------------+
    | filter   | Default table. Packet filtering (accept/drop)|
    | nat      | Network Address Translation                  |
    | mangle   | Packet alteration (TTL, TOS, marking)        |
    | raw      | Bypass connection tracking                   |
    +----------+---------------------------------------------+

    Filter Table Chains:
                            +------------------+
                            |   PREROUTING     | (raw, mangle, nat)
                            +--------+---------+
                                     |
                              Routing Decision
                              /             \
                             v               v
                    +--------+----+   +------+--------+
                    |   INPUT     |   |   FORWARD     |
                    | (to local)  |   | (routed thru) |
                    +--------+----+   +------+--------+
                             |               |
                       Local Process         |
                             |               |
                    +--------+----+          |
                    |   OUTPUT    |          |
                    | (from local)|          |
                    +--------+----+          |
                             \              /
                              v            v
                            +--------+---------+
                            |   POSTROUTING    | (nat, mangle)
                            +------------------+

    nftables (successor to iptables):
    - Single unified framework replacing iptables, ip6tables, ebtables
    - Uses sets and maps for efficient rule matching
    - Atomic rule updates (no brief window of inconsistency)
    - Better performance for large rulesets via lookup data structures

INTERVIEW: Q: Why would an HFT firm use the raw table?
           A: The raw table's NOTRACK target bypasses connection tracking
              entirely. For high-throughput market data feeds (millions of
              packets/sec), conntrack overhead adds measurable latency and
              can exhaust the conntrack table. Marking trusted exchange
              traffic as NOTRACK reduces per-packet processing latency
              by ~1-3 microseconds.

================================================================================
SECTION 4: NAT (NETWORK ADDRESS TRANSLATION)
================================================================================

NAT modifies packet headers to remap IP addresses and/or ports.

    SNAT (Source NAT / Masquerade):
    Internal host 10.0.0.5:52341 -> NAT -> 203.0.113.1:40001 -> Internet

    +-----------------------------------------------------------+
    | NAT Translation Table                                     |
    +-------------------+-------------------+-------------------+
    | Internal          | External          | Protocol          |
    +-------------------+-------------------+-------------------+
    | 10.0.0.5:52341    | 203.0.113.1:40001 | TCP               |
    | 10.0.0.6:41234    | 203.0.113.1:40002 | TCP               |
    | 10.0.0.5:53122    | 203.0.113.1:40003 | UDP               |
    +-------------------+-------------------+-------------------+

    DNAT (Destination NAT / Port Forwarding):
    Internet -> 203.0.113.1:443 -> NAT -> 10.0.0.10:8443

    Masquerade:
    Like SNAT but automatically uses the outgoing interface's IP.
    Used when external IP is dynamic (DHCP).

    NAT and HFT:
    - NAT adds per-packet processing latency (table lookup + header rewrite)
    - Adds ~2-5 microseconds on software NAT
    - Port exhaustion risk with many connections (65535 ports per IP)
    - Breaks end-to-end principle (problematic for some trading protocols)
    - HFT systems typically avoid NAT on trading paths entirely

INTERVIEW: Q: Why is NAT particularly problematic for multicast market data?
           A: Multicast uses group addresses (224.0.0.0/4) that have no
              corresponding NAT state. NAT devices must be explicitly
              configured to forward multicast, often requiring IGMP proxy
              or PIM support. Most NAT implementations simply drop
              multicast, breaking market data distribution. HFT firms use
              routed multicast on flat, non-NAT networks for market data.

================================================================================
SECTION 5: RATE LIMITING
================================================================================

    Token Bucket Algorithm:
    +-------------------------------------------+
    |  Bucket (capacity = B tokens)             |
    |  +-------------------------------------+  |
    |  | [T] [T] [T] [T] [T] [T] [T] [  ]   |  |
    |  +-------------------------------------+  |
    |   Tokens added at rate R per second        |
    |   Each packet consumes 1 token             |
    |   If bucket empty -> packet dropped/queued |
    |   Allows bursts up to B packets            |
    +-------------------------------------------+

    Leaky Bucket Algorithm:
    +-------------------------------------------+
    |  Queue (fixed size)                       |
    |  +-------------------------------------+  |
    |  | [P] [P] [P] [P] [P] [P]             |  |
    |  +-----+-------------------------------+  |
    |        | Drains at fixed rate R           |
    |        v                                  |
    |   Output (constant rate, no bursts)       |
    +-------------------------------------------+

    Token Bucket vs Leaky Bucket:
    +----------------+-----------------------+------------------------+
    | Property       | Token Bucket          | Leaky Bucket           |
    +----------------+-----------------------+------------------------+
    | Bursts         | Allows (up to B)      | Smooths out            |
    | Output rate    | Variable              | Constant               |
    | Idle behavior  | Accumulates tokens    | No accumulation        |
    | Use case       | API rate limiting     | Traffic shaping        |
    |                | Order throttling      | Congestion management  |
    +----------------+-----------------------+------------------------+

INTERVIEW: Q: Which rate limiting algorithm would you use for order throttling
              in an HFT system?
           A: Token bucket. It allows burst submissions (e.g., sending 10
              orders at once when opportunities arise) while enforcing an
              average rate limit over time. The leaky bucket would force
              constant inter-order spacing, which conflicts with the bursty
              nature of HFT order flow. Most exchanges use token bucket
              with parameters like 50 orders/second sustained, burst of 200.

================================================================================
SECTION 6: APPLICATION-LAYER FIREWALLS (L7 FILTERING)
================================================================================

L7 firewalls (Web Application Firewalls / WAFs) inspect packet payloads
and understand application protocols.

    +-------------------------------------------------------------+
    |              Application-Layer Firewall                     |
    +-------------------------------------------------------------+
    | Layer 7: HTTP method, URL, headers, body content            |
    |          SQL injection patterns, XSS detection              |
    |          FIX protocol message validation                    |
    +-------------------------------------------------------------+
    | Layer 4: Port-based filtering, connection state             |
    +-------------------------------------------------------------+
    | Layer 3: IP-based filtering                                 |
    +-------------------------------------------------------------+

    HFT-Relevant L7 Filtering:
    - FIX protocol validation (field format, message sequence)
    - Market data feed integrity checking
    - Order rate limiting at application level
    - Pre-trade risk checks (price reasonableness, position limits)

INTERVIEW: Q: Why do most HFT firms avoid L7 firewalls on the trading path?
           A: L7 inspection requires deep packet inspection (DPI), which adds
              significant latency (10-100+ microseconds) due to payload parsing.
              For HFT, this is unacceptable on the critical path. Instead,
              firms implement L7 checks in the trading application itself
              (pre-trade risk checks) and use L7 firewalls only on non-latency-
              sensitive paths (web portals, REST APIs, management interfaces).

================================================================================
SECTION 7: FIREWALL RULES ORDERING AND DEFAULT POLICIES
================================================================================

    Rule ordering principles:
    1. Most specific rules first
    2. Most frequently matched rules early (performance)
    3. Deny rules before allow (in security-critical contexts)
    4. Default policy at the end (DENY ALL recommended)

    Performance Impact of Rule Ordering:
    Linear scan: O(N) per packet where N = number of rules
    10,000 rules at 1 microsecond/rule = 10ms per packet (unacceptable for HFT)
    Optimized (hash/tree): O(1) or O(log N) lookup

    Default Policies:
    - Default DENY (whitelist): secure, allow only explicitly permitted
    - Default ALLOW (blacklist): convenient, block only known threats
    - HFT recommendation: Default DENY with explicit allows for trading traffic

================================================================================
"""

import time
import hashlib
import random
import threading
from collections import defaultdict, OrderedDict
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional


# =============================================================================
# Common Data Structures
# =============================================================================

class Action(Enum):
    ALLOW = "ALLOW"
    DROP = "DROP"
    REJECT = "REJECT"
    LOG = "LOG"


class Protocol(Enum):
    TCP = "TCP"
    UDP = "UDP"
    ICMP = "ICMP"
    ANY = "ANY"


@dataclass
class Packet:
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int
    protocol: Protocol
    tcp_flags: set = field(default_factory=set)  # {"SYN", "ACK", "FIN", "RST"}
    payload: str = ""
    size: int = 64

    def __str__(self):
        flags = ",".join(sorted(self.tcp_flags)) if self.tcp_flags else "-"
        return (f"{self.protocol.value} {self.src_ip}:{self.src_port} -> "
                f"{self.dst_ip}:{self.dst_port} [{flags}]")


@dataclass
class FirewallRule:
    rule_id: int
    src_ip: str = "any"       # CIDR or "any"
    dst_ip: str = "any"
    src_port: int = 0         # 0 = any
    dst_port: int = 0         # 0 = any
    protocol: Protocol = Protocol.ANY
    tcp_flags: set = field(default_factory=set)  # empty = any
    action: Action = Action.DROP
    description: str = ""
    hit_count: int = 0


# =============================================================================
# DEMO 1: Stateless Packet Filter Simulation
# =============================================================================

class StatelessFirewall:
    """
    Simulates a stateless packet filtering firewall.
    Evaluates each packet independently against an ordered rule table.
    """

    def __init__(self, default_action=Action.DROP):
        self.rules = []
        self.default_action = default_action
        self.log = []

    def add_rule(self, rule):
        self.rules.append(rule)

    def _ip_matches(self, packet_ip, rule_ip):
        if rule_ip == "any":
            return True
        if "/" in rule_ip:
            net, prefix_len = rule_ip.split("/")
            prefix_len = int(prefix_len)
            net_parts = [int(x) for x in net.split(".")]
            ip_parts = [int(x) for x in packet_ip.split(".")]
            net_int = sum(p << (24 - 8*i) for i, p in enumerate(net_parts))
            ip_int = sum(p << (24 - 8*i) for i, p in enumerate(ip_parts))
            mask = ((1 << 32) - 1) << (32 - prefix_len)
            return (net_int & mask) == (ip_int & mask)
        return packet_ip == rule_ip

    def _matches(self, packet, rule):
        if rule.protocol != Protocol.ANY and rule.protocol != packet.protocol:
            return False
        if not self._ip_matches(packet.src_ip, rule.src_ip):
            return False
        if not self._ip_matches(packet.dst_ip, rule.dst_ip):
            return False
        if rule.src_port != 0 and rule.src_port != packet.src_port:
            return False
        if rule.dst_port != 0 and rule.dst_port != packet.dst_port:
            return False
        if rule.tcp_flags and not rule.tcp_flags.issubset(packet.tcp_flags):
            return False
        return True

    def process(self, packet):
        for rule in self.rules:
            if self._matches(packet, rule):
                rule.hit_count += 1
                self.log.append((packet, rule.action, rule.rule_id))
                return rule.action, rule.rule_id
        self.log.append((packet, self.default_action, -1))
        return self.default_action, -1


def demo_stateless_filter():
    """Demonstrate stateless packet filtering with ordered rules."""
    print("=" * 70)
    print("DEMO 1: Stateless Packet Filter Simulation")
    print("=" * 70)

    fw = StatelessFirewall(default_action=Action.DROP)

    # Define rules (order matters!)
    fw.add_rule(FirewallRule(1, dst_port=22, protocol=Protocol.TCP,
                             action=Action.ALLOW, description="Allow SSH"))
    fw.add_rule(FirewallRule(2, src_ip="10.0.0.0/8", dst_port=443,
                             protocol=Protocol.TCP, action=Action.ALLOW,
                             description="Allow HTTPS from internal"))
    fw.add_rule(FirewallRule(3, dst_port=80, protocol=Protocol.TCP,
                             action=Action.ALLOW, description="Allow HTTP"))
    fw.add_rule(FirewallRule(4, src_ip="192.168.1.0/24", dst_port=9092,
                             protocol=Protocol.TCP, action=Action.ALLOW,
                             description="Allow Kafka from trading VLAN"))
    fw.add_rule(FirewallRule(5, protocol=Protocol.ICMP,
                             action=Action.DROP, description="Block ICMP"))

    print(f"\n  Rule Table (first match wins):")
    print(f"  {'ID':<4} {'Src IP':<16} {'Dst Port':<10} {'Proto':<6} {'Action':<8} {'Description'}")
    print(f"  {'-'*4} {'-'*16} {'-'*10} {'-'*6} {'-'*8} {'-'*25}")
    for r in fw.rules:
        print(f"  {r.rule_id:<4} {r.src_ip:<16} {r.dst_port or 'any':<10} "
              f"{r.protocol.value:<6} {r.action.value:<8} {r.description}")
    print(f"  {'*':<4} {'any':<16} {'any':<10} {'ANY':<6} {'DROP':<8} Default policy")

    test_packets = [
        Packet("8.8.8.8", "10.0.0.5", 41234, 22, Protocol.TCP, {"SYN"}),
        Packet("10.0.0.100", "203.0.113.1", 52341, 443, Protocol.TCP, {"SYN"}),
        Packet("172.16.0.5", "203.0.113.1", 41000, 443, Protocol.TCP, {"SYN"}),
        Packet("192.168.1.50", "10.0.0.5", 60000, 9092, Protocol.TCP, {"SYN"}),
        Packet("8.8.8.8", "10.0.0.5", 0, 0, Protocol.ICMP),
        Packet("8.8.8.8", "10.0.0.5", 41234, 3306, Protocol.TCP, {"SYN"}),
    ]

    print(f"\n  Packet Processing Results:")
    print(f"  {'-' * 65}")
    for pkt in test_packets:
        action, rule_id = fw.process(pkt)
        rule_info = f"rule #{rule_id}" if rule_id > 0 else "default"
        print(f"  {str(pkt):<50} -> {action.value:<8} ({rule_info})")

    # Show stateless weakness
    print(f"\n  Stateless Weakness: ACK Scan Bypass")
    print(f"  {'-' * 50}")
    ack_pkt = Packet("8.8.8.8", "10.0.0.5", 41234, 3306, Protocol.TCP, {"ACK"})
    action, _ = fw.process(ack_pkt)
    print(f"  ACK packet to port 3306 (MySQL): {action.value}")
    print(f"  A stateless FW cannot distinguish a legitimate ACK from a scan.")
    print(f"  This ACK was dropped by default policy, but if we had a broad")
    print(f"  'allow established' rule, it would pass without state validation.")


# =============================================================================
# DEMO 2: Stateful Firewall with Connection Tracking
# =============================================================================

class ConnTrackEntry:
    def __init__(self, proto, src_ip, src_port, dst_ip, dst_port):
        self.proto = proto
        self.src_ip = src_ip
        self.src_port = src_port
        self.dst_ip = dst_ip
        self.dst_port = dst_port
        self.state = "NEW"
        self.created = time.time()
        self.last_seen = time.time()
        self.packets = 0
        self.bytes_total = 0

    def key(self):
        return (self.proto, self.src_ip, self.src_port, self.dst_ip, self.dst_port)

    def reverse_key(self):
        return (self.proto, self.dst_ip, self.dst_port, self.src_ip, self.src_port)


class StatefulFirewall:
    """Simulates a stateful firewall with connection tracking (conntrack)."""

    def __init__(self, default_action=Action.DROP, max_connections=65536):
        self.rules = []
        self.default_action = default_action
        self.conntrack = {}  # key -> ConnTrackEntry
        self.max_connections = max_connections
        self.stats = {"new": 0, "established": 0, "invalid": 0, "dropped": 0}

    def add_rule(self, rule):
        self.rules.append(rule)

    def _make_key(self, packet):
        return (packet.protocol, packet.src_ip, packet.src_port,
                packet.dst_ip, packet.dst_port)

    def _make_reverse_key(self, packet):
        return (packet.protocol, packet.dst_ip, packet.dst_port,
                packet.src_ip, packet.src_port)

    def process(self, packet):
        fwd_key = self._make_key(packet)
        rev_key = self._make_reverse_key(packet)

        # Check existing connections (forward direction)
        if fwd_key in self.conntrack:
            entry = self.conntrack[fwd_key]
            entry.last_seen = time.time()
            entry.packets += 1
            entry.bytes_total += packet.size
            if "FIN" in packet.tcp_flags or "RST" in packet.tcp_flags:
                entry.state = "CLOSING"
            self.stats["established"] += 1
            return Action.ALLOW, "ESTABLISHED", entry.state

        # Check return traffic (reverse direction)
        if rev_key in self.conntrack:
            entry = self.conntrack[rev_key]
            entry.last_seen = time.time()
            entry.packets += 1
            entry.bytes_total += packet.size
            if entry.state == "NEW" and "SYN" in packet.tcp_flags and "ACK" in packet.tcp_flags:
                entry.state = "ESTABLISHED"
            elif "FIN" in packet.tcp_flags or "RST" in packet.tcp_flags:
                entry.state = "CLOSING"
            self.stats["established"] += 1
            return Action.ALLOW, "ESTABLISHED (return)", entry.state

        # New connection -- check rules
        if packet.protocol == Protocol.TCP and "SYN" not in packet.tcp_flags:
            self.stats["invalid"] += 1
            return Action.DROP, "INVALID", "no SYN for new TCP"

        # Apply rules (same as stateless for NEW packets)
        stateless = StatelessFirewall(self.default_action)
        stateless.rules = self.rules
        action, rule_id = stateless.process(packet)

        if action == Action.ALLOW:
            if len(self.conntrack) >= self.max_connections:
                self.stats["dropped"] += 1
                return Action.DROP, "CONNTRACK_FULL", "table exhausted"
            entry = ConnTrackEntry(packet.protocol, packet.src_ip,
                                   packet.src_port, packet.dst_ip, packet.dst_port)
            self.conntrack[fwd_key] = entry
            self.stats["new"] += 1
            return Action.ALLOW, "NEW", f"rule #{rule_id}"

        self.stats["dropped"] += 1
        return action, "BLOCKED", f"rule #{rule_id}" if rule_id > 0 else "default"


def demo_stateful_firewall():
    """Demonstrate stateful firewall with connection tracking."""
    print("\n" + "=" * 70)
    print("DEMO 2: Stateful Firewall with Connection Tracking")
    print("=" * 70)

    fw = StatefulFirewall(default_action=Action.DROP)
    fw.add_rule(FirewallRule(1, dst_port=443, protocol=Protocol.TCP,
                             action=Action.ALLOW, description="Allow HTTPS outbound"))
    fw.add_rule(FirewallRule(2, dst_port=9092, protocol=Protocol.TCP,
                             src_ip="192.168.1.0/24", action=Action.ALLOW,
                             description="Allow Kafka from trading net"))

    print(f"\n  Simulating TCP connection lifecycle:")
    print(f"  {'-' * 65}")

    # Full TCP handshake
    steps = [
        ("Client SYN", Packet("10.0.0.5", "203.0.113.1", 52341, 443, Protocol.TCP, {"SYN"})),
        ("Server SYN-ACK", Packet("203.0.113.1", "10.0.0.5", 443, 52341, Protocol.TCP, {"SYN", "ACK"})),
        ("Client ACK", Packet("10.0.0.5", "203.0.113.1", 52341, 443, Protocol.TCP, {"ACK"})),
        ("Client Data", Packet("10.0.0.5", "203.0.113.1", 52341, 443, Protocol.TCP, {"ACK"}, size=1500)),
        ("Server Data", Packet("203.0.113.1", "10.0.0.5", 443, 52341, Protocol.TCP, {"ACK"}, size=4096)),
        ("Client FIN", Packet("10.0.0.5", "203.0.113.1", 52341, 443, Protocol.TCP, {"FIN", "ACK"})),
    ]

    for desc, pkt in steps:
        action, category, detail = fw.process(pkt)
        print(f"  {desc:<18} {str(pkt):<42} -> {action.value} ({category}: {detail})")

    # Invalid packet (ACK without prior SYN)
    print(f"\n  Invalid Packet Detection:")
    print(f"  {'-' * 65}")
    rogue = Packet("8.8.8.8", "10.0.0.5", 41234, 443, Protocol.TCP, {"ACK"})
    action, category, detail = fw.process(rogue)
    print(f"  {'Rogue ACK':<18} {str(rogue):<42} -> {action.value} ({category}: {detail})")

    print(f"\n  Conntrack Table:")
    print(f"  {'Key':<55} {'State':<12} {'Pkts':<6}")
    print(f"  {'-'*55} {'-'*12} {'-'*6}")
    for key, entry in fw.conntrack.items():
        proto, sip, sport, dip, dport = key
        k = f"{proto.value} {sip}:{sport} -> {dip}:{dport}"
        print(f"  {k:<55} {entry.state:<12} {entry.packets:<6}")

    print(f"\n  Stats: {fw.stats}")


# =============================================================================
# DEMO 3: NAT Table Simulation
# =============================================================================

class NATTable:
    """Simulates SNAT (masquerade) and DNAT (port forwarding)."""

    def __init__(self, external_ip="203.0.113.1"):
        self.external_ip = external_ip
        self.snat_table = {}      # internal (ip, port) -> external port
        self.dnat_rules = {}      # external port -> internal (ip, port)
        self.next_port = 40000
        self.translations = 0
        self.port_exhaustion_threshold = 65535

    def snat_outbound(self, packet):
        """Translate outbound packet: replace src IP/port with external."""
        internal_key = (packet.src_ip, packet.src_port, packet.dst_ip,
                        packet.dst_port, packet.protocol)
        if internal_key in self.snat_table:
            ext_port = self.snat_table[internal_key]
        else:
            if self.next_port >= self.port_exhaustion_threshold:
                return None, "PORT_EXHAUSTION"
            ext_port = self.next_port
            self.snat_table[internal_key] = ext_port
            self.next_port += 1
            self.translations += 1

        original_src = f"{packet.src_ip}:{packet.src_port}"
        packet.src_ip = self.external_ip
        packet.src_port = ext_port
        return packet, f"SNAT: {original_src} -> {self.external_ip}:{ext_port}"

    def snat_return(self, packet):
        """Reverse-translate return traffic for SNAT."""
        for internal_key, ext_port in self.snat_table.items():
            if (ext_port == packet.dst_port and
                packet.src_ip == internal_key[2] and
                packet.src_port == internal_key[3]):
                original_dst = f"{packet.dst_ip}:{packet.dst_port}"
                packet.dst_ip = internal_key[0]
                packet.dst_port = internal_key[1]
                return packet, f"SNAT-Return: {original_dst} -> {packet.dst_ip}:{packet.dst_port}"
        return None, "NO_MATCH"

    def add_dnat_rule(self, external_port, internal_ip, internal_port):
        """Add a DNAT/port forwarding rule."""
        self.dnat_rules[external_port] = (internal_ip, internal_port)

    def dnat_inbound(self, packet):
        """Translate inbound packet via DNAT rules."""
        if packet.dst_port in self.dnat_rules:
            int_ip, int_port = self.dnat_rules[packet.dst_port]
            original_dst = f"{packet.dst_ip}:{packet.dst_port}"
            packet.dst_ip = int_ip
            packet.dst_port = int_port
            self.translations += 1
            return packet, f"DNAT: {original_dst} -> {int_ip}:{int_port}"
        return None, "NO_DNAT_RULE"


def demo_nat_table():
    """Demonstrate NAT translation table operations."""
    print("\n" + "=" * 70)
    print("DEMO 3: NAT Table Simulation (SNAT + DNAT)")
    print("=" * 70)

    nat = NATTable(external_ip="203.0.113.1")

    # SNAT (outbound masquerading)
    print(f"\n  [1] SNAT / Masquerade (outbound):")
    print(f"  {'-' * 60}")
    outbound_packets = [
        Packet("10.0.0.5", "8.8.8.8", 52341, 443, Protocol.TCP, {"SYN"}),
        Packet("10.0.0.6", "8.8.8.8", 41234, 80, Protocol.TCP, {"SYN"}),
        Packet("10.0.0.5", "1.1.1.1", 52342, 53, Protocol.UDP),
        Packet("10.0.0.5", "8.8.8.8", 52341, 443, Protocol.TCP, {"ACK"}),
    ]

    for pkt in outbound_packets:
        original = str(pkt)
        result_pkt, info = nat.snat_outbound(pkt)
        print(f"  {original:<50}")
        print(f"    -> {info}")

    # Return traffic
    print(f"\n  [2] SNAT Return Traffic:")
    print(f"  {'-' * 60}")
    return_pkt = Packet("8.8.8.8", "203.0.113.1", 443, 40000, Protocol.TCP, {"SYN", "ACK"})
    original = str(return_pkt)
    result_pkt, info = nat.snat_return(return_pkt)
    print(f"  {original}")
    print(f"    -> {info}")

    # DNAT (port forwarding)
    print(f"\n  [3] DNAT / Port Forwarding (inbound):")
    print(f"  {'-' * 60}")
    nat.add_dnat_rule(443, "10.0.0.10", 8443)
    nat.add_dnat_rule(80, "10.0.0.11", 8080)
    nat.add_dnat_rule(9092, "10.0.0.20", 9092)

    print(f"  DNAT Rules:")
    for ext_port, (int_ip, int_port) in nat.dnat_rules.items():
        print(f"    {nat.external_ip}:{ext_port} -> {int_ip}:{int_port}")

    inbound_packets = [
        Packet("8.8.4.4", "203.0.113.1", 51000, 443, Protocol.TCP, {"SYN"}),
        Packet("8.8.4.4", "203.0.113.1", 51001, 80, Protocol.TCP, {"SYN"}),
        Packet("8.8.4.4", "203.0.113.1", 51002, 22, Protocol.TCP, {"SYN"}),
    ]

    print(f"\n  Inbound Packet Processing:")
    for pkt in inbound_packets:
        original = str(pkt)
        result_pkt, info = nat.dnat_inbound(pkt)
        status = info if result_pkt else f"DROPPED ({info})"
        print(f"  {original:<50}")
        print(f"    -> {status}")

    # NAT table state
    print(f"\n  [4] NAT Translation Table State:")
    print(f"  {'-' * 60}")
    print(f"  {'Internal':<25} {'External Port':<15} {'Protocol'}")
    print(f"  {'-'*25} {'-'*15} {'-'*10}")
    for key, ext_port in nat.snat_table.items():
        int_ip, int_port, dst_ip, dst_port, proto = key
        print(f"  {int_ip}:{int_port:<6} -> {dst_ip}:{dst_port:<6}"
              f"  {nat.external_ip}:{ext_port:<10} {proto.value}")

    print(f"\n  Total translations: {nat.translations}")
    print(f"  Ports used: {nat.next_port - 40000} / {nat.port_exhaustion_threshold - 40000}")
    print(f"\n  HFT Note: Each NAT lookup adds ~2-5us latency. Trading paths")
    print(f"  should use direct routed connectivity without NAT.")


# =============================================================================
# DEMO 4: Token Bucket Rate Limiter
# =============================================================================

class TokenBucket:
    """
    Token bucket rate limiter implementation.
    Suitable for order throttling in trading systems.
    """

    def __init__(self, rate, capacity):
        """
        Args:
            rate: tokens per second (sustained rate)
            capacity: maximum burst size
        """
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity  # start full
        self.last_refill = time.time()
        self.total_allowed = 0
        self.total_rejected = 0

    def _refill(self):
        now = time.time()
        elapsed = now - self.last_refill
        new_tokens = elapsed * self.rate
        self.tokens = min(self.capacity, self.tokens + new_tokens)
        self.last_refill = now

    def consume(self, tokens=1):
        self._refill()
        if self.tokens >= tokens:
            self.tokens -= tokens
            self.total_allowed += 1
            return True
        self.total_rejected += 1
        return False

    def status(self):
        self._refill()
        return {
            "tokens": round(self.tokens, 2),
            "capacity": self.capacity,
            "rate": self.rate,
            "allowed": self.total_allowed,
            "rejected": self.total_rejected,
        }


class LeakyBucket:
    """
    Leaky bucket rate limiter -- outputs at a constant rate.
    Smooths bursty traffic into a steady stream.
    """

    def __init__(self, rate, capacity):
        self.rate = rate
        self.capacity = capacity
        self.queue = []
        self.total_allowed = 0
        self.total_rejected = 0
        self.last_drain = time.time()

    def add(self, item="packet"):
        # Drain first
        self._drain()
        if len(self.queue) < self.capacity:
            self.queue.append((item, time.time()))
            self.total_allowed += 1
            return True
        self.total_rejected += 1
        return False

    def _drain(self):
        now = time.time()
        elapsed = now - self.last_drain
        drain_count = int(elapsed * self.rate)
        if drain_count > 0:
            self.queue = self.queue[drain_count:]
            self.last_drain = now


def demo_rate_limiter():
    """Demonstrate token bucket and leaky bucket rate limiters."""
    print("\n" + "=" * 70)
    print("DEMO 4: Token Bucket Rate Limiter (Order Throttling)")
    print("=" * 70)

    # Token bucket: 10 orders/sec, burst up to 25
    tb = TokenBucket(rate=10, capacity=25)

    print(f"\n  Token Bucket Configuration:")
    print(f"    Sustained rate: {tb.rate} orders/sec")
    print(f"    Burst capacity: {tb.capacity} orders")

    # Simulate bursty order flow
    print(f"\n  [1] Burst of 30 orders at once:")
    print(f"  {'-' * 50}")
    results = []
    for i in range(30):
        ok = tb.consume()
        results.append("OK" if ok else "REJECTED")
        if i < 10 or i >= 25:
            print(f"    Order #{i+1:2d}: {results[-1]:<10} (tokens: {tb.tokens:.1f})")
        elif i == 10:
            print(f"    ... (orders 11-25) ...")

    allowed = results.count("OK")
    rejected = results.count("REJECTED")
    print(f"\n    Result: {allowed} allowed, {rejected} rejected")
    print(f"    First {tb.capacity} orders allowed (burst capacity), rest rejected")

    # Wait for tokens to refill, then send more
    print(f"\n  [2] After waiting 1 second (refills {tb.rate} tokens):")
    print(f"  {'-' * 50}")
    time.sleep(0.1)  # simulate short wait (scaled down for demo)
    tb.tokens = min(tb.capacity, tb.tokens + tb.rate * 1.0)  # simulate 1 sec
    status = tb.status()
    print(f"    Tokens available: {status['tokens']}")
    for i in range(12):
        ok = tb.consume()
        print(f"    Order #{i+1:2d}: {'OK' if ok else 'REJECTED':<10} (tokens: {tb.tokens:.1f})")

    # Compare with leaky bucket
    print(f"\n  [3] Token Bucket vs Leaky Bucket Comparison:")
    print(f"  {'-' * 50}")

    tb2 = TokenBucket(rate=5, capacity=10)
    lb = LeakyBucket(rate=5, capacity=10)

    print(f"  {'Attempt':<10} {'Token Bucket':<15} {'Leaky Bucket':<15}")
    print(f"  {'-'*10} {'-'*15} {'-'*15}")
    for i in range(15):
        tb_ok = tb2.consume()
        lb_ok = lb.add(f"order_{i}")
        print(f"  {i+1:<10} {'ALLOW' if tb_ok else 'REJECT':<15} "
              f"{'ALLOW' if lb_ok else 'REJECT':<15}")

    print(f"\n  Token Bucket allows burst up to capacity, then rate-limits.")
    print(f"  Leaky Bucket smooths output but also allows up to queue size.")
    print(f"\n  HFT Usage: Exchanges typically use token bucket with params like:")
    print(f"    - CME: 50 msgs/sec sustained, burst of 200")
    print(f"    - NYSE: configurable per session type")
    print(f"    - Exceeding limits triggers session disconnect or throttling")


# =============================================================================
# DEMO 5: Firewall Rule Matching Engine
# =============================================================================

class FirewallRuleEngine:
    """
    Simulates a firewall rule matching engine with performance metrics.
    Demonstrates the impact of rule ordering on processing time.
    """

    def __init__(self):
        self.rules = []
        self.default_action = Action.DROP
        self.match_stats = defaultdict(int)
        self.total_comparisons = 0

    def add_rule(self, rule):
        self.rules.append(rule)

    def _ip_matches(self, packet_ip, rule_ip):
        if rule_ip == "any":
            return True
        if "/" in rule_ip:
            net, prefix_len = rule_ip.split("/")
            prefix_len = int(prefix_len)
            net_parts = [int(x) for x in net.split(".")]
            ip_parts = [int(x) for x in packet_ip.split(".")]
            net_int = sum(p << (24 - 8*i) for i, p in enumerate(net_parts))
            ip_int = sum(p << (24 - 8*i) for i, p in enumerate(ip_parts))
            mask = ((1 << 32) - 1) << (32 - prefix_len)
            return (net_int & mask) == (ip_int & mask)
        return packet_ip == rule_ip

    def process(self, packet):
        comparisons = 0
        for rule in self.rules:
            comparisons += 1
            match = True
            if rule.protocol != Protocol.ANY and rule.protocol != packet.protocol:
                match = False
            elif not self._ip_matches(packet.src_ip, rule.src_ip):
                match = False
            elif not self._ip_matches(packet.dst_ip, rule.dst_ip):
                match = False
            elif rule.dst_port != 0 and rule.dst_port != packet.dst_port:
                match = False

            if match:
                rule.hit_count += 1
                self.match_stats[rule.rule_id] += 1
                self.total_comparisons += comparisons
                return rule.action, rule.rule_id, comparisons

        self.total_comparisons += comparisons
        return self.default_action, -1, comparisons


def demo_rule_engine():
    """Demonstrate firewall rule matching and ordering impact."""
    print("\n" + "=" * 70)
    print("DEMO 5: Firewall Rule Matching Engine & Ordering Impact")
    print("=" * 70)

    # Build a realistic rule set
    engine = FirewallRuleEngine()
    rules_config = [
        (1, "any", "any", 0, 0, Protocol.ICMP, Action.DROP, "Block ICMP"),
        (2, "10.0.0.0/8", "any", 0, 22, Protocol.TCP, Action.ALLOW, "SSH from internal"),
        (3, "any", "any", 0, 443, Protocol.TCP, Action.ALLOW, "Allow HTTPS"),
        (4, "192.168.1.0/24", "10.0.0.0/8", 0, 9092, Protocol.TCP, Action.ALLOW, "Kafka trading"),
        (5, "any", "any", 0, 80, Protocol.TCP, Action.ALLOW, "Allow HTTP"),
        (6, "172.16.0.0/12", "10.0.0.0/8", 0, 5432, Protocol.TCP, Action.ALLOW, "Postgres internal"),
        (7, "any", "any", 0, 53, Protocol.UDP, Action.ALLOW, "Allow DNS"),
        (8, "10.0.0.0/8", "any", 0, 123, Protocol.UDP, Action.ALLOW, "NTP internal"),
        (9, "any", "any", 0, 8443, Protocol.TCP, Action.ALLOW, "HTTPS alt"),
        (10, "10.10.0.0/16", "10.20.0.0/16", 0, 0, Protocol.ANY, Action.ALLOW, "DC1 to DC2"),
    ]

    for rid, src, dst, sp, dp, proto, act, desc in rules_config:
        engine.add_rule(FirewallRule(rid, src, dst, sp, dp, proto, act, desc))

    # Generate traffic mix (80% HTTPS, which matches rule 3)
    traffic = []
    for _ in range(100):
        r = random.random()
        if r < 0.60:
            traffic.append(Packet(f"10.0.0.{random.randint(1,254)}", "203.0.113.1",
                                  random.randint(1024,65535), 443, Protocol.TCP))
        elif r < 0.75:
            traffic.append(Packet(f"10.0.0.{random.randint(1,254)}", "8.8.8.8",
                                  random.randint(1024,65535), 53, Protocol.UDP))
        elif r < 0.85:
            traffic.append(Packet(f"192.168.1.{random.randint(1,254)}", "10.0.0.20",
                                  random.randint(1024,65535), 9092, Protocol.TCP))
        elif r < 0.95:
            traffic.append(Packet(f"10.0.0.{random.randint(1,254)}", "10.0.0.5",
                                  random.randint(1024,65535), 80, Protocol.TCP))
        else:
            traffic.append(Packet("8.8.8.8", "10.0.0.5", 0, 0, Protocol.ICMP))

    # Process traffic
    print(f"\n  [1] Processing {len(traffic)} packets through {len(engine.rules)} rules:")
    print(f"  {'-' * 60}")
    for pkt in traffic:
        engine.process(pkt)

    avg_comparisons = engine.total_comparisons / len(traffic)
    print(f"  Total rule comparisons: {engine.total_comparisons}")
    print(f"  Average comparisons per packet: {avg_comparisons:.2f}")
    print(f"  At ~100ns per comparison: {avg_comparisons * 100:.0f}ns avg processing time")

    print(f"\n  Rule Hit Distribution:")
    print(f"  {'Rule':<6} {'Hits':<8} {'Description':<25} {'Comparisons to Reach'}")
    print(f"  {'-'*6} {'-'*8} {'-'*25} {'-'*20}")
    for rule in engine.rules:
        if rule.hit_count > 0:
            print(f"  #{rule.rule_id:<5} {rule.hit_count:<8} {rule.description:<25} {rule.rule_id}")

    # Show optimization by reordering
    print(f"\n  [2] Optimization: Move most-hit rules to top:")
    print(f"  {'-' * 60}")
    optimized = FirewallRuleEngine()
    sorted_rules = sorted(rules_config, key=lambda r: -engine.match_stats.get(r[0], 0))
    for i, (rid, src, dst, sp, dp, proto, act, desc) in enumerate(sorted_rules, 1):
        optimized.add_rule(FirewallRule(i, src, dst, sp, dp, proto, act, desc + f" (was #{rid})"))

    for pkt in traffic:
        optimized.process(pkt)

    opt_avg = optimized.total_comparisons / len(traffic)
    improvement = (1 - opt_avg / avg_comparisons) * 100

    print(f"  Before optimization: {avg_comparisons:.2f} avg comparisons/packet")
    print(f"  After optimization:  {opt_avg:.2f} avg comparisons/packet")
    print(f"  Improvement: {improvement:.1f}% fewer comparisons")
    print(f"  Latency saved: ~{(avg_comparisons - opt_avg) * 100:.0f}ns per packet")
    print(f"\n  HFT Note: For ultra-low-latency paths, FPGA-based firewalls use")
    print(f"  TCAM (Ternary Content-Addressable Memory) for O(1) rule matching,")
    print(f"  eliminating the linear scan entirely. Processing time: ~5-10ns.")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
KEY TAKEAWAYS FOR HFT FIREWALL ARCHITECTURE
================================================================================

1. Stateless vs Stateful: Stateless filters are faster but cannot track
   connections. Stateful inspection adds ~1-5us but provides much stronger
   security. HFT systems use stateful firewalls on management paths and
   minimal/no filtering on trading paths.

2. Conntrack Tuning: Default conntrack table size (65536) is insufficient
   for high-connection-count environments. Use NOTRACK for trusted trading
   traffic to bypass conntrack overhead entirely.

3. NAT Latency: Software NAT adds 2-5us per packet for table lookup and
   header rewrite. Trading paths should use direct routed connectivity.
   NAT also breaks multicast, which is essential for market data.

4. Rate Limiting: Token bucket is preferred for order throttling (allows
   bursts). Exchanges enforce rate limits per session; exceeding them causes
   disconnection. Implement client-side rate limiting as a safety net.

5. Rule Ordering: Linear rule scanning is O(N). Move high-traffic rules
   to the top. For HFT, use TCAM-based hardware firewalls for O(1) lookup
   with sub-10ns processing time.

6. L7 Firewalls: Deep packet inspection adds 10-100+us latency. Never
   place L7 firewalls on the trading critical path. Use application-level
   risk checks instead.

7. Default DENY: Always use default-deny policy. Explicitly whitelist
   trading traffic, market data feeds, and management access.
================================================================================
"""


def main():
    print(__doc__)
    demo_stateless_filter()
    demo_stateful_firewall()
    demo_nat_table()
    demo_rate_limiter()
    demo_rule_engine()
    print(KEY_TAKEAWAYS)


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - iptables(8) — Linux man page: netfilter stateless/stateful
#   packet-filter rule syntax and chains —
#   https://man7.org/linux/man-pages/man8/iptables.8.html
# - RFC 2663 — IP Network Address Translator (NAT) Terminology and
#   Considerations —
#   https://www.rfc-editor.org/rfc/rfc2663
# - RFC 3022 — Traditional IP NAT (NAPT) — how the NAT table maps
#   ports —
#   https://www.rfc-editor.org/rfc/rfc3022
# =============================================================================
