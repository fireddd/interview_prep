#!/usr/bin/env python3
"""
===============================================================================
 DAY 65 : KERNEL BYPASS IN PRACTICE -- DPDK, AF_XDP, AND OPENONLOAD
===============================================================================

THEORY
------
In latency-sensitive systems -- especially high-frequency trading -- the kernel
network stack is the single largest source of avoidable latency.  A packet
arriving at the NIC must traverse dozens of layers before the application sees
it.  Kernel bypass eliminates this entire path by mapping NIC hardware directly
into userspace, letting the application poll packets from the wire with no
syscalls, no context switches, and no copies.

Every competitive HFT firm (HRT, Jane Street, Jump Trading, Citadel Securities,
Tower Research) uses kernel bypass networking.  The kernel stack adds 5-15 us
of overhead that bypass eliminates, and in a race measured in nanoseconds, this
is the difference between capturing and missing a trading opportunity.


SECTION 1: THE KERNEL NETWORK STACK OVERHEAD
=============================================

When a packet arrives at a NIC on a standard Linux system, it must pass through
every layer below before the application can read it.  Each layer adds latency.

                          TRADITIONAL KERNEL PATH
    ===================================================================

     NIC (wire)
       |
       v
    +------------------+
    | NIC DMA to       |  Ring buffer in kernel memory (sk_buff)
    | kernel memory    |  Cost: ~0.5 us (DMA transfer + allocation)
    +--------+---------+
             |
             v
    +------------------+
    | Hardware IRQ      |  CPU interrupted, context saved
    | handler           |  Cost: ~0.5-1 us (interrupt overhead)
    +--------+---------+
             |
             v
    +------------------+
    | SoftIRQ / NAPI   |  Bottom-half processing, packet coalescing
    | processing       |  Cost: ~1-2 us (scheduling + batching)
    +--------+---------+
             |
             v
    +------------------+
    | Protocol stack    |  IP header validation, checksum, routing
    | (L3 - IP)        |  Cost: ~0.5-1 us
    +--------+---------+
             |
             v
    +------------------+
    | Protocol stack    |  TCP/UDP demux, sequence numbers, flow control
    | (L4 - TCP/UDP)   |  Cost: ~0.5-2 us
    +--------+---------+
             |
             v
    +------------------+
    | Socket buffer     |  sk_buff queued on socket receive queue
    | queuing           |  Cost: ~0.3 us (locking + enqueue)
    +--------+---------+
             |
             v
    +------------------+
    | recv() syscall    |  User calls recv()/recvmsg()
    | + copy_to_user    |  Cost: ~1-3 us (syscall + context switch + memcpy)
    +--------+---------+
             |
             v
      APPLICATION

    Total: ~5-15 us per packet  (varies with packet size, CPU, config)

    Breakdown of overhead sources:
      - Syscalls:          ~1 us each (user/kernel transition, KPTI overhead)
      - Context switches:  ~1-3 us (save/restore registers, TLB flush)
      - Memory copies:     ~0.5-2 us (NIC->kernel, kernel->user, per packet)
      - Interrupt handling: ~1-2 us (hardware IRQ + softIRQ scheduling)
      - Protocol processing: ~1-3 us (checksums, lookups, state machines)
      - Lock contention:   ~0.3-1 us (socket lock, netfilter, conntrack)


SECTION 2: THE BYPASS ARCHITECTURE
====================================

Kernel bypass removes the ENTIRE kernel path.  The NIC is mapped directly into
the application's address space.  The application polls the NIC descriptor ring
using a userspace driver -- no interrupts, no syscalls, no copies.

                         KERNEL BYPASS PATH
    ===================================================================

     NIC (wire)
       |
       v
    +------------------+
    | NIC DMA directly  |  Packets land in userspace-visible memory
    | to UMEM / hugepage|  (hugepage-backed, IOMMU-mapped)
    +--------+---------+
             |
             v
    +------------------+
    | Userspace poll-   |  Application continuously polls descriptor ring
    | mode driver (PMD) |  No interrupt, no syscall, no context switch
    +--------+---------+
             |
             v
      APPLICATION          Total: ~0.5-2 us per packet

    Latency comparison:
      Kernel path:   5-15 us    (best case, no load)
      Kernel bypass:  0.5-2 us  (deterministic, load-independent)
      Improvement:    5-30x lower latency
                      Near-zero jitter (no interrupt coalescing variance)


SECTION 3: DPDK (DATA PLANE DEVELOPMENT KIT)
=============================================

DPDK is the industry-standard kernel bypass framework.  Originally developed by
Intel, now maintained by the Linux Foundation.

Architecture:

    +-----------------------------------------------------------+
    |                     APPLICATION                           |
    |   (trading engine, market data handler, order gateway)    |
    +---+------------------+------------------+-----------------+
        |                  |                  |
        v                  v                  v
    +--------+      +-------------+    +-----------+
    | rte_   |      | rte_mbuf    |    | rte_ring  |
    | ethdev |      | (pkt buffer)|    | (lockfree |
    | API    |      | on hugepage |    |  queue)   |
    +---+----+      +------+------+    +-----+-----+
        |                  |                 |
        v                  v                 v
    +---------------------------------------------------+
    |          Poll-Mode Driver (PMD)                    |
    |   - No interrupts, tight spin-loop on RX ring     |
    |   - Burst-oriented: rx_burst() / tx_burst()       |
    |   - Zero-copy: mbufs point to DMA-mapped memory   |
    +---+-----------------------------------------------+
        |
        v
    +----------+
    |   NIC    |    (Intel X710, Mellanox ConnectX, Solarflare X2522)
    +----------+

    Key DPDK concepts:
      - EAL (Environment Abstraction Layer): init hugepages, bind NICs, pin cores
      - PMD (Poll-Mode Driver):  userspace NIC driver, no interrupts
      - rte_mbuf:  packet buffer on hugepage memory, avoids malloc/free
      - rte_ring:  lockfree SPSC/MPMC ring for inter-core communication
      - Hugepages:  2MB/1GB pages reduce TLB misses for large buffer pools
      - Core dedication:  isolcpus + CPU affinity, 100% core to polling thread

    DPDK setup requirements:
      1. Bind NIC from kernel driver to DPDK-compatible driver (vfio-pci/uio)
      2. Allocate hugepages (echo 1024 > /sys/kernel/mm/hugepages/.../nr_hugepages)
      3. Pin polling threads to isolated cores (isolcpus=2,3 on kernel cmdline)
      4. Application links against librte_eal, librte_ethdev, etc.


SECTION 4: AF_XDP (ADDRESS FAMILY XDP)
========================================

AF_XDP is a newer bypass mechanism that works WITH the existing kernel driver.
It uses eBPF to steer packets from the NIC directly to userspace via shared
memory (UMEM), bypassing most of the kernel stack.

Architecture:

    +-----------------------------------------------------------+
    |                     APPLICATION                           |
    +---+------------------+------------------------------------+
        |                  |
        v                  v
    +--------+      +-------------------+
    | AF_XDP |      | UMEM              |
    | socket |      | (shared memory    |
    | fd     |      |  region, mmap'd)  |
    +---+----+      +---+---+-----------+
        |               |   |
        v               v   v
    +---+---------------+---+---+
    |   XDP Program (eBPF)      |     Runs at NIC driver level
    |   - XDP_REDIRECT to       |     Steers matching packets
    |     AF_XDP socket         |     to userspace UMEM
    |   - XDP_PASS for others   |
    +---+---------------------------+
        |
        v
    +----------+
    |   NIC    |    (uses EXISTING kernel driver -- no unbinding!)
    +----------+

    Four shared rings between kernel and userspace:
      FILL ring:      app -> kernel  "here are empty buffers for RX"
      COMPLETION ring: kernel -> app  "these TX buffers are done, reuse them"
      RX ring:        kernel -> app  "packet arrived in this buffer"
      TX ring:        app -> kernel  "send this buffer"

    AF_XDP advantages over DPDK:
      - NIC stays under kernel control (ethtool, ip link still work)
      - No special driver binding (works with any XDP-capable driver)
      - Can coexist with kernel stack (XDP_PASS non-trading traffic)
      - Easier deployment (no hugepage pre-allocation required, though helps)
      - Latency: ~1-3 us (slightly higher than DPDK, but much simpler)

    AF_XDP disadvantages vs DPDK:
      - Higher latency than DPDK (~1-3 us vs ~0.5-1 us)
      - Requires XDP-capable NIC driver
      - Less mature ecosystem and tooling
      - eBPF program complexity for advanced steering


SECTION 5: SOLARFLARE OPENONLOAD
==================================

OpenOnload is a transparent kernel bypass from Solarflare (now AMD/Xilinx).
It intercepts standard socket API calls (socket, bind, send, recv) via
LD_PRELOAD and redirects them through a userspace network stack.

    Normal application (unmodified binary):
      socket() -> send() -> recv()
          |
          v
    +-------------------+
    | libonload.so      |   LD_PRELOAD intercept
    | (LD_PRELOAD)      |   Replaces libc socket calls
    +--------+----------+
             |
             v
    +-------------------+
    | Onload userspace  |   Full TCP/IP stack in userspace
    | TCP/IP stack      |   Maintains connections, retransmits, etc.
    +--------+----------+
             |
             v
    +-------------------+
    | ef_vi API         |   Direct NIC access (Solarflare NICs only)
    | (zero-copy DMA)   |
    +--------+----------+
             |
             v
    +----------+
    | Solarflare NIC |   (X2522, XtremeScale X3522)
    +----------------+

    OpenOnload advantages:
      - Zero application changes (LD_PRELOAD, no recompile)
      - Standard socket API (existing code works unchanged)
      - Full TCP/IP support (unlike DPDK which is raw Ethernet)
      - ~2-5 us latency (vs 5-15 us kernel, vs 0.5-1 us DPDK)

    OpenOnload disadvantages:
      - Solarflare NICs only (vendor lock-in)
      - Higher latency than raw DPDK
      - Proprietary (now open-source, but ecosystem is smaller)
      - Userspace TCP stack may diverge from kernel behavior


SECTION 6: KEY DECISIONS AND TRADEOFFS
========================================

    +------------------+--------+---------+------------+
    |                  | DPDK   | AF_XDP  | OpenOnload |
    +------------------+--------+---------+------------+
    | Latency          | ~0.5us | ~1-3us  | ~2-5us     |
    | API change       | Yes    | Yes     | No         |
    | NIC vendor lock  | No     | No      | Yes        |
    | Kernel coexist   | No     | Yes     | Partial    |
    | TCP support      | Manual | Manual  | Built-in   |
    | Complexity       | High   | Medium  | Low        |
    | CPU cost         | 100%   | Polling | Polling    |
    |                  | core   | or IRQ  | mostly     |
    +------------------+--------+---------+------------+

    When to choose each:
      DPDK:       Absolute lowest latency required (market data feed handlers,
                  FPGA-to-CPU bridges).  You own the NIC entirely.
      AF_XDP:     Need bypass but also kernel networking for management traffic.
                  Newer deployments, less operational complexity.
      OpenOnload: Existing codebase using sockets, cannot rewrite for raw bypass.
                  Quick win with Solarflare hardware.

    What you LOSE by bypassing the kernel:
      - No iptables / nftables firewall
      - No tcpdump / wireshark (must use DPDK pdump or equivalent)
      - No kernel TCP/IP (must implement or use userspace stack like mTCP, F-Stack)
      - No standard socket monitoring (ss, netstat blind to bypass flows)
      - Dedicated CPU cores burning 100% (poll mode)
      - No kernel security (ASLR, seccomp, namespaces do not apply)
      - Harder debugging and observability


===============================================================================
 INTERVIEW Q & A  (targeting HRT / Jane Street / Jump Trading)
===============================================================================

Q1: Walk me through the kernel network stack overhead for a single packet.
A:  When a packet arrives at the NIC:
    1. NIC DMAs the packet into a kernel ring buffer (sk_buff allocation).
    2. NIC raises a hardware interrupt (IRQ).  The CPU stops what it was doing,
       saves register state, and runs the IRQ handler (~0.5-1 us).
    3. The IRQ handler schedules a softIRQ (NAPI) to process packets in
       batches.  The softIRQ runs in kernel context (~1-2 us for scheduling
       and processing the batch).
    4. The packet passes through the IP layer: header validation, checksum
       verification, routing table lookup, netfilter hooks (~0.5-1 us).
    5. The packet passes through UDP/TCP: port demux, sequence number
       processing, flow control, connection state machine (~0.5-2 us).
    6. The payload is queued on the socket receive buffer (sk_buff enqueue,
       socket lock acquisition, ~0.3 us).
    7. The application calls recv(), triggering a syscall: user->kernel
       transition (KPTI page table switch on x86), copy_to_user() memcpy
       from kernel buffer to user buffer, then kernel->user return (~1-3 us).
    Total: 5-15 us per packet.  Each step involves cache pollution (kernel
    code/data evicts application hot data from L1/L2), TLB flushes (KPTI),
    and branch predictor interference.

Q2: Compare DPDK vs AF_XDP -- when would you choose each?
A:  DPDK:
      - Binds the NIC entirely to userspace (kernel loses all access).
      - Uses a poll-mode driver (PMD) -- tight spin loop, no interrupts.
      - Requires hugepage allocation, IOMMU setup, driver unbinding.
      - Achieves ~0.5-1 us wire-to-app latency.
      - Best for: dedicated market data NICs where you own the full device
        and need absolute minimum latency.
    AF_XDP:
      - Works with the existing kernel driver (NIC stays visible to kernel).
      - Uses eBPF to steer specific packets to userspace UMEM.
      - Non-matching packets still go through the kernel stack (XDP_PASS).
      - Achieves ~1-3 us latency (slightly higher due to XDP indirection).
      - Best for: mixed-use NICs where management traffic (SSH, monitoring)
        must still work through the kernel, or when operational simplicity
        matters more than the last microsecond.
    Decision framework: if you have a dedicated NIC for trading traffic and
    need sub-microsecond latency, use DPDK.  If you need kernel coexistence
    or simpler deployment, use AF_XDP.

Q3: What is a poll-mode driver and why does it reduce latency?
A:  A poll-mode driver (PMD) is a userspace NIC driver that continuously
    checks the NIC's RX descriptor ring in a tight loop, rather than waiting
    for interrupts.  It reduces latency because:
    1. No interrupt overhead: hardware interrupts take ~0.5-1 us (IRQ
       delivery, context save, handler dispatch, softIRQ scheduling).
       Polling eliminates this entirely.
    2. No context switch: the polling thread runs continuously on a
       dedicated core -- no sleeping, no waking, no scheduler involvement.
    3. Deterministic latency: interrupt coalescing batches packets for
       throughput, adding variable delay (up to 50-100 us with default
       settings).  Polling sees each packet immediately.
    4. No cache pollution: the kernel interrupt path evicts application
       data from L1/L2.  Polling keeps the application's working set hot.
    The cost: 100% CPU utilization on the polling core, even when idle.
    In HFT, a dedicated core burning 100% CPU is trivially cheap compared
    to the latency benefit.

Q4: What do you lose by bypassing the kernel network stack?
A:  You lose every service the kernel provides:
    - Firewall: no iptables/nftables protection.  Your application is
      directly exposed to the network.
    - TCP/IP: the kernel implements TCP (congestion control, retransmission,
      flow control).  With bypass you get raw Ethernet frames and must
      implement or use a userspace TCP stack (mTCP, Seastar, F-Stack).
    - Observability: tcpdump, ss, netstat, /proc/net/* are blind to
      bypass traffic.  You need application-level packet capture (DPDK
      pdump, custom ring buffer dumps).
    - Security: kernel protections like seccomp, network namespaces,
      cgroups net controller do not apply to bypass paths.
    - Debugging: standard tools (strace for socket calls, gdb breakpoints
      on recv) do not intercept bypass I/O.
    - Multiplexing: the kernel socket layer multiplexes many applications
      on one NIC.  With DPDK, one application owns the NIC exclusively.
    In HFT, these tradeoffs are acceptable because:
    - The trading network is physically isolated (no internet exposure).
    - UDP multicast is used (no TCP needed for market data).
    - Custom telemetry replaces standard observability tools.

===============================================================================
"""

import sys
import os
import time
import socket
import struct
import platform
import ctypes
import mmap
import array
import threading
import select

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates kernel bypass networking using Python sockets and
# threads. In production C/C++, you would use DPDK's rte_eth_rx_burst,
# AF_XDP sockets, or Solarflare ef_vi for true kernel bypass instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
#  Utility helpers
# ---------------------------------------------------------------------------

def banner(title: str) -> None:
    """Print a section banner."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width + "\n")


def is_macos() -> bool:
    return platform.system() == "Darwin"


def is_linux() -> bool:
    return platform.system() == "Linux"


# ===========================================================================
#  DEMO 1: Kernel Path Overhead -- Measure socket operation costs
# ===========================================================================

def demo_1_kernel_path_overhead():
    """
    Measure the overhead of kernel socket operations to show the baseline
    latency that kernel bypass eliminates.

    We measure:
      - Socket creation time (socket syscall)
      - Socket bind time (bind syscall)
      - Loopback send/recv round-trip (full kernel path on localhost)

    These numbers represent the MINIMUM kernel overhead -- production
    network paths add NIC interrupt handling, protocol processing, and
    cross-core delivery on top of this.
    """
    banner("DEMO 1: Kernel Path Overhead -- Socket Operation Costs")

    # --- Measure socket creation ---
    n_trials = 10000
    sockets = []
    t0 = time.perf_counter_ns()
    for _ in range(n_trials):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sockets.append(s)
    t1 = time.perf_counter_ns()
    for s in sockets:
        s.close()

    create_ns = (t1 - t0) / n_trials
    print(f"  Socket creation (socket syscall):")
    print(f"    {n_trials} sockets created")
    print(f"    Average: {create_ns:.0f} ns per socket ({create_ns/1000:.2f} us)")
    print()

    # --- Measure bind ---
    n_bind = 5000
    sockets = []
    for _ in range(n_bind):
        sockets.append(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))

    t0 = time.perf_counter_ns()
    for s in sockets:
        s.bind(("127.0.0.1", 0))  # ephemeral port
    t1 = time.perf_counter_ns()
    for s in sockets:
        s.close()

    bind_ns = (t1 - t0) / n_bind
    print(f"  Socket bind (bind syscall):")
    print(f"    {n_bind} binds performed")
    print(f"    Average: {bind_ns:.0f} ns per bind ({bind_ns/1000:.2f} us)")
    print()

    # --- Measure loopback UDP round-trip ---
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.bind(("127.0.0.1", 0))
    recv_addr = receiver.getsockname()
    receiver.setblocking(False)

    payload = b"X" * 64  # typical small market data message
    n_rtt = 50000
    latencies = []

    # Warm up
    for _ in range(1000):
        sender.sendto(payload, recv_addr)
        try:
            receiver.recv(128)
        except BlockingIOError:
            pass

    # Measure send + recv (one-way, not true RTT)
    for _ in range(n_rtt):
        t_send = time.perf_counter_ns()
        sender.sendto(payload, recv_addr)
        t_sent = time.perf_counter_ns()
        try:
            data = receiver.recv(128)
            t_recv = time.perf_counter_ns()
            latencies.append(t_recv - t_send)
        except BlockingIOError:
            pass

    sender.close()
    receiver.close()

    if latencies:
        latencies.sort()
        avg_ns = sum(latencies) / len(latencies)
        p50 = latencies[len(latencies) // 2]
        p99 = latencies[int(len(latencies) * 0.99)]
        p999 = latencies[int(len(latencies) * 0.999)]
        min_ns = latencies[0]

        print(f"  Loopback UDP send+recv (64-byte payload):")
        print(f"    {len(latencies)} successful round-trips")
        print(f"    Min:    {min_ns:>8} ns  ({min_ns/1000:.2f} us)")
        print(f"    Avg:    {avg_ns:>8.0f} ns  ({avg_ns/1000:.2f} us)")
        print(f"    P50:    {p50:>8} ns  ({p50/1000:.2f} us)")
        print(f"    P99:    {p99:>8} ns  ({p99/1000:.2f} us)")
        print(f"    P99.9:  {p999:>8} ns  ({p999/1000:.2f} us)")
        print()
        print(f"  Analysis:")
        print(f"    Even on loopback (no NIC, no wire, no real protocol processing),")
        print(f"    the kernel path adds {avg_ns/1000:.1f} us per packet.")
        print(f"    On a real network with interrupts and protocol processing,")
        print(f"    expect 5-15 us -- kernel bypass eliminates nearly all of this.")
    else:
        print("  [!] No successful round-trips recorded.")


# ===========================================================================
#  DEMO 2: Bypass Architecture -- Visualize the DPDK data path
# ===========================================================================

def demo_2_bypass_architecture():
    """
    Print and explain the complete DPDK, AF_XDP, and OpenOnload bypass
    data paths with detailed ASCII art.  This is a reference diagram that
    an engineer would sketch on a whiteboard in an interview.
    """
    banner("DEMO 2: Bypass Architecture -- Data Path Comparison")

    print("""
  === TRADITIONAL KERNEL PATH (5-15 us) ===

    Wire --> NIC
              |
              | DMA to sk_buff (kernel memory)
              v
         +---------+
         |  HW IRQ |  CPU interrupted, saves context
         +----+----+
              |
              v
         +---------+
         | SoftIRQ |  NAPI poll, packet coalescing
         +----+----+
              |
              v
         +---------+
         | IP/UDP  |  Header parse, checksum, routing
         | Stack   |  netfilter hooks (iptables)
         +----+----+
              |
              v
         +---------+
         | Socket  |  sk_buff -> socket recv queue
         | Buffer  |  Wake up blocked process
         +----+----+
              |
              v
         +---------+
         | recv()  |  Syscall: copy_to_user()
         | syscall |  KPTI page table switch
         +----+----+
              |
              v
          APPLICATION


  === DPDK BYPASS PATH (0.5-1 us) ===

    Wire --> NIC
              |
              | DMA directly to hugepage-backed rte_mbuf
              | (IOMMU maps NIC DMA to userspace memory)
              v
         +------------------+
         | Poll-Mode Driver |  Userspace: no interrupt, no syscall
         | (PMD)            |  rte_eth_rx_burst() in tight loop
         |                  |  Runs on dedicated, isolated CPU core
         +--------+---------+
                  |
                  | Zero-copy: mbuf pointer passed directly
                  v
         +------------------+
         | rte_ring         |  Lock-free SPSC ring for inter-core msg
         | (if multi-core)  |  Or direct inline processing
         +--------+---------+
                  |
                  v
              APPLICATION
                  |
                  | rte_eth_tx_burst()  (batched transmit)
                  v
              NIC --> Wire


  === AF_XDP BYPASS PATH (1-3 us) ===

    Wire --> NIC
              |
              | Standard kernel driver receives packet
              v
         +------------------+
         | XDP Hook         |  eBPF program at driver level
         | (eBPF program)   |  Runs BEFORE sk_buff allocation
         |  if match:       |
         |   XDP_REDIRECT   |  --> Redirect to AF_XDP socket
         |  else:           |
         |   XDP_PASS       |  --> Normal kernel stack
         +--------+---------+
                  |
                  | DMA to UMEM (shared mmap region)
                  v
         +------------------+
         | UMEM Shared      |  4 rings: FILL, COMPLETION, RX, TX
         | Memory Region    |  App pre-posts buffers on FILL ring
         |                  |  Kernel posts received pkts on RX ring
         +--------+---------+
                  |
                  | poll() or busy-poll on AF_XDP socket fd
                  v
              APPLICATION


  === OPENONLOAD PATH (2-5 us) ===

    Application (UNMODIFIED binary)
         |
         | socket() / send() / recv()   <-- standard POSIX API
         v
    +-------------------+
    | libonload.so      |  LD_PRELOAD intercepts libc calls
    | (LD_PRELOAD)      |  Redirects to userspace stack
    +--------+----------+
             |
             v
    +-------------------+
    | Onload Userspace  |  Full TCP/IP in userspace
    | TCP/IP Stack      |  Connection state, retransmit, etc.
    +--------+----------+
             |
             v
    +-------------------+
    | ef_vi API         |  Direct Solarflare NIC register access
    | (zero-copy DMA)   |  Polls NIC descriptor ring
    +--------+----------+
             |
             v
         Solarflare NIC --> Wire
""")

    print("  Latency summary:")
    print("    Traditional kernel:  5-15 us   (high jitter, interrupt-dependent)")
    print("    DPDK:                0.5-1 us  (deterministic, poll-mode)")
    print("    AF_XDP:              1-3 us    (XDP redirect overhead)")
    print("    OpenOnload:          2-5 us    (userspace TCP overhead)")
    print()
    print("  HFT firms typically use:")
    print("    - DPDK for market data ingestion (UDP multicast, lowest latency)")
    print("    - OpenOnload for order entry (TCP, needs retransmit/flow control)")
    print("    - AF_XDP increasingly for new deployments (operational simplicity)")


# ===========================================================================
#  DEMO 3: Zero-Copy Concepts -- memcpy vs buffer sharing
# ===========================================================================

def demo_3_zero_copy_concept():
    """
    Demonstrate the zero-copy concept central to kernel bypass.

    The kernel path copies data at least twice:
      1. NIC DMA -> kernel buffer (sk_buff)
      2. kernel buffer -> user buffer (copy_to_user in recv())

    Bypass architectures eliminate these copies by mapping NIC DMA
    regions directly into the application's address space.

    This demo compares:
      - Copy-based transfer (simulating kernel path)
      - Zero-copy transfer (simulating bypass with shared buffer)
    """
    banner("DEMO 3: Zero-Copy Concepts -- Copy vs Buffer Sharing")

    # Simulate packet sizes typical in HFT
    packet_sizes = [64, 128, 512, 1500, 9000]  # bytes
    n_packets = 500000

    print("  Comparing copy-based (kernel) vs zero-copy (bypass) patterns")
    print("  for different packet sizes:\n")
    print(f"  {'Packet Size':>12}  {'Copy-based':>14}  {'Zero-copy':>14}  {'Speedup':>10}")
    print(f"  {'(bytes)':>12}  {'(ns/pkt)':>14}  {'(ns/pkt)':>14}  {'':>10}")
    print("  " + "-" * 56)

    for pkt_size in packet_sizes:
        # -- Copy-based: simulate NIC -> kernel buffer -> user buffer --
        # Two memcpy operations per packet (simplified)
        src_buf = bytearray(os.urandom(pkt_size))
        kernel_buf = bytearray(pkt_size)
        user_buf = bytearray(pkt_size)

        t0 = time.perf_counter_ns()
        for _ in range(n_packets):
            # Copy 1: NIC DMA -> kernel buffer
            kernel_buf[:] = src_buf
            # Copy 2: kernel -> user (copy_to_user)
            user_buf[:] = kernel_buf
        t1 = time.perf_counter_ns()
        copy_ns = (t1 - t0) / n_packets

        # -- Zero-copy: simulate shared buffer (DMA region == app buffer) --
        # Application reads directly from the DMA-mapped buffer.
        # We simulate this by just accessing the source buffer directly.
        shared_buf = bytearray(os.urandom(pkt_size))

        # In real bypass, the app gets a POINTER to the DMA buffer.
        # The only "cost" is reading the data (which happens anyway).
        # We simulate by reading a single field (first 8 bytes = sequence num).
        t0 = time.perf_counter_ns()
        for _ in range(n_packets):
            # Zero-copy: just read the header from the shared buffer
            # No memcpy -- the buffer IS the application's buffer
            _ = shared_buf[:8]  # read sequence number / header
        t1 = time.perf_counter_ns()
        zero_copy_ns = (t1 - t0) / n_packets

        speedup = copy_ns / zero_copy_ns if zero_copy_ns > 0 else float('inf')
        print(f"  {pkt_size:>12}  {copy_ns:>12.1f}ns  {zero_copy_ns:>12.1f}ns  {speedup:>9.1f}x")

    print()
    print("  Key observations:")
    print("    - Copy cost scales linearly with packet size")
    print("    - Zero-copy cost is nearly constant (just pointer dereference)")
    print("    - For jumbo frames (9000 bytes), the savings are dramatic")
    print("    - In DPDK, rte_mbuf points directly to DMA memory -- no copy")
    print("    - In AF_XDP, UMEM region is mmap'd -- kernel and app share it")
    print()

    # Show mmap-based shared memory (the mechanism behind UMEM / hugepages)
    print("  Demonstrating mmap-based shared memory (basis for UMEM):\n")

    buf_size = 4096  # one page
    # Create anonymous mmap (shared memory region)
    shared_mem = mmap.mmap(-1, buf_size)

    # Write a "packet" into shared memory (simulates NIC DMA)
    packet_data = b"MARKET_DATA|AAPL|150.25|100|1625000000000"
    shared_mem[:len(packet_data)] = packet_data

    # Read directly from shared memory (simulates app reading DMA buffer)
    read_data = shared_mem[:len(packet_data)]
    print(f"    Wrote to shared memory:  {packet_data.decode()}")
    print(f"    Read from shared memory: {read_data.decode()}")
    print(f"    Same memory region: {shared_mem[:len(packet_data)] == packet_data}")
    print(f"    Buffer size: {buf_size} bytes (1 page)")
    print()
    print("    In AF_XDP, the UMEM region works exactly like this mmap --")
    print("    the NIC DMAs packets into it, and the app reads them directly.")
    print("    No copy_to_user(), no sk_buff allocation, no kernel buffers.")

    shared_mem.close()


# ===========================================================================
#  DEMO 4: Poll Mode vs Interrupt Mode -- Latency comparison
# ===========================================================================

def demo_4_poll_vs_interrupt():
    """
    Simulate poll-mode vs interrupt-mode behavior to demonstrate why
    poll-mode drivers achieve lower and more deterministic latency.

    Poll mode: continuously check for data (tight loop, no sleeping)
    Interrupt mode: sleep until notified, then process

    We simulate this with threads and events, measuring the latency
    from "packet arrival" (event set) to "packet processing" (event seen).
    """
    banner("DEMO 4: Poll Mode vs Interrupt Mode -- Latency Comparison")

    n_events = 20000
    results_poll = []
    results_interrupt = []

    # --- Poll mode simulation ---
    # A dedicated thread continuously checks a shared flag
    poll_data = {"value": 0, "timestamp": 0, "running": True}
    poll_results = []

    def poll_consumer(data, results):
        """Simulates a DPDK PMD: tight loop checking for new data."""
        last_seen = 0
        while data["running"]:
            current = data["value"]
            if current != last_seen:
                t_seen = time.perf_counter_ns()
                results.append(t_seen - data["timestamp"])
                last_seen = current

    poll_thread = threading.Thread(target=poll_consumer,
                                   args=(poll_data, poll_results))
    poll_thread.start()

    # Give the poll thread time to start its loop
    time.sleep(0.01)

    for i in range(1, n_events + 1):
        poll_data["timestamp"] = time.perf_counter_ns()
        poll_data["value"] = i
        # Small delay between events to let consumer see them
        # Simulate inter-packet gap
        if i % 100 == 0:
            time.sleep(0.0001)

    time.sleep(0.05)
    poll_data["running"] = False
    poll_thread.join()

    # --- Interrupt mode simulation ---
    # A thread sleeps on an Event, gets woken up when data arrives
    interrupt_event = threading.Event()
    interrupt_data = {"value": 0, "timestamp": 0, "running": True}
    interrupt_results = []

    def interrupt_consumer(data, event, results):
        """Simulates interrupt-driven I/O: sleep until woken."""
        while data["running"]:
            event.wait(timeout=1.0)  # sleep until "interrupt"
            if not data["running"]:
                break
            t_seen = time.perf_counter_ns()
            results.append(t_seen - data["timestamp"])
            event.clear()

    int_thread = threading.Thread(target=interrupt_consumer,
                                   args=(interrupt_data, interrupt_event,
                                         interrupt_results))
    int_thread.start()
    time.sleep(0.01)

    for i in range(1, n_events + 1):
        interrupt_data["timestamp"] = time.perf_counter_ns()
        interrupt_data["value"] = i
        interrupt_event.set()  # "raise interrupt"
        # Must wait for consumer to process before sending next
        # (simulates single-threaded interrupt handler)
        time.sleep(0.0001)

    time.sleep(0.05)
    interrupt_data["running"] = False
    interrupt_event.set()
    int_thread.join()

    # --- Report results ---
    def print_stats(name, latencies):
        if not latencies:
            print(f"  {name}: No data collected")
            return
        latencies.sort()
        n = len(latencies)
        avg = sum(latencies) / n
        p50 = latencies[n // 2]
        p99 = latencies[int(n * 0.99)]
        p999 = latencies[min(int(n * 0.999), n - 1)]
        mn = latencies[0]
        mx = latencies[-1]

        print(f"  {name}:")
        print(f"    Events captured: {n}")
        print(f"    Min:    {mn:>10} ns  ({mn/1000:.2f} us)")
        print(f"    Avg:    {avg:>10.0f} ns  ({avg/1000:.2f} us)")
        print(f"    P50:    {p50:>10} ns  ({p50/1000:.2f} us)")
        print(f"    P99:    {p99:>10} ns  ({p99/1000:.2f} us)")
        print(f"    P99.9:  {p999:>10} ns  ({p999/1000:.2f} us)")
        print(f"    Max:    {mx:>10} ns  ({mx/1000:.2f} us)")
        print()

    print_stats("POLL MODE  (simulated DPDK PMD)", poll_results)
    print_stats("INTERRUPT MODE (simulated kernel IRQ)", interrupt_results)

    if poll_results and interrupt_results:
        poll_avg = sum(poll_results) / len(poll_results)
        int_avg = sum(interrupt_results) / len(interrupt_results)
        if poll_avg > 0:
            ratio = int_avg / poll_avg
            print(f"  Interrupt/Poll latency ratio: {ratio:.1f}x")
        print()

    print("  Why poll mode wins in HFT:")
    print("    1. No interrupt delivery overhead (IRQ -> ISR -> softIRQ)")
    print("    2. No thread wake-up latency (scheduler + context switch)")
    print("    3. CPU cache stays hot (no kernel code evicting app data)")
    print("    4. Deterministic: no interrupt coalescing variability")
    print("    5. In DPDK, the PMD thread does: while(1) rte_eth_rx_burst()")
    print()
    print("  The cost: 100% CPU on the polling core, even when idle.")
    print("  HFT firms willingly pay this cost -- a $5K/year core is")
    print("  nothing compared to the revenue from lower latency.")


# ===========================================================================
#  DEMO 5: Production Bypass Setup Guide
# ===========================================================================

def demo_5_bypass_setup_guide():
    """
    Generate a complete DPDK and AF_XDP setup checklist for a production
    HFT server.  This covers the actual steps an engineer would follow
    to configure kernel bypass on a new trading server.
    """
    banner("DEMO 5: Production Bypass Setup Guide")

    # Detect current system capabilities
    print("  Current system analysis:")
    print(f"    Platform:  {platform.system()} {platform.machine()}")
    print(f"    Python:    {platform.python_version()}")

    # Check for hugepage support
    hugepage_info = "Not available (not Linux)"
    if is_linux():
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    if "HugePages_Total" in line:
                        hugepage_info = line.strip()
                        break
        except (IOError, OSError):
            hugepage_info = "Cannot read /proc/meminfo"
    print(f"    Hugepages: {hugepage_info}")

    # Check for IOMMU
    iommu_info = "Not available (not Linux)"
    if is_linux():
        iommu_path = "/sys/class/iommu"
        if os.path.exists(iommu_path):
            iommu_info = f"IOMMU detected at {iommu_path}"
        else:
            iommu_info = "No IOMMU detected (needed for DPDK vfio-pci)"

    print(f"    IOMMU:     {iommu_info}")

    # Check CPU isolation
    if is_linux():
        try:
            with open("/proc/cmdline") as f:
                cmdline = f.read()
                if "isolcpus" in cmdline:
                    # Extract isolcpus parameter
                    for param in cmdline.split():
                        if param.startswith("isolcpus="):
                            print(f"    Isolated CPUs: {param}")
                            break
                else:
                    print("    Isolated CPUs: None (isolcpus not set)")
        except (IOError, OSError):
            pass
    elif is_macos():
        print("    Isolated CPUs: N/A (macOS does not support isolcpus)")

    print()

    # --- DPDK Setup Checklist ---
    print("""
  ========================================
   DPDK PRODUCTION SETUP CHECKLIST
  ========================================

  STEP 1: BIOS / Firmware Configuration
  --------------------------------------
    [ ] Enable VT-d / IOMMU (Intel) or AMD-Vi (AMD)
    [ ] Enable SR-IOV if using virtual functions
    [ ] Disable Hyper-Threading on trading cores (optional, reduces jitter)
    [ ] Set performance power profile (disable C-states, P-states)
    [ ] Enable ACS (Access Control Services) for PCIe isolation

  STEP 2: Kernel Boot Parameters
  ------------------------------
    Add to GRUB_CMDLINE_LINUX in /etc/default/grub:

    # Core isolation for DPDK poll threads
    isolcpus=2,3,4,5          # Isolate cores for DPDK
    nohz_full=2,3,4,5         # Disable timer ticks on isolated cores
    rcu_nocbs=2,3,4,5         # Offload RCU callbacks

    # IOMMU for vfio-pci
    intel_iommu=on             # Enable IOMMU (Intel)
    iommu=pt                   # Passthrough mode for performance

    # Hugepages (pre-allocate at boot for guaranteed contiguous memory)
    hugepagesz=1G hugepages=4  # 4 x 1GB hugepages
    default_hugepagesz=1G

    Then: update-grub && reboot

  STEP 3: Hugepage Configuration
  ------------------------------
    # Verify hugepage allocation
    cat /proc/meminfo | grep -i huge

    # Mount hugetlbfs (if not auto-mounted)
    mkdir -p /dev/hugepages
    mount -t hugetlbfs nodev /dev/hugepages

    # For 2MB hugepages (runtime allocation):
    echo 1024 > /sys/kernel/mm/hugepages/hugepages-2048kB/nr_hugepages

    # For 1GB hugepages (must be boot-time):
    # Already set via kernel cmdline above

  STEP 4: NIC Driver Binding
  --------------------------
    # Install DPDK (Ubuntu/Debian)
    apt install dpdk dpdk-dev dpdk-doc

    # Find the NIC PCI address
    dpdk-devbind.py --status

    # Unbind from kernel driver
    dpdk-devbind.py --unbind 0000:03:00.0

    # Bind to DPDK-compatible driver
    modprobe vfio-pci
    dpdk-devbind.py --bind=vfio-pci 0000:03:00.0

    # Verify
    dpdk-devbind.py --status

    WARNING: The NIC is now INVISIBLE to the kernel.
    ethtool, ip link, ifconfig will NOT see it.
    You NEED a separate management NIC for SSH/monitoring.

  STEP 5: CPU Affinity and Thread Pinning
  ----------------------------------------
    # In your DPDK application EAL arguments:
    --lcores='2@2,3@3,4@4'    # Pin lcore 2 to CPU 2, etc.
    --main-lcore=2             # Main thread on core 2

    # Or use taskset for non-DPDK threads:
    taskset -c 2 ./my_dpdk_app

    # Verify isolation:
    cat /proc/interrupts  # No IRQs on isolated cores
    ps -eo pid,psr,comm   # Verify thread placement

  STEP 6: Application Configuration
  ----------------------------------
    # Typical DPDK EAL init arguments:
    ./trading_engine \\
        --lcores='2@2,3@3' \\
        -n 4 \\
        --socket-mem=1024,0 \\
        --file-prefix=trading \\
        --log-level=5 \\
        -- \\
        --rx-port=0 \\
        --tx-port=1


  ========================================
   AF_XDP PRODUCTION SETUP CHECKLIST
  ========================================

  STEP 1: Kernel Requirements
  ----------------------------
    [ ] Linux kernel >= 5.4 (AF_XDP support)
    [ ] Linux kernel >= 5.10 recommended (zero-copy, multi-queue)
    [ ] NIC driver must support XDP (check with ethtool -i <iface>)
    [ ] libbpf and libxdp installed

    Supported drivers (zero-copy AF_XDP):
      - Intel: i40e (X710), ice (E810)
      - Mellanox: mlx5 (ConnectX-5/6)

  STEP 2: Compile and Load XDP Program
  -------------------------------------
    // Example XDP program (C, compiled with clang/llvm)
    // xdp_redirect.c

    #include <linux/bpf.h>
    #include <bpf/bpf_helpers.h>

    struct {
        __uint(type, BPF_MAP_TYPE_XSKMAP);
        __uint(max_entries, 64);
        __uint(key_size, sizeof(int));
        __uint(value_size, sizeof(int));
    } xsks_map SEC(".maps");

    SEC("xdp")
    int xdp_sock_prog(struct xdp_md *ctx) {
        int index = ctx->rx_queue_index;
        if (bpf_map_lookup_elem(&xsks_map, &index))
            return bpf_redirect_map(&xsks_map, index, 0);
        return XDP_PASS;  // non-matching -> kernel stack
    }

  STEP 3: Create AF_XDP Socket
  -----------------------------
    # Using xdpsock (from kernel samples) for testing:
    cd linux/samples/bpf
    make
    ./xdpsock -i eth0 -q 0 -z    # -z = zero-copy mode

    # Programmatically (C pseudocode):
    fd = socket(AF_XDP, SOCK_RAW, 0);
    setup_umem(fd, buffer, size);   // mmap shared region
    bind(fd, {ifindex, queue_id});  // bind to NIC queue
    // Fill FILL ring with empty buffers
    // Poll RX ring for received packets

  STEP 4: Performance Tuning
  ---------------------------
    # Enable busy-poll for lower latency
    echo 1 > /proc/sys/net/core/busy_poll
    echo 50 > /proc/sys/net/core/busy_read   # 50us busy-poll

    # Pin XDP processing to specific cores
    ethtool -L eth0 combined 2       # Reduce to 2 queues
    # Set IRQ affinity for remaining queues
    echo 4 > /proc/irq/<IRQ>/smp_affinity  # Core 2

    # Disable GRO/GSO (not needed for bypass)
    ethtool -K eth0 gro off gso off tso off


  ========================================
   VERIFICATION AND MONITORING
  ========================================

    # Verify DPDK is working:
    dpdk-proc-info -- --stats        # Port statistics
    dpdk-pdump -- --rx-dev=...       # Packet capture

    # Verify AF_XDP is working:
    bpftool prog show                # XDP program loaded
    bpftool map show                 # XSKMAP populated
    ethtool -S eth0 | grep xdp      # XDP statistics

    # Latency measurement:
    # Use hardware timestamps (NIC PTP) for accurate measurement
    # Compare: time from NIC RX timestamp to application processing
    # Target: < 1 us for DPDK, < 3 us for AF_XDP
""")

    print("  Common pitfalls in production:")
    print("    1. Forgetting to isolate cores -> scheduler moves DPDK thread")
    print("    2. Not disabling irqbalance -> IRQs land on polling cores")
    print("    3. Using 2MB hugepages instead of 1GB -> more TLB pressure")
    print("    4. Not setting NUMA affinity -> cross-socket memory access")
    print("    5. Leaving hyper-threading on -> sibling core steals resources")
    print("    6. Not pinning the memory allocator to NUMA node -> remote alloc")


# ===========================================================================
#  KEY TAKEAWAYS
# ===========================================================================

KEY_TAKEAWAYS = """
===============================================================================
 KEY TAKEAWAYS
===============================================================================

  1. The kernel network stack adds 5-15 us per packet through syscalls,
     interrupts, context switches, memory copies, and protocol processing.
     In HFT, this overhead is the difference between first and last.

  2. Kernel bypass maps NIC hardware directly into userspace.  The
     application polls packets from DMA memory with zero syscalls,
     zero interrupts, and zero copies.  Latency drops to 0.5-2 us.

  3. DPDK uses poll-mode drivers (PMDs) on dedicated cores with hugepage-
     backed buffers.  It achieves the lowest latency (~0.5 us) but takes
     full ownership of the NIC -- the kernel cannot see bypass traffic.

  4. AF_XDP uses eBPF programs to steer specific packets from the kernel
     driver to userspace via shared UMEM memory.  It achieves ~1-3 us
     latency while keeping the NIC under kernel control for non-bypass
     traffic.

  5. OpenOnload transparently accelerates standard socket applications
     via LD_PRELOAD, providing kernel bypass without code changes.
     It only works with Solarflare NICs (~2-5 us latency).

  6. Poll-mode drivers trade CPU for latency: 100% core utilization
     even when idle, but zero interrupt overhead and deterministic
     response times.  HFT firms gladly pay this cost.

  7. Zero-copy is critical: the kernel path copies data at least twice
     (NIC->kernel, kernel->user).  Bypass architectures eliminate both
     copies by sharing DMA memory between NIC and application.

  8. Bypassing the kernel means losing firewalls, tcpdump, standard
     TCP/IP, and kernel security mechanisms.  HFT systems accept this
     because trading networks are physically isolated.

  9. Production bypass requires careful system tuning: IOMMU, hugepages,
     CPU isolation (isolcpus + nohz_full), IRQ affinity, NUMA awareness,
     and disabled power management.

 10. The choice between DPDK, AF_XDP, and OpenOnload depends on latency
     requirements, NIC vendor, kernel coexistence needs, and whether
     you can modify application code.

===============================================================================
"""

# ===========================================================================
#  Main -- run all demos
# ===========================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  DAY 65: KERNEL BYPASS IN PRACTICE")
    print("  DPDK, AF_XDP, and OpenOnload for HFT")
    print("=" * 60)

    demo_1_kernel_path_overhead()
    print("\n" + "=" * 60)

    demo_2_bypass_architecture()
    print("\n" + "=" * 60)

    demo_3_zero_copy_concept()
    print("\n" + "=" * 60)

    demo_4_poll_vs_interrupt()
    print("\n" + "=" * 60)

    demo_5_bypass_setup_guide()
    print("\n" + "=" * 60)

    print(KEY_TAKEAWAYS)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Marek Majkowski (Cloudflare), "Kernel Bypass" — the landscape of bypass
#   techniques (packet_mmap, PF_RING, netmap) and why the kernel is slow.
#   https://blog.cloudflare.com/kernel-bypass/
# - DPDK Programmer's Guide, "Poll Mode Driver" — the userspace PMD model:
#   busy-poll RX/TX, per-lcore queues, no interrupts, no copies.
#   https://doc.dpdk.org/guides-24.03/prog_guide/poll_mode_drv.html
# - Erik Rigtorp, "Low Latency Tuning Guide" — its networking section maps
#   DPDK vs OpenOnload/VMA kernel-bypass stacks used in HFT.
#   https://rigtorp.se/low-latency-guide/
# =============================================================================
