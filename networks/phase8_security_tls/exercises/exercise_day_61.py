"""
Exercise -- Day 61: Network Attacks
=====================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_61.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a SYN flood attack, what resource on the target server is being
    exhausted?

    A) CPU cycles spent encrypting responses
    B) The half-open connection queue (backlog) which stores state for
       connections that have received SYN but not yet completed the handshake
    C) Disk space used for logging incoming connections
    D) The ARP cache table on the server NIC

Q2: How do SYN cookies defend against SYN flood attacks?

    A) They encrypt all SYN packets so attackers cannot spoof source IPs
    B) They encode the connection state (MSS, timestamp, peer address hash)
       into the Initial Sequence Number, eliminating the need to store
       half-open state on the server
    C) They add a browser cookie that clients must echo back
    D) They rate-limit SYN packets to 100 per second per source IP

Q3: An attacker sends gratuitous ARP replies claiming to own the gateway
    IP address. What type of attack is this, and what does it enable?

    A) DNS poisoning -- it redirects DNS queries to a rogue server
    B) ARP spoofing -- it redirects traffic through the attacker's machine,
       enabling man-in-the-middle interception of all traffic to the gateway
    C) VLAN hopping -- it allows the attacker to access other VLANs
    D) TCP reset attack -- it terminates all connections to the gateway

Q4: A DDoS amplification attack using DNS works because:

    A) DNS responses are typically much larger than requests, and UDP has
       no handshake so the source IP can be spoofed to the victim's address
    B) DNS servers always forward queries, creating infinite loops
    C) DNS uses TCP which allows connection hijacking
    D) DNS servers do not validate requesting client identity via TLS

Q5: In an HFT environment, why are MITM attacks particularly detectable
    compared to general enterprise networks?

    A) HFT systems use quantum encryption that cannot be intercepted
    B) The additional latency introduced by intercepting, inspecting, and
       relaying packets creates measurable microsecond-level delays that
       latency monitoring systems can flag as anomalous
    C) HFT systems only communicate over physical serial cables
    D) MITM attacks are impossible on 10GbE and faster links

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: B -- A SYN flood exploits the TCP three-way handshake. The server
    allocates a Transmission Control Block (TCB) for each SYN received,
    placing it in the half-open (SYN_RECEIVED) queue. With spoofed source
    IPs, the ACKs never arrive, and the queue fills up, preventing
    legitimate connections.

Q2: B -- SYN cookies eliminate server-side state for half-open connections
    by encoding MSS, a timestamp, and a hash of the connection tuple into
    the server's ISN. When the client completes the handshake with ACK,
    the server reconstructs the connection state from the acknowledged
    sequence number. No backlog entry is needed until the handshake
    completes.

Q3: B -- ARP spoofing (also called ARP cache poisoning) uses gratuitous
    ARP replies to associate the attacker's MAC address with the gateway's
    IP in victims' ARP caches. All traffic destined for the gateway is
    then sent to the attacker, who can inspect, modify, or drop packets
    before forwarding them. Defenses include Dynamic ARP Inspection (DAI)
    and static ARP entries.

Q4: A -- DNS amplification exploits the asymmetry between a small query
    (~60 bytes) and a large response (up to ~4000 bytes with EDNS0 and
    DNSSEC). The attacker spoofs the victim's IP as the source address
    in UDP queries sent to open resolvers. Each resolver sends its large
    response to the victim, multiplying the attacker's bandwidth. BCP38
    (ingress filtering) prevents source-IP spoofing.

Q5: B -- HFT systems monitor round-trip latency at microsecond or even
    nanosecond granularity. A MITM device that intercepts and relays
    traffic introduces store-and-forward delay (even a few microseconds).
    This shows up as a latency anomaly in monitoring dashboards. Dedicated
    cross-connects and physical layer monitoring provide additional
    protection.
"""

import hashlib
import ipaddress
import os
import random
import struct
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: SYN Flood Simulation -- Half-Open Connection Tracker
# ============================================================================
# Model a server's half-open connection queue. Implement a class that tracks
# SYN_RECEIVED entries, enforces a maximum backlog size, and supports SYN
# cookie mode where no backlog entry is created.

class SynFloodTracker:
    """
    Simulates a server's SYN backlog to demonstrate SYN flood mechanics.

    Attributes:
        max_backlog: maximum number of half-open connections allowed
        syn_cookie_enabled: if True, use SYN cookies (no backlog entry stored)
        backlog: dict mapping (src_ip, src_port) -> entry dict
        total_syns: total SYN packets received
        dropped_syns: SYN packets dropped due to full backlog
        cookie_secret: secret bytes used for SYN cookie computation
    """

    def __init__(self, max_backlog: int = 128, syn_cookie_enabled: bool = False):
        # TODO: Implement this function
        pass

    def receive_syn(self, src_ip: str, src_port: int, dst_port: int) -> dict:
        """
        Process an incoming SYN packet.

        If syn_cookie_enabled:
            - Do NOT add to backlog
            - Compute a cookie ISN using _compute_cookie()
            - Return {"status": "syn_ack_cookie", "isn": <cookie_value>}

        If backlog is full:
            - Increment dropped_syns
            - Return {"status": "dropped"}

        Otherwise:
            - Add entry to backlog keyed by (src_ip, src_port) with fields:
              timestamp, dst_port, state="SYN_RECEIVED"
            - Return {"status": "syn_ack", "backlog_size": len(self.backlog)}

        Always increment total_syns.
        """
        # TODO: Implement this function
        pass

    def complete_handshake(self, src_ip: str, src_port: int) -> bool:
        """
        Complete a three-way handshake by removing the entry from backlog.
        Return True if the entry existed (or if cookies are enabled), False
        otherwise.
        """
        # TODO: Implement this function
        pass

    def _compute_cookie(self, src_ip: str, src_port: int, dst_port: int) -> int:
        """
        Compute a SYN cookie: HMAC-like hash of connection tuple + secret,
        truncated to 32 bits. This encodes enough state to validate the
        returning ACK without storing any backlog entry.
        """
        # TODO: Implement this function
        pass

    def get_stats(self) -> dict:
        """
        Return stats: total_syns, dropped_syns, current_backlog_size,
        max_backlog, syn_cookie_enabled.
        """
        # TODO: Implement this function
        pass


def test_exercise_1():
    # Without SYN cookies -- backlog fills up
    tracker = SynFloodTracker(max_backlog=4, syn_cookie_enabled=False)

    for i in range(4):
        result = tracker.receive_syn(f"10.0.0.{i}", 40000 + i, 80)
        assert result["status"] == "syn_ack", f"SYN {i} should succeed"

    # Backlog full -- next SYN dropped
    result = tracker.receive_syn("10.0.0.99", 50000, 80)
    assert result["status"] == "dropped", "Should be dropped when backlog full"

    stats = tracker.get_stats()
    assert stats["total_syns"] == 5
    assert stats["dropped_syns"] == 1
    assert stats["current_backlog_size"] == 4

    # Complete one handshake -- frees a slot
    assert tracker.complete_handshake("10.0.0.0", 40000) is True
    result = tracker.receive_syn("10.0.0.99", 50000, 80)
    assert result["status"] == "syn_ack"

    # With SYN cookies -- no backlog used
    cookie_tracker = SynFloodTracker(max_backlog=4, syn_cookie_enabled=True)
    for i in range(1000):
        result = cookie_tracker.receive_syn(f"192.168.{i // 256}.{i % 256}",
                                            40000 + i, 80)
        assert result["status"] == "syn_ack_cookie"
        assert "isn" in result

    stats = cookie_tracker.get_stats()
    assert stats["total_syns"] == 1000
    assert stats["dropped_syns"] == 0
    assert stats["current_backlog_size"] == 0

    print("[PASS] Exercise 1: SYN Flood Simulation")


# ============================================================================
# Exercise 2: ARP Spoofing Detector
# ============================================================================
# Implement an ARP cache with spoofing detection. The cache tracks
# IP -> MAC mappings. When a new ARP reply changes a mapping, detect
# potential spoofing by flagging rapid MAC changes or known-bad patterns.

def build_arp_cache(arp_replies: list) -> dict:
    """
    Process a sequence of ARP replies and build an ARP cache.

    Each reply is a dict: {"ip": str, "mac": str, "timestamp": float}

    Return a dict with:
        "cache": dict mapping IP -> {"mac": str, "last_seen": float}
        "alerts": list of dicts, each:
            {"ip": str, "old_mac": str, "new_mac": str,
             "timestamp": float, "alert_type": str}
            where alert_type is "mac_change"

    An alert is raised whenever a reply changes the MAC for an existing IP.
    """
    # TODO: Implement this function
    pass


def detect_arp_flood(arp_replies: list, window_seconds: float = 1.0,
                     threshold: int = 10) -> list:
    """
    Detect ARP flood: if a single source MAC sends more than `threshold`
    ARP replies within any `window_seconds` window, flag it.

    Return a list of dicts:
        {"mac": str, "count": int, "window_start": float, "window_end": float}
    for each detected flood event.
    """
    # TODO: Implement this function
    pass


def test_exercise_2():
    base_time = 1000000.0

    # Normal ARP traffic
    replies = [
        {"ip": "10.0.0.1", "mac": "aa:bb:cc:dd:ee:01", "timestamp": base_time},
        {"ip": "10.0.0.2", "mac": "aa:bb:cc:dd:ee:02",
         "timestamp": base_time + 0.1},
        {"ip": "10.0.0.3", "mac": "aa:bb:cc:dd:ee:03",
         "timestamp": base_time + 0.2},
    ]
    result = build_arp_cache(replies)
    assert result is not None, "build_arp_cache returned None"
    assert len(result["cache"]) == 3
    assert len(result["alerts"]) == 0, "No spoofing in normal traffic"

    # Spoofing: attacker changes MAC for gateway
    spoofing_replies = replies + [
        {"ip": "10.0.0.1", "mac": "ff:ff:ff:00:00:01",
         "timestamp": base_time + 1.0},
    ]
    result = build_arp_cache(spoofing_replies)
    assert len(result["alerts"]) == 1
    alert = result["alerts"][0]
    assert alert["ip"] == "10.0.0.1"
    assert alert["old_mac"] == "aa:bb:cc:dd:ee:01"
    assert alert["new_mac"] == "ff:ff:ff:00:00:01"

    # ARP flood detection
    flood_replies = [
        {"ip": f"10.0.0.{i % 256}", "mac": "de:ad:be:ef:00:01",
         "timestamp": base_time + i * 0.05}
        for i in range(20)
    ]
    floods = detect_arp_flood(flood_replies, window_seconds=1.0, threshold=10)
    assert len(floods) > 0, "Should detect ARP flood"
    assert floods[0]["mac"] == "de:ad:be:ef:00:01"

    print("[PASS] Exercise 2: ARP Spoofing Detector")


# ============================================================================
# Exercise 3: DNS Poisoning Simulation
# ============================================================================
# Model a DNS cache that can be poisoned. Implement functions to add records,
# query the cache, and detect poisoning attempts by checking TXID and source
# port randomization.

def create_dns_query(domain: str, randomize_port: bool = True,
                     randomize_txid: bool = True) -> dict:
    """
    Create a DNS query with security features.

    Return a dict:
        "domain": the queried domain
        "txid": random 16-bit int if randomize_txid else 1
        "src_port": random port 1024-65535 if randomize_port else 53
        "timestamp": current time
    """
    # TODO: Implement this function
    pass


def process_dns_response(query: dict, response: dict) -> dict:
    """
    Validate a DNS response against the original query.

    A response dict has: domain, txid, dst_port, ip_address, ttl

    Check:
      1. response["domain"] matches query["domain"]
      2. response["txid"] matches query["txid"]
      3. response["dst_port"] matches query["src_port"]

    Return:
        {"valid": True, "ip": response["ip_address"]}
        or
        {"valid": False, "reason": "<what failed>"}
    """
    # TODO: Implement this function
    pass


def simulate_dns_poisoning(domain: str, legitimate_ip: str,
                           attacker_ip: str, num_attempts: int = 1000,
                           randomize_port: bool = True,
                           randomize_txid: bool = True) -> dict:
    """
    Simulate a DNS poisoning attack.

    For each attempt:
        1. Create a query for the domain
        2. Attacker sends a spoofed response with random txid/port guesses
        3. Check if attacker's response is accepted

    The attacker guesses txid as random 16-bit int and dst_port as random
    port in 1024-65535.

    Return:
        "total_attempts": num_attempts
        "successful_poisoning": count of accepted attacker responses
        "success_rate": fraction
        "randomize_port": bool
        "randomize_txid": bool
    """
    # TODO: Implement this function
    pass


def test_exercise_3():
    # Query creation
    query = create_dns_query("exchange.example.com")
    assert query is not None, "create_dns_query returned None"
    assert query["domain"] == "exchange.example.com"
    assert 0 <= query["txid"] <= 65535
    assert 1024 <= query["src_port"] <= 65535

    # Non-randomized query
    fixed_query = create_dns_query("test.com", randomize_port=False,
                                   randomize_txid=False)
    assert fixed_query["txid"] == 1
    assert fixed_query["src_port"] == 53

    # Valid response
    valid_resp = {
        "domain": query["domain"],
        "txid": query["txid"],
        "dst_port": query["src_port"],
        "ip_address": "203.0.113.10",
        "ttl": 300,
    }
    result = process_dns_response(query, valid_resp)
    assert result["valid"] is True

    # Wrong TXID
    bad_resp = dict(valid_resp)
    bad_resp["txid"] = (query["txid"] + 1) % 65536
    result = process_dns_response(query, bad_resp)
    assert result["valid"] is False

    # Poisoning simulation with full randomization -- success rate near zero
    sim = simulate_dns_poisoning(
        "exchange.example.com", "203.0.113.10", "6.6.6.6",
        num_attempts=500, randomize_port=True, randomize_txid=True)
    assert sim is not None
    assert sim["total_attempts"] == 500
    # With 16-bit TXID + ~64K ports, chance per attempt is ~1/(2^32)
    assert sim["success_rate"] < 0.01, "Should be near-impossible with both"

    # Without randomization -- trivial to poison
    sim_weak = simulate_dns_poisoning(
        "exchange.example.com", "203.0.113.10", "6.6.6.6",
        num_attempts=500, randomize_port=False, randomize_txid=False)
    assert sim_weak["success_rate"] == 1.0, (
        "Without randomization, every attempt succeeds")

    print("[PASS] Exercise 3: DNS Poisoning Simulation")


# ============================================================================
# Exercise 4: DDoS Amplification Calculator
# ============================================================================
# Calculate amplification factors for various UDP reflection protocols
# and model the bandwidth impact on a victim.

def calculate_amplification(protocol_data: list) -> list:
    """
    Given a list of protocol dicts with keys:
        "protocol": str (e.g., "DNS", "NTP", "Memcached")
        "request_bytes": int (typical request size)
        "response_bytes": int (typical response size)

    Return a list of dicts adding:
        "amplification_factor": response_bytes / request_bytes (float)

    Sorted by amplification_factor descending.
    """
    # TODO: Implement this function
    pass


def simulate_ddos_attack(
    attacker_bandwidth_mbps: float,
    amplification_factor: float,
    num_reflectors: int,
    victim_capacity_mbps: float,
) -> dict:
    """
    Simulate a DDoS amplification attack.

    The attacker distributes spoofed requests across num_reflectors.
    Each reflector amplifies the traffic by amplification_factor.
    Total attack bandwidth = attacker_bandwidth_mbps * amplification_factor.

    Return:
        "attacker_bandwidth_mbps": the attacker's uplink
        "amplification_factor": the protocol's factor
        "num_reflectors": number of reflectors used
        "attack_bandwidth_mbps": total amplified bandwidth hitting victim
        "victim_capacity_mbps": victim's capacity
        "overwhelmed": bool (attack > victim capacity)
        "overload_ratio": attack / victim capacity
        "per_reflector_mbps": attack bandwidth / num_reflectors
    """
    # TODO: Implement this function
    pass


def test_exercise_4():
    protocols = [
        {"protocol": "DNS", "request_bytes": 60, "response_bytes": 3000},
        {"protocol": "NTP", "request_bytes": 8, "response_bytes": 468},
        {"protocol": "Memcached", "request_bytes": 15, "response_bytes": 750000},
        {"protocol": "SSDP", "request_bytes": 29, "response_bytes": 986},
    ]

    result = calculate_amplification(protocols)
    assert result is not None, "calculate_amplification returned None"
    assert len(result) == 4

    # Check sorted descending by amplification_factor
    for i in range(len(result) - 1):
        assert result[i]["amplification_factor"] >= \
               result[i + 1]["amplification_factor"]

    # Memcached has the highest amplification
    assert result[0]["protocol"] == "Memcached"
    assert result[0]["amplification_factor"] == 750000 / 15

    # DDoS simulation
    sim = simulate_ddos_attack(
        attacker_bandwidth_mbps=100.0,
        amplification_factor=50.0,
        num_reflectors=10000,
        victim_capacity_mbps=1000.0,
    )
    assert sim is not None, "simulate_ddos_attack returned None"
    assert sim["attack_bandwidth_mbps"] == 5000.0
    assert sim["overwhelmed"] is True
    assert sim["overload_ratio"] == 5.0
    assert sim["per_reflector_mbps"] == 0.5

    # Weak attack that doesn't overwhelm
    sim_weak = simulate_ddos_attack(
        attacker_bandwidth_mbps=10.0,
        amplification_factor=5.0,
        num_reflectors=100,
        victim_capacity_mbps=1000.0,
    )
    assert sim_weak["overwhelmed"] is False

    print("[PASS] Exercise 4: DDoS Amplification Calculator")


# ============================================================================
# Exercise 5: VLAN Hopping -- Double-Tagging Simulator
# ============================================================================
# Simulate a VLAN hopping attack via double-tagging. Model how an attacker
# on the native VLAN can inject a frame with two 802.1Q tags so the first
# tag is stripped by the local switch and the inner tag causes the frame
# to be forwarded to a target VLAN.

def create_double_tagged_frame(
    src_mac: str,
    dst_mac: str,
    outer_vlan: int,
    inner_vlan: int,
    payload: bytes,
) -> dict:
    """
    Create a double-tagged Ethernet frame representation.

    Return a dict:
        "src_mac": str
        "dst_mac": str
        "outer_tag": {"tpid": 0x8100, "vlan_id": outer_vlan}
        "inner_tag": {"tpid": 0x8100, "vlan_id": inner_vlan}
        "payload": payload
        "frame_type": "double_tagged"
    """
    # TODO: Implement this function
    pass


def switch_process_frame(frame: dict, native_vlan: int,
                         allowed_vlans: list) -> dict:
    """
    Simulate how a switch processes a frame.

    Rules:
    1. If frame_type is "double_tagged" and outer_tag vlan_id == native_vlan:
       - Strip the outer tag (the switch considers it the native VLAN tag)
       - The inner tag remains, effectively re-tagging the frame
       - If inner_tag vlan_id is in allowed_vlans, forward it:
         Return {"action": "forward", "vlan": inner_vlan,
                 "attack": "vlan_hopping", "note": "<explanation>"}
       - Else: Return {"action": "drop", "reason": "inner VLAN not allowed"}

    2. If frame_type is "double_tagged" and outer_tag vlan_id != native_vlan:
       - Return {"action": "drop",
                 "reason": "outer VLAN does not match native VLAN"}

    3. If frame_type is "single_tagged":
       - If vlan_id in allowed_vlans, forward normally:
         Return {"action": "forward", "vlan": vlan_id}
       - Else: Return {"action": "drop", "reason": "VLAN not allowed"}
    """
    # TODO: Implement this function
    pass


def test_exercise_5():
    # Double-tagged frame: outer = native VLAN 1, inner = target VLAN 100
    frame = create_double_tagged_frame(
        src_mac="aa:bb:cc:dd:ee:ff",
        dst_mac="11:22:33:44:55:66",
        outer_vlan=1,
        inner_vlan=100,
        payload=b"malicious data",
    )
    assert frame is not None, "create_double_tagged_frame returned None"
    assert frame["frame_type"] == "double_tagged"
    assert frame["outer_tag"]["vlan_id"] == 1
    assert frame["inner_tag"]["vlan_id"] == 100

    # Switch with native VLAN 1 -- attack succeeds
    result = switch_process_frame(frame, native_vlan=1,
                                  allowed_vlans=[1, 100, 200])
    assert result is not None
    assert result["action"] == "forward"
    assert result["vlan"] == 100
    assert result["attack"] == "vlan_hopping"

    # Switch with different native VLAN -- attack fails
    result2 = switch_process_frame(frame, native_vlan=999,
                                   allowed_vlans=[1, 100, 200])
    assert result2["action"] == "drop"

    # Inner VLAN not in allowed list -- dropped
    result3 = switch_process_frame(frame, native_vlan=1,
                                   allowed_vlans=[1, 200, 300])
    assert result3["action"] == "drop"

    # Single-tagged frame -- normal processing
    single_frame = {
        "src_mac": "aa:bb:cc:dd:ee:ff",
        "dst_mac": "11:22:33:44:55:66",
        "outer_tag": {"tpid": 0x8100, "vlan_id": 100},
        "payload": b"normal data",
        "frame_type": "single_tagged",
        "vlan_id": 100,
    }
    result4 = switch_process_frame(single_frame, native_vlan=1,
                                   allowed_vlans=[1, 100, 200])
    assert result4["action"] == "forward"
    assert result4["vlan"] == 100

    print("[PASS] Exercise 5: VLAN Hopping Simulator")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class _SolutionSynFloodTracker:
    def __init__(self, max_backlog: int = 128, syn_cookie_enabled: bool = False):
        self.max_backlog = max_backlog
        self.syn_cookie_enabled = syn_cookie_enabled
        self.backlog = {}
        self.total_syns = 0
        self.dropped_syns = 0
        self.cookie_secret = os.urandom(16)

    def receive_syn(self, src_ip: str, src_port: int, dst_port: int) -> dict:
        self.total_syns += 1

        if self.syn_cookie_enabled:
            cookie = self._compute_cookie(src_ip, src_port, dst_port)
            return {"status": "syn_ack_cookie", "isn": cookie}

        if len(self.backlog) >= self.max_backlog:
            self.dropped_syns += 1
            return {"status": "dropped"}

        self.backlog[(src_ip, src_port)] = {
            "timestamp": time.time(),
            "dst_port": dst_port,
            "state": "SYN_RECEIVED",
        }
        return {"status": "syn_ack", "backlog_size": len(self.backlog)}

    def complete_handshake(self, src_ip: str, src_port: int) -> bool:
        if self.syn_cookie_enabled:
            return True
        key = (src_ip, src_port)
        if key in self.backlog:
            del self.backlog[key]
            return True
        return False

    def _compute_cookie(self, src_ip: str, src_port: int, dst_port: int) -> int:
        data = f"{src_ip}:{src_port}:{dst_port}".encode()
        h = hashlib.sha256(self.cookie_secret + data).digest()
        return struct.unpack("!I", h[:4])[0]

    def get_stats(self) -> dict:
        return {
            "total_syns": self.total_syns,
            "dropped_syns": self.dropped_syns,
            "current_backlog_size": len(self.backlog),
            "max_backlog": self.max_backlog,
            "syn_cookie_enabled": self.syn_cookie_enabled,
        }


def _solution_build_arp_cache(arp_replies: list) -> dict:
    cache = {}
    alerts = []
    for reply in arp_replies:
        ip = reply["ip"]
        mac = reply["mac"]
        ts = reply["timestamp"]
        if ip in cache and cache[ip]["mac"] != mac:
            alerts.append({
                "ip": ip,
                "old_mac": cache[ip]["mac"],
                "new_mac": mac,
                "timestamp": ts,
                "alert_type": "mac_change",
            })
        cache[ip] = {"mac": mac, "last_seen": ts}
    return {"cache": cache, "alerts": alerts}


def _solution_detect_arp_flood(arp_replies: list, window_seconds: float = 1.0,
                               threshold: int = 10) -> list:
    from collections import defaultdict
    mac_times = defaultdict(list)
    for reply in arp_replies:
        mac_times[reply["mac"]].append(reply["timestamp"])

    floods = []
    for mac, timestamps in mac_times.items():
        timestamps.sort()
        for i in range(len(timestamps)):
            window_end = timestamps[i] + window_seconds
            count = 0
            for j in range(i, len(timestamps)):
                if timestamps[j] <= window_end:
                    count += 1
                else:
                    break
            if count > threshold:
                floods.append({
                    "mac": mac,
                    "count": count,
                    "window_start": timestamps[i],
                    "window_end": window_end,
                })
                break  # Report one flood per MAC
    return floods


def _solution_create_dns_query(domain: str, randomize_port: bool = True,
                               randomize_txid: bool = True) -> dict:
    return {
        "domain": domain,
        "txid": random.randint(0, 65535) if randomize_txid else 1,
        "src_port": random.randint(1024, 65535) if randomize_port else 53,
        "timestamp": time.time(),
    }


def _solution_process_dns_response(query: dict, response: dict) -> dict:
    if response["domain"] != query["domain"]:
        return {"valid": False, "reason": "domain mismatch"}
    if response["txid"] != query["txid"]:
        return {"valid": False, "reason": "TXID mismatch"}
    if response["dst_port"] != query["src_port"]:
        return {"valid": False, "reason": "port mismatch"}
    return {"valid": True, "ip": response["ip_address"]}


def _solution_simulate_dns_poisoning(domain: str, legitimate_ip: str,
                                     attacker_ip: str,
                                     num_attempts: int = 1000,
                                     randomize_port: bool = True,
                                     randomize_txid: bool = True) -> dict:
    successes = 0
    for _ in range(num_attempts):
        query = _solution_create_dns_query(domain, randomize_port,
                                           randomize_txid)
        # Attacker guesses TXID and port
        attacker_txid = random.randint(0, 65535) if randomize_txid else 1
        attacker_port = (random.randint(1024, 65535)
                         if randomize_port else 53)
        attacker_response = {
            "domain": domain,
            "txid": attacker_txid,
            "dst_port": attacker_port,
            "ip_address": attacker_ip,
            "ttl": 86400,
        }
        result = _solution_process_dns_response(query, attacker_response)
        if result["valid"]:
            successes += 1

    return {
        "total_attempts": num_attempts,
        "successful_poisoning": successes,
        "success_rate": successes / num_attempts,
        "randomize_port": randomize_port,
        "randomize_txid": randomize_txid,
    }


def _solution_calculate_amplification(protocol_data: list) -> list:
    result = []
    for p in protocol_data:
        entry = dict(p)
        entry["amplification_factor"] = (
            p["response_bytes"] / p["request_bytes"]
        )
        result.append(entry)
    result.sort(key=lambda x: x["amplification_factor"], reverse=True)
    return result


def _solution_simulate_ddos_attack(
    attacker_bandwidth_mbps: float,
    amplification_factor: float,
    num_reflectors: int,
    victim_capacity_mbps: float,
) -> dict:
    attack_bw = attacker_bandwidth_mbps * amplification_factor
    return {
        "attacker_bandwidth_mbps": attacker_bandwidth_mbps,
        "amplification_factor": amplification_factor,
        "num_reflectors": num_reflectors,
        "attack_bandwidth_mbps": attack_bw,
        "victim_capacity_mbps": victim_capacity_mbps,
        "overwhelmed": attack_bw > victim_capacity_mbps,
        "overload_ratio": attack_bw / victim_capacity_mbps,
        "per_reflector_mbps": attack_bw / num_reflectors,
    }


def _solution_create_double_tagged_frame(
    src_mac: str,
    dst_mac: str,
    outer_vlan: int,
    inner_vlan: int,
    payload: bytes,
) -> dict:
    return {
        "src_mac": src_mac,
        "dst_mac": dst_mac,
        "outer_tag": {"tpid": 0x8100, "vlan_id": outer_vlan},
        "inner_tag": {"tpid": 0x8100, "vlan_id": inner_vlan},
        "payload": payload,
        "frame_type": "double_tagged",
    }


def _solution_switch_process_frame(frame: dict, native_vlan: int,
                                   allowed_vlans: list) -> dict:
    if frame["frame_type"] == "double_tagged":
        outer_vid = frame["outer_tag"]["vlan_id"]
        inner_vid = frame["inner_tag"]["vlan_id"]
        if outer_vid != native_vlan:
            return {"action": "drop",
                    "reason": "outer VLAN does not match native VLAN"}
        if inner_vid not in allowed_vlans:
            return {"action": "drop",
                    "reason": "inner VLAN not allowed"}
        return {
            "action": "forward",
            "vlan": inner_vid,
            "attack": "vlan_hopping",
            "note": (f"Outer tag (VLAN {outer_vid}) stripped as native; "
                     f"inner tag (VLAN {inner_vid}) forwarded"),
        }

    elif frame["frame_type"] == "single_tagged":
        vid = frame.get("vlan_id", frame.get("outer_tag", {}).get("vlan_id"))
        if vid in allowed_vlans:
            return {"action": "forward", "vlan": vid}
        return {"action": "drop", "reason": "VLAN not allowed"}

    return {"action": "drop", "reason": "unknown frame type"}


# ============================================================================
# Main -- run all tests
# ============================================================================

if __name__ == "__main__":
    # Swap in solutions so tests pass out of the box when run as a demo.
    # Students should implement the TODO functions above and remove this block.
    SynFloodTracker = _SolutionSynFloodTracker
    build_arp_cache = _solution_build_arp_cache
    detect_arp_flood = _solution_detect_arp_flood
    create_dns_query = _solution_create_dns_query
    process_dns_response = _solution_process_dns_response
    simulate_dns_poisoning = _solution_simulate_dns_poisoning
    calculate_amplification = _solution_calculate_amplification
    simulate_ddos_attack = _solution_simulate_ddos_attack
    create_double_tagged_frame = _solution_create_double_tagged_frame
    switch_process_frame = _solution_switch_process_frame

    print("=" * 60)
    print("  Day 61: Network Attacks")
    print("=" * 60)
    print()

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print()
    print("All exercises passed.")
