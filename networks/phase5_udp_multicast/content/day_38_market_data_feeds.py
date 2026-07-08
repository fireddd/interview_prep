"""
Day 38: Market Data Feeds
=========================

Topics Covered:
    1. Exchange Market Data Architecture
    2. A/B Feed Redundancy and Arbitration
    3. Sequence Numbers and Gap Detection
    4. Snapshot vs Incremental Feeds
    5. Order Book Building from Incremental Updates
    6. Market Data Message Types
    7. Line Handlers and Feed Handler Pipelines

=============================================================================
SECTION 1: EXCHANGE MARKET DATA ARCHITECTURE
=============================================================================

Exchanges publish market data as UDP multicast streams. Each instrument
or group of instruments is assigned to a multicast group on a specific
address:port. Subscribers join the relevant groups via IGMP.

    +-------------------+         +----------------------------+
    |    Exchange        |         |     Participant Network    |
    |  Matching Engine   |         |                            |
    |                   |         |   +---------+  +---------+ |
    |  [Order Book]---->|---UDP-->|-->| Feed    |  | Feed    | |
    |                   | Mcast   |   | Handler |  | Handler | |
    |  Generates:       |         |   | (Firm A)|  | (Firm B)| |
    |  - Trades         |         |   +----+----+  +----+----+ |
    |  - Quotes         |         |        |            |       |
    |  - Order updates  |         |   +----v----+  +----v----+ |
    |                   |         |   | Strategy|  | Strategy| |
    +-------------------+         |   | Engine  |  | Engine  | |
                                  |   +---------+  +---------+ |
                                  +----------------------------+

Each exchange defines its own binary wire protocol:
  - Nasdaq: ITCH (market data), OUCH (order entry)
  - CME: MDP 3.0 (market data), iLink (order entry)
  - NYSE: XDP (market data), Pillar (order entry)
  - OPRA: Options market data (all US options exchanges)

INTERVIEW: Q/A
    Q: Why do exchanges use UDP multicast for market data instead of TCP?
    A: TCP is point-to-point -- the exchange would need one TCP connection
       per subscriber, which does not scale (thousands of firms). UDP
       multicast sends one copy of data to the network, and switches/
       routers replicate it to all subscribers. This is O(1) for the
       exchange vs O(N) for TCP. Additionally, TCP retransmission and
       congestion control introduce variable latency, which is
       unacceptable for market data.


=============================================================================
SECTION 2: A/B FEED REDUNDANCY
=============================================================================

Exchanges publish every message on two independent feeds: Feed A and
Feed B. They travel over physically separate network paths. Both feeds
carry identical messages with identical sequence numbers.

    Exchange Matching Engine
         |
    +----+----+
    |         |
    v         v
  Feed A    Feed B
  (Path 1)  (Path 2)
    |         |
    v         v
  +--+--------+--+
  | Feed Arbitrator|
  |  (first wins) |
  +-------+-------+
          |
          v
    Downstream Processing

The arbitrator accepts whichever copy of a given sequence number
arrives first and discards the duplicate. This provides:
  1. Redundancy: if one feed fails, the other continues
  2. Latency reduction: the faster path wins on each message
  3. Gap detection: if both feeds miss a sequence, it is a true gap

INTERVIEW: Q/A
    Q: How does A/B feed arbitration work at the sequence number level?
    A: Each message carries a sequence number. The arbitrator maintains
       the next expected sequence number. When a message arrives (from
       either A or B), if its sequence number equals the expected value,
       the message is accepted and the expected value is incremented.
       If a message arrives with a sequence number already seen, it is
       discarded (duplicate from the other feed). If the sequence number
       is higher than expected, a gap is detected.

    Q: Can Feed A and Feed B have different sequence number spaces?
    A: Typically no -- both feeds share the same sequence number space
       so the arbitrator can directly compare. Some exchanges (like CME
       MDP 3.0) number each feed independently, requiring the arbitrator
       to track two separate sequence states and merge by matching
       message content rather than sequence numbers alone.


=============================================================================
SECTION 3: SEQUENCE NUMBERS AND GAP DETECTION
=============================================================================

Gap detection is critical. A missed message means a stale or incorrect
order book. The recovery workflow:

    Normal:  seq 1, 2, 3, 4, 5, 6, 7 ...
    Gap:     seq 1, 2, 3, _, _, 6, 7 ...  (4 and 5 missing)

    Recovery options:
    1. Wait briefly -- the other feed (A or B) may fill the gap
    2. Request retransmit from the exchange recovery server (TCP)
    3. Request a snapshot and rebuild the book from scratch

    +-------+     Gap detected      +-----------+
    | Normal|----(seq jump)-------->| Wait for  |
    | State |                       | other feed|
    +-------+                       +-----+-----+
       ^                                  |
       |                          timeout |
       |                                  v
       |                          +-----------+
       |    recovered             | Request   |
       +<-------------------------| Snapshot  |
                                  +-----------+

INTERVIEW: Q/A
    Q: What is the difference between a retransmit request and a
       snapshot request?
    A: A retransmit request asks the exchange for specific missed
       messages by sequence number range. A snapshot request asks
       for the full current state of the order book. Retransmit is
       preferred for small gaps (fewer messages to process). Snapshot
       is used when the gap is too large or the feed has been down
       for an extended period, because replaying thousands of
       incremental messages is slower than loading a single snapshot.


=============================================================================
SECTION 4: SNAPSHOT VS INCREMENTAL FEEDS
=============================================================================

Exchanges provide two types of feeds:

    Incremental Feed (real-time):
      - Streams every change as it happens
      - Message types: Add, Modify, Delete, Execute (trade)
      - Must process every message in order to maintain correct state
      - Low latency, small messages

    Snapshot Feed (periodic):
      - Publishes complete order book state at regular intervals
      - Used for initial book building and gap recovery
      - Higher latency, larger messages
      - Cycle: publishes all instruments, then repeats

    Timeline:
    Incremental: |A|M|D|A|E|A|M|A|D|A|E|M|A| ...  (continuous)
    Snapshot:     |====FULL BOOK====|====FULL BOOK====| (periodic)

    Startup procedure:
    1. Join incremental feed, start buffering messages
    2. Wait for snapshot cycle to complete for your instruments
    3. Apply snapshot (this is your baseline book state)
    4. Apply buffered incremental messages with seq > snapshot seq
    5. Now processing in real-time

INTERVIEW: Q/A
    Q: Why can you not just use the snapshot feed for everything?
    A: The snapshot feed has high latency -- it cycles through all
       instruments, so any given instrument might only update every
       few seconds. Incremental updates arrive within microseconds
       of the event. In HFT, you need the incremental feed for
       real-time book state. The snapshot is only for recovery.

    Q: How do you synchronize a snapshot with the incremental feed?
    A: The snapshot includes a sequence number indicating the
       incremental feed state at the time it was generated. After
       applying the snapshot, you discard all buffered incremental
       messages with sequence numbers <= the snapshot sequence number,
       then apply the remaining buffered messages in order.


=============================================================================
SECTION 5: ORDER BOOK BUILDING
=============================================================================

An order book is built from four fundamental message types:

    +----------+--------------------------------------------------+
    | Message  | Action                                           |
    +----------+--------------------------------------------------+
    | ADD      | Insert a new order at a price level (side,       |
    |          | price, quantity, order_id)                        |
    | MODIFY   | Change quantity of an existing order (order_id,  |
    |          | new_qty)                                          |
    | DELETE   | Remove an order entirely (order_id)              |
    | EXECUTE  | Trade occurred -- reduce quantity by fill amount  |
    |          | (order_id, fill_qty); remove if fully filled      |
    +----------+--------------------------------------------------+

    Price-level aggregated book (L2):
                   Bids                    Asks
        +-------+---------+    +-------+---------+
        | Price |   Qty   |    | Price |   Qty   |
        +-------+---------+    +-------+---------+
        |150.05 |   500   |    |150.06 |   300   |  <-- BBO
        |150.04 |   800   |    |150.07 |   450   |
        |150.03 |  1200   |    |150.08 |   600   |
        |150.02 |   400   |    |150.09 |   150   |
        +-------+---------+    +-------+---------+

    Order-level book (L3 / full depth):
      Each price level contains a FIFO queue of individual orders.
      This is what the exchange matching engine maintains internally.

INTERVIEW: Q/A
    Q: What is the difference between L1, L2, and L3 market data?
    A: L1 = best bid/offer (BBO) only -- top of book price and size.
       L2 = price-level aggregated depth -- total size at each price.
       L3 = full order-by-order depth -- every individual order with
       its ID, price, size, and queue position. L3 is the most
       detailed and is needed for accurate queue position estimation
       in HFT.

    Q: Why is queue position important in HFT?
    A: If your order is 5th in the queue at the best bid, you need
       4 orders ahead of you to be filled (or canceled) before you
       get filled. Knowing your queue position lets you estimate fill
       probability and adjust strategy. This requires L3 data and
       careful tracking of every ADD/MODIFY/DELETE/EXECUTE.


=============================================================================
SECTION 6: FEED HANDLER PIPELINE
=============================================================================

A production feed handler is a pipeline of stages:

    NIC --> Receive --> Arbitrate --> Parse --> Update Book --> Notify
     |         |            |           |           |            |
     |    raw bytes    A/B merge   decode msg   apply to     signal
     |    from wire    first-wins  from binary  order book   strategy

    +--------+    +-----------+    +--------+    +--------+    +--------+
    |Receive |    | Arbitrate |    | Parse  |    | Update |    | Notify |
    |  raw   |--->| A/B seq#  |--->| binary |--->| order  |--->| strat  |
    | packets|    | first-wins|    | to msg |    | book   |    | engine |
    +--------+    +-----------+    +--------+    +--------+    +--------+

    In an HFT system, each stage is latency-optimized:
    - Receive: kernel bypass (ef_vi, DPDK), busy-poll
    - Arbitrate: lock-free, branch-free comparison
    - Parse: template-based, zero-copy, compile-time offsets
    - Update: pre-allocated book structures, no malloc
    - Notify: shared memory or direct function call, no queue

INTERVIEW: Q/A
    Q: What is a "line handler" in the context of market data?
    A: A line handler manages a single multicast feed (one
       address:port). It handles socket operations, IGMP joins,
       and delivers raw packets to the feed arbitrator. A feed
       handler typically has multiple line handlers -- one per
       multicast group it subscribes to.

    Q: How do HFT firms reduce feed handler latency?
    A: (1) Kernel bypass to eliminate syscall overhead.
       (2) Busy-polling instead of interrupt-driven I/O.
       (3) CPU pinning and isolation to avoid context switches.
       (4) NUMA-aware memory allocation.
       (5) Pre-parsed message templates (offsets known at compile time).
       (6) Branchless arbitration logic.
       (7) Lock-free data structures for book updates.
"""

import struct
import time
import collections


# =============================================================================
# DEMO 1: A/B Feed Arbitration Simulation
# =============================================================================

def demo_1_ab_feed_arbitration():
    """Simulate A/B feed arbitration with two feeds and first-packet-wins."""
    print("=" * 70)
    print("DEMO 1: A/B Feed Arbitration (First-Packet-Wins)")
    print("=" * 70)

    # Simulate messages arriving on Feed A and Feed B with timestamps.
    # Each tuple: (arrival_time_us, sequence_number, feed_id, payload)
    feed_a_messages = [
        (100, 1, "A", "AAPL ADD BID 150.05 100"),
        (205, 2, "A", "AAPL ADD ASK 150.06 200"),
        (310, 3, "A", "AAPL EXECUTE 150.05 50"),
        # seq 4 dropped on Feed A (simulating packet loss)
        (520, 5, "A", "AAPL ADD BID 150.04 300"),
        (610, 6, "A", "AAPL DELETE BID 150.03"),
    ]

    feed_b_messages = [
        (102, 1, "B", "AAPL ADD BID 150.05 100"),
        (200, 2, "B", "AAPL ADD ASK 150.06 200"),
        (312, 3, "B", "AAPL EXECUTE 150.05 50"),
        (415, 4, "B", "AAPL MODIFY BID 150.05 75"),
        (525, 5, "B", "AAPL ADD BID 150.04 300"),
        (608, 6, "B", "AAPL DELETE BID 150.03"),
    ]

    # Merge both feeds into a single time-ordered stream
    all_messages = sorted(feed_a_messages + feed_b_messages, key=lambda m: m[0])

    # Arbitrator state
    next_expected_seq = 1
    accepted = []
    discarded = []
    stats = {"A_wins": 0, "B_wins": 0, "duplicates": 0}

    print(f"\n{'Time(us)':<10} {'Seq':<5} {'Feed':<6} {'Action':<12} {'Payload'}")
    print("-" * 70)

    for arrival_time, seq, feed, payload in all_messages:
        if seq == next_expected_seq:
            action = "ACCEPTED"
            accepted.append((arrival_time, seq, feed, payload))
            next_expected_seq += 1
            stats[f"{feed}_wins"] += 1
        elif seq < next_expected_seq:
            action = "DISCARDED"
            discarded.append((arrival_time, seq, feed, payload))
            stats["duplicates"] += 1
        else:
            # seq > next_expected: gap detected, but accept anyway and note gap
            action = "ACCEPTED+GAP"
            accepted.append((arrival_time, seq, feed, payload))
            next_expected_seq = seq + 1
            stats[f"{feed}_wins"] += 1

        print(f"{arrival_time:<10} {seq:<5} {feed:<6} {action:<12} {payload}")

    print(f"\n--- Arbitration Summary ---")
    print(f"  Messages accepted:  {len(accepted)}")
    print(f"  Duplicates dropped: {stats['duplicates']}")
    print(f"  Feed A wins:        {stats['A_wins']}")
    print(f"  Feed B wins:        {stats['B_wins']}")
    print(f"  [HFT Note] Feed B won seq 2 and 6 by arriving a few")
    print(f"  microseconds earlier. Feed B also saved us on seq 4")
    print(f"  which was lost on Feed A -- this is why A/B redundancy")
    print(f"  is critical.\n")


# =============================================================================
# DEMO 2: Order Book Building from Incremental Messages
# =============================================================================

def demo_2_order_book_building():
    """Build an order book from ADD, MODIFY, DELETE, EXECUTE messages."""
    print("=" * 70)
    print("DEMO 2: Order Book Building from Incremental Updates")
    print("=" * 70)

    # Order book data structures
    # orders: order_id -> {side, price, qty}
    orders = {}
    # Book levels: price -> total qty (aggregated L2 view)
    bid_levels = {}  # price -> total_qty
    ask_levels = {}  # price -> total_qty

    def add_order(order_id, side, price, qty):
        orders[order_id] = {"side": side, "price": price, "qty": qty}
        levels = bid_levels if side == "BID" else ask_levels
        levels[price] = levels.get(price, 0) + qty
        return f"ADD order {order_id}: {side} {qty}@{price}"

    def modify_order(order_id, new_qty):
        if order_id not in orders:
            return f"MODIFY order {order_id}: NOT FOUND"
        order = orders[order_id]
        levels = bid_levels if order["side"] == "BID" else ask_levels
        old_qty = order["qty"]
        levels[order["price"]] += (new_qty - old_qty)
        order["qty"] = new_qty
        return f"MODIFY order {order_id}: qty {old_qty} -> {new_qty}"

    def delete_order(order_id):
        if order_id not in orders:
            return f"DELETE order {order_id}: NOT FOUND"
        order = orders.pop(order_id)
        levels = bid_levels if order["side"] == "BID" else ask_levels
        levels[order["price"]] -= order["qty"]
        if levels[order["price"]] <= 0:
            del levels[order["price"]]
        return f"DELETE order {order_id}: removed {order['side']} {order['qty']}@{order['price']}"

    def execute_order(order_id, fill_qty):
        if order_id not in orders:
            return f"EXECUTE order {order_id}: NOT FOUND"
        order = orders[order_id]
        levels = bid_levels if order["side"] == "BID" else ask_levels
        order["qty"] -= fill_qty
        levels[order["price"]] -= fill_qty
        result = f"EXECUTE order {order_id}: filled {fill_qty}@{order['price']}"
        if order["qty"] <= 0:
            if levels.get(order["price"], 0) <= 0:
                levels.pop(order["price"], None)
            del orders[order_id]
            result += " (fully filled, removed)"
        return result

    def print_book():
        sorted_bids = sorted(bid_levels.items(), key=lambda x: -x[0])
        sorted_asks = sorted(ask_levels.items(), key=lambda x: x[0])
        print(f"\n    {'Bid Qty':>8}  {'Bid Price':>10}  |  {'Ask Price':<10}  {'Ask Qty':<8}")
        print(f"    {'-'*8}  {'-'*10}  |  {'-'*10}  {'-'*8}")
        max_rows = max(len(sorted_bids), len(sorted_asks))
        for i in range(max_rows):
            bid_str = ""
            ask_str = ""
            if i < len(sorted_bids):
                bp, bq = sorted_bids[i]
                bid_str = f"{bq:>8}  {bp:>10.2f}"
            else:
                bid_str = f"{'':>8}  {'':>10}"
            if i < len(sorted_asks):
                ap, aq = sorted_asks[i]
                ask_str = f"{ap:<10.2f}  {aq:<8}"
            else:
                ask_str = f"{'':>10}  {'':>8}"
            print(f"    {bid_str}  |  {ask_str}")

    # Simulate a sequence of messages
    messages = [
        ("ADD",     (1001, "BID", 150.05, 100)),
        ("ADD",     (1002, "BID", 150.05, 200)),
        ("ADD",     (1003, "BID", 150.04, 300)),
        ("ADD",     (1004, "BID", 150.03, 500)),
        ("ADD",     (1005, "ASK", 150.06, 150)),
        ("ADD",     (1006, "ASK", 150.06, 250)),
        ("ADD",     (1007, "ASK", 150.07, 400)),
        ("ADD",     (1008, "ASK", 150.08, 600)),
        ("EXECUTE", (1001, 100)),
        ("MODIFY",  (1003, 150)),
        ("DELETE",  (1004,)),
        ("ADD",     (1009, "BID", 150.03, 350)),
        ("EXECUTE", (1005, 150)),
    ]

    print("\n--- Processing Incremental Messages ---\n")
    for msg_type, args in messages:
        if msg_type == "ADD":
            result = add_order(*args)
        elif msg_type == "MODIFY":
            result = modify_order(*args)
        elif msg_type == "DELETE":
            result = delete_order(*args)
        elif msg_type == "EXECUTE":
            result = execute_order(*args)
        print(f"  [{msg_type:<8}] {result}")

    print("\n--- Final Order Book (L2 Aggregated View) ---")
    print_book()

    # Show BBO
    if bid_levels and ask_levels:
        best_bid = max(bid_levels.keys())
        best_ask = min(ask_levels.keys())
        spread = best_ask - best_bid
        print(f"\n    BBO: {best_bid:.2f} x {best_ask:.2f}  (spread: {spread:.2f})")
        print(f"    Bid size: {bid_levels[best_bid]}  Ask size: {ask_levels[best_ask]}")

    print(f"\n  [HFT Note] The order book must be rebuilt from scratch if any")
    print(f"  message is missed. A single dropped ADD means a phantom level;")
    print(f"  a dropped DELETE means a stale level. Both corrupt strategy")
    print(f"  signals. This is why gap detection is non-negotiable.\n")


# =============================================================================
# DEMO 3: Gap Detection and Snapshot Recovery Workflow
# =============================================================================

def demo_3_gap_detection_recovery():
    """Simulate gap detection in a feed and snapshot recovery."""
    print("=" * 70)
    print("DEMO 3: Gap Detection and Snapshot Recovery")
    print("=" * 70)

    # Simulate incoming messages with sequence numbers (some missing)
    incoming_a = [1, 2, 3, 6, 7, 8, 11, 12]    # gaps: 4-5, 9-10
    incoming_b = [1, 2, 3, 4, 6, 7, 8, 9, 12]   # gaps: 5, 10-11

    class FeedArbitrator:
        def __init__(self):
            self.next_expected = 1
            self.buffer = {}  # seq -> msg for out-of-order
            self.processed = []
            self.gaps = []
            self.state = "NORMAL"  # NORMAL, GAP_WAIT, RECOVERY

        def receive(self, seq, feed_id):
            if seq < self.next_expected:
                return f"  seq {seq:>3} from {feed_id}: DUPLICATE (already seen)"

            if seq == self.next_expected:
                self.processed.append(seq)
                self.next_expected += 1
                # Drain any buffered messages
                drained = []
                while self.next_expected in self.buffer:
                    self.processed.append(self.next_expected)
                    del self.buffer[self.next_expected]
                    drained.append(self.next_expected)
                    self.next_expected += 1
                result = f"  seq {seq:>3} from {feed_id}: ACCEPTED"
                if drained:
                    result += f" (also drained buffer: {drained})"
                self.state = "NORMAL"
                return result
            else:
                # seq > expected: gap
                self.buffer[seq] = True
                gap_start = self.next_expected
                gap_end = seq - 1
                self.gaps.append((gap_start, gap_end))
                self.state = "GAP_WAIT"
                return (f"  seq {seq:>3} from {feed_id}: GAP DETECTED "
                        f"(missing {gap_start}-{gap_end}), buffered")

    arb = FeedArbitrator()

    # Merge both feeds by time (interleave)
    print("\n--- Phase 1: Processing A/B feeds with arbitration ---\n")
    events = []
    for s in incoming_a:
        events.append((s * 10 + 0, s, "A"))  # A arrives slightly first
    for s in incoming_b:
        events.append((s * 10 + 3, s, "B"))  # B arrives 3us later
    events.sort()

    for _, seq, feed in events:
        result = arb.receive(seq, feed)
        print(result)

    print(f"\n  Processed in order: {arb.processed}")
    print(f"  Next expected: {arb.next_expected}")
    print(f"  Buffered (pending): {sorted(arb.buffer.keys())}")
    print(f"  Gaps encountered: {arb.gaps}")

    # Snapshot recovery
    print(f"\n--- Phase 2: Snapshot Recovery ---\n")
    snapshot_seq = 10  # snapshot covers everything up to seq 10
    snapshot_book = {
        "AAPL": {"bids": [(150.05, 300), (150.04, 150)],
                 "asks": [(150.06, 250), (150.07, 400)]},
    }

    print(f"  Requesting snapshot from exchange recovery server...")
    print(f"  Snapshot received, covers through sequence {snapshot_seq}")
    print(f"  Snapshot contents:")
    for symbol, book in snapshot_book.items():
        print(f"    {symbol}:")
        print(f"      Bids: {book['bids']}")
        print(f"      Asks: {book['asks']}")

    # Apply buffered messages after snapshot
    buffered_after_snapshot = [s for s in sorted(arb.buffer.keys())
                               if s > snapshot_seq]
    print(f"\n  Buffered messages after snapshot seq {snapshot_seq}: "
          f"{buffered_after_snapshot}")
    print(f"  Applying {len(buffered_after_snapshot)} buffered messages...")
    for seq in buffered_after_snapshot:
        print(f"    Applied seq {seq}")

    final_seq = max(buffered_after_snapshot) if buffered_after_snapshot else snapshot_seq
    print(f"\n  Recovery complete. Book is current through seq {final_seq}.")
    print(f"  Resuming normal incremental processing from seq {final_seq + 1}.")

    print(f"\n  [HFT Note] Recovery latency is critical. During recovery,")
    print(f"  the book is stale and the strategy must either halt trading")
    print(f"  or trade conservatively. Firms measure 'time to recovery'")
    print(f"  and optimize snapshot parsing for speed.\n")


# =============================================================================
# DEMO 4: Market Data Message Parsing (Binary Format with struct)
# =============================================================================

def demo_4_binary_message_parsing():
    """Parse simulated binary market data messages using struct."""
    print("=" * 70)
    print("DEMO 4: Binary Market Data Message Parsing")
    print("=" * 70)

    # Define a simplified binary message format:
    #
    # Header (12 bytes):
    #   msg_type:    1 byte  (uint8)   -- 'A'=Add, 'M'=Modify, 'D'=Delete, 'E'=Execute, 'T'=Trade
    #   msg_len:     2 bytes (uint16)  -- total message length
    #   seq_num:     4 bytes (uint32)  -- sequence number
    #   timestamp:   4 bytes (uint32)  -- nanoseconds since midnight (truncated)
    #   flags:       1 byte  (uint8)   -- reserved flags
    #
    # Add Order body (26 bytes):
    #   order_id:    8 bytes (uint64)
    #   side:        1 byte  (char)    -- 'B'=Buy, 'S'=Sell
    #   symbol:      8 bytes (char[8]) -- padded with spaces
    #   price:       4 bytes (uint32)  -- price * 10000 (fixed point)
    #   quantity:    4 bytes (uint32)
    #   padding:     1 byte
    #
    # Trade body (24 bytes):
    #   order_id:    8 bytes (uint64)
    #   symbol:      8 bytes (char[8])
    #   price:       4 bytes (uint32)  -- price * 10000
    #   quantity:    4 bytes (uint32)

    HEADER_FMT = "!BHIQb"
    HEADER_SIZE = struct.calcsize(HEADER_FMT)

    ADD_BODY_FMT = "!Qc8sIIx"
    ADD_BODY_SIZE = struct.calcsize(ADD_BODY_FMT)

    TRADE_BODY_FMT = "!Q8sII"
    TRADE_BODY_SIZE = struct.calcsize(TRADE_BODY_FMT)

    MSG_TYPE_ADD = ord('A')
    MSG_TYPE_TRADE = ord('T')
    MSG_TYPE_DELETE = ord('D')

    DELETE_BODY_FMT = "!Q"
    DELETE_BODY_SIZE = struct.calcsize(DELETE_BODY_FMT)

    print(f"\n--- Message Format Sizes ---")
    print(f"  Header:       {HEADER_SIZE} bytes")
    print(f"  Add body:     {ADD_BODY_SIZE} bytes")
    print(f"  Trade body:   {TRADE_BODY_SIZE} bytes")
    print(f"  Delete body:  {DELETE_BODY_SIZE} bytes")

    # Encode some sample messages
    def encode_add(seq, ts_ns, order_id, side, symbol, price, qty):
        body = struct.pack(ADD_BODY_FMT, order_id, side.encode(),
                           symbol.encode().ljust(8), int(price * 10000), qty)
        header = struct.pack(HEADER_FMT, MSG_TYPE_ADD,
                             HEADER_SIZE + len(body), seq, ts_ns, 0)
        return header + body

    def encode_trade(seq, ts_ns, order_id, symbol, price, qty):
        body = struct.pack(TRADE_BODY_FMT, order_id,
                           symbol.encode().ljust(8), int(price * 10000), qty)
        header = struct.pack(HEADER_FMT, MSG_TYPE_TRADE,
                             HEADER_SIZE + len(body), seq, ts_ns, 0)
        return header + body

    def encode_delete(seq, ts_ns, order_id):
        body = struct.pack(DELETE_BODY_FMT, order_id)
        header = struct.pack(HEADER_FMT, MSG_TYPE_DELETE,
                             HEADER_SIZE + len(body), seq, ts_ns, 0)
        return header + body

    # Create a buffer of encoded messages (simulating a network packet)
    messages = [
        encode_add(1, 34200000000, 100001, "B", "AAPL", 150.0500, 100),
        encode_add(2, 34200000150, 100002, "S", "AAPL", 150.0600, 200),
        encode_trade(3, 34200000300, 100001, "AAPL", 150.0500, 50),
        encode_delete(4, 34200000450, 100002),
        encode_add(5, 34200000600, 100003, "B", "MSFT", 420.2500, 75),
    ]

    wire_data = b"".join(messages)
    print(f"\n  Total wire data: {len(wire_data)} bytes ({len(messages)} messages)")
    print(f"  Hex (first 48 bytes): {wire_data[:48].hex()}")

    # Parse the messages back
    print(f"\n--- Parsing Messages from Wire ---\n")
    offset = 0
    msg_count = 0

    while offset < len(wire_data):
        if offset + HEADER_SIZE > len(wire_data):
            break

        msg_type, msg_len, seq, ts_ns, flags = struct.unpack_from(
            HEADER_FMT, wire_data, offset)

        ts_sec = ts_ns / 1_000_000_000
        ts_str = f"{int(ts_sec // 3600):02d}:{int((ts_sec % 3600) // 60):02d}:{ts_sec % 60:012.9f}"

        body_offset = offset + HEADER_SIZE

        if msg_type == MSG_TYPE_ADD:
            order_id, side, symbol, price_raw, qty = struct.unpack_from(
                ADD_BODY_FMT, wire_data, body_offset)
            price = price_raw / 10000.0
            symbol_str = symbol.decode().strip()
            side_str = "BUY" if side == b'B' else "SELL"
            print(f"  [{seq}] ADD    ts={ts_str}  order={order_id}  "
                  f"{side_str} {qty} {symbol_str} @ {price:.4f}")

        elif msg_type == MSG_TYPE_TRADE:
            order_id, symbol, price_raw, qty = struct.unpack_from(
                TRADE_BODY_FMT, wire_data, body_offset)
            price = price_raw / 10000.0
            symbol_str = symbol.decode().strip()
            print(f"  [{seq}] TRADE  ts={ts_str}  order={order_id}  "
                  f"{qty} {symbol_str} @ {price:.4f}")

        elif msg_type == MSG_TYPE_DELETE:
            (order_id,) = struct.unpack_from(DELETE_BODY_FMT, wire_data, body_offset)
            print(f"  [{seq}] DELETE ts={ts_str}  order={order_id}")

        else:
            print(f"  [{seq}] UNKNOWN type={msg_type}")

        offset += msg_len
        msg_count += 1

    print(f"\n  Parsed {msg_count} messages from {len(wire_data)} bytes")
    print(f"\n  [HFT Note] Real protocols (ITCH 5.0) use fixed-size messages")
    print(f"  with known offsets. This enables zero-copy parsing: read fields")
    print(f"  directly from the receive buffer without copying or allocating.")
    print(f"  Price is stored as integer (price * 10000) to avoid floating-")
    print(f"  point overhead -- all arithmetic stays in integer domain.\n")


# =============================================================================
# DEMO 5: Feed Handler Pipeline
# =============================================================================

def demo_5_feed_handler_pipeline():
    """Simulate a full feed handler pipeline: receive -> arbitrate ->
    parse -> update book -> notify."""
    print("=" * 70)
    print("DEMO 5: Feed Handler Pipeline (End-to-End)")
    print("=" * 70)

    # --- Stage 1: Receive (simulate raw packets from A/B feeds) ---
    # Encoding a minimal binary format for this demo
    # Format per message: seq(4B) + type(1B) + order_id(4B) + side(1B) +
    #                     price(4B, fixed-point) + qty(4B) = 18 bytes
    MSG_FMT = "!IBIcII"
    MSG_SIZE = struct.calcsize(MSG_FMT)

    def encode_msg(seq, mtype, order_id, side, price, qty):
        return struct.pack(MSG_FMT, seq, mtype, order_id,
                           side.encode(), int(price * 10000), qty)

    # Simulate A/B feeds with arrival times
    packets_feed_a = [
        (100, encode_msg(1, ord('A'), 5001, 'B', 100.10, 500)),
        (202, encode_msg(2, ord('A'), 5002, 'S', 100.12, 300)),
        (305, encode_msg(3, ord('A'), 5003, 'B', 100.09, 200)),
        # seq 4 lost on A
        (510, encode_msg(5, ord('A'), 5005, 'B', 100.08, 400)),
        (615, encode_msg(6, ord('E'), 5001, 'B', 100.10, 200)),
    ]
    packets_feed_b = [
        (103, encode_msg(1, ord('A'), 5001, 'B', 100.10, 500)),
        (198, encode_msg(2, ord('A'), 5002, 'S', 100.12, 300)),
        (308, encode_msg(3, ord('A'), 5003, 'B', 100.09, 200)),
        (412, encode_msg(4, ord('A'), 5004, 'S', 100.13, 150)),
        (515, encode_msg(5, ord('A'), 5005, 'B', 100.08, 400)),
        (612, encode_msg(6, ord('E'), 5001, 'B', 100.10, 200)),
    ]

    print(f"\n--- Stage 1: RECEIVE (raw packets from NIC) ---")
    all_packets = [(t, data, "A") for t, data in packets_feed_a] + \
                  [(t, data, "B") for t, data in packets_feed_b]
    all_packets.sort(key=lambda x: x[0])
    print(f"  Received {len(all_packets)} raw packets "
          f"({len(packets_feed_a)} from A, {len(packets_feed_b)} from B)")

    # --- Stage 2: Arbitrate ---
    print(f"\n--- Stage 2: ARBITRATE (A/B first-wins) ---")
    next_seq = 1
    accepted_msgs = []
    buffer = {}

    for arrival_us, raw, feed in all_packets:
        seq = struct.unpack_from("!I", raw, 0)[0]
        if seq < next_seq:
            print(f"  t={arrival_us:>4}us  seq={seq}  feed={feed}  -> DUPLICATE")
            continue
        if seq == next_seq:
            print(f"  t={arrival_us:>4}us  seq={seq}  feed={feed}  -> ACCEPTED")
            accepted_msgs.append((arrival_us, raw))
            next_seq += 1
            while next_seq in buffer:
                accepted_msgs.append(buffer.pop(next_seq))
                print(f"  {'':>14}  seq={next_seq}  {'':>7}  -> DRAINED FROM BUFFER")
                next_seq += 1
        else:
            print(f"  t={arrival_us:>4}us  seq={seq}  feed={feed}  -> BUFFERED (gap, expecting {next_seq})")
            buffer[seq] = (arrival_us, raw)

    # --- Stage 3: Parse ---
    print(f"\n--- Stage 3: PARSE (binary -> structured messages) ---")
    parsed_messages = []
    for arrival_us, raw in accepted_msgs:
        seq, mtype, order_id, side, price_raw, qty = struct.unpack(MSG_FMT, raw)
        msg = {
            "seq": seq,
            "type": chr(mtype),
            "order_id": order_id,
            "side": "BID" if side == b'B' else "ASK",
            "price": price_raw / 10000.0,
            "qty": qty,
            "arrival_us": arrival_us,
        }
        parsed_messages.append(msg)
        type_name = {"A": "ADD", "M": "MODIFY", "D": "DELETE", "E": "EXECUTE"}.get(
            msg["type"], "UNKNOWN")
        print(f"  seq={msg['seq']}  {type_name:<8}  order={msg['order_id']}  "
              f"{msg['side']} {msg['qty']}@{msg['price']:.2f}")

    # --- Stage 4: Update Book ---
    print(f"\n--- Stage 4: UPDATE BOOK ---")
    orders = {}
    bids = {}
    asks = {}

    for msg in parsed_messages:
        levels = bids if msg["side"] == "BID" else asks
        if msg["type"] == "A":
            orders[msg["order_id"]] = {
                "side": msg["side"], "price": msg["price"], "qty": msg["qty"]
            }
            levels[msg["price"]] = levels.get(msg["price"], 0) + msg["qty"]
            print(f"  Book ADD: {msg['side']} {msg['qty']}@{msg['price']:.2f}")
        elif msg["type"] == "E":
            if msg["order_id"] in orders:
                order = orders[msg["order_id"]]
                book_side = bids if order["side"] == "BID" else asks
                fill_qty = msg["qty"]
                order["qty"] -= fill_qty
                book_side[order["price"]] = book_side.get(order["price"], 0) - fill_qty
                if book_side.get(order["price"], 0) <= 0:
                    book_side.pop(order["price"], None)
                if order["qty"] <= 0:
                    del orders[msg["order_id"]]
                print(f"  Book EXEC: filled {fill_qty}@{order['price']:.2f}")

    # Print final book
    sorted_bids = sorted(bids.items(), key=lambda x: -x[0])
    sorted_asks = sorted(asks.items(), key=lambda x: x[0])
    print(f"\n  Final Book:")
    print(f"    {'Bids':>20}  |  Asks")
    print(f"    {'----':>20}  |  ----")
    max_rows = max(len(sorted_bids), len(sorted_asks))
    for i in range(max_rows):
        bid_str = f"{sorted_bids[i][1]}@{sorted_bids[i][0]:.2f}" if i < len(sorted_bids) else ""
        ask_str = f"{sorted_asks[i][1]}@{sorted_asks[i][0]:.2f}" if i < len(sorted_asks) else ""
        print(f"    {bid_str:>20}  |  {ask_str}")

    # --- Stage 5: Notify ---
    print(f"\n--- Stage 5: NOTIFY (signal strategy engine) ---")
    if sorted_bids and sorted_asks:
        best_bid = sorted_bids[0]
        best_ask = sorted_asks[0]
        spread = best_ask[0] - best_bid[0]
        print(f"  BBO Update -> BID {best_bid[1]}@{best_bid[0]:.2f} "
              f"x ASK {best_ask[1]}@{best_ask[0]:.2f}")
        print(f"  Spread: {spread:.4f}")
        print(f"  Signal: {'TIGHT' if spread <= 0.02 else 'WIDE'} spread")

    # Pipeline latency
    if accepted_msgs:
        first_arrival = accepted_msgs[0][0]
        last_processed = accepted_msgs[-1][0]
        print(f"\n  Pipeline processed {len(accepted_msgs)} messages")
        print(f"  First arrival: t={first_arrival}us, Last: t={last_processed}us")

    print(f"\n  [HFT Note] In production, this entire pipeline runs in")
    print(f"  under 1 microsecond on optimized hardware. Each stage is")
    print(f"  a function call (no queues, no threads, no locks). The")
    print(f"  strategy engine receives a callback the instant the book")
    print(f"  changes -- no polling, no batching.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 38: MARKET DATA FEEDS")
    print("=" * 70 + "\n")

    demo_1_ab_feed_arbitration()
    demo_2_order_book_building()
    demo_3_gap_detection_recovery()
    demo_4_binary_message_parsing()
    demo_5_feed_handler_pipeline()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Exchanges publish market data as UDP multicast on A/B redundant
       feeds. Both feeds carry identical messages with identical sequence
       numbers. The feed arbitrator accepts whichever copy arrives first
       (first-packet-wins) and discards the duplicate.

    2. Sequence numbers are the backbone of feed integrity. Every message
       has a monotonically increasing sequence number. A gap (unexpected
       jump) means data loss. Recovery requires either the other feed,
       a retransmit request, or a full snapshot rebuild.

    3. Order books are built from four incremental message types: ADD,
       MODIFY, DELETE, and EXECUTE. Missing any single message corrupts
       the book. L3 (order-by-order) data is needed for queue position
       estimation in HFT strategies.

    4. Snapshot feeds provide periodic full book state for initial
       startup and gap recovery. Synchronization requires matching the
       snapshot sequence number against buffered incremental messages
       and applying only those with higher sequence numbers.

    5. Binary message formats (like ITCH) use fixed-point prices and
       fixed-size fields for zero-copy parsing. Fields are read at
       compile-time-known offsets directly from the receive buffer
       with no allocation or copying.

    6. The feed handler pipeline (receive -> arbitrate -> parse ->
       update book -> notify) runs as a single-threaded, lock-free,
       allocation-free hot path. In production HFT systems, the
       entire pipeline completes in under 1 microsecond per message.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - CME Group — MDP 3.0 Message Specification: a real exchange feed's
#   snapshot vs incremental messages, sequence numbers, and A/B feeds —
#   https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457323107/MDP+3.0+-+Message+Specification
# - Nasdaq TotalView-ITCH 5.0 spec (PDF): the message set and
#   sequencing behind order-book reconstruction from an incremental feed —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHSpecification.pdf
# =============================================================================
