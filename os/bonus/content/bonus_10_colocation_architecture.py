"""
Bonus 10: Co-location & Exchange Connectivity Architecture
==========================================================

Topics Covered:
    - Co-location facilities and why physical proximity matters
    - Network topology from exchange matching engine to trading strategy
    - Cross-connect vs shared switch connectivity
    - FPGA offloading for hardware-accelerated trading
    - Exchange protocols: FIX, ITCH/OUCH, SBE
    - Feed handlers: A/B feed arbitration, gap detection, recovery
    - Market microstructure: order books, matching engines, order types

=============================================================================
SECTION 1: CO-LOCATION -- WHY PHYSICAL PROXIMITY MATTERS
=============================================================================

Light travels through fiber optic cable at roughly 2/3 the speed of light
in vacuum. In fiber:

    Speed of light in fiber:  ~200,000 km/s  =  ~5 nanoseconds per meter

    Distance impact examples:
    +-----------------------+----------+------------------+
    | Scenario              | Distance | One-way latency  |
    +-----------------------+----------+------------------+
    | Same rack             | ~2m      |      ~10 ns      |
    | Same data center      | ~100m    |     ~500 ns      |
    | Cross-town (10 km)    | 10 km    |      ~50 us      |
    | NY to Chicago         | 1,200 km |      ~6 ms       |
    | NY to London          | 5,500 km |     ~27 ms       |
    +-----------------------+----------+------------------+

    A 100-meter cable length difference = 500 ns.
    In HFT, 500 ns absolutely determines who gets filled first.

    This is why firms pay $10,000-$20,000/month for a single rack in an
    exchange co-location facility. Key facilities:

        US Equities:   Equinix NY5, NY11 (Secaucus, NJ) -- NYSE/NASDAQ
                       Equinix NJ2 (Weehawken, NJ)
        US Options:    Equinix CH4 (Chicago) -- CBOE, CME
        US Futures:    CME Aurora Data Center (Aurora, IL)
        Europe:        Equinix LD4 (Slough, UK) -- LSE
                       Interxion FR2 (Frankfurt) -- Eurex, Deutsche Borse


    CO-LOCATED TRADING SYSTEM ARCHITECTURE
    =======================================

    +-------------------------------------------------------------------+
    |  EXCHANGE DATA CENTER (e.g., Equinix NY5)                         |
    |                                                                   |
    |  +------------------+    fiber     +-------------------+          |
    |  | Exchange Matching |------------>| Exchange Network  |          |
    |  | Engine (ME)       |<------------| Switch            |          |
    |  +------------------+             +-------------------+          |
    |                                          |                        |
    |                              +-----------+-----------+            |
    |                              |                       |            |
    |                     Cross-connect              Shared switch      |
    |                     (dedicated fiber)          (cheaper, slower)  |
    |                              |                       |            |
    |  +-----------+      +-------v-------+      +--------v--------+  |
    |  | Firm A    |      | Firm B        |      | Firm C          |  |
    |  | Rack      |      | Rack          |      | Rack            |  |
    |  |           |      |               |      |                 |  |
    |  | +-------+ |      | +-----------+ |      | +-----------+   |  |
    |  | | NIC   | |      | | FPGA NIC  | |      | | Standard  |   |  |
    |  | | (10G) | |      | | (Xilinx)  | |      | | NIC       |   |  |
    |  | +---+---+ |      | +-----+-----+ |      | +-----+-----+  |  |
    |  |     |     |      |       |       |      |       |         |  |
    |  | +---v---+ |      | +-----v-----+ |      | +-----v-----+  |  |
    |  | | CPU   | |      | | PCIe Bus  | |      | | CPU       |   |  |
    |  | +---+---+ |      | +-----+-----+ |      | +-----+-----+  |  |
    |  |     |     |      |       |       |      |       |         |  |
    |  | Strategy  |      | +-----v-----+ |      | Strategy       |  |
    |  |     |     |      | | CPU +     | |      |     |           |  |
    |  | Order out |      | | Strategy  | |      | Order out      |  |
    |  +-----------+      | +-----+-----+ |      +---------+------+  |
    |                     | | Order out | |                           |
    |                     | +-----------+ |                           |
    |                     +---------------+                           |
    +-------------------------------------------------------------------+


=============================================================================
SECTION 2: NETWORK TOPOLOGY -- EVERY HOP COUNTS
=============================================================================

The critical path from market data arrival to order submission:

    TICK-TO-TRADE PATH (each hop adds latency)
    ============================================

    Exchange Matching Engine
         |
         | ~0 (internal)
         v
    Exchange Network Switch          Hop 1: ~50-200 ns
         |
         | fiber (equalized length)
         v
    [Cross-connect OR Shared Switch] Hop 2: 0 ns (cross) or 100-300 ns (shared)
         |
         | fiber to rack
         v
    Network Interface Card (NIC)     Hop 3: ~500 ns - 1 us (interrupt/DMA)
         |
         | PCIe bus transfer
         v
    CPU / FPGA                       Hop 4: ~100-500 ns (PCIe)
         |
         | software processing
         v
    Trading Strategy                 Hop 5: ~1-50 us (software dependent)
         |
         | order construction
         v
    NIC (outbound)                   Hop 6: ~500 ns
         |
         v
    Exchange Matching Engine         ... reverse path

    Total tick-to-trade budget:
        FPGA path:    ~1-5 us
        Software:     ~10-50 us
        Slow software: ~100+ us

    Cable Length Equalization:
        Exchanges REQUIRE all cables from the exchange switch to
        participant racks to be the same length (e.g., all 30 meters).
        Shorter cables are coiled to pad length. This ensures no firm
        has a physical proximity advantage WITHIN the colo facility.
        The advantage comes from HOW you process, not WHERE your rack is.


=============================================================================
SECTION 3: CROSS-CONNECT vs SHARED SWITCH
=============================================================================

    Cross-connect: A dedicated, private fiber cable running directly from
    the exchange switch to your rack. No intermediate switch.
        Cost:    $500-$2,000/month per cable
        Latency: Eliminates one switch hop (~100-300 ns saved)
        Used by: Top-tier HFT firms

    Shared switch: A common switch provided by the colo facility.
    Multiple participants share it.
        Cost:    Cheaper, included in rack rental
        Latency: Adds 100-300 ns per hop
        Used by: Firms where sub-microsecond edge is not critical

    +-------------------+     +-------------------+
    | Exchange Switch   |     | Exchange Switch   |
    +--------+----------+     +--------+----------+
             |                         |
    CROSS-CONNECT              +-------v-------+
    (dedicated fiber)          | Shared Switch  |
             |                 | (added hop)    |
             |                 +---+---+---+---+
             |                     |   |   |
    +--------v----------+     +---v+ +v--+ +v--+
    | Firm A NIC        |     | B  | | C | | D |
    +-------------------+     +----+ +---+ +---+


=============================================================================
SECTION 4: FPGA OFFLOADING
=============================================================================

    FPGAs (Field-Programmable Gate Arrays) from Xilinx (now AMD) or
    Intel (formerly Altera) are used to process market data in hardware,
    bypassing the CPU entirely for the most latency-critical operations.

    FPGA-based NIC (e.g., Xilinx Alveo, Solarflare):

    +-----------------------------------------------------------+
    |  FPGA NIC Card                                            |
    |                                                           |
    |  +----------+    +-------------+    +-----------+         |
    |  | Ethernet |    | Market Data |    | Order     |         |
    |  | MAC      |--->| Parser      |--->| Generator |--+      |
    |  | (wire)   |    | (ITCH/SBE)  |    | (FIX/OUCH)|  |      |
    |  +----------+    +------+------+    +-----------+  |      |
    |                         |                          |      |
    |                    +----v----+                     |      |
    |                    | Signal  |                     |      |
    |                    | Logic   |                     |      |
    |                    +---------+                     |      |
    |                         |                          |      |
    |            PCIe to CPU  |        Direct to wire ---+      |
    +-----------------------------------------------------------+

    FPGA advantages:
        - Parse market data packets at wire speed (no CPU involvement)
        - Deterministic latency: no OS jitter, no cache misses, no GC
        - Can generate orders directly on the FPGA without CPU round-trip
        - Tick-to-trade in ~1-5 us (FPGA) vs ~10-50 us (software)

    FPGA disadvantages:
        - Much harder to develop (HDL: VHDL/Verilog, or HLS)
        - Longer development cycles (weeks vs hours for software changes)
        - Strategy changes require resynthesis and reprogramming
        - Limited logic capacity for complex strategies

    Firms like Jump Trading, Citadel Securities, and Tower Research
    invest heavily in FPGA engineering teams. Some have hundreds of
    FPGA engineers.


=============================================================================
SECTION 5: EXCHANGE PROTOCOLS
=============================================================================

    FIX Protocol (Financial Information eXchange)
    -----------------------------------------------
    Text-based, tag=value format, delimiter is SOH (0x01) character.
    Human-readable but slow to parse.

    Example FIX message (New Order Single):
    8=FIX.4.2|9=178|35=D|49=SENDER|56=TARGET|34=12|52=20240115-10:30:00|
    11=ORD001|21=1|55=AAPL|54=1|38=100|40=2|44=185.50|59=0|10=142|

    +------+--------+-------------------------------------------+
    | Tag  | Name   | Meaning                                   |
    +------+--------+-------------------------------------------+
    | 8    | Begin  | Protocol version: FIX.4.2                 |
    | 35   | MsgType| D = New Order Single                      |
    | 49   | Sender | Sending firm ID                           |
    | 55   | Symbol | Instrument: AAPL                          |
    | 54   | Side   | 1 = Buy, 2 = Sell                         |
    | 38   | Qty    | Order quantity: 100                       |
    | 40   | OrdType| 2 = Limit order                           |
    | 44   | Price  | Limit price: 185.50                       |
    | 10   | Chksum | Checksum for integrity                    |
    +------+--------+-------------------------------------------+

    Parsing FIX requires: scanning for '|' (SOH), splitting key=value,
    converting string values. Slow: ~1-10 us per message.


    ITCH Protocol (NASDAQ TotalView-ITCH)
    ----------------------------------------
    Binary, fixed-length messages. Each message type has a known size.
    No delimiters needed -- read N bytes, decode fixed fields.

    ITCH Add Order message layout (36 bytes):
    +--------+------+------+----------------------------------------+
    | Offset | Size | Type | Field                                  |
    +--------+------+------+----------------------------------------+
    |   0    |  1   | char | Message Type = 'A' (0x41)              |
    |   1    |  2   | u16  | Stock Locate                           |
    |   3    |  2   | u16  | Tracking Number                        |
    |   5    |  6   | u48  | Timestamp (nanoseconds since midnight) |
    |  11    |  8   | u64  | Order Reference Number                 |
    |  19    |  1   | char | Buy/Sell Indicator ('B' or 'S')        |
    |  20    |  4   | u32  | Shares (quantity)                      |
    |  24    |  8   | char | Stock (padded with spaces)             |
    |  32    |  4   | u32  | Price (fixed-point, 4 decimal places)  |
    +--------+------+------+----------------------------------------+
    Total: 36 bytes, fixed layout, no parsing ambiguity.

    Parsing ITCH: read struct, unpack fields. ~100-500 ns per message.
    Roughly 10x faster than FIX for equivalent data.


    SBE (Simple Binary Encoding)
    ------------------------------
    FIX-inspired but binary. Self-describing via XML schema. Used by
    CME (iLink), Eurex (ETI). Combines FIX semantics with binary speed.


    Protocol Comparison:
    +----------+--------+----------+-----------+-------------+
    | Protocol | Format | Parse    | Used By   | Typical Use |
    |          |        | Speed    |           |             |
    +----------+--------+----------+-----------+-------------+
    | FIX      | Text   | ~1-10 us | Universal | Orders      |
    | ITCH     | Binary | ~100 ns  | NASDAQ    | Market data |
    | OUCH     | Binary | ~100 ns  | NASDAQ    | Orders      |
    | SBE      | Binary | ~200 ns  | CME/Eurex | Both        |
    +----------+--------+----------+-----------+-------------+


=============================================================================
SECTION 6: FEED HANDLERS -- A/B FEED ARBITRATION
=============================================================================

    Exchanges send market data on TWO redundant multicast feeds: A and B.
    Both carry identical data with the same sequence numbers. This provides
    redundancy if one feed drops packets.

    A/B FEED ARBITRATION
    =====================

    Exchange Matching Engine
         |
         +-------- Feed A (multicast group 1) --------+
         |                                             |
         +-------- Feed B (multicast group 2) ---+     |
                                                 |     |
                                            +----v-----v----+
                                            |  Feed Handler |
                                            |               |
                                            | +-----------+ |
                                            | | Arbitrator| |
                                            | |           | |
                                            | | seq: 1001 | |
                                            | | A arrived | |
                                            | | first     | |
                                            | +-----------+ |
                                            |       |       |
                                            |       v       |
                                            | [Deduplicated |
                                            |  output stream|
                                            |  seq: 1001]   |
                                            +-------+-------+
                                                    |
                                                    v
                                            Trading Strategy

    Arbitration algorithm:
    1. Maintain expected next sequence number (initially 1)
    2. When message arrives on A or B:
       a. If seq == expected: ACCEPT, increment expected, deliver
       b. If seq < expected: DUPLICATE, discard (already seen on other line)
       c. If seq > expected: GAP detected, missing messages [expected..seq-1]
    3. On gap: wait briefly for other line, then request retransmission

    Gap Recovery Options:
        - Wait for the other line (A message may arrive on B shortly)
        - Request retransmission via TCP recovery channel
        - Request snapshot of full order book state
        - In extreme cases: reconnect and rebuild from snapshot


=============================================================================
SECTION 7: MARKET MICROSTRUCTURE BASICS
=============================================================================

    ORDER BOOK STRUCTURE
    =====================

    An order book maintains all resting (unmatched) orders for a symbol,
    sorted by price-time priority.

           BIDS (buy orders)          ASKS (sell orders)
           Sorted: highest first     Sorted: lowest first

    +------+---------+--------+  +--------+---------+------+
    | Time | Qty     | Price  |  | Price  | Qty     | Time |
    +------+---------+--------+  +--------+---------+------+
    | 10:01| 500     | 185.50 |  | 185.52 | 300     | 10:00|
    | 10:02| 200     | 185.50 |  | 185.52 | 100     | 10:02|
    | 10:00| 1000    | 185.49 |  | 185.53 | 500     | 10:01|
    | 10:03| 300     | 185.48 |  | 185.55 | 200     | 10:00|
    +------+---------+--------+  +--------+---------+------+
           ^                                        ^
           Best Bid = 185.50       Best Ask = 185.52
                      Spread = $0.02

    Price-Time Priority:
        1. Orders at BETTER prices execute first (higher bid, lower ask)
        2. At the SAME price, earlier orders execute first (FIFO)
        3. This is why latency matters: getting your order in first
           means better queue position at the same price level

    Order Types:
        Limit:  Buy/sell at specified price or better. Rests in book.
        Market: Buy/sell immediately at best available price.
        IOC:    Immediate-Or-Cancel. Fill what you can, cancel the rest.
        FOK:    Fill-Or-Kill. Fill entirely or cancel entirely.
        GTC:    Good-Till-Cancel. Rests until filled or explicitly canceled.

    Matching Engine:
        When an incoming order arrives:
        1. Compare against opposite side of the book
        2. If incoming BUY price >= best ASK price: MATCH (trade occurs)
        3. If incoming SELL price <= best BID price: MATCH
        4. If no match: order rests in the book (if limit order)
        5. Partial fills: remaining quantity stays in the book


=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q: Walk me through the architecture of a co-located trading system.

A: Starting from the exchange: The matching engine produces market data
   which goes to the exchange network switch. From there, data travels
   over fiber (with equalized cable lengths) to our rack via either a
   cross-connect (dedicated fiber, eliminates one hop) or through a
   shared switch. The data hits our NIC -- ideally an FPGA-based NIC
   that can parse the binary market data (ITCH/SBE) in hardware. The
   parsed data crosses the PCIe bus to reach the CPU where our strategy
   runs. The strategy makes a decision and constructs an order, which
   travels back through the NIC to the exchange. Total tick-to-trade
   budget: 1-5 us for FPGA-assisted, 10-50 us for pure software. Every
   nanosecond in this path is scrutinized and optimized.


Q: Why do exchanges equalize cable lengths?

A: Fairness. Within a co-location facility, different racks are at
   different physical distances from the exchange switch. Without
   equalization, a firm in a closer rack gets market data 10-100 ns
   earlier -- a meaningful advantage. Exchanges mandate that all cables
   from their switch to participant racks are the SAME length (e.g.,
   all 30 meters). Shorter runs are coiled up to pad the length. This
   ensures the competitive advantage comes from technology (faster
   parsing, better strategies) rather than physical placement. The
   CME Aurora facility is specifically designed with this in mind.


Q: Compare FIX and ITCH protocols for market data.

A: FIX is a text-based protocol using tag=value pairs separated by SOH
   characters (e.g., 55=AAPL|54=1|38=100|). It is human-readable,
   flexible, and widely supported, but slow to parse (~1-10 us) because
   it requires string scanning, splitting, and type conversion. ITCH is
   a binary protocol with fixed-length messages -- each message type has
   a known byte layout with fields at fixed offsets. Parsing is a simple
   struct unpack (~100-500 ns), roughly 10x faster. ITCH is used by
   NASDAQ for market data feeds; FIX is used more for order entry and
   session management. For latency-sensitive market data consumption,
   binary protocols like ITCH are strongly preferred.


Q: How does A/B feed arbitration work?

A: Exchanges send identical market data on two multicast feeds (A and B)
   for redundancy. Each message carries a sequence number. The feed
   handler tracks the expected next sequence number. When a message
   arrives on either line: if its sequence number matches expected, it
   is accepted and delivered to the strategy; if it is lower than
   expected, it is a duplicate (already received on the other line) and
   is discarded; if it is higher than expected, there is a gap --
   messages were lost. On gap detection, the handler waits briefly for
   the other line to deliver the missing messages, then falls back to
   TCP retransmission or snapshot recovery. This ensures no market data
   is missed while minimizing latency by accepting whichever line
   delivers each message first.


Q: What role do FPGAs play in modern HFT?

A: FPGAs sit on the NIC and process market data packets at wire speed
   in hardware, without CPU involvement. They parse binary protocol
   headers (Ethernet, IP, UDP) and extract market data fields (ITCH
   message type, price, quantity) in a deterministic pipeline -- no
   cache misses, no OS scheduling jitter, no garbage collection.
   Advanced setups generate orders directly on the FPGA: if the parsed
   market data triggers a simple signal (e.g., price crosses a
   threshold), the FPGA constructs and sends the order without ever
   touching the CPU. This achieves tick-to-trade latencies of 1-5 us
   versus 10-50 us for software. Firms like Jump Trading, Citadel, and
   Tower Research have large FPGA engineering teams. The tradeoff is
   development complexity: FPGA logic is written in VHDL/Verilog and
   takes weeks to modify versus hours for software.


=============================================================================
KEY TAKEAWAYS FOR HFT
=============================================================================

1. Physical proximity matters: 5 ns/meter in fiber means every meter
   of cable counts. Co-location eliminates kilometers of latency.

2. Every hop adds latency: cross-connects save 100-300 ns by removing
   the shared switch. This can be the difference between getting filled
   and missing the trade.

3. FPGA offloading reduces tick-to-trade from ~10-50 us (software) to
   ~1-5 us (hardware). The FPGA parses market data AND generates orders
   without CPU involvement.

4. Binary protocols (ITCH, SBE, OUCH) are ~10x faster to parse than
   text protocols (FIX). Market data feeds use binary; order entry
   increasingly uses binary too.

5. A/B feed arbitration ensures no market data is missed. First-arrival
   arbitration with sequence number tracking provides both speed and
   reliability.

6. The order book uses price-time priority: better prices execute first,
   and at the same price, earlier orders execute first. This is WHY
   latency matters -- faster order entry means better queue position.
"""

import struct
import time
import math
import random
import collections
import hashlib


# =============================================================================
# DEMO 1: FIX Protocol Message Parser
# =============================================================================

def demo_1_fix_protocol_parser():
    """
    Demonstrate parsing and building FIX protocol messages.
    FIX uses tag=value pairs separated by SOH (0x01) character.
    In display, we use '|' to represent SOH.
    """
    print("=" * 70)
    print("DEMO 1: FIX Protocol Message Parser")
    print("=" * 70)

    class FIXMessage:
        """Simple FIX message parser and builder."""

        # Common FIX tags
        TAG_NAMES = {
            8: "BeginString", 9: "BodyLength", 35: "MsgType",
            49: "SenderCompID", 56: "TargetCompID", 34: "MsgSeqNum",
            52: "SendingTime", 11: "ClOrdID", 21: "HandlInst",
            55: "Symbol", 54: "Side", 38: "OrderQty",
            40: "OrdType", 44: "Price", 59: "TimeInForce",
            10: "CheckSum", 150: "ExecType", 39: "OrdStatus",
            31: "LastPx", 32: "LastQty", 17: "ExecID",
        }

        MSG_TYPES = {
            "D": "NewOrderSingle", "F": "OrderCancelRequest",
            "8": "ExecutionReport", "0": "Heartbeat",
            "A": "Logon", "5": "Logout",
        }

        SIDES = {"1": "Buy", "2": "Sell"}
        ORD_TYPES = {"1": "Market", "2": "Limit", "3": "Stop"}
        TIF = {"0": "Day", "1": "GTC", "3": "IOC", "4": "FOK"}

        def __init__(self):
            self.fields = collections.OrderedDict()

        @classmethod
        def parse(cls, raw_msg, delimiter="|"):
            """Parse a FIX message string into structured fields."""
            msg = cls()
            pairs = raw_msg.strip().split(delimiter)
            for pair in pairs:
                pair = pair.strip()
                if "=" not in pair:
                    continue
                tag_str, value = pair.split("=", 1)
                try:
                    tag = int(tag_str)
                except ValueError:
                    continue
                msg.fields[tag] = value
            return msg

        def set_field(self, tag, value):
            self.fields[tag] = str(value)

        def get_field(self, tag):
            return self.fields.get(tag)

        def compute_checksum(self, body_str):
            """FIX checksum: sum of all bytes mod 256, zero-padded to 3."""
            total = sum(ord(c) for c in body_str)
            return f"{total % 256:03d}"

        def build(self, delimiter="|"):
            """Build a FIX message string with correct body length and checksum."""
            # Build body (everything between tag 9 and tag 10)
            body_fields = []
            for tag, value in self.fields.items():
                if tag not in (8, 9, 10):
                    body_fields.append(f"{tag}={value}")
            body = delimiter.join(body_fields) + delimiter

            begin = f"8={self.fields.get(8, 'FIX.4.2')}{delimiter}"
            length = f"9={len(body)}{delimiter}"
            msg_without_checksum = begin + length + body
            checksum = self.compute_checksum(msg_without_checksum)
            return msg_without_checksum + f"10={checksum}{delimiter}"

        def describe(self):
            """Human-readable description of the message."""
            lines = []
            msg_type = self.fields.get(35, "?")
            type_name = self.MSG_TYPES.get(msg_type, f"Unknown({msg_type})")
            lines.append(f"  Message Type: {type_name} ({msg_type})")
            lines.append(f"  {'Tag':<6} {'Name':<20} {'Value':<20}")
            lines.append(f"  {'-'*6} {'-'*20} {'-'*20}")
            for tag, value in self.fields.items():
                name = self.TAG_NAMES.get(tag, f"Tag{tag}")
                display = value
                if tag == 54:
                    display = f"{value} ({self.SIDES.get(value, '?')})"
                elif tag == 40:
                    display = f"{value} ({self.ORD_TYPES.get(value, '?')})"
                elif tag == 59:
                    display = f"{value} ({self.TIF.get(value, '?')})"
                lines.append(f"  {tag:<6} {name:<20} {display:<20}")
            return "\n".join(lines)

    # --- Parse a sample FIX message ---
    sample = ("8=FIX.4.2|9=178|35=D|49=HJMTRADING|56=NASDAQ|34=12|"
              "52=20240115-10:30:00.123456|11=ORD00042|21=1|55=AAPL|"
              "54=1|38=100|40=2|44=185.50|59=3|10=142|")

    print(f"\n  Raw FIX message:")
    print(f"  {sample}")

    msg = FIXMessage.parse(sample)
    print(f"\n  Parsed fields:")
    print(msg.describe())

    # --- Build a new order message ---
    print(f"\n  Building a new FIX order message:")
    order = FIXMessage()
    order.set_field(8, "FIX.4.2")
    order.set_field(35, "D")
    order.set_field(49, "MYALGO")
    order.set_field(56, "EXCHANGE")
    order.set_field(34, 1)
    order.set_field(52, "20240115-10:30:01.000000")
    order.set_field(11, "ORD00043")
    order.set_field(55, "MSFT")
    order.set_field(54, 2)  # Sell
    order.set_field(38, 500)
    order.set_field(40, 2)  # Limit
    order.set_field(44, "420.75")
    order.set_field(59, 0)  # Day

    built = order.build()
    print(f"  {built}")
    print(f"\n  Parsed back:")
    print(FIXMessage.parse(built).describe())

    # --- Benchmark parsing speed ---
    iterations = 10000
    start = time.perf_counter_ns()
    for _ in range(iterations):
        FIXMessage.parse(sample)
    elapsed_ns = time.perf_counter_ns() - start
    per_msg_ns = elapsed_ns / iterations
    print(f"\n  FIX parsing benchmark: {per_msg_ns:,.0f} ns/message "
          f"({per_msg_ns/1000:.1f} us) over {iterations:,} iterations")
    print(f"  (Real FPGA-parsed binary: ~100-500 ns -- "
          f"text parsing is {per_msg_ns/200:.0f}x slower)")


# =============================================================================
# DEMO 2: A/B Feed Arbitration Simulator
# =============================================================================

def demo_2_ab_feed_arbitration():
    """
    Simulate A/B feed arbitration with sequence number tracking,
    duplicate detection, and gap recovery.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: A/B Feed Arbitration Simulator")
    print("=" * 70)

    class MarketDataMessage:
        """Represents a single market data message."""
        def __init__(self, seq_num, symbol, price, qty, side, timestamp_ns):
            self.seq_num = seq_num
            self.symbol = symbol
            self.price = price
            self.qty = qty
            self.side = side
            self.timestamp_ns = timestamp_ns

        def __repr__(self):
            return (f"MD(seq={self.seq_num}, {self.symbol} "
                    f"{self.side} {self.qty}@{self.price:.2f})")

    class FeedLine:
        """Simulates one side of a multicast feed (A or B)."""
        def __init__(self, name, drop_rate=0.0, extra_latency_ns=0):
            self.name = name
            self.drop_rate = drop_rate
            self.extra_latency_ns = extra_latency_ns

        def transmit(self, msg):
            """Simulate transmitting a message. Returns None if dropped."""
            if random.random() < self.drop_rate:
                return None  # Packet lost
            return msg

    class FeedArbitrator:
        """
        Arbitrates between A and B feeds.
        Accepts first arrival, detects gaps, handles duplicates.
        """
        def __init__(self):
            self.expected_seq = 1
            self.delivered = []
            self.duplicates = 0
            self.gaps_detected = 0
            self.gap_messages_recovered = 0
            self.a_first_count = 0
            self.b_first_count = 0
            self.pending_gap = {}  # seq -> True for known gaps

        def on_message(self, msg, line_name):
            """Process an incoming message from line A or B."""
            if msg is None:
                return  # Dropped packet

            seq = msg.seq_num

            if seq < self.expected_seq:
                # Duplicate: already received on the other line
                self.duplicates += 1
                return "DUPLICATE"

            if seq == self.expected_seq:
                # Expected message: accept and deliver
                self.delivered.append(msg)
                self.expected_seq += 1

                if line_name == "A":
                    self.a_first_count += 1
                else:
                    self.b_first_count += 1

                # Check if we can deliver any buffered gap-recovery messages
                while self.expected_seq in self.pending_gap:
                    del self.pending_gap[self.expected_seq]
                    self.expected_seq += 1
                    self.gap_messages_recovered += 1

                return "ACCEPTED"

            if seq > self.expected_seq:
                # Gap detected: messages [expected_seq .. seq-1] are missing
                gap_size = seq - self.expected_seq
                self.gaps_detected += 1

                # Buffer this message for later delivery
                self.pending_gap[seq] = msg

                return f"GAP(missing {gap_size} msgs: {self.expected_seq}-{seq-1})"

        def recover_gap(self, messages):
            """Simulate gap recovery by providing missing messages."""
            for msg in sorted(messages, key=lambda m: m.seq_num):
                if msg.seq_num == self.expected_seq:
                    self.delivered.append(msg)
                    self.expected_seq += 1
                    self.gap_messages_recovered += 1

                    while self.expected_seq in self.pending_gap:
                        buffered = self.pending_gap.pop(self.expected_seq)
                        self.delivered.append(buffered)
                        self.expected_seq += 1
                        self.gap_messages_recovered += 1

        def stats(self):
            return {
                "delivered": len(self.delivered),
                "duplicates": self.duplicates,
                "gaps_detected": self.gaps_detected,
                "recovered": self.gap_messages_recovered,
                "a_first": self.a_first_count,
                "b_first": self.b_first_count,
                "next_expected": self.expected_seq,
            }

    # --- Simulate a feed session ---
    random.seed(42)
    num_messages = 50
    feed_a = FeedLine("A", drop_rate=0.05)  # 5% drop rate
    feed_b = FeedLine("B", drop_rate=0.08)  # 8% drop rate
    arbitrator = FeedArbitrator()

    symbols = ["AAPL", "MSFT", "GOOGL", "AMZN", "META"]
    base_time = 1705312200_000_000_000  # nanoseconds

    print(f"\n  Simulating {num_messages} market data messages...")
    print(f"  Feed A drop rate: {feed_a.drop_rate*100:.0f}%")
    print(f"  Feed B drop rate: {feed_b.drop_rate*100:.0f}%")
    print(f"\n  {'Seq':>4} {'Feed A':>12} {'Feed B':>12} {'Result':<30}")
    print(f"  {'-'*4} {'-'*12} {'-'*12} {'-'*30}")

    gap_recovery_needed = []
    display_count = 0

    for i in range(1, num_messages + 1):
        msg = MarketDataMessage(
            seq_num=i,
            symbol=random.choice(symbols),
            price=round(random.uniform(100, 500), 2),
            qty=random.randint(1, 10) * 100,
            side=random.choice(["B", "S"]),
            timestamp_ns=base_time + i * 1_000_000,
        )

        msg_a = feed_a.transmit(msg)
        msg_b = feed_b.transmit(msg)

        a_status = "received" if msg_a else "DROPPED"
        b_status = "received" if msg_b else "DROPPED"

        # Simulate A arriving slightly before B most of the time
        if msg_a and msg_b:
            if random.random() < 0.6:
                result_a = arbitrator.on_message(msg_a, "A")
                result_b = arbitrator.on_message(msg_b, "B")
                result = f"A: {result_a}"
            else:
                result_b = arbitrator.on_message(msg_b, "B")
                result_a = arbitrator.on_message(msg_a, "A")
                result = f"B: {result_b}"
        elif msg_a:
            result_a = arbitrator.on_message(msg_a, "A")
            result = f"A: {result_a}"
        elif msg_b:
            result_b = arbitrator.on_message(msg_b, "B")
            result = f"B: {result_b}"
        else:
            result = "BOTH DROPPED - need recovery"
            gap_recovery_needed.append(msg)

        if display_count < 20 or "GAP" in result or "DROPPED" in result:
            print(f"  {i:>4} {a_status:>12} {b_status:>12} {result:<30}")
            display_count += 1

    # Recover any gaps
    if gap_recovery_needed:
        print(f"\n  Recovering {len(gap_recovery_needed)} messages via TCP retransmission...")
        arbitrator.recover_gap(gap_recovery_needed)

    stats = arbitrator.stats()
    print(f"\n  Feed Arbitration Statistics:")
    print(f"  {'Messages delivered:':<30} {stats['delivered']:>6}")
    print(f"  {'Duplicates discarded:':<30} {stats['duplicates']:>6}")
    print(f"  {'Gaps detected:':<30} {stats['gaps_detected']:>6}")
    print(f"  {'Messages recovered:':<30} {stats['recovered']:>6}")
    print(f"  {'A delivered first:':<30} {stats['a_first']:>6}")
    print(f"  {'B delivered first:':<30} {stats['b_first']:>6}")


# =============================================================================
# DEMO 3: Latency Budget Calculator
# =============================================================================

def demo_3_latency_budget():
    """
    Model the latency budget for each component in the co-located
    trading system path. Measure simulated component latencies.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: Co-location Latency Budget Calculator")
    print("=" * 70)

    class LatencyComponent:
        """Models a single component in the tick-to-trade path."""
        def __init__(self, name, min_ns, typical_ns, worst_ns, description=""):
            self.name = name
            self.min_ns = min_ns
            self.typical_ns = typical_ns
            self.worst_ns = worst_ns
            self.description = description

    class LatencyBudget:
        """Calculates total tick-to-trade latency budget."""
        def __init__(self, name):
            self.name = name
            self.components = []

        def add(self, component):
            self.components.append(component)

        def total(self, scenario="typical"):
            field = f"{scenario}_ns"
            return sum(getattr(c, field) for c in self.components)

        def report(self):
            print(f"\n  Latency Budget: {self.name}")
            print(f"  {'='*70}")
            print(f"  {'Component':<30} {'Min':>8} {'Typical':>10} {'Worst':>10}")
            print(f"  {'':30} {'(ns)':>8} {'(ns)':>10} {'(ns)':>10}")
            print(f"  {'-'*30} {'-'*8} {'-'*10} {'-'*10}")

            for c in self.components:
                print(f"  {c.name:<30} {c.min_ns:>8,} {c.typical_ns:>10,} "
                      f"{c.worst_ns:>10,}")

            print(f"  {'-'*30} {'-'*8} {'-'*10} {'-'*10}")
            print(f"  {'TOTAL':<30} {self.total('min'):>8,} "
                  f"{self.total('typical'):>10,} {self.total('worst'):>10,}")
            print(f"\n  {'':30} {self.total('min')/1000:>7.1f}us "
                  f"{self.total('typical')/1000:>9.1f}us "
                  f"{self.total('worst')/1000:>9.1f}us")

    # --- FPGA-based system ---
    fpga_budget = LatencyBudget("FPGA-Accelerated System")
    fpga_budget.add(LatencyComponent(
        "Exchange switch", 50, 100, 200,
        "Exchange internal network switch"))
    fpga_budget.add(LatencyComponent(
        "Fiber (equalized 30m)", 150, 150, 150,
        "30 meters of fiber at ~5ns/m"))
    fpga_budget.add(LatencyComponent(
        "Cross-connect", 0, 0, 0,
        "Direct connection, no shared switch"))
    fpga_budget.add(LatencyComponent(
        "FPGA NIC (parse + decide)", 200, 500, 1500,
        "FPGA parses ITCH and runs signal logic"))
    fpga_budget.add(LatencyComponent(
        "FPGA order generation", 100, 300, 800,
        "FPGA builds and sends order packet"))
    fpga_budget.add(LatencyComponent(
        "Fiber return (30m)", 150, 150, 150,
        "Return path to exchange"))
    fpga_budget.add(LatencyComponent(
        "Exchange switch (return)", 50, 100, 200,
        "Exchange switch inbound"))

    fpga_budget.report()

    # --- Software-based system ---
    sw_budget = LatencyBudget("Software-Only System")
    sw_budget.add(LatencyComponent(
        "Exchange switch", 50, 100, 200))
    sw_budget.add(LatencyComponent(
        "Fiber (equalized 30m)", 150, 150, 150))
    sw_budget.add(LatencyComponent(
        "Shared switch", 100, 200, 500,
        "Shared switch adds a hop"))
    sw_budget.add(LatencyComponent(
        "NIC (interrupt/DMA)", 500, 1000, 3000,
        "Standard NIC with kernel bypass"))
    sw_budget.add(LatencyComponent(
        "PCIe bus transfer", 100, 300, 800))
    sw_budget.add(LatencyComponent(
        "OS + driver overhead", 200, 500, 5000,
        "Even with kernel bypass, some overhead"))
    sw_budget.add(LatencyComponent(
        "Market data parsing", 500, 2000, 10000,
        "Software FIX/ITCH parsing"))
    sw_budget.add(LatencyComponent(
        "Strategy logic", 1000, 5000, 30000,
        "C++ strategy execution"))
    sw_budget.add(LatencyComponent(
        "Order construction", 200, 500, 2000))
    sw_budget.add(LatencyComponent(
        "NIC (outbound)", 500, 1000, 3000))
    sw_budget.add(LatencyComponent(
        "Fiber return (30m)", 150, 150, 150))
    sw_budget.add(LatencyComponent(
        "Exchange switch (return)", 50, 100, 200))

    sw_budget.report()

    # --- Comparison ---
    fpga_typ = fpga_budget.total("typical")
    sw_typ = sw_budget.total("typical")
    print(f"\n  FPGA vs Software comparison (typical):")
    print(f"    FPGA:     {fpga_typ:>8,} ns ({fpga_typ/1000:.1f} us)")
    print(f"    Software: {sw_typ:>8,} ns ({sw_typ/1000:.1f} us)")
    print(f"    Delta:    {sw_typ - fpga_typ:>8,} ns ({(sw_typ-fpga_typ)/1000:.1f} us)")
    print(f"    Software is {sw_typ/fpga_typ:.1f}x slower")


# =============================================================================
# DEMO 4: Simple Order Book with Price-Time Priority
# =============================================================================

def demo_4_order_book():
    """
    Implement a simple order book with price-time priority matching.
    Demonstrates how exchanges match incoming orders against resting orders.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: Order Book with Price-Time Priority Matching")
    print("=" * 70)

    class Order:
        """Represents a single order."""
        _next_id = 1

        def __init__(self, side, price, qty, order_type="LIMIT"):
            self.order_id = Order._next_id
            Order._next_id += 1
            self.side = side          # "BUY" or "SELL"
            self.price = price        # Limit price
            self.qty = qty            # Remaining quantity
            self.original_qty = qty
            self.order_type = order_type  # LIMIT, MARKET, IOC, FOK
            self.timestamp = time.perf_counter_ns()

        def __repr__(self):
            return (f"Order(id={self.order_id}, {self.side} {self.qty}"
                    f"@{self.price:.2f}, type={self.order_type})")

    class Trade:
        """Represents an executed trade."""
        def __init__(self, buy_id, sell_id, price, qty, symbol):
            self.buy_id = buy_id
            self.sell_id = sell_id
            self.price = price
            self.qty = qty
            self.symbol = symbol
            self.timestamp = time.perf_counter_ns()

        def __repr__(self):
            return (f"Trade({self.symbol}: {self.qty}@{self.price:.2f}, "
                    f"buy={self.buy_id}, sell={self.sell_id})")

    class OrderBook:
        """
        Order book with price-time priority matching.
        Bids sorted: highest price first, then earliest time.
        Asks sorted: lowest price first, then earliest time.
        """
        def __init__(self, symbol):
            self.symbol = symbol
            self.bids = []  # List of (price, timestamp, Order)
            self.asks = []  # List of (price, timestamp, Order)
            self.trades = []

        def add_order(self, order):
            """Add an order, attempting to match against the opposite side."""
            fills = []

            if order.side == "BUY":
                fills = self._match_buy(order)
            elif order.side == "SELL":
                fills = self._match_sell(order)

            # Handle IOC: cancel remaining unfilled quantity
            if order.order_type == "IOC" and order.qty > 0:
                order.qty = 0  # Cancel remaining
                return fills

            # Handle FOK: if not fully filled, cancel everything
            if order.order_type == "FOK" and order.qty > 0:
                # FOK should be checked BEFORE matching in a real engine
                # This is simplified for demonstration
                order.qty = 0
                return []

            # If order has remaining quantity and is a limit order, rest in book
            if order.qty > 0 and order.order_type == "LIMIT":
                if order.side == "BUY":
                    self.bids.append((-order.price, order.timestamp, order))
                    self.bids.sort()  # Sort by -price (highest first), then time
                else:
                    self.asks.append((order.price, order.timestamp, order))
                    self.asks.sort()  # Sort by price (lowest first), then time

            return fills

        def _match_buy(self, buy_order):
            """Match incoming buy against resting sells (asks)."""
            fills = []
            while (buy_order.qty > 0 and self.asks and
                   (buy_order.order_type == "MARKET" or
                    buy_order.price >= self.asks[0][2].price)):
                _, _, ask = self.asks[0]
                fill_qty = min(buy_order.qty, ask.qty)
                fill_price = ask.price  # Price-time priority: trade at resting price

                trade = Trade(buy_order.order_id, ask.order_id,
                              fill_price, fill_qty, self.symbol)
                self.trades.append(trade)
                fills.append(trade)

                buy_order.qty -= fill_qty
                ask.qty -= fill_qty

                if ask.qty == 0:
                    self.asks.pop(0)

            return fills

        def _match_sell(self, sell_order):
            """Match incoming sell against resting buys (bids)."""
            fills = []
            while (sell_order.qty > 0 and self.bids and
                   (sell_order.order_type == "MARKET" or
                    sell_order.price <= self.bids[0][2].price)):
                _, _, bid = self.bids[0]
                fill_qty = min(sell_order.qty, bid.qty)
                fill_price = bid.price

                trade = Trade(bid.order_id, sell_order.order_id,
                              fill_price, fill_qty, self.symbol)
                self.trades.append(trade)
                fills.append(trade)

                sell_order.qty -= fill_qty
                bid.qty -= fill_qty

                if bid.qty == 0:
                    self.bids.pop(0)

            return fills

        def best_bid(self):
            return self.bids[0][2].price if self.bids else None

        def best_ask(self):
            return self.asks[0][2].price if self.asks else None

        def spread(self):
            bb, ba = self.best_bid(), self.best_ask()
            if bb and ba:
                return ba - bb
            return None

        def display(self, depth=5):
            """Display the order book."""
            print(f"\n  Order Book: {self.symbol}")
            bb, ba, sp = self.best_bid(), self.best_ask(), self.spread()
            if sp is not None:
                print(f"  Spread: ${sp:.2f}  |  BBO: {bb:.2f} x {ba:.2f}")
            print(f"\n  {'BIDS (Buy)':<35} | {'ASKS (Sell)':<35}")
            print(f"  {'Price':>10} {'Qty':>8} {'ID':>6}{'':>11} | "
                  f"{'Price':>10} {'Qty':>8} {'ID':>6}")
            print(f"  {'-'*35} | {'-'*35}")

            bid_display = [(b[2].price, b[2].qty, b[2].order_id)
                           for b in self.bids[:depth]]
            ask_display = [(a[2].price, a[2].qty, a[2].order_id)
                           for a in self.asks[:depth]]

            max_rows = max(len(bid_display), len(ask_display))
            for i in range(max_rows):
                if i < len(bid_display):
                    bp, bq, bi = bid_display[i]
                    bid_str = f"  {bp:>10.2f} {bq:>8} {bi:>6}{'':>11}"
                else:
                    bid_str = f"  {'':>35}"
                if i < len(ask_display):
                    ap, aq, ai = ask_display[i]
                    ask_str = f" {ap:>10.2f} {aq:>8} {ai:>6}"
                else:
                    ask_str = ""
                print(f"{bid_str} |{ask_str}")

    # --- Build and demonstrate an order book ---
    Order._next_id = 1
    book = OrderBook("AAPL")

    print(f"\n  Step 1: Adding resting limit orders...")
    for price, qty in [(185.48, 300), (185.49, 1000), (185.50, 500), (185.50, 200)]:
        order = Order("BUY", price, qty)
        book.add_order(order)
        print(f"    Added: BUY {qty}@{price:.2f} (ID={order.order_id})")

    for price, qty in [(185.52, 300), (185.52, 100), (185.53, 500), (185.55, 200)]:
        order = Order("SELL", price, qty)
        book.add_order(order)
        print(f"    Added: SELL {qty}@{price:.2f} (ID={order.order_id})")

    book.display()

    print(f"\n  Step 2: Incoming market buy order for 350 shares...")
    mkt_buy = Order("BUY", 999.99, 350, "MARKET")
    fills = book.add_order(mkt_buy)
    for t in fills:
        print(f"    FILL: {t}")
    book.display()

    print(f"\n  Step 3: Incoming limit sell at 185.49 for 800 shares...")
    aggr_sell = Order("SELL", 185.49, 800)
    fills = book.add_order(aggr_sell)
    for t in fills:
        print(f"    FILL: {t}")
    book.display()

    print(f"\n  Step 4: IOC order -- Buy 2000@185.53 (fill what you can)...")
    ioc = Order("BUY", 185.53, 2000, "IOC")
    fills = book.add_order(ioc)
    for t in fills:
        print(f"    FILL: {t}")
    print(f"    IOC remainder canceled: unfilled qty discarded")
    book.display()

    print(f"\n  Total trades executed: {len(book.trades)}")


# =============================================================================
# DEMO 5: Binary Protocol (ITCH-like) Message Encoder/Decoder
# =============================================================================

def demo_5_binary_protocol():
    """
    Implement an ITCH-like binary protocol encoder/decoder.
    Demonstrates why binary protocols are faster than text-based FIX.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: Binary Protocol (ITCH-like) Encoder/Decoder")
    print("=" * 70)

    class ITCHMessage:
        """
        Simplified ITCH-like binary message format.

        Add Order (type 'A'): 36 bytes
        +--------+------+------+-----------------------------------+
        | Offset | Size | Type | Field                             |
        +--------+------+------+-----------------------------------+
        |   0    |  1   | char | Message Type ('A')                |
        |   1    |  2   | u16  | Stock Locate                      |
        |   3    |  2   | u16  | Tracking Number                   |
        |   5    |  6   | u48  | Timestamp (ns since midnight)     |
        |  11    |  8   | u64  | Order Reference Number            |
        |  19    |  1   | char | Side ('B' or 'S')                 |
        |  20    |  4   | u32  | Shares                            |
        |  24    |  8   | str  | Stock (space-padded)              |
        |  32    |  4   | u32  | Price (fixed-point, 4 decimals)   |
        +--------+------+------+-----------------------------------+
        """
        # Message format: char, u16, u16, 6-byte ts, u64, char, u32, 8s, u32
        ADD_ORDER_FORMAT = "!c HH 6s Q c I 8s I"
        ADD_ORDER_SIZE = 36

        TRADE_FORMAT = "!c HH 6s Q c I 8s I Q"
        TRADE_SIZE = 44  # Adds match number (u64)

        MSG_TYPES = {
            ord('A'): "Add Order",
            ord('E'): "Order Executed",
            ord('X'): "Order Cancel",
            ord('D'): "Order Delete",
            ord('P'): "Trade (non-cross)",
        }

        @staticmethod
        def encode_price(price_float):
            """Convert float price to fixed-point integer (4 decimal places)."""
            return int(round(price_float * 10000))

        @staticmethod
        def decode_price(price_int):
            """Convert fixed-point integer back to float."""
            return price_int / 10000.0

        @staticmethod
        def encode_timestamp(hours, minutes, seconds, nanos=0):
            """Encode time as nanoseconds since midnight (6 bytes)."""
            total_ns = ((hours * 3600 + minutes * 60 + seconds)
                        * 1_000_000_000 + nanos)
            # Pack as 6 bytes (big-endian, pad with leading zeros)
            return total_ns.to_bytes(6, byteorder='big')

        @staticmethod
        def decode_timestamp(ts_bytes):
            """Decode 6-byte timestamp to (hours, minutes, seconds, nanos)."""
            total_ns = int.from_bytes(ts_bytes, byteorder='big')
            total_s = total_ns // 1_000_000_000
            nanos = total_ns % 1_000_000_000
            hours = total_s // 3600
            minutes = (total_s % 3600) // 60
            seconds = total_s % 60
            return hours, minutes, seconds, nanos

        @classmethod
        def encode_add_order(cls, stock_locate, tracking, timestamp_bytes,
                             order_ref, side, shares, stock, price):
            """Encode an Add Order message to bytes."""
            stock_padded = stock.ljust(8).encode('ascii')[:8]
            price_int = cls.encode_price(price)

            # Pack manually to handle the 6-byte timestamp
            data = bytearray(cls.ADD_ORDER_SIZE)
            data[0:1] = b'A'
            struct.pack_into('!H', data, 1, stock_locate)
            struct.pack_into('!H', data, 3, tracking)
            data[5:11] = timestamp_bytes
            struct.pack_into('!Q', data, 11, order_ref)
            data[19:20] = side.encode('ascii')
            struct.pack_into('!I', data, 20, shares)
            data[24:32] = stock_padded
            struct.pack_into('!I', data, 32, price_int)
            return bytes(data)

        @classmethod
        def decode_add_order(cls, data):
            """Decode an Add Order message from bytes."""
            if len(data) < cls.ADD_ORDER_SIZE:
                raise ValueError(f"Need {cls.ADD_ORDER_SIZE} bytes, got {len(data)}")

            msg_type = chr(data[0])
            stock_locate = struct.unpack_from('!H', data, 1)[0]
            tracking = struct.unpack_from('!H', data, 3)[0]
            timestamp_bytes = data[5:11]
            order_ref = struct.unpack_from('!Q', data, 11)[0]
            side = chr(data[19])
            shares = struct.unpack_from('!I', data, 20)[0]
            stock = data[24:32].decode('ascii').rstrip()
            price_int = struct.unpack_from('!I', data, 32)[0]

            h, m, s, ns = cls.decode_timestamp(timestamp_bytes)

            return {
                "type": msg_type,
                "type_name": cls.MSG_TYPES.get(data[0], "Unknown"),
                "stock_locate": stock_locate,
                "tracking": tracking,
                "timestamp": f"{h:02d}:{m:02d}:{s:02d}.{ns:09d}",
                "order_ref": order_ref,
                "side": side,
                "shares": shares,
                "stock": stock,
                "price": cls.decode_price(price_int),
            }

    # --- Encode and decode messages ---
    print(f"\n  Encoding ITCH-like Add Order messages...")

    orders = [
        (1, 1, (10, 30, 0, 123456789), 1000001, "B", 500, "AAPL", 185.5025),
        (1, 2, (10, 30, 0, 234567890), 1000002, "S", 300, "AAPL", 185.5200),
        (2, 3, (10, 30, 1, 0),         2000001, "B", 1000, "MSFT", 420.7500),
        (2, 4, (10, 30, 1, 100000000), 2000002, "S", 200, "GOOGL", 175.2500),
    ]

    encoded_messages = []
    for sl, tr, ts, ref, side, shares, stock, price in orders:
        ts_bytes = ITCHMessage.encode_timestamp(*ts)
        encoded = ITCHMessage.encode_add_order(
            sl, tr, ts_bytes, ref, side, shares, stock, price
        )
        encoded_messages.append(encoded)

        hex_str = encoded.hex()
        # Show first 20 bytes hex for readability
        hex_display = " ".join(hex_str[i:i+2] for i in range(0, min(40, len(hex_str)), 2))
        print(f"    {stock:<8} {side} {shares:>5}@{price:<10.4f} -> "
              f"{len(encoded)} bytes: {hex_display}...")

    print(f"\n  Decoding messages back:")
    for i, encoded in enumerate(encoded_messages):
        decoded = ITCHMessage.decode_add_order(encoded)
        print(f"    [{i+1}] {decoded['type_name']}: "
              f"{decoded['stock']} {decoded['side']} "
              f"{decoded['shares']}@{decoded['price']:.4f} "
              f"ref={decoded['order_ref']} ts={decoded['timestamp']}")

    # --- Benchmark: binary vs text parsing ---
    print(f"\n  Benchmark: Binary (ITCH) vs Text (FIX) parsing speed:")

    # Encode one message for repeated parsing
    ts_bytes = ITCHMessage.encode_timestamp(10, 30, 0, 123456789)
    binary_msg = ITCHMessage.encode_add_order(1, 1, ts_bytes, 1000001,
                                               "B", 500, "AAPL", 185.50)

    fix_msg = ("8=FIX.4.2|9=178|35=D|49=SENDER|56=TARGET|34=12|"
               "52=20240115-10:30:00|11=ORD001|55=AAPL|54=1|38=500|"
               "40=2|44=185.50|59=0|10=142|")

    iterations = 50000

    # Binary parsing benchmark
    start = time.perf_counter_ns()
    for _ in range(iterations):
        ITCHMessage.decode_add_order(binary_msg)
    binary_ns = time.perf_counter_ns() - start
    binary_per_msg = binary_ns / iterations

    # FIX parsing benchmark (simple split-based)
    def parse_fix_simple(msg):
        fields = {}
        for pair in msg.split("|"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                fields[int(k)] = v
        return fields

    start = time.perf_counter_ns()
    for _ in range(iterations):
        parse_fix_simple(fix_msg)
    fix_ns = time.perf_counter_ns() - start
    fix_per_msg = fix_ns / iterations

    print(f"\n    Binary (ITCH-like): {binary_per_msg:>8,.0f} ns/msg "
          f"({binary_per_msg/1000:.1f} us)")
    print(f"    Text (FIX-like):    {fix_per_msg:>8,.0f} ns/msg "
          f"({fix_per_msg/1000:.1f} us)")
    ratio = fix_per_msg / binary_per_msg if binary_per_msg > 0 else 0
    print(f"    Ratio:              {ratio:.1f}x faster for binary")
    print(f"\n    (In C/FPGA, the difference is even larger: "
          f"~100ns binary vs ~1-10us FIX)")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print(" BONUS 10: CO-LOCATION & EXCHANGE CONNECTIVITY ARCHITECTURE")
    print("=" * 70)

    demo_1_fix_protocol_parser()

    print("\n" + "-" * 70)

    demo_2_ab_feed_arbitration()

    print("\n" + "-" * 70)

    demo_3_latency_budget()

    print("\n" + "-" * 70)

    demo_4_order_book()

    print("\n" + "-" * 70)

    demo_5_binary_protocol()

    print("\n" + "=" * 70)
    print(" ALL DEMOS COMPLETE")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Nasdaq, "TotalView-ITCH 5.0 Specification" — the binary market-data
#   protocol taught here: message formats, add/execute/cancel order events
#   and the FPGA-friendly wire layout —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHSpecification_5.0.pdf
# - Linux kernel docs, "PTP hardware clock infrastructure" — NIC hardware
#   timestamping and IEEE 1588 sync that underpins colo latency budgets —
#   https://docs.kernel.org/driver-api/ptp.html
# =============================================================================
