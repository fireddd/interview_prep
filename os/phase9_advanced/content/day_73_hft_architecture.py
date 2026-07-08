"""
Day 73: HFT System Architecture - The Full Stack

=============================================================================
SECTION 1: THE HFT PIPELINE - FROM PHOTON TO FILL
=============================================================================

This is the lesson where everything comes together. Every OS concept we've
studied -- scheduling, memory, networking, IPC, lock-free structures, NUMA,
huge pages, CPU pinning -- exists to serve ONE goal in HFT:

    Minimize the time from "market data arrives at NIC" to "order leaves NIC"

The full pipeline:

    +---------+    +--------+    +--------+    +----------+    +------+
    |  NIC /  |--->| Packet |--->| Order  |--->| Strategy |--->| Risk |
    | Kernel  |    | Parser |    |  Book  |    |  Engine  |    | Mgr  |
    | Bypass  |    |        |    |        |    |          |    |      |
    +---------+    +--------+    +--------+    +----------+    +------+
                                                                  |
    +----------+    +---------+                                   |
    | Exchange |<---| Order   |<----------------------------------+
    |          |    | Sender  |
    +----------+    +---------+

Each stage is a dedicated thread (or process) pinned to its own CPU core.
Between stages: SPSC (Single-Producer Single-Consumer) lock-free ring buffers.

=============================================================================
SECTION 2: DETAILED STAGE BREAKDOWN
=============================================================================

STAGE 1: NIC / Network Input
-----------------------------
- Kernel bypass (DPDK, Solarflare OpenOnload, Mellanox VMA)
- Or: raw sockets with SO_BUSY_POLL
- Wire-to-userspace: ~1us with bypass, ~5-10us with kernel
- FPGA NICs can do parsing IN HARDWARE (Xilinx)

    NIC Hardware                    Userspace
    +------------------+           +------------------+
    | RX Ring (DMA)    |  mmap'd   | App reads direct |
    | Packet lands in  |---------->| from ring buffer |
    | pre-allocated    |  no copy  | Zero-copy!       |
    | huge-page memory |           |                  |
    +------------------+           +------------------+

STAGE 2: Packet Parser
-----------------------
- Parse Ethernet -> IP -> UDP -> Market Data Protocol
- Protocols: ITCH (NASDAQ), PITCH (CBOE), CME MDP3 (CME)
- Template-based parsing, no malloc, no branching
- Output: normalized MarketDataMessage struct

STAGE 3: Order Book
--------------------
- Maintains full L3 order book per instrument
- Operations: Add, Modify, Delete, Execute
- Data structure: price-level map + order linked lists
- Must handle 10M+ messages/sec across all instruments
- Memory: pre-allocated pools, no dynamic allocation

    Price Level Map (sorted by price)
    +--------+--------+--------+--------+
    | 100.05 | 100.04 | 100.03 | 100.02 |  <-- Ask side
    +--------+--------+--------+--------+
        |        |        |        |
        v        v        v        v
    [Order]  [Order]  [Order]  [Order]   <-- Order queues
    [Order]           [Order]
    [Order]

STAGE 4: Strategy Engine
--------------------------
- Receives: top-of-book updates, trade signals
- Computes: fair value, spread, inventory risk
- Decides: quote prices, sizes, whether to aggress
- Must be DETERMINISTIC for replay/backtesting
- Typical latency budget: 100-500ns

STAGE 5: Risk Manager
-----------------------
- Pre-trade risk checks (exchange REQUIRES these)
- Position limits, order rate limits, price band checks
- Fat-finger protection, kill switch capability
- Must NEVER be bypassed, but must be FAST
- Implemented as simple comparisons, no allocation

STAGE 6: Order Sender / Gateway
---------------------------------
- Serialize order into exchange protocol (FIX, OUCH, BOE)
- Send via pre-established TCP connection or UDP
- Kernel bypass for sending too
- Track order state machine: New -> Acked -> Filled/Cancelled

=============================================================================
SECTION 3: ARCHITECTURE PATTERNS
=============================================================================

Pattern 1: Pipeline with Dedicated Cores
------------------------------------------
    Core 0: Market Data Receiver (isolated, NOHZ_FULL)
    Core 1: Order Book + Strategy (hot path, same cache)
    Core 2: Risk Manager + Order Sender
    Core 3: Logging / Recovery (cold path)

    - Each core: pinned thread, no preemption, no interrupts
    - Between cores: SPSC ring buffers in shared memory
    - Ring buffers sized to powers of 2 (for & masking)

Pattern 2: Disruptor Pattern (LMAX style)
-------------------------------------------
    Single writer publishes sequence numbers.
    Multiple consumers each track their own read position.
    No locks. Cache-line padded to prevent false sharing.

    Producer --> [  Ring Buffer  ] --> Consumer A
                                  --> Consumer B
                                  --> Consumer C

    Each consumer can have dependencies:
    "Don't read past what Risk has validated"

Pattern 3: Shared-Nothing per Instrument
------------------------------------------
    Each instrument (AAPL, GOOGL, etc.) gets its own:
    - Order book instance
    - Strategy instance
    - Risk state

    Partitioned by instrument hash across cores.
    Zero contention between instruments.

=============================================================================
SECTION 4: INTER-STAGE COMMUNICATION
=============================================================================

The SPSC ring buffer is the fundamental IPC primitive in HFT:

    +---+---+---+---+---+---+---+---+
    | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |   capacity = 8
    +---+---+---+---+---+---+---+---+
              ^               ^
              |               |
           read_idx        write_idx

    Producer writes at write_idx, advances it (atomic store)
    Consumer reads at read_idx, advances it (atomic store)
    No CAS needed! Single producer, single consumer.

    Full:  (write_idx + 1) % capacity == read_idx
    Empty: write_idx == read_idx

    Real implementation uses cache-line padding between
    read_idx and write_idx to prevent false sharing.

Why not use locks?
    - pthread_mutex: ~25ns uncontended, ~100ns+ contended
    - SPSC ring buffer: ~5-10ns per operation
    - Lock-free = no priority inversion, no convoying

Why not use OS pipes / sockets?
    - pipe(): kernel transition = ~1us minimum
    - SPSC ring buffer: pure userspace, ~10ns
    - 100x faster

=============================================================================
SECTION 5: PUTTING IT ALL TOGETHER - SYSTEM DESIGN
=============================================================================

A real HFT system's memory map:

    +--------------------------------------------------+
    |  HUGE PAGES (2MB/1GB)                            |
    |                                                  |
    |  +------------+  +------------+  +------------+  |
    |  | Ring Buf 1 |  | Ring Buf 2 |  | Ring Buf 3 |  |
    |  | MD -> Book |  | Book->Strat|  | Strat->Risk|  |
    |  +------------+  +------------+  +------------+  |
    |                                                  |
    |  +------------+  +---------------------------+   |
    |  | Ring Buf 4 |  | Order Book Memory Pool    |   |
    |  | Risk->Send |  | Pre-allocated order nodes |   |
    |  +------------+  +---------------------------+   |
    |                                                  |
    +--------------------------------------------------+

    All allocated at startup. ZERO allocations in hot path.

Startup sequence:
    1. Allocate huge pages (hugetlbfs or mmap MAP_HUGETLB)
    2. Pin threads to isolated cores (sched_setaffinity)
    3. Lock all memory (mlockall)
    4. Pre-fault all pages (memset)
    5. Set SCHED_FIFO priority
    6. Disable interrupts on hot cores (IRQ affinity)
    7. Connect to exchange, subscribe to market data
    8. Enter hot loop (spin, never sleep)

=============================================================================
SECTION 6: INTERVIEW Q&A - HFT SYSTEM ARCHITECTURE
=============================================================================

INTERVIEW: Q: Walk me through the lifecycle of a market data packet arriving
              at your NIC and resulting in an order being sent.
           A: With kernel bypass (e.g., Solarflare OpenOnload), the NIC DMAs
              the packet directly into a pre-mapped userspace ring buffer
              backed by huge pages. Our spinning receiver thread detects the
              new packet (~100ns), parses the Ethernet/IP/UDP headers and the
              exchange protocol (e.g., ITCH) into a normalized struct (~50ns).
              This struct is published to an SPSC ring buffer read by the
              order book thread, which applies the update and checks if
              top-of-book changed (~100ns). If so, the strategy evaluates its
              model (~200ns), and if it wants to trade, pushes an order to the
              risk check stage (~50ns). Risk does position/rate/price-band
              checks (~50ns), then the order sender serializes and transmits
              via kernel bypass (~100ns). Total: ~650ns tick-to-trade.

INTERVIEW: Q: Why use SPSC ring buffers instead of a mutex-protected queue?
           A: Three reasons. First, latency: SPSC needs only atomic stores
              with release/acquire semantics (~5ns), while a mutex requires
              a futex syscall under contention (~100ns+). Second,
              determinism: SPSC has bounded, predictable latency; mutexes
              can cause priority inversion and unbounded blocking. Third,
              no syscalls: staying in userspace means no context switches,
              no TLB flushes, no cache pollution from kernel code.

INTERVIEW: Q: How do you handle the case where a downstream stage is slow?
           A: The ring buffer provides natural backpressure. If the consumer
              falls behind, the producer spins on a full buffer (or drops
              messages with a sequence gap counter). In practice, we size
              the ring buffer for worst-case bursts (e.g., 64K entries for
              a market open surge). We also monitor consumer lag with
              sequence number deltas -- if lag exceeds a threshold, we
              pull quotes to avoid trading on stale data.

INTERVIEW: Q: How do you achieve deterministic replay of your trading system?
           A: The strategy engine is a pure function: given the same sequence
              of market data inputs, it produces the same orders. We log
              every input (market data, timer events, order acks) with
              nanosecond timestamps to a memory-mapped journal. For replay,
              we feed the journal back through the same pipeline. This
              requires the strategy to have NO external dependencies --
              no system calls, no random(), no time queries that aren't
              from the input stream.

INTERVIEW: Q: Why pin each pipeline stage to its own core?
           A: Four reasons: (1) No context-switch overhead -- the thread
              never gets preempted. (2) Hot cache -- the thread's working
              set (order book, strategy state) stays in L1/L2 permanently.
              (3) No interrupt interference -- we use IRQ affinity to steer
              all interrupts away from hot cores. (4) NUMA locality --
              each core accesses memory on its local NUMA node, avoiding
              cross-socket penalties (~100ns vs ~70ns per access).

INTERVIEW: Q: What happens when your system detects an anomaly (flash crash,
              data feed corruption)?
           A: Multiple layers. The risk manager has hard limits: max position,
              max order rate (e.g., 1000/sec), price band checks (reject
              orders >X% from reference). If any check fails, we enter
              "safety mode": cancel all open orders (mass cancel message),
              stop sending new orders, alert the operator. The kill switch
              is a separate process on a separate core that monitors a
              heartbeat -- if the main process hangs, it sends cancel-all
              directly to the exchange.

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Pipeline architecture: Each stage is an isolated, core-pinned thread
   connected by SPSC ring buffers. This gives predictable, measurable
   latency per stage.

2. Zero-allocation hot path: All memory is pre-allocated at startup using
   huge pages, mlockall'd, and pre-faulted. The hot path does NO syscalls,
   NO mallocs, NO I/O.

3. Kernel bypass everywhere: Both RX (market data) and TX (orders) use
   kernel bypass to avoid the ~5us round-trip through the kernel network
   stack.

4. Determinism over speed: A system that's fast but unpredictable loses
   money. Every stage has bounded worst-case latency. The strategy is a
   pure function for replay.

5. Defense in depth: Risk checks are mandatory, fast (simple comparisons),
   and never bypassed. A separate kill-switch process provides last-resort
   protection.

6. This is the integration test: Every OS topic -- scheduling, memory,
   networking, IPC, CPU architecture -- comes together in the HFT pipeline.
   Understanding the SYSTEM is what separates an HFT engineer from a
   general systems programmer.
"""

import threading
import queue
import time
import random
import sys
import os
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import List, Dict, Optional, Tuple
from collections import deque

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates HFT pipeline stages, SPSC ring buffers, and core
# pinning using Python threads and queue.Queue. Real systems use C/C++ with
# kernel bypass (DPDK/ef_vi), lock-free SPSC rings, and sched_setaffinity.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DATA STRUCTURES - Shared message types for the pipeline
# =============================================================================

class Side(Enum):
    BID = auto()
    ASK = auto()

class OrderAction(Enum):
    NEW = auto()
    CANCEL = auto()

class SignalType(Enum):
    BUY = auto()
    SELL = auto()
    HOLD = auto()

@dataclass
class MarketDataTick:
    """Raw market data tick from the exchange."""
    timestamp_ns: int
    symbol: str
    bid_price: float
    ask_price: float
    bid_size: int
    ask_size: int
    last_trade_price: float
    last_trade_size: int
    sequence_num: int

@dataclass
class OrderBookLevel:
    """Single price level in the order book."""
    price: float
    size: int
    order_count: int

@dataclass
class OrderBookSnapshot:
    """Top-of-book snapshot emitted by the order book stage."""
    timestamp_ns: int
    symbol: str
    best_bid: float
    best_ask: float
    bid_size: int
    ask_size: int
    mid_price: float
    spread: float
    sequence_num: int

@dataclass
class StrategyOrder:
    """Order generated by the strategy engine."""
    timestamp_ns: int
    symbol: str
    side: Side
    price: float
    size: int
    action: OrderAction
    strategy_id: str
    order_id: int
    reason: str

@dataclass
class RiskDecision:
    """Risk manager's verdict on a proposed order."""
    order: StrategyOrder
    approved: bool
    reject_reason: str = ""
    position_after: int = 0
    order_rate_current: int = 0


# =============================================================================
# PIPELINE STAGE STATISTICS
# =============================================================================

@dataclass
class StageStats:
    """Per-stage latency and throughput statistics."""
    name: str
    messages_processed: int = 0
    total_latency_ns: int = 0
    max_latency_ns: int = 0
    min_latency_ns: int = 999999999

    def record(self, latency_ns: int):
        self.messages_processed += 1
        self.total_latency_ns += latency_ns
        self.max_latency_ns = max(self.max_latency_ns, latency_ns)
        self.min_latency_ns = min(self.min_latency_ns, latency_ns)

    @property
    def avg_latency_ns(self) -> float:
        if self.messages_processed == 0:
            return 0.0
        return self.total_latency_ns / self.messages_processed

    def report(self) -> str:
        if self.messages_processed == 0:
            return f"  {self.name}: no messages processed"
        return (
            f"  {self.name}:\n"
            f"    Messages:    {self.messages_processed}\n"
            f"    Avg latency: {self.avg_latency_ns / 1000:.1f} us\n"
            f"    Min latency: {self.min_latency_ns / 1000:.1f} us\n"
            f"    Max latency: {self.max_latency_ns / 1000:.1f} us"
        )


# =============================================================================
# DEMO 1: SPSC Ring Buffer Simulation
# =============================================================================

def demo_spsc_ring_buffer():
    """Simulate a Single-Producer Single-Consumer ring buffer using
    queue.Queue to show the concept, then measure throughput."""
    print("=" * 70)
    print("DEMO 1: SPSC Ring Buffer - The Fundamental HFT IPC Primitive")
    print("=" * 70)

    # Simulate a bounded ring buffer with queue.Queue
    RING_SIZE = 1024
    ring = queue.Queue(maxsize=RING_SIZE)
    NUM_MESSAGES = 100_000
    producer_done = threading.Event()
    latencies: List[int] = []
    latency_lock = threading.Lock()

    def producer():
        """Simulates the market data receiver writing to the ring buffer."""
        for seq in range(NUM_MESSAGES):
            send_time = time.monotonic_ns()
            ring.put((seq, send_time))
        producer_done.set()

    def consumer():
        """Simulates the order book stage reading from the ring buffer."""
        received = 0
        sample_every = NUM_MESSAGES // 100  # Sample 1% for latency
        while True:
            try:
                seq, send_time = ring.get(timeout=0.1)
                recv_time = time.monotonic_ns()
                if seq % sample_every == 0:
                    with latency_lock:
                        latencies.append(recv_time - send_time)
                received += 1
                if received >= NUM_MESSAGES:
                    break
            except queue.Empty:
                if producer_done.is_set():
                    break

    print(f"\n  Ring buffer size: {RING_SIZE} slots")
    print(f"  Messages to transfer: {NUM_MESSAGES:,}")
    print(f"  (Using queue.Queue to simulate SPSC ring buffer)")

    start = time.monotonic()
    t_prod = threading.Thread(target=producer, name="Producer")
    t_cons = threading.Thread(target=consumer, name="Consumer")

    t_cons.start()
    t_prod.start()

    t_prod.join()
    t_cons.join()
    elapsed = time.monotonic() - start

    throughput = NUM_MESSAGES / elapsed
    avg_lat = sum(latencies) / len(latencies) if latencies else 0
    min_lat = min(latencies) if latencies else 0
    max_lat = max(latencies) if latencies else 0

    print(f"\n  Results:")
    print(f"    Elapsed:     {elapsed * 1000:.1f} ms")
    print(f"    Throughput:  {throughput:,.0f} msg/sec")
    print(f"    Avg latency: {avg_lat / 1000:.1f} us (sampled)")
    print(f"    Min latency: {min_lat / 1000:.1f} us")
    print(f"    Max latency: {max_lat / 1000:.1f} us")

    # Show why real HFT uses lock-free SPSC, not queue.Queue
    print(f"\n  NOTE: queue.Queue uses a mutex internally (~25ns overhead).")
    print(f"  A real SPSC ring buffer uses atomic load/store only (~5ns).")
    print(f"  In C/C++, you'd use std::atomic with memory_order_release/acquire.")
    print(f"  In production: Disruptor pattern, or custom mmap'd ring buffer.")

    # Demonstrate backpressure
    print(f"\n  --- Backpressure Demo ---")
    small_ring = queue.Queue(maxsize=4)
    for i in range(4):
        small_ring.put(f"msg_{i}")
    print(f"  Ring buffer (size=4) is now FULL")
    print(f"  Full check: ring.full() = {small_ring.full()}")
    print(f"  Producer would SPIN here (not block) in real HFT")
    print(f"  This is backpressure: downstream can't keep up")
    consumed = small_ring.get()
    print(f"  Consumer read '{consumed}', now space for 1 more")
    print(f"  Ring buffer full: {small_ring.full()}")
    print()


# =============================================================================
# DEMO 2: Full HFT Pipeline Simulation
# =============================================================================

def demo_full_hft_pipeline():
    """Simulate the complete HFT pipeline with all stages connected
    by message queues (simulating SPSC ring buffers)."""
    print("=" * 70)
    print("DEMO 2: Full HFT Pipeline - From Market Data to Order")
    print("=" * 70)

    # Pipeline queues (simulate SPSC ring buffers between stages)
    md_to_book = queue.Queue(maxsize=4096)
    book_to_strategy = queue.Queue(maxsize=4096)
    strategy_to_risk = queue.Queue(maxsize=4096)
    risk_to_sender = queue.Queue(maxsize=4096)

    # Shared state
    NUM_TICKS = 500
    pipeline_stats = {
        "md_generator": StageStats("Market Data Generator"),
        "order_book": StageStats("Order Book"),
        "strategy": StageStats("Strategy Engine"),
        "risk_mgr": StageStats("Risk Manager"),
        "order_sender": StageStats("Order Sender"),
    }
    orders_sent: List[str] = []
    orders_rejected: List[str] = []
    shutdown = threading.Event()

    # ---- Stage 1: Market Data Generator ----
    def market_data_generator():
        """Simulates market data arriving from the exchange.
        In production: NIC -> kernel bypass -> packet parser."""
        base_price = 150.00  # Simulating AAPL-like stock
        price = base_price
        for seq in range(NUM_TICKS):
            start_ns = time.monotonic_ns()
            # Simulate price movement (random walk)
            price += random.gauss(0, 0.02)
            spread = random.uniform(0.01, 0.05)
            half_spread = spread / 2

            tick = MarketDataTick(
                timestamp_ns=time.monotonic_ns(),
                symbol="AAPL",
                bid_price=round(price - half_spread, 2),
                ask_price=round(price + half_spread, 2),
                bid_size=random.randint(100, 1000),
                ask_size=random.randint(100, 1000),
                last_trade_price=round(price, 2),
                last_trade_size=random.randint(1, 500),
                sequence_num=seq,
            )
            md_to_book.put(tick)
            elapsed_ns = time.monotonic_ns() - start_ns
            pipeline_stats["md_generator"].record(elapsed_ns)

            # Simulate ~1ms between ticks (real: microseconds)
            time.sleep(0.0005)

        # Send poison pill
        md_to_book.put(None)

    # ---- Stage 2: Order Book ----
    def order_book_stage():
        """Maintains the order book and emits top-of-book snapshots.
        In production: price-level map, pre-allocated memory pools."""
        best_bid = 0.0
        best_ask = 999999.0

        while not shutdown.is_set():
            try:
                tick = md_to_book.get(timeout=0.5)
            except queue.Empty:
                continue
            if tick is None:
                book_to_strategy.put(None)
                break

            start_ns = time.monotonic_ns()

            # Update order book (simplified: just track top-of-book)
            best_bid = tick.bid_price
            best_ask = tick.ask_price
            mid = round((best_bid + best_ask) / 2, 4)
            spread = round(best_ask - best_bid, 4)

            snapshot = OrderBookSnapshot(
                timestamp_ns=time.monotonic_ns(),
                symbol=tick.symbol,
                best_bid=best_bid,
                best_ask=best_ask,
                bid_size=tick.bid_size,
                ask_size=tick.ask_size,
                mid_price=mid,
                spread=spread,
                sequence_num=tick.sequence_num,
            )
            book_to_strategy.put(snapshot)
            elapsed_ns = time.monotonic_ns() - start_ns
            pipeline_stats["order_book"].record(elapsed_ns)

    # ---- Stage 3: Strategy Engine ----
    def strategy_engine():
        """Simple mean-reversion strategy.
        In production: complex alpha models, inventory management."""
        fair_value = None
        ema_alpha = 0.1
        order_id_counter = 0
        position = 0

        while not shutdown.is_set():
            try:
                snapshot = book_to_strategy.get(timeout=0.5)
            except queue.Empty:
                continue
            if snapshot is None:
                strategy_to_risk.put(None)
                break

            start_ns = time.monotonic_ns()

            # Update exponential moving average of mid price
            if fair_value is None:
                fair_value = snapshot.mid_price
            else:
                fair_value = ema_alpha * snapshot.mid_price + (1 - ema_alpha) * fair_value

            # Mean reversion signal: if price deviates from EMA, trade back
            deviation = snapshot.mid_price - fair_value
            threshold = 0.03  # Trade if deviation > 3 cents

            if abs(deviation) > threshold and snapshot.spread < 0.10:
                order_id_counter += 1
                if deviation > threshold:
                    # Price above fair value -> SELL
                    order = StrategyOrder(
                        timestamp_ns=time.monotonic_ns(),
                        symbol=snapshot.symbol,
                        side=Side.ASK,
                        price=snapshot.best_ask,
                        size=100,
                        action=OrderAction.NEW,
                        strategy_id="mean_revert_01",
                        order_id=order_id_counter,
                        reason=f"SELL: mid={snapshot.mid_price:.2f} > "
                               f"fair={fair_value:.2f} (dev={deviation:.4f})",
                    )
                    strategy_to_risk.put(order)
                elif deviation < -threshold:
                    # Price below fair value -> BUY
                    order = StrategyOrder(
                        timestamp_ns=time.monotonic_ns(),
                        symbol=snapshot.symbol,
                        side=Side.BID,
                        price=snapshot.best_bid,
                        size=100,
                        action=OrderAction.NEW,
                        strategy_id="mean_revert_01",
                        order_id=order_id_counter,
                        reason=f"BUY: mid={snapshot.mid_price:.2f} < "
                               f"fair={fair_value:.2f} (dev={deviation:.4f})",
                    )
                    strategy_to_risk.put(order)

            elapsed_ns = time.monotonic_ns() - start_ns
            pipeline_stats["strategy"].record(elapsed_ns)

        # Send poison pill downstream
        if not shutdown.is_set():
            strategy_to_risk.put(None)

    # ---- Stage 4: Risk Manager ----
    def risk_manager():
        """Pre-trade risk checks: position limits, order rate, price bands.
        In production: exchange-mandated, never bypassed."""
        position = 0
        order_count_window: deque = deque()  # timestamps of recent orders
        MAX_POSITION = 500       # Max absolute position
        MAX_ORDER_RATE = 100     # Max orders per second
        PRICE_BAND_PCT = 0.05   # Reject if price > 5% from reference
        reference_price = 150.00

        while not shutdown.is_set():
            try:
                order = strategy_to_risk.get(timeout=0.5)
            except queue.Empty:
                continue
            if order is None:
                risk_to_sender.put(None)
                break

            start_ns = time.monotonic_ns()

            # Clean old entries from rate window
            now = time.monotonic()
            while order_count_window and (now - order_count_window[0]) > 1.0:
                order_count_window.popleft()

            # Risk Check 1: Position limit
            projected_position = position + (
                order.size if order.side == Side.BID else -order.size
            )
            if abs(projected_position) > MAX_POSITION:
                decision = RiskDecision(
                    order=order,
                    approved=False,
                    reject_reason=f"Position limit: {abs(projected_position)} > {MAX_POSITION}",
                    position_after=projected_position,
                )
                orders_rejected.append(
                    f"  REJECTED order #{order.order_id}: {decision.reject_reason}"
                )
                elapsed_ns = time.monotonic_ns() - start_ns
                pipeline_stats["risk_mgr"].record(elapsed_ns)
                continue

            # Risk Check 2: Order rate
            if len(order_count_window) >= MAX_ORDER_RATE:
                decision = RiskDecision(
                    order=order,
                    approved=False,
                    reject_reason=f"Rate limit: {len(order_count_window)} >= {MAX_ORDER_RATE}/sec",
                )
                orders_rejected.append(
                    f"  REJECTED order #{order.order_id}: {decision.reject_reason}"
                )
                elapsed_ns = time.monotonic_ns() - start_ns
                pipeline_stats["risk_mgr"].record(elapsed_ns)
                continue

            # Risk Check 3: Price band
            price_deviation = abs(order.price - reference_price) / reference_price
            if price_deviation > PRICE_BAND_PCT:
                decision = RiskDecision(
                    order=order,
                    approved=False,
                    reject_reason=f"Price band: {price_deviation:.1%} > {PRICE_BAND_PCT:.1%}",
                )
                orders_rejected.append(
                    f"  REJECTED order #{order.order_id}: {decision.reject_reason}"
                )
                elapsed_ns = time.monotonic_ns() - start_ns
                pipeline_stats["risk_mgr"].record(elapsed_ns)
                continue

            # All checks passed
            position = projected_position
            order_count_window.append(now)
            decision = RiskDecision(
                order=order,
                approved=True,
                position_after=position,
                order_rate_current=len(order_count_window),
            )
            risk_to_sender.put(decision)
            elapsed_ns = time.monotonic_ns() - start_ns
            pipeline_stats["risk_mgr"].record(elapsed_ns)

    # ---- Stage 5: Order Sender ----
    def order_sender():
        """Serializes and 'sends' approved orders to the exchange.
        In production: FIX/OUCH/BOE protocol, kernel bypass TX."""
        while not shutdown.is_set():
            try:
                decision = risk_to_sender.get(timeout=0.5)
            except queue.Empty:
                continue
            if decision is None:
                break

            start_ns = time.monotonic_ns()
            order = decision.order
            side_str = "BUY" if order.side == Side.BID else "SELL"
            orders_sent.append(
                f"  SENT #{order.order_id}: {side_str} {order.size} "
                f"{order.symbol} @ {order.price:.2f} "
                f"[pos={decision.position_after:+d}] "
                f"({order.reason})"
            )
            elapsed_ns = time.monotonic_ns() - start_ns
            pipeline_stats["order_sender"].record(elapsed_ns)

    # ---- Run the pipeline ----
    print(f"\n  Pipeline configuration:")
    print(f"    Ticks to process:  {NUM_TICKS}")
    print(f"    Queue size:        4096 (simulating ring buffer)")
    print(f"    Strategy:          Mean Reversion (EMA alpha=0.1)")
    print(f"    Risk limits:       position=500, rate=100/sec, band=5%")
    print(f"\n  Starting pipeline stages on dedicated threads...")

    threads = [
        threading.Thread(target=market_data_generator, name="MD-Generator"),
        threading.Thread(target=order_book_stage, name="OrderBook"),
        threading.Thread(target=strategy_engine, name="Strategy"),
        threading.Thread(target=risk_manager, name="RiskMgr"),
        threading.Thread(target=order_sender, name="OrderSender"),
    ]

    pipeline_start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    pipeline_elapsed = time.monotonic() - pipeline_start
    shutdown.set()

    # ---- Report ----
    print(f"\n  Pipeline completed in {pipeline_elapsed * 1000:.1f} ms")
    print(f"\n  Stage statistics:")
    for stats in pipeline_stats.values():
        print(stats.report())

    print(f"\n  Orders sent to exchange: {len(orders_sent)}")
    for line in orders_sent[:10]:
        print(line)
    if len(orders_sent) > 10:
        print(f"    ... and {len(orders_sent) - 10} more")

    print(f"\n  Orders rejected by risk: {len(orders_rejected)}")
    for line in orders_rejected[:5]:
        print(line)
    if len(orders_rejected) > 5:
        print(f"    ... and {len(orders_rejected) - 5} more")
    print()


# =============================================================================
# DEMO 3: Core Pinning and Thread Isolation Concepts
# =============================================================================

def demo_core_pinning_concepts():
    """Demonstrate CPU affinity and thread isolation concepts.
    Shows how HFT systems pin pipeline stages to dedicated cores."""
    print("=" * 70)
    print("DEMO 3: Core Pinning & Thread Isolation for Pipeline Stages")
    print("=" * 70)

    cpu_count = os.cpu_count() or 1
    print(f"\n  System has {cpu_count} logical CPUs")
    print(f"  Platform: {sys.platform}")

    # Show the ideal core assignment for our pipeline
    print(f"\n  Ideal HFT Core Assignment (for a {cpu_count}-core system):")
    print(f"  {'Stage':<25} {'Core':<8} {'Priority':<12} {'Notes'}")
    print(f"  {'-'*25} {'-'*8} {'-'*12} {'-'*30}")

    stages = [
        ("Market Data Receiver", 0, "SCHED_FIFO", "Isolated, NOHZ_FULL"),
        ("Order Book", 1, "SCHED_FIFO", "Hot cache, no preemption"),
        ("Strategy Engine", 2, "SCHED_FIFO", "Deterministic, pure function"),
        ("Risk Manager", 3, "SCHED_FIFO", "Fast checks, never bypass"),
        ("Order Sender", 4, "SCHED_FIFO", "Kernel bypass TX"),
        ("Logger / Recovery", 5, "SCHED_OTHER", "Cold path, can be preempted"),
        ("Kill Switch Monitor", 6, "SCHED_FIFO", "Separate, independent"),
        ("OS / Housekeeping", 7, "SCHED_OTHER", "Kernel threads, interrupts"),
    ]

    for name, core, sched, notes in stages:
        core_display = str(core % cpu_count)
        print(f"  {name:<25} {core_display:<8} {sched:<12} {notes}")

    # Demonstrate thread affinity on Linux vs macOS
    print(f"\n  --- Platform-Specific CPU Affinity ---")
    if sys.platform == "linux":
        print(f"  Linux: Using os.sched_setaffinity()")
        try:
            current_affinity = os.sched_getaffinity(0)
            print(f"  Current affinity mask: {sorted(current_affinity)}")
            # Pin current thread to core 0
            os.sched_setaffinity(0, {0})
            print(f"  After pinning to core 0: {sorted(os.sched_getaffinity(0))}")
            # Restore
            os.sched_setaffinity(0, current_affinity)
            print(f"  Restored original affinity")
        except (OSError, AttributeError) as e:
            print(f"  Could not set affinity: {e}")
    elif sys.platform == "darwin":
        print(f"  macOS: No direct CPU pinning API from Python.")
        print(f"  macOS uses 'thread affinity tags' (Mach API) -- advisory only.")
        print(f"  In production HFT, macOS is NOT used for trading systems.")
        print(f"  Linux with isolcpus= kernel parameter is the standard.")
        print(f"")
        print(f"  On Linux, the full isolation setup would be:")
        print(f"    1. Boot kernel with: isolcpus=1-6 nohz_full=1-6 rcu_nocbs=1-6")
        print(f"    2. Move all IRQs to core 0:  echo 1 > /proc/irq/*/smp_affinity")
        print(f"    3. Pin threads: sched_setaffinity(tid, core_mask)")
        print(f"    4. Set SCHED_FIFO: sched_setscheduler(tid, SCHED_FIFO, 99)")
    else:
        print(f"  Platform {sys.platform}: CPU pinning varies by OS")

    # Demonstrate thread naming (useful for profiling)
    print(f"\n  --- Thread Naming for Pipeline Stages ---")
    stage_threads = []
    for name, core, _, _ in stages[:5]:
        t = threading.Thread(target=lambda: None, name=f"HFT-{name.replace(' ', '-')}")
        stage_threads.append(t)
        print(f"  Thread: {t.name} -> would be pinned to core {core % cpu_count}")

    # Show cache effects of pinning
    print(f"\n  --- Why Pinning Matters: Cache Effects ---")
    print(f"  Without pinning (thread migrates between cores):")
    print(f"    - L1 cache miss on every migration: ~4ns penalty")
    print(f"    - L2 cache miss: ~10ns penalty")
    print(f"    - Working set evicted and reloaded on new core")
    print(f"    - TLB flush on migration: ~100+ entries lost")
    print(f"")
    print(f"  With pinning (thread stays on one core):")
    print(f"    - L1 hit rate: >99% for hot data")
    print(f"    - Order book fits in L2 (~256KB for top levels)")
    print(f"    - Strategy state stays in L1 (~32KB)")
    print(f"    - Predictable, repeatable latency")
    print()


# =============================================================================
# DEMO 4: Pipeline Latency Breakdown
# =============================================================================

def demo_latency_breakdown():
    """Measure and display the latency contribution of each pipeline stage.
    Shows how to identify bottlenecks in the trading pipeline."""
    print("=" * 70)
    print("DEMO 4: Pipeline Latency Breakdown - Finding the Bottleneck")
    print("=" * 70)

    NUM_ITERATIONS = 10_000

    # Simulate each stage's processing and measure time
    stage_timings = {}

    # Stage 1: Packet Parse (simulate parsing bytes into struct)
    def simulate_packet_parse():
        data = b'\x00' * 64  # Simulate raw packet
        # Extract fields (simulating struct unpacking)
        bid = int.from_bytes(data[0:8], 'little')
        ask = int.from_bytes(data[8:16], 'little')
        size = int.from_bytes(data[16:24], 'little')
        seq = int.from_bytes(data[24:32], 'little')
        return bid, ask, size, seq

    # Stage 2: Order Book Update (simulate price level lookup + update)
    book = {}
    for i in range(100):
        book[100.0 + i * 0.01] = random.randint(100, 10000)

    def simulate_book_update():
        price = 100.0 + random.randint(0, 99) * 0.01
        book[price] = random.randint(100, 10000)
        best_bid = max(p for p in book if p < 100.50)
        best_ask = min(p for p in book if p >= 100.50)
        return best_bid, best_ask

    # Stage 3: Strategy (simulate EMA calculation + comparison)
    ema_state = {"value": 100.25, "alpha": 0.1}

    def simulate_strategy():
        mid = 100.25 + random.gauss(0, 0.01)
        ema_state["value"] = (ema_state["alpha"] * mid +
                              (1 - ema_state["alpha"]) * ema_state["value"])
        deviation = mid - ema_state["value"]
        return deviation > 0.03 or deviation < -0.03

    # Stage 4: Risk Check (simulate position/rate/price checks)
    position = 0

    def simulate_risk_check():
        nonlocal position
        new_pos = position + random.choice([-100, 100])
        if abs(new_pos) > 500:
            return False
        position = new_pos
        return True

    # Measure each stage
    stages = [
        ("1. Packet Parse", simulate_packet_parse),
        ("2. Order Book Update", simulate_book_update),
        ("3. Strategy Engine", simulate_strategy),
        ("4. Risk Check", simulate_risk_check),
    ]

    print(f"\n  Measuring {NUM_ITERATIONS:,} iterations per stage...")
    print(f"  (Python overhead dominates -- real C++ would be 100x faster)")
    print()

    total_pipeline = 0
    for stage_name, stage_fn in stages:
        times = []
        for _ in range(NUM_ITERATIONS):
            start = time.monotonic_ns()
            stage_fn()
            elapsed = time.monotonic_ns() - start
            times.append(elapsed)

        times.sort()
        # Remove top 1% outliers for cleaner stats
        trimmed = times[:int(len(times) * 0.99)]
        avg_ns = sum(trimmed) / len(trimmed)
        p50 = trimmed[len(trimmed) // 2]
        p99 = times[int(len(times) * 0.99)]
        min_ns = trimmed[0]
        max_ns = trimmed[-1]

        stage_timings[stage_name] = avg_ns
        total_pipeline += avg_ns

        print(f"  {stage_name}:")
        print(f"    Avg:  {avg_ns:>8.0f} ns")
        print(f"    P50:  {p50:>8.0f} ns")
        print(f"    P99:  {p99:>8.0f} ns")
        print(f"    Min:  {min_ns:>8.0f} ns")
        print(f"    Max:  {max_ns:>8.0f} ns")
        print()

    # Pipeline summary
    print(f"  --- Pipeline Summary ---")
    print(f"  Total average pipeline latency: {total_pipeline:,.0f} ns "
          f"({total_pipeline / 1000:.1f} us)")
    print()

    max_stage = max(stage_timings, key=stage_timings.get)
    print(f"  Bottleneck: {max_stage} ({stage_timings[max_stage]:.0f} ns)")
    print()

    # Visual breakdown
    print(f"  Latency Contribution:")
    for name, ns in stage_timings.items():
        pct = (ns / total_pipeline) * 100
        bar = "#" * int(pct / 2)
        print(f"    {name:<25} {bar:<30} {pct:5.1f}% ({ns:.0f} ns)")

    # Compare with real-world numbers
    print(f"\n  --- Real-World Comparison (C++ on Linux) ---")
    real_stages = [
        ("NIC -> Userspace (bypass)", "100-200 ns"),
        ("Packet Parse", "20-50 ns"),
        ("Order Book Update", "50-200 ns"),
        ("Strategy Compute", "100-500 ns"),
        ("Risk Check", "20-50 ns"),
        ("Order Serialize + Send", "50-200 ns"),
        ("Total tick-to-trade", "400-1200 ns"),
    ]
    print(f"  {'Stage':<30} {'Typical Latency'}")
    print(f"  {'-'*30} {'-'*20}")
    for stage, lat in real_stages:
        print(f"  {stage:<30} {lat}")
    print()


# =============================================================================
# DEMO 5: Kill Switch and Safety Mechanisms
# =============================================================================

def demo_kill_switch():
    """Demonstrate the kill switch pattern -- a separate watchdog process
    that can emergency-stop the trading system."""
    print("=" * 70)
    print("DEMO 5: Kill Switch & Safety Mechanisms")
    print("=" * 70)

    print("""
  The kill switch is a CRITICAL safety mechanism in any HFT system.
  It runs as a SEPARATE process (not thread) on a SEPARATE core.

  Architecture:
    +------------------+     heartbeat      +------------------+
    | Trading Process  | ---- (shared  ---> | Kill Switch      |
    | (cores 1-5)      |      memory)       | (core 6)         |
    +------------------+                    +------------------+
           |                                       |
           | orders                           | cancel-all
           v                                       v
    +------------------+                    +------------------+
    |    Exchange      |                    |    Exchange      |
    |  (order entry)   |                    | (drop copy/FIX)  |
    +------------------+                    +------------------+

  Why separate process?
    - If trading process segfaults, kill switch still runs
    - If trading process hangs (infinite loop), kill switch detects
    - Different FIX session -> exchange accepts cancel even if main dead
""")

    # Simulate a kill switch with heartbeat monitoring
    heartbeat_counter = [0]  # Using list for mutability in closure
    kill_triggered = threading.Event()
    trading_active = threading.Event()
    trading_active.set()
    heartbeat_lock = threading.Lock()

    HEARTBEAT_INTERVAL = 0.05   # 50ms between heartbeats
    HEARTBEAT_TIMEOUT = 0.2     # 200ms without heartbeat -> KILL

    def trading_process():
        """Simulates the trading process sending heartbeats."""
        for i in range(20):
            if kill_triggered.is_set():
                break
            # Normal operation: send heartbeat
            with heartbeat_lock:
                heartbeat_counter[0] += 1
            time.sleep(HEARTBEAT_INTERVAL)

            # Simulate a hang after 15 heartbeats
            if i == 14:
                print(f"  [TRADING] Simulating hang at heartbeat {heartbeat_counter[0]}...")
                time.sleep(1.0)  # Hang!
                break

    def kill_switch_monitor():
        """Monitors heartbeats and triggers emergency stop if they cease."""
        last_seen = 0
        last_check_time = time.monotonic()

        while trading_active.is_set() and not kill_triggered.is_set():
            time.sleep(HEARTBEAT_INTERVAL)
            with heartbeat_lock:
                current = heartbeat_counter[0]

            if current > last_seen:
                last_seen = current
                last_check_time = time.monotonic()
            else:
                elapsed = time.monotonic() - last_check_time
                if elapsed > HEARTBEAT_TIMEOUT:
                    print(f"  [KILL SWITCH] TRIGGERED! No heartbeat for "
                          f"{elapsed*1000:.0f}ms (last seen: #{last_seen})")
                    print(f"  [KILL SWITCH] Sending CANCEL ALL to exchange...")
                    print(f"  [KILL SWITCH] Disabling order entry...")
                    kill_triggered.set()
                    return

    print(f"  Starting trading process and kill switch monitor...")
    print(f"  Heartbeat interval: {HEARTBEAT_INTERVAL*1000:.0f}ms")
    print(f"  Kill timeout: {HEARTBEAT_TIMEOUT*1000:.0f}ms")
    print()

    t_trade = threading.Thread(target=trading_process, name="TradingProcess")
    t_kill = threading.Thread(target=kill_switch_monitor, name="KillSwitch")

    t_kill.start()
    t_trade.start()

    t_trade.join(timeout=5)
    trading_active.clear()
    t_kill.join(timeout=5)

    if kill_triggered.is_set():
        print(f"\n  Kill switch activated successfully!")
    else:
        print(f"\n  Trading completed normally (kill switch not needed)")

    # Show the risk check hierarchy
    print(f"\n  --- Defense in Depth: Risk Check Layers ---")
    layers = [
        ("Layer 1: Strategy Self-Check",
         "Strategy limits its own order rate and position",
         "~0 ns (inline)"),
        ("Layer 2: Pre-Trade Risk",
         "Position limits, rate limits, price bands",
         "~50 ns"),
        ("Layer 3: Kill Switch",
         "Heartbeat monitor, emergency cancel-all",
         "~200 ms detection"),
        ("Layer 4: Exchange Risk",
         "Exchange-side position limits, circuit breakers",
         "~1-10 ms"),
        ("Layer 5: Regulatory",
         "Market-wide circuit breakers (LULD, limit up/down)",
         "~seconds"),
    ]

    for name, desc, latency in layers:
        print(f"\n  {name} ({latency})")
        print(f"    {desc}")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("#" * 70)
    print("# Day 73: HFT System Architecture")
    print("# Putting It All Together: The Complete Trading Pipeline")
    print("#" * 70)
    print()

    demos = [
        ("SPSC Ring Buffer", demo_spsc_ring_buffer),
        ("Full HFT Pipeline", demo_full_hft_pipeline),
        ("Core Pinning Concepts", demo_core_pinning_concepts),
        ("Latency Breakdown", demo_latency_breakdown),
        ("Kill Switch", demo_kill_switch),
    ]

    for i, (name, fn) in enumerate(demos, 1):
        try:
            fn()
        except Exception as e:
            print(f"  [Demo {i} ({name}) encountered an error: {e}]")
            import traceback
            traceback.print_exc()
            print()

    print("=" * 70)
    print("ALL DEMOS COMPLETE")
    print("=" * 70)
    print("""
  This is the integration of everything we've learned:
    - Day 60-62: CPU caches, memory ordering -> SPSC ring buffers
    - Day 63-65: Scheduling, core isolation -> pinned pipeline threads
    - Day 66-68: Virtual memory, huge pages -> pre-allocated hot path
    - Day 69-71: Networking, kernel bypass -> NIC to userspace
    - Day 72:    Lock-free data structures -> concurrent order book

  In an HFT interview, you must understand the FULL PICTURE:
    "How does a market data packet become a trade?"

  The answer spans hardware, OS, networking, and application design.
  THAT is what makes HFT systems engineering unique.
    """)


# =============================================================================
# FURTHER READING
# =============================================================================
# - DPDK Programmer's Guide: Poll Mode Driver — the kernel-bypass model in
#   Stage 1: interrupt-free RX/TX descriptor polling, per-core queues, and
#   NUMA-local buffer pools —
#   https://doc.dpdk.org/guides-24.03/prog_guide/poll_mode_drv.html
# - LMAX Disruptor technical paper (Thompson, Barker, Farley) — the SPSC/
#   ring-buffer and single-writer design behind the Disruptor pattern in
#   Section 3 — https://lmax-exchange.github.io/disruptor/files/Disruptor-1.0.pdf
# - LWN: "Low-latency Ethernet device polling" — the SO_BUSY_POLL busy-poll
#   path (Stage 1's non-bypass alternative) and its latency/power tradeoffs
#   — https://lwn.net/Articles/551284/
# =============================================================================
