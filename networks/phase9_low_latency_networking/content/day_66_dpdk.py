#!/usr/bin/env python3
"""
Day 66: DPDK -- Data Plane Development Kit
============================================

Topics Covered:
    1. Why kernel bypass matters for HFT
    2. Poll-mode drivers (PMD)
    3. Environment Abstraction Layer (EAL)
    4. mbuf pools and memory management
    5. Huge pages and TLB optimization
    6. CPU pinning and NUMA-aware core affinity

Prerequisites: Day 65 (Kernel Network Stack Overhead)

=============================================================================
SECTION 1: WHY KERNEL BYPASS MATTERS FOR HFT
=============================================================================

The Linux kernel network stack was designed for generality, not speed.
Every packet traverses a deep, complex path before reaching userspace:

    Traditional Kernel Network Path (per packet):
    +----------------------------------------------------------+
    |  Application (your trading app)                          |
    +----------------------------------------------------------+
           ^  read()/recvmsg()         | sendmsg()/write()
    -------+---------- SYSCALL BOUNDARY (mode switch) ---------+-------
    +----------------------------------------------------------+
    |  Socket Layer         -- socket buffer (sk_buff) alloc   |
    +----------------------------------------------------------+
    +----------------------------------------------------------+
    |  TCP/UDP Processing   -- checksum, seq#, state machine   |
    +----------------------------------------------------------+
    +----------------------------------------------------------+
    |  IP Layer             -- routing, netfilter, fragmentation|
    +----------------------------------------------------------+
    +----------------------------------------------------------+
    |  Traffic Control (tc) -- qdisc, scheduling               |
    +----------------------------------------------------------+
    +----------------------------------------------------------+
    |  Device Driver        -- ring buffer, DMA mapping        |
    +----------------------------------------------------------+
    +----------------------------------------------------------+
    |  NIC Hardware         -- wire                            |
    +----------------------------------------------------------+

    Sources of kernel overhead (per packet):
    +-----------------------------+----------------+
    | Source                      | Typical Cost   |
    +-----------------------------+----------------+
    | Syscall entry/exit          | 200-500 ns     |
    | sk_buff allocation         | 100-300 ns     |
    | Protocol processing (TCP)   | 1-5 us         |
    | Interrupt handling          | 1-3 us         |
    | Context switch (if needed)  | 2-10 us        |
    | Lock contention             | 0-50 us        |
    | Netfilter/iptables          | 0.5-2 us       |
    | Socket buffer copy          | 0.2-1 us       |
    +-----------------------------+----------------+
    | TOTAL                       | 5-30 us        |
    +-----------------------------+----------------+

    HFT target: sub-microsecond wire-to-app latency.
    The kernel ALONE takes 5-30x longer than the entire budget.

DPDK eliminates ALL of these by moving the entire network stack to
userspace. No syscalls, no kernel, no interrupts, no copies.

    Traditional Path:
    App --> Socket API --> Kernel TCP/IP --> Driver --> NIC
     |        |               |               |        |
     +-- mode switch    protocol stack    interrupt  DMA
         ~500ns           ~3us             ~2us

    DPDK Path:
    App --> DPDK API --> PMD (userspace) --> NIC (via UIO/VFIO)
     |        |               |               |
     +-- function call   direct HW access   DMA to hugepage
         ~10ns             ~50ns            zero-copy

    +--------------------+------------------+------------------+
    | Metric             | Kernel Stack     | DPDK             |
    +--------------------+------------------+------------------+
    | Wire-to-app        | 5-30 us          | 0.3-1 us         |
    | Packets/sec (1core)| 1-3 Mpps         | 10-80 Mpps       |
    | CPU per packet     | 1000+ cycles     | 50-200 cycles    |
    | Memory copies      | 1-3              | 0 (zero-copy)    |
    | Syscalls per pkt   | 1-2              | 0                |
    | Interrupts per pkt | 1 (or coalesced) | 0 (polling)      |
    | Jitter (P99-P50)   | 10-100 us        | 0.1-0.5 us       |
    +--------------------+------------------+------------------+

INTERVIEW: Q: "Why does HFT use DPDK instead of the kernel network stack?"
           A: "The kernel stack adds 5-30us per packet from syscall overhead,
              sk_buff allocation, protocol processing, interrupt handling, and
              context switches. DPDK bypasses ALL of this by mapping the NIC
              directly into userspace via UIO/VFIO, using poll-mode drivers
              instead of interrupts, and pre-allocating packet buffers from
              hugepage memory. Result: sub-microsecond latency, zero jitter."

INTERVIEW: Q: "What are the trade-offs of using DPDK?"
           A: "You lose kernel protocol support (must implement TCP/UDP yourself
              or use a userspace stack), dedicated cores burn 100% CPU even when
              idle, the NIC is invisible to standard tools (tcpdump, netstat),
              and debugging is harder. You also lose kernel security features
              like iptables. For HFT, these trade-offs are trivially worth it."

=============================================================================
SECTION 2: POLL-MODE DRIVERS (PMD)
=============================================================================

Traditional NICs use interrupts: NIC receives packet -> fires IRQ -> CPU
stops current work -> runs ISR -> schedules softirq -> processes packet.

DPDK replaces this with POLLING: a dedicated CPU core runs a tight loop
checking the NIC receive ring for new packets. No interrupts. No kernel.

    Interrupt-Driven (Traditional):
    Time -->
    |idle|idle|idle|PKT arrives|----IRQ----|--ISR--|--softirq--|--app--|
                                    ^
                                    |
                              CPU was doing something else,
                              must save state, switch context

    Poll-Mode (DPDK):
    Time -->
    |poll|poll|poll|PKT arrives|process|poll|poll|PKT arrives|process|
                        ^
                        |
                  CPU sees packet on NEXT poll iteration
                  (~100-200ns max delay)

    DPDK Poll Loop (simplified C pseudocode):

        // Core 1: dedicated packet processing
        while (1) {
            // Non-blocking burst receive -- up to 32 packets at once
            nb_rx = rte_eth_rx_burst(port_id, queue_id, pkts, 32);

            if (nb_rx > 0) {
                for (i = 0; i < nb_rx; i++) {
                    process_packet(pkts[i]);   // Your trading logic
                }
            }
            // If nb_rx == 0, loop immediately -- NO sleep, NO yield
        }

    Latency comparison:
    +---------------------+------------------+------------------+
    | Event               | Interrupt-Driven | Poll-Mode (DPDK) |
    +---------------------+------------------+------------------+
    | Packet arrival      | 0 ns             | 0 ns             |
    | Detection           | ~2-5 us (IRQ)    | ~100-200 ns      |
    | Handler dispatch    | ~1 us (softirq)  | 0 (inline code)  |
    | App delivery        | ~2-5 us (syscall)| 0 (direct access)|
    +---------------------+------------------+------------------+
    | TOTAL               | ~5-11 us         | ~100-200 ns      |
    +---------------------+------------------+------------------+

    Cost: 100% CPU usage on polling cores, even with zero traffic.
    In HFT: CPU is cheap ($50K/year), microseconds are priceless.

INTERVIEW: Q: "How does a poll-mode driver achieve lower latency than
              interrupt-driven I/O?"
           A: "PMD eliminates three major latency sources: (1) No interrupt
              delivery overhead (IRQ -> ISR -> softirq chain is ~3-5us).
              (2) No context switch -- the polling thread IS the processing
              thread. (3) No kernel involvement -- packets go directly from
              NIC DMA ring to userspace buffers. The trade-off is 100% CPU
              usage on the polling core, which is acceptable in HFT where
              a dedicated server handles one strategy."

=============================================================================
SECTION 3: ENVIRONMENT ABSTRACTION LAYER (EAL)
=============================================================================

EAL is DPDK's initialization and platform abstraction layer. It handles
all the setup before your packet-processing loop can run.

    EAL Initialization Flow:
    +------------------------------------------------------------------+
    |  rte_eal_init(argc, argv)                                        |
    +------------------------------------------------------------------+
            |
            v
    +------------------+    Parse command-line arguments:
    | 1. Parse Args    |    -l 1,2,3  (which CPU cores to use)
    +------------------+    -n 4      (memory channels)
            |               --socket-mem 1024,1024  (per-NUMA memory)
            v
    +------------------+    Mount hugetlbfs, mmap hugepages,
    | 2. Setup Memory  |    create memory zones for mbufs.
    +------------------+    Uses 2MB or 1GB pages.
            |
            v
    +------------------+    Walk /sys/bus/pci/devices,
    | 3. Scan PCI Bus  |    identify network devices by
    +------------------+    vendor:device ID.
            |
            v
    +------------------+    Unbind NIC from kernel driver (e.g., ixgbe),
    | 4. Bind Devices  |    bind to UIO or VFIO-PCI driver for
    +------------------+    direct userspace access.
            |
            v
    +------------------+    Create one pthread per lcore,
    | 5. Create lcores |    pin each to its CPU core with
    +------------------+    CPU affinity (pthread_setaffinity).
            |
            v
    +------------------+
    | 6. Ready!        |    lcores enter rte_eal_mp_wait_lcore()
    +------------------+    until launched with rte_eal_remote_launch()

    lcore Model:
    +--------+    +--------+    +--------+    +--------+
    | lcore0 |    | lcore1 |    | lcore2 |    | lcore3 |
    | (mgmt) |    | (RX)   |    | (work) |    | (TX)   |
    | CPU 0  |    | CPU 1  |    | CPU 2  |    | CPU 3  |
    +--------+    +--------+    +--------+    +--------+
         |             |             |             |
    management     poll NIC      process       transmit
    stats, CLI     rx_burst()    packets       tx_burst()

    Device Binding:
    Before DPDK:  NIC <-> kernel driver (ixgbe) <-> kernel stack
    After DPDK:   NIC <-> UIO/VFIO driver <-> userspace (DPDK PMD)

    UIO vs VFIO:
    +--------+----------------------------+----------------------------+
    | Driver | UIO (igb_uio)              | VFIO (vfio-pci)            |
    +--------+----------------------------+----------------------------+
    | IOMMU  | Not required               | Required                   |
    | Safety | Less safe (no HW isolation)| Safe (IOMMU-protected)     |
    | Usage  | Legacy / dev environments  | Production recommended     |
    | Root   | Requires root              | Can work without root      |
    +--------+----------------------------+----------------------------+

INTERVIEW: Q: "Walk me through DPDK initialization. What does EAL do?"
           A: "rte_eal_init() parses args (cores, memory channels), sets up
              hugepage memory regions, scans the PCI bus for NICs, unbinds
              them from the kernel driver and rebinds to UIO or VFIO for
              direct userspace access, then creates one pthread per lcore
              pinned to a specific CPU core. After init, lcores wait for
              work via rte_eal_remote_launch(). The management lcore
              (usually lcore 0) handles stats and configuration."

=============================================================================
SECTION 4: MBUF POOLS AND MEMORY MANAGEMENT
=============================================================================

rte_mbuf is DPDK's packet buffer structure -- the equivalent of the
kernel's sk_buff but designed for zero-allocation fast-path performance.

    Kernel sk_buff vs DPDK rte_mbuf:
    +-------------------+---------------------------+---------------------+
    | Property          | sk_buff (kernel)          | rte_mbuf (DPDK)     |
    +-------------------+---------------------------+---------------------+
    | Allocation        | Per-packet (kmalloc/slab) | Pre-allocated pool  |
    | Deallocation      | kfree_skb (per-packet)    | Return to pool      |
    | Memory source     | Regular kernel pages (4K) | Hugepages (2M/1G)   |
    | Cache behavior    | Unpredictable             | Cache-line aligned   |
    | Cross-core cost   | Lock contention           | Per-core cache rings|
    | Alloc latency     | 100-300 ns                | 10-30 ns            |
    +-------------------+---------------------------+---------------------+

    Memory Pool Architecture:
    +------------------------------------------------------------------+
    |  Hugepage Memory (2MB or 1GB pages)                              |
    +------------------------------------------------------------------+
    |                                                                   |
    |  rte_mempool (packet buffer pool)                                |
    |  +-----+-----+-----+-----+-----+-----+-----+-----+             |
    |  |mbuf0|mbuf1|mbuf2|mbuf3|mbuf4|mbuf5|mbuf6|mbuf7| ...          |
    |  +-----+-----+-----+-----+-----+-----+-----+-----+             |
    |  |<--- 2176 bytes each (64B metadata + 2048B + 64B headroom)--->|
    |                                                                   |
    |  Per-core caches (avoid cross-core locking):                     |
    |  +----------+   +----------+   +----------+                     |
    |  |Core0 $   |   |Core1 $   |   |Core2 $   |                     |
    |  |mbuf3,4,5 |   |mbuf0,1,2 |   |mbuf6,7,8 |                     |
    |  +----------+   +----------+   +----------+                     |
    +------------------------------------------------------------------+

    Zero-allocation fast path:
    1. rte_pktmbuf_alloc(pool)   -- grab from per-core cache (~10ns)
    2. NIC DMA fills mbuf data   -- packet written directly
    3. Process packet            -- your trading logic
    4. rte_pktmbuf_free(mbuf)    -- return to per-core cache (~10ns)
    No malloc, no free, no kernel, no locks on the hot path.

    mbuf Structure (simplified):
    +------------------------------------------------------------------+
    | rte_mbuf (first cache line -- 64 bytes)                          |
    +------------------+-----------------------------------------------+
    | buf_addr         | Pointer to start of data buffer               |
    | buf_iova         | Physical/IOVA address for DMA                 |
    | data_off         | Offset to start of packet data                |
    | nb_segs          | Number of segments (scatter-gather)           |
    | pkt_len          | Total packet length                           |
    | data_len         | Data length in this segment                   |
    | pool             | Pointer back to owning mempool                |
    +------------------+-----------------------------------------------+
    | Packet data (2048 bytes default)                                 |
    +------------------------------------------------------------------+

INTERVIEW: Q: "How does DPDK achieve zero-allocation packet processing?"
           A: "DPDK pre-allocates a fixed pool of rte_mbuf structures from
              hugepage memory at init time (rte_pktmbuf_pool_create). Each
              core has a local cache of mbufs to avoid cross-core contention.
              On the fast path, alloc/free is just a pointer swap from/to the
              per-core cache ring -- no kernel allocator, no locks, ~10ns.
              Compare to sk_buff which calls kmalloc per packet (~200ns) and
              contends on SLAB locks under load."

=============================================================================
SECTION 5: HUGE PAGES AND TLB OPTIMIZATION
=============================================================================

Modern NICs process millions of packets per second. Each packet buffer
sits in memory. The CPU must translate virtual -> physical addresses via
the TLB (Translation Lookaside Buffer) for every access.

    TLB Miss Cost:
    +------------------+-----------+
    | TLB Lookup       | ~1 ns     |
    | TLB Miss (4-lvl) | ~30-50 ns |  <-- 4 memory accesses for page walk
    +------------------+-----------+

    Page Size Impact on TLB Coverage:
    +----------+----------+-----------+----------------------------+
    | Page Size| TLB Ents | Coverage  | For 1GB packet buffer pool |
    +----------+----------+-----------+----------------------------+
    | 4 KB     | 1024     | 4 MB      | 262,144 entries needed     |
    | 2 MB     | 1024     | 2 GB      | 512 entries needed         |
    | 1 GB     | 4-8      | 4-8 GB    | 1 entry needed             |
    +----------+----------+-----------+----------------------------+

    With 4KB pages and a 1GB buffer pool, you GUARANTEE TLB misses on
    virtually every packet -- each miss costs 30-50ns, destroying your
    sub-microsecond latency target.

    Hugepage Setup:
    # Reserve 1024 x 2MB hugepages = 2GB
    echo 1024 > /sys/kernel/mm/hugepages/hugepages-2048kB/nr_hugepages

    # Or 4 x 1GB hugepages = 4GB (requires boot-time reservation)
    # Kernel cmdline: hugepagesz=1G hugepages=4

    # Mount hugetlbfs
    mkdir -p /dev/hugepages
    mount -t hugetlbfs nodev /dev/hugepages

    IOVA Modes:
    +------+----------------------------------------------------+
    | PA   | Physical Address mode -- DPDK uses real physical    |
    |      | addresses for DMA. Simpler but requires root.      |
    +------+----------------------------------------------------+
    | VA   | Virtual Address mode -- uses IOMMU to translate.   |
    |      | Safer (VFIO), works in containers, preferred.      |
    +------+----------------------------------------------------+

INTERVIEW: Q: "Why does DPDK require hugepages?"
           A: "DPDK allocates large contiguous memory regions for packet
              buffer pools (often 1-4GB). With standard 4KB pages, a 1GB
              pool needs 262,144 TLB entries -- far more than the ~1024
              entries available. Every TLB miss costs 30-50ns for a 4-level
              page table walk. With 2MB pages, you need only 512 entries;
              with 1GB pages, just 1 entry. Hugepages ensure the entire
              packet buffer pool fits in the TLB, eliminating address
              translation as a latency source."

=============================================================================
SECTION 6: CPU PINNING AND NUMA-AWARE CORE AFFINITY
=============================================================================

DPDK performance depends critically on CPU topology awareness.

    Typical 2-Socket Server NUMA Topology:
    +-----------------------------------+-----------------------------------+
    |          NUMA Node 0              |          NUMA Node 1              |
    | +------+------+------+------+    | +------+------+------+------+    |
    | |Core 0|Core 1|Core 2|Core 3|    | |Core 4|Core 5|Core 6|Core 7|    |
    | +------+------+------+------+    | +------+------+------+------+    |
    | |       Local DRAM            |    | |       Local DRAM            |    |
    | |       DDR4 Channel 0-3     |    | |       DDR4 Channel 0-3     |    |
    | +-----------------------------+    | +-----------------------------+    |
    |           |                        |           |                        |
    |    +------+------+                 |    +------+------+                 |
    |    | PCIe Root    |                 |    | PCIe Root    |                 |
    |    | Complex      |                 |    | Complex      |                 |
    |    +------+------+                 |    +------+------+                 |
    |           |                        |           |                        |
    |    +------+------+                 |    +------+------+                 |
    |    | NIC (eth0)   |                 |    | NIC (eth1)   |                 |
    |    +--------------+                 |    +--------------+                 |
    +-----------------------------------+-----------------------------------+
                        |<--- QPI/UPI interconnect --->|
                            Cross-NUMA penalty: ~70-100ns

    Core Assignment for HFT DPDK Application:
    +--------+------------------+-----------------------------------+
    | Core   | Role             | Notes                             |
    +--------+------------------+-----------------------------------+
    | Core 0 | Management       | Stats, logging, control plane     |
    | Core 1 | RX polling       | rte_eth_rx_burst() hot loop       |
    | Core 2 | Strategy engine  | Process market data, make decisions|
    | Core 3 | TX polling       | rte_eth_tx_burst() transmit       |
    +--------+------------------+-----------------------------------+
    All cores on SAME NUMA node as the NIC.

    Cross-NUMA Penalty:
    +---------------------------+-----------+
    | Access Type               | Latency   |
    +---------------------------+-----------+
    | L1 cache hit              | ~1 ns     |
    | L2 cache hit              | ~4 ns     |
    | L3 cache hit (local NUMA) | ~12 ns    |
    | Local DRAM                | ~50-70 ns |
    | Remote DRAM (cross-NUMA)  | ~120-170ns|  <-- 2-3x penalty!
    +---------------------------+-----------+

    Kernel Boot Parameters for DPDK/HFT:
    isolcpus=1,2,3          -- Remove cores 1-3 from Linux scheduler
    nohz_full=1,2,3         -- Disable timer ticks on isolated cores
    rcu_nocbs=1,2,3         -- Move RCU callbacks off isolated cores
    hugepagesz=1G hugepages=4  -- Reserve 1GB hugepages at boot
    iommu=pt                -- IOMMU passthrough for max DMA speed
    intel_idle.max_cstate=0 -- Disable CPU power states (C-states)
    processor.max_cstate=0  -- Ensure cores never sleep

INTERVIEW: Q: "Why is NUMA awareness critical for DPDK performance?"
           A: "A cross-NUMA memory access adds 70-100ns latency vs local
              DRAM. If your DPDK poll thread on NUMA node 0 is processing
              packets from a NIC on NUMA node 1, every DMA buffer access
              crosses the QPI/UPI interconnect. For a 200ns poll-to-process
              budget, a 100ns NUMA penalty is catastrophic. Always pin
              DPDK cores and allocate mbufs on the same NUMA node as the
              NIC's PCIe root complex."

INTERVIEW: Q: "What kernel boot parameters would you set for a DPDK-based
              HFT system?"
           A: "isolcpus to remove DPDK cores from the scheduler, nohz_full
              to stop timer ticks, rcu_nocbs to eliminate RCU callbacks,
              hugepagesz=1G with hugepages=N for buffer pools, iommu=pt
              for passthrough DMA, and intel_idle.max_cstate=0 to prevent
              cores from entering sleep states (wakeup costs ~10us).
              Result: dedicated cores with zero OS interference."
"""

import time
import random
import threading
import collections
import sys
import os
import platform


def section_header(title: str) -> None:
    """Print a formatted section header."""
    print("\n" + "=" * 72)
    print(f"  {title}")
    print("=" * 72 + "\n")


# ===========================================================================
# DEMO 1: Interrupt-Driven vs Poll-Mode Packet Processing
# ===========================================================================

def demo_1_interrupt_vs_polling():
    """
    Simulate and compare interrupt-driven vs poll-mode packet reception.
    Shows why polling achieves lower and more consistent latency.
    """
    section_header("DEMO 1: Interrupt-Driven vs Poll-Mode Latency Comparison")

    NUM_PACKETS = 500
    random.seed(42)

    # Generate packet arrival times (Poisson-like)
    arrivals = sorted([random.uniform(0, 0.01) for _ in range(NUM_PACKETS)])

    # --- Simulate interrupt-driven processing ---
    print("  [Interrupt-Driven Model]")
    print("  Packet arrives -> IRQ (~2us) -> ISR (~1us) -> softirq (~2us)")
    print("  -> socket buffer copy (~1us) -> syscall return (~0.5us)\n")

    irq_latencies = []
    for _ in arrivals:
        irq_delay = random.gauss(2.5, 0.8)       # IRQ delivery: ~2.5us +/- jitter
        isr_time = random.gauss(1.0, 0.2)         # ISR top-half
        softirq_time = random.gauss(2.0, 0.5)     # Bottom-half processing
        copy_time = random.gauss(1.0, 0.3)        # Buffer copy to userspace
        syscall_time = random.gauss(0.5, 0.1)     # Syscall return overhead
        # Occasional context switch spike
        ctx_switch = random.gauss(5.0, 2.0) if random.random() < 0.05 else 0
        total = irq_delay + isr_time + softirq_time + copy_time + syscall_time + ctx_switch
        irq_latencies.append(max(0.5, total))

    # --- Simulate poll-mode processing ---
    print("  [Poll-Mode Model (DPDK)]")
    print("  Core continuously polls NIC ring -> packet found -> process inline")
    print("  No IRQ, no kernel, no copy, no syscall\n")

    poll_latencies = []
    poll_interval_ns = 150  # ~150ns poll cycle
    for _ in arrivals:
        # Packet detected on next poll cycle (0 to poll_interval)
        detection = random.uniform(0, poll_interval_ns / 1000.0)  # in us
        processing = random.gauss(0.05, 0.01)  # Inline processing: ~50ns
        total = detection + processing
        poll_latencies.append(max(0.02, total))

    # --- Statistics ---
    def stats(latencies, label):
        latencies.sort()
        n = len(latencies)
        avg = sum(latencies) / n
        p50 = latencies[n // 2]
        p99 = latencies[int(n * 0.99)]
        p999 = latencies[int(n * 0.999)]
        mn, mx = latencies[0], latencies[-1]
        print(f"  {label}:")
        print(f"    {'Metric':<10} {'Value':>10}")
        print(f"    {'-'*10} {'-'*10}")
        print(f"    {'Min':<10} {mn:>9.2f} us")
        print(f"    {'Median':<10} {p50:>9.2f} us")
        print(f"    {'Average':<10} {avg:>9.2f} us")
        print(f"    {'P99':<10} {p99:>9.2f} us")
        print(f"    {'P99.9':<10} {p999:>9.2f} us")
        print(f"    {'Max':<10} {mx:>9.2f} us")
        print(f"    {'Jitter':<10} {mx - mn:>9.2f} us")
        return avg, p99

    irq_avg, irq_p99 = stats(irq_latencies, "Interrupt-Driven")
    print()
    poll_avg, poll_p99 = stats(poll_latencies, "Poll-Mode (DPDK)")

    print(f"\n  Speedup:")
    print(f"    Average: {irq_avg/poll_avg:.1f}x faster with polling")
    print(f"    P99:     {irq_p99/poll_p99:.1f}x faster with polling")
    print(f"\n  [*] Poll-mode trades 100% CPU for deterministic sub-us latency.")
    print(f"      In HFT, a dedicated core costs ~$50K/yr. A microsecond of")
    print(f"      latency advantage can be worth millions in alpha.")


# ===========================================================================
# DEMO 2: mbuf Memory Pool Simulation
# ===========================================================================

def demo_2_mbuf_pool():
    """
    Simulate DPDK's rte_mempool with pre-allocated buffers, per-core caches,
    and zero-allocation fast-path alloc/free.
    """
    section_header("DEMO 2: mbuf Memory Pool with Per-Core Caches")

    class MbufPool:
        """Simulates rte_mempool: pre-allocated buffer pool with per-core caches."""

        def __init__(self, name, num_mbufs, mbuf_size=2176, cache_size=32):
            self.name = name
            self.total = num_mbufs
            self.mbuf_size = mbuf_size
            self.cache_size = cache_size
            # Main pool (shared ring buffer)
            self.main_ring = collections.deque(range(num_mbufs))
            # Per-core caches: core_id -> deque of mbuf IDs
            self.core_caches = {}
            self.alloc_count = 0
            self.free_count = 0
            self.cache_hits = 0
            self.cache_misses = 0
            memory_bytes = num_mbufs * mbuf_size
            print(f"  Pool '{name}' created:")
            print(f"    Total mbufs:     {num_mbufs:,}")
            print(f"    mbuf size:       {mbuf_size} bytes (64B hdr + 2048B data + 64B headroom)")
            print(f"    Total memory:    {memory_bytes / (1024*1024):.1f} MB")
            print(f"    Per-core cache:  {cache_size} mbufs")
            print(f"    Backed by:       hugepage memory (simulated)\n")

        def _get_core_cache(self, core_id):
            if core_id not in self.core_caches:
                self.core_caches[core_id] = collections.deque()
            return self.core_caches[core_id]

        def alloc(self, core_id):
            """Allocate an mbuf -- try per-core cache first, then main ring."""
            cache = self._get_core_cache(core_id)
            self.alloc_count += 1
            if cache:
                self.cache_hits += 1
                return cache.pop()
            else:
                self.cache_misses += 1
                # Refill cache from main ring
                refill = min(self.cache_size, len(self.main_ring))
                for _ in range(refill):
                    cache.append(self.main_ring.popleft())
                if cache:
                    return cache.pop()
                return None  # Pool exhausted

        def free(self, mbuf_id, core_id):
            """Return mbuf to pool -- goes to per-core cache first."""
            cache = self._get_core_cache(core_id)
            self.free_count += 1
            if len(cache) < self.cache_size:
                cache.append(mbuf_id)
            else:
                # Cache full, return to main ring
                self.main_ring.append(mbuf_id)

        def stats(self):
            in_use = self.total - len(self.main_ring) - sum(
                len(c) for c in self.core_caches.values()
            )
            hit_rate = (self.cache_hits / max(1, self.alloc_count)) * 100
            print(f"  Pool Stats:")
            print(f"    Allocations:     {self.alloc_count:,}")
            print(f"    Frees:           {self.free_count:,}")
            print(f"    Cache hit rate:  {hit_rate:.1f}%")
            print(f"    In main ring:    {len(self.main_ring):,}")
            for cid, cache in sorted(self.core_caches.items()):
                print(f"    Core {cid} cache:    {len(cache)} mbufs")
            print(f"    Currently in-use:{in_use:,}")

    # Create pool and simulate packet processing
    pool = MbufPool("pktmbuf_pool", num_mbufs=8192, cache_size=32)

    # Simulate 3 cores processing packets
    print("  --- Simulating Packet Processing ---\n")
    NUM_ITERATIONS = 1000

    for iteration in range(3):
        core_id = iteration + 1
        active_mbufs = []
        print(f"  Core {core_id}: processing {NUM_ITERATIONS} packets...")
        t_start = time.monotonic_ns()
        for _ in range(NUM_ITERATIONS):
            mbuf = pool.alloc(core_id)
            if mbuf is not None:
                active_mbufs.append(mbuf)
            # Process and free in batches of 8
            if len(active_mbufs) >= 8:
                for m in active_mbufs[:8]:
                    pool.free(m, core_id)
                active_mbufs = active_mbufs[8:]
        # Free remaining
        for m in active_mbufs:
            pool.free(m, core_id)
        elapsed_ns = time.monotonic_ns() - t_start
        print(f"    Time: {elapsed_ns/1000:.1f} us "
              f"({elapsed_ns/NUM_ITERATIONS:.0f} ns/packet)")

    print()
    pool.stats()

    # Compare with simulated kernel sk_buff allocation
    print(f"\n  --- Comparison: Simulated Kernel sk_buff ---")
    t_start = time.monotonic_ns()
    for _ in range(NUM_ITERATIONS):
        buf = bytearray(2048)  # Simulate kmalloc per packet
        del buf
    elapsed_ns = time.monotonic_ns() - t_start
    print(f"  sk_buff-style (alloc per packet): {elapsed_ns/NUM_ITERATIONS:.0f} ns/packet")
    print(f"\n  [*] Pre-allocated pools with per-core caches eliminate allocator")
    print(f"      overhead entirely on the fast path.")


# ===========================================================================
# DEMO 3: Hugepage TLB Math
# ===========================================================================

def demo_3_hugepage_math():
    """
    Calculate TLB entries needed for various memory sizes with different
    page sizes. Shows why hugepages are essential for DPDK.
    """
    section_header("DEMO 3: Hugepage Math -- TLB Entries and Coverage")

    KB = 1024
    MB = 1024 * KB
    GB = 1024 * MB

    page_sizes = [
        ("4 KB",  4 * KB),
        ("2 MB",  2 * MB),
        ("1 GB",  1 * GB),
    ]

    memory_sizes = [
        ("64 MB (small test pool)", 64 * MB),
        ("512 MB (modest pool)",    512 * MB),
        ("1 GB (typical DPDK)",     1 * GB),
        ("4 GB (large DPDK pool)",  4 * GB),
        ("16 GB (big server)",      16 * GB),
    ]

    # Typical TLB sizes on modern x86-64
    TLB_4K_ENTRIES = 1024    # L1+L2 combined for 4KB pages
    TLB_2M_ENTRIES = 1024    # Dedicated 2MB TLB entries (Skylake+)
    TLB_1G_ENTRIES = 4       # Typically only 4 entries for 1GB pages

    print("  TLB Entries Required (lower is better):\n")
    header = f"  {'Memory Region':<28}"
    for name, _ in page_sizes:
        header += f" | {name:>12}"
    header += " |"
    print(header)
    print("  " + "-" * (len(header) - 2))

    for mem_name, mem_size in memory_sizes:
        row = f"  {mem_name:<28}"
        for _, page_size in page_sizes:
            entries = mem_size // page_size
            if entries > 999999:
                row += f" | {entries:>10,}*"
            else:
                row += f" | {entries:>12,}"
        row += " |"
        print(row)

    print(f"\n  * Exceeds available TLB entries -- guaranteed TLB thrashing")

    # TLB coverage analysis
    print(f"\n  TLB Coverage (how much memory fits in TLB):\n")
    print(f"  {'Page Size':<10} {'TLB Entries':>12} {'Coverage':>12} {'Fits 1GB pool?':>16}")
    print(f"  {'-'*10} {'-'*12} {'-'*12} {'-'*16}")
    for name, size in page_sizes:
        if size == 4 * KB:
            entries = TLB_4K_ENTRIES
        elif size == 2 * MB:
            entries = TLB_2M_ENTRIES
        else:
            entries = TLB_1G_ENTRIES
        coverage = entries * size
        fits = "YES" if coverage >= 1 * GB else "NO"
        if coverage >= GB:
            cov_str = f"{coverage / GB:.0f} GB"
        elif coverage >= MB:
            cov_str = f"{coverage / MB:.0f} MB"
        else:
            cov_str = f"{coverage / KB:.0f} KB"
        print(f"  {name:<10} {entries:>12,} {cov_str:>12} {fits:>16}")

    # Cost of TLB misses
    print(f"\n  TLB Miss Penalty Analysis (1GB buffer pool, random access):\n")
    TLB_MISS_NS = 40  # ~40ns for 4-level page walk
    PACKETS_PER_SEC = 10_000_000  # 10 Mpps
    for name, size in page_sizes:
        entries_needed = (1 * GB) // size
        if size == 4 * KB:
            available = TLB_4K_ENTRIES
        elif size == 2 * MB:
            available = TLB_2M_ENTRIES
        else:
            available = TLB_1G_ENTRIES
        miss_rate = max(0.0, (entries_needed - available) / max(entries_needed, 1))
        misses_per_sec = int(PACKETS_PER_SEC * miss_rate)
        penalty_per_pkt = TLB_MISS_NS * miss_rate
        print(f"  {name} pages:")
        print(f"    Entries needed: {entries_needed:>12,}  "
              f"Available: {available:>6,}  "
              f"Miss rate: {miss_rate*100:>5.1f}%")
        print(f"    Per-packet penalty: {penalty_per_pkt:.1f} ns  "
              f"At 10Mpps: {misses_per_sec:>12,} misses/sec")

    print(f"\n  [*] With 4KB pages, TLB misses add ~40ns per packet -- a 25%")
    print(f"      tax on a 150ns polling budget. Hugepages eliminate this entirely.")


# ===========================================================================
# DEMO 4: NUMA Topology and Cross-Node Latency Simulation
# ===========================================================================

def demo_4_numa_topology():
    """
    Simulate NUMA effects on DPDK performance. Show the penalty of
    cross-NUMA memory access and why NIC-to-core affinity matters.
    """
    section_header("DEMO 4: NUMA Topology and Core Affinity Effects")

    # Define NUMA topology
    numa_nodes = {
        0: {"cores": [0, 1, 2, 3], "memory_gb": 64,
            "devices": ["eth0 (Mellanox ConnectX-6)"]},
        1: {"cores": [4, 5, 6, 7], "memory_gb": 64,
            "devices": ["eth1 (Mellanox ConnectX-6)"]},
    }

    print("  Simulated 2-Socket NUMA Topology:\n")
    for node_id, info in numa_nodes.items():
        print(f"  NUMA Node {node_id}:")
        print(f"    Cores:   {info['cores']}")
        print(f"    Memory:  {info['memory_gb']} GB DDR4")
        print(f"    Devices: {', '.join(info['devices'])}")
    print()

    # Memory access latency model
    ACCESS_LOCAL_NS = 65      # Local DRAM access
    ACCESS_REMOTE_NS = 140    # Cross-NUMA DRAM access
    L1_HIT_NS = 1
    L2_HIT_NS = 4
    L3_HIT_NS = 12

    # Simulate packet processing with different core-NIC assignments
    configs = [
        {
            "name": "OPTIMAL: Core 1 (Node 0) + NIC eth0 (Node 0)",
            "core": 1, "nic_node": 0, "core_node": 0,
        },
        {
            "name": "SUBOPTIMAL: Core 5 (Node 1) + NIC eth0 (Node 0)",
            "core": 5, "nic_node": 0, "core_node": 1,
        },
    ]

    NUM_PACKETS = 10000
    random.seed(99)

    for config in configs:
        print(f"  {config['name']}")
        cross_numa = config['core_node'] != config['nic_node']
        base_access = ACCESS_REMOTE_NS if cross_numa else ACCESS_LOCAL_NS

        latencies = []
        for _ in range(NUM_PACKETS):
            # Poll cycle
            poll_ns = random.uniform(50, 150)
            # Memory access for packet buffer (L3 miss rate ~10%)
            cache_hit = random.random()
            if cache_hit < 0.60:
                mem_ns = L1_HIT_NS
            elif cache_hit < 0.85:
                mem_ns = L2_HIT_NS
            elif cache_hit < 0.90:
                mem_ns = L3_HIT_NS
            else:
                mem_ns = base_access  # DRAM access
            # Processing
            process_ns = random.gauss(50, 10)
            total = poll_ns + mem_ns + max(10, process_ns)
            latencies.append(total)

        latencies.sort()
        n = len(latencies)
        avg = sum(latencies) / n
        p50 = latencies[n // 2]
        p99 = latencies[int(n * 0.99)]
        mx = latencies[-1]

        print(f"    Base DRAM access: {base_access} ns "
              f"({'REMOTE -- cross QPI/UPI' if cross_numa else 'LOCAL'})")
        print(f"    Avg: {avg:.0f} ns | P50: {p50:.0f} ns | "
              f"P99: {p99:.0f} ns | Max: {mx:.0f} ns")
        print()

    # Show the penalty breakdown
    penalty = ACCESS_REMOTE_NS - ACCESS_LOCAL_NS
    print(f"  Cross-NUMA Penalty Breakdown:")
    print(f"    Local DRAM access:   {ACCESS_LOCAL_NS} ns")
    print(f"    Remote DRAM access:  {ACCESS_REMOTE_NS} ns")
    print(f"    Penalty per access:  {penalty} ns ({penalty/ACCESS_LOCAL_NS*100:.0f}% overhead)")
    print(f"    At 10 Mpps (10% miss rate): {penalty * 10_000_000 * 0.1 / 1e9:.1f}s wasted per second")

    # Core assignment recommendation
    print(f"\n  Recommended DPDK Core Assignment:")
    print(f"    +--------+------------------+------+")
    print(f"    | Core   | Role             | NUMA |")
    print(f"    +--------+------------------+------+")
    print(f"    | Core 0 | OS / Management  |  0   |")
    print(f"    | Core 1 | DPDK RX polling  |  0   |  <-- same node as NIC")
    print(f"    | Core 2 | Strategy engine  |  0   |  <-- same node as NIC")
    print(f"    | Core 3 | DPDK TX transmit |  0   |  <-- same node as NIC")
    print(f"    +--------+------------------+------+")
    print(f"\n  [*] ALWAYS verify NIC NUMA node: cat /sys/class/net/eth0/device/numa_node")
    print(f"      Then pin DPDK cores to that node. Cross-NUMA = free latency.")


# ===========================================================================
# DEMO 5: Simulated DPDK EAL Initialization Sequence
# ===========================================================================

def demo_5_eal_init_simulation():
    """
    Walk through a complete simulated DPDK initialization sequence,
    showing each step that rte_eal_init() performs.
    """
    section_header("DEMO 5: DPDK EAL Initialization Sequence (Simulated)")

    class SimulatedEAL:
        """Simulates the DPDK Environment Abstraction Layer initialization."""

        def __init__(self):
            self.cores = []
            self.memory_mb = 0
            self.hugepage_size = 0
            self.devices = []
            self.ports = []
            self.initialized = False

        def init(self, args):
            """Simulate rte_eal_init()"""
            print(f"  rte_eal_init() called with args:")
            print(f"    {' '.join(args)}\n")

            steps = [
                ("Parse command-line arguments", self._parse_args),
                ("Detect CPU topology", self._detect_cpu),
                ("Setup hugepage memory", self._setup_hugepages),
                ("Scan PCI bus for devices", self._scan_pci),
                ("Bind devices to DPDK driver", self._bind_devices),
                ("Create lcore threads", self._create_lcores),
            ]

            for i, (description, func) in enumerate(steps, 1):
                t_start = time.monotonic_ns()
                print(f"  Step {i}/6: {description}")
                func(args)
                elapsed_us = (time.monotonic_ns() - t_start) / 1000
                print(f"    [DONE] ({elapsed_us:.0f} us)\n")

            self.initialized = True
            print(f"  *** EAL Initialization Complete ***\n")
            self._print_summary()

        def _parse_args(self, args):
            parsed = {}
            i = 0
            while i < len(args):
                if args[i] == "-l" and i + 1 < len(args):
                    parsed["cores"] = args[i + 1]
                    self.cores = [int(c) for c in args[i + 1].split(",")]
                elif args[i] == "-n" and i + 1 < len(args):
                    parsed["mem_channels"] = int(args[i + 1])
                elif args[i] == "--socket-mem" and i + 1 < len(args):
                    parsed["socket_mem"] = args[i + 1]
                    self.memory_mb = sum(int(x) for x in args[i + 1].split(","))
                elif args[i] == "--huge-dir" and i + 1 < len(args):
                    parsed["huge_dir"] = args[i + 1]
                i += 1
            for k, v in parsed.items():
                print(f"    {k}: {v}")

        def _detect_cpu(self, _args):
            cpu_count = os.cpu_count() or 4
            print(f"    Detected {cpu_count} CPU cores")
            print(f"    Requested lcores: {self.cores}")
            # Simulated NUMA detection
            print(f"    NUMA Node 0: cores 0-{cpu_count//2 - 1}")
            if cpu_count > 4:
                print(f"    NUMA Node 1: cores {cpu_count//2}-{cpu_count - 1}")
            print(f"    Cache line size: 64 bytes")

        def _setup_hugepages(self, _args):
            self.hugepage_size = 2  # 2MB
            num_pages = max(512, self.memory_mb // self.hugepage_size) if self.memory_mb else 512
            total_mb = num_pages * self.hugepage_size
            print(f"    Hugepage size: {self.hugepage_size} MB")
            print(f"    Pages requested: {num_pages}")
            print(f"    Total hugepage memory: {total_mb} MB")
            print(f"    Mounting hugetlbfs at /dev/hugepages")
            print(f"    mmap'd {num_pages} hugepages into process address space")
            self.memory_mb = total_mb

        def _scan_pci(self, _args):
            # Simulated PCI devices
            self.devices = [
                {"bdf": "0000:03:00.0", "vendor": "15b3", "device": "101b",
                 "name": "Mellanox ConnectX-6", "numa": 0, "driver": "mlx5_core"},
                {"bdf": "0000:03:00.1", "vendor": "15b3", "device": "101b",
                 "name": "Mellanox ConnectX-6", "numa": 0, "driver": "mlx5_core"},
                {"bdf": "0000:82:00.0", "vendor": "8086", "device": "1572",
                 "name": "Intel X710", "numa": 1, "driver": "i40e"},
            ]
            print(f"    Scanning /sys/bus/pci/devices ...")
            print(f"    Found {len(self.devices)} network devices:")
            for dev in self.devices:
                print(f"      {dev['bdf']}  {dev['name']:<25} "
                      f"[{dev['vendor']}:{dev['device']}]  NUMA {dev['numa']}  "
                      f"driver={dev['driver']}")

        def _bind_devices(self, _args):
            # Bind first device to DPDK
            dev = self.devices[0]
            print(f"    Unbinding {dev['bdf']} from kernel driver '{dev['driver']}'")
            print(f"    Binding {dev['bdf']} to vfio-pci")
            print(f"    IOMMU group: 15  (VFIO requires IOMMU)")
            print(f"    Device {dev['bdf']} now owned by DPDK")
            self.ports.append({
                "port_id": 0, "bdf": dev["bdf"], "name": dev["name"],
                "numa": dev["numa"], "mac": "00:1b:21:ab:cd:ef",
            })

        def _create_lcores(self, _args):
            print(f"    Creating {len(self.cores)} lcore threads:")
            for i, core in enumerate(self.cores):
                role = "management" if i == 0 else f"worker-{i}"
                print(f"      lcore {i} -> CPU {core} "
                      f"(pthread_setaffinity_np)  role={role}")
            print(f"    All lcores waiting in rte_eal_mp_wait_lcore()")

        def _print_summary(self):
            print(f"  EAL Summary:")
            print(f"    lcores:    {len(self.cores)} ({self.cores})")
            print(f"    Memory:    {self.memory_mb} MB (hugepages)")
            print(f"    Ports:     {len(self.ports)}")
            for p in self.ports:
                print(f"      Port {p['port_id']}: {p['name']} "
                      f"[{p['bdf']}] MAC={p['mac']} NUMA={p['numa']}")

    # Run the simulation
    eal = SimulatedEAL()
    eal.init([
        "-l", "0,1,2,3",
        "-n", "4",
        "--socket-mem", "1024,0",
        "--huge-dir", "/dev/hugepages",
    ])

    # Show what comes after EAL init
    print(f"  --- Post-EAL Setup (application level) ---\n")
    post_steps = [
        "rte_pktmbuf_pool_create('mbuf_pool', 8192, 256, 0, 2176, 0)",
        "rte_eth_dev_configure(port=0, rx_queues=1, tx_queues=1, &conf)",
        "rte_eth_rx_queue_setup(port=0, queue=0, 512, 0, NULL, mbuf_pool)",
        "rte_eth_tx_queue_setup(port=0, queue=0, 512, 0, NULL)",
        "rte_eth_dev_start(port=0)",
        "rte_eth_promiscuous_enable(port=0)",
    ]
    for i, step in enumerate(post_steps, 1):
        print(f"  {i}. {step}")

    print(f"\n  Application now enters poll loop on lcore 1:")
    print(f"    while (1) {{")
    print(f"        nb_rx = rte_eth_rx_burst(0, 0, pkts, 32);")
    print(f"        for (i = 0; i < nb_rx; i++)")
    print(f"            process_market_data(pkts[i]);")
    print(f"    }}")
    print(f"\n  [*] Total init time in production: ~200-500ms (one-time cost).")
    print(f"      After init, every packet is processed in <1us.")


# ===========================================================================
# MAIN
# ===========================================================================

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <rte_eal.h>
#include <rte_ethdev.h>
#include <rte_mbuf.h>
#include <rte_ether.h>
#include <rte_ip.h>
#include <rte_udp.h>

// Basic DPDK poll-mode receive loop.
// Replaces the Python poll-mode simulation with real DPDK API calls.

#define BURST_SIZE 32

void dpdk_poll_loop(uint16_t port_id, uint16_t queue_id) {
    struct rte_mbuf* bufs[BURST_SIZE];

    for (;;) {
        // Receive a burst of packets (non-blocking, no syscall)
        uint16_t nb_rx = rte_eth_rx_burst(port_id, queue_id,
                                           bufs, BURST_SIZE);
        if (nb_rx == 0) continue;  // busy-poll: no packets yet

        for (uint16_t i = 0; i < nb_rx; i++) {
            // Zero-copy access to packet data via mbuf
            struct rte_ether_hdr* eth =
                rte_pktmbuf_mtod(bufs[i], struct rte_ether_hdr*);

            // Cast to IP header (offset past Ethernet)
            struct rte_ipv4_hdr* ip =
                (struct rte_ipv4_hdr*)(eth + 1);

            // Cast to UDP header
            struct rte_udp_hdr* udp =
                (struct rte_udp_hdr*)(ip + 1);

            // Application payload starts here
            char* payload = (char*)(udp + 1);
            uint16_t payload_len = ntohs(udp->dgram_len) - sizeof(*udp);

            // Process payload (e.g., parse ITCH message)
            // ...

            rte_pktmbuf_free(bufs[i]);  // return mbuf to pool
        }
    }
}

// KEY: rte_eth_rx_burst polls the NIC directly -- no interrupts,
// no syscalls, no sk_buff allocation. ~100-200 ns per packet.
// rte_pktmbuf_mtod gives zero-copy pointer into DMA buffer.
"""

if __name__ == "__main__":
    print("=" * 72)
    print("  Day 66: DPDK -- Data Plane Development Kit")
    print("  HFT Network Infrastructure Interview Prep")
    print("=" * 72)
    print(f"  Platform: {platform.system()} {platform.release()}")
    print(f"  Python: {sys.version.split()[0]}  PID: {os.getpid()}  CPUs: {os.cpu_count()}")

    demos = [
        ("1. Interrupt-Driven vs Poll-Mode", demo_1_interrupt_vs_polling),
        ("2. mbuf Memory Pool Simulation", demo_2_mbuf_pool),
        ("3. Hugepage TLB Math", demo_3_hugepage_math),
        ("4. NUMA Topology & Core Affinity", demo_4_numa_topology),
        ("5. EAL Initialization Sequence", demo_5_eal_init_simulation),
    ]

    for name, func in demos:
        try:
            func()
        except Exception as e:
            print(f"\n  [ERROR] {name}: {e}")

    print("\n" + "=" * 72)
    print("  KEY TAKEAWAYS")
    print("=" * 72)
    takeaways = [
        "DPDK bypasses the entire kernel network stack. No syscalls, no\n"
        "    interrupts, no sk_buff allocation, no protocol processing overhead.\n"
        "    Result: 5-30us (kernel) drops to 0.3-1us (DPDK).",
        "Poll-mode drivers (PMD) trade 100% CPU for minimum latency. A\n"
        "    dedicated core runs while(1){rx_burst();process();} with zero\n"
        "    kernel involvement. Detection latency: ~100-200ns vs ~5us (IRQ).",
        "EAL (rte_eal_init) handles hugepage setup, PCI device binding to\n"
        "    UIO/VFIO, core detection, and lcore thread creation. One-time\n"
        "    cost of ~200-500ms, then zero overhead on the fast path.",
        "mbuf pools pre-allocate packet buffers from hugepage memory with\n"
        "    per-core caches. Alloc/free is a ~10ns pointer swap, not a\n"
        "    ~200ns kmalloc. Zero allocation on the hot path.",
        "Hugepages (2MB/1GB) are required to avoid TLB thrashing. A 1GB\n"
        "    buffer pool needs 262K entries with 4KB pages (guaranteed misses)\n"
        "    but only 512 entries with 2MB pages or 1 entry with 1GB pages.",
        "NUMA awareness is non-negotiable. Pin DPDK cores and allocate\n"
        "    memory on the same NUMA node as the NIC. Cross-NUMA access\n"
        "    adds 70-100ns per DRAM access -- half of your latency budget.",
        "Full HFT DPDK stack: isolcpus + nohz_full + rcu_nocbs + 1GB\n"
        "    hugepages + VFIO binding + NUMA-local cores + disabled C-states.\n"
        "    Every nanosecond counts when competing at wire speed.",
    ]
    for i, t in enumerate(takeaways, 1):
        print(f"\n  {i}. {t}")

    print("\n" + "=" * 72)
    print("  Next: Day 67 -- Kernel Bypass Alternatives (AF_XDP, io_uring)")
    print("=" * 72)
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - DPDK Programmer's Guide — Poll Mode Driver: PMD design and the
#   rte_eth_rx_burst/tx_burst packet APIs —
#   https://doc.dpdk.org/guides/prog_guide/ethdev/ethdev.html
# - DPDK Programmer's Guide — Environment Abstraction Layer (EAL):
#   init, hugepages, PCI/VFIO binding, lcores and CPU pinning —
#   https://doc.dpdk.org/guides/prog_guide/env_abstraction_layer.html
# - DPDK Programmer's Guide — Mempool Library: pre-allocated buffer
#   pools with per-core caches (backing store for mbufs) —
#   https://doc.dpdk.org/guides/prog_guide/mempool_lib.html
# - DPDK Programmer's Guide — Mbuf Library: packet buffer structure,
#   headroom, and zero-copy scatter/gather —
#   https://doc.dpdk.org/guides/prog_guide/mbuf_lib.html
# =============================================================================
