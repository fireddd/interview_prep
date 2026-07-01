#!/usr/bin/env python3
"""
Exercise Day 34: Multicast Concepts
====================================

Multicast delivers data one-to-many efficiently. In HFT, exchange feeds
(CME, NYSE Arca, OPRA) use multicast to push market data to all
subscribers simultaneously, avoiding per-subscriber unicast overhead.

Key concepts:
- Class D range (224.0.0.0 - 239.255.255.255)
- Multicast MAC mapping (01:00:5E:xx:xx:xx) with 32:1 ambiguity
- TTL scoping for multicast distribution
- ASM vs SSM (Source-Specific Multicast)

Instructions:
1. Answer the quiz questions, then check answers below.
2. Implement each exercise function following the TODO.
3. Compare with solution functions. Run this file to verify.
"""

import ipaddress
from collections import defaultdict
from typing import Dict, List, Set
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ SECTION
# =============================================================================
QUIZ = """
Q1: What is the Class D multicast address range in IPv4?
    A) 192.0.0.0 - 223.255.255.255  B) 224.0.0.0 - 239.255.255.255
    C) 240.0.0.0 - 255.255.255.255  D) 220.0.0.0 - 239.255.255.255

Q2: How many bits of the IP are used in multicast MAC mapping?
    A) 32 (full IP)   B) 28 (all Class D bits)
    C) 23 (low-order) D) 16 (last two octets)

Q3: What TTL restricts multicast to the same subnet only?
    A) 0   B) 1   C) 15   D) 32

Q4: What distinguishes SSM from ASM?
    A) SSM uses a different Class D range
    B) SSM receivers specify the source address when joining
    C) SSM does not use IGMP
    D) SSM only works with IPv6

Q5: Which address is reserved for "all hosts on this subnet"?
    A) 224.0.0.0   B) 224.0.0.1   C) 224.0.0.2   D) 224.0.1.1
"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================
QUIZ_ANSWERS = """
Q1: B) 224.0.0.0 - 239.255.255.255
    First 4 bits = 1110, giving range 224-239. These identify groups, not hosts.

Q2: C) 23 bits (low-order)
    MAC prefix 01:00:5E with high bit of next byte fixed to 0 leaves 23 bits.
    5 bits are lost, creating 32:1 ambiguity.

Q3: B) 1
    TTL=1 prevents router forwarding, confining traffic to the local subnet.

Q4: B) SSM receivers specify the source address when joining
    IGMPv3 joins (S,G) pairs, eliminating rendezvous points. HFT feeds
    use SSM so receivers only accept data from the exchange source IP.

Q5: B) 224.0.0.1
    All multicast-capable hosts must join 224.0.0.1. 224.0.0.2 = all routers.
"""

# =============================================================================
# EXERCISES
# =============================================================================

def exercise_1(ip_str: str) -> str:
    """
    Classify a multicast address into its scope.

    Return one of: "not_multicast", "link_local" (224.0.0.0/24),
    "ssm" (232.0.0.0/8), "admin_scoped" (239.0.0.0/8), "global" (other Class D).

    TODO: Parse the IP and return the correct scope string.
    """
    pass


def exercise_2(ip_str: str) -> str:
    """
    Compute multicast MAC from Class D IP.

    Map low-order 23 bits of IP into 01:00:5e:XX:XX:XX format.
    Example: 239.1.2.3 -> 01:00:5e:01:02:03
    Raise ValueError if not a valid multicast address.

    TODO: Extract low 23 bits, format as lowercase hex MAC string.
    """
    pass


def exercise_3(ttl: int) -> str:
    """
    Return multicast scope for a TTL value.

    0=restricted, 1=link_local, 2-15=site_local, 16-31=region_local,
    32-63=continent_local, 64-127=continent_to_continent, 128-255=global.
    Raise ValueError if TTL outside 0-255.

    TODO: Implement the TTL-to-scope mapping.
    """
    pass


def exercise_4():
    """
    Multicast Group Manager class with methods:
    - join(group_ip, interface) -> bool (True if new, ValueError if not multicast)
    - leave(group_ip, interface) -> bool (True if removed)
    - members(group_ip) -> Set[str]
    - groups_for_interface(interface) -> Set[str]
    - active_groups() -> sorted List[str] of groups with members

    TODO: Implement the MulticastGroupManager class.
    """
    pass


def exercise_5(ip_list: List[str]) -> Dict[str, List[str]]:
    """
    Detect multicast MAC collisions (32:1 ambiguity).

    Return dict of MAC -> sorted list of IPs, only for MACs with >1 IP.

    TODO: Compute MAC for each IP, group by MAC, return collisions only.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(ip_str: str) -> str:
    """Classify a multicast address into its scope."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
    except (ipaddress.AddressValueError, ValueError):
        return "not_multicast"

    if not addr.is_multicast:
        return "not_multicast"

    first_octet = int(ip_str.split(".")[0])
    ip_int = int(addr)

    if (ip_int & 0xFFFFFF00) == 0xE0000000:
        return "link_local"
    if first_octet == 232:
        return "ssm"
    if first_octet == 239:
        return "admin_scoped"
    return "global"


def solution_2(ip_str: str) -> str:
    """Compute the multicast MAC address for a given Class D IP."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
    except (ipaddress.AddressValueError, ValueError) as exc:
        raise ValueError(f"Invalid IP address: {ip_str}") from exc
    if not addr.is_multicast:
        raise ValueError(f"Not a multicast address: {ip_str}")

    ip_int = int(addr)
    low_23 = ip_int & 0x007FFFFF
    b3 = (low_23 >> 16) & 0x7F
    b4 = (low_23 >> 8) & 0xFF
    b5 = low_23 & 0xFF
    return f"01:00:5e:{b3:02x}:{b4:02x}:{b5:02x}"


def solution_3(ttl: int) -> str:
    """Return the multicast scope for a given TTL value."""
    if ttl < 0 or ttl > 255:
        raise ValueError(f"TTL must be 0-255, got {ttl}")
    if ttl == 0:
        return "restricted"
    if ttl == 1:
        return "link_local"
    if ttl <= 15:
        return "site_local"
    if ttl <= 31:
        return "region_local"
    if ttl <= 63:
        return "continent_local"
    if ttl <= 127:
        return "continent_to_continent"
    return "global"


class MulticastGroupManager:
    """Tracks multicast group membership across interfaces."""

    def __init__(self):
        self._groups: Dict[str, Set[str]] = defaultdict(set)

    def _validate(self, group_ip: str) -> None:
        addr = ipaddress.IPv4Address(group_ip)
        if not addr.is_multicast:
            raise ValueError(f"Not a multicast address: {group_ip}")

    def join(self, group_ip: str, interface: str) -> bool:
        self._validate(group_ip)
        if interface in self._groups[group_ip]:
            return False
        self._groups[group_ip].add(interface)
        return True

    def leave(self, group_ip: str, interface: str) -> bool:
        if interface in self._groups.get(group_ip, set()):
            self._groups[group_ip].discard(interface)
            if not self._groups[group_ip]:
                del self._groups[group_ip]
            return True
        return False

    def members(self, group_ip: str) -> Set[str]:
        return set(self._groups.get(group_ip, set()))

    def groups_for_interface(self, interface: str) -> Set[str]:
        return {g for g, ifaces in self._groups.items() if interface in ifaces}

    def active_groups(self) -> List[str]:
        return sorted(g for g, ifaces in self._groups.items() if ifaces)


def solution_4():
    """Demonstrate the MulticastGroupManager."""
    mgr = MulticastGroupManager()
    feeds = [
        ("233.1.2.1", "eth0"),   # CME ES futures feed A
        ("233.1.2.2", "eth0"),   # CME ES futures feed B
        ("233.1.2.1", "eth1"),   # Same feed on backup NIC
        ("233.5.10.1", "eth0"),  # NYSE Arca equities
    ]
    for group, iface in feeds:
        is_new = mgr.join(group, iface)
        print(f"  join({group}, {iface}): {'NEW' if is_new else 'dup'}")

    dup = mgr.join("233.1.2.1", "eth0")
    print(f"  join(233.1.2.1, eth0) again: {'NEW' if dup else 'duplicate'}")
    print(f"  Members of 233.1.2.1: {mgr.members('233.1.2.1')}")
    print(f"  Groups for eth0: {sorted(mgr.groups_for_interface('eth0'))}")
    print(f"  Active groups: {mgr.active_groups()}")

    mgr.leave("233.1.2.1", "eth0")
    print(f"  After eth0 leaves 233.1.2.1: {mgr.members('233.1.2.1')}")

    try:
        mgr.join("10.0.0.1", "eth0")
    except ValueError as e:
        print(f"  Rejected non-multicast: {e}")
    return mgr


def solution_5(ip_list: List[str]) -> Dict[str, List[str]]:
    """Detect multicast address collisions (32:1 MAC ambiguity)."""
    mac_to_ips: Dict[str, List[str]] = defaultdict(list)
    for ip_str in ip_list:
        mac_to_ips[solution_2(ip_str)].append(ip_str)
    return {mac: sorted(ips) for mac, ips in mac_to_ips.items() if len(ips) > 1}


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 34: Multicast Concepts")
    print("=" * 60)

    # Solution 1: Address classification
    print("\n--- Solution 1: Multicast Address Classification ---")
    for ip in ["224.0.0.1", "224.0.0.251", "232.1.1.1", "233.1.2.3",
               "239.192.0.1", "239.255.255.250", "10.0.0.1", "225.1.1.1"]:
        print(f"  {ip:>20s} -> {solution_1(ip)}")

    # Solution 2: MAC mapping
    print("\n--- Solution 2: Multicast MAC Computation ---")
    for ip in ["224.0.0.1", "239.1.2.3", "224.128.1.1", "233.1.2.3", "239.255.0.1"]:
        print(f"  {ip:>20s} -> {solution_2(ip)}")

    # Solution 3: TTL scoping
    print("\n--- Solution 3: TTL Scope Checker ---")
    for ttl in [0, 1, 5, 15, 16, 31, 32, 64, 128, 255]:
        print(f"  TTL {ttl:>3d} -> {solution_3(ttl)}")

    # Solution 4: Group manager
    print("\n--- Solution 4: Multicast Group Manager ---")
    solution_4()

    # Solution 5: Collision detection
    print("\n--- Solution 5: Address Collision Detection ---")
    collision_ips = [
        "225.1.1.1", "225.129.1.1", "226.1.1.1",  # share 01:00:5e:01:01:01
        "233.1.2.3", "234.1.2.3",                   # share MAC
        "239.192.0.1", "238.64.0.1",                # share MAC
    ]
    collisions = solution_5(collision_ips)
    for mac, ips in sorted(collisions.items()):
        print(f"  MAC {mac} <- {ips}")

    # Demonstrate 32:1 ambiguity
    print("\n  32:1 ambiguity demo (all map to 01:00:5e:01:01:01):")
    ambiguous = []
    for high_bits in range(32):
        first_octet = 224 + (high_bits >> 1)
        second_octet = ((high_bits & 1) << 7) | 1
        ambiguous.append(f"{first_octet}.{second_octet}.1.1")
    for ip in ambiguous[:4]:
        print(f"    {ip:>20s} -> {solution_2(ip)}")
    print(f"    {'... (32 total)':>20s}")

    print("\n" + "=" * 60)
    print("All solutions executed successfully.")
    print("=" * 60)
