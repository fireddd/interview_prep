"""
Bonus 06: TCP Offloads (TSO/GRO/GSO) -- and Why HFT Disables Them All
=======================================================================

Modern NICs offer a suite of offload features that move work from the CPU
to the network card. For general-purpose servers, these are free performance
wins: higher throughput with lower CPU usage. But for HFT systems chasing
single-digit microsecond latency, every one of these offloads is a liability.

This module covers the five major NIC offloads, explains exactly how each
works at the packet/buffer level, and then explains why latency-sensitive
trading firms systematically disable them.

Topics covered:
    1. TCP Segmentation Offload (TSO)
    2. Generic Receive Offload (GRO)
    3. Generic Segmentation Offload (GSO) -- software fallback for TSO
    4. Large Receive Offload (LRO)
    5. Checksum offload (TX and RX)
    6. Why HFT disables them all
    7. ethtool -K: toggling offloads on Linux

=============================================================================
1. TCP SEGMENTATION OFFLOAD (TSO)
=============================================================================

Without TSO (CPU segments):

    Application: write(socket, 64KB_buffer)
                         |
                         v
    TCP stack:  Split into ~44 MSS-sized segments (1460 bytes each)
                Generate 44 TCP headers (seq numbers, checksums)
                         |
                         v (44 separate packets)
    IP layer:   Add IP header to each of 44 packets
                         |
                         v (44 packets with full headers)
    NIC driver: Transmit 44 small packets one at a time
                         |
                         v
    Wire:       44 separate frames on the wire


With TSO (NIC segments):

    Application: write(socket, 64KB_buffer)
                         |
                         v
    TCP stack:  Hand ONE 64KB "super-segment" to the NIC
                Include template TCP/IP headers + MSS hint
                         |
                         v (1 large buffer)
    NIC driver: DMA one large buffer to NIC
                         |
                         v
    NIC HW:     Split buffer into MSS-sized segments
                Generate per-segment TCP headers (seq nums, checksums)
                         |
                         v (44 frames on the wire)
    Wire:       44 separate frames -- identical result

    CPU savings: 43 fewer header constructions, 43 fewer DMA setups,
    the TCP stack processes ONE packet instead of 44.


=============================================================================
2. GENERIC RECEIVE OFFLOAD (GRO)
=============================================================================

Without GRO (per-packet processing):

    Wire:    pkt1(1460B) pkt2(1460B) pkt3(1460B) pkt4(1460B)
                |            |            |            |
                v            v            v            v
    NIC:     IRQ/NAPI    IRQ/NAPI    IRQ/NAPI    IRQ/NAPI
                |            |            |            |
                v            v            v            v
    Stack:   TCP process  TCP process  TCP process  TCP process
             (per-packet   overhead x4)
                |            |            |            |
                v            v            v            v
    App:     recv(1460)  recv(1460)  recv(1460)  recv(1460)


With GRO (coalesced processing):

    Wire:    pkt1(1460B) pkt2(1460B) pkt3(1460B) pkt4(1460B)
                |            |            |            |
                v            v            v            v
    NIC:     Queued in driver NAPI poll loop
                |
                v
    Driver:  ┌─────────────────────────────────────────┐
             │  GRO engine: wait for more packets...   │
             │  Coalesce 4 packets into 1 large buffer │
             │  (same flow, consecutive seq numbers)   │
             │  Result: 1 x 5840B super-packet         │
             └─────────────────────────────────────────┘
                |
                v
    Stack:   TCP process x1 (for the merged 5840B buffer)
                |
                v
    App:     recv(5840)   <-- one call instead of four

    Savings: 75% fewer per-packet operations in the network stack.
    Cost:    The driver WAITS to accumulate packets -- adds BATCHING DELAY.


=============================================================================
3. GENERIC SEGMENTATION OFFLOAD (GSO) -- Software Fallback for TSO
=============================================================================

    When the NIC does NOT support TSO in hardware:

    Application: write(socket, 64KB_buffer)
                         |
                         v
    TCP stack:  Create ONE large "super-segment" (just like TSO path)
                Do NOT segment yet -- pass it down as-is
                         |
                         v (1 large buffer)
    IP layer:   Pass through -- still one large buffer
                         |
                         v (1 large buffer, still not segmented)
    GSO layer:  RIGHT BEFORE the driver: segment into MSS chunks
                Generate per-segment TCP/IP headers
                         |
                         v (44 packets)
    NIC driver: Transmit 44 packets normally

    Why bother? The large buffer traverses the ENTIRE network stack as ONE
    packet. Firewall rules, routing decisions, traffic shaping, queueing --
    all happen once instead of 44 times. Segmentation is deferred to the
    LAST POSSIBLE MOMENT.


=============================================================================
4. LARGE RECEIVE OFFLOAD (LRO)
=============================================================================

    Similar to GRO but done in NIC FIRMWARE/HARDWARE:

    Wire:    pkt1  pkt2  pkt3  pkt4
               |     |     |     |
               v     v     v     v
    NIC HW:  ┌────────────────────────────┐
             │ LRO engine (in firmware):  │
             │ Merge packets from same    │
             │ TCP flow into one large    │
             │ buffer before DMA to host  │
             └────────────────────────────┘
               |
               v (1 large merged buffer)
    Host:    TCP stack sees one large packet

    Problems with LRO:
    - Done in firmware -- cannot be updated/fixed easily
    - Modifies TCP headers in ways that break forwarding/bridging
    - Cannot handle all edge cases (out-of-order, different options)
    - Largely SUPERSEDED by GRO which is more flexible (software-based)

    HFT concern: Same batching delay as GRO, but less controllable.


=============================================================================
5. CHECKSUM OFFLOAD (TX and RX)
=============================================================================

    TX Checksum Offload:
    ┌──────────┐                              ┌──────────┐
    │   CPU    │  Partial checksum +           │   NIC    │
    │          │  offload descriptor           │          │
    │ Builds   │ ──────────────────────────>   │ Computes │
    │ packet   │  (tells NIC where to put      │ final    │
    │ with     │   the checksum and what       │ checksum │
    │ pseudo-  │   data to checksum)           │ in HW    │
    │ header   │                               │          │
    └──────────┘                               └──────────┘

    RX Checksum Offload:
    ┌──────────┐                              ┌──────────┐
    │   NIC    │  Packet + checksum status     │   CPU    │
    │          │  flag in descriptor           │          │
    │ Receives │ ──────────────────────────>   │ Skips    │
    │ packet,  │  (CHECKSUM_UNNECESSARY or     │ checksum │
    │ verifies │   CHECKSUM_COMPLETE with      │ verify   │
    │ checksum │   computed value)             │          │
    └──────────┘                               └──────────┘

    CPU savings: checksum computation over every byte of every packet.
    For a 1500B packet, that is ~750 16-bit additions saved per packet.


=============================================================================
6. WHY HFT DISABLES THEM ALL
=============================================================================

    Offloads OPTIMIZE FOR THROUGHPUT at the cost of LATENCY:

    ┌─────────────────────────────────────────────────────────────────────┐
    │             OFFLOADS ON (throughput-optimized)                     │
    │                                                                   │
    │  Time ──────────────────────────────────────────────────────>      │
    │                                                                   │
    │  TX path:  App write ──> TCP (1 pkt) ──> NIC segments ──> Wire   │
    │                                          ~~~~~~~~~~~~~~~          │
    │                                          TSO delay: NIC must      │
    │                                          segment + checksum       │
    │                                          each piece (variable)    │
    │                                                                   │
    │  RX path:  Wire ──> NIC ──> GRO wait... wait... ──> Stack ──> App│
    │                             ~~~~~~~~~~~~~~~~~~~~~                 │
    │                             GRO delay: driver batches             │
    │                             packets before passing up             │
    │                             (adds 10-50us of jitter!)             │
    └─────────────────────────────────────────────────────────────────────┘

    ┌─────────────────────────────────────────────────────────────────────┐
    │             OFFLOADS OFF (latency-optimized)                      │
    │                                                                   │
    │  Time ──────────────────────────────────────────────────────>      │
    │                                                                   │
    │  TX path:  App write ──> TCP segments ──> NIC transmits ──> Wire │
    │            (CPU does segmentation -- deterministic time)          │
    │                                                                   │
    │  RX path:  Wire ──> NIC ──> Stack immediately ──> App            │
    │            (each packet delivered instantly, no batching)         │
    │                                                                   │
    │  Result: Higher CPU usage, but DETERMINISTIC first-packet latency│
    └─────────────────────────────────────────────────────────────────────┘


    LATENCY TIMELINE -- WHERE EACH OFFLOAD ADDS DELAY:

    Receive path (single market data packet arriving):

    Without offloads (FAST):
    t=0us     NIC receives packet
    t=0.5us   IRQ fires, driver passes packet to stack
    t=1.0us   TCP processes, data in socket buffer
    t=1.2us   Application reads data
              Total: ~1.2us wire-to-app

    With GRO enabled (SLOW, VARIABLE):
    t=0us     NIC receives packet
    t=0.5us   Driver receives packet, starts GRO timer
    t=1-50us  GRO WAITS for more packets to coalesce...
    t=??us    GRO timeout or batch full, passes to stack
    t=??+1us  TCP processes, data in socket buffer
    t=??+1.2  Application reads data
              Total: 2-51us wire-to-app (UNPREDICTABLE!)

    Transmit path (single order being sent):

    Without offloads (FAST, DETERMINISTIC):
    t=0us     App calls send()
    t=0.2us   TCP builds segment, computes checksum
    t=0.5us   Driver hands single packet to NIC
    t=0.7us   NIC transmits on wire
              Total: ~0.7us app-to-wire

    With TSO + checksum offload (VARIABLE):
    t=0us     App calls send()
    t=0.1us   TCP builds super-segment (skips segmentation)
    t=0.3us   Driver DMAs large buffer to NIC
    t=0.3-2us NIC segments buffer, computes checksums
              (time varies with buffer size and NIC load!)
    t=??us    First segment hits the wire
              Total: 0.5-2.3us app-to-wire (VARIABLE!)


    ┌─────────────────────────────────────────────────────────┐
    │  OFFLOAD    │  WHAT IT DOES         │  HFT PROBLEM     │
    ├─────────────┼───────────────────────┼───────────────────┤
    │  TSO        │ NIC segments large    │ Variable NIC      │
    │             │ buffers               │ processing time   │
    ├─────────────┼───────────────────────┼───────────────────┤
    │  GRO        │ Driver coalesces      │ Batching delay    │
    │             │ rx packets            │ (10-50us jitter)  │
    ├─────────────┼───────────────────────┼───────────────────┤
    │  GSO        │ Deferred segmentation │ Same as TSO but   │
    │             │ in software           │ in CPU (less bad) │
    ├─────────────┼───────────────────────┼───────────────────┤
    │  LRO        │ NIC firmware merges   │ Batching delay +  │
    │             │ rx packets            │ breaks forwarding │
    ├─────────────┼───────────────────────┼───────────────────┤
    │  Checksum   │ NIC computes          │ Variable HW time  │
    │  offload    │ checksums             │ (usually minimal) │
    └─────────────┴───────────────────────┴───────────────────┘

    HFT cares about FIRST-PACKET LATENCY, not bulk throughput.
    A single coalescing delay can cost a trade worth millions.


=============================================================================
7. ethtool -K: TOGGLING OFFLOADS ON LINUX
=============================================================================

    # Show current offload settings
    ethtool -k eth0

    # Disable all offloads for HFT
    ethtool -K eth0 tso off          # TCP Segmentation Offload
    ethtool -K eth0 gso off          # Generic Segmentation Offload
    ethtool -K eth0 gro off          # Generic Receive Offload
    ethtool -K eth0 lro off          # Large Receive Offload
    ethtool -K eth0 tx off           # TX checksum offload
    ethtool -K eth0 rx off           # RX checksum offload
    ethtool -K eth0 sg off           # Scatter-Gather (used by TSO)

    # One-liner to disable everything:
    ethtool -K eth0 tso off gso off gro off lro off tx off rx off sg off

    # Verify:
    ethtool -k eth0 | grep -E '(offload|segmentation|checksum|scatter)'

    NOTE: Some offloads cannot be changed independently. Disabling TSO
    may automatically disable GSO. Disabling scatter-gather may force
    TSO off. Check ethtool output after changes.


=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q1: Why would you disable GRO on a trading server?
A1: GRO coalesces incoming packets by having the driver wait to accumulate
    multiple packets from the same flow before passing them up the stack.
    This batching introduces variable delay (10-50 microseconds of jitter)
    on first-packet delivery. For HFT, you need each market data packet
    delivered to the application the instant it arrives -- any coalescing
    delay means you see the price update later than a competitor who has
    GRO disabled. The throughput benefit (fewer per-packet processing calls)
    is irrelevant when you are processing single small packets on the
    critical path.

Q2: What is the tradeoff of disabling TSO?
A2: With TSO disabled, the CPU must segment large buffers into MSS-sized
    chunks itself, adding per-segment header construction and checksum
    computation. This increases CPU utilization, especially for bulk
    transfers. However, the CPU segmentation time is DETERMINISTIC -- it
    depends only on buffer size, not on NIC hardware state or load. With
    TSO enabled, the NIC's segmentation time is variable and opaque.
    For HFT, deterministic latency trumps CPU efficiency. In practice,
    HFT order messages are small (50-200 bytes) and do not need
    segmentation at all, so the CPU cost is negligible on the hot path.

Q3: How do you check and configure NIC offloads on Linux?
A3: Use ethtool:
    - ethtool -k <interface>  (lowercase k) shows current offload settings
    - ethtool -K <interface>  (uppercase K) sets offload features
    Example: ethtool -K eth0 tso off gro off lro off
    To verify changes took effect, run ethtool -k again and grep for the
    relevant features. Note that some features have dependencies -- for
    instance, TSO may require scatter-gather to be enabled, so disabling
    SG may also disable TSO.

Q4: Why might checksum offload still be acceptable in HFT?
A4: Unlike GRO/TSO/LRO which involve batching or variable-length
    processing, checksum computation is a fixed-time operation on a
    per-packet basis. The NIC computes the checksum as the data flows
    through anyway, so the additional latency is minimal and predictable
    (typically <100ns). Some HFT firms keep RX checksum offload enabled
    because it saves CPU cycles without adding meaningful jitter. TX
    checksum offload is more debatable -- it adds a small variable delay
    in the NIC's TX pipeline. The decision depends on the specific NIC
    hardware and the firm's latency budget.

=============================================================================
KEY TAKEAWAYS FOR HFT
=============================================================================
- NIC offloads trade LATENCY for THROUGHPUT -- the opposite of what HFT wants
- GRO is the worst offender: 10-50us of jitter from packet coalescing
- TSO moves segmentation to the NIC where timing is variable and opaque
- LRO is deprecated in favor of GRO but has the same batching problem
- Checksum offload has the smallest latency impact and may be kept enabled
- ethtool -K is the standard tool for toggling offloads on Linux
- HFT order messages are small (<200B) so segmentation offloads are moot
- Always verify offload settings with ethtool -k after system boot
- Offload defaults often reset after driver reload or system updates
"""

import os
import sys
import time
import struct
import hashlib
import socket
import subprocess
import threading


# =============================================================================
# DEMO 1: Check Current Offload Settings (ethtool or simulated)
# =============================================================================

def demo_1_check_offload_settings():
    """Show current NIC offload settings using ethtool or simulated output.

    On Linux with ethtool installed, runs the real command.
    Otherwise, displays realistic simulated output to illustrate the concept.
    """
    print("  Checking NIC offload settings...")
    print()

    # Try to run real ethtool on Linux
    real_output = None
    if sys.platform == 'linux':
        try:
            # Find first non-loopback interface
            interfaces = os.listdir('/sys/class/net/')
            iface = None
            for name in interfaces:
                if name != 'lo':
                    iface = name
                    break

            if iface:
                result = subprocess.run(
                    ['ethtool', '-k', iface],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    real_output = result.stdout
                    print(f"  Real ethtool output for {iface}:")
                    # Show only offload-related lines
                    for line in real_output.splitlines():
                        lower = line.lower()
                        if any(kw in lower for kw in [
                            'offload', 'segmentation', 'checksum',
                            'scatter', 'generic-receive', 'large-receive'
                        ]):
                            print(f"    {line.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired, PermissionError):
            pass

    if real_output is None:
        print("  Simulated ethtool -k eth0 output (typical defaults):")
        print()
        simulated = {
            'rx-checksumming':                ('on',  'RX checksum offload'),
            'tx-checksumming':                ('on',  'TX checksum offload'),
            'scatter-gather':                 ('on',  'Required for TSO'),
            'tcp-segmentation-offload':       ('on',  'TSO - NIC segments large buffers'),
            'generic-segmentation-offload':   ('on',  'GSO - software TSO fallback'),
            'generic-receive-offload':        ('on',  'GRO - coalesce rx packets'),
            'large-receive-offload':          ('off', 'LRO - HW rx coalescing (deprecated)'),
            'rx-vlan-offload':                ('on',  'VLAN tag stripping'),
            'tx-vlan-offload':                ('on',  'VLAN tag insertion'),
        }
        for feature, (state, desc) in simulated.items():
            print(f"    {feature + ':':<42s} {state:<5s}  # {desc}")

    print()
    print("  HFT-optimized settings would disable:")
    print("    ethtool -K eth0 tso off gso off gro off lro off")
    print()
    print("  Checksum offload decision depends on NIC model:")
    print("    - Solarflare/Xilinx: keep rx checksum on (fixed-time HW)")
    print("    - Mellanox ConnectX: keep rx checksum on (minimal impact)")
    print("    - Unknown NIC: benchmark before deciding")


# =============================================================================
# DEMO 2: TSO Simulator -- Large Buffer Segmentation
# =============================================================================

def demo_2_tso_simulation():
    """Simulate how TSO segments a large buffer into MSS-sized chunks.

    Shows the CPU work saved when the NIC handles segmentation vs. the CPU
    doing it in the TCP stack.
    """
    print("  Simulating TCP Segmentation Offload (TSO)...")
    print()

    MSS = 1460          # Maximum Segment Size (typical for 1500B MTU)
    IP_HEADER = 20
    TCP_HEADER = 20
    TOTAL_HEADER = IP_HEADER + TCP_HEADER
    BUFFER_SIZE = 64 * 1024   # 64KB -- typical TSO max

    payload = os.urandom(BUFFER_SIZE)
    seq_base = 1000000

    # --- Without TSO: CPU segments ---
    print("  Without TSO (CPU segments):")
    cpu_segments = []
    start = time.perf_counter()

    offset = 0
    seq = seq_base
    while offset < len(payload):
        chunk_end = min(offset + MSS, len(payload))
        chunk = payload[offset:chunk_end]
        chunk_len = len(chunk)

        # Simulate building TCP header
        tcp_hdr = struct.pack('!HHIIBBHHH',
            12345,          # src port
            80,             # dst port
            seq,            # sequence number
            0,              # ack number
            (5 << 4),       # data offset (5 x 32-bit words)
            0x10,           # flags (ACK)
            65535,          # window
            0,              # checksum (would compute here)
            0               # urgent pointer
        )

        # Simulate computing TCP checksum (simplified)
        csum = 0
        for i in range(0, len(chunk) - 1, 2):
            csum += (chunk[i] << 8) + chunk[i + 1]
        csum = (csum >> 16) + (csum & 0xFFFF)

        cpu_segments.append((tcp_hdr, chunk))
        seq += chunk_len
        offset = chunk_end

    cpu_time = time.perf_counter() - start

    print(f"    Buffer size:        {BUFFER_SIZE:,} bytes")
    print(f"    MSS:                {MSS} bytes")
    print(f"    Segments created:   {len(cpu_segments)}")
    print(f"    Headers built:      {len(cpu_segments)}")
    print(f"    Checksums computed: {len(cpu_segments)}")
    print(f"    CPU time:           {cpu_time * 1_000_000:.1f} us")

    # --- With TSO: NIC segments ---
    print()
    print("  With TSO (NIC segments):")
    start = time.perf_counter()

    # CPU just builds ONE template header
    template_hdr = struct.pack('!HHIIBBHHH',
        12345, 80, seq_base, 0, (5 << 4), 0x10, 65535, 0, 0
    )
    # CPU hands the whole buffer + template + MSS hint to NIC
    # The NIC does the rest in hardware
    tso_descriptor = {
        'header_template': template_hdr,
        'payload': payload,      # entire 64KB buffer
        'mss': MSS,
        'start_seq': seq_base,
    }

    tso_time = time.perf_counter() - start

    num_segments = (BUFFER_SIZE + MSS - 1) // MSS
    print(f"    Buffer size:        {BUFFER_SIZE:,} bytes")
    print(f"    Handed to NIC as:   1 large buffer + template header")
    print(f"    NIC will produce:   {num_segments} segments (in hardware)")
    print(f"    Headers built:      1 (template only)")
    print(f"    Checksums computed: 0 (NIC does it)")
    print(f"    CPU time:           {tso_time * 1_000_000:.1f} us")

    print()
    speedup = cpu_time / tso_time if tso_time > 0 else float('inf')
    print(f"  CPU work reduction: {speedup:.1f}x less CPU time with TSO")
    print(f"  But: NIC segmentation adds variable hardware delay")
    print(f"  HFT tradeoff: {cpu_time * 1_000_000:.1f}us of deterministic CPU work")
    print(f"  vs. unknown NIC processing time")


# =============================================================================
# DEMO 3: GRO Coalescing Delay Simulator
# =============================================================================

def demo_3_gro_coalescing_delay():
    """Simulate the batching delay introduced by GRO.

    Shows how waiting to coalesce packets delays first-packet delivery.
    """
    print("  Simulating GRO coalescing delay...")
    print()

    # Simulate a stream of incoming market data packets
    NUM_PACKETS = 20
    PACKET_SIZE = 200         # typical market data update
    GRO_BATCH_SIZE = 4        # GRO tries to coalesce this many
    GRO_TIMEOUT_US = 40.0     # GRO timeout in microseconds
    INTER_PACKET_GAP_US = 5.0 # average gap between packets

    print("  Scenario: 20 market data packets arriving every ~5us")
    print(f"  GRO batch size: {GRO_BATCH_SIZE} packets")
    print(f"  GRO timeout: {GRO_TIMEOUT_US}us")
    print()

    # --- Without GRO ---
    print("  WITHOUT GRO (immediate delivery):")
    print(f"  {'Packet':>8s} | {'Arrival':>10s} | {'Delivered':>10s} | {'Latency':>10s}")
    print(f"  {'-'*8} | {'-'*10} | {'-'*10} | {'-'*10}")

    arrival_times = []
    t = 0.0
    for i in range(NUM_PACKETS):
        arrival_times.append(t)
        # Without GRO: immediate delivery (just NIC->driver->stack time)
        processing_delay = 0.8  # ~0.8us NIC-to-app
        delivered = t + processing_delay
        if i < 8 or i >= NUM_PACKETS - 2:
            print(f"  pkt_{i:>4d} | {t:>8.1f}us | {delivered:>8.1f}us | "
                  f"{processing_delay:>8.1f}us")
        elif i == 8:
            print(f"  {'...':>8s} | {'...':>10s} | {'...':>10s} | {'...':>10s}")
        t += INTER_PACKET_GAP_US

    no_gro_avg_latency = 0.8  # constant

    # --- With GRO ---
    print()
    print("  WITH GRO (batched delivery):")
    print(f"  {'Packet':>8s} | {'Arrival':>10s} | {'Delivered':>10s} | "
          f"{'Latency':>10s} | {'Note':s}")
    print(f"  {'-'*8} | {'-'*10} | {'-'*10} | {'-'*10} | {'-'*20}")

    gro_latencies = []
    batch_start_idx = 0
    batch_start_time = arrival_times[0]
    line_count = 0

    for i in range(NUM_PACKETS):
        packets_in_batch = i - batch_start_idx + 1

        # GRO delivers when batch is full OR timeout expires
        batch_full = packets_in_batch >= GRO_BATCH_SIZE
        timed_out = (arrival_times[i] - batch_start_time) >= GRO_TIMEOUT_US

        if batch_full or timed_out or i == NUM_PACKETS - 1:
            # All packets in this batch are delivered NOW
            delivery_time = arrival_times[i] + 0.8  # processing after coalesce
            note = "batch full" if batch_full else "timeout"
            if i == NUM_PACKETS - 1:
                note = "flush"

            for j in range(batch_start_idx, i + 1):
                latency = delivery_time - arrival_times[j]
                gro_latencies.append(latency)
                if line_count < 8 or i >= NUM_PACKETS - 2:
                    pkt_note = note if j == batch_start_idx else ""
                    print(f"  pkt_{j:>4d} | {arrival_times[j]:>8.1f}us | "
                          f"{delivery_time:>8.1f}us | {latency:>8.1f}us | {pkt_note}")
                elif line_count == 8:
                    print(f"  {'...':>8s} | {'...':>10s} | {'...':>10s} | "
                          f"{'...':>10s} | ")
                line_count += 1

            # Start new batch
            batch_start_idx = i + 1
            if i + 1 < NUM_PACKETS:
                batch_start_time = arrival_times[i + 1]

    print()
    avg_gro = sum(gro_latencies) / len(gro_latencies)
    max_gro = max(gro_latencies)
    print(f"  Without GRO -- avg latency: {no_gro_avg_latency:.1f}us "
          f"(constant, deterministic)")
    print(f"  With GRO    -- avg latency: {avg_gro:.1f}us, "
          f"max: {max_gro:.1f}us (variable!)")
    print(f"  GRO adds {avg_gro - no_gro_avg_latency:.1f}us average delay "
          f"and {max_gro - no_gro_avg_latency:.1f}us worst-case jitter")
    print()
    print("  For HFT: the FIRST packet in each batch suffers the most.")
    print("  That first packet is often the price update you need to act on.")


# =============================================================================
# DEMO 4: Software Checksum Cost Measurement
# =============================================================================

def demo_4_checksum_cost():
    """Measure the CPU cost of computing TCP/IP checksums in software.

    This is the work saved by checksum offload -- and the cost you pay
    if you disable it.
    """
    print("  Measuring software checksum computation cost...")
    print()

    # Internet checksum (RFC 1071): ones-complement sum of 16-bit words
    def internet_checksum(data):
        """Compute the standard Internet checksum (RFC 1071)."""
        if len(data) % 2:
            data = data + b'\x00'
        s = 0
        for i in range(0, len(data), 2):
            s += (data[i] << 8) + data[i + 1]
        # Fold 32-bit sum into 16 bits
        while s >> 16:
            s = (s >> 16) + (s & 0xFFFF)
        return ~s & 0xFFFF

    # Test different packet sizes
    sizes = [64, 200, 512, 1460, 9000]  # min, typical, medium, MSS, jumbo
    labels = ['Minimum', 'Market data', 'Medium', 'Standard MSS', 'Jumbo frame']
    iterations = 50_000

    print(f"  {'Packet Size':>15s} | {'Type':>15s} | {'Checksum Time':>15s} | "
          f"{'Per Second':>12s}")
    print(f"  {'-'*15} | {'-'*15} | {'-'*15} | {'-'*12}")

    for size, label in zip(sizes, labels):
        pkt = os.urandom(size)

        # Warm up
        for _ in range(1000):
            internet_checksum(pkt)

        start = time.perf_counter()
        for _ in range(iterations):
            internet_checksum(pkt)
        elapsed = time.perf_counter() - start

        per_pkt_ns = (elapsed / iterations) * 1_000_000_000
        per_second = iterations / elapsed

        print(f"  {size:>12d}  B | {label:>15s} | {per_pkt_ns:>11.0f}  ns | "
              f"{per_second:>10,.0f}/s")

    print()
    print("  Checksum offload saves this CPU time per packet.")
    print("  For 200B market data at ~1M packets/sec:")
    test_pkt = os.urandom(200)
    start = time.perf_counter()
    for _ in range(100_000):
        internet_checksum(test_pkt)
    elapsed = time.perf_counter() - start
    per_pkt_us = (elapsed / 100_000) * 1_000_000
    total_cpu_pct = (per_pkt_us * 1_000_000) / 1_000_000  # us per second
    print(f"    Per-packet cost: ~{per_pkt_us:.2f}us")
    print(f"    At 1M pkt/s: ~{total_cpu_pct:.0f}% of one CPU core")
    print()
    print("  HFT verdict: checksum offload has minimal latency impact")
    print("  (fixed per-packet cost) but saves measurable CPU. Most firms")
    print("  keep RX checksum offload ON, TX checksum is more debatable.")


# =============================================================================
# DEMO 5: HFT Offload Configuration Advisor
# =============================================================================

def demo_5_offload_advisor():
    """Build an offload configuration advisor for HFT systems.

    Analyzes a set of offload settings and recommends changes for
    latency-sensitive trading.
    """
    print("  HFT NIC Offload Configuration Advisor")
    print()

    # Simulate parsing ethtool output
    class OffloadConfig:
        def __init__(self, settings):
            self.settings = settings  # dict of feature -> (state, fixed)

        def analyze(self):
            """Analyze settings and return recommendations."""
            recommendations = []
            ok_settings = []

            for feature, (state, can_change) in sorted(self.settings.items()):
                info = self._classify(feature, state, can_change)
                if info['action'] == 'disable':
                    recommendations.append(info)
                elif info['action'] == 'ok':
                    ok_settings.append(info)
                else:
                    ok_settings.append(info)

            return recommendations, ok_settings

        def _classify(self, feature, state, can_change):
            """Classify an offload feature for HFT suitability."""
            # Define HFT impact of each feature
            hft_profiles = {
                'tcp-segmentation-offload': {
                    'wanted': 'off',
                    'severity': 'HIGH',
                    'reason': 'Variable NIC segmentation time adds latency jitter',
                    'impact_us': '0.5-2.0',
                },
                'generic-segmentation-offload': {
                    'wanted': 'off',
                    'severity': 'MEDIUM',
                    'reason': 'Deferred CPU segmentation still adds variable delay',
                    'impact_us': '0.2-1.0',
                },
                'generic-receive-offload': {
                    'wanted': 'off',
                    'severity': 'CRITICAL',
                    'reason': 'Packet coalescing adds 10-50us batching delay!',
                    'impact_us': '10-50',
                },
                'large-receive-offload': {
                    'wanted': 'off',
                    'severity': 'CRITICAL',
                    'reason': 'HW packet coalescing adds batching delay + breaks forwarding',
                    'impact_us': '10-50',
                },
                'tx-checksumming': {
                    'wanted': 'on',
                    'severity': 'LOW',
                    'reason': 'Fixed-time HW operation, minimal latency impact',
                    'impact_us': '<0.1',
                },
                'rx-checksumming': {
                    'wanted': 'on',
                    'severity': 'LOW',
                    'reason': 'Fixed-time HW operation, saves CPU cycles',
                    'impact_us': '<0.1',
                },
                'scatter-gather': {
                    'wanted': 'off',
                    'severity': 'MEDIUM',
                    'reason': 'Required by TSO -- disable to ensure TSO stays off',
                    'impact_us': '0.1-0.5',
                },
            }

            profile = hft_profiles.get(feature)
            if profile is None:
                return {
                    'feature': feature,
                    'state': state,
                    'action': 'ignore',
                    'severity': 'NONE',
                    'reason': 'Not latency-relevant',
                }

            if state == profile['wanted']:
                return {
                    'feature': feature,
                    'state': state,
                    'action': 'ok',
                    'severity': profile['severity'],
                    'reason': f'Correctly set to {state}',
                }
            else:
                return {
                    'feature': feature,
                    'state': state,
                    'action': 'disable' if profile['wanted'] == 'off' else 'enable',
                    'severity': profile['severity'],
                    'reason': profile['reason'],
                    'impact_us': profile['impact_us'],
                    'fix': f"ethtool -K eth0 {feature} {profile['wanted']}",
                }

    # Scenario 1: Default server configuration (bad for HFT)
    print("  === Scenario 1: Default Server Config (typical out-of-box) ===")
    default_config = OffloadConfig({
        'rx-checksumming':              ('on',  True),
        'tx-checksumming':              ('on',  True),
        'scatter-gather':               ('on',  True),
        'tcp-segmentation-offload':     ('on',  True),
        'generic-segmentation-offload': ('on',  True),
        'generic-receive-offload':      ('on',  True),
        'large-receive-offload':        ('off', True),
    })

    recs, oks = default_config.analyze()
    if recs:
        print(f"  PROBLEMS FOUND: {len(recs)}")
        for r in recs:
            severity_marker = {'CRITICAL': '!!!', 'HIGH': '!! ', 'MEDIUM': '!  '}
            marker = severity_marker.get(r['severity'], '   ')
            print(f"    {marker} [{r['severity']:>8s}] {r['feature']}: "
                  f"currently {r['state']}")
            print(f"         Reason: {r['reason']}")
            print(f"         Impact: {r.get('impact_us', '?')}us added latency")
            print(f"         Fix:    {r.get('fix', 'N/A')}")
    print()
    for o in oks:
        print(f"    OK  {o['feature']}: {o['state']} -- {o['reason']}")

    # Scenario 2: Well-tuned HFT config
    print()
    print("  === Scenario 2: Properly Tuned HFT Config ===")
    hft_config = OffloadConfig({
        'rx-checksumming':              ('on',  True),
        'tx-checksumming':              ('on',  True),
        'scatter-gather':               ('off', True),
        'tcp-segmentation-offload':     ('off', True),
        'generic-segmentation-offload': ('off', True),
        'generic-receive-offload':      ('off', True),
        'large-receive-offload':        ('off', True),
    })

    recs2, oks2 = hft_config.analyze()
    if not recs2:
        print("  ALL CLEAR -- no latency-harmful offloads detected")
    for o in oks2:
        print(f"    OK  {o['feature']}: {o['state']} -- {o['reason']}")

    print()
    print("  Key insight: default Linux NIC settings are optimized for")
    print("  throughput servers (web, database). HFT requires explicit")
    print("  tuning of every offload feature after every boot.")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Bonus 06: TCP Offloads (TSO/GRO/GSO)")
    print("  Why HFT Disables Them All")
    print("=" * 70)

    print("\n[Demo 1: NIC Offload Settings Check]")
    demo_1_check_offload_settings()

    print("\n[Demo 2: TSO Segmentation Simulation]")
    demo_2_tso_simulation()

    print("\n[Demo 3: GRO Coalescing Delay Simulation]")
    demo_3_gro_coalescing_delay()

    print("\n[Demo 4: Software Checksum Cost Measurement]")
    demo_4_checksum_cost()

    print("\n[Demo 5: HFT Offload Configuration Advisor]")
    demo_5_offload_advisor()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - NIC offloads optimize THROUGHPUT at the cost of LATENCY")
    print("  - GRO adds 10-50us of jitter from packet coalescing")
    print("  - TSO adds variable NIC processing time for segmentation")
    print("  - HFT disables TSO/GSO/GRO/LRO to get deterministic latency")
    print("  - Checksum offload is acceptable: fixed-time HW operation")
    print("  - Always verify settings with ethtool -k after boot")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs, "Segmentation Offloads" — how TSO/GSO/GRO/LRO,
#   GSO_PARTIAL and checksum offload work at the skb/gso_size level —
#   https://docs.kernel.org/networking/segmentation-offloads.html
# - Cloudflare, "The tale of a single register value" — GSO/GRO internals
#   traced through a real kernel crash: super-packets and gro_complete —
#   https://blog.cloudflare.com/the-tale-of-a-single-register-value/
# - netdev 1.2, "LCO, GSO_PARTIAL, TSO_MANGLEID" — encapsulation/tunnel
#   offloads and why doing less in hardware is faster —
#   https://netdevconf.info/1.2/papers/LCO-GSO-Partial-TSO-MangleID.pdf
# =============================================================================
