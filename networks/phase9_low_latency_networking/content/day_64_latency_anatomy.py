"""
Day 64: Latency Anatomy -- Wire, Serialization, Switch, and Kernel
===================================================================

Topics Covered:
    1. Wire Latency (Propagation Delay)
    2. Serialization Delay
    3. Switch Latency (Cut-Through vs Store-and-Forward)
    4. Kernel Latency Decomposition
    5. End-to-End Latency Budget for HFT

=============================================================================
SECTION 1: WIRE LATENCY (PROPAGATION DELAY)
=============================================================================

Propagation delay is the time it takes for a signal to travel from sender
to receiver through a physical medium. It depends on two factors:

    1. Distance between endpoints
    2. Speed of signal propagation in the medium

Speed of light in vacuum:  c = 299,792,458 m/s  (~300,000 km/s)

But signals do NOT travel at c through physical media. The refractive index
of the medium slows them down:

    v = c / n     where n = refractive index

    Medium              Refractive Index (n)    Speed (km/s)    us/km
    -----------------------------------------------------------------------
    Vacuum              1.000                   299,792         3.34
    Air                 1.0003                  299,702         3.34
    Single-mode fiber   1.468                   204,190         4.90
    Multi-mode fiber    1.480                   202,562         4.94
    Cat6 copper         1.500                   199,862         5.00
    Microwave (air)     1.0003                  299,702         3.34

    Key insight: Fiber is about 31% SLOWER than microwave through air.
    This is why HFT firms build microwave towers between exchanges.

    Chicago to New York (Carteret, NJ):
    ┌──────────────────────────────────────────────────────────────────┐
    │                                                                  │
    │  Fiber route:  ~1,350 km  (follows rights-of-way, not direct)   │
    │  One-way:      1,350 km x 4.90 us/km = 6,615 us = 6.6 ms       │
    │  Round-trip:   ~13.2 ms                                          │
    │                                                                  │
    │  Microwave:    ~1,180 km  (more direct, line-of-sight)          │
    │  One-way:      1,180 km x 3.34 us/km = 3,941 us = 3.9 ms       │
    │  Round-trip:   ~7.9 ms                                           │
    │                                                                  │
    │  Savings:      ~5.3 ms round-trip  (40% faster!)                │
    │                                                                  │
    │  CME ===== microwave towers ===== NYSE/NASDAQ                   │
    │      \_____ fiber optic cable _____/                             │
    │                                                                  │
    └──────────────────────────────────────────────────────────────────┘

    Co-located HFT (same data center as exchange):
    ┌──────────────────────────────────────────────────────────────────┐
    │  Distance:     1-50 meters of cable                              │
    │  One-way:      50 m x 5 ns/m = 250 ns = 0.25 us                │
    │  Round-trip:   ~500 ns = 0.5 us                                  │
    │                                                                  │
    │  For co-located HFT, wire latency is NEGLIGIBLE.                │
    │  Other components dominate the latency budget.                   │
    └──────────────────────────────────────────────────────────────────┘

INTERVIEW: Q: "Why do HFT firms invest millions in microwave networks
              between Chicago and New York?"
           A: "Fiber optic cable has a refractive index of ~1.47, meaning
              light travels at only ~68% of vacuum speed. Microwave
              signals through air travel at ~99.97% of vacuum speed.
              Over the ~1,200 km between CME and NYSE, this difference
              amounts to roughly 5 ms round-trip -- an eternity in HFT
              where strategies can profit from sub-millisecond advantages.
              Firms like Jump Trading (through World Class Wireless) and
              Virtu Financial have built dedicated microwave tower networks
              costing tens of millions of dollars to shave these
              milliseconds. The trade-off is lower bandwidth and weather
              sensitivity -- microwave links carry far less data than fiber
              and degrade in rain or fog."

=============================================================================
SECTION 2: SERIALIZATION DELAY
=============================================================================

Serialization delay (also called transmission delay) is the time to push
all bits of a packet onto the wire:

    t_serialization = packet_size_bits / link_rate_bps

This is NOT the same as propagation delay. Serialization delay is about
how long the sender takes to transmit; propagation delay is about how
long the signal takes to arrive.

    Packet Size    1 Gbps      10 Gbps     25 Gbps     40 Gbps     100 Gbps
    -------------------------------------------------------------------------
    64 B (512b)    512 ns      51.2 ns     20.5 ns     12.8 ns     5.12 ns
    128 B          1,024 ns    102.4 ns    41.0 ns     25.6 ns     10.24 ns
    256 B          2,048 ns    204.8 ns    81.9 ns     51.2 ns     20.48 ns
    512 B          4,096 ns    409.6 ns    163.8 ns    102.4 ns    40.96 ns
    1500 B (MTU)   12,000 ns   1,200 ns    480 ns      300 ns      120 ns
    9000 B (jumbo) 72,000 ns   7,200 ns    2,880 ns    1,800 ns    720 ns

    HFT insight: Market data packets are typically small (64-256 bytes).
    On a 10G link, a 64-byte packet takes only 51.2 ns to serialize.
    On 100G, it's just 5.12 ns -- almost negligible.

    But on 1G links (still common in some exchange feeds), a 64-byte
    packet takes 512 ns -- half a microsecond just to push onto the wire.

    ┌──────────────────────────────────────────────────────────────────┐
    │  Serialization in action (64B packet on 1 Gbps):                │
    │                                                                  │
    │  t=0ns          t=256ns         t=512ns                         │
    │  |<-- sending bits onto wire -->|                                │
    │  [=============================]                                 │
    │  ^first bit                     ^last bit                       │
    │                                                                  │
    │  First bit arrives at receiver after propagation delay.         │
    │  Last bit arrives at serialization_delay + propagation_delay.   │
    └──────────────────────────────────────────────────────────────────┘

INTERVIEW: Q: "A market data feed sends 64-byte UDP packets over a 10 Gbps
              link. What is the serialization delay? How does this compare
              to switching and kernel processing latency?"
           A: "Serialization delay = (64 * 8) / 10e9 = 51.2 ns. This is
              very small compared to cut-through switch latency (~300-500 ns)
              and kernel processing (~5-30 us). At 10G and above, serial-
              ization delay is rarely the bottleneck for HFT. However, when
              multiple packets queue at a switch port, serialization delay
              compounds -- a burst of 10 packets means 512 ns of queuing
              just from serialization, and this head-of-line blocking can
              matter in high-frequency strategies."

=============================================================================
SECTION 3: SWITCH LATENCY (CUT-THROUGH vs STORE-AND-FORWARD)
=============================================================================

Network switches introduce latency when forwarding packets between ports.
Two fundamental approaches exist:

    STORE-AND-FORWARD:
    ┌─────────────────────────────────────────────────────────────┐
    │  1. Receive ENTIRE frame (all bytes, including FCS)         │
    │  2. Validate FCS (Frame Check Sequence / CRC-32)            │
    │  3. Look up destination MAC in CAM/TCAM table               │
    │  4. Begin transmitting frame on output port                 │
    │                                                              │
    │  Latency = full frame reception + FCS check + MAC lookup    │
    │  For 1500B frame on 10G: ~1,200 ns + ~200 ns = ~1,400 ns   │
    │  For 64B frame on 10G:   ~51 ns + ~200 ns = ~251 ns        │
    │  Typical range: 3-10 us (depends on switch ASIC)            │
    │                                                              │
    │  IN ──[====entire frame====]──> BUFFER ──> FCS ──> OUT      │
    └─────────────────────────────────────────────────────────────┘

    CUT-THROUGH:
    ┌─────────────────────────────────────────────────────────────┐
    │  1. Receive just the Ethernet header (first 14 bytes)       │
    │     (6B dst MAC + 6B src MAC + 2B EtherType)                │
    │  2. Look up destination MAC                                 │
    │  3. Begin forwarding IMMEDIATELY while still receiving      │
    │                                                              │
    │  Latency = time to receive 14 bytes + MAC lookup            │
    │  On 10G: 14*8/10e9 = 11.2 ns + lookup ~200 ns              │
    │  Does NOT depend on packet size!                            │
    │                                                              │
    │  IN ──[14B]──> LOOKUP ──> OUT (rest of frame passes thru)   │
    │         |                   ^                                │
    │         └───────────────────┘ forwarding starts immediately  │
    └─────────────────────────────────────────────────────────────┘

    Comparison for different frame sizes on 10 Gbps:

    Frame Size    Store-and-Forward    Cut-Through    Savings
    ---------------------------------------------------------------
    64 bytes      3,000 - 5,000 ns     300 - 500 ns   ~90%
    256 bytes     4,000 - 6,000 ns     300 - 500 ns   ~92%
    1500 bytes    5,000 - 10,000 ns    300 - 500 ns   ~95%

    HFT-grade switches:
    - Arista 7130 (Metamako):  ~80-100 ns  (FPGA-based, cut-through)
    - Arista 7050X:            ~380 ns     (Memory ASIC, cut-through)
    - Cisco Nexus 3548:        ~250 ns     (Memory ASIC, cut-through)
    - Barefoot Tofino:         ~450 ns     (programmable, cut-through)
    - Commodity L2 switch:     ~3-10 us    (store-and-forward)

    Trade-off: Cut-through cannot detect corrupted frames (bad FCS)
    before forwarding them. The corrupted frame propagates through
    the network. Store-and-forward catches errors at each hop.

INTERVIEW: Q: "Why do HFT firms prefer cut-through switches? What is the
              downside?"
           A: "Cut-through switches begin forwarding as soon as they read
              the destination MAC address (first 14 bytes of the Ethernet
              frame), without waiting for the full frame. This reduces
              switch latency from 3-10 us to 300-500 ns -- critical when
              total system latency budgets are single-digit microseconds.
              The Arista 7130 achieves sub-100 ns by using FPGA-based
              forwarding. The downside is that cut-through cannot validate
              the Frame Check Sequence (FCS/CRC) before forwarding, so
              corrupted frames propagate through the network. In a
              controlled co-location environment with short, high-quality
              cables, frame corruption is rare enough that this trade-off
              is acceptable."

=============================================================================
SECTION 4: KERNEL LATENCY DECOMPOSITION
=============================================================================

The Linux kernel network stack is a significant source of latency for
packet processing. Here is the breakdown of what happens when a packet
arrives at the NIC and reaches the application:

    ┌─────────────────────────────────────────────────────────────────┐
    │                KERNEL RECEIVE PATH LATENCY                      │
    ├─────────────────────────────────────────────────────────────────┤
    │                                                                  │
    │  1. NIC receives packet, writes to ring buffer via DMA          │
    │     Cost: ~0 (DMA is async, done by NIC hardware)               │
    │                                                                  │
    │  2. NIC raises hardware interrupt (IRQ)                         │
    │     Cost: ~1-5 us  (interrupt delivery + handler invocation)    │
    │     Includes: IRQ coalescing timer (if enabled: +50-100 us!)    │
    │                                                                  │
    │  3. Hard IRQ handler: disable further IRQs, schedule NAPI       │
    │     Cost: ~200-500 ns                                            │
    │                                                                  │
    │  4. SoftIRQ / NAPI poll: pull packets from ring buffer          │
    │     Cost: ~500 ns - 2 us per packet                             │
    │     Includes: SKB allocation, protocol header parsing           │
    │                                                                  │
    │  5. IP layer processing (routing, netfilter/iptables)           │
    │     Cost: ~200-500 ns                                            │
    │     More with iptables rules: each rule adds ~50-100 ns         │
    │                                                                  │
    │  6. UDP/TCP protocol processing                                  │
    │     Cost: ~200-500 ns (UDP), ~1-3 us (TCP with state machine)   │
    │                                                                  │
    │  7. Socket buffer copy (skb -> socket receive buffer)           │
    │     Cost: ~100-500 ns (depends on packet size, cache state)     │
    │                                                                  │
    │  8. Wake up blocked application (context switch)                │
    │     Cost: ~1-5 us  (includes scheduler overhead)                │
    │     If using epoll: may avoid full context switch                │
    │                                                                  │
    │  9. System call overhead (recvmsg/recvfrom)                     │
    │     Cost: ~100-200 ns  (syscall entry/exit, KPTI overhead)      │
    │                                                                  │
    │  10. Copy from kernel buffer to user buffer                     │
    │      Cost: ~100-500 ns  (memcpy, depends on size)               │
    │                                                                  │
    ├─────────────────────────────────────────────────────────────────┤
    │  TOTAL: ~5-30 us per packet  (typical, without IRQ coalescing)  │
    │                                                                  │
    │  With IRQ coalescing enabled (default): add 50-100 us!          │
    └─────────────────────────────────────────────────────────────────┘

    The path in ASCII art:

    Wire --> NIC --> [DMA] --> Ring Buffer
                                  |
                        [Hardware IRQ] ~1-5 us
                                  |
                        [NAPI SoftIRQ] ~0.5-2 us
                                  |
                         [IP Processing] ~0.2-0.5 us
                                  |
                        [TCP/UDP Layer] ~0.2-3 us
                                  |
                        [Socket Buffer] ~0.1-0.5 us
                                  |
                       [Context Switch] ~1-5 us
                                  |
                          [Syscall] ~0.1-0.2 us
                                  |
                       [Copy to User] ~0.1-0.5 us
                                  |
                          Application

    Why kernel bypass (DPDK, OpenOnload, ef_vi) exists:
    By mapping the NIC directly into userspace and polling the ring
    buffer, we eliminate steps 2-10 entirely. The application reads
    packets directly from the NIC's DMA buffer with ~200-500 ns
    total latency instead of 5-30 us through the kernel.

INTERVIEW: Q: "Walk me through the latency components when a UDP market
              data packet arrives at a co-located trading server running
              a standard Linux kernel stack."
           A: "Starting from the NIC: (1) The NIC writes the packet to a
              ring buffer descriptor via DMA -- essentially free. (2) The
              NIC raises a hardware interrupt, costing 1-5 us for delivery
              and handler invocation. (3) The hard IRQ handler schedules
              NAPI softirq processing in ~200-500 ns. (4) The NAPI poll
              loop pulls the packet, allocates an sk_buff, and parses
              headers in ~0.5-2 us. (5) IP layer routing and any netfilter
              rules add ~200-500 ns. (6) UDP processing is ~200-500 ns.
              (7) The data is copied to the socket receive buffer in
              ~100-500 ns. (8) The blocked application is woken up via
              context switch at ~1-5 us. (9) The recvfrom syscall adds
              ~100-200 ns for ring transition. (10) Final copy to user-
              space buffer adds ~100-500 ns. Total: roughly 5-15 us for
              a typical UDP packet. This is why HFT firms use kernel
              bypass to reduce this to sub-microsecond."

INTERVIEW: Q: "What is the single largest latency contributor in the
              kernel network stack, and how do you eliminate it?"
           A: "If IRQ coalescing is enabled (the default on most NICs),
              the coalescing timer adds 50-100+ us because the NIC waits
              to batch multiple packets into a single interrupt. Disabling
              it (ethtool -C eth0 rx-usecs 0 rx-frames 1) is the first
              step. After that, the hardware interrupt delivery and
              context switches are the largest contributors at 1-5 us
              each. Kernel bypass (DPDK, ef_vi) eliminates ALL of these
              by having a userspace thread poll the NIC's ring buffer
              directly. The poll thread runs on a dedicated CPU core at
              100% utilization, trading CPU efficiency for minimum latency."

=============================================================================
SECTION 5: END-TO-END LATENCY BUDGET
=============================================================================

    A typical co-located HFT system latency budget:

    ┌─────────────────────────────────────────────────────────────────┐
    │         END-TO-END LATENCY: EXCHANGE FEED TO ORDER OUT          │
    ├─────────────────────────────────────────────────────────────────┤
    │                                                                  │
    │  Exchange matching engine                                        │
    │       |                                                          │
    │       | Wire: exchange -> switch (5m cable)     ~25 ns          │
    │       v                                                          │
    │  Exchange switch (cut-through)                  ~100 ns         │
    │       |                                                          │
    │       | Wire: switch -> cross-connect (20m)     ~100 ns         │
    │       v                                                          │
    │  Co-lo switch (Arista 7130)                     ~100 ns         │
    │       |                                                          │
    │       | Wire: switch -> server NIC (3m)         ~15 ns          │
    │       v                                                          │
    │  NIC receive (serialization, 64B on 10G)        ~51 ns          │
    │       |                                                          │
    │  ┌─── KERNEL PATH ──────────────────────────────────────┐       │
    │  │  IRQ + NAPI + protocol + copy + syscall  ~5-15 us    │       │
    │  └──────────────────────────────────────────────────────┘       │
    │  ┌─── OR: KERNEL BYPASS (DPDK/ef_vi) ───────────────────┐      │
    │  │  Poll ring buffer + parse packet           ~200-500 ns│      │
    │  └──────────────────────────────────────────────────────┘       │
    │       |                                                          │
    │  Trading logic (signal + risk check)            ~200-1000 ns    │
    │       |                                                          │
    │  NIC transmit (serialization, 64B on 10G)       ~51 ns          │
    │       |                                                          │
    │       | Wire: server -> exchange (reverse path) ~240 ns         │
    │       v                                                          │
    │  Exchange receives order                                         │
    │                                                                  │
    ├─────────────────────────────────────────────────────────────────┤
    │  TOTAL with kernel:          ~6-17 us                           │
    │  TOTAL with kernel bypass:   ~0.9-2.2 us                       │
    │  TOTAL FPGA (no CPU):        ~0.3-0.8 us                       │
    └─────────────────────────────────────────────────────────────────┘

    Every component matters. The difference between kernel networking
    and kernel bypass is often the difference between profitability
    and loss for latency-sensitive strategies.

INTERVIEW: Q: "You have a budget of 2 microseconds tick-to-trade. Break
              down how you would allocate that budget across the system."
           A: "With a 2 us budget, kernel networking is ruled out entirely
              (it alone consumes 5-15 us). I would use kernel bypass
              (Solarflare ef_vi or DPDK) for ~300-500 ns NIC-to-app
              latency. Wire propagation in a co-lo is negligible (~100-
              200 ns total for both directions). Cut-through switching
              adds ~100-200 ns (Arista 7130 or Metamako). That leaves
              ~800-1200 ns for trading logic -- signal computation and
              risk checks. Serialization on 10G is ~50 ns per direction,
              negligible. An FPGA-based approach could reduce the compute
              portion to ~100-300 ns, freeing more budget. The key
              constraint is that you CANNOT use the kernel stack -- it
              would blow the entire budget on a single packet receive."

"""

import time
import struct
import os


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SPEED_OF_LIGHT_VACUUM = 299_792_458  # m/s

MEDIA_REFRACTIVE_INDEX = {
    "vacuum":            1.000,
    "air/microwave":     1.0003,
    "single-mode fiber": 1.468,
    "multi-mode fiber":  1.480,
    "cat6 copper":       1.500,
}

LINK_SPEEDS_BPS = {
    "1 Gbps":   1_000_000_000,
    "10 Gbps":  10_000_000_000,
    "25 Gbps":  25_000_000_000,
    "40 Gbps":  40_000_000_000,
    "100 Gbps": 100_000_000_000,
}

PACKET_SIZES_BYTES = [64, 128, 256, 512, 1500, 9000]


# ===========================================================================
# DEMO 1: Wire Propagation Delay
# ===========================================================================

def demo_wire_propagation_delay():
    """Calculate propagation delay for various distances and media types."""
    print("=" * 72)
    print("DEMO 1: Wire Propagation Delay")
    print("=" * 72)
    print()
    print("Speed of light in vacuum: {:,} m/s".format(SPEED_OF_LIGHT_VACUUM))
    print()

    # Print speed in each medium
    print("Signal speed by medium:")
    print("-" * 60)
    print(f"  {'Medium':<22} {'n':>6} {'Speed (km/s)':>14} {'us/km':>10}")
    print("-" * 60)
    for medium, n in MEDIA_REFRACTIVE_INDEX.items():
        speed = SPEED_OF_LIGHT_VACUUM / n
        us_per_km = (1 / (speed / 1000)) * 1e6
        print(f"  {medium:<22} {n:>6.4f} {speed/1000:>14,.0f} {us_per_km:>10.2f}")
    print()

    # Calculate for specific routes
    routes = [
        ("Co-located (same rack)", 1),
        ("Co-located (same DC)", 50),
        ("Chicago to Aurora (CME)", 60_000),
        ("NY to Carteret (NASDAQ)", 50_000),
        ("Chicago to NY (fiber)", 1_350_000),
        ("Chicago to NY (microwave)", 1_180_000),
        ("London to Frankfurt", 650_000),
        ("NY to London (subsea)", 6_600_000),
    ]

    print("Propagation delay for specific routes:")
    print("-" * 72)
    print(f"  {'Route':<32} {'Dist':>10} {'Medium':<18} {'One-way':>10}")
    print("-" * 72)

    for name, dist_m in routes:
        if "microwave" in name.lower():
            medium = "air/microwave"
        elif dist_m <= 100:
            medium = "cat6 copper"
        else:
            medium = "single-mode fiber"

        n = MEDIA_REFRACTIVE_INDEX[medium]
        speed = SPEED_OF_LIGHT_VACUUM / n
        delay_s = dist_m / speed
        delay_us = delay_s * 1e6

        if dist_m >= 1_000_000:
            dist_str = f"{dist_m/1000:.0f} km"
        elif dist_m >= 1000:
            dist_str = f"{dist_m/1000:.0f} km"
        else:
            dist_str = f"{dist_m} m"

        if delay_us >= 1000:
            delay_str = f"{delay_us/1000:.2f} ms"
        elif delay_us >= 1:
            delay_str = f"{delay_us:.1f} us"
        else:
            delay_str = f"{delay_us*1000:.0f} ns"

        print(f"  {name:<32} {dist_str:>10} {medium:<18} {delay_str:>10}")

    print()
    print("  Key takeaway: For co-located HFT, wire delay is sub-microsecond.")
    print("  For inter-city links, microwave saves ~40% vs fiber.")
    print()


# ===========================================================================
# DEMO 2: Serialization Delay
# ===========================================================================

def demo_serialization_delay():
    """Calculate serialization delay for various packet sizes and link speeds."""
    print("=" * 72)
    print("DEMO 2: Serialization Delay")
    print("=" * 72)
    print()
    print("Formula: t_serialization = (packet_size_bytes * 8) / link_rate_bps")
    print()

    # Print table header
    header = f"  {'Size':>8}"
    for speed_name in LINK_SPEEDS_BPS:
        header += f"  {speed_name:>10}"
    print(header)
    print("  " + "-" * (8 + len(LINK_SPEEDS_BPS) * 12))

    for pkt_size in PACKET_SIZES_BYTES:
        row = f"  {pkt_size:>6} B"
        for speed_name, speed_bps in LINK_SPEEDS_BPS.items():
            delay_s = (pkt_size * 8) / speed_bps
            delay_ns = delay_s * 1e9
            if delay_ns >= 1000:
                row += f"  {delay_ns/1000:>8.1f}us"
            else:
                row += f"  {delay_ns:>8.1f}ns"
        print(row)

    print()

    # Show impact of packet bursts
    print("  Impact of packet bursts (10 back-to-back 64B packets):")
    for speed_name, speed_bps in LINK_SPEEDS_BPS.items():
        total_ns = (64 * 8 * 10) / speed_bps * 1e9
        print(f"    {speed_name:>10}: {total_ns:>8.1f} ns total serialization")

    print()
    print("  Key takeaway: At 10G+, serialization delay for typical HFT")
    print("  packets (64-256B) is in the tens of nanoseconds -- negligible")
    print("  compared to switching and kernel processing latency.")
    print()


# ===========================================================================
# DEMO 3: Cut-Through vs Store-and-Forward Switch Latency
# ===========================================================================

def demo_switch_latency():
    """Compare cut-through and store-and-forward switching latency."""
    print("=" * 72)
    print("DEMO 3: Cut-Through vs Store-and-Forward Switch Latency")
    print("=" * 72)
    print()

    link_speed_bps = 10_000_000_000  # 10 Gbps
    mac_lookup_ns = 200              # CAM/TCAM lookup time
    fcs_check_ns = 50                # FCS validation time
    cut_through_header_bytes = 14    # dst MAC + src MAC + EtherType

    frame_sizes = [64, 128, 256, 512, 1024, 1500, 9000]

    print(f"  Link speed: 10 Gbps")
    print(f"  MAC lookup time: {mac_lookup_ns} ns")
    print(f"  Cut-through reads first {cut_through_header_bytes} bytes only")
    print()
    print(f"  {'Frame':>8}  {'Store-Fwd':>12}  {'Cut-Through':>12}  {'Savings':>10}")
    print("  " + "-" * 48)

    for size in frame_sizes:
        # Store-and-forward: receive entire frame + FCS + lookup
        sf_serialization_ns = (size * 8) / link_speed_bps * 1e9
        sf_total_ns = sf_serialization_ns + fcs_check_ns + mac_lookup_ns

        # Cut-through: receive just header + lookup (constant!)
        ct_serialization_ns = (cut_through_header_bytes * 8) / link_speed_bps * 1e9
        ct_total_ns = ct_serialization_ns + mac_lookup_ns

        savings_pct = (1 - ct_total_ns / sf_total_ns) * 100

        print(f"  {size:>6} B  {sf_total_ns:>10.1f}ns  {ct_total_ns:>10.1f}ns  {savings_pct:>8.1f}%")

    print()

    # Real-world switch comparison
    print("  Real-world HFT switch latencies:")
    print("  " + "-" * 52)
    switches = [
        ("Arista 7130 (FPGA)", "cut-through", 80),
        ("Metamako MetaConnect", "cut-through", 90),
        ("Cisco Nexus 3548", "cut-through", 250),
        ("Arista 7050X", "cut-through", 380),
        ("Barefoot Tofino", "cut-through", 450),
        ("Commodity L2 switch", "store-and-fwd", 5000),
        ("Enterprise L3 switch", "store-and-fwd", 10000),
    ]
    for name, mode, latency_ns in switches:
        if latency_ns >= 1000:
            lat_str = f"{latency_ns/1000:.1f} us"
        else:
            lat_str = f"{latency_ns} ns"
        print(f"    {name:<28} {mode:<15} {lat_str:>8}")

    print()
    print("  Key takeaway: Cut-through latency is nearly constant regardless")
    print("  of frame size. Store-and-forward latency grows linearly with")
    print("  frame size. For HFT, cut-through + FPGA can achieve sub-100 ns.")
    print()


# ===========================================================================
# DEMO 4: Measuring Syscall Overhead
# ===========================================================================

def demo_syscall_overhead():
    """Measure actual system call overhead using high-resolution timer."""
    print("=" * 72)
    print("DEMO 4: Measuring System Call Overhead")
    print("=" * 72)
    print()

    # Measure getpid() syscall as a baseline
    # getpid() is one of the simplest syscalls (just returns a cached value)
    iterations = 100_000
    times_ns = []

    # Warm up
    for _ in range(1000):
        os.getpid()

    # Measure
    for _ in range(iterations):
        start = time.perf_counter_ns()
        os.getpid()
        end = time.perf_counter_ns()
        times_ns.append(end - start)

    times_ns.sort()
    median = times_ns[len(times_ns) // 2]
    p99 = times_ns[int(len(times_ns) * 0.99)]
    p999 = times_ns[int(len(times_ns) * 0.999)]
    minimum = times_ns[0]
    maximum = times_ns[-1]
    mean = sum(times_ns) / len(times_ns)

    print(f"  Syscall: os.getpid() (simplest possible syscall)")
    print(f"  Iterations: {iterations:,}")
    print()
    print(f"  Results:")
    print(f"    Min:      {minimum:>8,} ns")
    print(f"    Median:   {median:>8,} ns")
    print(f"    Mean:     {mean:>8,.0f} ns")
    print(f"    P99:      {p99:>8,} ns")
    print(f"    P99.9:    {p999:>8,} ns")
    print(f"    Max:      {maximum:>8,} ns")
    print()

    # Measure time.time() (involves clock_gettime syscall or vDSO)
    times_ns_clock = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        time.time()
        end = time.perf_counter_ns()
        times_ns_clock.append(end - start)

    times_ns_clock.sort()
    median_clock = times_ns_clock[len(times_ns_clock) // 2]

    print(f"  Comparison:")
    print(f"    os.getpid() median:  {median:>6,} ns  (true syscall)")
    print(f"    time.time() median:  {median_clock:>6,} ns  (may use vDSO)")
    print()
    print("  Note: os.getpid() may be cached by glibc, avoiding the actual")
    print("  syscall. True syscall cost on modern Linux is ~100-200 ns.")
    print("  With KPTI (Meltdown mitigation), add ~50-100 ns for CR3 switch.")
    print()
    print("  Context: A full recvmsg() syscall for network I/O costs more")
    print("  (~200-500 ns) because it involves socket buffer manipulation,")
    print("  lock acquisition, and data copying in addition to the syscall")
    print("  entry/exit overhead.")
    print()


# ===========================================================================
# DEMO 5: Full Latency Budget Breakdown
# ===========================================================================

def demo_latency_budget():
    """Build a complete latency budget for a co-located HFT system."""
    print("=" * 72)
    print("DEMO 5: End-to-End Latency Budget (Co-Located HFT)")
    print("=" * 72)
    print()

    # Define components for two scenarios
    kernel_components = [
        ("Wire: exchange -> switch (5m fiber)", 25),
        ("Exchange switch (cut-through)", 100),
        ("Wire: switch -> cross-connect (20m)", 100),
        ("Co-lo switch (Arista 7130)", 100),
        ("Wire: switch -> server NIC (3m)", 15),
        ("NIC RX serialization (64B @ 10G)", 51),
        ("NIC processing (timestamping, DMA)", 200),
        ("IRQ delivery", 2000),
        ("NAPI softirq processing", 1000),
        ("IP + UDP protocol processing", 500),
        ("Socket buffer copy", 300),
        ("Context switch (wake application)", 2000),
        ("Syscall overhead (recvmsg)", 200),
        ("Copy to userspace", 200),
        ("--- Trading logic ---", 0),
        ("Signal computation", 500),
        ("Risk check", 200),
        ("--- Transmit path ---", 0),
        ("Syscall overhead (sendmsg)", 200),
        ("Kernel TX processing", 1000),
        ("NIC TX serialization (64B @ 10G)", 51),
        ("Wire: server -> exchange (reverse)", 240),
    ]

    bypass_components = [
        ("Wire: exchange -> switch (5m fiber)", 25),
        ("Exchange switch (cut-through)", 100),
        ("Wire: switch -> cross-connect (20m)", 100),
        ("Co-lo switch (Arista 7130)", 100),
        ("Wire: switch -> server NIC (3m)", 15),
        ("NIC RX serialization (64B @ 10G)", 51),
        ("NIC processing (timestamping, DMA)", 200),
        ("Poll-mode driver packet receive", 100),
        ("Packet parsing (userspace)", 100),
        ("--- Trading logic ---", 0),
        ("Signal computation", 500),
        ("Risk check", 200),
        ("--- Transmit path ---", 0),
        ("Userspace TX (write descriptor)", 100),
        ("NIC TX serialization (64B @ 10G)", 51),
        ("Wire: server -> exchange (reverse)", 240),
    ]

    for scenario_name, components in [("KERNEL STACK", kernel_components),
                                       ("KERNEL BYPASS (DPDK/ef_vi)", bypass_components)]:
        print(f"  Scenario: {scenario_name}")
        print("  " + "-" * 58)
        total_ns = 0
        for name, latency_ns in components:
            if latency_ns == 0:
                print(f"    {name}")
            else:
                total_ns += latency_ns
                if latency_ns >= 1000:
                    lat_str = f"{latency_ns/1000:.1f} us"
                else:
                    lat_str = f"{latency_ns} ns"
                bar = "#" * max(1, latency_ns // 100)
                print(f"    {name:<45} {lat_str:>8}  {bar}")

        print("  " + "-" * 58)
        if total_ns >= 1000:
            print(f"    {'TOTAL':.<45} {total_ns/1000:.1f} us")
        else:
            print(f"    {'TOTAL':.<45} {total_ns} ns")
        print()

    # Summary comparison
    kernel_total = sum(ns for _, ns in kernel_components)
    bypass_total = sum(ns for _, ns in bypass_components)
    savings = kernel_total - bypass_total
    pct = (savings / kernel_total) * 100

    print("  COMPARISON:")
    print(f"    Kernel stack:    {kernel_total/1000:.1f} us")
    print(f"    Kernel bypass:   {bypass_total/1000:.1f} us")
    print(f"    Savings:         {savings/1000:.1f} us  ({pct:.0f}%)")
    print(f"    FPGA (estimate): 0.3-0.8 us  (eliminates CPU entirely)")
    print()
    print("  Key takeaway: Kernel bypass reduces tick-to-trade latency by")
    print(f"  ~{pct:.0f}%, from {kernel_total/1000:.1f} us to {bypass_total/1000:.1f} us. The kernel network")
    print("  stack is the single largest latency contributor in a co-located")
    print("  HFT system, which is why kernel bypass is non-negotiable for")
    print("  competitive latency-sensitive strategies.")
    print()


# ===========================================================================
# KEY TAKEAWAYS
# ===========================================================================

KEY_TAKEAWAYS = """
KEY TAKEAWAYS - Day 64: Latency Anatomy
========================================

1. WIRE LATENCY: Light in fiber travels at ~68% of vacuum speed due to
   refraction (n=1.47). Microwave through air is ~40% faster, which is why
   HFT firms build microwave tower networks. In co-location, wire latency
   is negligible (sub-microsecond).

2. SERIALIZATION DELAY: t = packet_size_bits / link_rate_bps. At 10G+,
   serialization of small HFT packets (64B) is ~50 ns -- trivial. At 1G,
   it is ~500 ns and starts to matter.

3. SWITCH LATENCY: Cut-through switches forward after reading just the
   destination MAC (14 bytes), achieving 100-500 ns latency vs 3-10 us for
   store-and-forward. FPGA-based switches (Arista 7130) achieve sub-100 ns.

4. KERNEL LATENCY: The Linux kernel network stack adds 5-30 us per packet
   from interrupts, protocol processing, buffer copies, context switches,
   and syscall overhead. IRQ coalescing (if enabled) can add 50-100+ us.

5. KERNEL BYPASS: DPDK, ef_vi, and OpenOnload eliminate kernel overhead,
   reducing NIC-to-application latency from 5-30 us to 200-500 ns. This
   is the single most impactful optimization for co-located HFT systems.

6. LATENCY BUDGET: A co-located tick-to-trade budget of ~1-2 us requires
   kernel bypass, cut-through switches, and tight trading logic. Every
   component -- wire, serialization, switching, NIC, software -- must be
   optimized together.
"""


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    demo_wire_propagation_delay()
    demo_serialization_delay()
    demo_switch_latency()
    demo_syscall_overhead()
    demo_latency_budget()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Erik Rigtorp — practical low-latency tuning guide (kernel bypass,
#   busy-polling, NIC/CPU tuning, tick-to-trade budget) —
#   https://rigtorp.se/low-latency-guide/
# - Wikipedia — cut-through vs store-and-forward switching: when
#   forwarding starts and the FCS-check trade-off —
#   https://en.wikipedia.org/wiki/Cut-through_switching
# - Wikipedia — velocity factor: signal propagation speed vs c in
#   fiber/copper (why fiber is ~31% slower than microwave) —
#   https://en.wikipedia.org/wiki/Velocity_factor
# =============================================================================
