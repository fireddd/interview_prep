"""
================================================================================
  DAY 75 - MARKET DATA ARCHITECTURE: FROM RAW FEED TO TRADEABLE SIGNAL
================================================================================

Market data is the lifeblood of any trading system. This session covers the
complete pipeline from receiving raw exchange feeds to producing a tradeable
internal representation: feed handling, normalization, distribution, NBBO
consolidation, order book building, and gap detection.

================================================================================
  THE MARKET DATA PIPELINE
================================================================================

  +-----------------------------------------------------------------------+
  |                    EXCHANGE A                EXCHANGE B                |
  |                    (e.g., NYSE)              (e.g., Nasdaq)           |
  |                                                                       |
  |  Feed A-Primary   Feed A-Secondary   Feed B-Primary  Feed B-Secondary|
  |     (ITCH)           (ITCH)            (PILLAR)        (PILLAR)      |
  +------|----------------|----------------|----------------|-------------+
         |                |                |                |
         v                v                v                v
  +------+----------------+----------------+----------------+------+
  |                  FEED HANDLER LAYER                            |
  |                                                                |
  |  +-------------------+          +-------------------+          |
  |  | Feed Handler A    |          | Feed Handler B    |          |
  |  | - A/B arbitration |          | - A/B arbitration |          |
  |  | - Protocol decode |          | - Protocol decode |          |
  |  | - Seq# validation |          | - Seq# validation |          |
  |  | - Gap detection   |          | - Gap detection   |          |
  |  +--------+----------+          +--------+----------+          |
  |           |                              |                     |
  +-----------|------------------------------|---------------------+
              |                              |
              v                              v
  +-----------+------------------------------+---------------------+
  |                 NORMALIZATION LAYER                             |
  |                                                                |
  |  Convert exchange-specific formats to internal representation  |
  |  - Normalize symbol names (AAPL, AAPL.N, AAPL US -> "AAPL")   |
  |  - Normalize price format (fixed-point, decimal places)        |
  |  - Normalize quantity (round lots, odd lots)                   |
  |  - Normalize timestamps (exchange time -> internal clock)      |
  |  - Add venue tag (NYSE, NASDAQ, BATS, etc.)                    |
  |                                                                |
  +-----------------------+----------------------------------------+
                          |
                          v
  +-----------------------+----------------------------------------+
  |              DISTRIBUTION LAYER (Internal Pub/Sub)             |
  |                                                                |
  |  +----------+  +----------+  +----------+  +----------+       |
  |  | Strategy | | Strategy  | | Risk      | | Logging   |       |
  |  | Engine 1 | | Engine 2  | | Monitor   | | System    |       |
  |  +----------+  +----------+  +----------+  +----------+       |
  |                                                                |
  |  Transport: Shared memory / DPDK ring / kernel bypass UDP      |
  |  Topology: Fan-out from normalizer to all consumers            |
  +----------------------------------------------------------------+

  +-----------------------------------------------------------------+
  |              CONSOLIDATION LAYER                                |
  |                                                                 |
  |  Combine feeds from all venues to compute:                      |
  |  - NBBO (National Best Bid and Offer)                           |
  |  - Consolidated volume                                          |
  |  - Cross-venue arbitrage signals                                |
  |  - BBO per venue                                                |
  +-----------------------------------------------------------------+

================================================================================
  FEED HANDLERS: PARSING RAW EXCHANGE FEEDS
================================================================================

A feed handler's job is to:
  1. Receive raw bytes from the network (typically UDP multicast)
  2. Decode the exchange-specific binary protocol
  3. Validate message integrity (sequence numbers, checksums)
  4. Arbitrate between A/B feeds
  5. Output normalized market data events

Performance requirements (HFT-grade):
  - Parse latency: < 100 ns per message
  - Throughput: > 10 million messages/second
  - Gap detection: immediate (within same message batch)
  - Recovery: < 1 ms for sequence gaps

  ITCH message processing (simplified):

  Raw bytes from NIC:
  +----+----+----+----+----+----+----+----+----+----+----+
  | Len|Type|Stk |Tmst|RefN|Side| Qty| Sym      |Price |
  +----+----+----+----+----+----+----+----+----+----+----+
     2    1   2    6    8    1    4    8       4    = 36 bytes

  Parse method: Struct overlay (zero-copy)
    - Cast buffer pointer to typed struct
    - Access fields by offset (no string parsing, no allocation)
    - Convert network byte order (big-endian) inline
    - Total: ~20-50 ns including byte-order conversion

================================================================================
  NORMALIZATION: UNIFIED INTERNAL REPRESENTATION
================================================================================

Different exchanges use different:
  - Symbol formats: "AAPL" vs "AAPL.N" vs "AAPL US Equity"
  - Price formats: integer * 10^-4 vs integer * 10^-8 vs float
  - Timestamp formats: nanoseconds since midnight vs epoch ns
  - Side encoding: 'B'/'S' vs 1/2 vs 'BUY'/'SELL'
  - Message types: AddOrder vs OrderAdd vs NewOrder

The normalizer maps all of these to a single internal format:

  Internal Market Data Event:
  +----------------------------------------------------------+
  | Field          | Type       | Size  | Description         |
  +----------------+------------+-------+---------------------+
  | event_type     | uint8      | 1B    | ADD/MOD/DEL/TRADE   |
  | venue_id       | uint8      | 1B    | Exchange identifier |
  | symbol_id      | uint32     | 4B    | Internal symbol ID  |
  | order_id       | uint64     | 8B    | Exchange order ref  |
  | side           | uint8      | 1B    | 0=Bid, 1=Ask       |
  | price          | int64      | 8B    | Price * 10^8        |
  | quantity        | uint32     | 4B    | Shares/contracts    |
  | timestamp_ns   | uint64     | 8B    | Nanoseconds (local) |
  | exchange_ts    | uint64     | 8B    | Exchange timestamp  |
  | flags          | uint16     | 2B    | Bitfield flags      |
  +----------------+------------+-------+---------------------+
  | Total:                      | 45B   | Cache-line friendly |
  +----------------------------------------------------------+

  Design decisions:
  - Fixed-point price (int64 * 10^-8): avoids floating-point issues
  - Pre-mapped symbol_id: symbol lookup is O(1) array index, not hash
  - Cache-line aligned: 45 bytes fits in one 64-byte cache line
  - No strings: everything is numeric for CPU-friendly processing

================================================================================
  DISTRIBUTION: INTERNAL PUB/SUB
================================================================================

After normalization, market data must reach all consumers with minimal
latency and no data loss. Common approaches:

  1. SHARED MEMORY RING BUFFER (lowest latency):
     - Single producer (normalizer) writes to shared memory region
     - Multiple consumers read from the same region (lock-free)
     - Latency: ~30-100 ns from write to consumer read
     - Limitation: consumers must be on the same server

     Producer ---> [ Ring Buffer in shared memory ] ---> Consumer 1
                                                    ---> Consumer 2
                                                    ---> Consumer 3

  2. KERNEL BYPASS UDP MULTICAST:
     - For distribution across servers
     - Uses DPDK or ef_vi to bypass kernel
     - Latency: ~200-500 ns server-to-server
     - Supports fan-out to many consumers

  3. IPC / UNIX DOMAIN SOCKETS:
     - Simple, reliable
     - Higher latency (~1-5 us)
     - Good for non-latency-critical consumers (logging, monitoring)

  Ring buffer design (SPSC - Single Producer Single Consumer):

  Memory layout:
  +------+------+------+------+------+------+------+------+
  | Slot | Slot | Slot | Slot | Slot | Slot | Slot | Slot |
  |  0   |  1   |  2   |  3   |  4   |  5   |  6   |  7   |
  +------+------+------+------+------+------+------+------+
     ^                    ^
     |                    |
   Read ptr             Write ptr
   (consumer)           (producer)

  - Producer advances write pointer after writing
  - Consumer advances read pointer after reading
  - No locks needed (atomic load/store of pointers)
  - Buffer size must be power of 2 (bitwise AND for wrap-around)

================================================================================
  CONSOLIDATION: COMPUTING NBBO
================================================================================

NBBO (National Best Bid and Offer) is the best bid and ask price across
ALL venues for a given security. Computing NBBO requires:

  1. Maintaining per-venue BBO (Best Bid/Offer)
  2. Comparing across venues whenever any venue updates
  3. Publishing the new NBBO if it changed

  Venue BBOs:
  +---------+--------+--------+--------+---------+
  | Venue   | Bid    | BidSz  | Ask    | AskSz   |
  +---------+--------+--------+--------+---------+
  | NYSE    | 150.10 | 300    | 150.12 | 200     |
  | NASDAQ  | 150.11 | 500    | 150.13 | 400     |  <-- Best bid
  | BATS    | 150.09 | 200    | 150.11 | 100     |  <-- Best ask
  | IEX     | 150.10 | 100    | 150.12 | 300     |
  +---------+--------+--------+--------+---------+

  NBBO = Best Bid: 150.11 (NASDAQ, 500)
         Best Ask: 150.11 (BATS, 100)
         Spread:  0.00 (locked market!)

  When is NBBO violated?
  - Trade-through: executing at a price worse than NBBO (Reg NMS violation)
  - Locked market: best bid = best ask (requires action to resolve)
  - Crossed market: best bid > best ask (arbitrage opportunity)

================================================================================
  ORDER BOOK BUILDING
================================================================================

The order book represents all resting orders at each price level.
Built from incremental messages:

  Message types:
  - ADD:    New order placed at price/qty  -> add to book
  - MODIFY: Existing order changed         -> update qty (loses priority)
  - DELETE: Order cancelled                -> remove from book
  - TRADE:  Order executed (partial/full)  -> reduce qty, maybe remove

  Book structure (price-level aggregated):

  ASK SIDE (sorted ascending by price):
    150.15  |  800 shares  |  3 orders
    150.14  |  400 shares  |  2 orders
    150.13  |  200 shares  |  1 order
    150.12  |  600 shares  |  4 orders
    ---------+--------------+-----------  <-- spread
    150.11  |  500 shares  |  3 orders
    150.10  |  300 shares  |  2 orders
    150.09  |  100 shares  |  1 order
    150.08  |  700 shares  |  5 orders
  BID SIDE (sorted descending by price):

  Data structures:
  - Price levels: Sorted array or red-black tree (O(log n) insert/delete)
  - Orders at each level: Doubly-linked list (O(1) insert/delete)
  - Order lookup: Hash map from order_id to order node (O(1) lookup)

  For HFT, the hot path is updating the top of book (BBO):
  - Use a flat array indexed by price tick for O(1) access
  - Price tick = (price - min_price) / tick_size
  - Works because tick count is bounded (~100K ticks for most instruments)

================================================================================
  SNAPSHOT VS. INCREMENTAL FEEDS
================================================================================

  INCREMENTAL FEED:
  - Stream of individual changes (add/modify/delete/trade)
  - Must process every message in order to maintain correct state
  - If you miss a message, your book is WRONG (stale state)
  - Low bandwidth per message, but continuous stream

  SNAPSHOT FEED:
  - Complete state of the order book at a point in time
  - Used for:
    (a) Initial book build on startup
    (b) Recovery after a gap in the incremental feed
  - High bandwidth (entire book in one burst)
  - Published periodically (every few seconds) or on request

  Recovery procedure after a gap:

  Time --->
  |--------- Incremental feed ----------|
  |  OK  |  OK  | GAP! | ??? | ???  |   |
                    |                    |
                    v                    |
              Request snapshot           |
                    |                    |
                    v                    |
              Receive snapshot           |
              (book state at T=x)       |
                    |                    |
                    v                    |
              Apply incrementals         |
              with seq# > snapshot       |
              seq# to catch up           |
                    |                    |
                    v                    |
              Book is now correct        |
              Resume normal processing   |

================================================================================
  SEQUENCE NUMBER GAP DETECTION
================================================================================

Every exchange feed message has a monotonically increasing sequence number.
Gap detection is the first line of defense against data loss.

  Expected: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
  Received: 1, 2, 3, 4, 7, 8, 9, 10       <-- Gap: 5, 6 missing!

  Detection algorithm:
    next_expected = 1
    for each message:
        if message.seq_num == next_expected:
            process(message)
            next_expected += 1
        elif message.seq_num > next_expected:
            # GAP DETECTED: missing seq_nums [next_expected, message.seq_num)
            handle_gap(next_expected, message.seq_num)
            buffer(message)  # Don't process out of order
        else:
            # Duplicate or old message (seq < expected)
            discard(message)

  Gap handling strategies:
  1. Wait briefly (~100 us) for out-of-order delivery
  2. Check alternate feed (B feed) for the missing messages
  3. Request retransmission from exchange (adds latency)
  4. Request snapshot and rebuild (nuclear option)

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: Design a feed handler for Nasdaq ITCH. What are the key components?
A1: (1) UDP multicast receiver with kernel bypass (ef_vi or DPDK) to
    minimize receive latency. (2) A/B feed arbitrator that tracks sequence
    numbers on both feeds independently and processes whichever arrives
    first. (3) Binary message parser using struct overlays -- cast the
    receive buffer to a typed struct pointer for zero-copy access.
    (4) Gap detector that immediately flags missing sequence numbers.
    (5) Output queue (lock-free ring buffer) that passes normalized events
    to downstream consumers. All hot-path code runs on an isolated CPU
    core with interrupts disabled. No memory allocation on the hot path.

Q2: Why use fixed-point instead of floating-point for prices?
A2: Floating-point (IEEE 754) cannot exactly represent many decimal values.
    For example, 0.1 in float is 0.100000001490116... This causes:
    (1) Comparison failures: price == 150.10 might be false.
    (2) Accumulated rounding errors in P&L calculation.
    (3) Different results on different hardware/compilers.
    Fixed-point (integer * 10^-N) has exact decimal representation,
    deterministic comparison, and consistent cross-platform behavior.
    Price * 10^8 gives sub-penny precision with no rounding issues.

Q3: How would you compute NBBO with minimum latency?
A3: Maintain a per-venue BBO cache (small array indexed by venue_id).
    On each update from any venue: (1) Update that venue's BBO entry.
    (2) Scan all venue BBOs to find the new national best. Since venue
    count is small (15-20 US equity venues), this linear scan is faster
    than maintaining a sorted structure. The scan touches ~20 cache lines
    -- about 100-200 ns. Alternatively, maintain a max-heap for bids and
    min-heap for asks, updated on each venue BBO change.

Q4: What is the difference between L1, L2, and L3 market data?
A4: L1 (Level 1): Best bid and ask (BBO) only -- price and size at top
    of book. Cheapest, sufficient for many strategies.
    L2 (Level 2): Multiple price levels of depth (e.g., top 5 or 10
    levels). Shows supply/demand distribution near the spread.
    L3 (Level 3): Full order-by-order book -- every individual order at
    every price level, with order IDs. Required for queue position
    estimation and sophisticated microstructure strategies. Highest
    bandwidth, highest cost, highest parsing load.

Q5: How do you handle a sequence gap on the incremental feed?
A5: Immediate response: (1) Mark the book as potentially stale.
    (2) Buffer subsequent messages (do not process out of order).
    (3) Check the B feed for the missing messages (may arrive shortly).
    (4) If not recovered within ~100 us, request retransmission from the
    exchange (most have a retransmission facility). (5) If retransmission
    fails, request a snapshot and rebuild the book from scratch, then
    apply buffered incrementals with seq# > snapshot. (6) Alert operations.
    The key principle: never trade on a stale book.

Q6: Why use shared memory ring buffers for internal distribution?
A6: Shared memory ring buffers (SPSC or SPMC) provide the lowest possible
    inter-process communication latency -- typically 30-100 ns. The producer
    writes to memory, and consumers read from the same physical pages.
    No system calls, no context switches, no copies. The ring buffer
    structure with atomic sequence counters provides lock-free operation.
    The tradeoff is that all processes must be on the same physical server,
    which is fine for colocated HFT systems where all components run on
    one or two servers.

Q7: How would you build an order book that can handle 10M updates/second?
A7: (1) Use a flat price-level array indexed by tick offset from a base
    price. For a stock at $150 with $0.01 ticks, 10,000 ticks covers
    $100-$200 -- a small array with O(1) access. (2) At each price level,
    maintain order count and total quantity (no per-order tracking unless
    L3 is needed). (3) Keep a cached BBO pointer that is updated only
    when the top-of-book changes. (4) All data structures fit in L1/L2
    cache. (5) Process updates with struct overlays -- no memory
    allocation, no string parsing. (6) Pin the processing thread to an
    isolated core. This achieves ~50-100 ns per update.
"""

import struct
import time
import array
from collections import defaultdict
from typing import Dict, List, Optional, Tuple


# =============================================================================
# DEMO 1: Feed Handler with Binary Protocol Parsing
# =============================================================================

def demo_feed_handler():
    """
    Simulate a feed handler that parses binary market data messages
    (ITCH-like format), validates sequence numbers, and detects gaps.
    """
    print("=" * 70)
    print("DEMO 1: Feed Handler with Binary Protocol Parsing")
    print("=" * 70)

    # Define ITCH-like message types
    MSG_ADD_ORDER = 0x41      # 'A' - Add Order
    MSG_EXECUTE = 0x45        # 'E' - Order Executed
    MSG_CANCEL = 0x58         # 'X' - Order Cancel
    MSG_REPLACE = 0x55        # 'U' - Order Replace
    MSG_TRADE = 0x50          # 'P' - Trade (non-cross)

    MSG_NAMES = {
        MSG_ADD_ORDER: "ADD_ORDER",
        MSG_EXECUTE: "EXECUTE",
        MSG_CANCEL: "CANCEL",
        MSG_REPLACE: "REPLACE",
        MSG_TRADE: "TRADE",
    }

    # Binary message format (simplified ITCH Add Order):
    # Struct: type(1) + seq(4) + timestamp(8) + order_ref(8) + side(1) + qty(4) + symbol(8) + price(4)
    ADD_ORDER_FMT = "!B I Q Q c I 8s I"
    ADD_ORDER_SIZE = struct.calcsize(ADD_ORDER_FMT)

    def encode_add_order(seq: int, timestamp_ns: int, order_ref: int,
                         side: str, qty: int, symbol: str, price_ticks: int) -> bytes:
        return struct.pack(
            ADD_ORDER_FMT,
            MSG_ADD_ORDER,
            seq,
            timestamp_ns,
            order_ref,
            side.encode(),
            qty,
            symbol.encode().ljust(8, b' '),
            price_ticks,
        )

    def decode_add_order(data: bytes) -> dict:
        fields = struct.unpack(ADD_ORDER_FMT, data)
        return {
            "msg_type": MSG_NAMES.get(fields[0], f"0x{fields[0]:02X}"),
            "seq_num": fields[1],
            "timestamp_ns": fields[2],
            "order_ref": fields[3],
            "side": fields[4].decode(),
            "quantity": fields[5],
            "symbol": fields[6].decode().strip(),
            "price_ticks": fields[7],
            "price": fields[7] / 10000.0,
        }

    # Generate a stream of messages
    messages = []
    import random
    random.seed(73)

    base_time = 34_200_000_000_000  # 9:30 AM in nanoseconds since midnight
    for seq in range(1, 21):
        symbol = random.choice(["AAPL", "MSFT", "GOOGL", "AMZN", "META"])
        side = random.choice(["B", "S"])
        qty = random.choice([100, 200, 500, 1000])
        price = random.randint(14000, 16000)  # $140.00 - $160.00 in ticks
        order_ref = 1000000 + seq

        msg = encode_add_order(seq, base_time + seq * 1000, order_ref,
                               side, qty, symbol, price)
        messages.append(msg)

    # Simulate some gaps (remove messages 7 and 8)
    gap_messages = messages[:6] + messages[8:]  # Skip seq 7 and 8

    print(f"\n  Message format: {ADD_ORDER_SIZE} bytes per Add Order message")
    print(f"  Generated {len(messages)} messages, simulating gap (seq 7, 8 missing)")
    print(f"\n  Processing feed:")
    print(f"  {'Seq':>5s}  {'Type':>12s}  {'Symbol':>6s}  {'Side':>4s}  {'Qty':>6s}  {'Price':>8s}  {'Status'}")
    print(f"  {'-'*5}  {'-'*12}  {'-'*6}  {'-'*4}  {'-'*6}  {'-'*8}  {'-'*15}")

    # Feed handler state
    next_expected_seq = 1
    gaps_detected = []
    messages_processed = 0
    parse_times = []

    for raw_msg in gap_messages:
        start = time.perf_counter_ns()
        decoded = decode_add_order(raw_msg)
        parse_time = time.perf_counter_ns() - start
        parse_times.append(parse_time)

        seq = decoded["seq_num"]
        status = ""

        if seq == next_expected_seq:
            status = "OK"
            next_expected_seq += 1
            messages_processed += 1
        elif seq > next_expected_seq:
            gap_start = next_expected_seq
            gap_end = seq - 1
            gaps_detected.append((gap_start, gap_end))
            status = f"GAP [{gap_start}-{gap_end}]"
            next_expected_seq = seq + 1
            messages_processed += 1
        else:
            status = "DUPLICATE (discard)"

        print(f"  {seq:>5d}  {decoded['msg_type']:>12s}  {decoded['symbol']:>6s}"
              f"  {decoded['side']:>4s}  {decoded['quantity']:>6d}"
              f"  {decoded['price']:>8.2f}  {status}")

    avg_parse = sum(parse_times) / len(parse_times)
    print(f"\n  Feed handler statistics:")
    print(f"    Messages processed: {messages_processed}")
    print(f"    Gaps detected:      {len(gaps_detected)}")
    for gap_start, gap_end in gaps_detected:
        count = gap_end - gap_start + 1
        print(f"      Seq {gap_start}-{gap_end} ({count} messages missing)")
    print(f"    Avg parse time:     {avg_parse:.0f} ns/message")
    print(f"    Message size:       {ADD_ORDER_SIZE} bytes")
    print()


# =============================================================================
# DEMO 2: Market Data Normalizer
# =============================================================================

def demo_normalizer():
    """
    Demonstrate normalizing market data from multiple exchange formats
    into a unified internal representation.
    """
    print("=" * 70)
    print("DEMO 2: Market Data Normalizer")
    print("=" * 70)

    # Simulated exchange-specific formats
    class NasdaqITCHOrder:
        """Nasdaq ITCH format: symbol padded to 8, price in 1/10000."""
        def __init__(self, symbol: str, side: str, qty: int, price_ticks: int,
                     order_ref: int, timestamp_ns: int):
            self.symbol = symbol.ljust(8)
            self.side = side           # 'B' or 'S'
            self.qty = qty
            self.price_ticks = price_ticks   # price * 10000
            self.order_ref = order_ref
            self.timestamp_ns = timestamp_ns
            self.exchange = "NASDAQ"

    class NYSEPillarOrder:
        """NYSE Pillar format: symbol variable length, price in 1/100000000."""
        def __init__(self, symbol: str, side_code: int, qty: int,
                     price_int: int, order_id: int, source_time_ns: int):
            self.symbol = symbol
            self.side_code = side_code    # 1=Buy, 2=Sell
            self.qty = qty
            self.price_int = price_int    # price * 10^8
            self.order_id = order_id
            self.source_time_ns = source_time_ns
            self.exchange = "NYSE"

    class BATSBOEOrder:
        """BATS/CBOE BOE format: symbol padded to 6, price in 1/10000."""
        def __init__(self, symbol: str, side_char: str, qty: int,
                     price_bats: int, token: int, timestamp_ns: int):
            self.symbol = symbol.ljust(6)
            self.side_char = side_char    # '1'=Buy, '2'=Sell
            self.qty = qty
            self.price_bats = price_bats  # price * 10000
            self.token = token
            self.timestamp_ns = timestamp_ns
            self.exchange = "BATS"

    # Internal normalized format
    SIDE_BID = 0
    SIDE_ASK = 1
    EVENT_ADD = 1
    EVENT_MODIFY = 2
    EVENT_DELETE = 3
    EVENT_TRADE = 4

    VENUE_IDS = {"NYSE": 1, "NASDAQ": 2, "BATS": 3, "IEX": 4, "ARCA": 5}

    class NormalizedEvent:
        """Internal normalized market data event -- 45 bytes."""
        __slots__ = ("event_type", "venue_id", "symbol_id", "order_id",
                     "side", "price_fixed", "quantity", "timestamp_ns",
                     "exchange_ts")

        PRICE_SCALE = 10 ** 8  # All prices stored as int * 10^-8

        def __init__(self):
            self.event_type = 0
            self.venue_id = 0
            self.symbol_id = 0
            self.order_id = 0
            self.side = 0
            self.price_fixed = 0
            self.quantity = 0
            self.timestamp_ns = 0
            self.exchange_ts = 0

        @property
        def price(self) -> float:
            return self.price_fixed / self.PRICE_SCALE

    # Symbol mapping (pre-loaded at startup)
    SYMBOL_MAP = {"AAPL": 1, "MSFT": 2, "GOOGL": 3, "AMZN": 4, "META": 5}

    def normalize_nasdaq(order: NasdaqITCHOrder) -> NormalizedEvent:
        evt = NormalizedEvent()
        evt.event_type = EVENT_ADD
        evt.venue_id = VENUE_IDS[order.exchange]
        evt.symbol_id = SYMBOL_MAP.get(order.symbol.strip(), 0)
        evt.order_id = order.order_ref
        evt.side = SIDE_BID if order.side == 'B' else SIDE_ASK
        evt.price_fixed = order.price_ticks * (10 ** 4)  # ticks are * 10^4, need * 10^8
        evt.quantity = order.qty
        evt.exchange_ts = order.timestamp_ns
        evt.timestamp_ns = time.time_ns()
        return evt

    def normalize_nyse(order: NYSEPillarOrder) -> NormalizedEvent:
        evt = NormalizedEvent()
        evt.event_type = EVENT_ADD
        evt.venue_id = VENUE_IDS[order.exchange]
        evt.symbol_id = SYMBOL_MAP.get(order.symbol.strip(), 0)
        evt.order_id = order.order_id
        evt.side = SIDE_BID if order.side_code == 1 else SIDE_ASK
        evt.price_fixed = order.price_int  # Already in * 10^8 format
        evt.quantity = order.qty
        evt.exchange_ts = order.source_time_ns
        evt.timestamp_ns = time.time_ns()
        return evt

    def normalize_bats(order: BATSBOEOrder) -> NormalizedEvent:
        evt = NormalizedEvent()
        evt.event_type = EVENT_ADD
        evt.venue_id = VENUE_IDS[order.exchange]
        evt.symbol_id = SYMBOL_MAP.get(order.symbol.strip(), 0)
        evt.order_id = order.token
        evt.side = SIDE_BID if order.side_char == '1' else SIDE_ASK
        evt.price_fixed = order.price_bats * (10 ** 4)
        evt.quantity = order.qty
        evt.exchange_ts = order.timestamp_ns
        evt.timestamp_ns = time.time_ns()
        return evt

    # Create sample orders from different exchanges
    test_orders = [
        NasdaqITCHOrder("AAPL", "B", 100, 1501100, 5001, 34200000001000),
        NYSEPillarOrder("AAPL", 2, 200, 15012000000, 6001, 34200000002000),
        BATSBOEOrder("AAPL", "1", 300, 1501000, 7001, 34200000003000),
        NasdaqITCHOrder("MSFT", "S", 500, 4200500, 5002, 34200000004000),
        NYSEPillarOrder("GOOGL", 1, 150, 17505000000, 6002, 34200000005000),
    ]

    normalizers = {
        "NASDAQ": normalize_nasdaq,
        "NYSE": normalize_nyse,
        "BATS": normalize_bats,
    }

    SIDE_NAMES = {SIDE_BID: "Bid", SIDE_ASK: "Ask"}
    VENUE_NAMES = {v: k for k, v in VENUE_IDS.items()}
    SYMBOL_NAMES = {v: k for k, v in SYMBOL_MAP.items()}

    print(f"\n  Normalizing orders from {len(set(o.exchange for o in test_orders))} exchanges:")
    print(f"\n  {'Source':>8s}  {'Raw Symbol':>10s}  {'Raw Price':>15s}  ->  {'Sym ID':>6s}  {'Price (fixed)':>15s}  {'Price':>10s}  {'Side':>4s}")
    print(f"  {'-'*8}  {'-'*10}  {'-'*15}  --  {'-'*6}  {'-'*15}  {'-'*10}  {'-'*4}")

    normalized_events = []
    for order in test_orders:
        normalizer = normalizers[order.exchange]
        start = time.perf_counter_ns()
        evt = normalizer(order)
        norm_time = time.perf_counter_ns() - start
        normalized_events.append(evt)

        # Show raw vs normalized
        if isinstance(order, NasdaqITCHOrder):
            raw_price = f"{order.price_ticks} (x10^-4)"
            raw_sym = order.symbol
        elif isinstance(order, NYSEPillarOrder):
            raw_price = f"{order.price_int} (x10^-8)"
            raw_sym = order.symbol
        else:
            raw_price = f"{order.price_bats} (x10^-4)"
            raw_sym = order.symbol

        print(f"  {order.exchange:>8s}  {raw_sym:>10s}  {raw_price:>15s}  ->  {evt.symbol_id:>6d}"
              f"  {evt.price_fixed:>15d}  {evt.price:>10.4f}  {SIDE_NAMES[evt.side]:>4s}")

    # Verify all events have consistent format
    print(f"\n  Verification -- all normalized to same format:")
    print(f"  {'Venue':>8s}  {'Symbol':>8s}  {'Side':>4s}  {'Price':>10s}  {'Qty':>6s}  {'OrderID':>10s}")
    print(f"  {'-'*8}  {'-'*8}  {'-'*4}  {'-'*10}  {'-'*6}  {'-'*10}")
    for evt in normalized_events:
        print(f"  {VENUE_NAMES.get(evt.venue_id, '?'):>8s}"
              f"  {SYMBOL_NAMES.get(evt.symbol_id, '?'):>8s}"
              f"  {SIDE_NAMES[evt.side]:>4s}  {evt.price:>10.4f}"
              f"  {evt.quantity:>6d}  {evt.order_id:>10d}")
    print()


# =============================================================================
# DEMO 3: Order Book Builder
# =============================================================================

def demo_order_book():
    """
    Build and maintain an order book from incremental update messages.
    Demonstrates add, modify, delete, and trade operations.
    """
    print("=" * 70)
    print("DEMO 3: Order Book Builder")
    print("=" * 70)

    class Order:
        __slots__ = ("order_id", "side", "price", "quantity")
        def __init__(self, order_id: int, side: int, price: float, quantity: int):
            self.order_id = order_id
            self.side = side
            self.price = price
            self.quantity = quantity

    class PriceLevel:
        __slots__ = ("price", "total_qty", "order_count")
        def __init__(self, price: float):
            self.price = price
            self.total_qty = 0
            self.order_count = 0

    SIDE_BID = 0
    SIDE_ASK = 1

    class OrderBook:
        def __init__(self, symbol: str):
            self.symbol = symbol
            self.orders: Dict[int, Order] = {}           # order_id -> Order
            self.bid_levels: Dict[float, PriceLevel] = {}  # price -> PriceLevel
            self.ask_levels: Dict[float, PriceLevel] = {}
            self.stats = {"adds": 0, "modifies": 0, "deletes": 0, "trades": 0}

        def add_order(self, order_id: int, side: int, price: float, qty: int):
            order = Order(order_id, side, price, qty)
            self.orders[order_id] = order

            levels = self.bid_levels if side == SIDE_BID else self.ask_levels
            if price not in levels:
                levels[price] = PriceLevel(price)
            levels[price].total_qty += qty
            levels[price].order_count += 1
            self.stats["adds"] += 1

        def delete_order(self, order_id: int):
            if order_id not in self.orders:
                return
            order = self.orders.pop(order_id)
            levels = self.bid_levels if order.side == SIDE_BID else self.ask_levels
            if order.price in levels:
                levels[order.price].total_qty -= order.quantity
                levels[order.price].order_count -= 1
                if levels[order.price].total_qty <= 0:
                    del levels[order.price]
            self.stats["deletes"] += 1

        def execute_order(self, order_id: int, exec_qty: int, exec_price: float):
            if order_id not in self.orders:
                return
            order = self.orders[order_id]
            levels = self.bid_levels if order.side == SIDE_BID else self.ask_levels
            if order.price in levels:
                levels[order.price].total_qty -= exec_qty
                if levels[order.price].total_qty <= 0:
                    del levels[order.price]

            order.quantity -= exec_qty
            if order.quantity <= 0:
                levels_check = self.bid_levels if order.side == SIDE_BID else self.ask_levels
                if order.price in levels_check:
                    levels_check[order.price].order_count -= 1
                del self.orders[order_id]
            self.stats["trades"] += 1

        def get_bbo(self) -> Tuple[Optional[float], Optional[float]]:
            best_bid = max(self.bid_levels.keys()) if self.bid_levels else None
            best_ask = min(self.ask_levels.keys()) if self.ask_levels else None
            return best_bid, best_ask

        def display(self, depth: int = 5):
            best_bid, best_ask = self.get_bbo()
            spread = (best_ask - best_bid) if (best_bid and best_ask) else None

            print(f"\n  Order Book: {self.symbol}")
            if spread is not None:
                print(f"  BBO: {best_bid:.2f} x {best_ask:.2f}  (spread: ${spread:.2f})")
            print(f"  Orders: {len(self.orders)}  "
                  f"Adds: {self.stats['adds']}  "
                  f"Dels: {self.stats['deletes']}  "
                  f"Trades: {self.stats['trades']}")

            # Ask side (top N, ascending from best ask)
            ask_prices = sorted(self.ask_levels.keys())[:depth]
            print(f"\n  {'':>30s}  ASK SIDE")
            print(f"  {'Price':>10s}  {'Quantity':>10s}  {'Orders':>6s}  {'Visual'}")
            print(f"  {'-'*10}  {'-'*10}  {'-'*6}  {'-'*30}")
            for price in reversed(ask_prices):
                level = self.ask_levels[price]
                bar = "#" * min(level.total_qty // 50, 30)
                print(f"  {price:>10.2f}  {level.total_qty:>10d}  {level.order_count:>6d}  {bar}")

            print(f"  {'--- SPREAD ':->10s}{f' ${spread:.2f} ' if spread else ' N/A '}{' ---':-<30s}")

            # Bid side (top N, descending from best bid)
            bid_prices = sorted(self.bid_levels.keys(), reverse=True)[:depth]
            for price in bid_prices:
                level = self.bid_levels[price]
                bar = "#" * min(level.total_qty // 50, 30)
                print(f"  {price:>10.2f}  {level.total_qty:>10d}  {level.order_count:>6d}  {bar}")
            print(f"  {'':>30s}  BID SIDE")

    # Build a book from a sequence of events
    book = OrderBook("AAPL")

    # Add bid orders
    events = [
        ("ADD", 1001, SIDE_BID, 150.10, 300),
        ("ADD", 1002, SIDE_BID, 150.10, 200),
        ("ADD", 1003, SIDE_BID, 150.09, 500),
        ("ADD", 1004, SIDE_BID, 150.08, 400),
        ("ADD", 1005, SIDE_BID, 150.07, 100),
        ("ADD", 1006, SIDE_BID, 150.06, 800),
        # Add ask orders
        ("ADD", 2001, SIDE_ASK, 150.12, 200),
        ("ADD", 2002, SIDE_ASK, 150.12, 300),
        ("ADD", 2003, SIDE_ASK, 150.13, 400),
        ("ADD", 2004, SIDE_ASK, 150.14, 150),
        ("ADD", 2005, SIDE_ASK, 150.15, 600),
        ("ADD", 2006, SIDE_ASK, 150.16, 250),
        # Some executions and cancellations
        ("TRADE", 2001, 0, 150.12, 200),    # Full fill of ask order
        ("DELETE", 1005, 0, 0, 0),           # Cancel bid order
        ("ADD", 2007, SIDE_ASK, 150.11, 100),  # New best ask
        ("ADD", 1007, SIDE_BID, 150.11, 50),   # New best bid (narrows spread)
    ]

    print(f"\n  Processing {len(events)} order book events:")
    print(f"  {'Event':>8s}  {'OrdID':>7s}  {'Side':>4s}  {'Price':>8s}  {'Qty':>6s}")
    print(f"  {'-'*8}  {'-'*7}  {'-'*4}  {'-'*8}  {'-'*6}")

    for event in events:
        etype = event[0]
        oid = event[1]
        side = event[2]
        price = event[3]
        qty = event[4]

        side_str = "Bid" if side == SIDE_BID else "Ask" if side == SIDE_ASK else "-"

        if etype == "ADD":
            book.add_order(oid, side, price, qty)
            print(f"  {'ADD':>8s}  {oid:>7d}  {side_str:>4s}  {price:>8.2f}  {qty:>6d}")
        elif etype == "DELETE":
            book.delete_order(oid)
            print(f"  {'DELETE':>8s}  {oid:>7d}  {'-':>4s}  {'-':>8s}  {'-':>6s}")
        elif etype == "TRADE":
            book.execute_order(oid, qty, price)
            print(f"  {'TRADE':>8s}  {oid:>7d}  {'-':>4s}  {price:>8.2f}  {qty:>6d}")

    book.display(depth=5)
    print()


# =============================================================================
# DEMO 4: NBBO Consolidator
# =============================================================================

def demo_nbbo_consolidator():
    """
    Consolidate best bid/offer from multiple venues to compute
    the National Best Bid and Offer (NBBO).
    """
    print("=" * 70)
    print("DEMO 4: NBBO Consolidator")
    print("=" * 70)

    class VenueBBO:
        __slots__ = ("venue", "bid_price", "bid_size", "ask_price", "ask_size",
                     "update_count")
        def __init__(self, venue: str):
            self.venue = venue
            self.bid_price = 0.0
            self.bid_size = 0
            self.ask_price = float("inf")
            self.ask_size = 0
            self.update_count = 0

    class NBBOConsolidator:
        def __init__(self, venues: List[str]):
            self.venue_bbos: Dict[str, VenueBBO] = {
                v: VenueBBO(v) for v in venues
            }
            self.nbbo_bid = 0.0
            self.nbbo_bid_size = 0
            self.nbbo_bid_venue = ""
            self.nbbo_ask = float("inf")
            self.nbbo_ask_size = 0
            self.nbbo_ask_venue = ""
            self.nbbo_changes = 0

        def update_venue(self, venue: str, bid: float, bid_sz: int,
                         ask: float, ask_sz: int) -> bool:
            """Update a venue's BBO and recompute NBBO. Returns True if NBBO changed."""
            bbo = self.venue_bbos[venue]
            bbo.bid_price = bid
            bbo.bid_size = bid_sz
            bbo.ask_price = ask
            bbo.ask_size = ask_sz
            bbo.update_count += 1

            return self._recompute_nbbo()

        def _recompute_nbbo(self) -> bool:
            old_bid = self.nbbo_bid
            old_ask = self.nbbo_ask

            best_bid = 0.0
            best_bid_sz = 0
            best_bid_venue = ""
            best_ask = float("inf")
            best_ask_sz = 0
            best_ask_venue = ""

            for bbo in self.venue_bbos.values():
                if bbo.bid_price > best_bid:
                    best_bid = bbo.bid_price
                    best_bid_sz = bbo.bid_size
                    best_bid_venue = bbo.venue
                elif bbo.bid_price == best_bid:
                    best_bid_sz += bbo.bid_size

                if bbo.ask_price < best_ask:
                    best_ask = bbo.ask_price
                    best_ask_sz = bbo.ask_size
                    best_ask_venue = bbo.venue
                elif bbo.ask_price == best_ask:
                    best_ask_sz += bbo.ask_size

            self.nbbo_bid = best_bid
            self.nbbo_bid_size = best_bid_sz
            self.nbbo_bid_venue = best_bid_venue
            self.nbbo_ask = best_ask
            self.nbbo_ask_size = best_ask_sz
            self.nbbo_ask_venue = best_ask_venue

            changed = (old_bid != best_bid or old_ask != best_ask)
            if changed:
                self.nbbo_changes += 1
            return changed

        def display_state(self):
            spread = self.nbbo_ask - self.nbbo_bid if self.nbbo_ask < float("inf") else None
            status = "Normal"
            if spread is not None:
                if spread < 0:
                    status = "CROSSED (arb opportunity!)"
                elif spread == 0:
                    status = "LOCKED"
                elif spread <= 0.01:
                    status = "Tight"

            print(f"    NBBO: {self.nbbo_bid:.2f} ({self.nbbo_bid_size}) x "
                  f"{self.nbbo_ask:.2f} ({self.nbbo_ask_size})  "
                  f"spread=${spread:.4f}  [{status}]")

    venues = ["NYSE", "NASDAQ", "BATS", "IEX", "ARCA"]
    consolidator = NBBOConsolidator(venues)

    # Simulate a sequence of venue BBO updates
    updates = [
        ("NYSE",   150.10, 300, 150.13, 200),
        ("NASDAQ", 150.11, 500, 150.14, 400),
        ("BATS",   150.09, 200, 150.12, 100),
        ("IEX",    150.10, 100, 150.13, 300),
        ("ARCA",   150.08, 400, 150.15, 250),
        # Price improvement on NASDAQ
        ("NASDAQ", 150.12, 300, 150.13, 200),
        # BATS tightens the ask
        ("BATS",   150.10, 150, 150.11, 100),
        # Locked market!
        ("NYSE",   150.11, 200, 150.12, 150),
        # Near-cross
        ("NASDAQ", 150.115, 100, 150.11, 50),
    ]

    print(f"\n  Consolidating BBO from {len(venues)} venues:")
    print(f"\n  {'#':>3s}  {'Venue':>8s}  {'Bid':>8s}  {'BidSz':>6s}  {'Ask':>8s}  {'AskSz':>6s}  {'NBBO Changed?'}")
    print(f"  {'-'*3}  {'-'*8}  {'-'*8}  {'-'*6}  {'-'*8}  {'-'*6}  {'-'*15}")

    for i, (venue, bid, bid_sz, ask, ask_sz) in enumerate(updates, 1):
        changed = consolidator.update_venue(venue, bid, bid_sz, ask, ask_sz)
        chg_str = "YES" if changed else "no"
        print(f"  {i:>3d}  {venue:>8s}  {bid:>8.3f}  {bid_sz:>6d}  {ask:>8.3f}  {ask_sz:>6d}  {chg_str}")
        if changed:
            consolidator.display_state()

    print(f"\n  Final per-venue BBOs:")
    print(f"  {'Venue':>8s}  {'Bid':>8s}  {'BidSz':>6s}  {'Ask':>8s}  {'AskSz':>6s}  {'Updates':>8s}")
    print(f"  {'-'*8}  {'-'*8}  {'-'*6}  {'-'*8}  {'-'*6}  {'-'*8}")
    for bbo in consolidator.venue_bbos.values():
        print(f"  {bbo.venue:>8s}  {bbo.bid_price:>8.3f}  {bbo.bid_size:>6d}  "
              f"{bbo.ask_price:>8.3f}  {bbo.ask_size:>6d}  {bbo.update_count:>8d}")

    print(f"\n  Total NBBO changes: {consolidator.nbbo_changes}")
    print()


# =============================================================================
# DEMO 5: Sequence Gap Detector and Recovery Simulator
# =============================================================================

def demo_gap_detection():
    """
    Simulate sequence number gap detection and recovery using
    multiple strategies: wait, B-feed fill, retransmission, snapshot.
    """
    print("=" * 70)
    print("DEMO 5: Sequence Gap Detector and Recovery Simulator")
    print("=" * 70)

    import random
    random.seed(75)

    class GapDetector:
        """
        Detects gaps in a sequence-numbered message stream and tracks
        recovery attempts.
        """
        def __init__(self, feed_name: str):
            self.feed_name = feed_name
            self.next_expected = 1
            self.gaps = []           # List of (start, end) tuples
            self.buffered = {}       # seq -> message (out-of-order buffer)
            self.processed_count = 0
            self.gap_count = 0
            self.recovered_count = 0
            self.recovery_log = []

        def receive(self, seq_num: int, payload: str) -> str:
            """Process a message. Returns status string."""
            if seq_num == self.next_expected:
                self.processed_count += 1
                self.next_expected += 1
                # Process any buffered messages that are now in order
                while self.next_expected in self.buffered:
                    self.buffered.pop(self.next_expected)
                    self.processed_count += 1
                    self.next_expected += 1
                return "OK"
            elif seq_num > self.next_expected:
                gap = (self.next_expected, seq_num - 1)
                self.gaps.append(gap)
                self.gap_count += 1
                self.buffered[seq_num] = payload
                gap_size = seq_num - self.next_expected
                self.next_expected = seq_num + 1
                return f"GAP ({gap_size} missing: {gap[0]}-{gap[1]})"
            else:
                return "DUPLICATE"

        def recover_from_alt_feed(self, seq_num: int) -> bool:
            """Simulate recovery of a missing seq from alternate feed."""
            for i, (start, end) in enumerate(self.gaps):
                if start <= seq_num <= end:
                    self.recovered_count += 1
                    self.recovery_log.append(
                        f"Seq {seq_num} recovered from alt feed"
                    )
                    # Shrink or remove the gap
                    if start == end:
                        self.gaps.pop(i)
                    elif seq_num == start:
                        self.gaps[i] = (start + 1, end)
                    elif seq_num == end:
                        self.gaps[i] = (start, end - 1)
                    return True
            return False

        def recover_from_snapshot(self, snapshot_seq: int) -> int:
            """Recover using a snapshot -- clears all gaps up to snapshot_seq."""
            recovered = 0
            remaining_gaps = []
            for start, end in self.gaps:
                if end <= snapshot_seq:
                    recovered += end - start + 1
                    self.recovered_count += recovered
                elif start <= snapshot_seq:
                    remaining_gaps.append((snapshot_seq + 1, end))
                    recovered += snapshot_seq - start + 1
                else:
                    remaining_gaps.append((start, end))
            self.gaps = remaining_gaps
            if recovered > 0:
                self.recovery_log.append(
                    f"Snapshot at seq {snapshot_seq}: recovered {recovered} messages"
                )
            return recovered

    # Simulate a message stream with various gap patterns
    detector = GapDetector("Feed A")

    # Generate 50 messages, dropping some to create gaps
    total_messages = 50
    drop_seqs = {5, 6, 15, 23, 24, 25, 40}  # Messages that will be "lost"
    b_feed_recovery = {5, 15, 23}            # Recovered from B feed

    print(f"\n  Simulating {total_messages} messages with {len(drop_seqs)} drops")
    print(f"  Messages to drop: {sorted(drop_seqs)}")
    print(f"  Recoverable from B feed: {sorted(b_feed_recovery)}")

    print(f"\n  {'Seq':>5s}  {'Status':>30s}")
    print(f"  {'-'*5}  {'-'*30}")

    for seq in range(1, total_messages + 1):
        if seq in drop_seqs:
            continue  # Message lost
        status = detector.receive(seq, f"msg_{seq}")
        if "GAP" in status or seq <= 10 or seq in [16, 26, 41]:
            print(f"  {seq:>5d}  {status:>30s}")

    print(f"  ... (showing gaps and surrounding messages only)")

    # Recovery phase 1: B feed
    print(f"\n  Recovery Phase 1: Alternate (B) feed recovery")
    for seq in sorted(b_feed_recovery):
        result = detector.recover_from_alt_feed(seq)
        print(f"    Seq {seq}: {'RECOVERED' if result else 'FAILED'}")

    # Recovery phase 2: Snapshot for remaining gaps
    print(f"\n  Recovery Phase 2: Snapshot recovery")
    remaining_before = sum(end - start + 1 for start, end in detector.gaps)
    if detector.gaps:
        max_gap_seq = max(end for _, end in detector.gaps)
        recovered = detector.recover_from_snapshot(max_gap_seq)
        print(f"    Requested snapshot at seq {max_gap_seq}")
        print(f"    Recovered {recovered} messages from snapshot")

    # Summary
    total_dropped = len(drop_seqs)
    print(f"\n  Gap Detection Summary:")
    print(f"    Total messages expected:    {total_messages}")
    print(f"    Messages received directly: {total_messages - total_dropped}")
    print(f"    Messages dropped:           {total_dropped}")
    print(f"    Gaps detected:              {detector.gap_count}")
    print(f"    Recovered from B feed:      {len(b_feed_recovery)}")
    print(f"    Remaining unrecovered:      {total_dropped - detector.recovered_count}")
    print(f"    Recovery log:")
    for entry in detector.recovery_log:
        print(f"      - {entry}")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS
================================================================================

  1. THE MARKET DATA PIPELINE has four layers: Feed Handling (protocol
     decode + A/B arbitration), Normalization (unified format), Distribution
     (internal pub/sub), and Consolidation (NBBO computation). Each layer
     must be optimized independently.

  2. FEED HANDLERS use struct overlays for zero-copy binary parsing,
     achieving ~20-50 ns per message. No string parsing, no memory
     allocation, no system calls on the hot path.

  3. NORMALIZATION converts exchange-specific formats to a single internal
     representation using fixed-point prices (int64 * 10^-8), numeric
     symbol IDs, and cache-line-sized structs. This ensures downstream
     consumers never deal with format differences.

  4. ORDER BOOK BUILDING from incremental feeds requires processing every
     message in order. A single missed message corrupts the book state.
     Gap detection via sequence numbers is the first line of defense.

  5. NBBO CONSOLIDATION compares BBOs across all venues. With ~15-20 US
     equity venues, a linear scan (~100-200 ns) is faster than maintaining
     a sorted structure. Detecting locked/crossed markets is critical for
     regulatory compliance and arbitrage.
================================================================================
"""


if __name__ == "__main__":
    demo_feed_handler()
    demo_normalizer()
    demo_order_book()
    demo_nbbo_consolidator()
    demo_gap_detection()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Nasdaq — TotalView-ITCH 5.0 specification (binary Add/Execute/Cancel
#   message layouts the feed handler decodes) —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHSpecification.pdf
# - NYSE — Pillar Integrated Feed client spec (depth-of-book build, A/B
#   redundant lines, sequence/gap handling) —
#   https://www.nyse.com/publicdocs/nyse/data/Integrated_Feed_Client_Specification_v2.4a.pdf
# - CME Group — MDP 3.0 market data (SBE decode, Feed A/B incremental
#   refresh + snapshot recovery) —
#   https://www.cmegroup.com/market-data/distributor/market-data-platform.html
# =============================================================================
