"""
===============================================================================
SUPPLEMENTARY 4 — VENDOR-SPECIFIC KERNEL BYPASS
             (OpenOnload, Solarflare/Xilinx, Exablaze, Mellanox VMA)
===============================================================================

Gap filled: Phase 9 Day 66 (DPDK covers generic bypass, but not vendor stacks)
Asked at: HRT, Jump Trading, Tower Research

The main curriculum covers DPDK and AF_XDP — the two generic kernel bypass
frameworks. But most HFT firms use VENDOR-SPECIFIC solutions that offer
tighter NIC integration and often lower latency. The rigtorp.se low-latency
guide (verified source) recommends: "kernel bypass technologies such as
DPDK, OpenOnload, Mellanox VMA or Exablaze."

=============================================================================
SECTION 1: THE KERNEL BYPASS LANDSCAPE
=============================================================================

    +------------------------------------------------------------------+
    |                    KERNEL BYPASS APPROACHES                      |
    +------------------------------------------------------------------+
    |                                                                  |
    |  Generic (any NIC)          Vendor-Specific (their NIC only)     |
    |  +------------------+      +---------------------------+        |
    |  | DPDK             |      | OpenOnload (AMD Xilinx)   |        |
    |  | - Poll-mode      |      | - Socket-compatible       |        |
    |  | - Raw packet API |      | - LD_PRELOAD, no code     |        |
    |  | - Max control    |      |   changes needed          |        |
    |  +------------------+      +---------------------------+        |
    |  | AF_XDP           |      | ef_vi (AMD Xilinx)        |        |
    |  | - XDP + userspace|      | - Raw Ethernet API        |        |
    |  | - eBPF filtering |      | - Maximum control         |        |
    |  +------------------+      +---------------------------+        |
    |                            | Mellanox VMA (NVIDIA)      |        |
    |                            | - Socket-compatible        |        |
    |                            | - LD_PRELOAD               |        |
    |                            +---------------------------+        |
    |                            | ExaSock (Cisco/Exablaze)   |        |
    |                            | - Socket-compatible        |        |
    |                            | - Sub-microsecond          |        |
    |                            +---------------------------+        |
    +------------------------------------------------------------------+

INTERVIEW: "Compare kernel bypass approaches. When would you choose
    DPDK over OpenOnload?"
    DPDK: Maximum control, any NIC vendor, but requires rewriting your
    application to use DPDK's raw packet API — no socket calls. Best
    for new applications designed from scratch for lowest latency.
    OpenOnload: Socket-compatible via LD_PRELOAD — your existing socket
    code runs with kernel bypass with ZERO changes. Best for accelerating
    existing applications. Trade-off: less control than DPDK, requires
    Solarflare/Xilinx NICs.

=============================================================================
SECTION 2: OPENONLOAD (AMD XILINX / SOLARFLARE)
=============================================================================

OpenOnload is the most widely used kernel bypass stack in HFT.

Architecture:
    +---------------------------------------------------+
    |  Application (unchanged socket code)              |
    |  socket(), bind(), sendto(), recvfrom()            |
    +---------------------------------------------------+
    |  LD_PRELOAD=libonload.so                          |
    |  Intercepts libc socket calls                     |
    |  +---------------------------------------------+  |
    |  | Onload stack (userspace TCP/UDP/IP)          |  |
    |  | - Full TCP state machine in userspace        |  |
    |  | - UDP multicast join/leave                   |  |
    |  | - Connection tracking, retransmission        |  |
    |  +---------------------------------------------+  |
    |  | ef_vi (raw Ethernet frame API)               |  |
    |  | - Direct NIC ring buffer access              |  |
    |  | - Zero-copy DMA to/from NIC                  |  |
    |  +---------------------------------------------+  |
    +---------------------------------------------------+
    |  Solarflare / Xilinx NIC (X2522, X3522)           |
    |  - Hardware timestamping (PTP)                    |
    |  - RSS / flow steering to specific queues         |
    |  - Cut-through forwarding                         |
    +---------------------------------------------------+

    Usage:
      # No code changes — just prepend LD_PRELOAD
      LD_PRELOAD=libonload.so ./my_trading_app

      # Or with tuning parameters
      EF_POLL_USEC=100000 \\
      EF_SPIN_USEC=100000 \\
      EF_INT_DRIVEN=0 \\
      onload ./my_trading_app

    Key environment variables:
      EF_POLL_USEC     — Spin-poll duration before blocking (microseconds)
      EF_SPIN_USEC     — Total spinning time
      EF_INT_DRIVEN    — 0 = polling mode (lowest latency), 1 = interrupt
      EF_UDP_RECV_SPIN — Spin on UDP recv (1 = enabled)
      EF_NOSIGNAL      — Skip signal checking in hot path

Two API levels:
    1. Onload (socket-compatible):
       - LD_PRELOAD intercepts socket(), connect(), send(), recv()
       - Application code unchanged
       - Latency: ~2-5 μs for UDP recv (vs ~10-20 μs kernel)

    2. ef_vi (raw Ethernet):
       - Direct access to NIC ring buffers
       - Application builds/parses raw Ethernet frames
       - Latency: ~0.7-1.5 μs for UDP recv
       - Maximum control, similar to DPDK but Xilinx-specific

INTERVIEW: "How does OpenOnload achieve kernel bypass without code changes?"
    It uses LD_PRELOAD to intercept libc socket calls before they reach
    the kernel. The intercepted calls are handled by a userspace TCP/IP
    stack that communicates directly with the NIC via ef_vi (mapped ring
    buffers). The kernel is never involved for data-path operations.
    Control-path operations (interface config, routing table) still go
    through the kernel.

=============================================================================
SECTION 3: SOLARFLARE / AMD XILINX NICS
=============================================================================

Solarflare (acquired by Xilinx, then AMD) NICs are the most common in HFT.

    Model       | Speed     | HW Timestamp | Notes
    ------------|-----------|--------------|----------------------------
    SFC9220     | 10/25 GbE | Yes (PTP)    | Widely deployed
    X2522       | 10/25 GbE | Yes (PTP)    | Current gen
    X3522       | 10/25 GbE | Yes (PTP)    | Latest, EF100 architecture
    Alveo X3    | 100 GbE   | Yes (PTP)    | FPGA-capable, SmartNIC

    Key NIC features for HFT:
    - Hardware PTP timestamping (nanosecond accuracy)
    - Onload-aware: ring buffers mapped directly to userspace
    - Hardware multicast filtering (up to 256 groups)
    - Precise TX scheduling (launch packets at exact time)
    - SR-IOV for virtualized environments
    - Cut-through mode for switch-like forwarding

=============================================================================
SECTION 4: EXABLAZE / CISCO
=============================================================================

Exablaze (acquired by Cisco) targets the absolute lowest latency.

    Products:
    +-----------------+--------------------------------------------------+
    | ExaNIC X10/X25  | SmartNIC with sub-microsecond kernel bypass      |
    | ExaNIC V5P      | FPGA-capable NIC for custom packet processing   |
    | ExaLINK Fusion  | Layer-1 switch with <100ns forwarding latency   |
    |                 | (compare: typical switch = 1-5 μs)              |
    +-----------------+--------------------------------------------------+

    ExaSock: Socket-compatible bypass (similar to OpenOnload)
      LD_PRELOAD=libexasock.so ./my_app

    exanic API: Raw packet API (similar to ef_vi)
      - Direct NIC memory-mapped access
      - Hardware timestamping
      - Precise TX scheduling

    ExaLINK Fusion unique feature:
      - Layer-1 switch: forwards bits without buffering
      - Latency: ~84 nanoseconds (not microseconds!)
      - Used between co-located servers and exchange cross-connects

=============================================================================
SECTION 5: MELLANOX / NVIDIA VMA & CONNECTX
=============================================================================

    Mellanox (now NVIDIA) ConnectX NICs with VMA (now called XLIO):

    VMA / XLIO:
      - Socket-compatible kernel bypass via LD_PRELOAD
      - Works with ConnectX-5, ConnectX-6, ConnectX-7 NICs
      - Also supports RDMA (ibverbs) for lowest latency

      LD_PRELOAD=libvma.so ./my_app

    ConnectX NICs:
    Model       | Speed       | RDMA  | Notes
    ------------|-------------|-------|----------------------------
    ConnectX-5  | 25/100 GbE  | Yes   | Widely deployed in HFT
    ConnectX-6  | 25/100 GbE  | Yes   | Lower latency
    ConnectX-7  | 100/400 GbE | Yes   | Latest gen

    RDMA advantage:
      - ConnectX supports both RoCE (RDMA over Ethernet) and InfiniBand
      - One-sided RDMA read/write: ~1-2 μs
      - Bypasses BOTH kernel AND remote CPU

=============================================================================
SECTION 6: COMPARISON TABLE
=============================================================================

    Feature         | DPDK      | OpenOnload | AF_XDP    | ExaSock   | VMA/XLIO
    ----------------|-----------|------------|-----------|-----------|----------
    Socket compat   | No        | Yes        | No        | Yes       | Yes
    Code changes    | Full      | None       | Full      | None      | None
    Deployment      | LD_PRELOAD| No         | LD_PRELOAD| LD_PRELOAD| LD_PRELOAD
    NIC vendor      | Any       | Xilinx     | Any       | Exablaze  | Mellanox
    UDP latency     | ~1-2 μs   | ~2-5 μs    | ~2-5 μs   | ~0.7-1 μs | ~2-4 μs
    TCP support     | Manual    | Full       | Manual    | Full      | Full
    RDMA            | No        | No         | No        | No        | Yes
    Multicast       | Manual    | Auto       | Manual    | Auto      | Auto
    CPU cost        | 100% core | Spinning   | Moderate  | Spinning  | Spinning
    Maturity        | Very high | Very high  | Growing   | High      | High

    Key insight: Socket-compatible solutions (OpenOnload, ExaSock, VMA)
    let you accelerate existing applications with ZERO code changes.
    DPDK and AF_XDP require rewriting but offer more control.

INTERVIEW: "Which kernel bypass technology would you choose for a market
    data feed handler?"
    For a new system built from scratch: DPDK — maximum control over
    packet processing, custom parsing, zero-copy to ring buffer.
    For accelerating an existing application: OpenOnload — LD_PRELOAD,
    no code changes, immediate latency improvement.
    For absolute lowest latency with hardware support: Exablaze ExaNIC
    with ef_vi-style raw API — sub-microsecond receive latency.
    For RDMA between co-located servers: Mellanox ConnectX with VMA.
"""

import time
import collections
import random

# =============================================================================
# Demo 1: Kernel vs Bypass Latency Distribution Simulation
# =============================================================================

def simulate_latency_distribution(name, base_us, jitter_us, spike_prob,
                                  spike_us, n=10000):
    """Simulate a latency distribution with occasional spikes.

    Args:
        name: Label for this distribution
        base_us: Base latency in microseconds
        jitter_us: Random jitter range (+/-)
        spike_prob: Probability of a latency spike (0-1)
        spike_us: Additional latency during a spike
        n: Number of samples
    Returns:
        dict with percentile statistics
    """
    random.seed(42)
    samples = []
    for _ in range(n):
        latency = base_us + random.uniform(-jitter_us, jitter_us)
        if random.random() < spike_prob:
            latency += random.uniform(0, spike_us)
        samples.append(max(0, latency))

    samples.sort()
    return {
        "name": name,
        "count": n,
        "min": samples[0],
        "p50": samples[n // 2],
        "p90": samples[int(n * 0.90)],
        "p99": samples[int(n * 0.99)],
        "p999": samples[int(n * 0.999)],
        "max": samples[-1],
        "mean": sum(samples) / n,
    }


def demo_latency_comparison():
    """Compare latency distributions: kernel vs various bypass approaches."""
    print("=" * 70)
    print("Demo 1: Latency Distribution — Kernel vs Bypass Approaches")
    print("=" * 70)

    scenarios = [
        # name, base_us, jitter_us, spike_prob, spike_us
        ("Kernel (standard)", 12.0, 3.0, 0.05, 50.0),
        ("Kernel (tuned)", 8.0, 2.0, 0.02, 30.0),
        ("OpenOnload (onload)", 3.0, 0.8, 0.005, 10.0),
        ("OpenOnload (ef_vi)", 1.2, 0.3, 0.002, 5.0),
        ("DPDK (poll-mode)", 1.5, 0.4, 0.001, 3.0),
        ("Exablaze (exanic)", 0.8, 0.2, 0.001, 2.0),
        ("VMA/XLIO (spin)", 3.5, 1.0, 0.005, 8.0),
    ]

    results = []
    for name, base, jitter, spike_p, spike_us in scenarios:
        results.append(simulate_latency_distribution(
            name, base, jitter, spike_p, spike_us))

    header = f"  {'Approach':<25} {'p50':>7} {'p90':>7} {'p99':>7} {'p99.9':>7} {'max':>7}"
    print(f"\n{header}")
    print(f"  {'-'*25} {'-'*7} {'-'*7} {'-'*7} {'-'*7} {'-'*7}")
    for r in results:
        print(f"  {r['name']:<25} {r['p50']:6.1f}μ {r['p90']:6.1f}μ "
              f"{r['p99']:6.1f}μ {r['p999']:6.1f}μ {r['max']:6.1f}μ")

    # Speedup
    kernel_p99 = results[0]["p99"]
    print(f"\n  Speedup vs kernel (p99):")
    for r in results[1:]:
        speedup = kernel_p99 / r["p99"] if r["p99"] > 0 else float("inf")
        print(f"    {r['name']:<25} {speedup:.1f}x faster")


# =============================================================================
# Demo 2: Deployment Decision Matrix
# =============================================================================

def demo_decision_matrix():
    """Help choose the right bypass technology for a given scenario."""
    print("\n" + "=" * 70)
    print("Demo 2: Kernel Bypass Decision Matrix")
    print("=" * 70)

    scenarios = [
        {
            "description": "New market data feed handler (greenfield)",
            "constraints": ["Maximum control over parsing",
                            "Custom zero-copy to ring buffer",
                            "Any NIC vendor acceptable"],
            "recommendation": "DPDK",
            "reason": "Greenfield code can use DPDK's raw API for maximum "
                      "control. No legacy socket code to preserve.",
        },
        {
            "description": "Accelerate existing trading app (legacy code)",
            "constraints": ["Cannot modify application source",
                            "Must keep socket API compatibility",
                            "Need quick deployment"],
            "recommendation": "OpenOnload (LD_PRELOAD)",
            "reason": "LD_PRELOAD intercepts socket calls with zero code "
                      "changes. Immediate 3-5x latency improvement.",
        },
        {
            "description": "Inter-server communication in co-lo",
            "constraints": ["Need lowest latency between machines",
                            "Strategy ↔ risk server communication",
                            "Both servers in same rack"],
            "recommendation": "Mellanox ConnectX + RDMA",
            "reason": "One-sided RDMA reads bypass both kernel AND remote "
                      "CPU. ~1μs latency vs ~10μs for TCP.",
        },
        {
            "description": "Absolute lowest NIC-to-app latency",
            "constraints": ["Sub-microsecond requirement",
                            "Willing to use vendor-specific API",
                            "Budget for premium hardware"],
            "recommendation": "Exablaze ExaNIC + exanic API",
            "reason": "ExaNIC achieves ~700ns wire-to-app. ExaLINK Fusion "
                      "switch adds only ~84ns hop-to-hop.",
        },
        {
            "description": "Multicast market data with many groups",
            "constraints": ["Joining 100+ multicast groups",
                            "Need automatic IGMP handling",
                            "Socket-compatible preferred"],
            "recommendation": "OpenOnload",
            "reason": "OpenOnload handles multicast join/leave transparently. "
                      "DPDK would require manual IGMP implementation.",
        },
    ]

    for i, s in enumerate(scenarios, 1):
        print(f"\n  Scenario {i}: {s['description']}")
        for c in s["constraints"]:
            print(f"    - {c}")
        print(f"  → Recommendation: {s['recommendation']}")
        print(f"    {s['reason']}")


# =============================================================================
# Demo 3: Onload Environment Variable Reference
# =============================================================================

def demo_onload_tuning():
    """Reference for common OpenOnload tuning parameters."""
    print("\n" + "=" * 70)
    print("Demo 3: OpenOnload Tuning Parameters")
    print("=" * 70)

    params = [
        ("EF_POLL_USEC", "100000",
         "Spin-poll duration (μs). Set high for lowest latency (burns CPU)."),
        ("EF_SPIN_USEC", "100000",
         "Total spinning time. Match to EF_POLL_USEC."),
        ("EF_INT_DRIVEN", "0",
         "0=polling (lowest latency), 1=interrupt-driven (saves CPU)."),
        ("EF_MULTICAST_LOOP_OFF", "1",
         "Disable multicast loopback. Always 1 for HFT."),
        ("EF_UDP_RECV_SPIN", "1",
         "Spin on UDP recvfrom. Essential for market data."),
        ("EF_TCP_NODELAY", "1",
         "Force TCP_NODELAY on all connections."),
        ("EF_NOSIGNAL", "1",
         "Skip signal check in hot path. Small but measurable speedup."),
        ("EF_RXQ_SIZE", "4096",
         "Receive queue ring buffer size. Larger = fewer drops."),
        ("EF_CLUSTER_SIZE", "1",
         "Number of stacks sharing the NIC. 1 = dedicated."),
    ]

    print(f"\n  {'Variable':<28} {'Value':<10} Description")
    print(f"  {'-'*28} {'-'*10} {'-'*45}")
    for name, val, desc in params:
        print(f"  {name:<28} {val:<10} {desc}")

    print(f"\n  Example launch command:")
    print(f"  EF_POLL_USEC=100000 EF_INT_DRIVEN=0 EF_UDP_RECV_SPIN=1 \\")
    print(f"    onload --profile=latency ./market_data_handler")


# =============================================================================
# Key Takeaways
# =============================================================================

KEY_TAKEAWAYS = """
KEY TAKEAWAYS
=============

1. DPDK = maximum control, any NIC, requires full rewrite.
   OpenOnload = socket-compatible, LD_PRELOAD, Xilinx NICs only.
   Both achieve kernel bypass; the tradeoff is control vs compatibility.

2. OpenOnload is the most common bypass stack in HFT because it
   accelerates existing socket code with zero changes.

3. ef_vi (Xilinx's raw API) is comparable to DPDK in control and
   latency, but requires Xilinx NICs.

4. Exablaze ExaNIC + ExaLINK Fusion achieve the absolute lowest
   latencies (~700ns NIC-to-app, ~84ns switch hop).

5. Mellanox/NVIDIA ConnectX + VMA/XLIO is the standard for RDMA-capable
   environments and inter-server communication.

6. All socket-compatible solutions use LD_PRELOAD — this is a common
   interview question: "How does OpenOnload work without code changes?"

7. The NIC choice often determines the bypass stack. Solarflare/Xilinx
   → OpenOnload/ef_vi. Mellanox → VMA/RDMA. Exablaze → ExaSock/exanic.

8. In interviews: know the tradeoffs, not just the names. "DPDK for
   greenfield, OpenOnload for legacy, RDMA for inter-server" is the
   framework.
"""


if __name__ == "__main__":
    demo_latency_comparison()
    demo_decision_matrix()
    demo_onload_tuning()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - AMD/Xilinx (Solarflare) OpenOnload — kernel-bypass stack —
#   https://github.com/Xilinx-CNS/onload
# - NVIDIA/Mellanox VMA (libvma) — kernel-bypass messaging accelerator —
#   https://github.com/Mellanox/libvma
# - rigtorp.se — Low Latency Tuning Guide (names DPDK, OpenOnload,
#   Mellanox VMA, Exablaze and how to tune the OS around them) —
#   https://rigtorp.se/low-latency-guide/
# =============================================================================
