"""
Exercise -- Day 17: ARP (Address Resolution Protocol)
======================================================

Computer Networks for HFT -- Phase 3: IP Routing

Instructions:
    1. Review the quiz questions and check your answers against the QUIZ list.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_17.py
    4. Solutions are at the bottom -- try before peeking!
"""

import struct
import socket
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ (5 Multiple Choice Questions)
# =============================================================================

QUIZ = [
    {
        "question": (
            "What is the structure of an ARP packet's hardware type field "
            "for Ethernet?"
        ),
        "options": {
            "A": "0x0001 (2 bytes, indicating Ethernet)",
            "B": "0x0800 (2 bytes, indicating IPv4)",
            "C": "0x0006 (2 bytes, indicating IEEE 802)",
            "D": "0x0842 (2 bytes, indicating Wake-on-LAN)",
        },
        "answer": "A",
        "explanation": (
            "The hardware type field in an ARP packet is 2 bytes. For Ethernet, "
            "the value is 0x0001 as assigned by IANA. The value 0x0800 is the "
            "EtherType for IPv4, not the ARP hardware type."
        ),
    },
    {
        "question": (
            "When a host's ARP cache does not contain the MAC address for a "
            "destination IP on the local subnet, what happens?"
        ),
        "options": {
            "A": "The host drops the packet and sends an ICMP error",
            "B": "The host broadcasts an ARP request (op=1) with target IP set "
                 "to the destination, and the target MAC set to 00:00:00:00:00:00",
            "C": "The host sends a unicast ARP request to the default gateway",
            "D": "The host uses a random MAC address as the destination",
        },
        "answer": "B",
        "explanation": (
            "ARP requests are broadcast on the local Ethernet segment with the "
            "destination MAC in the Ethernet header set to ff:ff:ff:ff:ff:ff. "
            "The ARP payload sets the target hardware address to all zeros "
            "(unknown). The host whose IP matches the target IP replies with a "
            "unicast ARP reply (op=2) containing its MAC address."
        ),
    },
    {
        "question": (
            "What is a gratuitous ARP, and what is its primary legitimate use?"
        ),
        "options": {
            "A": "An ARP reply sent without a prior request; used to update "
                 "other hosts' caches after an IP or MAC change (e.g., failover)",
            "B": "An ARP request for a foreign subnet; used for proxy ARP",
            "C": "An ARP packet with TTL=0; used for cache invalidation",
            "D": "An ARP request with both sender and target set to the "
                 "broadcast address; used for network discovery",
        },
        "answer": "A",
        "explanation": (
            "A gratuitous ARP is an ARP packet (request or reply) where the "
            "sender IP equals the target IP. It is broadcast to inform all "
            "hosts on the segment of an IP-to-MAC binding change. Legitimate "
            "uses include IP failover (VRRP/HSRP), NIC replacement, and "
            "duplicate IP detection. It is also exploited in ARP spoofing."
        ),
    },
    {
        "question": (
            "In an HFT environment using kernel-bypass networking (e.g., "
            "Solarflare OpenOnload, DPDK), how is ARP typically handled?"
        ),
        "options": {
            "A": "ARP is handled normally by the kernel network stack",
            "B": "ARP is unnecessary because HFT systems use IPv6 only",
            "C": "Static ARP entries are configured to avoid runtime ARP "
                 "resolution latency; the kernel-bypass stack may implement "
                 "its own minimal ARP or rely on pre-populated tables",
            "D": "ARP requests are sent at line rate to minimize latency",
        },
        "answer": "C",
        "explanation": (
            "In latency-sensitive HFT systems, dynamic ARP resolution "
            "introduces unpredictable delay (broadcast, wait for reply). "
            "Firms typically configure static ARP entries for all critical "
            "network peers. Kernel-bypass stacks like DPDK require userspace "
            "ARP handling since the kernel stack is bypassed entirely. Some "
            "frameworks implement minimal ARP in userspace; others rely on "
            "pre-populated neighbor tables."
        ),
    },
    {
        "question": (
            "ARP spoofing (ARP cache poisoning) is a Layer 2 attack where "
            "an attacker sends forged ARP replies. Which defense is MOST "
            "effective in a data center or trading network?"
        ),
        "options": {
            "A": "Enabling STP (Spanning Tree Protocol) on all switches",
            "B": "Using DHCP snooping combined with Dynamic ARP Inspection "
                 "(DAI) on managed switches",
            "C": "Increasing the ARP cache timeout to reduce ARP traffic",
            "D": "Disabling ARP entirely and using RARP instead",
        },
        "answer": "B",
        "explanation": (
            "Dynamic ARP Inspection (DAI) validates ARP packets against the "
            "DHCP snooping binding table, dropping ARP packets with invalid "
            "IP-to-MAC mappings. This prevents ARP spoofing at the switch "
            "level. Static ARP entries (common in HFT) also mitigate this "
            "since the cache is not updated by ARP replies. STP prevents "
            "loops but not ARP attacks. Increasing timeouts does not help. "
            "RARP is obsolete and serves a different purpose."
        ),
    },
]


# =============================================================================
# EXERCISE 1: Parse ARP Packet Bytes
# =============================================================================

def exercise_1_parse_arp_packet(data: bytes) -> dict:
    """
    Parse a 28-byte ARP packet (Ethernet/IPv4) from raw bytes and return
    a dict with the decoded fields.

    ARP packet format (28 bytes for Ethernet/IPv4):
        Offset  Size  Field
        0       2     Hardware type (HTYPE)
        2       2     Protocol type (PTYPE)
        4       1     Hardware address length (HLEN)
        5       1     Protocol address length (PLEN)
        6       2     Operation (1=request, 2=reply)
        8       6     Sender hardware address (MAC)
        14      4     Sender protocol address (IP)
        18      6     Target hardware address (MAC)
        24      4     Target protocol address (IP)

    Return dict with keys:
        "hardware_type": int
        "protocol_type": int
        "hardware_len": int
        "protocol_len": int
        "operation": int
        "sender_mac": str   -- formatted as "aa:bb:cc:dd:ee:ff"
        "sender_ip": str    -- formatted as "x.x.x.x"
        "target_mac": str   -- formatted as "aa:bb:cc:dd:ee:ff"
        "target_ip": str    -- formatted as "x.x.x.x"

    Raise ValueError if len(data) < 28.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# EXERCISE 2: Build ARP Request/Reply Packet
# =============================================================================

def exercise_2_build_arp_packet(
    operation: int,
    sender_mac: str,
    sender_ip: str,
    target_mac: str,
    target_ip: str,
) -> bytes:
    """
    Build a 28-byte ARP packet (Ethernet/IPv4) from the given parameters.

    Args:
        operation:  1 for ARP request, 2 for ARP reply
        sender_mac: sender MAC as "aa:bb:cc:dd:ee:ff"
        sender_ip:  sender IP as "x.x.x.x"
        target_mac: target MAC as "aa:bb:cc:dd:ee:ff" (use "00:00:00:00:00:00"
                    for requests where the target MAC is unknown)
        target_ip:  target IP as "x.x.x.x"

    Returns:
        28 bytes representing the ARP packet with:
            hardware_type = 0x0001 (Ethernet)
            protocol_type = 0x0800 (IPv4)
            hardware_len  = 6
            protocol_len  = 4

    Raise ValueError if operation is not 1 or 2.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# EXERCISE 3: ARP Cache with Aging
# =============================================================================

class ARPCache:
    """
    Simulate an ARP cache that maps IP addresses to MAC addresses with
    time-based expiration.

    Methods:
        put(ip, mac, timestamp=None):
            Add or update an entry. If timestamp is None, use time.time().

        get(ip, now=None):
            Return the MAC for the given IP, or None if not found or expired.
            If now is None, use time.time().

        expire(now=None):
            Remove all entries older than self.timeout seconds.
            If now is None, use time.time().

        entries(now=None):
            Return a dict of all non-expired {ip: mac} entries.
            If now is None, use time.time().

    The cache must support a configurable timeout (default 300 seconds).
    """

    def __init__(self, timeout: int = 300):
        # TODO: Implement this
        pass

    def put(self, ip: str, mac: str, timestamp: float = None):
        # TODO: Implement this
        pass

    def get(self, ip: str, now: float = None) -> str:
        # TODO: Implement this
        pass

    def expire(self, now: float = None):
        # TODO: Implement this
        pass

    def entries(self, now: float = None) -> dict:
        # TODO: Implement this
        pass


# =============================================================================
# EXERCISE 4: Detect Gratuitous ARP
# =============================================================================

def exercise_4_is_gratuitous_arp(
    operation: int,
    sender_ip: str,
    target_ip: str,
    target_mac: str,
) -> bool:
    """
    Determine if an ARP packet is a gratuitous ARP.

    A gratuitous ARP is identified by:
        - sender_ip == target_ip
        - Can be either a request (op=1) or reply (op=2)
        - For a gratuitous ARP request, target_mac is typically
          00:00:00:00:00:00 (but this is not strictly required for detection)

    Args:
        operation:  1 (request) or 2 (reply)
        sender_ip:  sender protocol address as "x.x.x.x"
        target_ip:  target protocol address as "x.x.x.x"
        target_mac: target hardware address as "aa:bb:cc:dd:ee:ff"

    Returns:
        True if this is a gratuitous ARP, False otherwise.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# EXERCISE 5: Simulate ARP Resolution
# =============================================================================

def exercise_5_simulate_arp(
    hosts: dict,
    source_ip: str,
    target_ip: str,
) -> dict:
    """
    Simulate the ARP request/reply process to resolve an IP to a MAC address
    on a flat Layer 2 network.

    Args:
        hosts: dict mapping IP addresses to MAC addresses, representing all
               hosts on the local network segment.
               Example: {
                   "192.168.1.1": "aa:bb:cc:dd:ee:01",
                   "192.168.1.2": "aa:bb:cc:dd:ee:02",
                   "192.168.1.3": "aa:bb:cc:dd:ee:03",
               }
        source_ip: the IP address of the host initiating ARP resolution
        target_ip: the IP address to resolve

    Returns a dict describing the resolution process:
        "request": dict -- the ARP request that would be broadcast, with keys:
            "operation": 1
            "sender_mac": MAC of source_ip
            "sender_ip": source_ip
            "target_mac": "00:00:00:00:00:00"
            "target_ip": target_ip
        "reply": dict or None -- the ARP reply (if target_ip exists), with keys:
            "operation": 2
            "sender_mac": MAC of target_ip
            "sender_ip": target_ip
            "target_mac": MAC of source_ip
            "target_ip": source_ip
        "resolved_mac": str or None -- the resolved MAC, or None if target
                        not found
        "success": bool -- True if resolution succeeded

    If source_ip is not in hosts, raise ValueError.
    If target_ip is not in hosts, reply is None, resolved_mac is None,
    and success is False.
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_parse_arp_packet(data: bytes) -> dict:
    """Solution for Exercise 1."""
    if len(data) < 28:
        raise ValueError(
            f"ARP packet must be at least 28 bytes, got {len(data)}"
        )

    htype, ptype, hlen, plen, oper = struct.unpack("!HHBBH", data[0:8])
    sender_mac_bytes = data[8:14]
    sender_ip_bytes = data[14:18]
    target_mac_bytes = data[18:24]
    target_ip_bytes = data[24:28]

    sender_mac = ":".join(f"{b:02x}" for b in sender_mac_bytes)
    sender_ip = socket.inet_ntoa(sender_ip_bytes)
    target_mac = ":".join(f"{b:02x}" for b in target_mac_bytes)
    target_ip = socket.inet_ntoa(target_ip_bytes)

    return {
        "hardware_type": htype,
        "protocol_type": ptype,
        "hardware_len": hlen,
        "protocol_len": plen,
        "operation": oper,
        "sender_mac": sender_mac,
        "sender_ip": sender_ip,
        "target_mac": target_mac,
        "target_ip": target_ip,
    }


def solution_2_build_arp_packet(
    operation: int,
    sender_mac: str,
    sender_ip: str,
    target_mac: str,
    target_ip: str,
) -> bytes:
    """Solution for Exercise 2."""
    if operation not in (1, 2):
        raise ValueError(f"Operation must be 1 or 2, got {operation}")

    htype = 0x0001  # Ethernet
    ptype = 0x0800  # IPv4
    hlen = 6
    plen = 4

    header = struct.pack("!HHBBH", htype, ptype, hlen, plen, operation)

    sender_mac_bytes = bytes(int(b, 16) for b in sender_mac.split(":"))
    sender_ip_bytes = socket.inet_aton(sender_ip)
    target_mac_bytes = bytes(int(b, 16) for b in target_mac.split(":"))
    target_ip_bytes = socket.inet_aton(target_ip)

    return (
        header
        + sender_mac_bytes
        + sender_ip_bytes
        + target_mac_bytes
        + target_ip_bytes
    )


class SolutionARPCache:
    """Solution for Exercise 3."""

    def __init__(self, timeout: int = 300):
        self.timeout = timeout
        self._cache = {}  # ip -> (mac, timestamp)

    def put(self, ip: str, mac: str, timestamp: float = None):
        if timestamp is None:
            timestamp = time.time()
        self._cache[ip] = (mac, timestamp)

    def get(self, ip: str, now: float = None) -> str:
        if ip not in self._cache:
            return None
        mac, ts = self._cache[ip]
        if now is None:
            now = time.time()
        if now - ts > self.timeout:
            del self._cache[ip]
            return None
        return mac

    def expire(self, now: float = None):
        if now is None:
            now = time.time()
        expired = [
            ip for ip, (mac, ts) in self._cache.items()
            if now - ts > self.timeout
        ]
        for ip in expired:
            del self._cache[ip]

    def entries(self, now: float = None) -> dict:
        if now is None:
            now = time.time()
        self.expire(now)
        return {ip: mac for ip, (mac, _) in self._cache.items()}


def solution_4_is_gratuitous_arp(
    operation: int,
    sender_ip: str,
    target_ip: str,
    target_mac: str,
) -> bool:
    """Solution for Exercise 4."""
    return sender_ip == target_ip


def solution_5_simulate_arp(
    hosts: dict,
    source_ip: str,
    target_ip: str,
) -> dict:
    """Solution for Exercise 5."""
    if source_ip not in hosts:
        raise ValueError(f"Source IP {source_ip} not found in hosts table")

    source_mac = hosts[source_ip]

    request = {
        "operation": 1,
        "sender_mac": source_mac,
        "sender_ip": source_ip,
        "target_mac": "00:00:00:00:00:00",
        "target_ip": target_ip,
    }

    if target_ip not in hosts:
        return {
            "request": request,
            "reply": None,
            "resolved_mac": None,
            "success": False,
        }

    target_mac = hosts[target_ip]

    reply = {
        "operation": 2,
        "sender_mac": target_mac,
        "sender_ip": target_ip,
        "target_mac": source_mac,
        "target_ip": source_ip,
    }

    return {
        "request": request,
        "reply": reply,
        "resolved_mac": target_mac,
        "success": True,
    }


# =============================================================================
# Self-Test Runner
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 17 Self-Test: ARP (Address Resolution Protocol)")
    print("=" * 60)
    passed = 0
    failed = 0

    # --- Quiz ---
    print("\n--- Quiz ---")
    for i, q in enumerate(QUIZ, 1):
        print(f"\nQ{i}: {q['question']}")
        for key in sorted(q["options"]):
            print(f"    {key}) {q['options'][key]}")
        print(f"  Answer: {q['answer']}")
        print(f"  Explanation: {q['explanation']}")

    # --- Exercise 1: Parse ARP Packet ---
    print("\n--- Exercise 1: Parse ARP Packet ---")
    try:
        # Build a known ARP request: who has 192.168.1.2? Tell 192.168.1.1
        test_packet = (
            struct.pack("!HHBBH", 0x0001, 0x0800, 6, 4, 1)
            + bytes([0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0x01])  # sender mac
            + socket.inet_aton("192.168.1.1")                # sender ip
            + bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x00])   # target mac
            + socket.inet_aton("192.168.1.2")                # target ip
        )
        result = solution_1_parse_arp_packet(test_packet)
        assert result["hardware_type"] == 0x0001
        assert result["protocol_type"] == 0x0800
        assert result["hardware_len"] == 6
        assert result["protocol_len"] == 4
        assert result["operation"] == 1
        assert result["sender_mac"] == "aa:bb:cc:dd:ee:01"
        assert result["sender_ip"] == "192.168.1.1"
        assert result["target_mac"] == "00:00:00:00:00:00"
        assert result["target_ip"] == "192.168.1.2"
        print("  PASS: Parsed ARP request correctly")
        passed += 1

        # Test ValueError for short packet
        try:
            solution_1_parse_arp_packet(b"\x00" * 10)
            print("  FAIL: Should have raised ValueError for short packet")
            failed += 1
        except ValueError:
            print("  PASS: ValueError raised for short packet")
            passed += 1
    except AssertionError as e:
        print(f"  FAIL: {e}")
        failed += 1

    # --- Exercise 2: Build ARP Packet ---
    print("\n--- Exercise 2: Build ARP Packet ---")
    try:
        pkt = solution_2_build_arp_packet(
            operation=1,
            sender_mac="aa:bb:cc:dd:ee:01",
            sender_ip="192.168.1.1",
            target_mac="00:00:00:00:00:00",
            target_ip="192.168.1.2",
        )
        assert len(pkt) == 28, f"Expected 28 bytes, got {len(pkt)}"
        # Parse it back to verify round-trip
        parsed = solution_1_parse_arp_packet(pkt)
        assert parsed["operation"] == 1
        assert parsed["sender_mac"] == "aa:bb:cc:dd:ee:01"
        assert parsed["sender_ip"] == "192.168.1.1"
        assert parsed["target_mac"] == "00:00:00:00:00:00"
        assert parsed["target_ip"] == "192.168.1.2"
        print("  PASS: Built and round-tripped ARP request")
        passed += 1

        # Test ARP reply
        pkt2 = solution_2_build_arp_packet(
            operation=2,
            sender_mac="aa:bb:cc:dd:ee:02",
            sender_ip="192.168.1.2",
            target_mac="aa:bb:cc:dd:ee:01",
            target_ip="192.168.1.1",
        )
        parsed2 = solution_1_parse_arp_packet(pkt2)
        assert parsed2["operation"] == 2
        assert parsed2["sender_mac"] == "aa:bb:cc:dd:ee:02"
        assert parsed2["target_mac"] == "aa:bb:cc:dd:ee:01"
        print("  PASS: Built and round-tripped ARP reply")
        passed += 1

        # Test invalid operation
        try:
            solution_2_build_arp_packet(
                operation=3,
                sender_mac="aa:bb:cc:dd:ee:01",
                sender_ip="192.168.1.1",
                target_mac="00:00:00:00:00:00",
                target_ip="192.168.1.2",
            )
            print("  FAIL: Should have raised ValueError for op=3")
            failed += 1
        except ValueError:
            print("  PASS: ValueError raised for invalid operation")
            passed += 1
    except AssertionError as e:
        print(f"  FAIL: {e}")
        failed += 1

    # --- Exercise 3: ARP Cache with Aging ---
    print("\n--- Exercise 3: ARP Cache with Aging ---")
    try:
        cache = SolutionARPCache(timeout=60)
        t0 = 1000.0

        cache.put("10.0.0.1", "aa:bb:cc:dd:ee:01", timestamp=t0)
        cache.put("10.0.0.2", "aa:bb:cc:dd:ee:02", timestamp=t0 + 10)
        cache.put("10.0.0.3", "aa:bb:cc:dd:ee:03", timestamp=t0 + 30)

        # All entries fresh at t0+20
        assert cache.get("10.0.0.1", now=t0 + 20) == "aa:bb:cc:dd:ee:01"
        assert cache.get("10.0.0.2", now=t0 + 20) == "aa:bb:cc:dd:ee:02"
        print("  PASS: Fresh entries returned correctly")
        passed += 1

        # Entry 1 expired at t0+61, entry 2 still fresh, entry 3 still fresh
        assert cache.get("10.0.0.1", now=t0 + 61) is None
        assert cache.get("10.0.0.2", now=t0 + 61) == "aa:bb:cc:dd:ee:02"
        assert cache.get("10.0.0.3", now=t0 + 61) == "aa:bb:cc:dd:ee:03"
        print("  PASS: Expired entry returned None, fresh entries OK")
        passed += 1

        # Test expire() removes old entries
        cache2 = SolutionARPCache(timeout=10)
        cache2.put("10.0.0.1", "aa:11:22:33:44:55", timestamp=100.0)
        cache2.put("10.0.0.2", "bb:11:22:33:44:55", timestamp=105.0)
        cache2.expire(now=111.0)
        remaining = cache2.entries(now=111.0)
        assert "10.0.0.1" not in remaining
        assert "10.0.0.2" in remaining
        print("  PASS: expire() removes old entries correctly")
        passed += 1

        # Test unknown IP
        assert cache.get("10.0.0.99", now=t0) is None
        print("  PASS: Unknown IP returns None")
        passed += 1
    except AssertionError as e:
        print(f"  FAIL: {e}")
        failed += 1

    # --- Exercise 4: Detect Gratuitous ARP ---
    print("\n--- Exercise 4: Detect Gratuitous ARP ---")
    try:
        # Gratuitous ARP request (sender_ip == target_ip)
        assert solution_4_is_gratuitous_arp(
            operation=1,
            sender_ip="192.168.1.1",
            target_ip="192.168.1.1",
            target_mac="00:00:00:00:00:00",
        ) is True
        print("  PASS: Gratuitous ARP request detected")
        passed += 1

        # Gratuitous ARP reply
        assert solution_4_is_gratuitous_arp(
            operation=2,
            sender_ip="10.0.0.5",
            target_ip="10.0.0.5",
            target_mac="ff:ff:ff:ff:ff:ff",
        ) is True
        print("  PASS: Gratuitous ARP reply detected")
        passed += 1

        # Normal ARP request (not gratuitous)
        assert solution_4_is_gratuitous_arp(
            operation=1,
            sender_ip="192.168.1.1",
            target_ip="192.168.1.2",
            target_mac="00:00:00:00:00:00",
        ) is False
        print("  PASS: Normal ARP request correctly identified")
        passed += 1

        # Normal ARP reply (not gratuitous)
        assert solution_4_is_gratuitous_arp(
            operation=2,
            sender_ip="192.168.1.2",
            target_ip="192.168.1.1",
            target_mac="aa:bb:cc:dd:ee:01",
        ) is False
        print("  PASS: Normal ARP reply correctly identified")
        passed += 1
    except AssertionError as e:
        print(f"  FAIL: {e}")
        failed += 1

    # --- Exercise 5: Simulate ARP Resolution ---
    print("\n--- Exercise 5: Simulate ARP Resolution ---")
    try:
        hosts = {
            "192.168.1.1": "aa:bb:cc:dd:ee:01",
            "192.168.1.2": "aa:bb:cc:dd:ee:02",
            "192.168.1.3": "aa:bb:cc:dd:ee:03",
        }

        # Successful resolution
        result = solution_5_simulate_arp(hosts, "192.168.1.1", "192.168.1.2")
        assert result["success"] is True
        assert result["resolved_mac"] == "aa:bb:cc:dd:ee:02"
        assert result["request"]["operation"] == 1
        assert result["request"]["sender_mac"] == "aa:bb:cc:dd:ee:01"
        assert result["request"]["target_mac"] == "00:00:00:00:00:00"
        assert result["reply"]["operation"] == 2
        assert result["reply"]["sender_mac"] == "aa:bb:cc:dd:ee:02"
        assert result["reply"]["target_mac"] == "aa:bb:cc:dd:ee:01"
        print("  PASS: Successful ARP resolution")
        passed += 1

        # Failed resolution (target not on network)
        result2 = solution_5_simulate_arp(hosts, "192.168.1.1", "192.168.1.99")
        assert result2["success"] is False
        assert result2["reply"] is None
        assert result2["resolved_mac"] is None
        assert result2["request"]["target_ip"] == "192.168.1.99"
        print("  PASS: Failed ARP resolution (target not found)")
        passed += 1

        # Source not in hosts
        try:
            solution_5_simulate_arp(hosts, "10.0.0.99", "192.168.1.2")
            print("  FAIL: Should have raised ValueError for unknown source")
            failed += 1
        except ValueError:
            print("  PASS: ValueError raised for unknown source IP")
            passed += 1

        # Round-trip: build the request packet from simulation output
        req = result["request"]
        pkt = solution_2_build_arp_packet(
            operation=req["operation"],
            sender_mac=req["sender_mac"],
            sender_ip=req["sender_ip"],
            target_mac=req["target_mac"],
            target_ip=req["target_ip"],
        )
        reparsed = solution_1_parse_arp_packet(pkt)
        assert reparsed["sender_ip"] == "192.168.1.1"
        assert reparsed["target_ip"] == "192.168.1.2"
        print("  PASS: Simulation output builds valid ARP packet")
        passed += 1
    except AssertionError as e:
        print(f"  FAIL: {e}")
        failed += 1

    # --- Summary ---
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"Results: {passed}/{total} tests passed, {failed} failed")
    if failed == 0:
        print("All tests passed.")
    else:
        print("Some tests failed -- review the output above.")
    print("=" * 60)
