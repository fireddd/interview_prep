"""
================================================================================
  DAY 73 - EXCHANGE CONNECTIVITY: FROM STRATEGY TO MATCHING ENGINE
================================================================================

How does a trading firm's order actually reach the exchange? This session
covers the physical and logical path from a firm's colocated server to the
exchange matching engine -- every hop, every cable, every protocol.

================================================================================
  PHYSICAL TOPOLOGY OF AN EXCHANGE DATA CENTER
================================================================================

A typical exchange data center (e.g., NYSE Mahwah, CME Aurora, Nasdaq
Carteret) is a large facility housing:

  1. Exchange infrastructure (matching engines, gateways, market data servers)
  2. Participant colocation cages/racks
  3. Network infrastructure (switches, cross-connects, patch panels)

High-level layout:

  +----------------------------------------------------------------------+
  |                     EXCHANGE DATA CENTER                             |
  |                                                                      |
  |  +------------------+     +------------------+     +---------------+ |
  |  |  PARTICIPANT     |     |  EXCHANGE         |     | NETWORK       | |
  |  |  COLOCATION      |     |  INFRASTRUCTURE   |     | OPERATIONS    | |
  |  |  AREA            |     |                   |     | CENTER        | |
  |  |                  |     |  +-------------+  |     |               | |
  |  |  +----+ +----+   |     |  | Matching    |  |     |  Monitoring   | |
  |  |  |Rack| |Rack|   |     |  | Engine      |  |     |  Alerting     | |
  |  |  | A  | | B  |   |     |  +-------------+  |     |  Ops staff    | |
  |  |  +----+ +----+   |     |                   |     |               | |
  |  |  +----+ +----+   |     |  +-------------+  |     +---------------+ |
  |  |  |Rack| |Rack|   |     |  | Market Data |  |                      |
  |  |  | C  | | D  |   |     |  | Servers     |  |                      |
  |  |  +----+ +----+   |     |  +-------------+  |                      |
  |  |                  |     |                   |                      |
  |  |  ... (hundreds   |     |  +-------------+  |                      |
  |  |   of racks)      |     |  | Order       |  |                      |
  |  |                  |     |  | Gateways    |  |                      |
  |  +------------------+     |  +-------------+  |                      |
  |                           +------------------+                      |
  +----------------------------------------------------------------------+

================================================================================
  CROSS-CONNECTS: DIRECT FIBER BETWEEN COLO RACKS AND EXCHANGE
================================================================================

A cross-connect is a dedicated physical cable (typically fiber optic) that
runs directly from a participant's rack to the exchange's infrastructure,
without traversing any shared network equipment.

  PARTICIPANT RACK                              EXCHANGE GATEWAY
  +------------------+                          +------------------+
  |                  |     CROSS-CONNECT        |                  |
  |  Trading Server  |--- (dedicated fiber) --->|  Order Gateway   |
  |  NIC Port 1      |     ~5-50 meters         |  Port 47         |
  |                  |                          |                  |
  |  Trading Server  |--- (dedicated fiber) --->|  Market Data     |
  |  NIC Port 2      |     ~5-50 meters         |  Feed Server     |
  |                  |                          |                  |
  +------------------+                          +------------------+

Key properties:
  - Physical layer: Single-mode fiber (SMF) or multimode fiber (MMF)
  - Connectors: LC duplex (most common), SC, or MPO/MTP for higher density
  - Latency contribution: ~5 ns/meter of fiber (speed of light in glass)
  - A 30-meter cross-connect adds ~150 ns of propagation delay
  - Monthly cost: $200-$500 per cross-connect (exchange-dependent)

Cross-connect vs. shared switch port:

  CROSS-CONNECT (dedicated):
    Server ---> [fiber] ---> Exchange Gateway
    Latency: propagation only (~150 ns for 30m)
    No queuing, no contention, no switch hop

  SHARED INFRASTRUCTURE:
    Server ---> [switch] ---> [switch] ---> Exchange Gateway
    Latency: propagation + 2x switch latency (~300-600 ns added)
    Subject to queuing delays under load

================================================================================
  DEDICATED CIRCUITS VS. SHARED INFRASTRUCTURE
================================================================================

Exchanges typically offer multiple connectivity tiers:

  Tier 1: Cross-connect (dedicated fiber, lowest latency)
    - Direct physical connection
    - No shared equipment
    - Highest cost per port
    - Used by: HFT firms, top-tier market makers

  Tier 2: Managed switch port (shared switch infrastructure)
    - Connection through exchange-managed switches
    - Shared with other participants
    - Lower cost
    - Used by: Mid-frequency traders, smaller firms

  Tier 3: Extranet/WAN access (remote connectivity)
    - Through telecom carriers or exchange extranets
    - Highest latency (milliseconds)
    - Lowest cost
    - Used by: Long-term investors, backup connectivity

  +-----------+          +-----------+          +-----------+
  |  TIER 1   |          |  TIER 2   |          |  TIER 3   |
  |  ~150 ns  |          |  ~1-5 us  |          |  ~1-10 ms |
  |  $$$$$    |          |  $$$      |          |  $        |
  | HFT/MM   |          | Mid-freq  |          | Investors |
  +-----------+          +-----------+          +-----------+

================================================================================
  A/B FEEDS: PRIMARY AND SECONDARY MARKET DATA
================================================================================

Exchanges provide redundant market data feeds called A and B feeds.
Both carry identical data but travel through independent infrastructure:

  EXCHANGE MATCHING ENGINE
         |
    +----+----+
    |         |
  FEED A    FEED B
  (Primary) (Secondary)
    |         |
    v         v
  +---+     +---+
  |NIC|     |NIC|      <-- Participant has separate NICs
  | 1 |     | 2 |          for each feed
  +---+     +---+
    |         |
    v         v
  +------------------+
  | FEED HANDLER     |
  | (Arbitrate A/B)  |
  | - Compare seq #s |
  | - Use whichever  |
  |   arrives first  |
  | - Detect gaps    |
  +------------------+

Why A/B feeds?
  1. Redundancy: If Feed A infrastructure fails, Feed B continues
  2. Latency optimization: Process whichever arrives first
  3. Gap detection: Cross-reference sequence numbers to find drops
  4. Regulatory requirement: Exchanges must provide resilient feeds

A/B feed arbitration strategy:
  - Maintain two separate receive paths (different NICs, even different CPUs)
  - For each message, record arrival time on both feeds
  - Process the first-arriving copy, discard the duplicate
  - If a sequence gap is detected on one feed, fill from the other
  - Monitor relative latency of A vs B for infrastructure health

================================================================================
  ORDER PATH: FROM STRATEGY TO MATCHING ENGINE
================================================================================

Complete path an order takes:

  +------------------------------------------------------------------+
  |  TRADING FIRM'S COLOCATED SERVER                                 |
  |                                                                  |
  |  [Strategy Engine]                                               |
  |       | (1) Signal: "Buy 100 AAPL @ 150.00"                     |
  |       v                                                          |
  |  [Risk Check]          ~50-200 ns                                |
  |       | (2) Pre-trade risk validation                            |
  |       v                                                          |
  |  [Order Encoder]       ~20-100 ns                                |
  |       | (3) Serialize to exchange protocol (FIX/OUCH/native)     |
  |       v                                                          |
  |  [Network Stack]       ~100-500 ns                               |
  |       | (4) Kernel bypass (DPDK/ef_vi) or standard TCP           |
  |       v                                                          |
  |  [NIC TX Queue]        ~50-100 ns                                |
  |       | (5) DMA to wire                                          |
  +------+-----------------------------------------------------------+
         |
         | (6) Fiber propagation ~150 ns (30m cross-connect)
         |
  +------v-----------------------------------------------------------+
  |  EXCHANGE INFRASTRUCTURE                                         |
  |                                                                  |
  |  [Gateway NIC RX]     ~50-100 ns                                 |
  |       | (7) Receive and validate                                 |
  |       v                                                          |
  |  [Order Gateway]      ~200-1000 ns                               |
  |       | (8) Authentication, throttle check, basic validation     |
  |       v                                                          |
  |  [Matching Engine]    ~50-500 ns                                 |
  |       | (9) Price-time priority matching                         |
  |       v                                                          |
  |  [Execution Report]                                              |
  |       | (10) Fill/Ack sent back to participant                   |
  +------+-----------------------------------------------------------+
         |
         | Same path back (reverse)
         v
    TOTAL: ~1-5 microseconds (one way, colocated)

================================================================================
  EXCHANGE PROTOCOLS
================================================================================

FIX (Financial Information eXchange):
  - Text-based (tag=value pairs separated by SOH)
  - Example: "8=FIX.4.2|35=D|49=SENDER|56=TARGET|55=AAPL|54=1|38=100|"
  - Flexible, widely supported, but verbose
  - Parsing overhead: ~1-5 microseconds
  - Used for: Order entry, execution reports, drop copies

ITCH (Nasdaq TotalView-ITCH):
  - Binary protocol for market data dissemination
  - Fixed-size messages, no delimiters needed
  - Message types: Add Order (0x41), Execute (0x45), Cancel (0x44)
  - Parsing overhead: ~10-50 nanoseconds
  - Used for: Full depth-of-book market data

OUCH (Nasdaq OUCH):
  - Binary protocol for order entry
  - Companion to ITCH (send orders via OUCH, receive data via ITCH)
  - Fixed-size messages, very fast to parse
  - Parsing overhead: ~10-50 nanoseconds
  - Used for: Ultra-low-latency order entry

BOE (Binary Order Entry) - CBOE/Bats:
  - Binary protocol similar to OUCH
  - Used across CBOE/Bats family of exchanges

PILLAR - NYSE:
  - NYSE's binary gateway protocol
  - Replaced older SuperDOT/ARCA protocols

Protocol comparison (approximate):

  Protocol | Format | Parse Time | Bandwidth | Use Case
  ---------+--------+------------+-----------+-----------
  FIX      | Text   | ~1-5 us   | High      | Universal
  ITCH     | Binary | ~10-50 ns | Low       | Market data
  OUCH     | Binary | ~10-50 ns | Low       | Order entry
  BOE      | Binary | ~20-80 ns | Low       | Order entry
  PILLAR   | Binary | ~20-80 ns | Low       | NYSE native

================================================================================
  NETWORK HOPS FROM STRATEGY TO EXCHANGE
================================================================================

Minimal-hop configuration (HFT ideal):

  Strategy -> NIC -> [fiber] -> Exchange Gateway -> Matching Engine
  Hops: 1 network hop (server to exchange)

Typical configuration (most firms):

  Strategy -> NIC -> [switch] -> [fiber] -> [switch] -> Gateway -> ME
  Hops: 3 network hops

Each hop adds latency:
  - NIC TX/RX: ~100-500 ns
  - Switch (cut-through): ~300-500 ns
  - Switch (store-and-forward): ~1-5 us
  - Fiber propagation: ~5 ns/meter
  - Gateway processing: ~200-1000 ns
  - Matching engine: ~50-500 ns

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: What is a cross-connect and why is it critical for HFT?
A1: A cross-connect is a dedicated physical fiber cable running directly from
    a participant's colocation rack to the exchange infrastructure. It
    eliminates switch hops and shared infrastructure, removing queuing delays
    and contention. For HFT, where races are won by nanoseconds, avoiding
    even one switch hop (~300-500 ns) can be the difference between getting
    a fill or not.

Q2: Explain A/B feed arbitration. How would you implement it?
A2: A/B feeds are redundant market data streams from an exchange carrying
    identical data through independent infrastructure. Arbitration involves:
    (1) Receiving both feeds on separate NICs/CPU cores.
    (2) Comparing sequence numbers to determine which arrives first.
    (3) Processing the first-arriving copy and discarding duplicates.
    (4) Using the slower feed to fill gaps detected on the faster feed.
    Implementation uses lock-free data structures indexed by sequence number,
    with each feed path writing to a shared ring buffer. The consumer reads
    in sequence-number order, waiting briefly for gaps before falling back
    to the other feed.

Q3: Why do HFT firms prefer binary protocols like OUCH over FIX?
A3: Binary protocols have fixed-size fields that can be parsed with simple
    struct overlays (cast a pointer, no string parsing). FIX requires
    scanning for delimiters, converting ASCII to integers, and handling
    variable-length fields. The parsing difference is ~10-50 ns for binary
    vs ~1-5 us for FIX -- a 20-100x difference. In HFT, this directly
    impacts order-to-wire latency.

Q4: Walk through every source of latency from strategy signal to exchange ack.
A4: (1) Strategy decision logic: ~50-200 ns
    (2) Pre-trade risk check: ~50-200 ns
    (3) Order serialization: ~20-100 ns
    (4) Kernel bypass network stack: ~100-500 ns
    (5) NIC DMA to wire: ~50-100 ns
    (6) Fiber propagation (30m): ~150 ns
    (7) Exchange gateway receive: ~50-100 ns
    (8) Gateway validation: ~200-1000 ns
    (9) Matching engine: ~50-500 ns
    (10) Return path (similar): ~500-1500 ns
    Total round-trip: ~2-8 microseconds colocated.

Q5: How does distance equalization work and why do exchanges enforce it?
A5: Exchanges ensure all cross-connect cables are the same length by adding
    extra cable coils (spooling) for participants closer to the exchange
    equipment. If Firm A is 10m away and Firm B is 40m away, Firm A gets
    30m of extra cable coiled in a spool. This ensures propagation delay
    is equal for all participants, providing a level playing field as
    required by regulators (e.g., Reg NMS fairness requirements).

Q6: What happens if you lose your A feed but not your B feed?
A6: The feed handler detects the A feed loss via gap in sequence numbers or
    TCP disconnect. It seamlessly continues on the B feed with no data loss
    (since B carries identical data). Meanwhile, it raises an alert for the
    operations team and attempts to reconnect the A feed. During A-only
    operation, there is no redundancy, so gap detection relies on sequence
    number continuity within the single feed. Some firms also subscribe to
    a third-party consolidated feed as a tertiary backup.

Q7: What is the difference between a gateway and a matching engine?
A7: The gateway is the entry point -- it handles TCP/UDP connections from
    participants, authenticates sessions, enforces message rate limits,
    validates message format, and routes valid orders to the matching engine.
    The matching engine is the core -- it maintains the order book, executes
    price-time priority matching, generates trades, and produces market data.
    The gateway shields the matching engine from malformed or excessive
    traffic.
"""

import struct
import socket
import time
import hashlib
from collections import deque
from typing import Optional


# =============================================================================
# DEMO 1: FIX Protocol Message Parser
# =============================================================================

def demo_fix_protocol_parser():
    """
    Demonstrate parsing FIX protocol messages -- the text-based format
    used widely for order entry and execution reports.

    FIX messages use SOH (0x01) as delimiter between tag=value pairs.
    Key tags: 8=BeginString, 35=MsgType, 49=SenderCompID, 55=Symbol,
    54=Side (1=Buy,2=Sell), 38=OrderQty, 44=Price
    """
    print("=" * 70)
    print("DEMO 1: FIX Protocol Message Parser")
    print("=" * 70)

    SOH = "|"  # Using pipe for display; real FIX uses 0x01

    # Construct a FIX New Order Single (MsgType=D)
    fix_fields = [
        ("8", "FIX.4.2"),       # BeginString
        ("9", "0"),             # BodyLength (placeholder)
        ("35", "D"),            # MsgType = New Order Single
        ("49", "HFTFIRM01"),    # SenderCompID
        ("56", "EXCHANGE"),     # TargetCompID
        ("11", "ORD00042"),     # ClOrdID
        ("55", "AAPL"),         # Symbol
        ("54", "1"),            # Side (1=Buy)
        ("38", "100"),          # OrderQty
        ("44", "150.25"),       # Price
        ("40", "2"),            # OrdType (2=Limit)
        ("60", "20240315-14:30:00.000001"),  # TransactTime
    ]

    # Build message
    body = SOH.join(f"{tag}={val}" for tag, val in fix_fields[2:])
    body_length = len(body)
    fix_fields[1] = ("9", str(body_length))

    full_msg = SOH.join(f"{tag}={val}" for tag, val in fix_fields)
    # Add checksum
    checksum = sum(ord(c) for c in full_msg) % 256
    full_msg += f"{SOH}10={checksum:03d}{SOH}"

    print(f"\nRaw FIX message:\n  {full_msg}")

    # Parse FIX message
    print("\nParsed fields:")
    FIX_TAG_NAMES = {
        "8": "BeginString", "9": "BodyLength", "35": "MsgType",
        "49": "SenderCompID", "56": "TargetCompID", "11": "ClOrdID",
        "55": "Symbol", "54": "Side", "38": "OrderQty", "44": "Price",
        "40": "OrdType", "60": "TransactTime", "10": "CheckSum",
    }
    SIDE_MAP = {"1": "Buy", "2": "Sell"}
    ORDTYPE_MAP = {"1": "Market", "2": "Limit", "3": "Stop"}

    start_time = time.perf_counter_ns()
    pairs = full_msg.strip(SOH).split(SOH)
    parsed = {}
    for pair in pairs:
        if "=" in pair:
            tag, value = pair.split("=", 1)
            parsed[tag] = value
            name = FIX_TAG_NAMES.get(tag, f"Tag{tag}")
            display = value
            if tag == "54":
                display = f"{value} ({SIDE_MAP.get(value, 'Unknown')})"
            elif tag == "40":
                display = f"{value} ({ORDTYPE_MAP.get(value, 'Unknown')})"
            print(f"    {name:20s} [{tag:>3s}] = {display}")
    parse_time = time.perf_counter_ns() - start_time

    print(f"\n  FIX parse time: {parse_time:,} ns ({parse_time/1000:.1f} us)")
    print(f"  Message length: {len(full_msg)} bytes")
    print(f"  Fields parsed:  {len(parsed)}")
    print()


# =============================================================================
# DEMO 2: Binary Protocol (OUCH-like) Message Encoder/Decoder
# =============================================================================

def demo_binary_protocol():
    """
    Demonstrate a binary protocol similar to Nasdaq OUCH for order entry.
    Binary protocols use fixed-size struct packing -- orders of magnitude
    faster to parse than text-based FIX.

    OUCH-like Enter Order message layout:
      Offset  Size  Field
      0       1     Message Type ('O' = Enter Order)
      1       14    Order Token (client order ID, right-padded)
      15      1     Side ('B' = Buy, 'S' = Sell)
      16      4     Quantity (uint32, big-endian)
      20      8     Symbol (right-padded with spaces)
      28      4     Price (uint32, price * 10000)
      32      4     Time in Force (uint32)
      36      1     Display ('Y' = displayed, 'N' = hidden)
      ---
      Total: 37 bytes
    """
    print("=" * 70)
    print("DEMO 2: Binary Protocol (OUCH-like) Encoder/Decoder")
    print("=" * 70)

    # Define the binary message format
    OUCH_ENTER_ORDER_FMT = "!c14ss I 8s I c"  # Not exact; we'll pack manually
    MSG_TYPE_ENTER = b'O'
    SIDE_BUY = b'B'
    SIDE_SELL = b'S'

    def encode_ouch_order(order_token: str, side: str, qty: int,
                          symbol: str, price_float: float) -> bytes:
        """Pack an order into OUCH binary format."""
        msg_type = MSG_TYPE_ENTER
        token_bytes = order_token.encode().ljust(14, b' ')
        side_byte = SIDE_BUY if side == "Buy" else SIDE_SELL
        qty_packed = struct.pack("!I", qty)
        symbol_bytes = symbol.encode().ljust(8, b' ')
        price_int = int(price_float * 10000)
        price_packed = struct.pack("!I", price_int)
        tif_packed = struct.pack("!I", 0)  # Day order
        display = b'Y'

        return (msg_type + token_bytes + side_byte + qty_packed +
                symbol_bytes + price_packed + tif_packed + display)

    def decode_ouch_order(data: bytes) -> dict:
        """Unpack an OUCH binary order message."""
        return {
            "msg_type": chr(data[0]),
            "order_token": data[1:15].decode().strip(),
            "side": "Buy" if data[15:16] == SIDE_BUY else "Sell",
            "quantity": struct.unpack("!I", data[16:20])[0],
            "symbol": data[20:28].decode().strip(),
            "price": struct.unpack("!I", data[28:32])[0] / 10000.0,
            "tif": struct.unpack("!I", data[32:36])[0],
            "display": chr(data[36]),
        }

    # Encode
    order = encode_ouch_order("ORD00042", "Buy", 100, "AAPL", 150.25)
    print(f"\n  Binary message ({len(order)} bytes):")
    print(f"    Hex: {order.hex()}")
    print(f"    Raw: {order}")

    # Benchmark: Binary decode
    start = time.perf_counter_ns()
    for _ in range(1000):
        decoded = decode_ouch_order(order)
    binary_time = (time.perf_counter_ns() - start) / 1000

    print(f"\n  Decoded fields:")
    for key, val in decoded.items():
        print(f"    {key:15s} = {val}")

    # Compare: Build equivalent FIX and time its parse
    fix_msg = "8=FIX.4.2|35=D|55=AAPL|54=1|38=100|44=150.25|"
    start = time.perf_counter_ns()
    for _ in range(1000):
        pairs = fix_msg.split("|")
        parsed = {}
        for p in pairs:
            if "=" in p:
                t, v = p.split("=", 1)
                parsed[t] = v
    fix_time = (time.perf_counter_ns() - start) / 1000

    print(f"\n  Parse time comparison (avg over 1000 iterations):")
    print(f"    Binary (OUCH-like):  {binary_time:8.0f} ns/msg")
    print(f"    Text   (FIX-like):   {fix_time:8.0f} ns/msg")
    print(f"    Speedup:             {fix_time/binary_time:.1f}x")
    print(f"\n  Size comparison:")
    print(f"    Binary: {len(order)} bytes")
    print(f"    FIX:    {len(fix_msg)} bytes")
    print()


# =============================================================================
# DEMO 3: A/B Feed Arbitration Simulator
# =============================================================================

def demo_ab_feed_arbitration():
    """
    Simulate A/B market data feed arbitration.

    Both feeds carry the same messages (identified by sequence number)
    but arrive at different times due to infrastructure differences.
    The arbitrator processes whichever copy arrives first and uses the
    other feed for gap detection and recovery.
    """
    print("=" * 70)
    print("DEMO 3: A/B Feed Arbitration Simulator")
    print("=" * 70)

    import random
    random.seed(42)

    class FeedMessage:
        __slots__ = ("seq_num", "symbol", "price", "qty", "timestamp_ns")

        def __init__(self, seq_num, symbol, price, qty, timestamp_ns):
            self.seq_num = seq_num
            self.symbol = symbol
            self.price = price
            self.qty = qty
            self.timestamp_ns = timestamp_ns

    class ABFeedArbitrator:
        """
        Arbitrates between A and B feeds:
        - Processes first-arriving copy of each sequence number
        - Detects gaps on each individual feed
        - Cross-fills gaps from the alternate feed
        """
        def __init__(self):
            self.next_expected_seq = 1
            self.processed = set()
            self.pending_a = {}  # seq -> msg (received on A, awaiting processing)
            self.pending_b = {}
            self.stats = {
                "processed_from_a": 0,
                "processed_from_b": 0,
                "duplicates_discarded": 0,
                "gaps_detected_a": 0,
                "gaps_detected_b": 0,
                "gaps_filled_from_alt": 0,
            }

        def receive_a(self, msg: FeedMessage):
            if msg.seq_num in self.processed:
                self.stats["duplicates_discarded"] += 1
                return None
            self.pending_a[msg.seq_num] = msg
            return self._try_process(msg.seq_num, "A")

        def receive_b(self, msg: FeedMessage):
            if msg.seq_num in self.processed:
                self.stats["duplicates_discarded"] += 1
                return None
            self.pending_b[msg.seq_num] = msg
            return self._try_process(msg.seq_num, "B")

        def _try_process(self, seq_num, feed_id):
            if seq_num in self.processed:
                return None
            self.processed.add(seq_num)
            if feed_id == "A":
                self.stats["processed_from_a"] += 1
            else:
                self.stats["processed_from_b"] += 1

            # Advance expected sequence and process anything pending in order
            while self.next_expected_seq in self.processed:
                self.next_expected_seq += 1
            return feed_id

    # Simulate 20 messages with realistic A/B timing differences
    arb = ABFeedArbitrator()
    num_messages = 20

    print(f"\n  Simulating {num_messages} messages on A and B feeds...")
    print(f"  {'Seq':>4s}  {'Feed A (ns)':>12s}  {'Feed B (ns)':>12s}  {'Winner':>8s}  {'Notes'}")
    print(f"  {'-'*4}  {'-'*12}  {'-'*12}  {'-'*8}  {'-'*20}")

    for seq in range(1, num_messages + 1):
        base_time = seq * 1000  # 1 us between messages

        # Simulate A/B latency jitter
        a_latency = random.randint(100, 500)  # 100-500 ns jitter
        b_latency = random.randint(100, 500)

        # Occasionally drop a message on one feed (simulate packet loss)
        drop_a = random.random() < 0.05  # 5% drop rate
        drop_b = random.random() < 0.05

        msg_a = FeedMessage(seq, "AAPL", 150.00 + seq * 0.01, 100, base_time + a_latency)
        msg_b = FeedMessage(seq, "AAPL", 150.00 + seq * 0.01, 100, base_time + b_latency)

        notes = ""
        winner = "-"

        if drop_a and drop_b:
            notes = "DROPPED ON BOTH (gap!)"
        elif drop_a:
            notes = "dropped on A"
            arb.stats["gaps_detected_a"] += 1
            result = arb.receive_b(msg_b)
            if result:
                winner = "B"
                arb.stats["gaps_filled_from_alt"] += 1
        elif drop_b:
            notes = "dropped on B"
            arb.stats["gaps_detected_b"] += 1
            result = arb.receive_a(msg_a)
            if result:
                winner = "A"
                arb.stats["gaps_filled_from_alt"] += 1
        else:
            # Both arrive -- process whichever is first
            if a_latency <= b_latency:
                arb.receive_a(msg_a)
                arb.receive_b(msg_b)
                winner = "A"
            else:
                arb.receive_b(msg_b)
                arb.receive_a(msg_a)
                winner = "B"

        a_disp = f"{base_time + a_latency:>8d} ns" if not drop_a else "   (dropped)"
        b_disp = f"{base_time + b_latency:>8d} ns" if not drop_b else "   (dropped)"
        print(f"  {seq:>4d}  {a_disp:>12s}  {b_disp:>12s}  {winner:>8s}  {notes}")

    print(f"\n  Arbitration statistics:")
    for key, val in arb.stats.items():
        print(f"    {key:30s}: {val}")
    print()


# =============================================================================
# DEMO 4: Network Hop Latency Calculator
# =============================================================================

def demo_hop_latency_calculator():
    """
    Calculate total order-to-wire latency for different connectivity
    configurations, modeling each hop's contribution.
    """
    print("=" * 70)
    print("DEMO 4: Network Hop Latency Calculator")
    print("=" * 70)

    # Component latency models (nanoseconds)
    COMPONENTS = {
        "strategy_decision":     (50, 200,   "Strategy signal generation"),
        "risk_check":            (50, 200,   "Pre-trade risk validation"),
        "order_encode_fix":      (1000, 5000, "FIX order serialization"),
        "order_encode_binary":   (10, 50,    "Binary (OUCH) order serialization"),
        "kernel_network_stack":  (2000, 8000, "Standard kernel TCP stack"),
        "bypass_network_stack":  (100, 500,  "Kernel bypass (DPDK/ef_vi)"),
        "nic_tx":                (50, 100,   "NIC transmit (DMA to wire)"),
        "nic_rx":                (50, 100,   "NIC receive"),
        "switch_cutthrough":     (300, 500,  "Cut-through switch"),
        "switch_store_forward":  (1000, 5000, "Store-and-forward switch"),
        "fiber_per_meter":       (5, 5,      "Fiber propagation (per meter)"),
        "exchange_gateway":      (200, 1000, "Exchange order gateway"),
        "matching_engine":       (50, 500,   "Exchange matching engine"),
    }

    # Define configurations
    configs = {
        "Ultra-low-latency (HFT)": {
            "description": "Cross-connect, kernel bypass, binary protocol",
            "hops": [
                ("strategy_decision", 1),
                ("risk_check", 1),
                ("order_encode_binary", 1),
                ("bypass_network_stack", 1),
                ("nic_tx", 1),
                ("fiber_per_meter", 30),  # 30m cross-connect
                ("nic_rx", 1),
                ("exchange_gateway", 1),
                ("matching_engine", 1),
            ]
        },
        "Standard colo (mid-freq)": {
            "description": "Switch port, kernel TCP, FIX protocol",
            "hops": [
                ("strategy_decision", 1),
                ("risk_check", 1),
                ("order_encode_fix", 1),
                ("kernel_network_stack", 1),
                ("nic_tx", 1),
                ("switch_store_forward", 2),  # 2 switch hops
                ("fiber_per_meter", 50),
                ("nic_rx", 1),
                ("exchange_gateway", 1),
                ("matching_engine", 1),
            ]
        },
        "Remote (WAN)": {
            "description": "Via telecom, multiple switches, high distance",
            "hops": [
                ("strategy_decision", 1),
                ("risk_check", 1),
                ("order_encode_fix", 1),
                ("kernel_network_stack", 1),
                ("nic_tx", 1),
                ("switch_store_forward", 5),
                ("fiber_per_meter", 50000),  # 50 km
                ("nic_rx", 1),
                ("exchange_gateway", 1),
                ("matching_engine", 1),
            ]
        },
    }

    for name, config in configs.items():
        print(f"\n  Configuration: {name}")
        print(f"  {config['description']}")
        print(f"  {'Component':<35s}  {'Count':>5s}  {'Min (ns)':>10s}  {'Max (ns)':>10s}")
        print(f"  {'-'*35}  {'-'*5}  {'-'*10}  {'-'*10}")

        total_min = 0
        total_max = 0
        for component, count in config["hops"]:
            cmin, cmax, desc = COMPONENTS[component]
            hop_min = cmin * count
            hop_max = cmax * count
            total_min += hop_min
            total_max += hop_max
            label = f"{desc}" + (f" x{count}" if count > 1 else "")
            print(f"  {label:<35s}  {count:>5d}  {hop_min:>10,d}  {hop_max:>10,d}")

        print(f"  {'TOTAL (one-way)':<35s}  {'':>5s}  {total_min:>10,d}  {total_max:>10,d}")

        # Convert to human-readable
        def fmt_latency(ns):
            if ns < 1000:
                return f"{ns} ns"
            elif ns < 1_000_000:
                return f"{ns/1000:.1f} us"
            else:
                return f"{ns/1_000_000:.1f} ms"

        print(f"  One-way latency range: {fmt_latency(total_min)} - {fmt_latency(total_max)}")
        print(f"  Round-trip estimate:   {fmt_latency(total_min*2)} - {fmt_latency(total_max*2)}")

    print()


# =============================================================================
# DEMO 5: Cross-Connect Distance and Propagation Delay
# =============================================================================

def demo_cross_connect_propagation():
    """
    Model fiber propagation delay for cross-connects of varying lengths
    and demonstrate the impact of distance equalization.

    Speed of light in vacuum:  299,792,458 m/s
    Speed of light in fiber:   ~199,861,639 m/s (refractive index ~1.5)
    Propagation delay:         ~5.0 ns per meter of fiber
    """
    print("=" * 70)
    print("DEMO 5: Cross-Connect Distance and Propagation Delay")
    print("=" * 70)

    SPEED_OF_LIGHT_VACUUM = 299_792_458       # m/s
    FIBER_REFRACTIVE_INDEX = 1.468            # typical single-mode fiber
    SPEED_OF_LIGHT_FIBER = SPEED_OF_LIGHT_VACUUM / FIBER_REFRACTIVE_INDEX
    NS_PER_METER = 1e9 / SPEED_OF_LIGHT_FIBER

    print(f"\n  Physical constants:")
    print(f"    Speed of light (vacuum): {SPEED_OF_LIGHT_VACUUM:>15,d} m/s")
    print(f"    Fiber refractive index:  {FIBER_REFRACTIVE_INDEX:>15.3f}")
    print(f"    Speed of light (fiber):  {SPEED_OF_LIGHT_FIBER:>15,.0f} m/s")
    print(f"    Propagation delay:       {NS_PER_METER:>15.2f} ns/m")

    # Scenario: Different firms at different distances from exchange equipment
    firms = [
        ("Firm A (closest rack)", 8),
        ("Firm B (mid-distance)", 25),
        ("Firm C (far side)",     42),
        ("Firm D (adjacent)",     12),
    ]

    max_distance = max(d for _, d in firms)

    print(f"\n  Without distance equalization:")
    print(f"  {'Firm':<30s}  {'Distance':>10s}  {'Prop. Delay':>12s}  {'Advantage':>12s}")
    print(f"  {'-'*30}  {'-'*10}  {'-'*12}  {'-'*12}")

    min_delay = min(d * NS_PER_METER for _, d in firms)
    for name, dist in firms:
        delay = dist * NS_PER_METER
        advantage = delay - min_delay
        sign = "+" if advantage > 0 else ""
        print(f"  {name:<30s}  {dist:>8d} m  {delay:>10.1f} ns  {sign}{advantage:>9.1f} ns")

    print(f"\n  With distance equalization (all cables = {max_distance}m):")
    print(f"  {'Firm':<30s}  {'Actual':>8s}  {'Extra Spool':>12s}  {'Total':>8s}  {'Delay':>10s}")
    print(f"  {'-'*30}  {'-'*8}  {'-'*12}  {'-'*8}  {'-'*10}")

    equalized_delay = max_distance * NS_PER_METER
    for name, dist in firms:
        spool = max_distance - dist
        print(f"  {name:<30s}  {dist:>6d} m  {spool:>10d} m  {max_distance:>6d} m  {equalized_delay:>8.1f} ns")

    print(f"\n  Result: All firms now have identical propagation delay of {equalized_delay:.1f} ns")
    print(f"  Maximum fairness correction: {(max_distance - min(d for _, d in firms)) * NS_PER_METER:.1f} ns")

    # Show how small these differences are relative to other latency sources
    print(f"\n  Context -- propagation delay vs. other latency sources:")
    comparisons = [
        ("30m fiber propagation", 30 * NS_PER_METER),
        ("Cut-through switch", 400),
        ("Kernel bypass stack", 300),
        ("Standard TCP stack", 5000),
        ("FIX message parse", 3000),
        ("Binary message parse", 30),
    ]
    for name, ns in comparisons:
        bar_len = int(ns / 100)
        bar = "#" * min(bar_len, 60)
        print(f"    {name:<30s}  {ns:>8.0f} ns  {bar}")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS
================================================================================

  1. CROSS-CONNECTS eliminate shared infrastructure and switch hops between
     a trading firm and the exchange -- the single most impactful physical
     optimization for latency-sensitive trading.

  2. A/B FEEDS provide redundancy and latency optimization. Smart arbitration
     processes whichever feed arrives first and uses the alternate for gap
     recovery, achieving both reliability and speed.

  3. BINARY PROTOCOLS (OUCH, BOE, ITCH) are 20-100x faster to parse than
     text-based FIX. The struct-overlay approach (pointer cast, no string
     parsing) is why HFT firms use native exchange protocols.

  4. THE ORDER PATH from strategy to fill involves ~10 discrete latency
     sources. In a colocated HFT setup, total round-trip is ~2-8 us.
     Each source must be independently measured and optimized.

  5. DISTANCE EQUALIZATION ensures fair access by making all cross-connects
     the same length. The propagation differences (tens of nanoseconds) are
     small relative to switch and software latency, but at HFT scales they
     matter.
================================================================================
"""


if __name__ == "__main__":
    demo_fix_protocol_parser()
    demo_binary_protocol()
    demo_ab_feed_arbitration()
    demo_hop_latency_calculator()
    demo_cross_connect_propagation()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - CME Group — Co-Location & Data Center Services: Aurora matching-engine
#   hall, equidistant GLink cross-connects, cabinet power tiers —
#   https://www.cmegroup.com/solutions/co-location.html
# - Nasdaq — Carteret co-location & connectivity (order/market-data ports,
#   cross-connects to the matching engine) —
#   https://www.nasdaqtrader.com/Trader.aspx?id=colo
# - AMD/Xilinx (Solarflare) OpenOnload — kernel-bypass stack for the
#   order/feed NIC path — https://github.com/Xilinx-CNS/onload
# =============================================================================
