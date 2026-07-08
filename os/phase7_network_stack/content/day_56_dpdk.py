"""
==============================================================================
DAY 56: DPDK - DATA PLANE DEVELOPMENT KIT
==============================================================================
Operating Systems Learning Path - Phase 7: Network Stack
Target: HFT Firm Interviews (HRT, Jane Street, Jump Trading, Citadel)

DPDK is a set of userspace libraries and NIC drivers for fast packet processing
that bypasses the Linux kernel entirely.  Every top-tier HFT firm -- Jump,
Citadel, HRT, Two Sigma, Tower -- deploys DPDK (or Solarflare/Xilinx Onload)
on the critical path.  The kernel stack adds ~5-15 us per packet; DPDK
delivers packets from NIC to application in <1 us.

ARCHITECTURE: KERNEL PATH vs DPDK PATH
========================================

    KERNEL PATH (~7-12 us)                 DPDK PATH (~0.5-1 us)
    ========================               =======================

    NIC hardware                           NIC hardware
     | (1) DMA to sk_buff                   | (1) DMA to userspace mbuf
     v                                      |     (hugepage-backed)
    +------------------+                    v
    | NIC Driver (IRQ) |                   +------------------+
    +------------------+                   | Poll Mode Driver |
     | (2) Hard IRQ -> SoftIRQ              | (PMD, userspace)|
     v                                      +------------------+
    +------------------+                    | (2) Direct access
    | NAPI / Softirq   |                    v
    +------------------+                   +------------------+
     | (3) IP/TCP/UDP stack                 | Application     |
     v                                      +------------------+
    +------------------+
    | Socket Layer     |                   0 context switches
    +------------------+                   0 copies
     | (4) copy_to_user                    0 locks
     v                                      0 syscalls
    +------------------+
    | Application      |
    +------------------+

    2+ context switches, 1+ copies, socket/netfilter locks

POLL MODE DRIVERS (PMDs) -- NO INTERRUPTS
==========================================

    PMD POLLING LOOP (dedicated core, isolated via isolcpus):

    +-------------------------------------------+
    |  while (true) {                           |
    |      nb_rx = rte_eth_rx_burst(port,       |
    |                    queue, mbufs, 32);      |
    |      if (nb_rx > 0)                       |
    |          process_packets(mbufs, nb_rx);    |
    |      // NO sleep, NO yield, NO syscall    |
    |      // CPU burns 100% -- price of        |
    |      // zero-latency                      |
    |  }                                        |
    +-------------------------------------------+

    Cost: burns entire core at 100%.  Worth it in HFT: one core ~$50/yr
    in electricity; one microsecond of latency can cost millions in P&L.

ENVIRONMENT ABSTRACTION LAYER (EAL)
=====================================
EAL handles: hugepage management, CPU affinity (lcore mapping), PCI device
binding (UIO/VFIO), NUMA-aware allocation, inter-core communication.
Startup: parse args -> detect topology -> map hugepages -> bind NICs -> launch.

MBUF POOLS -- PRE-ALLOCATED PACKET BUFFERS
============================================

    rte_mempool (hugepage-backed)
    +--------+--------+--------+--------+--------+
    | mbuf 0 | mbuf 1 | mbuf 2 | mbuf 3 |  ...   |
    +--------+--------+--------+--------+--------+
       |         |         |
       v         v         v
    [ 2KB buf ][ 2KB buf ][ 2KB buf ]  <-- packet data

    mbuf struct: buf_addr, buf_len, data_off (headroom), pkt_len,
                 refcnt, next (chain), pool, ol_flags (offloads)

    Alloc: O(1) from per-core cache ring (no locks!)
    Free:  O(1) back to per-core cache ring

HUGEPAGES -- WHY DPDK NEEDS THEM
==================================
4 KB pages for 1 GB: 262,144 PTEs, constant TLB misses (~30-100 ns each).
2 MB hugepages: only 512 PTEs -- fits in TLB, ~0 misses.
1 GB hugepages: 1 PTE per GB.
Bonus: physically contiguous for NIC DMA without IOMMU scatter-gather.

RING BUFFERS -- LOCKLESS SPSC/MPMC QUEUES (rte_ring)
======================================================

    capacity = 8 (power of 2), mask = 7

    head (producer)    tail (consumer)
      v                  v
    +----+----+----+----+----+----+----+----+
    |    | D1 | D2 | D3 |    |    |    |    |
    +----+----+----+----+----+----+----+----+
      0    1    2    3    4    5    6    7

    Enqueue: ring[head & mask] = item; head++
    Dequeue: item = ring[tail & mask]; tail++
    Power-of-2: AND replaces modulo (single instruction vs division).

HFT: DPDK IN THE REAL WORLD
=============================
- DPDK: rewrite app with DPDK APIs, lowest latency (~0.8 us)
- OpenOnload: LD_PRELOAD socket interception, easier (~1.5 us)
- Many firms use BOTH: DPDK for hot path, Onload for "fast enough" paths
- Typical: Mellanox ConnectX-6, 64 GB hugepages, 4 isolated PMD cores

==============================================================================
INTERVIEW Q&A
==============================================================================

Q1: What is DPDK and why do HFT firms use it?
A1: DPDK bypasses the kernel network stack entirely.  NIC DMAs packets into
    userspace hugepage-backed mbufs.  A PMD polls continuously with zero
    syscalls/interrupts.  Latency: <1 us vs ~10 us kernel.  10x improvement.

Q2: What are the tradeoffs of DPDK's poll-mode approach?
A2: PMDs burn 100% CPU even with zero traffic.  You lose kernel TCP/IP (must
    implement yourself or use mTCP).  Harder to write/debug.  No iptables/
    SELinux.  But for HFT, latency savings far outweigh these costs.

Q3: Why does DPDK need hugepages?
A3: TLB efficiency: 1 GB of 4 KB pages = 262K TLB entries (constant misses);
    2 MB pages = 512 entries (fits in TLB).  DMA contiguity: hugepages are
    physically contiguous, required for NIC DMA without IOMMU scatter-gather.

Q4: How does rte_ring work?
A4: Fixed-size lockless FIFO.  Power-of-2 size: wrapping via AND not modulo.
    SP/SC mode needs no atomics.  MP/MC uses CAS.  Backbone of all DPDK
    inter-core communication.

Q5: Compare DPDK with Solarflare/Xilinx OpenOnload.
A5: OpenOnload intercepts socket API via LD_PRELOAD (no code changes, ~1.5 us).
    DPDK requires API rewrite but achieves ~0.8 us.  Many HFT firms use both:
    DPDK for market data/order entry, Onload for risk/position management.

Q6: What is an mbuf and how does it differ from sk_buff?
A6: mbuf: pre-allocated at startup from hugepages, O(1) alloc from per-core
    cache (no locks), cache-line aligned.  sk_buff: kmalloc'd per packet on
    receive path, has allocation jitter.  Pre-allocation eliminates all malloc
    from the hot path.

Q7: Walk through packet arrival in kernel vs DPDK paths.
A7: Kernel: NIC DMA -> sk_buff -> IRQ -> NAPI softirq -> IP/TCP -> socket
    buffer -> epoll wakeup -> recvmsg() copy_to_user.
    DPDK: NIC DMA -> hugepage mbuf -> PMD poll detects descriptor -> app reads
    mbuf directly.  No interrupts, no syscalls, no copies.
==============================================================================
"""

import os
import sys
import time
import threading
import struct
import array
import random
import collections
import statistics


# =============================================================================
# DEMO 1: Kernel vs Userspace Networking Path Comparison (Latency Simulation)
# =============================================================================

def demo_1():
    """Monte Carlo simulation of kernel vs DPDK per-packet latency."""
    print("\n  Simulating per-packet latency for kernel vs DPDK paths...\n")

    NUM_PACKETS = 50_000

    # (stage_name, mean_us, jitter_us)
    kernel_stages = [
        ("NIC DMA to ring buffer",       0.30, 0.05),
        ("Interrupt delivery + handler",  1.00, 0.30),
        ("Softirq scheduling + exec",    1.50, 0.50),
        ("IP/UDP protocol processing",   1.00, 0.20),
        ("Socket buffer queuing",        0.50, 0.15),
        ("Wake epoll / application",     1.50, 0.80),
        ("copy_to_user",                 0.50, 0.10),
        ("Syscall overhead (recvmsg)",   0.30, 0.05),
    ]
    dpdk_stages = [
        ("NIC DMA to hugepage mbuf",     0.30, 0.05),
        ("PMD poll detects descriptor",  0.10, 0.03),
        ("Read mbuf + prefetch",         0.10, 0.02),
    ]

    def simulate(stages, n):
        lats = []
        for _ in range(n):
            total = sum(max(0.0, random.gauss(m, j)) for _, m, j in stages)
            lats.append(total)
        return lats

    k_lats = simulate(kernel_stages, NUM_PACKETS)
    d_lats = simulate(dpdk_stages, NUM_PACKETS)

    for label, stages in [("KERNEL PATH", kernel_stages),
                          ("DPDK PATH", dpdk_stages)]:
        total = sum(m for _, m, _ in stages)
        print(f"  {label} (mean total: {total:.2f} us)")
        for name, mean, jitter in stages:
            print(f"    {name:<35} {mean:.2f} us (+/- {jitter:.2f})")
        print()

    print(f"  SIMULATION ({NUM_PACKETS:,} packets)")
    print("  " + "-" * 60)
    for label, lats in [("Kernel", k_lats), ("DPDK  ", d_lats)]:
        s = sorted(lats)
        print(f"    {label}:  p50={s[len(s)//2]:>5.2f}us  "
              f"p99={s[int(len(s)*0.99)]:>5.2f}us  "
              f"p99.9={s[int(len(s)*0.999)]:>5.2f}us")

    speedup = statistics.mean(k_lats) / statistics.mean(d_lats)
    delta = statistics.mean(k_lats) - statistics.mean(d_lats)
    print(f"\n    DPDK is ~{speedup:.1f}x faster ({delta:.2f} us saved/pkt)")
    print(f"    At 10M pps: saves ~{delta * 10:.0f}s CPU time per second")


# =============================================================================
# DEMO 2: Ring Buffer Implementation (SPSC Lockless Queue like rte_ring)
# =============================================================================

def demo_2():
    """SPSC lockless ring buffer mirroring DPDK rte_ring in SP/SC mode."""
    print("\n  Implementing SPSC lockless ring buffer (like rte_ring)...\n")

    class SPSCRing:
        """Power-of-2 lockless SPSC ring buffer."""
        def __init__(self, capacity):
            self._cap = 1
            while self._cap < capacity:
                self._cap <<= 1
            self._mask = self._cap - 1
            self._ring = [None] * self._cap
            self._head = 0  # producer
            self._tail = 0  # consumer

        @property
        def capacity(self):
            return self._cap

        def count(self):
            return self._head - self._tail

        def free_count(self):
            return self._cap - self.count()

        def enqueue(self, item):
            if self.count() == self._cap:
                return False
            self._ring[self._head & self._mask] = item
            self._head += 1
            return True

        def dequeue(self):
            if self._head == self._tail:
                return False, None
            item = self._ring[self._tail & self._mask]
            self._tail += 1
            return True, item

        def enqueue_burst(self, items):
            n = min(len(items), self.free_count())
            for i in range(n):
                self._ring[(self._head + i) & self._mask] = items[i]
            self._head += n
            return n

        def dequeue_burst(self, max_items):
            n = min(self.count(), max_items)
            result = [self._ring[(self._tail + i) & self._mask] for i in range(n)]
            self._tail += n
            return result

    ring = SPSCRing(16)
    print(f"  Ring capacity: {ring.capacity}  mask: 0x{ring._mask:X}")

    # Basic operations
    print("\n  [Single operations]")
    for i in range(5):
        ring.enqueue(f"pkt_{i}")
    print(f"    Enqueued 5 pkts (count={ring.count()}, free={ring.free_count()})")
    for _ in range(3):
        ok, item = ring.dequeue()
        print(f"    Dequeue: {item}")

    # Burst
    print("\n  [Burst operations (critical for DPDK)]")
    n = ring.enqueue_burst([f"burst_{i}" for i in range(10)])
    print(f"    Enqueue burst of 10: {n} enqueued (count={ring.count()})")
    items = ring.dequeue_burst(8)
    print(f"    Dequeue burst of 8: got {len(items)}: {items[:3]}...")

    # Wrap-around
    print("\n  [Wrap-around (bitwise AND eliminates modulo)]")
    r2 = SPSCRing(4)
    for cycle in range(3):
        for i in range(4):
            r2.enqueue(cycle * 4 + i)
        items = r2.dequeue_burst(4)
        print(f"    Cycle {cycle}: {items}  "
              f"head_raw={r2._head} idx={r2._head & r2._mask}")

    # Performance
    print("\n  [Performance: single vs burst]")
    ITEMS = 100_000
    pr = SPSCRing(1024)
    start = time.perf_counter()
    for i in range(ITEMS):
        pr.enqueue(i)
        pr.dequeue()
    t_single = time.perf_counter() - start

    pr2 = SPSCRing(1024)
    buf = list(range(32))
    start = time.perf_counter()
    for _ in range(ITEMS // 32):
        pr2.enqueue_burst(buf)
        pr2.dequeue_burst(32)
    t_burst = time.perf_counter() - start

    print(f"    Single: {ITEMS/t_single/1e6:.2f} M ops/s")
    print(f"    Burst:  {ITEMS/t_burst/1e6:.2f} M ops/s  "
          f"({t_single/t_burst:.1f}x faster)")


# =============================================================================
# DEMO 3: Memory Pool Allocator (Simulating mbuf Pool)
# =============================================================================

def demo_3():
    """Pre-allocated fixed-size buffer pool modeled after DPDK rte_mempool."""
    print("\n  Simulating DPDK mbuf memory pool...\n")

    class MbufPool:
        MBUF_SIZE = 2112  # 64B header + 2048B data

        def __init__(self, name, n_elements, cache_size=32):
            self.name = name
            self.n_elements = n_elements
            self._memory = bytearray(n_elements * self.MBUF_SIZE)
            self._global_free = collections.deque(range(n_elements))
            self._core_caches = {}
            self._cache_size = cache_size
            self._hits = 0
            self._misses = 0

        def _cache(self):
            tid = threading.current_thread().ident
            if tid not in self._core_caches:
                self._core_caches[tid] = collections.deque()
            return self._core_caches[tid]

        def alloc(self):
            cache = self._cache()
            if cache:
                self._hits += 1
                return {"idx": cache.popleft(), "pool": self.name}
            self._misses += 1
            refill = min(self._cache_size, len(self._global_free))
            if refill == 0:
                return None
            for _ in range(refill):
                cache.append(self._global_free.popleft())
            return {"idx": cache.popleft(), "pool": self.name}

        def free(self, mbuf):
            cache = self._cache()
            if len(cache) < self._cache_size * 2:
                cache.append(mbuf["idx"])
            else:
                for _ in range(self._cache_size):
                    self._global_free.append(cache.pop())
                cache.append(mbuf["idx"])

        def alloc_bulk(self, count):
            return [m for _ in range(count) if (m := self.alloc()) is not None]

        def free_bulk(self, mbufs):
            for m in mbufs:
                self.free(m)

        def stats(self):
            avail = len(self._global_free) + sum(len(c) for c in self._core_caches.values())
            return {"total": self.n_elements, "available": avail,
                    "in_use": self.n_elements - avail,
                    "hit_rate": self._hits / max(1, self._hits + self._misses) * 100}

    pool = MbufPool("pktmbuf_pool", 256)
    print(f"  Pool: {pool.n_elements} mbufs x {pool.MBUF_SIZE}B = "
          f"{pool.n_elements * pool.MBUF_SIZE // 1024} KB")

    # Basic alloc/free
    mbuf = pool.alloc()
    print(f"  Alloc: idx={mbuf['idx']}")
    pool.free(mbuf)

    # Bulk
    mbufs = pool.alloc_bulk(64)
    s = pool.stats()
    print(f"  Bulk alloc 64: {s['in_use']} in use, {s['available']} avail")
    pool.free_bulk(mbufs)

    # Performance: pool vs malloc-per-packet
    print("\n  [Pool alloc vs malloc-per-packet]")
    N = 50_000
    start = time.perf_counter()
    for _ in range(N):
        _ = bytearray(2048)  # simulates kmalloc for sk_buff
    t_malloc = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(N):
        m = pool.alloc()
        if m:
            pool.free(m)
    t_pool = time.perf_counter() - start
    s = pool.stats()

    print(f"    malloc-per-pkt: {t_malloc*1e3:.1f}ms ({t_malloc/N*1e6:.2f} us/op)")
    print(f"    Pool alloc:     {t_pool*1e3:.1f}ms ({t_pool/N*1e6:.2f} us/op)")
    print(f"    Cache hit rate: {s['hit_rate']:.1f}%")
    print(f"    Key: pool has DETERMINISTIC latency (no GC/fragmentation)")


# =============================================================================
# DEMO 4: Poll Mode Driver Simulation (Busy-Poll vs Interrupt-Driven)
# =============================================================================

def demo_4():
    """Compare PMD busy-poll latency vs interrupt-driven latency.

    Uses time-stamped events to measure detection latency in both models.
    Due to Python GIL limitations, we simulate the timing model rather than
    running true concurrent threads.
    """
    print("\n  Simulating PMD (busy-poll) vs interrupt-driven latency...\n")

    NUM_PACKETS = 1000

    # --- Simulated PMD model ---
    # PMD polls every ~50ns (in real DPDK).  Packet arrives at random time
    # within the poll interval.  Average detection delay = poll_interval / 2.
    PMD_POLL_INTERVAL_NS = 50  # nanoseconds
    pmd_latencies = []
    for _ in range(NUM_PACKETS):
        # Packet arrives at random point in poll cycle
        detect_delay_ns = random.uniform(0, PMD_POLL_INTERVAL_NS)
        # Processing overhead (already in cache, no syscall)
        process_ns = random.gauss(100, 20)  # ~100ns to read descriptor
        pmd_latencies.append(max(0, detect_delay_ns + process_ns))

    # --- Simulated interrupt model ---
    # Interrupt coalescing: wait for timer or N packets.
    # Then: IRQ delivery + softirq + protocol stack + copy + syscall
    IRQ_COALESCE_US = 10  # typical coalescing timer
    int_latencies = []
    for _ in range(NUM_PACKETS):
        coalesce_delay_us = random.uniform(0, IRQ_COALESCE_US)
        irq_overhead_us = random.gauss(1.0, 0.3)    # interrupt delivery
        softirq_us = random.gauss(1.5, 0.5)          # NAPI processing
        protocol_us = random.gauss(1.0, 0.2)         # IP/UDP
        copy_us = random.gauss(0.5, 0.1)             # copy_to_user
        syscall_us = random.gauss(0.3, 0.05)          # recvmsg overhead
        total_us = (coalesce_delay_us + irq_overhead_us + softirq_us +
                    protocol_us + copy_us + syscall_us)
        int_latencies.append(max(0, total_us * 1000))  # convert to ns

    # Results
    print(f"  {'Model':<22} {'Avg':>8} {'p50':>8} {'p99':>8} {'p99.9':>8}")
    print("  " + "-" * 58)
    for label, lats in [("PMD (busy-poll)", pmd_latencies),
                        ("Interrupt-driven", int_latencies)]:
        s = sorted(lats)
        avg = statistics.mean(lats)
        p50 = s[len(s) // 2]
        p99 = s[int(len(s) * 0.99)]
        p999 = s[int(len(s) * 0.999)]
        unit = "ns"
        if avg > 1000:
            avg, p50, p99, p999 = avg/1000, p50/1000, p99/1000, p999/1000
            unit = "us"
        print(f"    {label:<20} {avg:>7.1f}{unit} {p50:>7.1f}{unit} "
              f"{p99:>7.1f}{unit} {p999:>7.1f}{unit}")

    speedup = statistics.mean(int_latencies) / statistics.mean(pmd_latencies)
    print(f"\n    PMD is ~{speedup:.0f}x lower latency than interrupt-driven")
    print(f"    PMD cost: 100% CPU on dedicated core (worth it for HFT)")
    print(f"    Interrupt cost: coalescing timer adds {IRQ_COALESCE_US/2:.0f}us avg delay")

    # Show jitter comparison
    pmd_std = statistics.stdev(pmd_latencies)
    int_std = statistics.stdev(int_latencies)
    print(f"\n    Jitter (stddev): PMD={pmd_std:.1f}ns  "
          f"Interrupt={int_std:.0f}ns ({int_std/pmd_std:.0f}x worse)")
    print(f"    PMD's deterministic latency is critical for HFT strategies")


# =============================================================================
# DEMO 5: Batch Processing Advantage
# =============================================================================

def demo_5():
    """Show throughput gain from batch processing (like rte_eth_rx_burst)."""
    print("\n  Demonstrating batch processing throughput advantage...\n")

    TOTAL = 200_000
    PKT_SIZE = 64  # minimum Ethernet frame

    packets = [bytes(random.getrandbits(8) for _ in range(PKT_SIZE))
               for _ in range(1024)]

    def process_pkt(pkt):
        """Parse header + checksum."""
        s = 0
        for i in range(0, len(pkt) - 1, 2):
            s += (pkt[i] << 8) | pkt[i + 1]
        return s & 0xFFFF

    # One-at-a-time with function call overhead per packet
    start = time.perf_counter()
    for i in range(TOTAL):
        process_pkt(packets[i & 1023])
    t_single = time.perf_counter() - start

    # Batch: process in bursts with inlined logic (amortized overhead)
    start = time.perf_counter()
    idx = 0
    while idx < TOTAL:
        # Simulate rte_eth_rx_burst: grab 32 packets
        burst = [packets[(idx + j) & 1023] for j in range(32)]
        for pkt in burst:
            s = 0
            for i in range(0, len(pkt) - 1, 2):
                s += (pkt[i] << 8) | pkt[i + 1]
        idx += 32
    t_batch = time.perf_counter() - start

    print(f"  {'Method':<30} {'Time(ms)':>9} {'Mpps':>7} {'Speedup':>8}")
    print("  " + "-" * 58)
    print(f"  {'One-at-a-time (func call)':<30} {t_single*1e3:>9.1f} "
          f"{TOTAL/t_single/1e6:>7.2f} {'1.00x':>8}")
    print(f"  {'Batch (32, inlined logic)':<30} {t_batch*1e3:>9.1f} "
          f"{TOTAL/t_batch/1e6:>7.2f} {t_single/t_batch:>7.2f}x")

    # Cache locality: sequential vs random access
    print("\n  [Cache locality: sequential vs random access]")
    data = [bytearray(os.urandom(256)) for _ in range(8192)]

    start = time.perf_counter()
    for i in range(len(data)):
        sum(data[i][:16])
    t_seq = time.perf_counter() - start

    indices = list(range(len(data)))
    random.shuffle(indices)
    start = time.perf_counter()
    for i in indices:
        sum(data[i][:16])
    t_rand = time.perf_counter() - start

    print(f"    Sequential (prefetch-friendly): {t_seq*1e6:.0f} us")
    print(f"    Random     (cache-hostile):      {t_rand*1e6:.0f} us")
    print(f"    Ratio: {t_rand/t_seq:.1f}x (shows prefetch/locality value)")
    print(f"\n  DPDK batch + prefetch: >10 Mpps/core vs ~1-2 Mpps kernel")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("     DAY 56: DPDK - DATA PLANE DEVELOPMENT KIT")
    print("=" * 70)

    print("\n[Demo 1: Kernel vs DPDK Latency Path Comparison]")
    demo_1()

    print("\n" + "-" * 70)
    print("[Demo 2: SPSC Lockless Ring Buffer (rte_ring)]")
    demo_2()

    print("\n" + "-" * 70)
    print("[Demo 3: Memory Pool Allocator (mbuf pool)]")
    demo_3()

    print("\n" + "-" * 70)
    print("[Demo 4: PMD (Busy-Poll) vs Interrupt-Driven]")
    demo_4()

    print("\n" + "-" * 70)
    print("[Demo 5: Batch Processing Throughput]")
    demo_5()

    print("\n" + "=" * 70)
    print("  KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
  1. DPDK bypasses the kernel entirely: NIC DMAs to userspace hugepage
     mbufs.  No interrupts, no syscalls, no copies.  <1 us vs ~10 us.

  2. PMDs burn 100% CPU on a dedicated core -- eliminates interrupt
     latency AND jitter.  One core ~$50/yr; one us can cost millions.

  3. Hugepages: 2 MB pages reduce TLB entries from 262K to 512 for 1 GB.
     Physically contiguous for NIC DMA.  Mandatory for DPDK.

  4. mbuf pools: pre-allocated at startup, O(1) per-core cache alloc,
     no locks, no malloc on hot path.  Deterministic latency.

  5. rte_ring: lockless FIFO, power-of-2 AND trick, SP/SC needs no
     atomics.  Backbone of all DPDK inter-core communication.

  6. Batch processing (rx_burst of 32): amortizes overhead, enables
     prefetch.  >10 Mpps/core vs ~1-2 Mpps kernel path.

  7. Real deployments: DPDK for hot path, OpenOnload for warm paths.
     Mellanox ConnectX-6, 64 GB hugepages, isolated cores.
""")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - DPDK Programmer's Guide, "Poll Mode Driver" — the PMD design: burst
#   RX/TX, per-lcore queues, and lockless descriptor access.
#   https://doc.dpdk.org/guides-24.03/prog_guide/poll_mode_drv.html
# - DPDK Programmer's Guide, "Mempool Library" — hugepage-backed, per-core
#   cached buffer pools that feed the mbuf allocator on the hot path.
#   https://doc.dpdk.org/guides/prog_guide/mempool_lib.html
# =============================================================================
