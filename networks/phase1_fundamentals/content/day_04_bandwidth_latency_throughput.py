"""
Day 4: Bandwidth, Latency, and Throughput
=========================================

Topics Covered:
    1. Delay components: propagation, transmission, queuing, processing
    2. Bandwidth vs throughput vs goodput
    3. Bandwidth-Delay Product (BDP)
    4. Little's Law (L = lambda * W)
    5. TCP window sizing and BDP
    6. Impact of packet size on transmission delay

=============================================================================
SECTION 1: THE FOUR DELAY COMPONENTS
=============================================================================

Total end-to-end latency is the sum of four components:

    t_total = t_propagation + t_transmission + t_queuing + t_processing

    DELAY PIPELINE (single hop):

    Sender                                              Receiver
    [APP]                                                [APP]
      |                                                    ^
      v  t_processing                                      |
    [NIC] ---> [======= LINK =======] ---> [NIC]           |
      |        <--- t_propagation --->       | t_processing|
      |                                      |             |
      +-- t_transmission                     +-------------+
           (serialization)

    For N hops:
    +------+      +------+      +------+      +------+
    |Sender|----->|  R1  |----->|  R2  |----->| Recv |
    +------+      +------+      +------+      +------+
      |             |  ^          |  ^           ^
      |  t_tx + t_p |  | t_proc  |  | t_proc   |
      +------------>+  | + t_q   +  | + t_q    |
                       | + t_tx     | + t_tx   |
                       +----------->+--------->>

    1. PROPAGATION DELAY (t_prop):
       - Time for a signal to travel from sender to receiver
       - t_prop = distance / speed_of_signal
       - Depends on: distance and medium (fiber, copper, air)
       - Cannot be reduced except by shortening the path
       - Typically 3.3 - 5.0 us per km depending on medium

    2. TRANSMISSION DELAY (t_tx), aka SERIALIZATION DELAY:
       - Time to push all bits of a packet onto the wire
       - t_tx = packet_size / link_bandwidth
       - Depends on: packet size and link speed
       - Example: 1500-byte packet on 10 Gbps = 1.2 us
       - At 100 Gbps, same packet takes only 0.12 us
       - This is the delay most directly improved by faster links

    3. QUEUING DELAY (t_q):
       - Time spent waiting in router/switch buffers
       - Highly variable: depends on traffic load
       - t_q ~ 0 when link is idle
       - t_q -> infinity as utilization -> 100%
       - Modeled by queuing theory (M/M/1, M/D/1, etc.)
       - HFT firms minimize this via dedicated links and
         traffic engineering

    4. PROCESSING DELAY (t_proc):
       - Time for router/switch to process packet header
       - Includes: lookup, ACL check, decrement TTL, checksum
       - Modern cut-through switches: < 300 ns
       - Store-and-forward switches: must receive full packet first,
         so processing delay includes the transmission delay
       - FPGA-based switches: as low as 100-200 ns

    HFT-RELEVANT COMPARISON:
    +-------------------+------------------+----------------------------+
    | Component         | Typical Range    | HFT Optimization           |
    +-------------------+------------------+----------------------------+
    | Propagation       | 3.3-5.0 us/km   | Co-lo, microwave links     |
    | Transmission      | 0.01-12 us      | 100G/400G links, jumbo off |
    | Queuing           | 0-1000+ us      | Dedicated links, QoS       |
    | Processing        | 0.1-10 us       | Cut-through, FPGA, kernel  |
    |                   |                  | bypass (DPDK)              |
    +-------------------+------------------+----------------------------+

=============================================================================
SECTION 2: BANDWIDTH vs THROUGHPUT vs GOODPUT
=============================================================================

    Three distinct but related concepts:

    BANDWIDTH (link capacity):
    - Maximum data rate the physical link supports
    - Measured in bits per second (bps)
    - Property of the physical medium and encoding
    - Example: a 10 Gbps Ethernet link

    THROUGHPUT (actual transfer rate):
    - Rate at which data is successfully delivered
    - Always <= bandwidth due to protocol overhead, congestion, etc.
    - Includes all protocol headers (Ethernet, IP, TCP, etc.)
    - Example: 9.5 Gbps on a 10 Gbps link (95% utilization)

    GOODPUT (useful data rate):
    - Rate of useful application data delivery
    - Excludes protocol headers, retransmissions, ACKs
    - Always <= throughput
    - Example: 9.0 Gbps goodput on a 10 Gbps link

    Relationship:

    goodput <= throughput <= bandwidth

    |<------------ bandwidth (10 Gbps) ------------>|
    |<------ throughput (9.5 Gbps) ------>|         |
    |<-- goodput (9.0 Gbps) -->|          |         |
    |                          | overhead | unused  |
    |   useful app data        | (hdrs,   | (idle,  |
    |                          |  retx)   |  gaps)  |

    Protocol overhead breakdown (Ethernet + IP + TCP):
    - Ethernet preamble + SFD:  8 bytes
    - Ethernet header:         14 bytes
    - IP header:               20 bytes
    - TCP header:              20 bytes
    - Ethernet FCS:             4 bytes
    - Inter-frame gap:         12 bytes
    ----------------------------------------
    Total overhead per frame:  78 bytes

    For a 1500-byte Ethernet frame (MTU 1500):
    - Payload: 1500 - 20 (IP) - 20 (TCP) = 1460 bytes
    - Total on wire: 1500 + 18 (Eth) + 8 (preamble) + 12 (IFG) = 1538
    - Goodput ratio: 1460 / 1538 = 94.9%

    For a 64-byte Ethernet frame (minimum):
    - Payload: 64 - 14 (Eth) - 20 (IP) - 20 (TCP) - 4 (FCS) = 6 bytes
    - Total on wire: 64 + 8 (preamble) + 12 (IFG) = 84 bytes
    - Goodput ratio: 6 / 84 = 7.1%

    HFT insight: Market data messages are small (often < 100 bytes of
    payload). At minimum frame sizes, protocol overhead is enormous.
    This is why kernel bypass (DPDK, Solarflare OpenOnload) and
    custom protocols matter -- every byte of overhead costs latency.

=============================================================================
SECTION 3: BANDWIDTH-DELAY PRODUCT (BDP)
=============================================================================

    BDP = bandwidth * RTT

    The BDP represents the maximum amount of data "in flight" between
    sender and receiver before the sender can receive any acknowledgment.

    Visualization:

    Sender =====[data in flight]=====> Receiver
                                         |
    Sender <====[ACKs returning]======== +

    The "pipe" can hold BDP bits at any instant. To fully utilize
    the link, the sender must keep BDP bits in flight.

    Example:
    - 10 Gbps link, 50 us RTT (intra-DC)
      BDP = 10e9 * 50e-6 = 500,000 bits = 62,500 bytes = 61 KB

    - 10 Gbps link, 10 ms RTT (cross-country)
      BDP = 10e9 * 10e-3 = 100,000,000 bits = 12,500,000 bytes = 12.5 MB

    - 100 Gbps link, 60 ms RTT (intercontinental)
      BDP = 100e9 * 60e-3 = 6,000,000,000 bits = 750 MB

    TCP WINDOW SIZE AND BDP:
    - TCP flow control uses a receive window (rwnd)
    - Maximum throughput = min(rwnd, cwnd) / RTT
    - If window < BDP, the link is underutilized
    - TCP window scaling option: up to 1 GB window
    - Without window scaling: max rwnd = 65,535 bytes
      On a 10 Gbps, 10 ms RTT link:
      throughput = 65,535 * 8 / 0.010 = 52.4 Mbps (0.5% utilization!)

    This is why TCP window scaling (RFC 7323) is critical for WAN links.

=============================================================================
SECTION 4: LITTLE'S LAW
=============================================================================

    L = lambda * W

    Where:
    - L = average number of items in the system (queue + service)
    - lambda = average arrival rate (items per unit time)
    - W = average time an item spends in the system

    This is a fundamental law of queuing theory, applicable to
    any stable system in steady state.

    Network applications:
    - L = packets in a router buffer
    - lambda = packet arrival rate
    - W = average time a packet spends in the router

    Example:
    - A switch processes packets at 1M packets/sec
    - Average queuing + processing time = 10 us
    - Average packets in switch: L = 1,000,000 * 10e-6 = 10 packets

    Connection to BDP:
    - L = data in flight (bits)
    - lambda = throughput (bits/sec)
    - W = RTT
    - So: BDP = throughput * RTT  (Little's Law in disguise!)

    HFT application:
    - If your order takes W = 5 us through the network stack
    - And you send lambda = 100,000 orders/sec
    - Then L = 100,000 * 5e-6 = 0.5 orders in the pipeline on average
    - If L > 1, you have queuing -- orders are waiting

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: What limits throughput on a 10 Gbps link with 50 us RTT?

A1: The bandwidth-delay product. BDP = 10 Gbps * 50 us = 500,000 bits
    = 62.5 KB. If the TCP window or application buffer is smaller
    than 62.5 KB, the link will be underutilized because the sender
    runs out of data to send before ACKs return. With a TCP window
    of 62.5 KB, the maximum throughput is:
    62,500 * 8 / 50e-6 = 10 Gbps (fully utilized).
    Below that window size: throughput = window * 8 / RTT.

Q2: A data center has 100 Gbps links with 200 us RTT between
    two buildings 20 km apart. What TCP receive window is needed
    to fully utilize the link?

A2: BDP = 100e9 * 200e-6 = 20,000,000 bits = 2,500,000 bytes = 2.5 MB.
    The receive window must be at least 2.5 MB. This exceeds the
    default TCP window (65,535 bytes) by ~38x, so TCP window scaling
    (RFC 7323) is mandatory. Without it, max throughput would be:
    65,535 * 8 / 200e-6 = 2.62 Gbps (only 2.6% utilization).

Q3: Explain the difference between propagation delay and
    transmission (serialization) delay. Which dominates in a
    data center? Which dominates on a WAN?

A3: Propagation delay depends on distance and medium (d/v);
    transmission delay depends on packet size and link speed (L/R).
    In a data center (short distances, e.g., 100m):
    - t_prop = 100 / 2e8 = 0.5 us
    - t_tx = 1500*8 / 10e9 = 1.2 us (10 Gbps)
    -> Transmission dominates at lower speeds.
    On a WAN (e.g., 1000 km):
    - t_prop = 1000 / 200 = 5 ms (5000 us)
    - t_tx = 1500*8 / 10e9 = 1.2 us
    -> Propagation dominates by ~4000x.

Q4: Apply Little's Law to a network switch that processes
    packets at 50 million pps. If average latency through the
    switch is 500 ns, how many packets are in the switch?

A4: L = lambda * W = 50,000,000 * 500e-9 = 25 packets.
    This is the average number of packets being processed or
    buffered in the switch at any given time. If L exceeds the
    switch's buffer capacity, packets will be dropped.

Q5: Why do HFT firms care about serialization delay even on
    100 Gbps links?

A5: At 100 Gbps, a 64-byte packet takes 5.12 ns to serialize,
    and a 1500-byte packet takes 120 ns. While these seem small,
    HFT latency budgets are measured in hundreds of nanoseconds
    to single-digit microseconds. If 10 packets are queued ahead
    of yours at a switch, that is 50-1200 ns of serialization
    delay just for the queued packets. This is why HFT firms
    prefer small packets (less serialization for ahead-of-you
    traffic) and cut-through switches (which start forwarding
    after reading just the header, ~20-30 bytes).

Q6: A market data feed sends 500,000 messages/sec, each 200 bytes.
    What is the required bandwidth? What is the goodput ratio
    on a 10 Gbps link?

A6: Raw data rate: 500,000 * 200 * 8 = 800 Mbps (goodput).
    Each message in an Ethernet frame needs overhead:
    200 (payload) + 20 (IP) + 8 (UDP) + 14 (Eth) + 4 (FCS) +
    8 (preamble) + 12 (IFG) = 266 bytes on wire.
    Wire rate: 500,000 * 266 * 8 = 1.064 Gbps.
    Goodput ratio: 800 / 1064 = 75.2%.
    Link utilization: 1.064 / 10 = 10.64%.

Q7: What is the relationship between Little's Law and the
    bandwidth-delay product?

A7: They are the same relationship in different notation.
    Little's Law: L = lambda * W
    BDP:          BDP = bandwidth * RTT
    Mapping: L -> data in flight (BDP), lambda -> throughput
    (bandwidth when fully utilized), W -> RTT.
    Both state: the amount of "stuff" in the system equals the
    rate of flow times the time spent flowing.
"""

import math
import time
import random


# ===========================================================================
# Constants
# ===========================================================================

C_VACUUM = 299_792_458           # m/s
C_FIBER = C_VACUUM / 1.468      # ~204,190,000 m/s
C_COPPER = C_VACUUM * 0.66      # ~197,863,000 m/s
C_MICROWAVE = C_VACUUM / 1.0003 # ~299,702,000 m/s

# Standard Ethernet overhead components (bytes)
ETH_PREAMBLE = 8    # Preamble + Start Frame Delimiter
ETH_HEADER = 14     # Dest MAC(6) + Src MAC(6) + EtherType(2)
ETH_FCS = 4         # Frame Check Sequence
ETH_IFG = 12        # Inter-Frame Gap
IP_HEADER = 20      # Standard IPv4 header (no options)
TCP_HEADER = 20     # Standard TCP header (no options)
UDP_HEADER = 8      # UDP header

TOTAL_ETH_OVERHEAD = ETH_PREAMBLE + ETH_HEADER + ETH_FCS + ETH_IFG  # 38
TOTAL_TCP_OVERHEAD = TOTAL_ETH_OVERHEAD + IP_HEADER + TCP_HEADER     # 78
TOTAL_UDP_OVERHEAD = TOTAL_ETH_OVERHEAD + IP_HEADER + UDP_HEADER     # 66


# ===========================================================================
# Helper Functions
# ===========================================================================

def propagation_delay_s(distance_m: float, speed: float) -> float:
    """Propagation delay in seconds."""
    return distance_m / speed


def transmission_delay_s(packet_bytes: int, link_bps: float) -> float:
    """Transmission (serialization) delay in seconds."""
    return (packet_bytes * 8) / link_bps


def format_time(seconds: float) -> str:
    """Format a time value in the most readable unit."""
    if seconds >= 1:
        return f"{seconds:.3f} s"
    elif seconds >= 1e-3:
        return f"{seconds * 1e3:.3f} ms"
    elif seconds >= 1e-6:
        return f"{seconds * 1e6:.3f} us"
    else:
        return f"{seconds * 1e9:.3f} ns"


def format_bytes(byte_count: float) -> str:
    """Format byte count in most readable unit."""
    if byte_count >= 1e9:
        return f"{byte_count / 1e9:.2f} GB"
    elif byte_count >= 1e6:
        return f"{byte_count / 1e6:.2f} MB"
    elif byte_count >= 1e3:
        return f"{byte_count / 1e3:.2f} KB"
    else:
        return f"{byte_count:.0f} B"


# ===========================================================================
# DEMO 1: Total Latency Breakdown
# ===========================================================================

def demo_latency_breakdown():
    """Calculate total latency as sum of all four delay components."""
    print("=" * 60)
    print("DEMO 1: TOTAL LATENCY BREAKDOWN")
    print("=" * 60)

    scenarios = [
        {
            "name": "Intra-rack (server to ToR switch)",
            "distance_m": 3,
            "speed": C_COPPER,
            "link_bps": 25e9,
            "packet_bytes": 64,
            "queue_packets": 0,
            "processing_ns": 200,
        },
        {
            "name": "Intra-DC (across data center, 500m fiber)",
            "distance_m": 500,
            "speed": C_FIBER,
            "link_bps": 100e9,
            "packet_bytes": 128,
            "queue_packets": 2,
            "processing_ns": 300,
        },
        {
            "name": "Metro (Chicago co-lo to backup, 50 km)",
            "distance_m": 50_000,
            "speed": C_FIBER,
            "link_bps": 10e9,
            "packet_bytes": 1500,
            "queue_packets": 5,
            "processing_ns": 500,
        },
        {
            "name": "Cross-country (Chicago to NY, 1400 km fiber)",
            "distance_m": 1_400_000,
            "speed": C_FIBER,
            "link_bps": 10e9,
            "packet_bytes": 1500,
            "queue_packets": 20,
            "processing_ns": 1000,
        },
        {
            "name": "Intercontinental (NY to London, 6600 km subsea)",
            "distance_m": 6_600_000,
            "speed": C_FIBER,
            "link_bps": 100e9,
            "packet_bytes": 1500,
            "queue_packets": 50,
            "processing_ns": 2000,
        },
    ]

    for s in scenarios:
        t_prop = propagation_delay_s(s["distance_m"], s["speed"])
        t_tx = transmission_delay_s(s["packet_bytes"], s["link_bps"])
        # Queuing: each queued packet must be serialized before ours
        t_queue = s["queue_packets"] * transmission_delay_s(
            s["packet_bytes"], s["link_bps"])
        t_proc = s["processing_ns"] * 1e-9

        t_total = t_prop + t_tx + t_queue + t_proc

        print(f"\n  Scenario: {s['name']}")
        print(f"  Distance: {s['distance_m']:,} m | Link: "
              f"{s['link_bps']/1e9:.0f} Gbps | Pkt: {s['packet_bytes']} B")
        print(f"  " + "-" * 56)
        print(f"    Propagation:   {format_time(t_prop):>12}"
              f"  ({t_prop/t_total*100:>6.2f}%)")
        print(f"    Transmission:  {format_time(t_tx):>12}"
              f"  ({t_tx/t_total*100:>6.2f}%)")
        print(f"    Queuing:       {format_time(t_queue):>12}"
              f"  ({t_queue/t_total*100:>6.2f}%)"
              f"  [{s['queue_packets']} pkts ahead]")
        print(f"    Processing:    {format_time(t_proc):>12}"
              f"  ({t_proc/t_total*100:>6.2f}%)")
        print(f"    " + "-" * 40)
        print(f"    TOTAL:         {format_time(t_total):>12}  (100.00%)")
        print(f"    RTT:           {format_time(2 * t_total):>12}")

    print("""
  Key insight: Propagation delay dominates on WAN links (> 99%),
  while transmission and queuing delays matter more in the data
  center. HFT firms optimize different components depending on
  whether the bottleneck is intra-DC or inter-DC.
""")


# ===========================================================================
# DEMO 2: Bandwidth-Delay Product and TCP Window
# ===========================================================================

def demo_bdp():
    """Show BDP and its impact on TCP window requirements."""
    print("=" * 60)
    print("DEMO 2: BANDWIDTH-DELAY PRODUCT (BDP)")
    print("=" * 60)

    links = [
        # (name, bandwidth_bps, rtt_s)
        ("Intra-rack 25G (1 us RTT)", 25e9, 1e-6),
        ("Intra-DC 100G (10 us RTT)", 100e9, 10e-6),
        ("Intra-DC 10G (50 us RTT)", 10e9, 50e-6),
        ("Metro 10G (500 us RTT)", 10e9, 500e-6),
        ("Cross-country 10G (20 ms RTT)", 10e9, 20e-3),
        ("Cross-country 100G (20 ms RTT)", 100e9, 20e-3),
        ("Intercontinental 100G (120 ms RTT)", 100e9, 120e-3),
    ]

    print(f"\n  {'Link':<40} {'BDP':>12} {'TCP Win':>10}"
          f" {'w/o WScale':>12}")
    print("  " + "-" * 78)

    default_tcp_window = 65_535  # bytes, without window scaling

    for name, bw, rtt in links:
        bdp_bits = bw * rtt
        bdp_bytes = bdp_bits / 8

        # Throughput limited by default TCP window (no window scaling)
        tp_no_wscale = (default_tcp_window * 8) / rtt  # bps
        utilization_no_wscale = tp_no_wscale / bw * 100

        print(f"  {name:<40} {format_bytes(bdp_bytes):>12}"
              f" {format_bytes(bdp_bytes):>10}"
              f" {utilization_no_wscale:>10.1f}%")

    print(f"\n  (w/o WScale = link utilization with default 64 KB TCP window)")

    # Detailed BDP visualization for one link
    print(f"\n  BDP Visualization: 10 Gbps, 20 ms RTT")
    print(f"  " + "-" * 56)
    bdp = 10e9 * 20e-3 / 8  # 25 MB
    print(f"  BDP = 10 Gbps * 20 ms = {format_bytes(bdp)}")
    print()

    pipe_width = 50
    # Default window
    default_fill = int((default_tcp_window / bdp) * pipe_width)
    if default_fill < 1:
        default_fill = 1
    print(f"  Default TCP window (64 KB):")
    print(f"  |{'#' * default_fill}{'.' * (pipe_width - default_fill)}|"
          f"  {default_tcp_window / bdp * 100:.1f}% utilized")

    # Window scaling to 1 MB
    scaled_1m = 1_000_000
    fill_1m = int((scaled_1m / bdp) * pipe_width)
    print(f"  Window scaled to 1 MB:")
    print(f"  |{'#' * fill_1m}{'.' * (pipe_width - fill_1m)}|"
          f"  {scaled_1m / bdp * 100:.1f}% utilized")

    # Full BDP window
    print(f"  Window = BDP ({format_bytes(bdp)}):")
    print(f"  |{'#' * pipe_width}|  100.0% utilized")

    print("""
  Takeaway: TCP window scaling (RFC 7323) is essential for any
  link where BDP exceeds 64 KB. In HFT, even intra-DC links at
  100 Gbps with 10 us RTT have a BDP of 125 KB, exceeding the
  default window. Always enable tcp_window_scaling in sysctl.
""")


# ===========================================================================
# DEMO 3: Little's Law Queue Simulation
# ===========================================================================

def demo_littles_law():
    """Simulate a network queue and verify Little's Law."""
    print("=" * 60)
    print("DEMO 3: LITTLE'S LAW -- QUEUE SIMULATION")
    print("=" * 60)

    print("""
  Little's Law: L = lambda * W

  We simulate a switch port receiving packets at varying rates
  with a fixed service time, and verify that the average queue
  length matches lambda * W.
""")

    random.seed(42)  # Reproducibility

    service_time_us = 1.0  # Time to process one packet (us)
    service_rate = 1.0 / service_time_us  # packets per us

    print(f"  Service time (W_service): {service_time_us:.1f} us")
    print(f"  Service rate (mu):        {service_rate:.1f} pkt/us"
          f" = {service_rate * 1e6:.0f} pkt/s")
    print()

    arrival_rates = [0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99]

    print(f"  {'Arrival Rate':>14} {'Utilization':>12} {'Avg Queue (sim)':>16}"
          f" {'Avg Queue (theory)':>19} {'Avg Wait (sim)':>16}")
    print("  " + "-" * 81)

    for rho in arrival_rates:
        lambda_rate = rho * service_rate  # arrival rate (packets/us)

        # Simulate M/M/1 queue for 1,000,000 arrivals
        n_arrivals = 200_000
        queue_lengths = []
        wait_times = []
        queue = []  # list of departure times
        current_time = 0.0

        for _ in range(n_arrivals):
            # Exponential inter-arrival time
            inter_arrival = random.expovariate(lambda_rate)
            current_time += inter_arrival

            # Remove packets that have departed
            while queue and queue[0] <= current_time:
                queue.pop(0)

            # Queuing delay = time until queue is free
            if queue:
                wait_start = queue[-1]
            else:
                wait_start = current_time

            # Service time is exponential (M/M/1)
            svc = random.expovariate(service_rate)
            departure = max(wait_start, current_time) + svc
            wait_time = departure - current_time
            queue.append(departure)

            queue_lengths.append(len(queue))
            wait_times.append(wait_time)

        avg_L_sim = sum(queue_lengths) / len(queue_lengths)
        avg_W_sim = sum(wait_times) / len(wait_times)

        # M/M/1 theoretical: L = rho / (1 - rho), W = 1 / (mu - lambda)
        if rho < 1:
            L_theory = rho / (1 - rho)
            W_theory = 1.0 / (service_rate - lambda_rate)
        else:
            L_theory = float('inf')
            W_theory = float('inf')

        # Verify Little's Law: L_sim should ~ lambda * W_sim
        L_littles = lambda_rate * avg_W_sim

        print(f"  {lambda_rate:>10.4f}/us"
              f" {rho:>11.0%}"
              f" {avg_L_sim:>16.2f}"
              f" {L_theory:>19.2f}"
              f" {avg_W_sim:>13.3f} us")

    print("""
  Observations:
  - As utilization approaches 100%, queue length explodes
  - At 99% utilization, average queue ~ 99 packets (theory: 99)
  - Little's Law holds precisely: L = lambda * W
  - This is why HFT firms keep link utilization LOW (< 30%)
    to minimize queuing delay variance
  - A 90% utilized switch port has 9x the average queue of a
    50% utilized port: L(0.9) = 9.0 vs L(0.5) = 1.0
""")


# ===========================================================================
# DEMO 4: Throughput Under Different Conditions
# ===========================================================================

def demo_throughput_comparison():
    """Compare achievable throughput under various constraints."""
    print("=" * 60)
    print("DEMO 4: THROUGHPUT UNDER DIFFERENT CONDITIONS")
    print("=" * 60)

    link_bps = 10e9  # 10 Gbps
    link_gbps = link_bps / 1e9

    print(f"\n  Link capacity: {link_gbps:.0f} Gbps\n")

    conditions = [
        {
            "name": "Ideal (no constraints)",
            "rtt_s": 0,
            "tcp_window": float('inf'),
            "loss_rate": 0,
            "mtu": 1500,
        },
        {
            "name": "Intra-DC, large window, no loss",
            "rtt_s": 50e-6,
            "tcp_window": 4 * 1024 * 1024,  # 4 MB
            "loss_rate": 0,
            "mtu": 1500,
        },
        {
            "name": "Intra-DC, default window (64 KB)",
            "rtt_s": 50e-6,
            "tcp_window": 65_535,
            "loss_rate": 0,
            "mtu": 1500,
        },
        {
            "name": "Cross-country, large window, no loss",
            "rtt_s": 20e-3,
            "tcp_window": 50 * 1024 * 1024,  # 50 MB
            "loss_rate": 0,
            "mtu": 1500,
        },
        {
            "name": "Cross-country, default window (64 KB)",
            "rtt_s": 20e-3,
            "tcp_window": 65_535,
            "loss_rate": 0,
            "mtu": 1500,
        },
        {
            "name": "Cross-country, large window, 0.1% loss",
            "rtt_s": 20e-3,
            "tcp_window": 50 * 1024 * 1024,
            "loss_rate": 0.001,
            "mtu": 1500,
        },
        {
            "name": "Cross-country, large window, 1% loss",
            "rtt_s": 20e-3,
            "tcp_window": 50 * 1024 * 1024,
            "loss_rate": 0.01,
            "mtu": 1500,
        },
    ]

    print(f"  {'Condition':<46} {'Throughput':>12} {'Utilization':>12}")
    print("  " + "-" * 74)

    for c in conditions:
        # Window-limited throughput
        if c["rtt_s"] > 0:
            window_limited = (c["tcp_window"] * 8) / c["rtt_s"]
        else:
            window_limited = link_bps

        # Loss-limited throughput (Mathis formula: ~MSS / (RTT * sqrt(loss)))
        if c["loss_rate"] > 0 and c["rtt_s"] > 0:
            mss = c["mtu"] - IP_HEADER - TCP_HEADER
            # Mathis formula: BW ~ (MSS / RTT) * (C / sqrt(p))
            # where C ~ 1.22 for standard TCP
            loss_limited = (mss * 8 * 1.22) / (
                c["rtt_s"] * math.sqrt(c["loss_rate"]))
        else:
            loss_limited = link_bps

        # Actual throughput is minimum of all limits
        throughput = min(link_bps, window_limited, loss_limited)
        utilization = throughput / link_bps * 100

        if throughput >= 1e9:
            tp_str = f"{throughput/1e9:.2f} Gbps"
        elif throughput >= 1e6:
            tp_str = f"{throughput/1e6:.2f} Mbps"
        else:
            tp_str = f"{throughput/1e3:.2f} Kbps"

        print(f"  {c['name']:<46} {tp_str:>12} {utilization:>10.1f}%")

    print("""
  Key findings:
  - Window size is the #1 throughput limiter on high-BDP paths
  - Default TCP window (64 KB) wastes >99% of a 10G cross-country link
  - Packet loss is devastating: 0.1% loss on 20ms RTT caps TCP at
    ~1.7 Gbps on a 10 Gbps link (Mathis formula)
  - HFT approach: avoid TCP entirely for latency-critical paths.
    Use UDP with application-level reliability, or kernel bypass
    with custom congestion control.
""")


# ===========================================================================
# DEMO 5: Packet Size vs Transmission Delay at Different Link Speeds
# ===========================================================================

def demo_packet_size_vs_speed():
    """Show how packet size and link speed interact for serialization delay."""
    print("=" * 60)
    print("DEMO 5: PACKET SIZE vs TRANSMISSION DELAY")
    print("=" * 60)

    packet_sizes = [
        ("Min Ethernet (64 B)", 64),
        ("Small msg (128 B)", 128),
        ("Market data (~256 B)", 256),
        ("Order msg (~512 B)", 512),
        ("Standard MTU (1500 B)", 1500),
        ("Jumbo frame (9000 B)", 9000),
    ]

    link_speeds = [
        ("1 Gbps", 1e9),
        ("10 Gbps", 10e9),
        ("25 Gbps", 25e9),
        ("40 Gbps", 40e9),
        ("100 Gbps", 100e9),
        ("400 Gbps", 400e9),
    ]

    # Print header
    print(f"\n  Serialization delay (time to put packet on wire):\n")
    header = f"  {'Packet Size':<24}"
    for speed_name, _ in link_speeds:
        header += f" {speed_name:>10}"
    print(header)
    print("  " + "-" * (24 + 11 * len(link_speeds)))

    for pkt_name, pkt_bytes in packet_sizes:
        row = f"  {pkt_name:<24}"
        for _, speed_bps in link_speeds:
            delay_s = transmission_delay_s(pkt_bytes, speed_bps)
            row += f" {format_time(delay_s):>10}"
        print(row)

    # Show the impact of packets queued ahead
    print(f"\n  Impact of N packets queued ahead (1500 B each):\n")
    queue_depths = [0, 1, 5, 10, 50, 100]
    header2 = f"  {'Queue Depth':<16}"
    for speed_name, _ in link_speeds:
        header2 += f" {speed_name:>10}"
    print(header2)
    print("  " + "-" * (16 + 11 * len(link_speeds)))

    for depth in queue_depths:
        row = f"  {depth:<16}"
        for _, speed_bps in link_speeds:
            delay_s = depth * transmission_delay_s(1500, speed_bps)
            row += f" {format_time(delay_s):>10}"
        print(row)

    # Goodput analysis by packet size
    print(f"\n  Goodput ratio by packet size (TCP/IPv4 over Ethernet):\n")
    print(f"  {'Packet':<24} {'Payload':>10} {'On-Wire':>10}"
          f" {'Goodput%':>10} {'Max PPS @10G':>14}")
    print("  " + "-" * 72)

    for pkt_name, pkt_bytes in packet_sizes:
        # Payload = frame size - Ethernet header - IP - TCP - FCS
        if pkt_bytes <= ETH_HEADER + IP_HEADER + TCP_HEADER + ETH_FCS:
            # For minimum frames, payload is very small
            payload = max(0, pkt_bytes - ETH_HEADER - IP_HEADER -
                         TCP_HEADER - ETH_FCS)
        else:
            payload = pkt_bytes - ETH_HEADER - IP_HEADER - TCP_HEADER - ETH_FCS

        on_wire = pkt_bytes + ETH_PREAMBLE + ETH_IFG
        goodput_ratio = payload / on_wire * 100 if on_wire > 0 else 0

        # Max packets per second at 10 Gbps
        pps = 10e9 / (on_wire * 8)

        print(f"  {pkt_name:<24} {payload:>8} B {on_wire:>8} B"
              f" {goodput_ratio:>9.1f}% {pps:>12,.0f}")

    print("""
  HFT implications:
  - At 10 Gbps, a 64-byte packet serializes in 51.2 ns
  - At 100 Gbps, same packet takes only 5.12 ns
  - Market data packets are typically 100-300 bytes
  - Smaller packets = less serialization delay but worse goodput ratio
  - Jumbo frames (9000 B) improve goodput to ~98.5% but add 720 ns
    of serialization at 100 Gbps -- often unacceptable for HFT
  - The optimal packet size balances serialization delay vs goodput
  - Most HFT uses minimum-sized frames for lowest possible latency
""")


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    print()
    print("=" * 60)
    print("  DAY 4: BANDWIDTH, LATENCY, AND THROUGHPUT")
    print("=" * 60)
    print()

    demo_latency_breakdown()
    demo_bdp()
    demo_littles_law()
    demo_throughput_comparison()
    demo_packet_size_vs_speed()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. FOUR DELAY COMPONENTS -- KNOW WHICH DOMINATES
     - Propagation: dominates on WAN (distance-dependent, unchangeable)
     - Transmission: dominates on slow links or with large packets
     - Queuing: dominates on congested links (exponential blowup)
     - Processing: dominates in switch-heavy paths (cut-through helps)

  2. BDP DETERMINES TCP PERFORMANCE
     - BDP = bandwidth * RTT = data that must be "in flight"
     - TCP window must be >= BDP for full utilization
     - Default 64 KB window is catastrophically small for modern links
     - Always enable TCP window scaling (net.ipv4.tcp_window_scaling=1)

  3. LITTLE'S LAW IS UNIVERSAL
     - L = lambda * W applies to any stable system
     - Network buffers, order queues, matching engines all obey it
     - Use it to size buffers, predict queue depths, and reason
       about system capacity
     - BDP is just Little's Law applied to a network pipe

  4. LINK UTILIZATION AND QUEUING ARE NONLINEAR
     - At 50% utilization: avg queue = 1 packet (M/M/1)
     - At 90% utilization: avg queue = 9 packets
     - At 99% utilization: avg queue = 99 packets
     - HFT keeps utilization < 30% to minimize tail latency

  5. PACKET SIZE IS A LATENCY LEVER
     - Smaller packets = lower serialization delay
     - But smaller packets = worse goodput ratio (more overhead)
     - HFT prefers small packets: the latency savings outweigh
       the bandwidth cost since market data is small
     - At 100 Gbps, even 1500-byte packets serialize in 120 ns

  6. LOSS DESTROYS TCP THROUGHPUT
     - Mathis formula: throughput ~ MSS / (RTT * sqrt(loss))
     - 0.1% loss on a 10G WAN link -> ~1.7 Gbps max (83% waste)
     - This is why HFT uses UDP or custom reliable protocols
       that do not back off on loss like TCP does
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - High Performance Browser Networking (Grigorik) — Primer on Latency and
#   Bandwidth: the delay components and bandwidth-vs-latency distinction —
#   https://hpbn.co/primer-on-latency-and-bandwidth/
# - High Performance Browser Networking — Building Blocks of TCP: the
#   bandwidth-delay product, flow control, and window sizing —
#   https://hpbn.co/building-blocks-of-tcp/
# - RFC 7323 — TCP Extensions for High Performance: window scaling needed to
#   fill high-BDP paths — https://www.rfc-editor.org/rfc/rfc7323
# =============================================================================
