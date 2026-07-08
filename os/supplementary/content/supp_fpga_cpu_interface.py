"""
===============================================================================
 SUPPLEMENTARY: FPGA-CPU Interface for Ultra-Low-Latency Trading
===============================================================================

In HFT, the FPGA is not a standalone accelerator — it is the first citizen
on the data path.  Market data arrives on the wire, hits the FPGA's network
MAC, gets parsed in hardware, and the resulting signal (or even an order)
is either forwarded to the CPU over PCIe or sent straight back out the
wire — all in single-digit microseconds.

Software engineers at FPGA-heavy shops (Jump, Headlands, Citadel Securities)
must understand the hardware/software boundary intimately, even if they never
write a line of VHDL.

-------------------------------------------------------------------------------
1. PCIe BAR Registers and MMIO
-------------------------------------------------------------------------------

Every PCIe device exposes one or more Base Address Registers (BARs).  The OS
maps these into the process's virtual address space via mmap(/dev/mem) or a
UIO/VFIO driver.  Reads and writes to these addresses cross the PCIe bus
and hit registers on the FPGA fabric.

    BAR0  (control)   — clock config, reset, firmware version, error flags
    BAR2  (data)      — ring-buffer head/tail pointers, DMA descriptor table
    BAR4  (stats)     — hardware counters: packets parsed, CRC errors, drops

MMIO is uncacheable (UC) on x86.  Every load/store is a full PCIe transaction
(~200-500 ns round trip for a 64-bit read).  This is fine for control-plane
operations but far too slow for bulk data — hence DMA.

Key rules for MMIO from software:
  - Use volatile semantics (in C) or mmap with MAP_NOCACHE.
  - Never assume atomicity beyond 64 bits; use explicit memory barriers.
  - Batch register writes where possible to amortize PCIe overhead.

-------------------------------------------------------------------------------
2. DMA to Host Memory — CMA and Huge Pages
-------------------------------------------------------------------------------

For bulk data (market-data frames, filled-order confirmations) the FPGA
writes directly into host DRAM via DMA, bypassing the CPU entirely.

  CMA (Contiguous Memory Allocator):
    The kernel reserves a contiguous physical region at boot via
    `cma=256M` on the kernel command line.  The FPGA's DMA engine
    requires physically contiguous buffers because it programs a
    *physical* start address + length into its scatter-gather
    descriptor ring.

  Huge Pages (2 MB / 1 GB):
    Alternatively, user-space can allocate huge pages and pin them
    (mlock).  DPDK and many FPGA drivers use this approach.  Huge
    pages reduce TLB misses and guarantee physical contiguity within
    each page.

  DMA descriptor ring:
    Software allocates N buffers, fills a ring of {phys_addr, length,
    flags} descriptors, and writes the ring base address into a BAR
    register.  The FPGA walks the ring, writing data and toggling an
    "ownership" bit.  Software polls the ownership bit (or receives
    an MSI-X interrupt) to know when data is ready.

  Cache coherency:
    On x86, PCIe DMA is cache-coherent (the FPGA write snoops the
    CPU cache hierarchy).  On ARM this is NOT guaranteed — you must
    explicitly invalidate.

-------------------------------------------------------------------------------
3. FPGA-Based Feed Handlers and Order Entry
-------------------------------------------------------------------------------

  Feed handler (RX path):
    Wire -> FPGA MAC -> protocol parser (e.g. ITCH 5.0, OUCH, PITCH)
    -> signal logic (simple: top-of-book update; complex: fair-value
    calc in fixed-point) -> PCIe DMA to host ring buffer.

    The FPGA can parse a 64-byte ITCH message in ~50 ns (a few clock
    cycles at 250 MHz fabric clock).  By contrast a CPU ITCH parser
    (even with DPDK) takes ~200-500 ns per message.

  Order entry (TX path):
    CPU writes order fields into a BAR register region (or a DMA
    buffer).  The FPGA reads them, frames an OUCH/FIX message,
    computes the TCP checksum in hardware, and transmits on the wire.

    Some firms (Jump, Headlands) implement the *entire* strategy in
    the FPGA — the CPU only does risk checks and position management.

  Hybrid architecture (most common):
    The FPGA handles latency-critical first-hop parsing and order
    framing.  The CPU runs the strategy, risk engine, and position
    keeper.  Communication is via shared-memory ring buffers with
    PCIe DMA.

-------------------------------------------------------------------------------
4. Latency Comparison
-------------------------------------------------------------------------------

  Path                   | Wire-to-Decision | Decision-to-Wire | Total
  -----------------------|------------------|-------------------|----------
  FPGA (pure HW)         |    0.3 - 1 us    |    0.2 - 0.5 us  |  ~1-5 us
  FPGA + CPU (hybrid)    |    1 - 3 us      |    0.5 - 2 us    |  ~3-10 us
  DPDK (kernel bypass)   |    3 - 10 us     |    2 - 5 us      |  ~5-20 us
  Kernel (socket)        |   20 - 100 us    |   10 - 50 us     | ~50-200 us

  Where the time goes (kernel path):
    NIC interrupt -> softirq -> sk_buff alloc -> protocol stack ->
    socket buffer -> epoll wakeup -> user-space copy -> strategy ->
    send() -> protocol stack -> NIC DMA.  Each ">" is a context
    switch or copy that FPGA/DPDK eliminates.

-------------------------------------------------------------------------------
5. How Software Engineers Interface with FPGA Teams
-------------------------------------------------------------------------------

  - Register specification documents: the FPGA team publishes a CSV/JSON
    "register map" (offset, width, description, read/write).  Software
    auto-generates C header files from this map.
  - DMA buffer contracts: agree on descriptor format, buffer sizes,
    ownership-bit semantics, and alignment requirements.
  - Firmware versioning: BAR0 offset 0x00 typically holds a 32-bit
    firmware version.  Software checks this at init and refuses to run
    if the version is incompatible.
  - Simulation: FPGA teams provide cycle-accurate simulators or
    loopback modes so software can develop without physical hardware.
  - Monitoring: Software exposes FPGA hardware counters (from BAR
    registers) via Prometheus/Grafana.

-------------------------------------------------------------------------------
6. Reference Hardware
-------------------------------------------------------------------------------

  Xilinx (AMD) Alveo U250/U55C:
    - 4x 100 GbE QSFP28, PCIe Gen3 x16 or Gen4 x8
    - UltraScale+ fabric, up to 1.3 M LUTs
    - Common at Citadel, Tower, DRW

  Intel (Altera) Stratix 10 DX / Agilex:
    - Integrated PCIe Gen4 hard IP, HBM2 on-package
    - Intel OPAE driver framework (user-space MMIO + DMA)
    - Common at Jump Trading

  Achronix Speedster7t:
    - 2D NoC on-chip, 400 GbE, PCIe Gen5
    - Targets highest-bandwidth use cases (options feed)

-------------------------------------------------------------------------------
Architecture Diagram
-------------------------------------------------------------------------------

         Market Data (10/25/100 GbE)
                |
    +-----------v-----------+
    |        FPGA           |
    |  +-------+  +------+  |
    |  | MAC   |->| ITCH |  |   <- wire-speed parser
    |  +-------+  | parse|  |
    |             +--+---+  |
    |                |      |
    |  +-------+  +--v---+  |
    |  | Order |<-| Sig  |  |   <- optional HW signal / order
    |  | frame |  | logic|  |
    |  +---+---+  +--+---+  |
    |      |         |      |
    +------+---------+------+
           |         |
      TX wire    PCIe Gen3/4 x16
                     |
           +---------v---------+
           |     CPU (x86)     |
           |  +------+ +-----+ |
           |  | Strat| | Risk| |   <- strategy + risk in software
           |  +------+ +-----+ |
           |       |           |
           |  +----v----+      |
           |  | Position|      |
           |  | Keeper  |      |
           |  +---------+      |
           +---------+---------+
                     |
              +------v------+
              |   DDR4/5    |
              |  Host DRAM  |   <- DMA ring buffers live here
              +-------------+

-------------------------------------------------------------------------------
Interview Q&A
-------------------------------------------------------------------------------

Q1 [Headlands]: What is a PCIe BAR and why does it matter for FPGA
   communication?
A1: A BAR is a base-address register that the BIOS/OS uses during PCIe
   enumeration to assign a range of physical addresses to the device.
   The OS (or a user-space driver via VFIO) maps this range into virtual
   memory.  Software then reads/writes FPGA registers as ordinary
   memory loads/stores — this is MMIO.  It matters because it is the
   primary control-plane interface: configuring DMA descriptors, reading
   status, and triggering actions.

Q2 [Jump]: Walk me through a DMA transfer from FPGA to host memory.
A2: (1) Software allocates a physically contiguous buffer (CMA or huge
   page), pins it, and gets the physical address.  (2) Software writes
   {phys_addr, length, ownership=DEVICE} into a descriptor in the DMA
   ring, then writes the ring tail pointer into a BAR register.
   (3) The FPGA's DMA engine reads the descriptor, performs a PCIe
   posted write to the physical address, flips ownership to HOST, and
   optionally fires an MSI-X interrupt.  (4) Software polls or receives
   the interrupt, reads the data, processes it, then flips ownership
   back to DEVICE and advances the tail pointer.

Q3 [Citadel]: Why is DMA preferred over MMIO for bulk data?
A3: MMIO requires the CPU to issue individual load instructions, each of
   which stalls the pipeline for ~200-500 ns (uncacheable PCIe read).
   DMA lets the FPGA push data into host DRAM at full PCIe bandwidth
   (up to ~25 GB/s for Gen4 x16) without CPU involvement.  The CPU
   only polls a single ownership flag.

Q4 [Jump]: How does an FPGA feed handler achieve sub-microsecond
   parse latency?
A4: The FPGA instantiates a pipelined parser that processes one byte per
   clock cycle (or more with wide datapaths).  At 250 MHz a 64-byte
   message traverses the pipeline in ~260 ns.  There is no instruction
   fetch, branch prediction, or cache miss — the logic is hardwired.

Q5 [Headlands]: What is the role of CMA and why not just use malloc?
A5: The FPGA's DMA engine programs a physical start address.  malloc
   returns virtually contiguous memory that is physically scattered
   across 4 KB pages.  CMA reserves a physically contiguous region at
   boot so the DMA engine can stream without scatter-gather overhead.
   Huge pages (2 MB/1 GB) offer a user-space alternative with similar
   contiguity guarantees.

Q6 [Citadel]: In a hybrid FPGA+CPU architecture, where do you draw the
   boundary between hardware and software?
A6: The FPGA owns deterministic, latency-critical operations: wire
   parsing, checksum, simple signal extraction, and order framing.
   The CPU owns complex, state-heavy logic: strategy (which may change
   daily), risk limits, position management, and logging.  The boundary
   is a shared-memory ring buffer over PCIe DMA.

Q7 [Jump]: How do you handle FPGA firmware upgrades without downtime?
A7: Most Alveo/Stratix cards support partial reconfiguration — a new
   bitstream is loaded into a reconfigurable partition while the static
   partition (PCIe endpoint, DMA engine) stays live.  Software detects
   the new firmware version via BAR0 and re-negotiates the register
   map.  Full reconfiguration requires a PCIe hot-reset, which is a
   brief (~100 ms) outage.

Q8 [Headlands]: What happens if the FPGA writes to a host buffer that
   the CPU has cached?
A8: On x86, PCIe is cache-coherent: the FPGA's posted write triggers a
   snoop that invalidates any CPU cache line holding that address.  The
   CPU's next read fetches the updated data from DRAM (or from the
   snoop filter).  On ARM without hardware coherency, software must
   issue an explicit cache-invalidate before reading DMA buffers.

-------------------------------------------------------------------------------
Key Takeaways
-------------------------------------------------------------------------------

  1. MMIO (via BARs) is for control; DMA is for data.
  2. DMA buffers must be physically contiguous (CMA) or page-aligned
     (huge pages) and pinned.
  3. The FPGA eliminates kernel overhead, giving 10-100x latency
     improvement over socket-based paths.
  4. Software engineers own the DMA ring-buffer contract, monitoring,
     and the strategy/risk layer — not the FPGA fabric itself.
  5. Understanding PCIe topology, NUMA placement, and cache coherency
     is essential even if you never open Vivado.

===============================================================================
"""

import struct
import time
import random
import ctypes
import collections
import statistics

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Simulated BAR0 register offsets (bytes)
REG_FIRMWARE_VERSION = 0x00
REG_CONTROL          = 0x04
REG_STATUS           = 0x08
REG_DMA_BASE_LO      = 0x10
REG_DMA_BASE_HI      = 0x14
REG_DMA_RING_SIZE    = 0x18
REG_DMA_TAIL         = 0x1C
REG_PKT_COUNT        = 0x20
REG_ERR_COUNT        = 0x24
BAR_SIZE             = 0x100  # 256 bytes for this simulation

# DMA descriptor flags
DESC_OWN_HOST   = 0
DESC_OWN_DEVICE = 1

# Simulated latencies (microseconds) — representative ranges
LATENCY_FPGA_PARSE_US   = (0.2, 0.8)
LATENCY_PCIE_DMA_US     = (0.3, 1.0)
LATENCY_DPDK_PARSE_US   = (2.0, 8.0)
LATENCY_DPDK_SEND_US    = (1.5, 5.0)
LATENCY_KERNEL_RECV_US  = (15.0, 80.0)
LATENCY_KERNEL_SEND_US  = (10.0, 50.0)
LATENCY_STRATEGY_US     = (0.5, 3.0)

# ITCH message types (simplified)
ITCH_ADD_ORDER    = ord('A')
ITCH_MODIFY_ORDER = ord('U')
ITCH_DELETE_ORDER = ord('D')
ITCH_TRADE        = ord('P')


# ---------------------------------------------------------------------------
# Demo 1: MMIO Register Read / Write
# ---------------------------------------------------------------------------

def demo_mmio_registers():
    """
    Simulate MMIO register access using a ctypes array as the BAR.

    In real life this would be an mmap of /sys/bus/pci/devices/.../resource0
    or a VFIO mapping.  Here we use a ctypes byte array to show:
      - Writing a control register
      - Reading firmware version
      - Reading status and packet counters
    """
    print("=" * 70)
    print("DEMO 1: MMIO Register Read / Write (simulated BAR0)")
    print("=" * 70)

    # Allocate a simulated BAR region (256 bytes, zeroed)
    bar0 = (ctypes.c_uint8 * BAR_SIZE)()

    def reg_write32(offset, value):
        """Write a 32-bit value to BAR0 + offset (little-endian)."""
        packed = struct.pack("<I", value & 0xFFFFFFFF)
        for i, b in enumerate(packed):
            bar0[offset + i] = b
        print(f"  MMIO WRITE  BAR0+0x{offset:02X} <- 0x{value:08X}")

    def reg_read32(offset):
        """Read a 32-bit value from BAR0 + offset (little-endian)."""
        raw = bytes(bar0[offset:offset + 4])
        value = struct.unpack("<I", raw)[0]
        print(f"  MMIO READ   BAR0+0x{offset:02X} -> 0x{value:08X}")
        return value

    # --- Simulate FPGA power-on defaults ---
    reg_write32(REG_FIRMWARE_VERSION, 0x0003_0012)  # v3.18
    reg_write32(REG_STATUS, 0x0000_0001)            # link up
    reg_write32(REG_PKT_COUNT, 0x0000_0000)
    reg_write32(REG_ERR_COUNT, 0x0000_0000)
    print()

    # --- Software init sequence ---
    print("  [SW] Reading firmware version...")
    fw = reg_read32(REG_FIRMWARE_VERSION)
    major = (fw >> 16) & 0xFFFF
    minor = fw & 0xFFFF
    print(f"  [SW] Firmware version: {major}.{minor}")
    print()

    print("  [SW] Checking link status...")
    status = reg_read32(REG_STATUS)
    link_up = bool(status & 1)
    print(f"  [SW] Link up: {link_up}")
    print()

    # Enable the device (set bit 0 of control register)
    print("  [SW] Enabling device (CONTROL bit 0)...")
    reg_write32(REG_CONTROL, 0x0000_0001)
    print()

    # Simulate some packets arriving
    reg_write32(REG_PKT_COUNT, 42_000)
    reg_write32(REG_ERR_COUNT, 3)

    print("  [SW] Reading hardware counters...")
    pkts = reg_read32(REG_PKT_COUNT)
    errs = reg_read32(REG_ERR_COUNT)
    print(f"  [SW] Packets parsed by FPGA: {pkts:,}")
    print(f"  [SW] CRC / parse errors:     {errs:,}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: DMA Buffer Management
# ---------------------------------------------------------------------------

DMADescriptor = collections.namedtuple(
    "DMADescriptor", ["phys_addr", "length", "owner"]
)


def demo_dma_buffer():
    """
    Simulate DMA ring-buffer allocation and a transfer cycle.

    Steps modeled:
      1. Allocate N physically contiguous buffers (simulated).
      2. Build a descriptor ring.
      3. FPGA writes data and flips ownership.
      4. Software polls, reads, and returns the buffer.
    """
    print("=" * 70)
    print("DEMO 2: DMA Ring-Buffer Management")
    print("=" * 70)

    num_descriptors = 8
    buf_size = 2048  # bytes per buffer

    # --- Step 1: allocate buffers (simulate CMA / huge-page alloc) ---
    print(f"\n  [SW] Allocating {num_descriptors} DMA buffers "
          f"({buf_size} B each) via CMA...")
    # Pretend physical addresses start at 0x1_0000_0000 and are contiguous.
    phys_base = 0x1_0000_0000
    buffers = {}  # phys_addr -> bytearray (simulated host DRAM)
    ring = []

    for i in range(num_descriptors):
        pa = phys_base + i * buf_size
        buffers[pa] = bytearray(buf_size)
        desc = DMADescriptor(phys_addr=pa, length=buf_size,
                             owner=DESC_OWN_DEVICE)
        ring.append(desc)
        print(f"    desc[{i}]  phys=0x{pa:012X}  len={buf_size}  "
              f"owner=DEVICE")

    # --- Step 2: program the FPGA ---
    print(f"\n  [SW] Writing DMA ring base and size to BAR registers...")
    print(f"    DMA_BASE = 0x{phys_base:012X}")
    print(f"    RING_SIZE = {num_descriptors}")
    print(f"    TAIL = 0  (start of ring)")

    # --- Step 3: FPGA writes data ---
    print(f"\n  [FPGA] Writing market data into first 3 buffers...")
    sample_messages = [
        b"ITCH|A|AAPL|100|150.25",
        b"ITCH|P|MSFT|200|310.50",
        b"ITCH|D|TSLA|50|0.00",
    ]
    for i, msg in enumerate(sample_messages):
        pa = ring[i].phys_addr
        buffers[pa][:len(msg)] = msg
        ring[i] = ring[i]._replace(owner=DESC_OWN_HOST)
        print(f"    desc[{i}] <- {len(msg)} bytes, owner -> HOST")

    # --- Step 4: software polls and reads ---
    print(f"\n  [SW] Polling descriptor ring...")
    sw_head = 0
    processed = 0
    for i in range(num_descriptors):
        if ring[i].owner == DESC_OWN_HOST:
            pa = ring[i].phys_addr
            data = bytes(buffers[pa]).rstrip(b'\x00')
            print(f"    desc[{i}] READY -> data: {data.decode()}")
            # Return buffer to device
            ring[i] = ring[i]._replace(owner=DESC_OWN_DEVICE)
            processed += 1
        else:
            break

    print(f"\n  [SW] Processed {processed} DMA buffers, "
          f"returned to DEVICE ownership.")
    print(f"  [SW] Ring head advanced to {processed}.")

    # --- Show ring state ---
    print(f"\n  Final ring state:")
    for i, d in enumerate(ring):
        owner_str = "HOST" if d.owner == DESC_OWN_HOST else "DEVICE"
        print(f"    desc[{i}]  owner={owner_str}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Latency Comparison
# ---------------------------------------------------------------------------

def _sample_latency(lo, hi):
    """Return a random latency in microseconds from a uniform range."""
    return random.uniform(lo, hi)


def demo_latency_comparison():
    """
    Monte-Carlo simulation of tick-to-trade latency across three paths:
      1. FPGA (pure HW parse + HW order frame)
      2. DPDK (user-space NIC driver, SW parse, SW send)
      3. Kernel (standard socket API)

    Each trial samples from representative latency distributions for
    each pipeline stage.  We report p50, p99, and p99.9.
    """
    print("=" * 70)
    print("DEMO 3: Latency Comparison — FPGA vs DPDK vs Kernel")
    print("=" * 70)

    num_trials = 50_000
    random.seed(42)

    paths = {
        "FPGA (HW parse + HW order)": lambda: (
            _sample_latency(*LATENCY_FPGA_PARSE_US)    # FPGA parse
            + _sample_latency(*LATENCY_STRATEGY_US)     # CPU strategy (via DMA)
            + _sample_latency(*LATENCY_PCIE_DMA_US)     # PCIe round trip
        ),
        "DPDK (user-space bypass)": lambda: (
            _sample_latency(*LATENCY_DPDK_PARSE_US)     # SW parse
            + _sample_latency(*LATENCY_STRATEGY_US)     # CPU strategy
            + _sample_latency(*LATENCY_DPDK_SEND_US)    # SW send
        ),
        "Kernel (socket API)": lambda: (
            _sample_latency(*LATENCY_KERNEL_RECV_US)    # kernel recv path
            + _sample_latency(*LATENCY_STRATEGY_US)     # CPU strategy
            + _sample_latency(*LATENCY_KERNEL_SEND_US)  # kernel send path
        ),
    }

    print(f"\n  Running {num_trials:,} trials per path...\n")

    header = f"  {'Path':<35} {'p50':>8} {'p99':>8} {'p99.9':>8}  (us)"
    print(header)
    print("  " + "-" * (len(header) - 2))

    for name, sampler in paths.items():
        samples = sorted(sampler() for _ in range(num_trials))
        p50  = samples[int(num_trials * 0.50)]
        p99  = samples[int(num_trials * 0.99)]
        p999 = samples[int(num_trials * 0.999)]
        print(f"  {name:<35} {p50:8.2f} {p99:8.2f} {p999:8.2f}")

    print()
    print("  Takeaway: FPGA path is ~3-5x faster at p50 and ~5-10x at")
    print("  p99 compared to DPDK, and 10-50x faster than kernel.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: FPGA Feed Handler Pipeline
# ---------------------------------------------------------------------------

class OrderBookLevel:
    """A single price level in a simulated order book."""
    __slots__ = ("price", "qty")

    def __init__(self, price, qty):
        self.price = price
        self.qty = qty

    def __repr__(self):
        return f"({self.price:.2f} x {self.qty})"


def demo_fpga_feed_handler():
    """
    Simulate an FPGA-based market-data feed handler pipeline:

      1. Wire ingestion:  raw bytes arrive (simulated ITCH-like frames).
      2. FPGA parse:      extract message type, symbol, qty, price.
      3. FPGA signal:     compute top-of-book update, detect BBO change.
      4. DMA to host:     push parsed event into a ring buffer.
      5. CPU strategy:    software reads the ring and makes a decision.

    Each stage is timed to show where latency accumulates.
    """
    print("=" * 70)
    print("DEMO 4: FPGA Feed Handler Pipeline (simulated)")
    print("=" * 70)

    random.seed(99)

    # --- Build a stream of simulated raw ITCH-like messages ---
    symbols = ["AAPL", "MSFT", "GOOG", "TSLA", "NVDA"]
    raw_messages = []

    for seq in range(12):
        msg_type = random.choice([ITCH_ADD_ORDER, ITCH_TRADE,
                                  ITCH_MODIFY_ORDER, ITCH_DELETE_ORDER])
        symbol = random.choice(symbols)
        price = round(random.uniform(100, 500), 2)
        qty = random.randint(1, 500) * 100
        # Pack a simplified binary frame: [type:1][symbol:4][price:8][qty:4]
        frame = struct.pack("<c4sdI",
                            bytes([msg_type]),
                            symbol.encode("ascii"),
                            price,
                            qty)
        raw_messages.append(frame)

    print(f"\n  Generated {len(raw_messages)} raw ITCH-like frames "
          f"({len(raw_messages[0])} bytes each).\n")

    # --- Simulated order book (top-of-book only) ---
    best_bid = {}   # symbol -> OrderBookLevel
    best_ask = {}   # symbol -> OrderBookLevel

    for sym in symbols:
        mid = round(random.uniform(150, 400), 2)
        best_bid[sym] = OrderBookLevel(mid - 0.01, 1000)
        best_ask[sym] = OrderBookLevel(mid + 0.01, 1000)

    # --- Process each message through the pipeline ---
    stage_names = ["wire_ingestion", "fpga_parse", "fpga_signal",
                   "pcie_dma", "cpu_strategy"]
    total_latencies = {s: [] for s in stage_names}

    type_names = {
        ITCH_ADD_ORDER: "ADD",
        ITCH_MODIFY_ORDER: "MOD",
        ITCH_DELETE_ORDER: "DEL",
        ITCH_TRADE: "TRD",
    }

    print(f"  {'Seq':>3}  {'Type':>4}  {'Sym':>4}  {'Price':>9}  "
          f"{'Qty':>6}  {'BBO chg':>7}  {'Total us':>8}")
    print("  " + "-" * 62)

    for seq, frame in enumerate(raw_messages):
        latencies = {}

        # Stage 1: wire ingestion (~10 ns, negligible)
        latencies["wire_ingestion"] = random.uniform(0.005, 0.015)

        # Stage 2: FPGA parse
        msg_type_byte, symbol_raw, price, qty = struct.unpack(
            "<c4sdI", frame
        )
        msg_type = msg_type_byte[0]
        symbol = symbol_raw.decode("ascii")
        latencies["fpga_parse"] = _sample_latency(0.15, 0.40)

        # Stage 3: FPGA signal — check BBO change
        bbo_changed = False
        if msg_type == ITCH_ADD_ORDER:
            if price > best_bid[symbol].price:
                best_bid[symbol] = OrderBookLevel(price, qty)
                bbo_changed = True
            elif price < best_ask[symbol].price:
                best_ask[symbol] = OrderBookLevel(price, qty)
                bbo_changed = True
        elif msg_type == ITCH_TRADE:
            bbo_changed = True  # always interesting
        latencies["fpga_signal"] = _sample_latency(0.05, 0.20)

        # Stage 4: PCIe DMA to host
        latencies["pcie_dma"] = _sample_latency(0.30, 0.80)

        # Stage 5: CPU strategy decision
        latencies["cpu_strategy"] = _sample_latency(0.5, 2.5)

        total = sum(latencies.values())
        for s in stage_names:
            total_latencies[s].append(latencies[s])

        tname = type_names.get(msg_type, "???")
        bbo_str = "  YES" if bbo_changed else "   no"
        print(f"  {seq:3d}  {tname:>4}  {symbol:>4}  {price:9.2f}  "
              f"{qty:6d}  {bbo_str:>7}  {total:8.2f}")

    # --- Summary ---
    print(f"\n  Pipeline stage breakdown (mean over {len(raw_messages)} "
          f"messages):")
    cumulative = 0.0
    for s in stage_names:
        mean_us = statistics.mean(total_latencies[s])
        cumulative += mean_us
        bar = "#" * int(mean_us * 30)  # rough visual
        print(f"    {s:<18} {mean_us:6.3f} us  {bar}")
    print(f"    {'TOTAL':<18} {cumulative:6.3f} us")
    print()

    # Final book state
    print("  Final simulated top-of-book:")
    for sym in sorted(symbols):
        b = best_bid[sym]
        a = best_ask[sym]
        spread = a.price - b.price
        print(f"    {sym}  bid={b}  ask={a}  spread={spread:.2f}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_mmio_registers()
    demo_dma_buffer()
    demo_latency_comparison()
    demo_fpga_feed_handler()

    print("=" * 70)
    print("All demos complete.")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Xilinx/AMD "DMA/Bridge Subsystem for PCI Express" (PG195) — the exact
#   scatter-gather descriptor ring, BAR register map, and doorbell model an
#   FPGA DMA engine exposes to host software.
#   https://docs.amd.com/r/en-US/pg195-pcie-dma
# - Forencich et al., "Corundum: An Open-Source 100-Gbps NIC" (FCCM 2020) —
#   a complete open FPGA NIC showing the DMA/PCIe host interface end-to-end.
#   https://github.com/corundum/corundum
# - Linux "Dynamic DMA mapping Guide" (DMA-API-HOWTO) — consistent vs
#   streaming mappings, physical addresses, and the cache-coherency rules
#   the FPGA descriptor ring depends on.
#   https://www.kernel.org/doc/html/latest/core-api/dma-api-howto.html
# - Putnam et al., "A Reconfigurable Fabric for Accelerating Large-Scale
#   Datacenter Services" (Catapult, ISCA 2014) — FPGAs attached over PCIe
#   as first-class datacenter accelerators, the architecture HFT mirrors.
#   https://people.ece.uw.edu/hauck/publications/CatapultTopPicks.pdf
# =============================================================================
