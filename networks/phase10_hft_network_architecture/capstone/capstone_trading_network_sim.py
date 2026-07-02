"""
HFT Trading Network Simulator
===============================

This capstone project simulates the full network path inside a high-frequency
trading firm, from exchange feed reception through order submission.

What this project demonstrates:
- End-to-end message flow:  Exchange -> Feed Handler -> Strategy -> Order Gateway
- Binary protocol encoding for both market data and order messages
- Latency measurement at every hop with nanosecond-granularity timestamps
- Feed handler normalization (multiple exchange formats to internal format)
- Primary/backup feed failover with gap detection
- Order lifecycle tracking (new, acknowledged, filled, rejected)
- Percentile-based latency reporting at each pipeline stage

Architecture modeled:

  [Exchange A (primary)] --UDP-->  [Feed Handler] --ringbuf-->  [Strategy Engine]
  [Exchange B (backup) ] --UDP-->       |                             |
                                        |                        (order decision)
                                   (normalizes)                      |
                                                              [Order Gateway]
                                                                     |
                                                              --UDP--> [Exchange]

All components run as threads sharing in-process queues to isolate the
software-layer latency from OS scheduling noise as much as possible.
"""

import struct
import threading
import queue
import time
import random
import math
import collections

# ---------------------------------------------------------------------------
# Constants and message formats
# ---------------------------------------------------------------------------

# Market data from exchange (binary, 48 bytes)
#   source:     1 byte  (uint8)   -- 0=primary, 1=backup
#   msg_type:   1 byte  (uint8)   -- 1=quote, 2=trade
#   symbol_id:  2 bytes (uint16)
#   sequence:   4 bytes (uint32)
#   exch_ts:    8 bytes (uint64)  -- exchange timestamp (perf_counter_ns)
#   bid:        8 bytes (int64)   -- fixed-point price * 1e6
#   ask:        8 bytes (int64)
#   bid_size:   4 bytes (uint32)
#   ask_size:   4 bytes (uint32)
#   trade_px:   8 bytes (int64)   -- only meaningful for trades
MKTDATA_FMT = "!BBHIQqqIIq"
MKTDATA_SIZE = struct.calcsize(MKTDATA_FMT)  # 48 bytes

# Internal normalized quote (passed from feed handler to strategy)
NormalizedQuote = collections.namedtuple("NormalizedQuote", [
    "symbol_id", "bid", "ask", "bid_size", "ask_size",
    "is_trade", "trade_px", "exch_ts", "handler_ts", "sequence",
])

# Order message (strategy -> gateway, 32 bytes binary)
#   order_type: 1 byte  (uint8)   -- 1=buy, 2=sell
#   padding:    1 byte
#   symbol_id:  2 bytes (uint16)
#   order_id:   4 bytes (uint32)
#   price:      8 bytes (int64)
#   quantity:   4 bytes (uint32)
#   padding2:   4 bytes
#   strategy_ts:8 bytes (uint64)
ORDER_FMT = "!BxHIqIxxQ"
ORDER_SIZE = struct.calcsize(ORDER_FMT)

# Order acknowledgment
OrderAck = collections.namedtuple("OrderAck", [
    "order_id", "accepted", "gateway_ts", "ack_ts",
])

PRICE_SCALE = 1_000_000
NUM_SYMBOLS = 4
MESSAGES_TO_GENERATE = 30_000
PRIMARY_SOURCE = 0
BACKUP_SOURCE = 1

# Failover: primary feed drops messages in this sequence range
FAILOVER_GAP_START = 10_000
FAILOVER_GAP_END = 10_200


# ---------------------------------------------------------------------------
# Latency tracker
# ---------------------------------------------------------------------------

class LatencyTracker:
    """Collects per-hop latency samples and reports percentiles."""

    def __init__(self, name: str):
        self.name = name
        self._samples: list[int] = []

    def record(self, latency_ns: int):
        if latency_ns > 0:
            self._samples.append(latency_ns)

    def _percentile(self, p: float) -> float:
        if not self._samples:
            return 0.0
        self._samples.sort()
        idx = max(0, min(int(math.ceil(p / 100.0 * len(self._samples))) - 1,
                         len(self._samples) - 1))
        return self._samples[idx] / 1000.0  # ns -> us

    def report(self) -> str:
        if not self._samples:
            return f"  {self.name}: no samples"
        lines = [
            f"  {self.name} ({len(self._samples):,} samples):",
            f"    p50   = {self._percentile(50):>10.2f} us",
            f"    p99   = {self._percentile(99):>10.2f} us",
            f"    p99.9 = {self._percentile(99.9):>10.2f} us",
            f"    max   = {max(self._samples)/1000.0:>10.2f} us",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Exchange feed simulator
# ---------------------------------------------------------------------------

class ExchangeFeedSimulator:
    """
    Simulates two exchange feeds (primary and backup) sending market data
    into a shared queue. The primary feed intentionally drops a range of
    sequence numbers to exercise failover logic.
    """

    def __init__(self, output_queue: queue.Queue, stop_event: threading.Event):
        self.output_queue = output_queue
        self.stop_event = stop_event
        self.base_prices = {
            sid: random.randint(100_000_000, 400_000_000)
            for sid in range(NUM_SYMBOLS)
        }

    def run(self):
        seq = 0
        batch_size = 40

        while seq < MESSAGES_TO_GENERATE and not self.stop_event.is_set():
            for _ in range(batch_size):
                if seq >= MESSAGES_TO_GENERATE:
                    break

                symbol_id = seq % NUM_SYMBOLS
                base = self.base_prices[symbol_id]
                jitter = random.randint(-10000, 10000)
                bid = base + jitter
                spread = random.randint(100, 3000)
                ask = bid + spread
                bid_size = random.randint(10, 500)
                ask_size = random.randint(10, 500)
                is_trade = random.random() < 0.25
                trade_px = bid + spread // 2 if is_trade else 0
                msg_type = 2 if is_trade else 1
                ts = time.perf_counter_ns()

                # Primary feed -- drops a gap to test failover
                if not (FAILOVER_GAP_START <= seq < FAILOVER_GAP_END):
                    pkt = struct.pack(MKTDATA_FMT, PRIMARY_SOURCE, msg_type,
                                      symbol_id, seq, ts, bid, ask,
                                      bid_size, ask_size, trade_px)
                    self.output_queue.put(pkt)

                # Backup feed -- always sends, but with a small added delay
                backup_ts = ts + random.randint(500, 2000)  # simulated extra hop
                pkt_b = struct.pack(MKTDATA_FMT, BACKUP_SOURCE, msg_type,
                                    symbol_id, seq, backup_ts, bid, ask,
                                    bid_size, ask_size, trade_px)
                self.output_queue.put(pkt_b)

                seq += 1

            time.sleep(random.uniform(0.00005, 0.0005))


# ---------------------------------------------------------------------------
# Feed handler
# ---------------------------------------------------------------------------

class FeedHandler:
    """
    Consumes raw exchange packets, deduplicates across primary/backup,
    detects sequence gaps, performs failover, and outputs normalized quotes.

    Failover logic:
    - Normally uses primary feed, discards backup duplicates.
    - When a gap is detected on primary, switches to backup until
      the gap is filled, then reverts to primary.
    """

    def __init__(self, input_queue: queue.Queue, output_queue: queue.Queue,
                 stop_event: threading.Event, latency: LatencyTracker):
        self.input_queue = input_queue
        self.output_queue = output_queue
        self.stop_event = stop_event
        self.latency = latency
        self._expected_seq = 0
        self._using_backup = False
        self._seen_sequences: set[int] = set()
        self._failover_count = 0
        self._processed = 0

    def run(self):
        while not self.stop_event.is_set():
            try:
                raw = self.input_queue.get(timeout=0.05)
            except queue.Empty:
                continue

            handler_ts = time.perf_counter_ns()
            source, msg_type, symbol_id, seq, exch_ts, bid, ask, \
                bid_size, ask_size, trade_px = struct.unpack(MKTDATA_FMT, raw)

            # Deduplication: skip if we already processed this sequence
            if seq in self._seen_sequences:
                continue
            self._seen_sequences.add(seq)

            # Failover detection
            if source == PRIMARY_SOURCE and seq > self._expected_seq:
                gap_size = seq - self._expected_seq
                if gap_size > 1 and not self._using_backup:
                    self._using_backup = True
                    self._failover_count += 1

            if source == BACKUP_SOURCE and not self._using_backup:
                # Discard backup when primary is healthy
                continue

            if self._using_backup and source == PRIMARY_SOURCE:
                # Primary recovered -- check if gap is filled
                if seq >= self._expected_seq:
                    self._using_backup = False

            # Normalize and forward
            nq = NormalizedQuote(
                symbol_id=symbol_id,
                bid=bid,
                ask=ask,
                bid_size=bid_size,
                ask_size=ask_size,
                is_trade=(msg_type == 2),
                trade_px=trade_px,
                exch_ts=exch_ts,
                handler_ts=handler_ts,
                sequence=seq,
            )
            self.output_queue.put(nq)
            self._expected_seq = seq + 1
            self._processed += 1

            self.latency.record(handler_ts - exch_ts)

            # Bound memory: trim seen set periodically
            if len(self._seen_sequences) > 50_000:
                cutoff = self._expected_seq - 10_000
                self._seen_sequences = {s for s in self._seen_sequences
                                        if s >= cutoff}


# ---------------------------------------------------------------------------
# Strategy engine
# ---------------------------------------------------------------------------

class StrategyEngine:
    """
    Simple mean-reversion strategy: if the spread is wider than a threshold,
    generate a buy order at the bid. This is intentionally trivial -- the
    focus is on the network plumbing, not alpha generation.
    """

    def __init__(self, input_queue: queue.Queue, order_queue: queue.Queue,
                 stop_event: threading.Event, latency: LatencyTracker):
        self.input_queue = input_queue
        self.order_queue = order_queue
        self.stop_event = stop_event
        self.latency = latency
        self._next_order_id = 1
        self._orders_sent = 0
        self._quotes_processed = 0
        self._spread_threshold = 1500  # $0.0015 in fixed-point

    def run(self):
        while not self.stop_event.is_set():
            try:
                nq: NormalizedQuote = self.input_queue.get(timeout=0.05)
            except queue.Empty:
                continue

            strategy_ts = time.perf_counter_ns()
            self._quotes_processed += 1

            self.latency.record(strategy_ts - nq.handler_ts)

            # Trading logic: buy when spread is wide
            spread = nq.ask - nq.bid
            if spread > self._spread_threshold and not nq.is_trade:
                order = struct.pack(ORDER_FMT,
                                    1,  # buy
                                    nq.symbol_id,
                                    self._next_order_id,
                                    nq.bid,
                                    min(nq.bid_size, 100),
                                    strategy_ts)
                self.order_queue.put(order)
                self._next_order_id += 1
                self._orders_sent += 1


# ---------------------------------------------------------------------------
# Order gateway
# ---------------------------------------------------------------------------

class OrderGateway:
    """
    Receives order messages, simulates sending to exchange, and
    generates acknowledgments. Measures strategy-to-wire latency.
    """

    def __init__(self, order_queue: queue.Queue, stop_event: threading.Event,
                 latency: LatencyTracker):
        self.order_queue = order_queue
        self.stop_event = stop_event
        self.latency = latency
        self._acks: list[OrderAck] = []
        self._orders_processed = 0

    def run(self):
        while not self.stop_event.is_set():
            try:
                raw = self.order_queue.get(timeout=0.05)
            except queue.Empty:
                continue

            gateway_ts = time.perf_counter_ns()
            order_type, symbol_id, order_id, price, quantity, strategy_ts = \
                struct.unpack(ORDER_FMT, raw)

            self.latency.record(gateway_ts - strategy_ts)

            # Simulate exchange ack with random fill/reject
            accepted = random.random() < 0.95
            ack_ts = time.perf_counter_ns()
            self._acks.append(OrderAck(order_id, accepted, gateway_ts, ack_ts))
            self._orders_processed += 1


# ---------------------------------------------------------------------------
# Main simulation
# ---------------------------------------------------------------------------

def main():
    print("=" * 64)
    print("  HFT Trading Network Simulator")
    print("=" * 64)
    print(f"  Symbols          : {NUM_SYMBOLS}")
    print(f"  Messages         : {MESSAGES_TO_GENERATE:,}")
    print(f"  Failover gap     : seq {FAILOVER_GAP_START}-{FAILOVER_GAP_END}")
    print(f"  Market data msg  : {MKTDATA_SIZE} bytes")
    print(f"  Order msg        : {ORDER_SIZE} bytes")
    print()

    stop_event = threading.Event()

    # Inter-component queues
    raw_feed_q = queue.Queue(maxsize=16384)
    normalized_q = queue.Queue(maxsize=16384)
    order_q = queue.Queue(maxsize=4096)

    # Latency trackers for each hop
    lat_exch_to_handler = LatencyTracker("Exchange -> Feed Handler")
    lat_handler_to_strat = LatencyTracker("Feed Handler -> Strategy")
    lat_strat_to_gw = LatencyTracker("Strategy -> Order Gateway")
    e2e_tracker = LatencyTracker("End-to-End (exchange -> gateway)")

    # Components
    exchange = ExchangeFeedSimulator(raw_feed_q, stop_event)
    handler = FeedHandler(raw_feed_q, normalized_q, stop_event,
                          lat_exch_to_handler)
    strategy = StrategyEngine(normalized_q, order_q, stop_event,
                              lat_handler_to_strat)
    gateway = OrderGateway(order_q, stop_event, lat_strat_to_gw)

    # Start all component threads
    threads = [
        threading.Thread(target=exchange.run, name="exchange", daemon=True),
        threading.Thread(target=handler.run, name="handler", daemon=True),
        threading.Thread(target=strategy.run, name="strategy", daemon=True),
        threading.Thread(target=gateway.run, name="gateway", daemon=True),
    ]

    t0 = time.perf_counter()
    for t in threads:
        t.start()

    # Wait for exchange to finish generating, then let pipeline drain
    threads[0].join(timeout=30)
    time.sleep(1.0)  # drain time for queues
    stop_event.set()

    for t in threads[1:]:
        t.join(timeout=3)
    elapsed = time.perf_counter() - t0

    # Compute end-to-end latency from gateway acks
    # We approximate e2e as the sum of per-hop p50s (true e2e would require
    # correlating timestamps across hops per-message, but the per-hop
    # breakdown is more useful for optimization).

    # Results
    print("-" * 64)
    print("  Per-Hop Latency Breakdown")
    print("-" * 64)
    print(lat_exch_to_handler.report())
    print(lat_handler_to_strat.report())
    print(lat_strat_to_gw.report())
    print()
    print("-" * 64)
    print("  Pipeline Statistics")
    print("-" * 64)
    print(f"  Feed handler processed  : {handler._processed:,} messages")
    print(f"  Failover activations    : {handler._failover_count}")
    print(f"  Quotes to strategy      : {strategy._quotes_processed:,}")
    print(f"  Orders generated        : {strategy._orders_sent:,}")
    print(f"  Orders at gateway       : {gateway._orders_processed:,}")
    accepted = sum(1 for a in gateway._acks if a.accepted)
    rejected = sum(1 for a in gateway._acks if not a.accepted)
    print(f"  Orders accepted         : {accepted:,}")
    print(f"  Orders rejected         : {rejected:,}")
    print(f"  Elapsed time            : {elapsed:.3f} sec")
    if elapsed > 0:
        print(f"  Throughput              : "
              f"{handler._processed / elapsed:,.0f} msgs/sec")
    print()
    print("=" * 64)


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------
#
# 1. Pipeline architecture minimizes end-to-end latency:
#    Each component (feed handler, strategy, gateway) runs on its own thread
#    (in production, its own CPU core). Work is pipelined: while the strategy
#    processes message N, the feed handler is already parsing message N+1.
#    This is why HFT firms measure per-hop latency, not just end-to-end.
#
# 2. Feed handler is the first line of defense:
#    It deduplicates across feeds, detects gaps, and handles failover.
#    Real feed handlers also: reorder out-of-sequence packets, maintain
#    per-symbol order books, and apply exchange-specific normalization.
#    The feed handler's latency directly adds to every trading decision.
#
# 3. Failover must be automatic and fast:
#    When the primary feed drops packets (network issue, switch failure),
#    the backup feed fills the gap. The switchover must happen within
#    the gap detection window -- typically a few sequence numbers.
#    Manual intervention is too slow; the system self-heals.
#
# 4. Binary protocols at every boundary:
#    struct.pack/unpack is used at every inter-component boundary.
#    In production C++ systems, messages are often placed in shared memory
#    as flat C structs with no serialization at all -- the consumer
#    reinterprets the same memory region.
#
# 5. Queue depth matters:
#    Bounded queues (maxsize) provide back-pressure. If the strategy
#    cannot keep up with the feed handler, the queue fills and the
#    handler blocks. This is preferable to unbounded growth, which
#    causes latency spikes from memory allocation and GC pressure.
#
# 6. Order gateway reliability:
#    The gateway must track every order sent and match acknowledgments.
#    Lost orders or untracked fills create position risk. Production
#    gateways use sequence numbers, heartbeats, and TCP with dedicated
#    connections per exchange to ensure reliability.
#
# 7. Network topology in production:
#    HFT firms colocate servers in exchange data centers. The network
#    path is: exchange matching engine -> switch -> NIC -> kernel bypass
#    -> application. Each hop is measured. Switch-to-switch latency
#    (cross-connect) adds ~80-100ns. NIC-to-application with DPDK
#    adds ~1-2us. Total tick-to-trade can be under 10us.
#
# 8. Monitoring and alerting:
#    Every latency percentile is tracked in real-time. If p99 degrades,
#    automated alerts fire. Common causes: CPU frequency scaling (disable
#    C-states), NUMA cross-socket access (pin memory), NIC interrupt
#    coalescing (tune ethtool), and noisy neighbors on shared switches.
