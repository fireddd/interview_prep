#!/usr/bin/env python3
"""
Day 16 — Subnetting & CIDR: The Mathematics of Network Partitioning
=====================================================================

Topic: Subnet masks, CIDR notation, VLSM, supernetting, subnetting exercises

This module implements all IP/subnet math from scratch using integer bitwise
operations. No `ipaddress` module — we do it the way routers actually do it.

HFT RELEVANCE: In co-location environments, microseconds matter. Network
engineers at HFT firms design flat, minimal-hop L2 topologies within
subnets to avoid routing overhead. Understanding subnetting is essential
for designing the low-latency network segments that connect matching
engines, market data feeds, and order gateways.

==========================================================================
1. CLASSFUL vs CLASSLESS ADDRESSING
==========================================================================

The original internet used classful addressing (RFC 791, 1981):

  Class A:  0xxxxxxx . host . host . host    /8    16M hosts   (1.0.0.0 – 126.255.255.255)
  Class B:  10xxxxxx . xxxxxx . host . host   /16   65K hosts   (128.0.0.0 – 191.255.255.255)
  Class C:  110xxxxx . xxxxxxx . xxxxxxx . host /24  254 hosts  (192.0.0.0 – 223.255.255.255)
  Class D:  1110xxxx  (multicast)
  Class E:  1111xxxx  (reserved/experimental)

Problem: A company needing 300 hosts got a Class B (/16) with 65,534 usable
addresses — wasting 65,234 addresses. This exhausted the IPv4 space rapidly.

Solution: CIDR (Classless Inter-Domain Routing, RFC 4632) decoupled the
prefix length from the IP class, allowing arbitrary prefix boundaries.

==========================================================================
2. SUBNET MASK AS A BITMASK
==========================================================================

A subnet mask is a 32-bit value where leading 1s identify the network
portion and trailing 0s identify the host portion.

  IP Address:    192.168.1.100   = 11000000.10101000.00000001.01100100
  Subnet Mask:   255.255.255.0   = 11111111.11111111.11111111.00000000
                                    ──────── network ────────  ─ host ─

  Network Addr = IP AND Mask     = 11000000.10101000.00000001.00000000
                                  = 192.168.1.0

==========================================================================
3. CIDR NOTATION
==========================================================================

CIDR notation appends the prefix length after a slash:

  /24  =  255.255.255.0     (256 addresses, 254 usable)
  /25  =  255.255.255.128   (128 addresses, 126 usable)
  /26  =  255.255.255.192   (64 addresses, 62 usable)
  /27  =  255.255.255.224   (32 addresses, 30 usable)
  /28  =  255.255.255.240   (16 addresses, 14 usable)
  /29  =  255.255.255.248   (8 addresses, 6 usable)
  /30  =  255.255.255.252   (4 addresses, 2 usable)  <-- point-to-point links
  /31  =  255.255.255.254   (2 addresses, RFC 3021)   <-- HFT p2p preferred
  /32  =  255.255.255.255   (1 address, host route)

==========================================================================
4. NETWORK, BROADCAST, AND USABLE HOST RANGE
==========================================================================

  Given: 192.168.1.0/26

  ┌─────────────────────────────────────────────────────────────┐
  │  Network bits (26)                 │    Host bits (6)       │
  │  11000000.10101000.00000001.00     │    000000              │
  └─────────────────────────────────────────────────────────────┘

  Network address (all host bits 0):    192.168.1.0
  First usable host:                    192.168.1.1
  Last usable host:                     192.168.1.62
  Broadcast address (all host bits 1):  192.168.1.63
  Usable hosts = 2^6 - 2 = 62

  Formula:  hosts = 2^(32 - prefix) - 2
            (subtract 2 for network and broadcast addresses)

==========================================================================
5. VLSM — VARIABLE-LENGTH SUBNET MASKING
==========================================================================

VLSM allows different subnets within the same address space to have
different prefix lengths. This eliminates waste from fixed-size subnets.

  Example: Given 10.0.0.0/24, allocate for departments:
    Dept A: 100 hosts  -> needs /25 (128 addrs, 126 usable)
    Dept B: 50 hosts   -> needs /26 (64 addrs, 62 usable)
    Dept C: 25 hosts   -> needs /27 (32 addrs, 30 usable)
    Dept D: 10 hosts   -> needs /28 (16 addrs, 14 usable)

  Algorithm: Sort requirements largest-first, allocate sequentially.

  HFT NOTE: VLSM is used in co-lo to right-size subnets for different
  functional zones: market data (many listeners), order entry (few
  endpoints), management (monitoring/IPMI), each with optimal sizing.

==========================================================================
6. SUPERNETTING / ROUTE AGGREGATION
==========================================================================

Supernetting is the inverse of subnetting: combining multiple contiguous
smaller prefixes into a single larger prefix.

  192.168.0.0/24 ─┐
  192.168.1.0/24 ─┤── Aggregate to 192.168.0.0/22
  192.168.2.0/24 ─┤
  192.168.3.0/24 ─┘

  Requirements for aggregation:
  1. Subnets must be contiguous
  2. Number of subnets must be a power of 2
  3. First subnet's network address must be divisible by total size

  HFT NOTE: Route aggregation reduces routing table size, which directly
  impacts route lookup latency in hardware forwarding ASICs.

==========================================================================
7. SUBNETTING MATH SHORTCUTS (INTERVIEW TRICKS)
==========================================================================

  Magic Number Method:
    Given mask octet value M, the "magic number" = 256 - M
    Subnets increment by the magic number in that octet.

    Example: /26 -> mask 255.255.255.192 -> magic = 256 - 192 = 64
    Subnets: .0, .64, .128, .192

  Powers of 2 table (memorize for interviews):
    2^1=2   2^2=4   2^3=8   2^4=16  2^5=32
    2^6=64  2^7=128 2^8=256 2^9=512 2^10=1024

  Quick prefix selection: need N hosts -> prefix = 32 - ceil(log2(N+2))

==========================================================================
8. SUBNET MASK DIAGRAM
==========================================================================

  32-bit IPv4 address:
  ┌────────┬────────┬────────┬────────┐
  │ Octet1 │ Octet2 │ Octet3 │ Octet4 │
  └────────┴────────┴────────┴────────┘

  /20 subnet mask:
  ┌────────┬────────┬────────┬────────┐
  │11111111│11111111│11110000│00000000│
  │  255   │  255   │  240   │   0    │
  └────────┴────────┴────────┴────────┘
  ├── 20 network bits ──┤── 12 host bits ──┤
                          2^12 = 4096 addrs
                          4094 usable hosts

==========================================================================
INTERVIEW QUESTIONS
==========================================================================

Q1: Given 192.168.1.0/26, how many subnets can you create from a /24
    and how many hosts per subnet?

A1: A /24 has 8 host bits. A /26 borrows 2 more bits for subnetting.
    Number of subnets = 2^2 = 4 subnets (from the /24).
    Hosts per subnet = 2^6 - 2 = 62 usable hosts.
    The four subnets are: 192.168.1.0/26, 192.168.1.64/26,
    192.168.1.128/26, 192.168.1.192/26.

Q2: What is the broadcast address of 10.1.1.130/25?

A2: /25 means the mask is 255.255.255.128. The network address is
    10.1.1.128 (since 130 AND 128 = 128). Host bits = 7, so the
    broadcast is 10.1.1.128 + 127 = 10.1.1.255.

Q3: How do you do VLSM allocation for departments needing
    100, 50, 25, and 10 hosts?

A3: Sort largest first. For 100 hosts: need 128 addresses -> /25.
    For 50 hosts: need 64 addresses -> /26. For 25 hosts: need 32
    addresses -> /27. For 10 hosts: need 16 addresses -> /28.
    Allocate sequentially from the start of the available block,
    ensuring each subnet starts on a proper boundary.

Q4: What is supernetting and when is it used?

A4: Supernetting (route aggregation) combines multiple contiguous
    subnets into a single, shorter prefix. It is used to reduce
    routing table size and minimize BGP update traffic. For example,
    four contiguous /24s can be aggregated into a single /22.
    Requirements: contiguous addresses, power-of-2 count, and the
    first address must be aligned to the aggregate boundary.

Q5: Why is subnetting important for HFT co-location network design?

A5: In HFT co-lo, subnetting controls broadcast domains. Smaller
    subnets mean fewer hosts sharing a broadcast domain, reducing
    broadcast storms and ARP traffic that can cause jitter. Separate
    subnets for market data (multicast), order entry, risk checks,
    and management traffic provide isolation. /31 subnets are used
    for point-to-point links between switches and servers to minimize
    wasted addresses and reduce the attack surface.

Q6: Can two hosts on different subnets communicate without a router?

A6: No. When a host determines (via AND with its subnet mask) that
    the destination is on a different subnet, it sends the packet to
    its default gateway (a router). Even if both hosts are on the
    same physical wire, L3 routing is required. This is why HFT
    networks keep latency-critical paths within the same subnet to
    avoid the router hop penalty.

Q7: What is the difference between /30 and /31 for point-to-point
    links, and which does HFT prefer?

A7: /30 provides 4 addresses (2 usable) — wastes network + broadcast.
    /31 (RFC 3021) provides 2 addresses, both usable — no network or
    broadcast address on a point-to-point link. HFT prefers /31 for
    switch-to-server links: it halves address consumption and there
    is no broadcast overhead on a two-device segment.
"""

import struct
import socket
import math

# =============================================================================
# Core IP Arithmetic Utilities (all manual, no ipaddress module)
# =============================================================================

# HFT NOTE: Real hardware does these as single-cycle ALU operations.
# Understanding the bitwise math helps debug FPGA-based packet filters.


def ip_to_int(ip_str: str) -> int:
    """Convert dotted-decimal IP string to 32-bit unsigned integer."""
    octets = ip_str.split(".")
    if len(octets) != 4:
        raise ValueError(f"Invalid IP address: {ip_str}")
    result = 0
    for octet in octets:
        val = int(octet)
        if val < 0 or val > 255:
            raise ValueError(f"Octet out of range: {val}")
        result = (result << 8) | val
    return result


def int_to_ip(ip_int: int) -> str:
    """Convert 32-bit unsigned integer to dotted-decimal IP string."""
    return "{}.{}.{}.{}".format(
        (ip_int >> 24) & 0xFF,
        (ip_int >> 16) & 0xFF,
        (ip_int >> 8) & 0xFF,
        ip_int & 0xFF,
    )


def prefix_to_mask_int(prefix: int) -> int:
    """Convert CIDR prefix length to 32-bit mask integer.

    /24 -> 0xFFFFFF00 = 4294967040
    /0  -> 0x00000000
    /32 -> 0xFFFFFFFF
    """
    if prefix == 0:
        return 0
    return ((1 << 32) - 1) << (32 - prefix) & 0xFFFFFFFF


def mask_int_to_prefix(mask_int: int) -> int:
    """Convert mask integer to prefix length by counting leading 1s."""
    count = 0
    for i in range(31, -1, -1):
        if mask_int & (1 << i):
            count += 1
        else:
            break
    return count


def mask_to_dotted(prefix: int) -> str:
    """Convert prefix length to dotted-decimal subnet mask."""
    return int_to_ip(prefix_to_mask_int(prefix))


def network_address(ip_int: int, mask_int: int) -> int:
    """Compute network address: IP AND mask."""
    return ip_int & mask_int


def broadcast_address(network_int: int, prefix: int) -> int:
    """Compute broadcast address: network OR (inverse mask)."""
    host_bits = 32 - prefix
    inverse_mask = (1 << host_bits) - 1
    return network_int | inverse_mask


def usable_hosts(prefix: int) -> int:
    """Number of usable host addresses for a given prefix.

    For /31 (point-to-point, RFC 3021): 2 usable
    For /32 (host route): 1 usable
    For all others: 2^(32-prefix) - 2
    """
    host_bits = 32 - prefix
    total = 1 << host_bits
    if prefix >= 31:
        return total  # /31 = 2, /32 = 1
    return total - 2


def min_prefix_for_hosts(num_hosts: int) -> int:
    """Find the smallest prefix (largest subnet) that fits num_hosts usable.

    Uses formula: prefix = 32 - ceil(log2(num_hosts + 2))
    The +2 accounts for network and broadcast addresses.
    """
    if num_hosts <= 0:
        return 32
    needed = num_hosts + 2  # network + broadcast
    # Find smallest power of 2 >= needed
    host_bits = math.ceil(math.log2(needed)) if needed > 1 else 1
    return 32 - host_bits


def ip_to_binary_str(ip_int: int) -> str:
    """Format a 32-bit int as dotted binary for display."""
    return ".".join(
        format((ip_int >> (24 - i * 8)) & 0xFF, "08b") for i in range(4)
    )


def parse_cidr(cidr_str: str):
    """Parse 'a.b.c.d/prefix' into (ip_int, prefix)."""
    parts = cidr_str.split("/")
    ip_int = ip_to_int(parts[0])
    prefix = int(parts[1])
    return ip_int, prefix


# =============================================================================
# Demo 1: Subnet Calculator
# =============================================================================


def demo_subnet_calculator():
    """Given IP + CIDR prefix, compute all subnet details.

    HFT CONTEXT: When provisioning a new co-lo rack, network engineers
    must quickly determine usable ranges for assigning IPs to servers,
    switches, and FPGA NICs. This is daily work.
    """
    print("=" * 70)
    print("DEMO 1: Subnet Calculator")
    print("=" * 70)

    test_cases = [
        "192.168.1.100/24",
        "10.0.0.50/20",
        "172.16.5.130/26",
        "10.255.255.254/30",  # HFT: typical point-to-point link
        "192.168.0.1/31",     # HFT: RFC 3021 point-to-point
    ]

    for cidr in test_cases:
        ip_int, prefix = parse_cidr(cidr)
        mask_int = prefix_to_mask_int(prefix)
        net_int = network_address(ip_int, mask_int)
        bcast_int = broadcast_address(net_int, prefix)
        hosts = usable_hosts(prefix)

        print(f"\n  Input:           {cidr}")
        print(f"  IP (binary):     {ip_to_binary_str(ip_int)}")
        print(f"  Subnet Mask:     {mask_to_dotted(prefix)} (/{prefix})")
        print(f"  Mask (binary):   {ip_to_binary_str(mask_int)}")
        print(f"  Network Address: {int_to_ip(net_int)}")
        print(f"  Broadcast Addr:  {int_to_ip(bcast_int)}")

        if prefix < 31:
            first_host = net_int + 1
            last_host = bcast_int - 1
            print(f"  First Usable:    {int_to_ip(first_host)}")
            print(f"  Last Usable:     {int_to_ip(last_host)}")
        elif prefix == 31:
            # RFC 3021: both addresses usable on point-to-point
            print(f"  Host A:          {int_to_ip(net_int)}")
            print(f"  Host B:          {int_to_ip(net_int + 1)}")
        else:
            print(f"  Host route:      {int_to_ip(net_int)}")

        print(f"  Usable Hosts:    {hosts}")
        print(f"  Total Addresses: {1 << (32 - prefix)}")


# =============================================================================
# Demo 2: VLSM Allocator
# =============================================================================


def demo_vlsm_allocator():
    """Allocate variable-sized subnets from a parent network.

    HFT CONTEXT: A trading floor might need:
      - 100 IPs for market data servers (high-bandwidth multicast receivers)
      - 50 IPs for strategy servers (order generators)
      - 25 IPs for risk/compliance monitoring
      - 10 IPs for management/IPMI interfaces
    VLSM ensures no address waste across these different-sized segments.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: VLSM Allocator")
    print("=" * 70)

    parent_network = "10.0.0.0/24"
    requirements = [
        ("Market Data Servers", 100),
        ("Strategy Servers", 50),
        ("Risk/Compliance", 25),
        ("Management/IPMI", 10),
    ]

    parent_ip, parent_prefix = parse_cidr(parent_network)
    parent_mask = prefix_to_mask_int(parent_prefix)
    parent_net = network_address(parent_ip, parent_mask)
    parent_total = 1 << (32 - parent_prefix)

    print(f"\n  Parent Network:  {parent_network}")
    print(f"  Total Addresses: {parent_total}")
    print(f"\n  Requirements (sorted largest first):")

    # Sort requirements largest first (VLSM algorithm)
    sorted_reqs = sorted(requirements, key=lambda x: x[1], reverse=True)

    for name, hosts in sorted_reqs:
        prefix = min_prefix_for_hosts(hosts)
        print(f"    {name}: {hosts} hosts -> need /{prefix} "
              f"({1 << (32 - prefix)} addresses)")

    # Allocate sequentially
    current_offset = 0
    allocations = []

    print(f"\n  Allocation Results:")
    print(f"  {'Department':<25} {'Subnet':<22} {'Usable Range':<35} {'Hosts'}")
    print(f"  {'-'*25} {'-'*22} {'-'*35} {'-'*5}")

    for name, hosts_needed in sorted_reqs:
        prefix = min_prefix_for_hosts(hosts_needed)
        block_size = 1 << (32 - prefix)

        # Align to block boundary
        if current_offset % block_size != 0:
            current_offset += block_size - (current_offset % block_size)

        if current_offset + block_size > parent_total:
            print(f"  ERROR: Not enough space for {name}!")
            continue

        subnet_net = parent_net + current_offset
        subnet_bcast = subnet_net + block_size - 1
        first_usable = subnet_net + 1
        last_usable = subnet_bcast - 1
        num_usable = block_size - 2

        subnet_str = f"{int_to_ip(subnet_net)}/{prefix}"
        range_str = f"{int_to_ip(first_usable)} - {int_to_ip(last_usable)}"

        print(f"  {name:<25} {subnet_str:<22} {range_str:<35} {num_usable}")
        allocations.append((name, subnet_net, prefix, block_size))
        current_offset += block_size

    used = current_offset
    remaining = parent_total - used
    print(f"\n  Space used:      {used}/{parent_total} addresses "
          f"({100*used/parent_total:.1f}%)")
    print(f"  Space remaining: {remaining} addresses")


# =============================================================================
# Demo 3: Supernetting Checker
# =============================================================================


def demo_supernetting_checker():
    """Check if a list of subnets can be aggregated into a supernet.

    HFT CONTEXT: Route aggregation reduces the size of routing tables in
    exchange fabric switches. Fewer routes = faster longest-prefix-match
    lookups in TCAM, directly reducing forwarding latency. This matters
    when every nanosecond counts in the path from NIC to matching engine.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: Supernetting / Route Aggregation Checker")
    print("=" * 70)

    test_cases = [
        # (description, list of CIDR strings)
        (
            "Four contiguous /24s (should aggregate to /22)",
            ["192.168.0.0/24", "192.168.1.0/24",
             "192.168.2.0/24", "192.168.3.0/24"],
        ),
        (
            "Two contiguous /25s (should aggregate to /24)",
            ["10.1.1.0/25", "10.1.1.128/25"],
        ),
        (
            "Non-contiguous /24s (cannot aggregate)",
            ["172.16.0.0/24", "172.16.2.0/24"],
        ),
        (
            "Misaligned start (cannot aggregate cleanly)",
            ["192.168.1.0/24", "192.168.2.0/24",
             "192.168.3.0/24", "192.168.4.0/24"],
        ),
    ]

    for description, subnets in test_cases:
        print(f"\n  Test: {description}")
        print(f"  Input subnets: {', '.join(subnets)}")

        # Parse all subnets
        parsed = []
        for s in subnets:
            ip_int, prefix = parse_cidr(s)
            mask_int = prefix_to_mask_int(prefix)
            net_int = network_address(ip_int, mask_int)
            parsed.append((net_int, prefix))

        # All must have the same prefix length for simple aggregation
        prefixes = set(p for _, p in parsed)
        if len(prefixes) != 1:
            print("  Result: CANNOT aggregate — mixed prefix lengths")
            continue

        original_prefix = parsed[0][1]
        count = len(parsed)

        # Count must be a power of 2
        if count == 0 or (count & (count - 1)) != 0:
            print(f"  Result: CANNOT aggregate — count ({count}) "
                  f"is not a power of 2")
            continue

        # Sort by network address
        parsed.sort(key=lambda x: x[0])

        # Check contiguity
        block_size = 1 << (32 - original_prefix)
        contiguous = True
        for i in range(1, len(parsed)):
            expected = parsed[i - 1][0] + block_size
            if parsed[i][0] != expected:
                contiguous = False
                break

        if not contiguous:
            print("  Result: CANNOT aggregate — subnets are not contiguous")
            continue

        # Compute aggregate prefix
        bits_to_remove = int(math.log2(count))
        new_prefix = original_prefix - bits_to_remove

        # Check alignment: first network must be aligned to new block size
        new_block_size = 1 << (32 - new_prefix)
        first_net = parsed[0][0]

        if first_net % new_block_size != 0:
            print(f"  Result: CANNOT aggregate — first network "
                  f"{int_to_ip(first_net)} is not aligned to /{new_prefix} "
                  f"boundary (must be multiple of {new_block_size})")
            continue

        aggregate = f"{int_to_ip(first_net)}/{new_prefix}"
        print(f"  Result: CAN aggregate -> {aggregate}")
        print(f"          {count} x /{original_prefix} -> 1 x /{new_prefix}")
        print(f"          Routing table reduction: {count} entries -> 1 entry")


# =============================================================================
# Demo 4: IP-in-Subnet Checker
# =============================================================================


def demo_ip_in_subnet_checker():
    """Check if an IP address belongs to a given subnet using bitwise AND.

    HFT CONTEXT: Packet filtering in FPGA-based NICs uses exactly this
    operation — a bitwise AND of the incoming packet's destination IP with
    a configured mask, compared against the network address. This runs in
    a single clock cycle in hardware.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: IP-in-Subnet Membership Checker")
    print("=" * 70)

    test_cases = [
        # (IP, subnet CIDR, expected result)
        ("192.168.1.50", "192.168.1.0/24", True),
        ("192.168.2.1", "192.168.1.0/24", False),
        ("10.0.0.255", "10.0.0.0/24", True),    # broadcast addr is in subnet
        ("10.0.1.0", "10.0.0.0/24", False),
        ("172.16.5.130", "172.16.5.128/26", True),
        ("172.16.5.200", "172.16.5.128/26", True),  # .128-.191 is the range? let's check
        ("172.16.5.192", "172.16.5.128/26", False),
        ("10.1.1.1", "10.1.1.0/31", True),      # RFC 3021 point-to-point
        ("10.1.1.2", "10.1.1.0/31", False),
    ]

    print(f"\n  {'IP Address':<20} {'Subnet':<22} {'In Subnet?':<12} {'Explanation'}")
    print(f"  {'-'*20} {'-'*22} {'-'*12} {'-'*40}")

    for ip_str, subnet_cidr, _ in test_cases:
        ip_int = ip_to_int(ip_str)
        subnet_ip, prefix = parse_cidr(subnet_cidr)
        mask_int = prefix_to_mask_int(prefix)
        subnet_net = network_address(subnet_ip, mask_int)

        # The actual check: (IP AND mask) == network_address
        result_net = ip_int & mask_int
        in_subnet = result_net == subnet_net

        explanation = (
            f"{ip_str} AND {mask_to_dotted(prefix)} = {int_to_ip(result_net)}"
            f" {'==' if in_subnet else '!='} {int_to_ip(subnet_net)}"
        )

        status = "YES" if in_subnet else "NO"
        print(f"  {ip_str:<20} {subnet_cidr:<22} {status:<12} {explanation}")


# =============================================================================
# Demo 5: Subnetting Speed Drill
# =============================================================================


def demo_subnetting_speed_drill():
    """Generate random subnetting problems with solutions.

    HFT CONTEXT: In trading firm interviews, you may be asked to solve
    subnetting problems on a whiteboard in under 60 seconds. These drills
    build the mental math fluency needed to ace those questions and to
    quickly troubleshoot production network issues during market hours.

    Uses deterministic seeding for reproducible output.
    """
    import random

    print("\n" + "=" * 70)
    print("DEMO 5: Subnetting Speed Drill (Interview Practice)")
    print("=" * 70)

    rng = random.Random(42)  # Deterministic seed for consistent output

    # Problem types
    problems = []

    # Type 1: "Given IP/prefix, find network and broadcast"
    for _ in range(2):
        octets = [rng.randint(1, 223), rng.randint(0, 255),
                  rng.randint(0, 255), rng.randint(1, 254)]
        prefix = rng.choice([20, 22, 24, 25, 26, 27, 28])
        ip_str = ".".join(str(o) for o in octets)
        problems.append(("net_bcast", ip_str, prefix))

    # Type 2: "How many usable hosts in /prefix?"
    for prefix in [21, 26, 29, 30]:
        problems.append(("host_count", None, prefix))

    # Type 3: "What prefix do you need for N hosts?"
    for hosts in [500, 100, 14, 6]:
        problems.append(("prefix_for_hosts", None, hosts))

    print(f"\n  Generating {len(problems)} practice problems...\n")

    for i, (ptype, ip_str, value) in enumerate(problems, 1):
        print(f"  Problem {i}:")

        if ptype == "net_bcast":
            print(f"    Given {ip_str}/{value}, find the network address, "
                  f"broadcast address, and usable host range.\n")

            ip_int = ip_to_int(ip_str)
            mask_int = prefix_to_mask_int(value)
            net_int = network_address(ip_int, mask_int)
            bcast_int = broadcast_address(net_int, value)
            hosts = usable_hosts(value)

            print(f"    Solution:")
            print(f"      Subnet mask:     {mask_to_dotted(value)}")
            # Show the magic number method
            mask_octets = [
                (mask_int >> 24) & 0xFF, (mask_int >> 16) & 0xFF,
                (mask_int >> 8) & 0xFF, mask_int & 0xFF
            ]
            # Find the interesting octet (not 255 and not 0)
            for idx, mo in enumerate(mask_octets):
                if 0 < mo < 255:
                    magic = 256 - mo
                    ip_octets = ip_str.split(".")
                    ip_octet_val = int(ip_octets[idx])
                    net_octet_val = (ip_octet_val // magic) * magic
                    print(f"      Magic number:    256 - {mo} = {magic} "
                          f"(octet {idx + 1})")
                    print(f"      Octet {idx + 1} network: "
                          f"{ip_octet_val} // {magic} * {magic} = "
                          f"{net_octet_val}")
                    break

            print(f"      Network address: {int_to_ip(net_int)}")
            print(f"      Broadcast addr:  {int_to_ip(bcast_int)}")
            if value < 31:
                print(f"      First usable:    {int_to_ip(net_int + 1)}")
                print(f"      Last usable:     {int_to_ip(bcast_int - 1)}")
            print(f"      Usable hosts:    {hosts}")

        elif ptype == "host_count":
            print(f"    How many usable hosts in a /{value} network?\n")
            hosts = usable_hosts(value)
            total = 1 << (32 - value)
            print(f"    Solution:")
            print(f"      Total addresses: 2^{32 - value} = {total}")
            if value < 31:
                print(f"      Usable hosts:    {total} - 2 = {hosts}")
                print(f"      (subtract network and broadcast addresses)")
            else:
                print(f"      Usable hosts:    {hosts} (special case /{value})")

        elif ptype == "prefix_for_hosts":
            # value is the number of hosts needed
            print(f"    What prefix length do you need to support "
                  f"{value} hosts?\n")
            prefix = min_prefix_for_hosts(value)
            actual_usable = usable_hosts(prefix)
            block_size = 1 << (32 - prefix)
            print(f"    Solution:")
            print(f"      Need {value} hosts + 2 (net + bcast) = "
                  f"{value + 2} addresses")
            print(f"      Next power of 2 >= {value + 2}: {block_size}")
            print(f"      Host bits needed: {32 - prefix}")
            print(f"      Prefix length:    /{prefix}")
            print(f"      Actual usable:    {actual_usable} hosts "
                  f"(wastes {actual_usable - value})")

        print()


# =============================================================================
# Main
# =============================================================================


if __name__ == "__main__":
    print("*" * 70)
    print("*  Day 16: Subnetting & CIDR                                       *")
    print("*  The Mathematics of Network Partitioning                         *")
    print("*" * 70)

    demo_subnet_calculator()
    demo_vlsm_allocator()
    demo_supernetting_checker()
    demo_ip_in_subnet_checker()
    demo_subnetting_speed_drill()

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. SUBNET MASK IS A BITMASK: network_addr = IP AND mask. This single
     operation is the foundation of all IP routing and is executed in
     hardware on every packet.

  2. CIDR REPLACED CLASSFUL: /prefix notation allows arbitrary network
     sizes. Memorize the common prefixes: /24=256, /25=128, /26=64,
     /27=32, /28=16, /29=8, /30=4, /31=2.

  3. USABLE HOSTS = 2^(32-prefix) - 2: Always subtract 2 for network
     and broadcast addresses (except /31 and /32 special cases).

  4. VLSM SAVES ADDRESSES: Allocate largest subnets first, aligned to
     proper boundaries. Right-size each segment to its actual need.

  5. SUPERNETTING REDUCES ROUTES: Aggregate contiguous, aligned,
     power-of-2 groups of subnets into a single prefix. Fewer routes
     means faster TCAM lookups in switches.

  6. HFT NETWORK DESIGN: Keep latency-critical hosts in the same
     subnet (same broadcast domain, no router hops). Use /31 for
     point-to-point links. Isolate market data, order entry, and
     management into separate subnets for performance and security.

  7. INTERVIEW SPEED: Use the magic number method (256 - mask_octet)
     to quickly find subnet boundaries. Practice until you can solve
     any subnetting problem in under 30 seconds.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 4632 — Classless Inter-Domain Routing (CIDR) — prefix-based
#   address allocation and route aggregation (supernetting) —
#   https://www.rfc-editor.org/rfc/rfc4632
# - RFC 1878 — Variable Length Subnet Table for IPv4 — the reference
#   table of prefix lengths, masks, and host counts for VLSM —
#   https://www.rfc-editor.org/rfc/rfc1878
# =============================================================================
