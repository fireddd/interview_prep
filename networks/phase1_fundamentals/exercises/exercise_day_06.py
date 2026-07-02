"""
Exercise Day 6: Addressing Fundamentals
=========================================
Topics: MAC addresses, IPv4 addressing, CIDR subnetting, port numbers,
ARP protocol. Emphasis on low-level parsing and binary operations
relevant to HFT network stack development.

Quiz Questions:

    1. What is the size of a MAC address?
       a) 32 bits
       b) 48 bits
       c) 64 bits
       d) 128 bits

    2. During an ARP request, what is the destination MAC address
       in the Ethernet frame header?
       a) The MAC address of the default gateway
       b) 00:00:00:00:00:00
       c) FF:FF:FF:FF:FF:FF (broadcast)
       d) The MAC address of the target host

    3. Given the CIDR notation 10.0.1.0/24, how many usable host
       addresses are available?
       a) 256
       b) 255
       c) 254
       d) 252

    4. Which port range is designated as "ephemeral" (dynamic) ports?
       a) 0 - 1023
       b) 1024 - 49151
       c) 49152 - 65535
       d) 1024 - 65535

    5. What happens when a host receives an ARP reply for an IP
       address that is already in its ARP cache?
       a) The reply is discarded
       b) The existing entry is updated with the new MAC address
       c) A second entry is created for the same IP
       d) The host sends an ARP probe to verify

    Answers: 1-b, 2-c, 3-c, 4-c, 5-b
"""

import struct
from typing import Dict, List, Optional, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: MAC Address Parsing and Validation
# ============================================================================

def parse_mac(mac_str: str) -> Optional[bytes]:
    """
    Parse a MAC address string into 6 bytes.

    Accepted formats:
    - Colon-separated: "AA:BB:CC:DD:EE:FF"
    - Hyphen-separated: "AA-BB-CC-DD-EE-FF"
    - Dot-separated (Cisco): "AABB.CCDD.EEFF"
    - Raw hex (no separator): "AABBCCDDEEFF"

    Case-insensitive. Return None if the string is not a valid MAC.

    >>> parse_mac("00:1A:2B:3C:4D:5E")
    b'\\x00\\x1a+<M^'
    >>> parse_mac("invalid") is None
    True
    """
    # TODO: Implement
    pass


def format_mac(mac_bytes: bytes, style: str = "colon") -> str:
    """
    Format 6 bytes as a MAC address string.

    Styles:
    - "colon": "AA:BB:CC:DD:EE:FF"
    - "hyphen": "AA-BB-CC-DD-EE-FF"
    - "cisco": "AABB.CCDD.EEFF"

    All hex digits should be lowercase.

    >>> format_mac(b'\\x00\\x1a\\x2b\\x3c\\x4d\\x5e', "colon")
    '00:1a:2b:3c:4d:5e'
    """
    # TODO: Implement
    pass


def is_unicast(mac_bytes: bytes) -> bool:
    """
    Return True if the MAC address is unicast (least significant bit
    of the first octet is 0).

    >>> is_unicast(b'\\x00\\x1a\\x2b\\x3c\\x4d\\x5e')
    True
    >>> is_unicast(b'\\xff\\xff\\xff\\xff\\xff\\xff')
    False
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 2: Subnet Calculation from IP/CIDR
# ============================================================================

def ip_to_int(ip_str: str) -> int:
    """
    Convert dotted-decimal IPv4 string to a 32-bit integer.

    >>> ip_to_int("192.168.1.1")
    3232235777
    >>> ip_to_int("10.0.0.1")
    167772161
    """
    # TODO: Implement
    pass


def int_to_ip(ip_int: int) -> str:
    """
    Convert a 32-bit integer to dotted-decimal IPv4 string.

    >>> int_to_ip(3232235777)
    '192.168.1.1'
    """
    # TODO: Implement
    pass


def subnet_info(cidr: str) -> Dict[str, str]:
    """
    Given a CIDR notation string (e.g., "192.168.1.100/24"), return
    a dict with:
    - "network": network address (e.g., "192.168.1.0")
    - "broadcast": broadcast address (e.g., "192.168.1.255")
    - "netmask": subnet mask (e.g., "255.255.255.0")
    - "first_host": first usable host IP
    - "last_host": last usable host IP
    - "num_hosts": number of usable hosts as a string

    >>> info = subnet_info("10.0.1.0/24")
    >>> info["network"]
    '10.0.1.0'
    >>> info["broadcast"]
    '10.0.1.255'
    >>> info["num_hosts"]
    '254'
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 3: ARP Table Simulation
# ============================================================================

class ARPTable:
    """
    Simulate an ARP cache with add, lookup, and age-out functionality.

    Each entry has:
    - IP address (str)
    - MAC address (str, colon-separated)
    - Timestamp of last update (int, seconds since epoch)
    - Entry type: "dynamic" or "static"

    Requirements:
    - add(ip, mac, timestamp, entry_type="dynamic"): Add or update entry
    - lookup(ip) -> Optional[str]: Return MAC for IP, or None
    - age_out(current_time, max_age=300): Remove dynamic entries older
      than max_age seconds. Static entries are never aged out.
    - entries() -> List[Dict]: Return all entries as list of dicts
    """

    def __init__(self):
        # TODO: Initialize
        pass

    def add(self, ip: str, mac: str, timestamp: int,
            entry_type: str = "dynamic") -> None:
        # TODO: Add or update ARP entry
        pass

    def lookup(self, ip: str) -> Optional[str]:
        # TODO: Look up MAC by IP
        pass

    def age_out(self, current_time: int, max_age: int = 300) -> int:
        """Remove stale dynamic entries. Return count of entries removed."""
        # TODO: Implement
        pass

    def entries(self) -> List[Dict]:
        # TODO: Return all entries
        pass


# ============================================================================
# Exercise 4: Same-Subnet Check
# ============================================================================

def same_subnet(ip1: str, ip2: str, prefix_len: int) -> bool:
    """
    Determine if two IPv4 addresses are on the same subnet given a prefix length.

    >>> same_subnet("192.168.1.10", "192.168.1.200", 24)
    True
    >>> same_subnet("192.168.1.10", "192.168.2.10", 24)
    False
    >>> same_subnet("10.0.0.1", "10.0.1.1", 16)
    True
    >>> same_subnet("10.0.0.1", "10.0.1.1", 24)
    False
    """
    # TODO: Implement
    pass


def needs_gateway(src_ip: str, dst_ip: str, prefix_len: int) -> bool:
    """
    Determine if traffic from src_ip to dst_ip needs to go through
    a gateway (i.e., they are on different subnets).

    This is the fundamental routing decision every host makes.

    >>> needs_gateway("10.0.1.5", "10.0.1.200", 24)
    False
    >>> needs_gateway("10.0.1.5", "10.0.2.5", 24)
    True
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 5: Build ARP Frames with struct
# ============================================================================

def build_arp_request(sender_mac: bytes, sender_ip: str,
                      target_ip: str) -> bytes:
    """
    Build a complete ARP request frame (Ethernet header + ARP payload).

    Ethernet header (14 bytes):
    - Destination MAC: FF:FF:FF:FF:FF:FF (broadcast)
    - Source MAC: sender_mac (6 bytes)
    - EtherType: 0x0806 (ARP)

    ARP payload (28 bytes for IPv4 over Ethernet):
    - Hardware type: 1 (Ethernet) - 2 bytes
    - Protocol type: 0x0800 (IPv4) - 2 bytes
    - Hardware address length: 6 - 1 byte
    - Protocol address length: 4 - 1 byte
    - Operation: 1 (request) - 2 bytes
    - Sender hardware address: sender_mac - 6 bytes
    - Sender protocol address: sender_ip - 4 bytes
    - Target hardware address: 00:00:00:00:00:00 - 6 bytes
    - Target protocol address: target_ip - 4 bytes

    Total: 42 bytes

    Return the complete frame as bytes.
    """
    # TODO: Implement using struct.pack
    pass


def parse_arp_frame(frame: bytes) -> Optional[Dict]:
    """
    Parse a 42-byte ARP frame into its components.

    Return a dict with keys:
    - "dst_mac": destination MAC as colon-separated string
    - "src_mac": source MAC as colon-separated string
    - "opcode": 1 for request, 2 for reply
    - "sender_mac": sender hardware address as colon-separated string
    - "sender_ip": sender IP as dotted-decimal string
    - "target_mac": target hardware address as colon-separated string
    - "target_ip": target IP as dotted-decimal string

    Return None if frame is too short or EtherType is not 0x0806.
    """
    # TODO: Implement using struct.unpack
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_parse_mac(mac_str: str) -> Optional[bytes]:
    cleaned = mac_str.strip().lower()
    hex_only = ""

    if ":" in cleaned:
        parts = cleaned.split(":")
        if len(parts) != 6:
            return None
        hex_only = "".join(parts)
    elif "-" in cleaned:
        parts = cleaned.split("-")
        if len(parts) != 6:
            return None
        hex_only = "".join(parts)
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) != 3:
            return None
        hex_only = "".join(parts)
    else:
        hex_only = cleaned

    if len(hex_only) != 12:
        return None
    try:
        return bytes.fromhex(hex_only)
    except ValueError:
        return None


def solution_format_mac(mac_bytes: bytes, style: str = "colon") -> str:
    hex_str = mac_bytes.hex()
    if style == "colon":
        return ":".join(hex_str[i:i+2] for i in range(0, 12, 2))
    elif style == "hyphen":
        return "-".join(hex_str[i:i+2] for i in range(0, 12, 2))
    elif style == "cisco":
        return ".".join(hex_str[i:i+4] for i in range(0, 12, 4))
    raise ValueError(f"Unknown style: {style}")


def solution_is_unicast(mac_bytes: bytes) -> bool:
    return (mac_bytes[0] & 0x01) == 0


def solution_ip_to_int(ip_str: str) -> int:
    parts = ip_str.split(".")
    return (int(parts[0]) << 24) | (int(parts[1]) << 16) | \
           (int(parts[2]) << 8) | int(parts[3])


def solution_int_to_ip(ip_int: int) -> str:
    return f"{(ip_int >> 24) & 0xFF}.{(ip_int >> 16) & 0xFF}." \
           f"{(ip_int >> 8) & 0xFF}.{ip_int & 0xFF}"


def solution_subnet_info(cidr: str) -> Dict[str, str]:
    ip_str, prefix_str = cidr.split("/")
    prefix_len = int(prefix_str)
    ip_int = solution_ip_to_int(ip_str)

    if prefix_len == 32:
        mask = 0xFFFFFFFF
    else:
        mask = ((1 << prefix_len) - 1) << (32 - prefix_len)

    network = ip_int & mask
    broadcast = network | (~mask & 0xFFFFFFFF)
    num_hosts = max(0, broadcast - network - 1)

    return {
        "network": solution_int_to_ip(network),
        "broadcast": solution_int_to_ip(broadcast),
        "netmask": solution_int_to_ip(mask),
        "first_host": solution_int_to_ip(network + 1),
        "last_host": solution_int_to_ip(broadcast - 1),
        "num_hosts": str(num_hosts),
    }


class ARPTableSolution:
    def __init__(self):
        self._table: Dict[str, Dict] = {}

    def add(self, ip: str, mac: str, timestamp: int,
            entry_type: str = "dynamic") -> None:
        self._table[ip] = {
            "ip": ip,
            "mac": mac,
            "timestamp": timestamp,
            "type": entry_type,
        }

    def lookup(self, ip: str) -> Optional[str]:
        entry = self._table.get(ip)
        return entry["mac"] if entry else None

    def age_out(self, current_time: int, max_age: int = 300) -> int:
        stale = [
            ip for ip, entry in self._table.items()
            if entry["type"] == "dynamic"
            and (current_time - entry["timestamp"]) > max_age
        ]
        for ip in stale:
            del self._table[ip]
        return len(stale)

    def entries(self) -> List[Dict]:
        return list(self._table.values())


def solution_same_subnet(ip1: str, ip2: str, prefix_len: int) -> bool:
    mask = ((1 << prefix_len) - 1) << (32 - prefix_len) if prefix_len < 32 else 0xFFFFFFFF
    return (solution_ip_to_int(ip1) & mask) == (solution_ip_to_int(ip2) & mask)


def solution_needs_gateway(src_ip: str, dst_ip: str, prefix_len: int) -> bool:
    return not solution_same_subnet(src_ip, dst_ip, prefix_len)


def _ip_str_to_bytes(ip_str: str) -> bytes:
    parts = ip_str.split(".")
    return bytes(int(p) for p in parts)


def _mac_bytes_to_str(mac: bytes) -> str:
    return ":".join(f"{b:02x}" for b in mac)


def _ip_bytes_to_str(ip: bytes) -> str:
    return ".".join(str(b) for b in ip)


def solution_build_arp_request(sender_mac: bytes, sender_ip: str,
                               target_ip: str) -> bytes:
    dst_mac = b"\xff\xff\xff\xff\xff\xff"
    ethertype = 0x0806

    eth_header = struct.pack("!6s6sH", dst_mac, sender_mac, ethertype)

    hw_type = 1
    proto_type = 0x0800
    hw_len = 6
    proto_len = 4
    opcode = 1
    target_mac = b"\x00\x00\x00\x00\x00\x00"
    sender_ip_bytes = _ip_str_to_bytes(sender_ip)
    target_ip_bytes = _ip_str_to_bytes(target_ip)

    arp_payload = struct.pack(
        "!HHBBH6s4s6s4s",
        hw_type, proto_type, hw_len, proto_len, opcode,
        sender_mac, sender_ip_bytes,
        target_mac, target_ip_bytes,
    )

    return eth_header + arp_payload


def solution_parse_arp_frame(frame: bytes) -> Optional[Dict]:
    if len(frame) < 42:
        return None

    eth_dst, eth_src, ethertype = struct.unpack("!6s6sH", frame[:14])
    if ethertype != 0x0806:
        return None

    fields = struct.unpack("!HHBBH6s4s6s4s", frame[14:42])
    _, _, _, _, opcode = fields[:5]
    s_mac, s_ip, t_mac, t_ip = fields[5:]

    return {
        "dst_mac": _mac_bytes_to_str(eth_dst),
        "src_mac": _mac_bytes_to_str(eth_src),
        "opcode": opcode,
        "sender_mac": _mac_bytes_to_str(s_mac),
        "sender_ip": _ip_bytes_to_str(s_ip),
        "target_mac": _mac_bytes_to_str(t_mac),
        "target_ip": _ip_bytes_to_str(t_ip),
    }


# ============================================================================
# Main: run solutions and verify
# ============================================================================

if __name__ == "__main__":
    print("=== Day 6 Solutions: Addressing Fundamentals ===\n")

    # Exercise 1: MAC parsing
    test_macs = [
        "00:1A:2B:3C:4D:5E",
        "00-1a-2b-3c-4d-5e",
        "001a.2b3c.4d5e",
        "001A2B3C4D5E",
        "invalid",
        "GG:HH:II:JJ:KK:LL",
    ]
    for m in test_macs:
        parsed = solution_parse_mac(m)
        if parsed:
            print(f"  {m:25s} -> {solution_format_mac(parsed)} "
                  f"(unicast={solution_is_unicast(parsed)})")
        else:
            print(f"  {m:25s} -> INVALID")

    # Exercise 2: Subnet info
    print()
    for cidr in ["192.168.1.100/24", "10.0.0.50/16", "172.16.0.1/28"]:
        info = solution_subnet_info(cidr)
        print(f"  {cidr}:")
        for k, v in info.items():
            print(f"    {k}: {v}")

    # Exercise 3: ARP table
    print("\n--- ARP Table ---")
    arp = ARPTableSolution()
    arp.add("10.0.0.1", "aa:bb:cc:dd:ee:01", 1000)
    arp.add("10.0.0.2", "aa:bb:cc:dd:ee:02", 1000)
    arp.add("10.0.0.3", "aa:bb:cc:dd:ee:03", 1000, "static")
    arp.add("10.0.0.4", "aa:bb:cc:dd:ee:04", 1100)
    print(f"  Lookup 10.0.0.1: {arp.lookup('10.0.0.1')}")
    print(f"  Lookup 10.0.0.99: {arp.lookup('10.0.0.99')}")
    removed = arp.age_out(current_time=1400, max_age=300)
    print(f"  Aged out at t=1400 (max_age=300): {removed} entries removed")
    print(f"  Remaining entries: {[e['ip'] for e in arp.entries()]}")

    # Exercise 4: Same subnet
    print("\n--- Subnet Checks ---")
    tests = [
        ("192.168.1.10", "192.168.1.200", 24, True),
        ("192.168.1.10", "192.168.2.10", 24, False),
        ("10.0.0.1", "10.0.1.1", 16, True),
        ("10.0.0.1", "10.0.1.1", 24, False),
    ]
    for ip1, ip2, pfx, expected in tests:
        result = solution_same_subnet(ip1, ip2, pfx)
        status = "OK" if result == expected else "FAIL"
        print(f"  [{status}] {ip1} & {ip2} /{pfx} -> same_subnet={result}")

    # Exercise 5: ARP frame
    print("\n--- ARP Frame ---")
    sender_mac = b"\x00\x1a\x2b\x3c\x4d\x5e"
    frame = solution_build_arp_request(sender_mac, "192.168.1.10", "192.168.1.1")
    print(f"  Frame length: {len(frame)} bytes")
    parsed = solution_parse_arp_frame(frame)
    if parsed:
        for k, v in parsed.items():
            print(f"    {k}: {v}")
