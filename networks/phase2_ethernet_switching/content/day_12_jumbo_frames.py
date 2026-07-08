"""
Day 12: Jumbo Frames, MTU, and Path MTU Discovery
===================================================

Topics Covered:
    1. Standard MTU (1500 bytes) vs Jumbo Frames (9000 bytes)
    2. Why jumbo frames reduce CPU overhead
    3. Path MTU Discovery (PMTUD) using ICMP
    4. MSS = MTU - IP header - TCP header
    5. PMTUD black holes
    6. Performance calculations for HFT

=============================================================================
SECTION 1: MTU FUNDAMENTALS
=============================================================================

MTU (Maximum Transmission Unit) is the largest frame payload an L2 link
can carry. The standard Ethernet MTU is 1500 bytes. Jumbo frames extend
this to 9000 bytes (some vendors support up to 9216).

Frame structure on the wire:

    Standard Ethernet Frame (MTU 1500):
    +----------+--------+------+---------+----------------+-----+
    | Preamble | Dst MAC|Src MAC| EType  |   Payload      | FCS |
    |  8 bytes | 6 bytes|6 bytes|2 bytes |  46-1500 bytes | 4 B |
    +----------+--------+------+---------+----------------+-----+
                                         |<-- MTU region ->|

    Jumbo Frame (MTU 9000):
    +----------+--------+------+---------+----------------+-----+
    | Preamble | Dst MAC|Src MAC| EType  |   Payload      | FCS |
    |  8 bytes | 6 bytes|6 bytes|2 bytes |  46-9000 bytes | 4 B |
    +----------+--------+------+---------+----------------+-----+
                                         |<--- MTU region -->|


Why jumbo frames matter for HFT:
    - Fewer frames per unit of data = fewer interrupts = lower CPU usage
    - Higher payload-to-header ratio = better throughput efficiency
    - Reduced per-packet processing in NIC, driver, and kernel
    - Lower latency for large market data bursts (e.g., options chains)
    - Fewer context switches = more predictable tail latency

=============================================================================
SECTION 2: MSS AND ITS RELATIONSHIP TO MTU
=============================================================================

MSS (Maximum Segment Size) is the largest TCP payload in a single segment.
It is announced during the TCP three-way handshake via the MSS option.

    MSS = MTU - IP Header (20 bytes) - TCP Header (20 bytes)

    Standard:  MSS = 1500 - 20 - 20 = 1460 bytes
    Jumbo:     MSS = 9000 - 20 - 20 = 8960 bytes

    With TCP timestamps (12 bytes of options):
    Standard:  MSS = 1500 - 20 - 32 = 1448 bytes
    Jumbo:     MSS = 9000 - 20 - 32 = 8948 bytes

    Full breakdown of overhead per segment:

    +------------------------------------------------------+
    |              Ethernet Frame on Wire                   |
    +----------+-------------------------------------------+
    | L2 Header|  IP Header | TCP Header | TCP Payload     |
    | 14 bytes |  20 bytes  |  20+ bytes | up to MSS bytes |
    +----------+-------------------------------------------+
    |<-- not counted in MTU ->|
               |<------------ MTU ----------------------->|

=============================================================================
SECTION 3: PATH MTU DISCOVERY (PMTUD)
=============================================================================

PMTUD determines the smallest MTU along an end-to-end path so that
IP fragmentation can be avoided. It works by setting the DF (Don't
Fragment) bit in the IP header.

    PMTUD Process:

    Host A                Router 1              Router 2           Host B
    MTU=9000              MTU=9000              MTU=1500           MTU=9000
      |                     |                     |                  |
      |--- 9000B pkt, DF -->|--- 9000B pkt, DF -->|                  |
      |                     |                     X (too big!)       |
      |                     |<-- ICMP Type 3,     |                  |
      |<-- ICMP Type 3,     |    Code 4:          |                  |
      |    Code 4:          |    "Frag Needed"     |                  |
      |    "Frag Needed"    |    Next-Hop MTU=1500 |                  |
      |    Next-Hop MTU=1500|                     |                  |
      |                     |                     |                  |
      |--- 1500B pkt, DF -->|--- 1500B pkt, DF -->|--- 1500B pkt -->|
      |                     |                     |     (success)    |

    ICMP Type 3, Code 4 = "Destination Unreachable: Fragmentation
    Needed and DF Set". RFC 1191 requires the router to include the
    next-hop MTU in the ICMP message.

PMTUD Black Holes:
    If a firewall or middlebox drops ICMP "Fragmentation Needed" messages,
    the sender never learns about the smaller MTU. Packets with DF=1 are
    silently dropped. The TCP connection stalls -- this is a "PMTUD black
    hole." Common causes:
        - Overzealous firewall rules blocking all ICMP
        - Misconfigured ACLs on routers
        - Tunnels (GRE, IPsec) reducing effective MTU without ICMP relay

    Mitigations:
        - MSS clamping at the firewall (rewrite TCP MSS option)
        - PLPMTUD (RFC 8899) -- probe-based, no ICMP dependency
        - Explicit MTU configuration on all links

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why do HFT firms use jumbo frames on their internal networks?
A1: Jumbo frames (MTU 9000) reduce per-byte overhead. For a given data
    transfer, fewer packets means fewer NIC interrupts, fewer context
    switches, and less CPU time spent in the network stack. In HFT, this
    frees CPU cycles for trading logic. Additionally, large market data
    messages (e.g., full options chains) can fit in fewer frames, reducing
    reassembly latency and jitter.

Q2: What happens if one link in the path does not support jumbo frames?
A2: If DF=1 (standard for TCP via PMTUD), the router at the MTU boundary
    drops the packet and sends ICMP "Fragmentation Needed" back. The
    sender reduces its packet size. If DF=0, the router fragments the
    packet, causing reassembly overhead and potential reordering at the
    receiver. In either case, the benefit of jumbo frames is lost for
    that path. HFT firms ensure ALL internal links support jumbo frames
    end-to-end to avoid this.

Q3: Calculate throughput improvement from jumbo frames vs standard.
A3: Efficiency = Payload / (Payload + Overhead)
    Standard: 1460 / (1460 + 54) = 96.43%  (54 = 14 L2 + 20 IP + 20 TCP)
    Jumbo:    8960 / (8960 + 54) = 99.40%
    For pure throughput on 10GbE, standard can push ~9.64 Gbps of payload;
    jumbo pushes ~9.94 Gbps. The real win is CPU overhead reduction.

Q4: What is a PMTUD black hole and how do you diagnose it?
A4: A PMTUD black hole occurs when ICMP "Fragmentation Needed" messages
    are blocked. Symptoms: TCP connections hang after the handshake
    completes (small SYN/ACK packets pass, but full-sized data packets
    are silently dropped). Diagnose by: (a) checking traceroute with
    varying packet sizes, (b) testing with DF=1 and progressively
    smaller packets, (c) checking firewall logs for dropped ICMP.

Q5: How does MSS clamping work and when is it used?
A5: MSS clamping is performed by a router or firewall that rewrites the
    MSS option in TCP SYN/SYN-ACK packets to match the known path MTU.
    For example, if a tunnel reduces the effective MTU to 1400, the
    firewall clamps MSS to 1400 - 40 = 1360. This prevents oversized
    segments without relying on PMTUD/ICMP. Common with VPNs, PPPoE,
    and GRE tunnels.

Q6: What is the relationship between MTU, MSS, and window size?
A6: MTU determines MSS (MSS = MTU - 40 for basic TCP/IP). The TCP
    window size determines how many bytes can be in flight. The number
    of segments in flight = window size / MSS. With jumbo frames, fewer
    but larger segments fill the window, which means fewer ACKs, fewer
    timer events, and more efficient use of the congestion window.
"""

import struct
import time
import random


# ---------------------------------------------------------------------------
# DEMO 1: MSS Calculation from MTU
# ---------------------------------------------------------------------------

def demo_mss_calculation():
    """Calculate MSS from MTU under various conditions."""
    print("=" * 60)
    print("DEMO 1: MSS CALCULATION FROM MTU")
    print("=" * 60)

    IP_HEADER = 20
    TCP_HEADER_BASE = 20
    TCP_TIMESTAMPS_OPTION = 12  # 10 bytes + 2 NOP padding

    scenarios = [
        ("Standard Ethernet",        1500, IP_HEADER, TCP_HEADER_BASE),
        ("Jumbo Frame",              9000, IP_HEADER, TCP_HEADER_BASE),
        ("Standard + Timestamps",    1500, IP_HEADER, TCP_HEADER_BASE + TCP_TIMESTAMPS_OPTION),
        ("Jumbo + Timestamps",       9000, IP_HEADER, TCP_HEADER_BASE + TCP_TIMESTAMPS_OPTION),
        ("PPPoE (DSL)",              1492, IP_HEADER, TCP_HEADER_BASE),
        ("GRE Tunnel",               1476, IP_HEADER, TCP_HEADER_BASE),
        ("IPsec (ESP+AES)",          1400, IP_HEADER, TCP_HEADER_BASE),
        ("IPv6 Standard",            1500, 40, TCP_HEADER_BASE),  # IPv6 header = 40
        ("IPv6 Jumbo",               9000, 40, TCP_HEADER_BASE),
        ("Baby Giant (1504, VLAN)",   1504, IP_HEADER, TCP_HEADER_BASE),
    ]

    print(f"\n{'Scenario':<28} {'MTU':>5} {'IP Hdr':>7} {'TCP Hdr':>8} {'MSS':>6}")
    print("-" * 60)

    for name, mtu, ip_hdr, tcp_hdr in scenarios:
        mss = mtu - ip_hdr - tcp_hdr
        print(f"{name:<28} {mtu:>5} {ip_hdr:>7} {tcp_hdr:>8} {mss:>6}")

    print("\n  Key insight: Jumbo frames give ~6.1x larger MSS than standard,")
    print("  meaning ~6.1x fewer packets for the same data volume.")


# ---------------------------------------------------------------------------
# DEMO 2: Path MTU Discovery Simulation
# ---------------------------------------------------------------------------

def demo_pmtud_simulation():
    """Simulate the PMTUD process across a multi-hop path."""
    print("\n" + "=" * 60)
    print("DEMO 2: PATH MTU DISCOVERY SIMULATION")
    print("=" * 60)

    # Define a network path with varying MTUs
    path = [
        ("Host A (sender)",       9000),
        ("Switch 1 (datacenter)", 9000),
        ("Router 1 (border)",     9000),
        ("Router 2 (WAN link)",   1500),  # bottleneck
        ("Router 3 (remote DC)",  9000),
        ("Switch 2 (remote)",     9000),
        ("Host B (receiver)",     9000),
    ]

    print("\n  Network Path:")
    print("  " + "-" * 56)
    for hop, mtu in path:
        bar_len = mtu // 200
        bar = "#" * bar_len
        print(f"  {hop:<28} MTU={mtu:>5}  [{bar}]")
    print("  " + "-" * 56)

    # Simulate PMTUD
    print("\n  PMTUD Process:")
    current_mtu = path[0][1]  # sender starts with its own MTU
    attempt = 0

    while True:
        attempt += 1
        packet_size = current_mtu
        print(f"\n  Attempt {attempt}: Sending {packet_size}-byte packet with DF=1")

        blocked = False
        for i in range(1, len(path)):
            hop_name, hop_mtu = path[i]
            if packet_size > hop_mtu:
                print(f"    -> {hop_name}: BLOCKED (MTU={hop_mtu})")
                print(f"    <- ICMP Fragmentation Needed (next-hop MTU={hop_mtu})")
                current_mtu = hop_mtu
                blocked = True
                break
            else:
                print(f"    -> {hop_name}: OK (MTU={hop_mtu} >= {packet_size})")

        if not blocked:
            print(f"\n  Path MTU discovered: {current_mtu} bytes")
            print(f"  Effective MSS: {current_mtu - 40} bytes")
            print(f"  Discovery completed in {attempt} attempt(s)")
            break

    # Show what happens with a black hole
    print("\n  --- PMTUD Black Hole Scenario ---")
    print("  If Router 2 drops ICMP instead of sending 'Frag Needed':")
    print("    Attempt 1: Send 9000B, DF=1")
    print("    Router 2: drops packet (too big), drops ICMP (firewall)")
    print("    Sender: waits... retransmits... waits... connection stalls")
    print("    Result: TCP connection hangs (PMTUD black hole)")
    print("    Fix: MSS clamping at Router 1 or use PLPMTUD (RFC 8899)")


# ---------------------------------------------------------------------------
# DEMO 3: Throughput Efficiency Comparison
# ---------------------------------------------------------------------------

def demo_throughput_efficiency():
    """Compare throughput efficiency: standard vs jumbo frames."""
    print("\n" + "=" * 60)
    print("DEMO 3: THROUGHPUT EFFICIENCY -- STANDARD vs JUMBO")
    print("=" * 60)

    L2_OVERHEAD = 14 + 4  # Ethernet header (14) + FCS (4) = 18 bytes
    PREAMBLE_IFG = 8 + 12  # Preamble (8) + inter-frame gap (12) = 20 bytes
    IP_HEADER = 20
    TCP_HEADER = 20

    configs = [
        ("Standard (MTU 1500)", 1500),
        ("Jumbo (MTU 9000)",    9000),
    ]

    link_speed_gbps = 10  # 10 Gigabit Ethernet
    link_speed_bps = link_speed_gbps * 1_000_000_000
    data_to_send_bytes = 1_000_000_000  # 1 GB

    print(f"\n  Link speed: {link_speed_gbps} Gbps")
    print(f"  Data to transfer: {data_to_send_bytes / 1e9:.1f} GB")
    print()

    results = []

    for name, mtu in configs:
        mss = mtu - IP_HEADER - TCP_HEADER
        total_frame_size = mtu + L2_OVERHEAD  # bytes on wire (excluding preamble/IFG)
        total_wire_size = total_frame_size + PREAMBLE_IFG  # total wire occupancy

        num_packets = (data_to_send_bytes + mss - 1) // mss
        total_bytes_on_wire = num_packets * total_wire_size
        overhead_bytes = total_bytes_on_wire - data_to_send_bytes

        efficiency = data_to_send_bytes / total_bytes_on_wire * 100
        effective_throughput = link_speed_bps * (efficiency / 100)
        transfer_time = total_bytes_on_wire * 8 / link_speed_bps

        results.append({
            "name": name,
            "mtu": mtu,
            "mss": mss,
            "num_packets": num_packets,
            "overhead_bytes": overhead_bytes,
            "efficiency": efficiency,
            "effective_throughput_gbps": effective_throughput / 1e9,
            "transfer_time_s": transfer_time,
        })

        print(f"  {name}:")
        print(f"    MSS:                  {mss} bytes")
        print(f"    Packets needed:       {num_packets:,}")
        print(f"    Wire overhead:        {overhead_bytes / 1e6:.2f} MB")
        print(f"    Efficiency:           {efficiency:.2f}%")
        print(f"    Effective throughput:  {effective_throughput / 1e9:.4f} Gbps")
        print(f"    Transfer time:        {transfer_time:.4f} s")
        print()

    r_std, r_jmb = results[0], results[1]
    pkt_reduction = (1 - r_jmb["num_packets"] / r_std["num_packets"]) * 100
    time_saved = r_std["transfer_time_s"] - r_jmb["transfer_time_s"]

    print("  Comparison:")
    print(f"    Packet count reduction:  {pkt_reduction:.1f}%")
    print(f"    Time saved per 1 GB:     {time_saved * 1000:.2f} ms")
    print(f"    Fewer interrupts:        {r_std['num_packets'] - r_jmb['num_packets']:,}")


# ---------------------------------------------------------------------------
# DEMO 4: Fragmentation on MTU Mismatch
# ---------------------------------------------------------------------------

def demo_fragmentation():
    """Show what happens when a large packet hits a smaller MTU link."""
    print("\n" + "=" * 60)
    print("DEMO 4: FRAGMENTATION ON MTU MISMATCH")
    print("=" * 60)

    original_payload = 8960  # MSS for jumbo frame
    ip_header = 20
    original_packet = original_payload + ip_header  # 8980 bytes total IP packet

    bottleneck_mtu = 1500

    print(f"\n  Original IP packet: {original_packet} bytes "
          f"(payload={original_payload}, IP hdr={ip_header})")
    print(f"  Bottleneck MTU: {bottleneck_mtu} bytes")
    print(f"  DF bit: NOT set (fragmentation allowed)")
    print()

    # Calculate fragments
    # Each fragment gets its own IP header
    # Fragment payload must be multiple of 8 (except last)
    max_fragment_payload = bottleneck_mtu - ip_header  # 1480 bytes
    # Round down to multiple of 8
    max_fragment_payload = (max_fragment_payload // 8) * 8  # 1480 (already aligned)

    fragments = []
    offset = 0
    remaining = original_payload

    while remaining > 0:
        if remaining > max_fragment_payload:
            frag_payload = max_fragment_payload
            more_fragments = True
        else:
            frag_payload = remaining
            more_fragments = False

        fragments.append({
            "offset": offset,
            "payload": frag_payload,
            "total_size": frag_payload + ip_header,
            "mf": more_fragments,
            "offset_field": offset // 8,
        })
        offset += frag_payload
        remaining -= frag_payload

    print(f"  Fragmented into {len(fragments)} fragments:")
    print(f"  {'Frag#':<6} {'Offset':<8} {'Offset/8':<10} {'Payload':<10} "
          f"{'Total':<8} {'MF bit'}")
    print("  " + "-" * 58)

    for i, frag in enumerate(fragments):
        print(f"  {i+1:<6} {frag['offset']:<8} {frag['offset_field']:<10} "
              f"{frag['payload']:<10} {frag['total_size']:<8} "
              f"{'1' if frag['mf'] else '0'}")

    total_bytes = sum(f["total_size"] for f in fragments)
    overhead = total_bytes - original_packet
    print(f"\n  Total bytes after fragmentation: {total_bytes}")
    print(f"  Original packet size:            {original_packet}")
    print(f"  Fragmentation overhead:          {overhead} bytes "
          f"({len(fragments) - 1} extra IP headers)")

    print("\n  Problems with fragmentation in HFT:")
    print("    1. Receiver must buffer and reassemble -- adds latency")
    print("    2. If ANY fragment is lost, entire original packet is lost")
    print("    3. Reassembly timer holds resources (DoS vector)")
    print("    4. Out-of-order fragments cause reassembly delays")
    print("    5. Fragments may take different paths -- reordering")


# ---------------------------------------------------------------------------
# DEMO 5: CPU Interrupt Reduction with Jumbo Frames
# ---------------------------------------------------------------------------

def demo_cpu_interrupt_reduction():
    """Calculate CPU interrupt and processing overhead reduction."""
    print("\n" + "=" * 60)
    print("DEMO 5: CPU INTERRUPT REDUCTION WITH JUMBO FRAMES")
    print("=" * 60)

    # Parameters
    data_rate_gbps = 10
    data_rate_bytes_per_sec = data_rate_gbps * 1e9 / 8
    mtu_standard = 1500
    mtu_jumbo = 9000
    ip_tcp_overhead = 40

    mss_standard = mtu_standard - ip_tcp_overhead
    mss_jumbo = mtu_jumbo - ip_tcp_overhead

    # Packets per second at line rate
    pps_standard = data_rate_bytes_per_sec / mss_standard
    pps_jumbo = data_rate_bytes_per_sec / mss_jumbo

    # Interrupt coalescing: assume 1 interrupt per N packets
    # Without coalescing (worst case)
    interrupts_standard_no_coal = pps_standard
    interrupts_jumbo_no_coal = pps_jumbo

    # With moderate coalescing (64 packets per interrupt)
    coal_factor = 64
    interrupts_standard_coal = pps_standard / coal_factor
    interrupts_jumbo_coal = pps_jumbo / coal_factor

    # CPU cycles per packet (typical Linux kernel)
    cycles_per_packet = 2000  # approximate
    cpu_freq_ghz = 3.5
    cpu_freq_hz = cpu_freq_ghz * 1e9

    cpu_pct_standard = (pps_standard * cycles_per_packet / cpu_freq_hz) * 100
    cpu_pct_jumbo = (pps_jumbo * cycles_per_packet / cpu_freq_hz) * 100

    print(f"\n  Assumptions:")
    print(f"    Link rate:          {data_rate_gbps} Gbps")
    print(f"    CPU frequency:      {cpu_freq_ghz} GHz")
    print(f"    Cycles per packet:  {cycles_per_packet}")
    print(f"    Coalescing factor:  {coal_factor} packets/interrupt")
    print()

    print(f"  {'Metric':<36} {'Standard':>12} {'Jumbo':>12} {'Reduction':>10}")
    print("  " + "-" * 72)

    def row(label, std, jmb, unit=""):
        reduction = (1 - jmb / std) * 100
        if std > 1e6:
            print(f"  {label:<36} {std:>11,.0f}{unit} {jmb:>11,.0f}{unit} {reduction:>9.1f}%")
        else:
            print(f"  {label:<36} {std:>12,.1f}{unit} {jmb:>12,.1f}{unit} {reduction:>9.1f}%")

    row("MSS (bytes)",               mss_standard, mss_jumbo)
    row("Packets/sec at line rate",  pps_standard, pps_jumbo)
    row("Interrupts/sec (no coal.)", interrupts_standard_no_coal, interrupts_jumbo_no_coal)
    row("Interrupts/sec (coalesced)", interrupts_standard_coal, interrupts_jumbo_coal)
    row("CPU % for packet processing", cpu_pct_standard, cpu_pct_jumbo)

    cpu_saved = cpu_pct_standard - cpu_pct_jumbo
    print(f"\n  CPU cycles freed: {cpu_saved:.1f}% of a {cpu_freq_ghz} GHz core")
    print(f"  At 10 Gbps, jumbo frames free ~{cpu_saved:.0f}% CPU for trading logic.")

    # Per-packet latency breakdown
    print("\n  Per-packet processing cost breakdown:")
    print("  " + "-" * 50)
    components = [
        ("NIC DMA + descriptor",      200),
        ("Driver NAPI poll",           150),
        ("sk_buff allocation",         250),
        ("IP layer processing",        300),
        ("TCP layer processing",       500),
        ("Socket buffer copy",         400),
        ("Cache misses (avg)",         200),
    ]
    total = 0
    for comp, cycles in components:
        ns = cycles / cpu_freq_ghz
        print(f"    {comp:<30} {cycles:>5} cycles  ({ns:>6.1f} ns)")
        total += cycles
    print(f"    {'TOTAL':<30} {total:>5} cycles  ({total / cpu_freq_ghz:>6.1f} ns)")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 12: JUMBO FRAMES, MTU, AND PATH MTU DISCOVERY")
    print("=" * 60 + "\n")

    demo_mss_calculation()
    demo_pmtud_simulation()
    demo_throughput_efficiency()
    demo_fragmentation()
    demo_cpu_interrupt_reduction()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. JUMBO FRAMES (MTU 9000) reduce packet count by ~6x compared to
       standard MTU 1500. This directly reduces CPU interrupts, context
       switches, and per-packet processing overhead.

    2. MSS = MTU - IP header (20B) - TCP header (20B). Standard MSS is
       1460; jumbo MSS is 8960. Larger MSS means fewer segments for the
       same data, fewer ACKs, and more efficient congestion window usage.

    3. PATH MTU DISCOVERY uses the DF bit and ICMP "Fragmentation Needed"
       to find the smallest MTU on a path. It avoids fragmentation but
       can be broken by firewalls that block ICMP (PMTUD black holes).

    4. FRAGMENTATION is expensive: extra headers, reassembly delays,
       amplified loss (one lost fragment kills the whole datagram), and
       potential reordering. HFT networks avoid it entirely.

    5. HFT NETWORKS configure jumbo frames end-to-end on ALL internal
       links. Every switch, NIC, and interface must be set to MTU 9000.
       A single MTU=1500 link breaks the entire benefit.

    6. CPU SAVINGS: At 10 Gbps, jumbo frames can save ~14% of a CPU
       core compared to standard frames -- cycles directly available
       for latency-sensitive trading logic.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 6691 — TCP Options and MSS: how the MSS is derived from the MTU
#   (MTU - IP header - TCP header) — https://www.rfc-editor.org/rfc/rfc6691
# - RFC 1191 — Path MTU Discovery: using ICMP "fragmentation needed" to
#   learn the path MTU — https://www.rfc-editor.org/rfc/rfc1191
# - RFC 8899 — Packetization Layer Path MTU Discovery (PLPMTUD): probing
#   that survives PMTUD black holes — https://www.rfc-editor.org/rfc/rfc8899
# =============================================================================
