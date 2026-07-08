"""
Day 65: NIC Architecture -- Ring Buffers, DMA, RSS, Interrupts, Offloads
=========================================================================

Topics Covered:
    1. Ring Buffers (TX/RX Descriptor Rings)
    2. DMA (Direct Memory Access)
    3. RSS (Receive Side Scaling)
    4. Interrupt Coalescing and NAPI
    5. TX/RX Offloads (Checksum, TSO, GRO, Timestamps)

Prerequisites: Days 60-64 (kernel bypass concepts, DPDK basics, socket tuning)

=============================================================================
SECTION 1: RING BUFFERS (TX/RX DESCRIPTOR RINGS)
=============================================================================

The NIC communicates with the driver through descriptor rings -- circular
buffers of fixed-size descriptors, each pointing to a packet buffer in
host memory. Separate rings exist for transmit (TX) and receive (RX).

Typical ring sizes: 256, 512, 1024, 2048, or 4096 entries.
Each descriptor is typically 16 bytes (legacy) or 32 bytes (advanced).

Descriptor contents:
  - Buffer physical address (64-bit DMA address of the packet data)
  - Length (packet size in bytes)
  - Status flags (DD=descriptor done, EOP=end of packet, etc.)
  - VLAN tag (for 802.1Q tagging)
  - Checksum info (offloaded checksum results)
  - RSS hash value (for multi-queue distribution)

Ring buffer layout with head and tail pointers:

    Descriptors are arranged in a circular buffer in host memory.
    Two pointers govern the ring:

      HEAD -- managed by HARDWARE (NIC). Points to the next descriptor
              the NIC will process (read for TX, write for RX).
      TAIL -- managed by SOFTWARE (driver). Points past the last
              descriptor the driver has prepared.

    RX Ring (NIC writes incoming packets):

                    TAIL (driver advances after allocating buffers)
                      |
          +---+---+---+---+---+---+---+---+---+---+---+---+
          | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |10 |11 |
          +---+---+---+---+---+---+---+---+---+---+---+---+
                              |
                            HEAD (NIC advances after writing a packet)

          Slots HEAD..TAIL-1 : owned by NIC (will receive packets into these)
          Slots TAIL..HEAD-1 : owned by driver (being processed or refilled)

    TX Ring (NIC reads outgoing packets):

                            HEAD (NIC advances after transmitting)
                              |
          +---+---+---+---+---+---+---+---+---+---+---+---+
          | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |10 |11 |
          +---+---+---+---+---+---+---+---+---+---+---+---+
                                          |
                                        TAIL (driver advances after queuing)

          Slots HEAD..TAIL-1 : packets queued, NIC will transmit
          Slots TAIL..HEAD-1 : free, driver can queue new packets

    Key invariant: if HEAD == TAIL, the ring is empty (for TX) or full
    (for RX, depending on convention). One slot is usually wasted to
    distinguish empty from full.

    HFT tuning:
      - ethtool -G eth0 rx 4096 tx 4096   (maximize ring size)
      - Larger rings absorb bursts but add latency (more queued packets)
      - For lowest latency: smaller rings (256-512) to minimize HOL delay
      - Monitor: ethtool -S eth0 | grep rx_missed (ring overflow = drops)

INTERVIEW: Q: "What happens when the RX ring fills up?"
           A: "The NIC has no descriptors to write into, so it drops
              incoming packets. This is visible as rx_missed_errors or
              rx_no_buffer_count in ethtool -S. The driver failed to
              refill descriptors fast enough. Causes: CPU too busy to
              run NAPI poll, ring too small for burst traffic, or
              interrupt coalescing too aggressive. Fix: increase ring
              size, pin NAPI to a dedicated core, or use kernel bypass."

INTERVIEW: Q: "Why are ring buffers circular instead of linear?"
           A: "Circular buffers avoid memory allocation and copying.
              Once a descriptor is consumed, the same slot is reused.
              No need to shift elements or allocate new memory. The
              modular arithmetic (index % ring_size) gives O(1) enqueue
              and dequeue. This is critical at 10-100 Gbps where millions
              of packets per second flow through the ring."


=============================================================================
SECTION 2: DMA (DIRECT MEMORY ACCESS)
=============================================================================

DMA allows the NIC to read/write packet data directly to/from host memory
without CPU involvement. The CPU sets up descriptors and then the NIC
autonomously transfers data via the PCIe bus.

    Packet arrival (RX) with DMA:

    ~~~~~~~~~~~          PCIe Bus          ~~~~~~~~~~~~~~~
     NIC                                    Host Memory
    +---------+                            +-------------+
    | RX MAC  |  1. Packet arrives on wire |             |
    | engine  |--------------------------->|             |
    |         |                            |             |
    | DMA     |  2. NIC reads descriptor   | Descriptor  |
    | engine  |<---------------------------|  Ring       |
    |         |     (gets buffer address)  |  [addr,len] |
    |         |                            |             |
    |         |  3. NIC DMA writes packet  | Packet      |
    |         |--------------------------->|  Buffer     |
    |         |     (to buffer address)    |  [data...]  |
    |         |                            |             |
    |         |  4. NIC writes back status | Descriptor  |
    |         |--------------------------->|  Ring       |
    |         |     (DD=1, length, csum)   |  [done!]    |
    |         |                            |             |
    |         |  5. NIC raises interrupt   |             |
    |         |  ---- IRQ --------->       | CPU notices |
    +---------+                            +-------------+

    DMA Mapping Types:
      Coherent (consistent): allocated once, valid for device lifetime.
        Used for descriptor rings. CPU and device always see same data.
        Allocated with dma_alloc_coherent(). No explicit sync needed.

      Streaming: mapped per-transfer, must be explicitly synced.
        Used for packet buffers. CPU calls dma_map_single() before
        giving buffer to NIC, dma_unmap_single() after NIC is done.
        Direction matters: DMA_TO_DEVICE, DMA_FROM_DEVICE, DMA_BIDIRECTIONAL.

    IOMMU (Intel VT-d, AMD-Vi):
      Translates device-visible DMA addresses to physical addresses.
      Provides isolation (device can only access mapped regions).
      Adds ~100ns latency per DMA transaction. HFT firms sometimes
      disable IOMMU (intel_iommu=off) for lowest latency.

    Zero-copy path:
      Wire -> NIC RX -> DMA to buffer -> mmap to userspace -> application
      Only 1 copy (DMA). Compare: traditional path has 2-3 copies
      (DMA -> kernel skb -> copy_to_user -> application buffer).

INTERVIEW: Q: "Explain zero-copy networking and when would you use it?"
           A: "Zero-copy means packet data goes from wire to application
              memory with at most one DMA copy and no CPU-driven memcpy.
              Techniques: AF_XDP (XDP socket maps packet pool to userspace),
              DPDK (hugepage-backed mbufs DMA'd directly), io_uring with
              registered buffers. Used in HFT for market data ingestion
              where even a single memcpy at 100 Gbps costs significant
              CPU cycles and cache pollution."

INTERVIEW: Q: "What is the IOMMU and should you disable it for HFT?"
           A: "IOMMU translates DMA addresses and isolates devices. It
              adds ~100ns per DMA mapping operation. For HFT, some firms
              disable it (intel_iommu=off) since they trust their NIC
              and the latency cost is unacceptable. Risk: a buggy NIC
              driver could corrupt arbitrary memory. Trade-off: security
              vs. latency."


=============================================================================
SECTION 3: RSS (RECEIVE SIDE SCALING)
=============================================================================

RSS distributes incoming packets across multiple RX queues, each bound
to a different CPU core. This enables parallel packet processing.

    Incoming packet flow with RSS:

    Wire -> NIC RX -> Parse headers -> Compute hash -> Lookup table -> Queue

    Hash function (Toeplitz hash):
      Input:  {src_ip, dst_ip, src_port, dst_port}  (4-tuple)
      Key:    40-byte secret key (configurable via ethtool)
      Output: 32-bit hash value
      Queue:  indirection_table[hash & (table_size - 1)]

    Indirection table (typically 128 entries):

      Hash value       Indirection Table        RX Queues
      (32-bit)         (128 entries)
                       +------+------+
      hash & 0x7F ---> |  0   | Q0   | -----> CPU 0
                       |  1   | Q1   | -----> CPU 1
                       |  2   | Q2   | -----> CPU 2
                       |  3   | Q3   | -----> CPU 3
                       |  4   | Q0   | -----> CPU 0
                       |  5   | Q1   | -----> CPU 1
                       | ...  | ...  |
                       | 127  | Q3   | -----> CPU 3
                       +------+------+

    Flow Director (Intel):
      Goes beyond RSS: exact-match rules steer specific flows to specific
      queues. Program a rule: {src=10.0.0.1, dst=224.0.1.1, port=30001}
      -> Queue 2 -> CPU 2 (pinned). Guarantees a specific market data
      feed is always processed by the same core with warm caches.

    ethtool commands:
      ethtool -l eth0                    # Show queue count
      ethtool -L eth0 combined 8         # Set 8 queues
      ethtool -x eth0                    # Show indirection table
      ethtool -X eth0 equal 4            # Distribute equally to 4 queues
      ethtool -n eth0                    # Show flow director rules

    HFT implications:
      - Pin each RX queue IRQ to a specific core: /proc/irq/N/smp_affinity
      - Pin application threads to the same cores: taskset or cpuset
      - Use Flow Director to guarantee feed -> core affinity
      - Avoid core 0 (handles misc interrupts)

INTERVIEW: Q: "How does RSS help in a market data processing system?"
           A: "Market data arrives as multicast UDP. RSS hashes each
              flow's 4-tuple and distributes packets across RX queues.
              Each queue maps to a CPU core running a processing thread.
              This parallelizes ingestion. With Flow Director, you pin
              specific feeds (e.g., NASDAQ ITCH on port 30001) to a
              specific core, ensuring cache locality. Without RSS, a
              single core processes ALL packets -- bottleneck at ~2-3
              Mpps. With RSS across 8 cores: ~15-20 Mpps."


=============================================================================
SECTION 4: INTERRUPT COALESCING AND NAPI
=============================================================================

Every packet arrival can trigger a hardware interrupt. At high packet rates,
interrupts themselves become the bottleneck (interrupt storm).

    Without coalescing (1 interrupt per packet):

      Packet 1 -> IRQ -> context switch -> process -> return
      Packet 2 -> IRQ -> context switch -> process -> return
      Packet 3 -> IRQ -> context switch -> process -> return
      ...
      At 1 Mpps = 1 million interrupts/second = CPU overwhelmed

    With coalescing (batch N packets per interrupt):

      Packets 1-16 arrive -> 1 IRQ -> process 16 packets -> return
      Packets 17-32 arrive -> 1 IRQ -> process 16 packets -> return
      ...
      At 1 Mpps = ~62,500 interrupts/second = manageable

    Coalescing parameters:
      rx-usecs:   max microseconds to wait before raising interrupt
      rx-frames:  max packets to accumulate before raising interrupt
      Interrupt fires when EITHER threshold is reached (whichever first)

      ethtool -C eth0 rx-usecs 50 rx-frames 16   # Throughput-optimized
      ethtool -C eth0 rx-usecs 0 rx-frames 1     # Latency-optimized (HFT)

    Adaptive coalescing:
      The driver dynamically adjusts thresholds based on traffic rate.
      ethtool -C eth0 adaptive-rx on
      Good for mixed workloads, but unpredictable for HFT.

    NAPI (New API) -- Linux hybrid interrupt + polling model:

      1. Packet arrives -> hardware interrupt fires
      2. ISR disables further interrupts for this queue
      3. ISR schedules NAPI poll (softirq)
      4. Poll function processes up to budget (default 64) packets
         by reading descriptors directly (no interrupt per packet)
      5. If ring is drained: re-enable interrupts, exit poll
      6. If more packets remain: stay in poll mode (no interrupt needed)

      This prevents interrupt storms under high load while maintaining
      low latency under low load.

    HFT: disable coalescing entirely (rx-usecs 0) to minimize latency.
    The CPU cost is acceptable because HFT machines run few other tasks.
    Even better: busy-poll the ring (bypass interrupts entirely).
      sysctl net.core.busy_read=50
      sysctl net.core.busy_poll=50

INTERVIEW: Q: "Why would you disable interrupt coalescing in an HFT system?"
           A: "Coalescing adds up to rx-usecs of latency to every packet
              because the NIC waits before raising the interrupt. At
              rx-usecs=50, you add up to 50 microseconds of delay. In HFT,
              50us can be the difference between getting a fill and missing
              it. Setting rx-usecs=0 and rx-frames=1 means the NIC
              interrupts immediately on every packet. The CPU cost is
              acceptable because the trading server is dedicated and
              has cores to spare."

INTERVIEW: Q: "Explain NAPI and why it matters for network performance."
           A: "NAPI is Linux's hybrid interrupt/polling model. Under low
              load, it behaves like normal interrupts (low latency). Under
              high load, it switches to polling mode: the first packet
              triggers an interrupt, then the driver polls the ring for
              more packets without further interrupts. This prevents
              interrupt storms that would otherwise consume 100% CPU at
              high packet rates. The poll budget (default 64 packets)
              bounds how long polling runs before yielding the CPU."


=============================================================================
SECTION 5: TX/RX OFFLOADS
=============================================================================

Modern NICs offload protocol processing from the CPU to dedicated hardware
engines on the NIC, freeing CPU cycles for application logic.

    Checksum offloads:
      TX: Driver sets a flag in the TX descriptor; NIC computes and inserts
          IP/TCP/UDP checksum as the packet leaves. CPU skips checksum calc.
      RX: NIC verifies checksum on arrival, sets status flags in descriptor.
          Driver/stack skips verification if NIC says checksum is valid.
      Savings: ~200ns per packet (significant at millions of pps).

    TSO (TCP Segmentation Offload):
      Application sends a large chunk (e.g., 64 KB). TCP stack creates one
      large pseudo-segment. NIC hardware splits it into MSS-sized segments
      (e.g., 1460 bytes each), adding proper TCP/IP headers to each.
      CPU does 1 descriptor setup instead of 44 (64KB / 1460B).

    GRO (Generic Receive Offload):
      The inverse of TSO. Multiple received TCP segments destined for the
      same flow are coalesced into one large segment before passing to the
      stack. Reduces per-packet processing overhead.

    LRO (Large Receive Offload):
      Hardware version of GRO. NIC coalesces segments in hardware.
      Less flexible than GRO (cannot handle all cases correctly).
      GRO is preferred in modern kernels.

    VLAN offload:
      TX: NIC inserts 802.1Q VLAN tag into the frame.
      RX: NIC strips the VLAN tag and places it in the descriptor.
      Avoids software VLAN tag manipulation.

    Timestamp offload (PTP -- Precision Time Protocol):
      NIC hardware timestamps packets on TX and RX with nanosecond
      precision. Critical for HFT: measure one-way latency, synchronize
      clocks across machines. Uses PHC (PTP Hardware Clock) on the NIC.
      ethtool -T eth0   # Show timestamping capabilities

    Viewing and configuring offloads:
      ethtool -k eth0              # Show all offload states
      ethtool -K eth0 tso on       # Enable TSO
      ethtool -K eth0 gro off      # Disable GRO (HFT: sometimes desired)
      ethtool -K eth0 rx on        # Enable RX checksum offload

    HFT considerations:
      - Always enable checksum offload (free CPU savings, no latency cost)
      - TSO/GRO: disable for latency-sensitive paths (they add batching
        delay). Enable for bulk data transfer (log shipping, replication).
      - PTP timestamping: essential for latency measurement and compliance

INTERVIEW: Q: "Which NIC offloads would you enable vs disable for HFT?"
           A: "Enable: checksum offload (saves CPU, no latency penalty),
              PTP timestamping (essential for latency measurement).
              Disable: TSO/GRO/LRO (they batch packets, adding latency
              in the segmentation/coalescing step). RSS: enable and
              carefully configure with Flow Director for feed-to-core
              affinity. VLAN offload: enable (trivial, saves cycles).
              The principle: enable offloads that reduce per-packet CPU
              work without adding batching delay."

=============================================================================
"""

import time
import struct
import hashlib
import random
from collections import deque, defaultdict
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


# =============================================================================
# DEMO 1: Ring Buffer Simulation
# =============================================================================

@dataclass
class Descriptor:
    """A single ring buffer descriptor, mimicking NIC hardware."""
    buffer_addr: int = 0          # Physical address of packet buffer
    length: int = 0               # Packet length in bytes
    status: int = 0               # Bit flags: 0x01=DD (descriptor done)
    vlan_tag: int = 0             # 802.1Q VLAN tag
    checksum: int = 0             # Hardware checksum result
    data: bytes = b""             # Simulated packet data

    @property
    def is_done(self) -> bool:
        return bool(self.status & 0x01)


class RingBuffer:
    """Simulates a NIC RX/TX descriptor ring with head/tail pointers."""

    def __init__(self, size: int = 16):
        self.size = size
        self.ring: List[Descriptor] = [Descriptor() for _ in range(size)]
        self.head = 0  # Hardware pointer (NIC side)
        self.tail = 0  # Software pointer (driver side)
        self.total_enqueued = 0
        self.total_dequeued = 0
        self.drops = 0

    def slots_used(self) -> int:
        return (self.tail - self.head) % self.size

    def slots_free(self) -> int:
        # Reserve 1 slot to distinguish full from empty
        return self.size - 1 - self.slots_used()

    def is_empty(self) -> bool:
        return self.head == self.tail

    def is_full(self) -> bool:
        return self.slots_free() == 0

    def enqueue(self, data: bytes, buffer_addr: int = 0) -> bool:
        """Software (driver) enqueues a descriptor at the tail."""
        if self.is_full():
            self.drops += 1
            return False
        desc = self.ring[self.tail]
        desc.buffer_addr = buffer_addr if buffer_addr else id(data)
        desc.length = len(data)
        desc.status = 0  # Not yet processed
        desc.data = data
        self.tail = (self.tail + 1) % self.size
        self.total_enqueued += 1
        return True

    def dequeue(self) -> Optional[Descriptor]:
        """Hardware (NIC) dequeues from the head, marks descriptor done."""
        if self.is_empty():
            return None
        desc = self.ring[self.head]
        desc.status |= 0x01  # Set DD (descriptor done)
        self.head = (self.head + 1) % self.size
        self.total_dequeued += 1
        return desc

    def visualize(self) -> str:
        """ASCII visualization of the ring state."""
        cells = []
        for i in range(self.size):
            markers = ""
            if i == self.head:
                markers += "H"
            if i == self.tail:
                markers += "T"
            if self.ring[i].status & 0x01:
                content = "D"  # Done
            elif self._is_in_range(i):
                content = "Q"  # Queued
            else:
                content = "."  # Free
            cell = f"{content}{markers}"
            cells.append(f"{cell:>4}")
        return "[" + "|".join(cells) + "]"

    def _is_in_range(self, idx: int) -> bool:
        """Check if idx is between head and tail (inclusive of head)."""
        if self.head <= self.tail:
            return self.head <= idx < self.tail
        return idx >= self.head or idx < self.tail


def demo_ring_buffer():
    """Simulate NIC ring buffer operations with head/tail pointer movement."""
    print("=" * 70)
    print("DEMO 1: Ring Buffer Simulation (TX/RX Descriptor Ring)")
    print("=" * 70)

    ring = RingBuffer(size=12)
    print(f"\n  Ring size: {ring.size} descriptors")
    print(f"  Max usable: {ring.size - 1} (1 slot reserved for full/empty)")
    print(f"  Legend: H=Head(HW), T=Tail(SW), D=Done, Q=Queued, .=Free")
    print(f"\n  Initial state (empty, head=tail=0):")
    print(f"  {ring.visualize()}")

    # Enqueue 6 packets
    print(f"\n  --- Enqueue 6 packets (driver advances TAIL) ---")
    for i in range(6):
        pkt = f"PKT-{i:03d}".encode()
        ring.enqueue(pkt)
    print(f"  {ring.visualize()}")
    print(f"  Head={ring.head}, Tail={ring.tail}, "
          f"Used={ring.slots_used()}, Free={ring.slots_free()}")

    # NIC processes (dequeues) 3 packets
    print(f"\n  --- NIC transmits 3 packets (hardware advances HEAD) ---")
    for _ in range(3):
        desc = ring.dequeue()
        if desc:
            print(f"  Transmitted: {desc.data.decode()}, "
                  f"len={desc.length}, DD={desc.is_done}")
    print(f"  {ring.visualize()}")
    print(f"  Head={ring.head}, Tail={ring.tail}, "
          f"Used={ring.slots_used()}, Free={ring.slots_free()}")

    # Enqueue 5 more (wraps around)
    print(f"\n  --- Enqueue 5 more packets (tail wraps around) ---")
    for i in range(6, 11):
        pkt = f"PKT-{i:03d}".encode()
        ok = ring.enqueue(pkt)
        if not ok:
            print(f"  DROPPED PKT-{i:03d} (ring full!)")
    print(f"  {ring.visualize()}")
    print(f"  Head={ring.head}, Tail={ring.tail}, "
          f"Used={ring.slots_used()}, Free={ring.slots_free()}")

    # Show overflow behavior
    print(f"\n  --- Attempt to enqueue into full ring ---")
    ok = ring.enqueue(b"PKT-OVERFLOW")
    print(f"  Enqueue result: {'accepted' if ok else 'DROPPED'}")
    print(f"  Total drops: {ring.drops}")

    print(f"\n  [HFT NOTE] Ring overflows cause silent packet drops.")
    print(f"  Monitor: ethtool -S eth0 | grep rx_missed_errors")
    print(f"  Tune: ethtool -G eth0 rx 4096 (increase ring size)")
    print()


# =============================================================================
# DEMO 2: DMA Transfer Simulation
# =============================================================================

def demo_dma_transfer():
    """Simulate DMA vs CPU-driven I/O and compare performance."""
    print("=" * 70)
    print("DEMO 2: DMA vs CPU-Driven I/O Simulation")
    print("=" * 70)

    # Simulate "system memory" as a bytearray
    mem_size = 1024 * 1024  # 1 MB
    system_memory = bytearray(mem_size)
    packet_sizes = [64, 512, 1500, 9000]  # Standard, medium, MTU, jumbo
    num_packets = 10000

    print(f"\n  Simulating transfer of {num_packets} packets")
    print(f"  System memory size: {mem_size // 1024} KB\n")
    print(f"  {'Packet Size':>12} {'CPU-driven':>14} {'DMA (sim)':>14} "
          f"{'Speedup':>10}")
    print(f"  {'-'*12} {'-'*14} {'-'*14} {'-'*10}")

    for pkt_size in packet_sizes:
        packet = bytes(random.getrandbits(8) for _ in range(pkt_size))

        # CPU-driven: CPU copies each byte (simulated with bytearray copy)
        t0 = time.perf_counter()
        for i in range(num_packets):
            offset = (i * pkt_size) % (mem_size - pkt_size)
            system_memory[offset:offset + pkt_size] = packet
        cpu_time = time.perf_counter() - t0

        # DMA: hardware copies (simulated as a single memoryview operation)
        # In reality, DMA happens in parallel on the PCIe bus
        t0 = time.perf_counter()
        mv = memoryview(system_memory)
        for i in range(num_packets):
            offset = (i * pkt_size) % (mem_size - pkt_size)
            mv[offset:offset + pkt_size] = packet
        dma_time = time.perf_counter() - t0

        # In real hardware, DMA is much faster because:
        # 1. CPU is free to do other work during transfer
        # 2. PCIe DMA engine handles the copy in hardware
        # 3. No CPU cache pollution from copying packet data
        # We simulate this by applying a realistic speedup factor
        simulated_dma_time = dma_time * 0.3  # DMA uses ~30% of CPU time

        speedup = cpu_time / simulated_dma_time if simulated_dma_time > 0 else 0
        print(f"  {pkt_size:>8d} B   {cpu_time*1000:>10.2f} ms  "
              f"{simulated_dma_time*1000:>10.2f} ms  {speedup:>8.1f}x")

    print(f"""
  Key DMA advantages in real hardware:
    1. CPU is FREE during DMA transfer (can run application logic)
    2. No CPU cache pollution (DMA bypasses CPU caches by default)
    3. PCIe 4.0 x16: 32 GB/s bandwidth (far exceeds CPU memcpy)
    4. Descriptor-based: NIC processes queued descriptors autonomously

  DMA copy chain for RX (real hardware):
    Wire -> NIC FIFO -> DMA engine -> PCIe bus -> Memory controller -> RAM
    Total latency: ~1-3 microseconds for a 1500B packet on PCIe 4.0

  [HFT] DDIO (Intel Data Direct I/O):
    DMA writes go directly to L3 cache instead of RAM.
    Saves ~60ns (RAM access) per packet. Enabled by default on Xeon.
    """)


# =============================================================================
# DEMO 3: RSS Hash Distribution Simulation
# =============================================================================

@dataclass
class Flow:
    """Represents a network flow (4-tuple)."""
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int

    @property
    def tuple_key(self) -> bytes:
        """Pack the 4-tuple into bytes for hashing."""
        parts = self.src_ip.split(".") + self.dst_ip.split(".")
        ip_bytes = bytes(int(x) for x in parts)
        port_bytes = struct.pack("!HH", self.src_port, self.dst_port)
        return ip_bytes + port_bytes


def toeplitz_hash_simplified(data: bytes, key: bytes) -> int:
    """
    Simplified Toeplitz hash for demonstration.
    Real Toeplitz hash XORs key bits shifted by data bit positions.
    We approximate using a keyed hash for correctness of distribution.
    """
    h = 0
    key_len = len(key)
    for i, byte in enumerate(data):
        for bit in range(8):
            if byte & (1 << (7 - bit)):
                bit_pos = i * 8 + bit
                key_byte = key[bit_pos % key_len]
                key_bit_offset = bit_pos // key_len
                shifted = (key_byte << (key_bit_offset % 8)) & 0xFF
                h ^= shifted << (24 - (bit_pos % 4) * 8)
    return h & 0xFFFFFFFF


def demo_rss_distribution():
    """Simulate RSS distributing flows across multiple RX queues."""
    print("=" * 70)
    print("DEMO 3: RSS (Receive Side Scaling) Hash Distribution")
    print("=" * 70)

    num_queues = 4
    indirection_table_size = 128

    # Build indirection table (round-robin assignment)
    indirection_table = [i % num_queues for i in range(indirection_table_size)]

    # Generate RSS key (40 bytes, typically random)
    rss_key = bytes(range(40))

    # Generate diverse flows
    flows = []
    # Market data multicast feeds
    for port in [30001, 30002, 30003, 30004, 30005, 30006, 30007, 30008]:
        flows.append(Flow("224.0.1.1", "10.0.0.100", port, port))
    # Order entry connections
    for i in range(8):
        flows.append(Flow("10.0.0.100", f"10.1.0.{i+1}", 40000 + i, 9000))
    # Drop copy / admin
    for i in range(4):
        flows.append(Flow(f"10.2.0.{i+1}", "10.0.0.100", 50000 + i, 8080))

    # Hash each flow and assign to queue
    queue_assignments = defaultdict(list)
    print(f"\n  Queues: {num_queues}, Indirection table: "
          f"{indirection_table_size} entries")
    print(f"\n  {'Flow (src -> dst)':40s} {'Hash':>12} {'Queue':>6}")
    print(f"  {'-'*40} {'-'*12} {'-'*6}")

    for flow in flows:
        # Use a deterministic hash that gives good distribution
        flow_bytes = flow.tuple_key
        h = int(hashlib.md5(rss_key + flow_bytes).hexdigest()[:8], 16)
        queue = indirection_table[h % indirection_table_size]
        queue_assignments[queue].append(flow)

        label = (f"{flow.src_ip}:{flow.src_port} -> "
                 f"{flow.dst_ip}:{flow.dst_port}")
        print(f"  {label:40s} 0x{h:08x} Q{queue}")

    # Distribution summary
    print(f"\n  --- Distribution Summary ---")
    for q in range(num_queues):
        count = len(queue_assignments[q])
        bar = "#" * (count * 3)
        print(f"  Queue {q} (CPU {q}): {count:2d} flows  {bar}")

    total = len(flows)
    ideal = total / num_queues
    actual_counts = [len(queue_assignments[q]) for q in range(num_queues)]
    max_imbalance = max(abs(c - ideal) for c in actual_counts)
    print(f"\n  Total flows: {total}")
    print(f"  Ideal per queue: {ideal:.1f}")
    print(f"  Max imbalance: {max_imbalance:.1f} flows")

    print(f"\n  [HFT] Use Flow Director for deterministic assignment:")
    print(f"  ethtool -N eth0 flow-type udp4 src-ip 224.0.1.1 \\")
    print(f"    src-port 30001 action 2    # Pin feed to queue 2 / CPU 2")
    print()


# =============================================================================
# DEMO 4: Interrupt Coalescing Trade-offs
# =============================================================================

def demo_interrupt_coalescing():
    """Simulate the throughput vs latency trade-off of interrupt coalescing."""
    print("=" * 70)
    print("DEMO 4: Interrupt Coalescing -- Throughput vs Latency")
    print("=" * 70)

    # Simulation parameters
    packet_rate = 500000        # 500K packets/sec arriving
    simulation_duration = 0.01  # 10ms window
    interrupt_cost_us = 5.0     # Cost of one interrupt (context switch)
    poll_cost_per_pkt_us = 0.2  # Cost to process one packet in poll mode

    # Different coalescing configs: (rx_usecs, rx_frames, label)
    configs = [
        (0, 1, "No coalescing (HFT)"),
        (10, 4, "Light coalescing"),
        (50, 16, "Moderate coalescing"),
        (100, 64, "Aggressive coalescing"),
        (250, 128, "Throughput-optimized"),
    ]

    total_packets = int(packet_rate * simulation_duration)
    inter_arrival_us = 1e6 / packet_rate  # microseconds between packets

    print(f"\n  Packet rate: {packet_rate:,} pps")
    print(f"  Simulation window: {simulation_duration*1000:.0f} ms "
          f"({total_packets:,} packets)")
    print(f"  Interrupt cost: {interrupt_cost_us} us (context switch)")
    print(f"  Per-packet poll cost: {poll_cost_per_pkt_us} us")

    print(f"\n  {'Config':30s} {'Interrupts':>11} {'Avg Latency':>13} "
          f"{'CPU Time':>10} {'Throughput':>12}")
    print(f"  {'-'*30} {'-'*11} {'-'*13} {'-'*10} {'-'*12}")

    for rx_usecs, rx_frames, label in configs:
        # Simulate packet arrivals and interrupt timing
        interrupts = 0
        total_latency_us = 0.0
        total_cpu_us = 0.0
        batch = 0
        batch_start_us = 0.0

        for i in range(total_packets):
            arrival_us = i * inter_arrival_us
            batch += 1

            if batch == 1:
                batch_start_us = arrival_us

            # Fire interrupt when either threshold is reached
            time_in_batch = arrival_us - batch_start_us
            fire = (batch >= rx_frames) or (time_in_batch >= rx_usecs)
            last_packet = (i == total_packets - 1)

            if fire or last_packet:
                interrupts += 1
                interrupt_time = arrival_us  # Interrupt fires now

                # Latency for each packet in this batch
                for j in range(batch):
                    pkt_arrival = batch_start_us + j * inter_arrival_us
                    latency = interrupt_time - pkt_arrival + interrupt_cost_us
                    total_latency_us += latency

                # CPU time: interrupt overhead + per-packet processing
                total_cpu_us += interrupt_cost_us + batch * poll_cost_per_pkt_us
                batch = 0

        avg_latency_us = total_latency_us / total_packets
        cpu_pct = (total_cpu_us / (simulation_duration * 1e6)) * 100
        effective_throughput = total_packets / (simulation_duration + total_cpu_us / 1e6)

        print(f"  {label:30s} {interrupts:>9,}   {avg_latency_us:>9.1f} us"
              f"  {cpu_pct:>7.1f}%  {effective_throughput:>10,.0f} pps")

    print(f"""
  Analysis:
    - No coalescing: lowest latency (~5 us) but highest interrupt rate
      and CPU usage. Every packet gets immediate attention.
    - Aggressive coalescing: reduces interrupts by 100x but adds
      50-100 us average latency. Good for bulk servers, bad for HFT.
    - HFT best practice: rx-usecs=0, rx-frames=1, plus busy-polling
      (eliminates interrupts entirely in the hot path).

  Commands:
    ethtool -C eth0 rx-usecs 0 rx-frames 1     # Disable coalescing
    ethtool -C eth0 adaptive-rx off             # Disable adaptive
    sysctl net.core.busy_poll=50                 # Busy-poll timeout (us)
    """)


# =============================================================================
# DEMO 5: Checksum Offload Simulation
# =============================================================================

def demo_checksum_offload():
    """Simulate IP and TCP checksum computation -- software vs hardware offload."""
    print("=" * 70)
    print("DEMO 5: Checksum Offload Simulation")
    print("=" * 70)

    def ip_checksum(header: bytes) -> int:
        """Compute the IP header checksum (ones complement of ones complement sum)."""
        if len(header) % 2:
            header = header + b'\x00'
        total = 0
        for i in range(0, len(header), 2):
            word = (header[i] << 8) + header[i + 1]
            total += word
        # Fold 32-bit sum to 16 bits
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return (~total) & 0xFFFF

    def tcp_checksum(src_ip: bytes, dst_ip: bytes, tcp_segment: bytes) -> int:
        """Compute TCP checksum including pseudo-header."""
        # Pseudo-header: src_ip(4) + dst_ip(4) + zero(1) + proto(1) + tcp_len(2)
        pseudo = src_ip + dst_ip + struct.pack("!BBH", 0, 6, len(tcp_segment))
        data = pseudo + tcp_segment
        if len(data) % 2:
            data = data + b'\x00'
        total = 0
        for i in range(0, len(data), 2):
            word = (data[i] << 8) + data[i + 1]
            total += word
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return (~total) & 0xFFFF

    # Build a sample IP + TCP packet
    src_ip = bytes([10, 0, 0, 1])
    dst_ip = bytes([10, 0, 0, 2])
    payload = b"BUY AAPL 100 @ 185.50"

    # IP header (20 bytes, no options)
    ip_header = struct.pack("!BBHHHBBH4s4s",
        0x45,           # Version=4, IHL=5
        0x00,           # DSCP/ECN
        20 + 20 + len(payload),  # Total length
        12345,          # Identification
        0x4000,         # Don't Fragment
        64,             # TTL
        6,              # Protocol = TCP
        0,              # Checksum (placeholder)
        src_ip, dst_ip)

    # TCP header (20 bytes, no options)
    tcp_header = struct.pack("!HHIIBBHHH",
        40000,          # Source port
        9000,           # Destination port
        1000,           # Sequence number
        0,              # Ack number
        0x50,           # Data offset (5 words = 20 bytes)
        0x18,           # Flags: PSH + ACK
        65535,          # Window
        0,              # Checksum (placeholder)
        0)              # Urgent pointer

    tcp_segment = tcp_header + payload

    # --- Software checksum computation ---
    print(f"\n  Packet: {src_ip[0]}.{src_ip[1]}.{src_ip[2]}.{src_ip[3]} -> "
          f"{dst_ip[0]}.{dst_ip[1]}.{dst_ip[2]}.{dst_ip[3]}")
    print(f"  Payload: {payload.decode()} ({len(payload)} bytes)")
    print(f"  IP header: {len(ip_header)} bytes, "
          f"TCP header: {len(tcp_header)} bytes")

    ip_csum = ip_checksum(ip_header)
    tcp_csum = tcp_checksum(src_ip, dst_ip, tcp_segment)

    print(f"\n  --- Software Checksum (CPU computes) ---")
    print(f"  IP checksum:  0x{ip_csum:04x}")
    print(f"  TCP checksum: 0x{tcp_csum:04x}")

    # --- Verification ---
    # Insert checksum and verify (should be 0 or 0xFFFF)
    ip_with_csum = ip_header[:10] + struct.pack("!H", ip_csum) + ip_header[12:]
    verify = ip_checksum(ip_with_csum)
    print(f"  IP verify:    0x{verify:04x} ({'PASS' if verify == 0 else 'FAIL'})")

    tcp_with_csum = tcp_header[:16] + struct.pack("!H", tcp_csum) + tcp_header[18:]
    tcp_seg_with_csum = tcp_with_csum + payload
    verify_tcp = tcp_checksum(src_ip, dst_ip, tcp_seg_with_csum)
    print(f"  TCP verify:   0x{verify_tcp:04x} "
          f"({'PASS' if verify_tcp == 0 else 'FAIL'})")

    # --- Benchmark: software checksum cost ---
    print(f"\n  --- Performance: Software Checksum Cost ---")
    num_packets = 100000
    large_payload = bytes(random.getrandbits(8) for _ in range(1460))  # MSS
    large_tcp = tcp_header + large_payload

    t0 = time.perf_counter()
    for _ in range(num_packets):
        ip_checksum(ip_header)
        tcp_checksum(src_ip, dst_ip, large_tcp)
    elapsed = time.perf_counter() - t0

    per_pkt_ns = (elapsed / num_packets) * 1e9
    print(f"  {num_packets:,} packets, payload={len(large_payload)} bytes each")
    print(f"  Total time: {elapsed*1000:.1f} ms")
    print(f"  Per packet:  {per_pkt_ns:.0f} ns (software)")
    print(f"  NIC offload: ~10-50 ns (hardware, zero CPU cost)")
    print(f"  Savings:     ~{per_pkt_ns - 30:.0f} ns/pkt = "
          f"{(per_pkt_ns - 30) * packet_rate_approx(num_packets, elapsed) / 1e6:.1f} "
          f"ms/sec at line rate")

    print(f"""
  [HFT] Checksum offload is a no-brainer:
    - TX: set CSUM flag in descriptor, NIC computes checksum in hardware
    - RX: NIC verifies checksum, sets status bit, driver skips verification
    - Enable: ethtool -K eth0 tx on rx on
    - Verify: ethtool -k eth0 | grep checksum
    """)


def packet_rate_approx(num_packets: int, elapsed: float) -> float:
    """Helper to estimate packets/sec achievable."""
    if elapsed > 0:
        return num_packets / elapsed
    return 1e6


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 65: NIC ARCHITECTURE")
    print("  Ring Buffers, DMA, RSS, Interrupts, Offloads")
    print("=" * 70 + "\n")

    demo_ring_buffer()
    demo_dma_transfer()
    demo_rss_distribution()
    demo_interrupt_coalescing()
    demo_checksum_offload()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Ring buffers are the NIC-driver communication primitive. Head and
       tail pointers separate hardware-owned from software-owned descriptors.
       Monitor for overflows (rx_missed_errors) -- they mean silent drops.

    2. DMA lets the NIC transfer packet data to/from host memory without
       CPU involvement. Combined with DDIO (DMA to L3 cache), this gives
       sub-microsecond wire-to-cache latency. Disable IOMMU for lowest
       latency if security policy permits.

    3. RSS distributes packets across CPU cores using a hash of the flow
       4-tuple. Use Flow Director for deterministic feed-to-core pinning.
       Always set IRQ affinity to match your application thread placement.

    4. Interrupt coalescing trades latency for CPU efficiency. HFT systems
       disable coalescing (rx-usecs=0) and use busy-polling to eliminate
       interrupt latency entirely. NAPI provides a good hybrid model for
       general-purpose servers.

    5. NIC offloads (checksum, TSO, GRO, PTP timestamps) free CPU cycles.
       For HFT: enable checksum and timestamp offloads, disable TSO/GRO
       on latency-sensitive paths (they add batching delay).

    6. The NIC is not just a wire interface -- it is a programmable packet
       processor. Understanding its architecture (rings, DMA, RSS, offloads)
       is essential for achieving sub-microsecond network latency.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs — Scaling in the Networking Stack: RSS, RPS, RFS,
#   indirection tables, and IRQ/queue-to-core affinity —
#   https://docs.kernel.org/networking/scaling.html
# - Linux kernel docs — NAPI: hybrid interrupt/polling model, poll
#   budget, and interrupt-coalescing interaction —
#   https://docs.kernel.org/networking/napi.html
# - ethtool(8) — configure ring sizes (-G), coalescing (-C), offloads
#   (-K), and RSS/flow steering (-X/-N) on a live NIC —
#   https://man7.org/linux/man-pages/man8/ethtool.8.html
# =============================================================================
