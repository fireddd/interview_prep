"""
Exercise -- Day 62: Firewalls & ACLs
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_62.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the fundamental difference between stateless packet filtering
    and stateful inspection in a firewall?

    A) Stateless firewalls are faster because they run on dedicated hardware
    B) Stateful inspection tracks the state of network connections (e.g.,
       NEW, ESTABLISHED, RELATED) in a conntrack table, allowing return
       traffic for established connections automatically, whereas stateless
       filtering evaluates each packet independently against header-only rules
    C) Stateless firewalls can inspect application-layer content but
       stateful firewalls cannot
    D) Stateful firewalls only work with TCP, not UDP or ICMP

Q2: In a Linux netfilter/iptables firewall, which chain processes packets
    destined for the local machine (not being forwarded)?

    A) FORWARD
    B) OUTPUT
    C) INPUT
    D) PREROUTING

Q3: Why is ACL rule ordering critical, and what is the recommended
    approach for security-focused configurations?

    A) Order does not matter because all rules are evaluated and the most
       restrictive one wins
    B) Rules are evaluated top-to-bottom with first-match-wins semantics,
       so more specific deny rules should be placed before broader allow
       rules to prevent unintended access
    C) Allow rules must always come before deny rules per the RFC standard
    D) Rules are evaluated in reverse order, so the last rule takes priority

Q4: A stateful firewall's conntrack table can hold a finite number of
    entries (default ~65536 on Linux). What happens when it is exhausted?

    A) The firewall silently switches to stateless mode
    B) New connections are dropped because the firewall cannot create
       tracking entries, causing legitimate traffic to be rejected even
       if rules would normally permit it
    C) The oldest entries are automatically evicted with no impact
    D) The firewall restarts its network stack to clear the table

Q5: In an HFT environment, why might trading traffic bypass the
    conntrack subsystem entirely using the raw table?

    A) Conntrack is incompatible with UDP multicast used for market data
    B) Conntrack per-packet lookup overhead adds measurable latency, and
       trusted internal trading traffic on dedicated links does not need
       connection-state tracking, so skipping it reduces processing time
    C) The raw table encrypts packets for additional security
    D) Conntrack cannot handle packets larger than 1500 bytes

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: B -- Stateless firewalls treat each packet in isolation, checking only
    header fields (IP addresses, ports, protocol, TCP flags) against a
    rule list. They cannot distinguish a legitimate reply from an
    unsolicited inbound packet. Stateful firewalls maintain a connection
    tracking (conntrack) table that records active sessions, so return
    traffic for an established outbound connection is automatically
    permitted without an explicit inbound rule.

Q2: C -- In netfilter, packets destined for the local host traverse the
    INPUT chain. FORWARD handles routed traffic, OUTPUT handles locally
    generated outbound packets, and PREROUTING runs before routing
    decisions (typically used for DNAT).

Q3: B -- ACLs and iptables rules use first-match-wins evaluation. If a
    broad "allow all" rule appears before a specific "deny" rule, the
    deny rule never triggers. Security best practice places the most
    specific deny rules first, then progressively broader allow rules,
    ending with a default-deny policy.

Q4: B -- When the conntrack table is full, the kernel cannot allocate
    entries for new connections. Packets belonging to new flows are
    dropped even if the firewall rules would permit them. This is a
    known denial-of-service vector. Mitigation includes increasing
    nf_conntrack_max, reducing timeouts, and using the raw table to
    bypass conntrack for high-volume trusted traffic.

Q5: B -- Each packet passing through conntrack incurs a hash-table
    lookup and potential entry creation. For latency-sensitive trading
    traffic on physically isolated, trusted networks, this overhead is
    unnecessary. The iptables raw table with NOTRACK target tells
    netfilter to skip connection tracking for matched packets, reducing
    per-packet processing latency by several microseconds.
"""

import ipaddress
import time
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Stateless Packet Filter
# ============================================================================
# Implement a stateless packet filter that evaluates packets against an
# ordered rule list. Each rule specifies match criteria and an action
# (ALLOW or DENY). First matching rule wins; default policy applies if
# no rule matches.

def create_packet(src_ip: str, dst_ip: str, protocol: str,
                  src_port: int = 0, dst_port: int = 0,
                  tcp_flags: list = None) -> dict:
    """
    Create a packet representation for the filter.

    Return a dict with all the arguments as keys.
    tcp_flags defaults to an empty list if None.
    """
    # TODO: Implement this function
    pass


def create_rule(rule_id: int, action: str,
                src_ip: str = "any", dst_ip: str = "any",
                protocol: str = "any",
                src_port: int = 0, dst_port: int = 0,
                description: str = "") -> dict:
    """
    Create a firewall rule.

    action must be "ALLOW" or "DENY".
    src_ip and dst_ip can be:
        - "any" (match all)
        - A specific IP like "10.0.0.1"
        - A CIDR network like "10.0.0.0/24"
    Ports of 0 mean "any port".
    protocol of "any" matches all protocols.

    Return a dict with all the arguments as keys.
    """
    # TODO: Implement this function
    pass


def evaluate_packet(packet: dict, rules: list,
                    default_policy: str = "DENY") -> dict:
    """
    Evaluate a packet against the rule list (first-match-wins).

    For each rule, check:
        1. Protocol matches (or rule protocol is "any")
        2. Source IP matches (or rule src_ip is "any")
        3. Destination IP matches (or rule dst_ip is "any")
        4. Source port matches (or rule src_port is 0)
        5. Destination port matches (or rule dst_port is 0)

    IP matching: if rule IP contains '/' treat as network, use
    ipaddress.ip_address(packet_ip) in ipaddress.ip_network(rule_ip).
    Otherwise, exact string match.

    Return:
        {"action": "ALLOW"/"DENY", "matched_rule": rule_id or None,
         "description": rule description or "default policy"}
    """
    # TODO: Implement this function
    pass


def test_exercise_1():
    rules = [
        create_rule(1, "DENY", dst_port=22, protocol="tcp",
                    description="Block SSH"),
        create_rule(2, "ALLOW", src_ip="10.0.0.0/24", dst_ip="10.0.1.0/24",
                    protocol="tcp", dst_port=443,
                    description="Allow HTTPS from trading LAN"),
        create_rule(3, "DENY", src_ip="192.168.0.0/16",
                    description="Block RFC1918 from external"),
        create_rule(4, "ALLOW", protocol="udp", dst_port=53,
                    description="Allow DNS"),
    ]

    # SSH blocked
    pkt_ssh = create_packet("10.0.0.5", "10.0.1.10", "tcp",
                            src_port=54321, dst_port=22)
    result = evaluate_packet(pkt_ssh, rules)
    assert result is not None
    assert result["action"] == "DENY"
    assert result["matched_rule"] == 1

    # HTTPS from trading LAN allowed
    pkt_https = create_packet("10.0.0.5", "10.0.1.10", "tcp",
                              src_port=54321, dst_port=443)
    result = evaluate_packet(pkt_https, rules)
    assert result["action"] == "ALLOW"
    assert result["matched_rule"] == 2

    # RFC1918 external blocked
    pkt_ext = create_packet("192.168.1.100", "8.8.8.8", "tcp",
                            src_port=12345, dst_port=80)
    result = evaluate_packet(pkt_ext, rules)
    assert result["action"] == "DENY"
    assert result["matched_rule"] == 3

    # DNS allowed
    pkt_dns = create_packet("172.16.0.5", "8.8.8.8", "udp",
                            src_port=33333, dst_port=53)
    result = evaluate_packet(pkt_dns, rules)
    assert result["action"] == "ALLOW"
    assert result["matched_rule"] == 4

    # No rule matches -- default deny
    pkt_other = create_packet("1.2.3.4", "5.6.7.8", "tcp",
                              src_port=1111, dst_port=9999)
    result = evaluate_packet(pkt_other, rules, default_policy="DENY")
    assert result["action"] == "DENY"
    assert result["matched_rule"] is None

    print("[PASS] Exercise 1: Stateless Packet Filter")


# ============================================================================
# Exercise 2: Stateful Connection Tracker (conntrack)
# ============================================================================
# Implement a simplified connection tracking table that classifies packets
# as NEW, ESTABLISHED, or INVALID, and enforces stateful rules.

class ConnTracker:
    """
    Simplified connection tracking table.

    Attributes:
        max_entries: maximum conntrack table size
        default_timeout: seconds before an idle entry expires
        table: dict mapping connection tuple -> entry dict
        stats: dict with counters for new, established, dropped, expired
    """

    def __init__(self, max_entries: int = 65536,
                 default_timeout: float = 300.0):
        """
        Initialize the connection tracker.

        Track: table (dict), stats (new, established, dropped, table_full,
        expired), max_entries, default_timeout.
        """
        # TODO: Implement this function
        pass

    def process_packet(self, src_ip: str, dst_ip: str,
                       src_port: int, dst_port: int,
                       protocol: str, timestamp: float = None) -> dict:
        """
        Process a packet through connection tracking.

        Connection tuple: (min(src,dst), max(src,dst), min(port), max(port),
                          protocol) -- bidirectional key.

        Steps:
        1. Expire stale entries (where timestamp - last_seen > default_timeout)
        2. Look up the connection tuple in the table
        3. If found: mark as ESTABLISHED, update last_seen
           Return {"state": "ESTABLISHED", "conn_tuple": tuple}
        4. If not found and table is full:
           Return {"state": "DROPPED", "reason": "conntrack table full"}
        5. If not found and table has room: create NEW entry
           Return {"state": "NEW", "conn_tuple": tuple}

        Always update stats.
        """
        # TODO: Implement this function
        pass

    def get_table_stats(self) -> dict:
        """
        Return a dict: current_entries, max_entries, utilization_pct,
        stats (the counters dict).
        """
        # TODO: Implement this function
        pass


def test_exercise_2():
    ct = ConnTracker(max_entries=4, default_timeout=10.0)
    ts = 1000.0

    # First packet: NEW
    result = ct.process_packet("10.0.0.1", "10.0.1.1", 40000, 80,
                               "tcp", timestamp=ts)
    assert result is not None
    assert result["state"] == "NEW"

    # Reply packet: ESTABLISHED
    result = ct.process_packet("10.0.1.1", "10.0.0.1", 80, 40000,
                               "tcp", timestamp=ts + 0.001)
    assert result["state"] == "ESTABLISHED"

    # Fill up the table
    ct.process_packet("10.0.0.2", "10.0.1.2", 40001, 443,
                      "tcp", timestamp=ts + 0.1)
    ct.process_packet("10.0.0.3", "10.0.1.3", 40002, 8080,
                      "tcp", timestamp=ts + 0.2)
    ct.process_packet("10.0.0.4", "10.0.1.4", 40003, 3000,
                      "tcp", timestamp=ts + 0.3)

    # Table full -- new connection dropped
    result = ct.process_packet("10.0.0.5", "10.0.1.5", 40004, 9090,
                               "tcp", timestamp=ts + 0.4)
    assert result["state"] == "DROPPED"

    stats = ct.get_table_stats()
    assert stats["current_entries"] == 4
    assert stats["utilization_pct"] == 100.0
    assert stats["stats"]["table_full"] >= 1

    # After timeout, entries expire and new connections work
    result = ct.process_packet("10.0.0.5", "10.0.1.5", 40004, 9090,
                               "tcp", timestamp=ts + 20.0)
    assert result["state"] == "NEW", "After timeout, old entries should expire"

    print("[PASS] Exercise 2: Stateful Connection Tracker")


# ============================================================================
# Exercise 3: NAT Translation Table
# ============================================================================
# Implement a NAT (Network Address Translation) table that performs SNAT
# (source NAT) for outbound traffic and reverse translation for inbound
# replies.

def create_nat_table(public_ip: str, port_range_start: int = 10000,
                     port_range_end: int = 60000) -> dict:
    """
    Create a NAT translation table.

    Return a dict:
        "public_ip": the external/public IP
        "port_range_start": first assignable port
        "port_range_end": last assignable port
        "next_port": port_range_start (next port to assign)
        "outbound_map": {} -- maps (internal_ip, internal_port, protocol)
                              -> {"public_port": int, "dst_ip": str,
                                  "dst_port": int, "timestamp": float}
        "inbound_map": {} -- maps (public_port, protocol)
                              -> {"internal_ip": str, "internal_port": int}
        "translations": 0 -- count of active translations
    """
    # TODO: Implement this function
    pass


def snat_translate(nat_table: dict, internal_ip: str, internal_port: int,
                   dst_ip: str, dst_port: int, protocol: str) -> dict:
    """
    Perform Source NAT on an outbound packet.

    If a mapping already exists for (internal_ip, internal_port, protocol),
    reuse it. Otherwise, allocate the next available port from the range.

    Update both outbound_map and inbound_map.

    Return the translated packet:
        {"src_ip": public_ip, "src_port": allocated_port,
         "dst_ip": dst_ip, "dst_port": dst_port,
         "protocol": protocol, "nat_type": "SNAT"}

    If port range exhausted, return:
        {"error": "NAT port range exhausted"}
    """
    # TODO: Implement this function
    pass


def reverse_translate(nat_table: dict, public_port: int,
                      src_ip: str, src_port: int,
                      protocol: str) -> dict:
    """
    Reverse-translate an inbound reply packet.

    Look up (public_port, protocol) in inbound_map to find the original
    internal IP and port.

    Return the de-NATted packet:
        {"src_ip": src_ip, "src_port": src_port,
         "dst_ip": internal_ip, "dst_port": internal_port,
         "protocol": protocol, "nat_type": "REVERSE_SNAT"}

    If no mapping found:
        {"error": "no NAT mapping for this port"}
    """
    # TODO: Implement this function
    pass


def test_exercise_3():
    nat = create_nat_table("203.0.113.1", port_range_start=10000,
                           port_range_end=10005)
    assert nat is not None, "create_nat_table returned None"
    assert nat["public_ip"] == "203.0.113.1"

    # Outbound SNAT
    result = snat_translate(nat, "192.168.1.10", 54321,
                            "8.8.8.8", 53, "udp")
    assert result is not None
    assert result["src_ip"] == "203.0.113.1"
    assert result["src_port"] == 10000
    assert result["nat_type"] == "SNAT"

    # Same internal source reuses port
    result2 = snat_translate(nat, "192.168.1.10", 54321,
                             "8.8.8.8", 53, "udp")
    assert result2["src_port"] == 10000, "Should reuse existing mapping"

    # Different internal source gets new port
    result3 = snat_translate(nat, "192.168.1.20", 54322,
                             "1.1.1.1", 443, "tcp")
    assert result3["src_port"] == 10001

    # Reverse translation
    rev = reverse_translate(nat, 10000, "8.8.8.8", 53, "udp")
    assert rev is not None
    assert rev["dst_ip"] == "192.168.1.10"
    assert rev["dst_port"] == 54321

    # Unknown port
    rev_bad = reverse_translate(nat, 59999, "8.8.8.8", 53, "udp")
    assert "error" in rev_bad

    # Exhaust port range
    for i in range(4):  # Already used 10000, 10001; range ends at 10005
        snat_translate(nat, f"10.0.0.{i}", 30000 + i,
                       "8.8.8.8", 80, "tcp")

    exhausted = snat_translate(nat, "10.0.0.99", 40000,
                               "8.8.8.8", 80, "tcp")
    assert "error" in exhausted, "Should be exhausted"

    print("[PASS] Exercise 3: NAT Translation Table")


# ============================================================================
# Exercise 4: Linux Netfilter Chain Simulator
# ============================================================================
# Simulate the five netfilter chains and how a packet traverses them based
# on whether it is locally destined, locally generated, or forwarded.

def classify_packet_path(packet: dict, local_ips: list) -> list:
    """
    Determine which netfilter chains a packet traverses.

    packet has keys: src_ip, dst_ip, protocol, src_port, dst_port

    Rules:
    - If dst_ip is in local_ips: packet is incoming to this host
      Path: ["PREROUTING", "INPUT"]

    - If src_ip is in local_ips and dst_ip is NOT in local_ips:
      packet is locally generated outbound
      Path: ["OUTPUT", "POSTROUTING"]

    - If neither src_ip nor dst_ip is in local_ips: packet is being
      forwarded (routed through this host)
      Path: ["PREROUTING", "FORWARD", "POSTROUTING"]

    - If both src_ip and dst_ip are in local_ips: loopback
      Path: ["OUTPUT", "INPUT"]

    Return the list of chain names in traversal order.
    """
    # TODO: Implement this function
    pass


def simulate_netfilter(packet: dict, local_ips: list,
                       chain_rules: dict) -> dict:
    """
    Simulate packet processing through netfilter chains.

    chain_rules is a dict mapping chain name -> list of rules.
    Each rule is a dict: {"match": callable(packet) -> bool,
                          "action": "ACCEPT"/"DROP"/"SNAT"/"DNAT",
                          "description": str, ...}
    For SNAT rules, include "new_src_ip".
    For DNAT rules, include "new_dst_ip".

    Process:
    1. Determine the chain path using classify_packet_path
    2. For each chain in the path, evaluate rules (first-match-wins)
       - DROP: stop processing, return dropped result
       - ACCEPT: continue to next chain
       - SNAT/DNAT: modify packet, continue to next chain
    3. If no rule matches in a chain, ACCEPT by default

    Return:
        {"final_action": "ACCEPT"/"DROP",
         "chains_traversed": [chain names visited],
         "matched_rules": [list of (chain, rule_description) tuples],
         "packet": final (possibly modified) packet dict}
    """
    # TODO: Implement this function
    pass


def test_exercise_4():
    local_ips = ["10.0.0.1", "127.0.0.1"]

    # Incoming packet to local host
    pkt_in = {"src_ip": "8.8.8.8", "dst_ip": "10.0.0.1",
              "protocol": "tcp", "src_port": 80, "dst_port": 54321}
    path = classify_packet_path(pkt_in, local_ips)
    assert path == ["PREROUTING", "INPUT"]

    # Outbound packet from local host
    pkt_out = {"src_ip": "10.0.0.1", "dst_ip": "8.8.8.8",
               "protocol": "tcp", "src_port": 54321, "dst_port": 80}
    path = classify_packet_path(pkt_out, local_ips)
    assert path == ["OUTPUT", "POSTROUTING"]

    # Forwarded packet
    pkt_fwd = {"src_ip": "192.168.1.5", "dst_ip": "8.8.8.8",
               "protocol": "udp", "src_port": 33333, "dst_port": 53}
    path = classify_packet_path(pkt_fwd, local_ips)
    assert path == ["PREROUTING", "FORWARD", "POSTROUTING"]

    # Loopback
    pkt_lo = {"src_ip": "127.0.0.1", "dst_ip": "127.0.0.1",
              "protocol": "tcp", "src_port": 12345, "dst_port": 80}
    path = classify_packet_path(pkt_lo, local_ips)
    assert path == ["OUTPUT", "INPUT"]

    # Simulate with chain rules
    chain_rules = {
        "INPUT": [
            {"match": lambda p: p["dst_port"] == 22,
             "action": "DROP", "description": "Block SSH"},
            {"match": lambda p: p["protocol"] == "tcp",
             "action": "ACCEPT", "description": "Allow TCP"},
        ],
        "FORWARD": [
            {"match": lambda p: True,
             "action": "ACCEPT", "description": "Allow all forwarding"},
        ],
        "PREROUTING": [],
        "OUTPUT": [],
        "POSTROUTING": [
            {"match": lambda p: p["src_ip"] in local_ips,
             "action": "SNAT", "new_src_ip": "203.0.113.1",
             "description": "Masquerade outbound"},
        ],
    }

    # Incoming TCP to port 80 -- accepted
    result = simulate_netfilter(
        {"src_ip": "8.8.8.8", "dst_ip": "10.0.0.1",
         "protocol": "tcp", "src_port": 80, "dst_port": 54321},
        local_ips, chain_rules)
    assert result is not None
    assert result["final_action"] == "ACCEPT"

    # Incoming SSH -- dropped
    result_ssh = simulate_netfilter(
        {"src_ip": "8.8.8.8", "dst_ip": "10.0.0.1",
         "protocol": "tcp", "src_port": 54321, "dst_port": 22},
        local_ips, chain_rules)
    assert result_ssh["final_action"] == "DROP"

    # Outbound with SNAT
    result_out = simulate_netfilter(
        {"src_ip": "10.0.0.1", "dst_ip": "8.8.8.8",
         "protocol": "tcp", "src_port": 54321, "dst_port": 443},
        local_ips, chain_rules)
    assert result_out["final_action"] == "ACCEPT"
    assert result_out["packet"]["src_ip"] == "203.0.113.1"

    print("[PASS] Exercise 4: Linux Netfilter Chain Simulator")


# ============================================================================
# Exercise 5: Conntrack Table Exhaustion Analyzer
# ============================================================================
# Analyze connection tracking memory usage and predict when the table
# will be exhausted under various traffic loads.

def analyze_conntrack_capacity(
    max_entries: int,
    bytes_per_entry: int = 300,
    current_entries: int = 0,
) -> dict:
    """
    Analyze conntrack table capacity.

    Return:
        "max_entries": max_entries
        "bytes_per_entry": bytes_per_entry
        "total_memory_bytes": max_entries * bytes_per_entry
        "total_memory_mb": above / (1024*1024), rounded to 2 decimals
        "current_entries": current_entries
        "available_entries": max_entries - current_entries
        "utilization_pct": (current / max) * 100, rounded to 2 decimals
    """
    # TODO: Implement this function
    pass


def predict_exhaustion(
    max_entries: int,
    current_entries: int,
    new_connections_per_second: float,
    connection_timeout_seconds: float,
) -> dict:
    """
    Predict whether the conntrack table will be exhausted.

    At steady state, active entries = new_connections_per_second *
    connection_timeout_seconds (Little's law).

    Return:
        "steady_state_entries": int (rounded up)
        "will_exhaust": bool (steady_state > max_entries)
        "headroom_entries": max_entries - steady_state (can be negative)
        "headroom_pct": (headroom / max_entries) * 100
        "seconds_to_full": how many seconds from current_entries to
            max_entries at the new_connections_per_second rate, assuming
            no expiry. If already full, 0. Float rounded to 2 decimals.
        "recommended_max": int, steady_state * 1.5 rounded up
    """
    # TODO: Implement this function
    pass


def test_exercise_5():
    # Basic capacity
    cap = analyze_conntrack_capacity(65536, bytes_per_entry=300,
                                     current_entries=30000)
    assert cap is not None, "analyze_conntrack_capacity returned None"
    assert cap["max_entries"] == 65536
    assert cap["total_memory_bytes"] == 65536 * 300
    assert cap["available_entries"] == 35536
    assert 45.0 < cap["utilization_pct"] < 46.0

    # Exhaustion prediction -- safe scenario
    pred = predict_exhaustion(
        max_entries=65536,
        current_entries=0,
        new_connections_per_second=100.0,
        connection_timeout_seconds=120.0,
    )
    assert pred is not None, "predict_exhaustion returned None"
    assert pred["steady_state_entries"] == 12000
    assert pred["will_exhaust"] is False
    assert pred["headroom_entries"] > 0

    # Exhaustion prediction -- overloaded
    pred_bad = predict_exhaustion(
        max_entries=65536,
        current_entries=50000,
        new_connections_per_second=2000.0,
        connection_timeout_seconds=120.0,
    )
    assert pred_bad["will_exhaust"] is True
    assert pred_bad["headroom_entries"] < 0
    assert pred_bad["seconds_to_full"] >= 0

    print("[PASS] Exercise 5: Conntrack Table Exhaustion Analyzer")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _solution_create_packet(src_ip: str, dst_ip: str, protocol: str,
                            src_port: int = 0, dst_port: int = 0,
                            tcp_flags: list = None) -> dict:
    return {
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "protocol": protocol,
        "src_port": src_port,
        "dst_port": dst_port,
        "tcp_flags": tcp_flags if tcp_flags is not None else [],
    }


def _solution_create_rule(rule_id: int, action: str,
                          src_ip: str = "any", dst_ip: str = "any",
                          protocol: str = "any",
                          src_port: int = 0, dst_port: int = 0,
                          description: str = "") -> dict:
    return {
        "rule_id": rule_id,
        "action": action,
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "protocol": protocol,
        "src_port": src_port,
        "dst_port": dst_port,
        "description": description,
    }


def _ip_matches(packet_ip: str, rule_ip: str) -> bool:
    if rule_ip == "any":
        return True
    if "/" in rule_ip:
        return (ipaddress.ip_address(packet_ip)
                in ipaddress.ip_network(rule_ip, strict=False))
    return packet_ip == rule_ip


def _solution_evaluate_packet(packet: dict, rules: list,
                              default_policy: str = "DENY") -> dict:
    for rule in rules:
        if rule["protocol"] != "any" and rule["protocol"] != packet["protocol"]:
            continue
        if not _ip_matches(packet["src_ip"], rule["src_ip"]):
            continue
        if not _ip_matches(packet["dst_ip"], rule["dst_ip"]):
            continue
        if rule["src_port"] != 0 and rule["src_port"] != packet["src_port"]:
            continue
        if rule["dst_port"] != 0 and rule["dst_port"] != packet["dst_port"]:
            continue
        return {
            "action": rule["action"],
            "matched_rule": rule["rule_id"],
            "description": rule["description"],
        }
    return {
        "action": default_policy,
        "matched_rule": None,
        "description": "default policy",
    }


class _SolutionConnTracker:
    def __init__(self, max_entries: int = 65536,
                 default_timeout: float = 300.0):
        self.max_entries = max_entries
        self.default_timeout = default_timeout
        self.table = {}
        self.stats = {
            "new": 0,
            "established": 0,
            "dropped": 0,
            "table_full": 0,
            "expired": 0,
        }

    def process_packet(self, src_ip: str, dst_ip: str,
                       src_port: int, dst_port: int,
                       protocol: str, timestamp: float = None) -> dict:
        if timestamp is None:
            timestamp = time.time()

        # Expire stale entries
        stale = [k for k, v in self.table.items()
                 if timestamp - v["last_seen"] > self.default_timeout]
        for k in stale:
            del self.table[k]
            self.stats["expired"] += 1

        # Bidirectional tuple
        ips = tuple(sorted([src_ip, dst_ip]))
        ports = tuple(sorted([src_port, dst_port]))
        conn_tuple = (ips[0], ips[1], ports[0], ports[1], protocol)

        if conn_tuple in self.table:
            self.table[conn_tuple]["last_seen"] = timestamp
            self.table[conn_tuple]["state"] = "ESTABLISHED"
            self.stats["established"] += 1
            return {"state": "ESTABLISHED", "conn_tuple": conn_tuple}

        if len(self.table) >= self.max_entries:
            self.stats["dropped"] += 1
            self.stats["table_full"] += 1
            return {"state": "DROPPED", "reason": "conntrack table full"}

        self.table[conn_tuple] = {
            "state": "NEW",
            "first_seen": timestamp,
            "last_seen": timestamp,
        }
        self.stats["new"] += 1
        return {"state": "NEW", "conn_tuple": conn_tuple}

    def get_table_stats(self) -> dict:
        current = len(self.table)
        return {
            "current_entries": current,
            "max_entries": self.max_entries,
            "utilization_pct": (current / self.max_entries) * 100
                               if self.max_entries > 0 else 0.0,
            "stats": dict(self.stats),
        }


def _solution_create_nat_table(public_ip: str, port_range_start: int = 10000,
                               port_range_end: int = 60000) -> dict:
    return {
        "public_ip": public_ip,
        "port_range_start": port_range_start,
        "port_range_end": port_range_end,
        "next_port": port_range_start,
        "outbound_map": {},
        "inbound_map": {},
        "translations": 0,
    }


def _solution_snat_translate(nat_table: dict, internal_ip: str,
                             internal_port: int, dst_ip: str,
                             dst_port: int, protocol: str) -> dict:
    key = (internal_ip, internal_port, protocol)
    if key in nat_table["outbound_map"]:
        entry = nat_table["outbound_map"][key]
        return {
            "src_ip": nat_table["public_ip"],
            "src_port": entry["public_port"],
            "dst_ip": dst_ip,
            "dst_port": dst_port,
            "protocol": protocol,
            "nat_type": "SNAT",
        }

    if nat_table["next_port"] > nat_table["port_range_end"]:
        return {"error": "NAT port range exhausted"}

    public_port = nat_table["next_port"]
    nat_table["next_port"] += 1
    nat_table["translations"] += 1

    nat_table["outbound_map"][key] = {
        "public_port": public_port,
        "dst_ip": dst_ip,
        "dst_port": dst_port,
        "timestamp": time.time(),
    }
    nat_table["inbound_map"][(public_port, protocol)] = {
        "internal_ip": internal_ip,
        "internal_port": internal_port,
    }

    return {
        "src_ip": nat_table["public_ip"],
        "src_port": public_port,
        "dst_ip": dst_ip,
        "dst_port": dst_port,
        "protocol": protocol,
        "nat_type": "SNAT",
    }


def _solution_reverse_translate(nat_table: dict, public_port: int,
                                src_ip: str, src_port: int,
                                protocol: str) -> dict:
    key = (public_port, protocol)
    if key not in nat_table["inbound_map"]:
        return {"error": "no NAT mapping for this port"}

    entry = nat_table["inbound_map"][key]
    return {
        "src_ip": src_ip,
        "src_port": src_port,
        "dst_ip": entry["internal_ip"],
        "dst_port": entry["internal_port"],
        "protocol": protocol,
        "nat_type": "REVERSE_SNAT",
    }


def _solution_classify_packet_path(packet: dict, local_ips: list) -> list:
    src_local = packet["src_ip"] in local_ips
    dst_local = packet["dst_ip"] in local_ips

    if src_local and dst_local:
        return ["OUTPUT", "INPUT"]
    if dst_local:
        return ["PREROUTING", "INPUT"]
    if src_local:
        return ["OUTPUT", "POSTROUTING"]
    return ["PREROUTING", "FORWARD", "POSTROUTING"]


def _solution_simulate_netfilter(packet: dict, local_ips: list,
                                 chain_rules: dict) -> dict:
    path = _solution_classify_packet_path(packet, local_ips)
    pkt = dict(packet)
    matched_rules = []
    chains_visited = []

    for chain in path:
        chains_visited.append(chain)
        rules = chain_rules.get(chain, [])
        matched = False
        for rule in rules:
            if rule["match"](pkt):
                matched = True
                action = rule["action"]
                matched_rules.append((chain, rule["description"]))

                if action == "DROP":
                    return {
                        "final_action": "DROP",
                        "chains_traversed": chains_visited,
                        "matched_rules": matched_rules,
                        "packet": pkt,
                    }
                elif action == "SNAT" and "new_src_ip" in rule:
                    pkt = dict(pkt)
                    pkt["src_ip"] = rule["new_src_ip"]
                elif action == "DNAT" and "new_dst_ip" in rule:
                    pkt = dict(pkt)
                    pkt["dst_ip"] = rule["new_dst_ip"]
                # ACCEPT: continue to next chain
                break

    return {
        "final_action": "ACCEPT",
        "chains_traversed": chains_visited,
        "matched_rules": matched_rules,
        "packet": pkt,
    }


def _solution_analyze_conntrack_capacity(
    max_entries: int,
    bytes_per_entry: int = 300,
    current_entries: int = 0,
) -> dict:
    total_bytes = max_entries * bytes_per_entry
    return {
        "max_entries": max_entries,
        "bytes_per_entry": bytes_per_entry,
        "total_memory_bytes": total_bytes,
        "total_memory_mb": round(total_bytes / (1024 * 1024), 2),
        "current_entries": current_entries,
        "available_entries": max_entries - current_entries,
        "utilization_pct": round((current_entries / max_entries) * 100, 2)
                           if max_entries > 0 else 0.0,
    }


def _solution_predict_exhaustion(
    max_entries: int,
    current_entries: int,
    new_connections_per_second: float,
    connection_timeout_seconds: float,
) -> dict:
    import math
    steady = math.ceil(new_connections_per_second * connection_timeout_seconds)
    headroom = max_entries - steady
    headroom_pct = (headroom / max_entries) * 100 if max_entries > 0 else 0.0

    remaining = max_entries - current_entries
    if remaining <= 0:
        seconds_to_full = 0.0
    elif new_connections_per_second > 0:
        seconds_to_full = round(remaining / new_connections_per_second, 2)
    else:
        seconds_to_full = float("inf")

    return {
        "steady_state_entries": steady,
        "will_exhaust": steady > max_entries,
        "headroom_entries": headroom,
        "headroom_pct": round(headroom_pct, 2),
        "seconds_to_full": seconds_to_full,
        "recommended_max": math.ceil(steady * 1.5),
    }


# ============================================================================
# Main -- run all tests
# ============================================================================

if __name__ == "__main__":
    # Swap in solutions so tests pass out of the box when run as a demo.
    # Students should implement the TODO functions above and remove this block.
    create_packet = _solution_create_packet
    create_rule = _solution_create_rule
    evaluate_packet = _solution_evaluate_packet
    ConnTracker = _SolutionConnTracker
    create_nat_table = _solution_create_nat_table
    snat_translate = _solution_snat_translate
    reverse_translate = _solution_reverse_translate
    classify_packet_path = _solution_classify_packet_path
    simulate_netfilter = _solution_simulate_netfilter
    analyze_conntrack_capacity = _solution_analyze_conntrack_capacity
    predict_exhaustion = _solution_predict_exhaustion

    print("=" * 60)
    print("  Day 62: Firewalls & ACLs")
    print("=" * 60)
    print()

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print()
    print("All exercises passed.")
