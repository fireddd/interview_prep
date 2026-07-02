"""
Exercise -- Day 73: HFT System Architecture
==============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_73.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A Single-Producer Single-Consumer (SPSC) ring buffer is preferred in
    HFT systems over a mutex-protected queue because:
    A) It can store more data in less memory
    B) It avoids all synchronization overhead by using monotonic cursors
       and memory ordering, achieving bounded worst-case latency
    C) It automatically compresses data before storage
    D) It supports unlimited producers and consumers without locks

Q2: In an HFT pipeline, why are stages (market data parser, strategy,
    order gateway) typically isolated into separate threads pinned to
    dedicated cores?
    A) It allows each stage to use a different programming language
    B) It eliminates inter-stage communication entirely
    C) It prevents cache pollution between stages and provides
       deterministic scheduling by avoiding context switches
    D) It allows stages to run at different clock frequencies

Q3: Kernel bypass networking (DPDK, Solarflare OpenOnload) reduces
    latency compared to standard kernel networking primarily because:
    A) It uses a faster NIC hardware
    B) It eliminates system call overhead, interrupt handling, and
       kernel-space memory copies by mapping NIC buffers directly into
       user space
    C) It compresses packets to reduce transmission time
    D) It uses UDP instead of TCP

Q4: CPU pinning (setting thread affinity) helps HFT latency because:
    A) Pinned threads run at a higher CPU frequency
    B) It guarantees the thread will never be preempted
    C) It keeps the thread's working set in the same core's L1/L2
       cache, avoiding cold-cache penalties from migration
    D) It disables speculative execution for that core

Q5: In market data distribution, multicast is preferred over unicast
    because:
    A) Multicast is encrypted by default, improving security
    B) A single packet from the exchange is delivered to all
       subscribers simultaneously without per-subscriber copies,
       minimizing exchange-side load and ensuring fairness
    C) Multicast supports larger packet sizes than unicast
    D) Multicast packets have priority over unicast in all routers

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  SPSC ring buffers use two monotonically increasing cursors
        (head for writer, tail for reader). With proper memory
        barriers (store-release for head, load-acquire for tail),
        no locks or atomic RMW operations are needed. This gives
        O(1) bounded latency per operation, critical for HFT where
        even rare mutex contention spikes are unacceptable.

Q2 = C  Pinning each pipeline stage to its own core avoids two major
        latency sources: (1) cache pollution -- a context switch to
        an unrelated process evicts the stage's hot cache lines,
        causing cold misses when it resumes; (2) scheduler jitter --
        OS scheduling decisions add unpredictable delays. Dedicated
        cores also allow busy-polling without wasting shared resources.

Q3 = B  Standard kernel networking requires: syscall entry/exit
        (~100-200 ns), interrupt handling, sk_buff allocation,
        protocol stack processing, and memory copies between kernel
        and user space. Kernel bypass maps NIC DMA buffers directly
        into user-space, letting the application poll for packets
        with ~1 us latency vs ~10-50 us through the kernel stack.

Q4 = C  When a thread migrates between cores, its L1/L2 cache
        contents are lost (cold start). Rebuilding a warm cache
        can cost thousands of cycles. CPU pinning via sched_setaffinity
        prevents migration, keeping the thread's working set in the
        same core's private caches. Combined with isolcpus and
        nohz_full, it provides near-bare-metal determinism.

Q5 = B  Exchanges send market data via UDP multicast. One packet is
        sent and the network layer replicates it to all group
        members. This ensures: (1) fairness -- all subscribers
        receive data at the same time; (2) efficiency -- exchange
        sends O(1) packets regardless of subscriber count;
        (3) lower latency -- no per-subscriber TCP connection state
        or retransmission logic.
"""

import os
import sys
import time
import threading
import collections
import queue
import json
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: SPSC Ring Buffer
# =============================================================================
def exercise_1():
    """
    TODO: Implement a fixed-size Single-Producer Single-Consumer ring buffer.

    Requirements:
    1. Class SPSCRingBuffer with capacity (must be power of 2)
    2. Methods:
       - push(item) -> bool: Write item if space available; return False if full
       - pop() -> item or None: Read item if available; return None if empty
       - size() -> int: Current number of items
       - is_empty() -> bool
       - is_full() -> bool
    3. Use a list as the backing store with head/tail indices
    4. Use modular arithmetic (index & (capacity - 1)) for wrap-around
    5. The buffer should work correctly with one producer thread and one
       consumer thread (no locks needed for SPSC)

    Test it:
    - Push 1..10 into a capacity-8 buffer (last 3 should fail)
    - Pop 4 items
    - Push 4 more (should wrap around)
    - Pop all remaining items and verify order

    Return a dict with: capacity, push_results (list of bools),
    popped_items (list), final_size.
    """
    pass


# =============================================================================
# EXERCISE 2: Simple Order Book
# =============================================================================
def exercise_2():
    """
    TODO: Build a simple limit order book.

    Implement an OrderBook class with:
    1. add_order(order_id, side, price, quantity):
       - side is "bid" or "ask"
       - Maintain bids sorted descending by price, asks ascending
       - Orders at the same price level are FIFO
    2. cancel_order(order_id) -> bool:
       - Remove order by ID; return True if found
    3. match() -> list of trades:
       - While best_bid >= best_ask, execute trades
       - A trade is: {"bid_id", "ask_id", "price", "quantity"}
       - Price = the resting order's price (price-time priority)
       - Partial fills: reduce remaining quantity
    4. get_top_of_book() -> {"best_bid": (price, qty), "best_ask": (price, qty)}
    5. get_book_depth(levels=5) -> {"bids": [...], "asks": [...]}

    Test with this sequence:
        add_order("B1", "bid", 100.0, 10)
        add_order("B2", "bid", 101.0, 5)
        add_order("A1", "ask", 102.0, 8)
        add_order("A2", "ask", 99.0, 3)   # This crosses -- should match
        add_order("A3", "ask", 101.0, 7)  # Matches B2, partially fills
        cancel_order("B1")

    Return the list of all trades and the final book state.
    """
    pass


# =============================================================================
# EXERCISE 3: HFT Pipeline with Latency Measurement
# =============================================================================
def exercise_3():
    """
    TODO: Simulate a full HFT pipeline and measure per-stage latency.

    Pipeline stages (simulated with sleep for processing time):
    1. NIC Receive:       ~1 us (parse raw packet)
    2. Market Data Parse: ~2 us (decode FIX/binary protocol)
    3. Strategy Engine:   ~3 us (evaluate signal, make decision)
    4. Risk Check:        ~1 us (pre-trade risk validation)
    5. Order Gateway:     ~1 us (serialize and send order)

    Implement:
    1. A PipelineStage class with name and process_time_us
    2. A Pipeline class that chains stages
    3. Process 20 "market events" through the pipeline
    4. For each event, record:
       - Entry timestamp (time.perf_counter_ns()) at each stage
       - Total tick-to-trade latency
    5. Calculate: min, max, mean, p50, p99 latency for each stage
       and for end-to-end

    Note: Use time.sleep() to simulate processing. Actual measurements
    will include sleep overhead, so focus on the measurement framework.

    Return a dict with per-stage stats and end-to-end stats.
    """
    pass


# =============================================================================
# EXERCISE 4: Simple Matching Engine
# =============================================================================
def exercise_4():
    """
    TODO: Implement a matching engine with price-time priority.

    The matching engine processes incoming orders and immediately
    attempts to match them against the resting order book.

    Rules:
    1. Incoming BUY order matches against resting SELL orders at
       the lowest ask price <= buy price
    2. Incoming SELL order matches against resting BUY orders at
       the highest bid price >= sell price
    3. At the same price level, earlier orders have priority (FIFO)
    4. An incoming order can match against multiple resting orders
       (walking the book)
    5. Any unmatched remainder becomes a resting order

    Implement:
    - process_order(side, price, quantity) -> list of fills
    - Each fill: {"price": float, "quantity": int, "aggressor": str,
                  "passive_id": str}

    Process this sequence and track all fills:
        BUY  100.0  10   (rests -- no asks)
        BUY  101.0   5   (rests)
        SELL 102.0   8   (rests -- no matching bids)
        SELL 100.0  12   (matches: 5@101 from B2, 7@100 from B1; rests 0)
        BUY  102.0  10   (matches: 8@102 from A1; rests 2@102)
        SELL 102.0   5   (matches: 2@102 from B4-remainder; rests 3@102)

    Return: list of all fills, final book state, total volume traded.
    """
    pass


# =============================================================================
# EXERCISE 5: CPU Core Allocation Model
# =============================================================================
def exercise_5():
    """
    TODO: Model CPU core allocation for a trading system.

    Given a 16-core system (cores 0-15), allocate cores for:
    - Cores 0-1:   Reserved for OS/kernel (housekeeping)
    - Core 2:      NIC interrupt handling (IRQ affinity)
    - Core 3:      Market data receiver (busy-poll)
    - Core 4:      Market data parser
    - Core 5:      Strategy engine (most latency-sensitive)
    - Core 6:      Risk engine
    - Core 7:      Order gateway
    - Core 8:      Logging (async)
    - Cores 9-11:  Secondary strategies
    - Cores 12-15: Batch/analytics (low priority)

    Implement:
    1. A CoreAllocation class that maps core IDs to roles
    2. Validation: no core assigned to multiple roles
    3. Optimization analysis:
       - Check NUMA topology (cores 0-7 = NUMA node 0, 8-15 = node 1)
       - Warn if latency-critical path spans NUMA nodes
       - Check if strategy core is adjacent to parser core (shared L2)
       - Report isolation level for each core (isolated, housekeeping, shared)
    4. Generate a recommended isolcpus kernel parameter string
    5. Generate a recommended irqbalance banned-CPU list

    Return the allocation map and all analysis results.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Implement SPSC ring buffer."""

    class SPSCRingBuffer:
        def __init__(self, capacity):
            assert capacity > 0 and (capacity & (capacity - 1)) == 0, \
                "Capacity must be a power of 2"
            self.capacity = capacity
            self.mask = capacity - 1
            self.buffer = [None] * capacity
            self.head = 0  # Next write position (producer)
            self.tail = 0  # Next read position (consumer)

        def push(self, item):
            if self.head - self.tail >= self.capacity:
                return False  # Full
            self.buffer[self.head & self.mask] = item
            self.head += 1
            return True

        def pop(self):
            if self.tail >= self.head:
                return None  # Empty
            item = self.buffer[self.tail & self.mask]
            self.tail += 1
            return item

        def size(self):
            return self.head - self.tail

        def is_empty(self):
            return self.head == self.tail

        def is_full(self):
            return self.head - self.tail >= self.capacity

    rb = SPSCRingBuffer(8)

    # Push 1..10 (last 3 fail because capacity=8 and buffer starts empty)
    push_results = []
    for i in range(1, 11):
        result = rb.push(i)
        push_results.append((i, result))

    print("  SPSC Ring Buffer (capacity=8):")
    print("  Push phase (1..10):")
    for val, ok in push_results:
        status = "ok" if ok else "FULL"
        print(f"    push({val}): {status}")

    # Pop 4
    popped_1 = []
    for _ in range(4):
        popped_1.append(rb.pop())
    print(f"\n  Popped 4 items: {popped_1}")
    print(f"  Size after pop: {rb.size()}")

    # Push 4 more (wrap-around)
    print("\n  Push 4 more (wrap-around):")
    wrap_results = []
    for i in range(11, 15):
        result = rb.push(i)
        wrap_results.append((i, result))
        print(f"    push({i}): {'ok' if result else 'FULL'}")

    # Pop all remaining
    remaining = []
    while not rb.is_empty():
        remaining.append(rb.pop())
    print(f"\n  Remaining items (in order): {remaining}")
    print(f"  Expected: [5, 6, 7, 8, 11, 12, 13, 14]")

    # Threaded test
    print("\n  Threaded producer/consumer test:")
    rb2 = SPSCRingBuffer(1024)
    produced = []
    consumed = []

    def producer():
        for i in range(1000):
            while not rb2.push(i):
                pass  # Busy-wait (spin)
            produced.append(i)

    def consumer():
        for _ in range(1000):
            val = None
            while val is None:
                val = rb2.pop()
            consumed.append(val)

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=consumer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    correct = consumed == list(range(1000))
    print(f"    Produced: {len(produced)}, Consumed: {len(consumed)}")
    print(f"    Order preserved: {correct}")

    return {
        "capacity": 8,
        "push_results": push_results,
        "popped_items": popped_1 + remaining,
        "final_size": rb.size(),
        "threaded_correct": correct,
    }


def solution_2():
    """Build a simple order book."""

    class OrderBook:
        def __init__(self):
            # bids: {price: deque of (order_id, qty)}  -- descending price
            # asks: {price: deque of (order_id, qty)}  -- ascending price
            self.bids = collections.defaultdict(collections.deque)
            self.asks = collections.defaultdict(collections.deque)
            self.order_map = {}  # order_id -> (side, price)

        def add_order(self, order_id, side, price, quantity):
            if side == "bid":
                self.bids[price].append([order_id, quantity])
            else:
                self.asks[price].append([order_id, quantity])
            self.order_map[order_id] = (side, price)

        def cancel_order(self, order_id):
            if order_id not in self.order_map:
                return False
            side, price = self.order_map[order_id]
            book = self.bids if side == "bid" else self.asks
            if price in book:
                book[price] = collections.deque(
                    o for o in book[price] if o[0] != order_id
                )
                if not book[price]:
                    del book[price]
            del self.order_map[order_id]
            return True

        def match(self):
            trades = []
            while self.bids and self.asks:
                best_bid_price = max(self.bids.keys())
                best_ask_price = min(self.asks.keys())
                if best_bid_price < best_ask_price:
                    break

                bid_queue = self.bids[best_bid_price]
                ask_queue = self.asks[best_ask_price]

                bid_order = bid_queue[0]
                ask_order = ask_queue[0]

                trade_qty = min(bid_order[1], ask_order[1])
                # Resting order sets the price (passive side)
                trade_price = best_ask_price

                trades.append({
                    "bid_id": bid_order[0],
                    "ask_id": ask_order[0],
                    "price": trade_price,
                    "quantity": trade_qty,
                })

                bid_order[1] -= trade_qty
                ask_order[1] -= trade_qty

                if bid_order[1] == 0:
                    bid_queue.popleft()
                    if bid_order[0] in self.order_map:
                        del self.order_map[bid_order[0]]
                if ask_order[1] == 0:
                    ask_queue.popleft()
                    if ask_order[0] in self.order_map:
                        del self.order_map[ask_order[0]]

                if not bid_queue:
                    del self.bids[best_bid_price]
                if not ask_queue:
                    del self.asks[best_ask_price]

            return trades

        def get_top_of_book(self):
            best_bid = None
            if self.bids:
                bp = max(self.bids.keys())
                bq = sum(o[1] for o in self.bids[bp])
                best_bid = (bp, bq)

            best_ask = None
            if self.asks:
                ap = min(self.asks.keys())
                aq = sum(o[1] for o in self.asks[ap])
                best_ask = (ap, aq)

            return {"best_bid": best_bid, "best_ask": best_ask}

        def get_book_depth(self, levels=5):
            bid_prices = sorted(self.bids.keys(), reverse=True)[:levels]
            ask_prices = sorted(self.asks.keys())[:levels]
            bids = [(p, sum(o[1] for o in self.bids[p])) for p in bid_prices]
            asks = [(p, sum(o[1] for o in self.asks[p])) for p in ask_prices]
            return {"bids": bids, "asks": asks}

    book = OrderBook()
    all_trades = []

    operations = [
        ("add", "B1", "bid", 100.0, 10),
        ("add", "B2", "bid", 101.0, 5),
        ("add", "A1", "ask", 102.0, 8),
        ("add", "A2", "ask", 99.0, 3),   # Crosses B2@101, B1@100
        ("add", "A3", "ask", 101.0, 7),  # Crosses B2 remainder
        ("cancel", "B1", None, None, None),
    ]

    print("  Order Book Simulation:")
    for op in operations:
        if op[0] == "add":
            _, oid, side, price, qty = op
            book.add_order(oid, side, price, qty)
            print(f"\n    ADD {oid}: {side.upper()} {qty}@{price}")
            trades = book.match()
            if trades:
                all_trades.extend(trades)
                for t in trades:
                    print(f"      TRADE: {t['bid_id']} x {t['ask_id']} "
                          f"-- {t['quantity']}@{t['price']}")
            tob = book.get_top_of_book()
            print(f"      Top of book: {tob}")
        elif op[0] == "cancel":
            oid = op[1]
            result = book.cancel_order(oid)
            print(f"\n    CANCEL {oid}: {'success' if result else 'not found'}")

    depth = book.get_book_depth()
    print(f"\n  Final book depth:")
    print(f"    Bids: {depth['bids']}")
    print(f"    Asks: {depth['asks']}")
    print(f"\n  Total trades: {len(all_trades)}")
    total_volume = sum(t["quantity"] for t in all_trades)
    print(f"  Total volume: {total_volume}")

    return {
        "trades": all_trades,
        "final_book": depth,
        "total_volume": total_volume,
    }


def solution_3():
    """Simulate HFT pipeline with latency measurement."""

    class PipelineStage:
        def __init__(self, name, process_time_us):
            self.name = name
            self.process_time_us = process_time_us
            self.latencies_ns = []

        def process(self, event):
            start = time.perf_counter_ns()
            # Simulate processing time
            time.sleep(self.process_time_us / 1_000_000)
            elapsed = time.perf_counter_ns() - start
            self.latencies_ns.append(elapsed)
            return event

    stages = [
        PipelineStage("NIC Receive", 1),
        PipelineStage("MD Parse", 2),
        PipelineStage("Strategy", 3),
        PipelineStage("Risk Check", 1),
        PipelineStage("Order GW", 1),
    ]

    NUM_EVENTS = 20
    e2e_latencies = []

    print("  HFT Pipeline Latency Measurement:")
    print(f"  Processing {NUM_EVENTS} events through {len(stages)} stages...\n")

    for i in range(NUM_EVENTS):
        event = {"id": i, "symbol": "AAPL", "price": 150.0 + i * 0.01}
        e2e_start = time.perf_counter_ns()
        for stage in stages:
            event = stage.process(event)
        e2e_elapsed = time.perf_counter_ns() - e2e_start
        e2e_latencies.append(e2e_elapsed)

    def calc_stats(latencies):
        s = sorted(latencies)
        n = len(s)
        return {
            "min_us": s[0] / 1000,
            "max_us": s[-1] / 1000,
            "mean_us": sum(s) / n / 1000,
            "p50_us": s[n // 2] / 1000,
            "p99_us": s[int(n * 0.99)] / 1000,
        }

    results = {}
    print(f"    {'Stage':<15} {'Min(us)':>10} {'Mean(us)':>10} {'P50(us)':>10} "
          f"{'P99(us)':>10} {'Max(us)':>10}")
    print(f"    {'-'*15} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10}")
    for stage in stages:
        stats = calc_stats(stage.latencies_ns)
        results[stage.name] = stats
        print(f"    {stage.name:<15} {stats['min_us']:>10.1f} {stats['mean_us']:>10.1f} "
              f"{stats['p50_us']:>10.1f} {stats['p99_us']:>10.1f} {stats['max_us']:>10.1f}")

    e2e_stats = calc_stats(e2e_latencies)
    results["end_to_end"] = e2e_stats
    print(f"    {'END-TO-END':<15} {e2e_stats['min_us']:>10.1f} "
          f"{e2e_stats['mean_us']:>10.1f} {e2e_stats['p50_us']:>10.1f} "
          f"{e2e_stats['p99_us']:>10.1f} {e2e_stats['max_us']:>10.1f}")

    ideal_us = sum(s.process_time_us for s in stages)
    print(f"\n    Ideal tick-to-trade: {ideal_us} us")
    print(f"    Measured mean:      {e2e_stats['mean_us']:.1f} us")
    print(f"    Overhead:           {e2e_stats['mean_us'] - ideal_us:.1f} us "
          f"(sleep granularity + measurement)")

    return results


def solution_4():
    """Implement a matching engine with price-time priority."""

    class MatchingEngine:
        def __init__(self):
            self.bids = collections.defaultdict(collections.deque)
            self.asks = collections.defaultdict(collections.deque)
            self.order_counter = 0

        def process_order(self, side, price, quantity):
            self.order_counter += 1
            order_id = f"{'B' if side == 'buy' else 'A'}{self.order_counter}"
            fills = []
            remaining = quantity

            if side == "buy":
                # Match against asks, lowest price first
                while remaining > 0 and self.asks:
                    best_ask = min(self.asks.keys())
                    if best_ask > price:
                        break
                    ask_queue = self.asks[best_ask]
                    while remaining > 0 and ask_queue:
                        passive = ask_queue[0]
                        fill_qty = min(remaining, passive["qty"])
                        fills.append({
                            "price": best_ask,
                            "quantity": fill_qty,
                            "aggressor": order_id,
                            "passive_id": passive["id"],
                        })
                        remaining -= fill_qty
                        passive["qty"] -= fill_qty
                        if passive["qty"] == 0:
                            ask_queue.popleft()
                    if not ask_queue:
                        del self.asks[best_ask]
                if remaining > 0:
                    self.bids[price].append({"id": order_id, "qty": remaining})
            else:
                # Match against bids, highest price first
                while remaining > 0 and self.bids:
                    best_bid = max(self.bids.keys())
                    if best_bid < price:
                        break
                    bid_queue = self.bids[best_bid]
                    while remaining > 0 and bid_queue:
                        passive = bid_queue[0]
                        fill_qty = min(remaining, passive["qty"])
                        fills.append({
                            "price": best_bid,
                            "quantity": fill_qty,
                            "aggressor": order_id,
                            "passive_id": passive["id"],
                        })
                        remaining -= fill_qty
                        passive["qty"] -= fill_qty
                        if passive["qty"] == 0:
                            bid_queue.popleft()
                    if not bid_queue:
                        del self.bids[best_bid]
                if remaining > 0:
                    self.asks[price].append({"id": order_id, "qty": remaining})

            return order_id, fills

        def get_book(self):
            bids = sorted(
                [(p, sum(o["qty"] for o in q)) for p, q in self.bids.items()],
                reverse=True
            )
            asks = sorted(
                [(p, sum(o["qty"] for o in q)) for p, q in self.asks.items()]
            )
            return {"bids": bids, "asks": asks}

    engine = MatchingEngine()
    all_fills = []
    total_volume = 0

    orders = [
        ("buy",  100.0, 10),
        ("buy",  101.0,  5),
        ("sell", 102.0,  8),
        ("sell", 100.0, 12),
        ("buy",  102.0, 10),
        ("sell", 102.0,  5),
    ]

    print("  Matching Engine:")
    for side, price, qty in orders:
        oid, fills = engine.process_order(side, price, qty)
        all_fills.extend(fills)
        fill_vol = sum(f["quantity"] for f in fills)
        total_volume += fill_vol

        print(f"\n    ORDER {oid}: {side.upper()} {qty}@{price}")
        if fills:
            for f in fills:
                print(f"      FILL: {f['quantity']}@{f['price']} "
                      f"(aggressor={f['aggressor']}, passive={f['passive_id']})")
        else:
            print(f"      No match -- resting on book")

        book = engine.get_book()
        bid_str = ", ".join(f"{q}@{p}" for p, q in book["bids"]) or "empty"
        ask_str = ", ".join(f"{q}@{p}" for p, q in book["asks"]) or "empty"
        print(f"      Book: [{bid_str}] | [{ask_str}]")

    print(f"\n  Summary:")
    print(f"    Total fills: {len(all_fills)}")
    print(f"    Total volume: {total_volume}")
    print(f"    Final book: {engine.get_book()}")

    return {
        "fills": all_fills,
        "total_volume": total_volume,
        "final_book": engine.get_book(),
    }


def solution_5():
    """Model CPU core allocation for a trading system."""

    NUMA_NODES = {0: list(range(0, 8)), 1: list(range(8, 16))}

    # Shared L2 pairs (hypothetical: adjacent cores share L2)
    L2_PAIRS = [(i, i + 1) for i in range(0, 16, 2)]

    allocation = collections.OrderedDict([
        (0,  {"role": "OS/kernel",     "category": "housekeeping", "critical": False}),
        (1,  {"role": "OS/kernel",     "category": "housekeeping", "critical": False}),
        (2,  {"role": "NIC IRQ",       "category": "network",      "critical": True}),
        (3,  {"role": "MD receiver",   "category": "fast_path",    "critical": True}),
        (4,  {"role": "MD parser",     "category": "fast_path",    "critical": True}),
        (5,  {"role": "Strategy",      "category": "fast_path",    "critical": True}),
        (6,  {"role": "Risk engine",   "category": "fast_path",    "critical": True}),
        (7,  {"role": "Order gateway", "category": "fast_path",    "critical": True}),
        (8,  {"role": "Logging",       "category": "support",      "critical": False}),
        (9,  {"role": "Strategy 2",    "category": "secondary",    "critical": False}),
        (10, {"role": "Strategy 3",    "category": "secondary",    "critical": False}),
        (11, {"role": "Strategy 4",    "category": "secondary",    "critical": False}),
        (12, {"role": "Analytics",     "category": "batch",        "critical": False}),
        (13, {"role": "Analytics",     "category": "batch",        "critical": False}),
        (14, {"role": "Analytics",     "category": "batch",        "critical": False}),
        (15, {"role": "Analytics",     "category": "batch",        "critical": False}),
    ])

    # Analysis
    print("  CPU Core Allocation (16-core system):")
    print(f"    {'Core':>4} {'NUMA':>4} {'Role':<18} {'Category':<15} {'Critical'}")
    print(f"    {'-'*4} {'-'*4} {'-'*18} {'-'*15} {'-'*8}")
    for core, info in allocation.items():
        numa = 0 if core in NUMA_NODES[0] else 1
        crit = "YES" if info["critical"] else ""
        print(f"    {core:>4} {numa:>4} {info['role']:<18} "
              f"{info['category']:<15} {crit}")

    # NUMA analysis
    print("\n  NUMA Analysis:")
    fast_path_cores = [c for c, i in allocation.items() if i["category"] == "fast_path"]
    fast_path_numa = set(0 if c in NUMA_NODES[0] else 1 for c in fast_path_cores)
    if len(fast_path_numa) == 1:
        print(f"    Fast path cores {fast_path_cores} all on NUMA node "
              f"{fast_path_numa.pop()} -- GOOD")
    else:
        print(f"    WARNING: Fast path spans NUMA nodes -- cross-node latency!")

    # L2 sharing analysis
    print("\n  L2 Cache Sharing (adjacent pairs):")
    for a, b in L2_PAIRS:
        if a in allocation and b in allocation:
            role_a = allocation[a]["role"]
            role_b = allocation[b]["role"]
            shared = "shared L2"
            benefit = ""
            if {role_a, role_b} & {"MD parser", "Strategy"}:
                if {role_a, role_b} == {"MD parser", "Strategy"}:
                    benefit = " <-- optimal: parser feeds strategy"
            print(f"    Cores {a}-{b}: {role_a} + {role_b} ({shared}){benefit}")

    # Generate isolcpus
    isolated = [c for c, i in allocation.items()
                if i["category"] in ("fast_path", "network")]
    isolcpus_str = ",".join(str(c) for c in sorted(isolated))
    print(f"\n  Recommended kernel parameters:")
    print(f"    isolcpus={isolcpus_str}")
    print(f"    nohz_full={isolcpus_str}")
    print(f"    rcu_nocbs={isolcpus_str}")

    # irqbalance banned CPUs
    banned = [c for c, i in allocation.items()
              if i["category"] in ("fast_path",) and i["role"] != "NIC IRQ"]
    banned_mask = 0
    for c in banned:
        banned_mask |= (1 << c)
    print(f"\n  irqbalance IRQBALANCE_BANNED_CPULIST={','.join(str(c) for c in banned)}")
    print(f"  irqbalance ban mask: 0x{banned_mask:04x}")

    return {
        "allocation": {c: i["role"] for c, i in allocation.items()},
        "isolcpus": isolcpus_str,
        "fast_path_numa_ok": len(fast_path_numa) <= 1,
        "banned_cpus": banned,
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 73: HFT SYSTEM ARCHITECTURE")
    print("=" * 60)

    print("\n--- Solution 1: SPSC Ring Buffer ---")
    solution_1()

    print("\n--- Solution 2: Order Book ---")
    solution_2()

    print("\n--- Solution 3: HFT Pipeline Latency ---")
    solution_3()

    print("\n--- Solution 4: Matching Engine ---")
    solution_4()

    print("\n--- Solution 5: CPU Core Allocation ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
