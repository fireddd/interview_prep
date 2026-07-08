"""
================================================================================
DAY 72: NETWORK DEBUGGING FOR LOW-LATENCY SYSTEMS
================================================================================

SECTION 1: OVERVIEW
===================

Network debugging in HFT environments demands a systematic approach. Unlike
general-purpose systems where occasional packet loss or millisecond-level
jitter is tolerable, HFT systems require sub-microsecond precision and zero
packet loss. This module covers the essential tools and methodologies for
diagnosing network issues in latency-sensitive trading infrastructure.

Core tools covered:
  - tcpdump: packet capture and filtering
  - ss / netstat: socket statistics and buffer analysis
  - ethtool: NIC-level diagnostics, ring buffer tuning
  - /proc/net/*: kernel network counters and protocol statistics
  - Systematic latency diagnosis methodology


SECTION 2: PACKET FLOW -- WIRE TO APPLICATION (WHERE DROPS OCCUR)
=================================================================

Understanding where packets can be lost is critical. Every stage in the
path from wire to application is a potential drop point:

    +------------------------------------------------------------------+
    |                        PACKET FLOW PATH                          |
    |                                                                  |
    |  [Wire/Fiber]                                                    |
    |       |                                                          |
    |       v                                                          |
    |  +-----------+   Drop point 1: NIC hardware ring buffer full     |
    |  |    NIC    |   (rx_missed_errors, rx_fifo_errors in ethtool)   |
    |  |  Ring Buf |   Diagnosis: ethtool -S <dev> | grep -i drop     |
    |  +-----------+                                                   |
    |       |                                                          |
    |       v  DMA to kernel memory                                    |
    |  +-----------+   Drop point 2: Driver/softirq backlog full       |
    |  |  Driver / |   (netdev_budget exceeded, softirq too slow)      |
    |  |  softirq  |   Diagnosis: /proc/net/softnet_stat               |
    |  +-----------+                                                   |
    |       |                                                          |
    |       v                                                          |
    |  +-----------+   Drop point 3: Kernel netfilter / tc / qdisc     |
    |  |  Kernel   |   (iptables rules, traffic shaping drops)         |
    |  |  Network  |   Diagnosis: iptables -L -v -n, tc -s qdisc      |
    |  |  Stack    |                                                   |
    |  +-----------+                                                   |
    |       |                                                          |
    |       v                                                          |
    |  +-----------+   Drop point 4: Socket receive buffer full        |
    |  |  Socket   |   (sk_drops counter, Recv-Q in ss output)         |
    |  |  Buffer   |   Diagnosis: ss -s, ss -nmp, /proc/net/snmp      |
    |  +-----------+                                                   |
    |       |                                                          |
    |       v                                                          |
    |  +-----------+   Drop point 5: Application too slow to read      |
    |  |   User    |   (epoll not serviced in time, scheduling delay)  |
    |  |   App     |   Diagnosis: application-level timestamps,        |
    |  +-----------+   perf sched, cyclictest                          |
    +------------------------------------------------------------------+


SECTION 3: TCPDUMP FILTERS AND CAPTURE STRATEGIES
==================================================

tcpdump is the primary packet capture tool. In HFT, you often need very
specific filters to avoid capturing irrelevant traffic (which itself adds
latency and CPU overhead).

Key flags for HFT debugging:
  -i <iface>       Capture on specific interface (e.g., eth0, ens3f0)
  -nn              No DNS/port resolution (reduces overhead)
  -s <snaplen>     Capture only first N bytes (e.g., -s 128 for headers)
  -c <count>       Stop after N packets
  -w <file>        Write to pcap file for offline analysis
  -B <bufsize>     Set kernel capture buffer (KB), increase to avoid drops
  -j adapter_unsynced   Use hardware timestamps if available
  --time-stamp-precision=nano   Nanosecond timestamp precision
  -K              Do not verify checksums (saves CPU)

Common HFT-relevant tcpdump filters:

  # Multicast market data (typical feed on 224.x.x.x)
  tcpdump -i eth0 -nn dst net 224.0.0.0/4

  # Specific UDP multicast group and port
  tcpdump -i eth0 -nn dst 224.0.31.1 and udp port 14310

  # TCP connections to exchange gateway
  tcpdump -i eth0 -nn host 10.1.2.3 and tcp port 9000

  # TCP retransmissions (SYN without ACK after initial handshake)
  tcpdump -i eth0 -nn 'tcp[tcpflags] & (tcp-syn) != 0'

  # Capture only packet headers for high-throughput feeds
  tcpdump -i eth0 -nn -s 64 -w /tmp/capture.pcap

  # Timestamp analysis with nanosecond precision
  tcpdump -i eth0 -nn --time-stamp-precision=nano -c 1000


SECTION 4: SS (SOCKET STATISTICS) VS NETSTAT
=============================================

ss is the modern replacement for netstat. It reads directly from kernel
netlink sockets rather than parsing /proc, making it faster and more
detailed. In HFT, ss is essential for diagnosing socket buffer issues.

ss output field explanation:

    $ ss -nmpti

    State   Recv-Q   Send-Q   Local:Port   Peer:Port   Process
    ESTAB   0        36       10.0.1.5:9000 10.0.2.3:45122
            +--+     +--+
            |        |
            |        +--- Bytes queued in send buffer (not yet ACKed)
            |             High value = peer not consuming / network slow
            |
            +--- Bytes queued in recv buffer (not yet read by app)
                 High value = application too slow to read
                 CRITICAL in HFT: nonzero Recv-Q = processing delay

    Detailed TCP info (-i flag):
    +---------------------------------------------------------------+
    | Field             | Meaning                    | HFT Concern  |
    |-------------------+----------------------------+---------------|
    | rto:<ms>          | Retransmit timeout         | Should be low |
    | rtt:<avg>/<var>   | Round-trip time avg/var     | Key metric    |
    | cwnd:<segs>       | Congestion window           | Throughput    |
    | retrans:<n>/<n>   | Retransmit count cur/total  | Must be 0     |
    | rcv_space:<bytes> | Advertised recv window      | Buffer sizing |
    | send <bps>        | Estimated send bandwidth    | Capacity      |
    | delivery_rate <b> | Actual delivery rate        | True speed    |
    | sk_drops:<n>      | Socket-level drops          | CRITICAL      |
    +---------------------------------------------------------------+

Key ss commands for HFT:
  ss -s               Summary statistics (total sockets, drops)
  ss -nmpti            All TCP with memory/process/timer info
  ss -nmu              All UDP sockets with memory info
  ss -nmpti state established   Only established connections
  ss -nmpti dst 10.1.2.3        Filter by destination


SECTION 5: ETHTOOL -- NIC STATISTICS AND RING BUFFERS
=====================================================

ethtool provides direct access to NIC hardware counters. These are the
first place to look when diagnosing packet loss in HFT.

Key commands:
  ethtool <dev>              Link speed, duplex, driver
  ethtool -S <dev>           All NIC hardware counters
  ethtool -g <dev>           Ring buffer sizes (current / max)
  ethtool -G <dev> rx <n>    Set RX ring buffer size
  ethtool -i <dev>           Driver and firmware info
  ethtool -c <dev>           Coalesce settings (interrupt moderation)
  ethtool -C <dev> rx-usecs 0  Disable RX interrupt coalescing (low latency)
  ethtool -k <dev>           Offload features
  ethtool -l <dev>           Number of RX/TX queues

Relationship between ethtool stats and /proc/net/dev:

    +------------------------------------------------------------------+
    |  ethtool -S <dev>           |  /proc/net/dev                     |
    |-----------------------------+--------------------------------------|
    |  rx_packets                 |  Receive packets (col 2)            |
    |  tx_packets                 |  Transmit packets (col 10)          |
    |  rx_bytes                   |  Receive bytes (col 1)              |
    |  rx_missed_errors  -----+  |                                     |
    |  rx_fifo_errors    -----+---->  Drop counter (col 4)             |
    |  rx_no_buffer_count-+   |  |  (aggregated -- less granular)      |
    |                     |   |  |                                     |
    |  NIC-specific stats:|   |  |  /proc/net/dev does NOT break       |
    |  rx_queue_0_drops   |   |  |  down drops by cause. ethtool -S    |
    |  rx_queue_1_drops   |   |  |  gives per-queue, per-cause detail  |
    |  rx_pause_frames    |   |  |                                     |
    +------------------------------------------------------------------+

    Key insight: /proc/net/dev "drop" column is an aggregate.
    ethtool -S provides the breakdown by cause and by queue.

Critical ethtool counters for HFT:
  rx_missed_errors    - NIC could not DMA fast enough (ring full)
  rx_no_buffer_count  - No kernel buffer available
  rx_fifo_errors      - Hardware FIFO overflow
  rx_queue_N_drops    - Per-queue drops (identifies hot queues)
  rx_pause_frames     - Flow control activated (adds latency!)
  tx_timeout          - TX descriptor ring timeout


SECTION 6: /PROC/NET/* FILES
=============================

The /proc/net/ virtual filesystem exposes kernel network counters.

  /proc/net/dev      - Per-interface byte/packet/error/drop counters
  /proc/net/snmp     - Protocol-level statistics (IP, TCP, UDP, ICMP)
  /proc/net/tcp      - All TCP socket states (hex encoded)
  /proc/net/udp      - All UDP socket states
  /proc/net/softnet_stat - Per-CPU softirq processing stats

/proc/net/snmp -- TCP retransmission analysis:
  Tcp: ... RetransSegs ...
  The RetransSegs counter shows total TCP retransmissions since boot.
  In HFT: ANY retransmission on an order path is a critical event.

  Key fields:
    InSegs         - Total segments received
    OutSegs        - Total segments sent
    RetransSegs    - Total retransmitted segments
    InErrs         - Segments received with errors
    OutRsts        - RST segments sent

  Retransmission rate = RetransSegs / OutSegs
  HFT target: < 0.001% (effectively zero)

/proc/net/softnet_stat -- columns (hex, per-CPU):
  Column 1: total packets processed
  Column 2: packets dropped (softirq backlog full)  <-- CRITICAL
  Column 3: time_squeeze (softirq ran out of budget) <-- CRITICAL


SECTION 7: LATENCY DIAGNOSIS METHODOLOGY
=========================================

Systematic approach to diagnosing latency in HFT networks:

    +------------------------------------------------------------------+
    |              LATENCY DIAGNOSIS DECISION TREE                     |
    +------------------------------------------------------------------+
    |                                                                  |
    |  Symptom: elevated latency detected                              |
    |       |                                                          |
    |       v                                                          |
    |  [1] Check NIC level                                             |
    |       |-- ethtool -S <dev> | grep -i 'drop\|miss\|err\|fifo'    |
    |       |-- Any nonzero? --> NIC ring buffer issue                  |
    |       |       |-- ethtool -g <dev> (check ring sizes)            |
    |       |       |-- ethtool -G <dev> rx 4096 (increase)            |
    |       |       +-- Check rx_pause_frames (flow control latency)   |
    |       |                                                          |
    |       v                                                          |
    |  [2] Check kernel/softirq level                                  |
    |       |-- cat /proc/net/softnet_stat                             |
    |       |-- Column 2 nonzero? --> softirq backlog full             |
    |       |       |-- Increase net.core.netdev_budget                |
    |       |       +-- Check CPU affinity (softirq pinning)           |
    |       |-- Column 3 nonzero? --> time_squeeze                     |
    |       |       +-- softirq could not process all packets in time  |
    |       |                                                          |
    |       v                                                          |
    |  [3] Check socket level                                          |
    |       |-- ss -nmpti | look at Recv-Q, sk_drops, retrans          |
    |       |-- Recv-Q > 0? --> application not reading fast enough     |
    |       |-- sk_drops > 0? --> socket buffer overflow               |
    |       |       |-- Increase net.core.rmem_max / SO_RCVBUF         |
    |       |       +-- Check application polling frequency            |
    |       |                                                          |
    |       v                                                          |
    |  [4] Check protocol level                                        |
    |       |-- cat /proc/net/snmp | grep Tcp                          |
    |       |-- RetransSegs increasing? --> TCP retransmissions         |
    |       |       |-- Check for switch buffer overflow               |
    |       |       |-- Check for NIC TX ring pressure                 |
    |       |       +-- Consider kernel bypass (DPDK/ef_vi)            |
    |       |                                                          |
    |       v                                                          |
    |  [5] Check application level                                     |
    |       |-- Application timestamps (internal tick-to-trade)        |
    |       |-- perf sched latency (scheduling delays)                 |
    |       |-- Check for lock contention, GC pauses                   |
    |       +-- cyclictest for OS jitter baseline                      |
    |                                                                  |
    +------------------------------------------------------------------+


================================================================================
HFT INTERVIEW Q&A
================================================================================

Q1: How do you diagnose packet loss in an HFT system?

A1: Follow a bottom-up approach:
    1. NIC level: Run `ethtool -S <dev>` and check rx_missed_errors,
       rx_fifo_errors, and per-queue drop counters. These indicate the NIC
       ring buffer overflowed before the kernel could DMA packets out.
    2. Kernel level: Check /proc/net/softnet_stat for softirq drops
       (column 2) and time_squeeze (column 3). These indicate the CPU
       handling network interrupts could not keep up.
    3. Socket level: Use `ss -nmpti` and check Recv-Q (bytes waiting for
       the application) and sk_drops (socket buffer overflows).
    4. Application level: Check if the application is reading sockets fast
       enough. In HFT, busy-polling (SO_BUSY_POLL) or kernel bypass avoids
       most kernel-level drops.
    Each level requires different remediation: increasing ring buffers,
    tuning softirq budgets, increasing socket buffers, or optimizing
    application read loops.

Q2: What tcpdump filters are useful for debugging market data feeds?

A2: Market data typically arrives via UDP multicast:
    - `dst net 224.0.0.0/4` captures all multicast traffic
    - `dst 224.0.31.1 and udp port 14310` targets a specific feed
    - Use `-s 64` to capture only headers on high-throughput feeds
      (full capture at 10Gbps will drop packets in tcpdump itself)
    - Use `--time-stamp-precision=nano` for nanosecond timestamps
    - Use `-j adapter_unsynced` for hardware timestamps when available
    - For gap detection: capture to pcap and post-process with a script
      that checks sequence numbers in the application-layer protocol.
    Important: running tcpdump on a production HFT box adds latency.
    Use a mirror/tap port and capture on a separate machine.

Q3: How do you find NIC ring buffer overflows?

A3: Run `ethtool -S <dev>` and look for:
    - rx_missed_errors: packets the NIC saw but could not store
    - rx_no_buffer_count: no descriptor available in the ring
    - rx_fifo_errors: hardware FIFO overflow
    To fix: increase ring buffer with `ethtool -G <dev> rx 4096`,
    ensure interrupt coalescing is disabled (`ethtool -C <dev> rx-usecs 0`),
    and verify RSS is distributing across multiple queues/CPUs.
    Also check rx_pause_frames -- if flow control is active, the switch is
    telling the NIC to slow down, which adds latency spikes.

Q4: What does /proc/net/snmp tell you about TCP retransmissions?

A4: /proc/net/snmp contains protocol-wide counters. The Tcp line includes:
    - RetransSegs: total retransmitted segments since boot
    - OutSegs: total segments sent
    Retransmission rate = RetransSegs / OutSegs.
    In HFT, this should be effectively zero on order paths. Any
    retransmission adds at least one RTO (typically 200ms minimum by
    default, though tunable). Monitor this counter with periodic sampling:
    if delta(RetransSegs) > 0 in any interval, investigate immediately.
    Also check InErrs (received segments with checksum errors) which may
    indicate cable/optic issues.

Q5: How do you use ss to find socket buffer pressure?

A5: Run `ss -nmpti` and examine:
    - Recv-Q: bytes waiting to be read. In a well-tuned HFT system, this
      should be 0 or near-0. Persistent nonzero values mean the app cannot
      keep up with incoming data.
    - Send-Q: bytes not yet acknowledged. High values may indicate network
      congestion or a slow peer.
    - skmem: (r<rmem>,rb<rcvbuf>,...) shows actual memory usage vs limit.
      If r approaches rb, the socket buffer is nearly full.
    - sk_drops: packets dropped at the socket level due to buffer overflow.
    For UDP multicast feeds, also check `ss -nmu` -- UDP sockets have no
    flow control, so drops happen silently.

Q6: What is the systematic methodology for latency diagnosis?

A6: Use a bottom-up, layer-by-layer approach:
    1. Physical/NIC: ethtool -S for drops, link speed, FCS errors
    2. Kernel: /proc/net/softnet_stat for softirq pressure
    3. Socket: ss for buffer utilization, Recv-Q, sk_drops
    4. Protocol: /proc/net/snmp for retransmissions, errors
    5. Application: internal timestamps, perf sched, cyclictest
    At each layer, compare current values against a known-good baseline.
    In HFT, all drop/error counters should be zero. Any nonzero value
    triggers investigation. Keep a baseline snapshot taken during normal
    operation and diff against it during incidents.

Q7: How do you distinguish between NIC drops, kernel drops,
    and application drops?

A7: Each drop type appears in a different counter:
    - NIC drops: ethtool -S shows rx_missed_errors, rx_fifo_errors.
      These mean hardware could not keep up. Fix: larger ring buffers,
      RSS tuning, interrupt affinity.
    - Kernel drops: /proc/net/softnet_stat column 2 (backlog full).
      These mean softirq processing was too slow. Fix: increase
      net.core.netdev_budget, pin softirqs to dedicated CPUs, use NAPI
      busy polling.
    - Application drops: ss shows sk_drops > 0 or Recv-Q growing.
      These mean the application is not reading the socket fast enough.
      Fix: optimize read loop, use larger SO_RCVBUF, consider kernel
      bypass (DPDK, Solarflare ef_vi, Exablaze).
    The sum of all drop points should equal /proc/net/dev drop column,
    though timing differences may cause small discrepancies.

================================================================================
"""

import os
import re
import sys
import time
import random
import socket
import struct
import subprocess
from collections import OrderedDict


# =============================================================================
# DEMO 1: Parse /proc/net/dev Statistics
# =============================================================================

def demo_proc_net_dev():
    """
    Parse /proc/net/dev to extract per-interface network statistics.
    On non-Linux systems, simulates the data for demonstration.
    """
    print("=" * 70)
    print("DEMO 1: /proc/net/dev Statistics Parser")
    print("=" * 70)

    PROC_NET_DEV = "/proc/net/dev"

    # /proc/net/dev columns (after the interface name):
    # Receive:  bytes packets errs drop fifo frame compressed multicast
    # Transmit: bytes packets errs drop fifo colls carrier compressed

    RECV_FIELDS = [
        "rx_bytes", "rx_packets", "rx_errs", "rx_drop",
        "rx_fifo", "rx_frame", "rx_compressed", "rx_multicast",
    ]
    XMIT_FIELDS = [
        "tx_bytes", "tx_packets", "tx_errs", "tx_drop",
        "tx_fifo", "tx_colls", "tx_carrier", "tx_compressed",
    ]
    ALL_FIELDS = RECV_FIELDS + XMIT_FIELDS

    def parse_proc_net_dev(lines):
        """Parse /proc/net/dev content into a dict of interface stats."""
        result = {}
        for line in lines:
            line = line.strip()
            if ":" not in line or line.startswith("Inter") or line.startswith("face"):
                continue
            iface, data = line.split(":", 1)
            iface = iface.strip()
            values = list(map(int, data.split()))
            result[iface] = dict(zip(ALL_FIELDS, values))
        return result

    # Try reading real /proc/net/dev on Linux; simulate otherwise
    if os.path.exists(PROC_NET_DEV):
        print(f"  [LIVE] Reading {PROC_NET_DEV}")
        with open(PROC_NET_DEV, "r") as f:
            lines = f.readlines()
    else:
        print("  [SIMULATED] Not on Linux -- generating synthetic data")
        lines = [
            "Inter-|   Receive                                             |  Transmit\n",
            " face |bytes    packets errs drop fifo frame compressed multicast|"
            "bytes    packets errs drop fifo colls carrier compressed\n",
            "    lo: 1234567890  12345678    0    0    0     0          0         0 "
            "1234567890  12345678    0    0    0     0       0          0\n",
            "  eth0: 98765432100 87654321    3   12    2     0          0    543210 "
            "45678901234 34567890    0    0    0     0       0          0\n",
            " ens3f0: 5678901234  4567890    0    0    0     0          0   9876543 "
            "1234567890  1234567    0    0    0     0       0          0\n",
            " ens3f1: 2345678901  2345678    1    5    1     0          0   4567890 "
            "987654321   987654    0    0    0     0       0          0\n",
        ]

    stats = parse_proc_net_dev(lines)

    print("\n  Per-Interface Statistics:")
    print("  " + "-" * 66)
    print(f"  {'Interface':<10} {'RX Packets':>12} {'RX Drops':>10} "
          f"{'RX Errors':>10} {'TX Packets':>12} {'Drop Rate':>10}")
    print("  " + "-" * 66)

    for iface, s in sorted(stats.items()):
        rx_pkt = s["rx_packets"]
        rx_drop = s["rx_drop"]
        rx_err = s["rx_errs"]
        tx_pkt = s["tx_packets"]
        drop_rate = (rx_drop / rx_pkt * 100) if rx_pkt > 0 else 0.0
        flag = " <-- DROPS" if rx_drop > 0 else ""
        print(f"  {iface:<10} {rx_pkt:>12,} {rx_drop:>10,} "
              f"{rx_err:>10,} {tx_pkt:>12,} {drop_rate:>9.4f}%{flag}")

    print("  " + "-" * 66)

    # HFT analysis
    problem_ifaces = {k: v for k, v in stats.items()
                      if v["rx_drop"] > 0 or v["rx_errs"] > 0 or v["rx_fifo"] > 0}
    if problem_ifaces:
        print("\n  [WARNING] Interfaces with nonzero error/drop counters:")
        for iface, s in problem_ifaces.items():
            problems = []
            if s["rx_drop"] > 0:
                problems.append(f"rx_drop={s['rx_drop']}")
            if s["rx_errs"] > 0:
                problems.append(f"rx_errs={s['rx_errs']}")
            if s["rx_fifo"] > 0:
                problems.append(f"rx_fifo={s['rx_fifo']}")
            print(f"    {iface}: {', '.join(problems)}")
        print("    --> Run: ethtool -S <dev> for per-queue breakdown")
    else:
        print("\n  [OK] No drops or errors detected on any interface.")

    print()


# =============================================================================
# DEMO 2: tcpdump Command Builder
# =============================================================================

def demo_tcpdump_builder():
    """
    Generate appropriate tcpdump commands for common HFT debugging scenarios.
    Does not execute tcpdump -- builds the command strings for reference.
    """
    print("=" * 70)
    print("DEMO 2: tcpdump Command Builder for HFT Scenarios")
    print("=" * 70)

    class TcpdumpBuilder:
        """Builds tcpdump command strings for specific capture scenarios."""

        def __init__(self, interface="eth0"):
            self.interface = interface
            self.flags = ["-nn"]  # always disable name resolution
            self.filters = []
            self.output_file = None
            self.snap_len = None
            self.count = None
            self.buffer_size = None
            self.nano_timestamps = False
            self.hw_timestamps = False

        def set_interface(self, iface):
            self.interface = iface
            return self

        def set_output(self, path):
            self.output_file = path
            return self

        def set_snaplen(self, length):
            self.snap_len = length
            return self

        def set_count(self, count):
            self.count = count
            return self

        def set_buffer_kb(self, kb):
            self.buffer_size = kb
            return self

        def enable_nano(self):
            self.nano_timestamps = True
            return self

        def enable_hw_timestamps(self):
            self.hw_timestamps = True
            return self

        def add_filter(self, f):
            self.filters.append(f)
            return self

        def no_checksum_verify(self):
            self.flags.append("-K")
            return self

        def build(self):
            parts = ["tcpdump"]
            parts.append(f"-i {self.interface}")
            parts.extend(self.flags)
            if self.snap_len is not None:
                parts.append(f"-s {self.snap_len}")
            if self.count is not None:
                parts.append(f"-c {self.count}")
            if self.buffer_size is not None:
                parts.append(f"-B {self.buffer_size}")
            if self.output_file:
                parts.append(f"-w {self.output_file}")
            if self.nano_timestamps:
                parts.append("--time-stamp-precision=nano")
            if self.hw_timestamps:
                parts.append("-j adapter_unsynced")
            if self.filters:
                filter_str = " and ".join(self.filters)
                parts.append(f"'{filter_str}'")
            return " ".join(parts)

    scenarios = [
        {
            "name": "Capture all multicast market data",
            "desc": "Monitor all multicast traffic on the market data interface",
            "build": lambda: (TcpdumpBuilder("ens3f0")
                              .set_snaplen(128)
                              .set_output("/tmp/mcast_capture.pcap")
                              .set_buffer_kb(4096)
                              .enable_nano()
                              .no_checksum_verify()
                              .add_filter("dst net 224.0.0.0/4")
                              .build()),
        },
        {
            "name": "Debug specific multicast feed",
            "desc": "Capture packets for a single market data group/port",
            "build": lambda: (TcpdumpBuilder("ens3f0")
                              .set_snaplen(256)
                              .set_count(10000)
                              .enable_nano()
                              .add_filter("dst 224.0.31.1")
                              .add_filter("udp port 14310")
                              .build()),
        },
        {
            "name": "Monitor TCP order gateway",
            "desc": "Capture TCP traffic to/from exchange order entry",
            "build": lambda: (TcpdumpBuilder("eth0")
                              .set_output("/tmp/order_gw.pcap")
                              .enable_nano()
                              .enable_hw_timestamps()
                              .add_filter("host 10.1.2.3")
                              .add_filter("tcp port 9000")
                              .build()),
        },
        {
            "name": "Detect TCP retransmissions",
            "desc": "Find retransmitted segments on order path",
            "build": lambda: (TcpdumpBuilder("eth0")
                              .enable_nano()
                              .set_count(5000)
                              .add_filter("tcp[tcpflags] & (tcp-syn|tcp-fin) != 0")
                              .build()),
        },
        {
            "name": "Headers-only high-speed capture",
            "desc": "Minimal overhead capture for 10Gbps+ feeds",
            "build": lambda: (TcpdumpBuilder("ens3f0")
                              .set_snaplen(64)
                              .set_buffer_kb(8192)
                              .set_output("/tmp/headers.pcap")
                              .no_checksum_verify()
                              .add_filter("udp")
                              .build()),
        },
    ]

    for i, scenario in enumerate(scenarios, 1):
        print(f"\n  Scenario {i}: {scenario['name']}")
        print(f"  Purpose: {scenario['desc']}")
        cmd = scenario["build"]()
        print(f"  Command:\n    {cmd}")
    print()


# =============================================================================
# DEMO 3: Socket Statistics Analyzer
# =============================================================================

def demo_socket_stats_analyzer():
    """
    Analyze socket statistics in the style of ss output.
    Simulates ss -nmpti data and highlights HFT-relevant anomalies.
    """
    print("=" * 70)
    print("DEMO 3: Socket Statistics Analyzer (ss-style)")
    print("=" * 70)

    # Simulated socket entries (as if parsed from ss -nmpti output)
    sockets = [
        {
            "state": "ESTAB",
            "recv_q": 0,
            "send_q": 0,
            "local": "10.0.1.5:9000",
            "peer": "10.0.2.3:45122",
            "rtt_avg_us": 85.0,
            "rtt_var_us": 12.0,
            "retrans": 0,
            "total_retrans": 0,
            "cwnd": 10,
            "rcv_space": 65536,
            "sk_drops": 0,
            "skmem_r": 0,
            "skmem_rb": 212992,
            "description": "Order gateway (healthy)",
        },
        {
            "state": "ESTAB",
            "recv_q": 45320,
            "send_q": 0,
            "local": "10.0.1.5:12000",
            "peer": "10.0.3.1:50200",
            "rtt_avg_us": 125.0,
            "rtt_var_us": 45.0,
            "retrans": 0,
            "total_retrans": 3,
            "cwnd": 8,
            "rcv_space": 65536,
            "sk_drops": 12,
            "skmem_r": 45320,
            "skmem_rb": 65536,
            "description": "Market data TCP feed (PROBLEMS)",
        },
        {
            "state": "ESTAB",
            "recv_q": 0,
            "send_q": 87654,
            "local": "10.0.1.5:9000",
            "peer": "10.0.4.2:38900",
            "rtt_avg_us": 320.0,
            "rtt_var_us": 150.0,
            "retrans": 2,
            "total_retrans": 47,
            "cwnd": 3,
            "rcv_space": 65536,
            "sk_drops": 0,
            "skmem_r": 0,
            "skmem_rb": 212992,
            "description": "Drop copy to risk system (congested)",
        },
        {
            "state": "ESTAB",
            "recv_q": 0,
            "send_q": 0,
            "local": "10.0.1.5:9001",
            "peer": "10.0.2.3:45200",
            "rtt_avg_us": 42.0,
            "rtt_var_us": 5.0,
            "retrans": 0,
            "total_retrans": 0,
            "cwnd": 14,
            "rcv_space": 131072,
            "sk_drops": 0,
            "skmem_r": 0,
            "skmem_rb": 425984,
            "description": "Secondary order gateway (healthy)",
        },
    ]

    print("\n  Simulated ss -nmpti output analysis:\n")
    print(f"  {'State':<8} {'Recv-Q':>8} {'Send-Q':>8} {'Local':<20} "
          f"{'Peer':<20} {'RTT(us)':>8}")
    print("  " + "-" * 78)

    for s in sockets:
        print(f"  {s['state']:<8} {s['recv_q']:>8} {s['send_q']:>8} "
              f"{s['local']:<20} {s['peer']:<20} {s['rtt_avg_us']:>7.1f}")

    print("\n  Detailed Analysis:")
    print("  " + "-" * 78)

    for s in sockets:
        issues = []

        # Check Recv-Q (application not reading fast enough)
        if s["recv_q"] > 0:
            issues.append(
                f"Recv-Q={s['recv_q']:,} bytes -- application is behind on reads"
            )

        # Check Send-Q (peer not consuming / congestion)
        if s["send_q"] > 1000:
            issues.append(
                f"Send-Q={s['send_q']:,} bytes -- peer backpressure or congestion"
            )

        # Check retransmissions
        if s["total_retrans"] > 0:
            issues.append(
                f"Retransmissions: {s['total_retrans']} total "
                f"({s['retrans']} in-flight) -- packet loss on path"
            )

        # Check socket drops
        if s["sk_drops"] > 0:
            issues.append(
                f"sk_drops={s['sk_drops']} -- socket buffer overflow!"
            )

        # Check socket memory pressure
        buf_usage = (s["skmem_r"] / s["skmem_rb"] * 100) if s["skmem_rb"] > 0 else 0
        if buf_usage > 50:
            issues.append(
                f"Socket buffer {buf_usage:.0f}% full "
                f"(r={s['skmem_r']:,} / rb={s['skmem_rb']:,})"
            )

        # Check RTT variance
        if s["rtt_var_us"] > 50:
            issues.append(
                f"High RTT variance: {s['rtt_var_us']:.0f}us "
                f"(avg={s['rtt_avg_us']:.0f}us) -- jitter concern"
            )

        # Check congestion window
        if s["cwnd"] < 5:
            issues.append(
                f"Low cwnd={s['cwnd']} -- possible congestion or loss recovery"
            )

        # Print findings
        label = s["description"]
        status = "PROBLEM" if issues else "OK"
        print(f"\n  [{status}] {s['local']} <-> {s['peer']} ({label})")
        if issues:
            for issue in issues:
                print(f"    --> {issue}")
        else:
            print(f"    RTT={s['rtt_avg_us']:.0f}us +/- {s['rtt_var_us']:.0f}us, "
                  f"cwnd={s['cwnd']}, no drops")

    print()


# =============================================================================
# DEMO 4: Packet Loss Diagnosis Workflow Simulator
# =============================================================================

def demo_packet_loss_diagnosis():
    """
    Simulate the complete packet loss diagnosis workflow across all layers:
    NIC -> kernel -> socket -> application.
    Uses synthetic data to demonstrate the diagnostic process.
    """
    print("=" * 70)
    print("DEMO 4: Packet Loss Diagnosis Workflow Simulator")
    print("=" * 70)

    # Simulated system state
    system_state = {
        "ethtool": {
            "ens3f0": {
                "rx_packets": 987654321,
                "tx_packets": 123456789,
                "rx_bytes": 1234567890123,
                "rx_missed_errors": 42,
                "rx_fifo_errors": 0,
                "rx_no_buffer_count": 18,
                "rx_queue_0_drops": 30,
                "rx_queue_1_drops": 12,
                "rx_queue_2_drops": 0,
                "rx_queue_3_drops": 0,
                "rx_pause_frames": 156,
                "rx_crc_errors": 0,
                "ring_buffer_current": 512,
                "ring_buffer_max": 4096,
            },
        },
        "softnet_stat": [
            # [processed, dropped, time_squeeze] per CPU
            {"cpu": 0, "processed": 45678901, "dropped": 0, "time_squeeze": 3},
            {"cpu": 1, "processed": 43210987, "dropped": 0, "time_squeeze": 0},
            {"cpu": 2, "processed": 12345678, "dropped": 5, "time_squeeze": 12},
            {"cpu": 3, "processed": 11234567, "dropped": 0, "time_squeeze": 0},
        ],
        "proc_net_snmp_tcp": {
            "InSegs": 567890123,
            "OutSegs": 345678901,
            "RetransSegs": 234,
            "InErrs": 0,
            "OutRsts": 12,
        },
        "proc_net_dev": {
            "ens3f0": {"rx_drop": 60, "rx_errs": 0},
        },
        "ss_sockets": {
            "order_gw": {"recv_q": 0, "sk_drops": 0},
            "mdata_feed": {"recv_q": 32768, "sk_drops": 7},
        },
    }

    print("\n  Running layered packet loss diagnosis...\n")

    # Layer 1: NIC
    print("  [LAYER 1] NIC Hardware (ethtool -S)")
    print("  " + "-" * 58)
    nic = system_state["ethtool"]["ens3f0"]
    nic_issues = []

    if nic["rx_missed_errors"] > 0:
        nic_issues.append(
            f"rx_missed_errors = {nic['rx_missed_errors']} "
            f"(NIC ring buffer overflow)"
        )
    if nic["rx_fifo_errors"] > 0:
        nic_issues.append(
            f"rx_fifo_errors = {nic['rx_fifo_errors']} "
            f"(hardware FIFO overflow)"
        )
    if nic["rx_no_buffer_count"] > 0:
        nic_issues.append(
            f"rx_no_buffer_count = {nic['rx_no_buffer_count']} "
            f"(no kernel buffer for DMA)"
        )
    if nic["rx_pause_frames"] > 0:
        nic_issues.append(
            f"rx_pause_frames = {nic['rx_pause_frames']} "
            f"(flow control active -- adds latency!)"
        )

    ring_usage = nic["ring_buffer_current"] / nic["ring_buffer_max"] * 100
    if ring_usage < 50:
        nic_issues.append(
            f"Ring buffer only {ring_usage:.0f}% of max "
            f"({nic['ring_buffer_current']}/{nic['ring_buffer_max']}) "
            f"-- INCREASE IT"
        )

    per_queue = {k: v for k, v in nic.items()
                 if k.startswith("rx_queue_") and v > 0}
    if per_queue:
        nic_issues.append(
            f"Per-queue drops: {per_queue} -- check RSS/IRQ affinity"
        )

    for issue in nic_issues:
        print(f"    [!] {issue}")
    if not nic_issues:
        print("    [OK] No NIC-level drops detected.")

    remediation_nic = []
    if nic["ring_buffer_current"] < nic["ring_buffer_max"]:
        remediation_nic.append(
            f"ethtool -G ens3f0 rx {nic['ring_buffer_max']}"
        )
    if nic["rx_pause_frames"] > 0:
        remediation_nic.append("ethtool -A ens3f0 rx off tx off  (disable flow control)")
    if remediation_nic:
        print("    Remediation:")
        for cmd in remediation_nic:
            print(f"      $ {cmd}")

    # Layer 2: Kernel softirq
    print(f"\n  [LAYER 2] Kernel softirq (/proc/net/softnet_stat)")
    print("  " + "-" * 58)
    kernel_issues = []

    for entry in system_state["softnet_stat"]:
        cpu = entry["cpu"]
        if entry["dropped"] > 0:
            kernel_issues.append(
                f"CPU {cpu}: {entry['dropped']} packets dropped "
                f"(softirq backlog full)"
            )
        if entry["time_squeeze"] > 0:
            kernel_issues.append(
                f"CPU {cpu}: {entry['time_squeeze']} time_squeeze events "
                f"(ran out of processing budget)"
            )

    for issue in kernel_issues:
        print(f"    [!] {issue}")
    if not kernel_issues:
        print("    [OK] No kernel-level drops or time squeezes.")
    else:
        print("    Remediation:")
        print("      $ sysctl -w net.core.netdev_budget=600")
        print("      $ sysctl -w net.core.netdev_budget_usecs=4000")

    # Layer 3: Protocol (TCP)
    print(f"\n  [LAYER 3] Protocol (/proc/net/snmp)")
    print("  " + "-" * 58)
    tcp = system_state["proc_net_snmp_tcp"]
    retrans_rate = tcp["RetransSegs"] / tcp["OutSegs"] * 100 if tcp["OutSegs"] > 0 else 0

    print(f"    OutSegs      = {tcp['OutSegs']:>12,}")
    print(f"    RetransSegs  = {tcp['RetransSegs']:>12,}")
    print(f"    Retrans rate = {retrans_rate:.6f}%")
    print(f"    InErrs       = {tcp['InErrs']:>12,}")

    if retrans_rate > 0.001:
        print(f"    [!] Retransmission rate {retrans_rate:.4f}% exceeds "
              f"HFT threshold (0.001%)")
    else:
        print(f"    [OK] Retransmission rate within acceptable range.")

    # Layer 4: Socket
    print(f"\n  [LAYER 4] Socket (ss -nmpti)")
    print("  " + "-" * 58)
    for name, sock in system_state["ss_sockets"].items():
        issues = []
        if sock["recv_q"] > 0:
            issues.append(f"Recv-Q={sock['recv_q']:,}")
        if sock["sk_drops"] > 0:
            issues.append(f"sk_drops={sock['sk_drops']}")
        if issues:
            print(f"    [!] {name}: {', '.join(issues)}")
        else:
            print(f"    [OK] {name}: clean")

    # Summary
    print(f"\n  {'='*58}")
    print("  DIAGNOSIS SUMMARY")
    print(f"  {'='*58}")

    total_nic_drops = nic["rx_missed_errors"] + nic["rx_no_buffer_count"]
    total_kernel_drops = sum(e["dropped"] for e in system_state["softnet_stat"])
    total_socket_drops = sum(s["sk_drops"] for s in system_state["ss_sockets"].values())
    proc_dev_drops = system_state["proc_net_dev"]["ens3f0"]["rx_drop"]

    print(f"    NIC drops:      {total_nic_drops:>6}")
    print(f"    Kernel drops:   {total_kernel_drops:>6}")
    print(f"    Socket drops:   {total_socket_drops:>6}")
    print(f"    /proc/net/dev:  {proc_dev_drops:>6}  (aggregate counter)")
    print(f"    TCP retrans:    {tcp['RetransSegs']:>6}")
    print(f"\n    Primary issue: NIC ring buffer undersized "
          f"({nic['ring_buffer_current']}/{nic['ring_buffer_max']})")
    print(f"    Secondary: CPU 2 experiencing softirq pressure")
    print(f"    Tertiary: Market data socket buffer overflow")
    print()


# =============================================================================
# DEMO 5: Network Latency Diagnosis Methodology Tool
# =============================================================================

def demo_latency_diagnosis():
    """
    Interactive latency diagnosis methodology tool.
    Walks through the systematic checklist and scores each layer.
    """
    print("=" * 70)
    print("DEMO 5: Network Latency Diagnosis Methodology Tool")
    print("=" * 70)

    class LatencyDiagnostics:
        """Systematic latency diagnosis engine."""

        def __init__(self):
            self.checks = OrderedDict()
            self.findings = []

        def add_check(self, layer, name, value, threshold, unit="",
                      remediation=""):
            """Register a diagnostic check."""
            passed = value <= threshold
            self.checks[(layer, name)] = {
                "value": value,
                "threshold": threshold,
                "unit": unit,
                "passed": passed,
                "remediation": remediation,
            }
            if not passed:
                self.findings.append({
                    "layer": layer,
                    "name": name,
                    "value": value,
                    "threshold": threshold,
                    "unit": unit,
                    "remediation": remediation,
                })

        def report(self):
            """Generate the diagnosis report."""
            # Group by layer
            layers = OrderedDict()
            for (layer, name), check in self.checks.items():
                if layer not in layers:
                    layers[layer] = []
                layers[layer].append((name, check))

            for layer, checks in layers.items():
                passed_all = all(c[1]["passed"] for c in checks)
                status = "PASS" if passed_all else "FAIL"
                print(f"\n  [{status}] {layer}")
                print("  " + "-" * 60)
                for name, c in checks:
                    mark = "OK" if c["passed"] else "!!"
                    val_str = f"{c['value']:,}" if isinstance(c['value'], int) else f"{c['value']}"
                    thr_str = f"{c['threshold']:,}" if isinstance(c['threshold'], int) else f"{c['threshold']}"
                    print(f"    [{mark}] {name}: {val_str}{c['unit']} "
                          f"(threshold: {thr_str}{c['unit']})")
                    if not c["passed"] and c["remediation"]:
                        print(f"         Fix: {c['remediation']}")

            # Overall assessment
            print(f"\n  {'='*60}")
            if self.findings:
                print(f"  RESULT: {len(self.findings)} issue(s) found\n")
                print("  Priority-ordered remediation plan:")
                # Sort: NIC first, then kernel, then socket, then app
                layer_priority = {
                    "L1-NIC": 0, "L2-Kernel": 1,
                    "L3-Socket": 2, "L4-Protocol": 3, "L5-Application": 4,
                }
                sorted_findings = sorted(
                    self.findings,
                    key=lambda f: layer_priority.get(f["layer"], 99)
                )
                for i, f in enumerate(sorted_findings, 1):
                    print(f"    {i}. [{f['layer']}] {f['name']}: "
                          f"{f['remediation']}")
            else:
                print("  RESULT: All checks passed -- system looks healthy.")

    print("\n  Running systematic latency diagnosis against simulated system...\n")

    diag = LatencyDiagnostics()

    # L1: NIC checks
    diag.add_check("L1-NIC", "rx_missed_errors", 42, 0,
                   remediation="ethtool -G ens3f0 rx 4096")
    diag.add_check("L1-NIC", "rx_fifo_errors", 0, 0)
    diag.add_check("L1-NIC", "rx_pause_frames", 156, 0,
                   remediation="ethtool -A ens3f0 rx off tx off")
    diag.add_check("L1-NIC", "rx_crc_errors", 0, 0)
    diag.add_check("L1-NIC", "ring_buffer_utilization_pct", 12, 75, unit="%",
                   remediation="Ring buffer at 12% of max -- increase to max")
    diag.add_check("L1-NIC", "interrupt_coalesce_rx_usecs", 50, 0, unit="us",
                   remediation="ethtool -C ens3f0 rx-usecs 0 (disable coalescing)")

    # L2: Kernel checks
    diag.add_check("L2-Kernel", "softirq_drops", 5, 0,
                   remediation="sysctl -w net.core.netdev_budget=600")
    diag.add_check("L2-Kernel", "time_squeeze", 15, 0,
                   remediation="sysctl -w net.core.netdev_budget_usecs=4000")
    diag.add_check("L2-Kernel", "context_switches_per_sec", 12000, 50000)

    # L3: Socket checks
    diag.add_check("L3-Socket", "max_recv_q_bytes", 32768, 0,
                   remediation="Application not draining socket; "
                               "check busy-poll or increase read frequency")
    diag.add_check("L3-Socket", "sk_drops_total", 7, 0,
                   remediation="sysctl -w net.core.rmem_max=16777216; "
                               "set SO_RCVBUF in application")

    # L4: Protocol checks
    diag.add_check("L4-Protocol", "tcp_retrans_rate_pct", 0.0001, 0.001, unit="%")
    diag.add_check("L4-Protocol", "tcp_in_errs", 0, 0)

    # L5: Application checks
    diag.add_check("L5-Application", "max_processing_latency_us", 15, 10, unit="us",
                   remediation="Profile hot path; check for lock contention "
                               "or unnecessary allocations")
    diag.add_check("L5-Application", "scheduling_latency_p99_us", 8, 5, unit="us",
                   remediation="Pin threads to isolated cores; "
                               "use SCHED_FIFO with chrt")

    diag.report()

    # Print the diagnostic commands reference
    print(f"\n  {'='*60}")
    print("  DIAGNOSTIC COMMANDS QUICK REFERENCE")
    print(f"  {'='*60}")
    commands = [
        ("NIC drops",
         "ethtool -S <dev> | grep -iE 'drop|miss|err|fifo'"),
        ("Ring buffer sizes",
         "ethtool -g <dev>"),
        ("Interrupt coalescing",
         "ethtool -c <dev>"),
        ("Softirq stats",
         "cat /proc/net/softnet_stat"),
        ("Socket stats",
         "ss -nmpti"),
        ("TCP retransmissions",
         "cat /proc/net/snmp | grep Tcp"),
        ("Interface drops",
         "cat /proc/net/dev"),
        ("CPU scheduling",
         "perf sched latency"),
        ("OS jitter baseline",
         "cyclictest -m -p 90 -h 100 -D 60"),
        ("Per-queue NIC stats",
         "ethtool -S <dev> | grep queue"),
    ]
    for desc, cmd in commands:
        print(f"    {desc + ':':<25} {cmd}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  DAY 72: NETWORK DEBUGGING FOR LOW-LATENCY SYSTEMS               *")
    print("*  Phase 9: Low-Latency Networking                                  *")
    print("*" * 70)
    print()

    demo_proc_net_dev()
    demo_tcpdump_builder()
    demo_socket_stats_analyzer()
    demo_packet_loss_diagnosis()
    demo_latency_diagnosis()

    # Key Takeaways
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. LAYERED DIAGNOSIS: Always diagnose bottom-up -- NIC, kernel,
       socket, protocol, application. Each layer has distinct counters
       and distinct remediations. Do not jump to application-level
       fixes before ruling out infrastructure issues.

    2. ETHTOOL IS YOUR FIRST STOP: ethtool -S gives per-queue,
       per-cause drop breakdowns that /proc/net/dev aggregates away.
       In HFT, rx_missed_errors and rx_pause_frames are the most
       common culprits for unexplained latency spikes.

    3. RING BUFFER SIZING: Default NIC ring buffers (256-512) are far
       too small for HFT workloads. Always increase to maximum with
       ethtool -G <dev> rx <max>. The tradeoff is slightly more memory
       and slightly higher baseline latency, but far fewer drops.

    4. SOFTIRQ BUDGET: /proc/net/softnet_stat time_squeeze events mean
       the kernel ran out of budget processing packets. Increase
       net.core.netdev_budget and pin softirq processing to dedicated
       CPUs with IRQ affinity.

    5. SOCKET BUFFER OVERFLOW IS SILENT FOR UDP: Unlike TCP, UDP drops
       at the socket buffer are silent -- no retransmission, no error
       to the sender. The only indicators are sk_drops in ss output
       and application-level sequence gap detection.

    6. TCPDUMP ADDS LATENCY: Never run tcpdump on a production trading
       NIC without understanding the overhead. Use a mirror port or
       network tap and capture on a dedicated analysis machine. If you
       must capture on the trading host, use -s (snaplen) to minimize
       copies and -B to increase the kernel buffer.

    7. ZERO IS THE ONLY ACCEPTABLE DROP COUNT: In HFT, all error and
       drop counters should be zero. Any nonzero value warrants
       investigation. Maintain baselines and alert on deltas.

    8. RTT VARIANCE MATTERS MORE THAN RTT AVERAGE: A consistent 50us
       RTT is better than an average of 30us with spikes to 200us.
       Use ss -ti to monitor rtt variance and investigate jitter
       sources when variance exceeds a few microseconds.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - tcpdump(1) — capture filters, snaplen (-s), and nanosecond/hardware
#   timestamps for feed debugging —
#   https://www.tcpdump.org/manpages/tcpdump.1.html
# - ss(8) — socket statistics: Recv-Q/Send-Q, sk_drops, per-socket TCP
#   info (rtt, retrans) — https://man7.org/linux/man-pages/man8/ss.8.html
# - ethtool(8) — NIC counters (rx_missed/fifo_errors), ring buffers,
#   coalescing — https://man7.org/linux/man-pages/man8/ethtool.8.html
# - Linux kernel statistics doc — where /proc/net counters (snmp,
#   softnet_stat, dev) originate —
#   https://docs.kernel.org/networking/statistics.html
# =============================================================================
