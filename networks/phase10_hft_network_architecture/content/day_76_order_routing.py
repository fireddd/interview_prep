"""
================================================================================
DAY 76 - ORDER ROUTING AND FIX PROTOCOL
================================================================================

Phase 10: HFT Network Architecture | Order Routing Fundamentals

Topics Covered:
    1. Smart Order Routing (SOR) algorithms
    2. FIX protocol gateways and session management
    3. Drop copies for real-time trade confirmations
    4. Order types and their network implications
    5. Order acknowledgment latency and the full order lifecycle

================================================================================
SECTION 1: SMART ORDER ROUTING (SOR)
================================================================================

Smart Order Routing determines WHERE to send an order to achieve the best
execution. In a fragmented market with multiple venues (exchanges, dark pools,
ECNs), SOR is the decision layer between the trading strategy and the wire.

    Venue Selection Criteria:
    +---------------------+------------------------------------------------+
    | Factor              | Why It Matters                                 |
    +---------------------+------------------------------------------------+
    | Best price (NBBO)   | Regulatory requirement (Reg NMS in US)         |
    | Execution speed     | Faster fills reduce slippage and information   |
    |                     | leakage to other participants                  |
    | Liquidity depth     | Larger orders need venues with deeper books    |
    | Fee structure       | Maker/taker fees affect net execution cost     |
    | Dark pool access    | Reduces market impact for large block orders   |
    | Fill probability    | Historical fill rates per venue per symbol     |
    +---------------------+------------------------------------------------+

    Order Routing Architecture:

    +----------+     +-------+     +-----+     +-----------+
    | Strategy |---->|  OMS  |---->| SOR |---->| Exchange A | (best bid)
    | Engine   |     | Order |     |     |---->| Exchange B | (deepest book)
    |          |     | Mgmt  |     |     |---->| Dark Pool  | (block cross)
    +----------+     +-------+     +-----+     +-----------+
         ^               |            |
         |               v            v
         |          +--------+   +----------+
         +----------| Risk   |   | Latency  |
                    | Checks |   | Monitor  |
                    +--------+   +----------+

    SOR Decision Flow (per order):
    1. Receive order from OMS with symbol, side, quantity, constraints
    2. Query real-time market data from all connected venues
    3. Evaluate venues: price > latency > fill probability > fees
    4. Split order across venues if single venue cannot fill entirely
    5. Route child orders, track fills, and consolidate acknowledgments

INTERVIEW: How does SOR minimize market impact?
    Three mechanisms: (1) Dark pool routing hides order intent from the
    lit market, preventing front-running. (2) Order splitting distributes
    quantity across venues so no single venue shows the full size.
    (3) Latency-optimized routing ensures fills arrive before competitors
    can react to the information leakage from partial fills.

================================================================================
SECTION 2: FIX PROTOCOL GATEWAYS
================================================================================

FIX (Financial Information eXchange) is the dominant protocol for order
routing between buy-side firms, sell-side brokers, and exchanges. It uses
a tag=value encoding with SOH (0x01) delimiters.

    FIX Message Format (Tag=Value|):
    +------+------+-------+------+------+------+------+------+------+
    | 8=   | 9=   | 35=   | 49=  | 56=  | 34=  | 52=  | ...  | 10=  |
    | FIX  | Body | Msg   | Send | Targ | Seq  | Send | Appl | Chk  |
    | Ver  | Len  | Type  | Comp | Comp | Num  | Time | Data | Sum  |
    +------+------+-------+------+------+------+------+------+------+
    |<-- Standard Header ---------------------->|<-App->|<-Trailer->|

    Key Message Types (Tag 35):
    +------+--------------------+----------------------------------+
    | Type | Name               | Purpose                          |
    +------+--------------------+----------------------------------+
    | A    | Logon              | Initiate FIX session             |
    | 0    | Heartbeat          | Keep session alive               |
    | 1    | Test Request       | Solicit heartbeat                |
    | D    | New Order Single   | Submit a new order               |
    | 8    | Execution Report   | Fill, partial fill, reject, ack  |
    | F    | Order Cancel Req   | Request to cancel an order       |
    | 5    | Logout             | Terminate FIX session            |
    +------+--------------------+----------------------------------+

    FIX Session vs Application Layer:

    +------------------------------------------------------------+
    | APPLICATION LAYER                                          |
    |   New Order (D), Execution Report (8), Cancel (F)          |
    |   These carry business logic -- what to trade              |
    +------------------------------------------------------------+
    | SESSION LAYER                                              |
    |   Logon (A), Logout (5), Heartbeat (0), Sequence Nums      |
    |   These manage the connection -- reliable ordered delivery  |
    +------------------------------------------------------------+
    | TRANSPORT: TCP (typically port 9878 or custom)              |
    +------------------------------------------------------------+

    FIX Message Flow:

    Initiator                              Acceptor
    (Buy Side)                             (Exchange)
        |                                      |
        |---- Logon (A) [seq=1] -------------->|
        |<--- Logon (A) [seq=1] ---------------|
        |                                      |
        |---- Heartbeat (0) ------------------>|  every 30s
        |<--- Heartbeat (0) -------------------|
        |                                      |
        |---- New Order (D) [seq=2] ---------->|
        |<--- Exec Report (8) [ack, seq=2] ----|  order accepted
        |<--- Exec Report (8) [fill, seq=3] ---|  order filled
        |                                      |
        |---- Logout (5) --------------------->|
        |<--- Logout (5) ----------------------|

    Sequence Number Recovery:
    If a gap is detected (e.g., received seq=5 but expected seq=3), the
    receiver sends a Resend Request (35=2) for messages 3-4. The sender
    replays them. This is how FIX guarantees ordered, reliable delivery
    on top of TCP -- handling application-level retransmission.

INTERVIEW: Explain the FIX protocol session vs application layer.
    The session layer handles connection lifecycle (Logon, Logout, Heartbeat)
    and guarantees ordered delivery via sequence numbers. It is protocol
    infrastructure. The application layer carries business messages (orders,
    fills, cancels). This separation means you can restart a session and
    recover missed application messages via sequence number gap-fill without
    losing any orders or fills.

INTERVIEW: What happens if a FIX session drops mid-order?
    The order's state is preserved on the exchange side. On reconnect, both
    sides compare sequence numbers. The side that is behind requests a
    resend of missed messages. Any fills that occurred during the disconnect
    are replayed as Execution Reports. The key risk is that during the
    disconnect, the firm cannot cancel or modify orders -- they are "dark"
    to the firm but still live on the exchange. This is why firms implement
    cancel-on-disconnect (a FIX extension where the exchange automatically
    cancels all open orders if the session drops).

================================================================================
SECTION 3: DROP COPIES
================================================================================

A drop copy is a real-time copy of trade execution messages sent to a
secondary system (typically risk management) WITHOUT being in the critical
order path. The exchange or broker sends execution reports to both the
trading gateway and the drop copy destination independently.

    Drop Copy Architecture:

    +----------+      +----------+      +----------+
    | Strategy |----->| Trading  |----->| Exchange |
    | Engine   |      | Gateway  |<-----| Matching |
    +----------+      +----------+      | Engine   |
                          |             +----------+
                     (fill msg)              |
                          |            (drop copy -- separate FIX session)
                          v                  |
                     +----------+            v
                     | Position |      +----------+
                     | Tracker  |      | Risk Mgmt|
                     +----------+      | System   |
                                       +----------+
                                            |
                                            v
                                       +----------+
                                       | Compliance|
                                       | & Audit  |
                                       +----------+

    Why drop copies are off the critical path:
    - The exchange sends the fill to the trading gateway FIRST
    - Independently and in parallel, it sends the same fill to the drop
      copy FIX session
    - The trading gateway does NOT wait for the drop copy to be delivered
    - Risk systems receive fills with ~0 additional latency to trading

INTERVIEW: How do drop copies work without adding latency to the critical path?
    Drop copies are delivered over a separate, independent FIX session. The
    exchange matching engine publishes the execution report to both the
    primary trading session and the drop copy session in parallel. The
    trading gateway processes its fill immediately; it never waits for the
    drop copy delivery. The drop copy may arrive microseconds later, but
    that latency is absorbed by the risk system, not the trading path.

================================================================================
SECTION 4: ORDER TYPES AND NETWORK IMPLICATIONS
================================================================================

    +----------+----------------------------------------------------------+
    | Type     | Network Behavior                                        |
    +----------+----------------------------------------------------------+
    | Market   | Single round-trip: order -> fill. Fastest but no price   |
    |          | control. Crosses the spread immediately.                 |
    +----------+----------------------------------------------------------+
    | Limit    | May rest on book: order -> ack, then fill later (or      |
    |          | never). Requires monitoring for fills over time.         |
    +----------+----------------------------------------------------------+
    | IOC      | Immediate-or-Cancel: fill what you can now, cancel the   |
    | (Immed.  | rest. One round-trip for ack + partial fill + cancel.    |
    | or Cncl) | Aggressive -- used to sweep available liquidity.        |
    +----------+----------------------------------------------------------+
    | FOK      | Fill-or-Kill: fill the ENTIRE quantity or cancel all.    |
    | (Fill or | Binary outcome -- one round-trip, fill or reject.       |
    | Kill)    | Used when partial fills are unacceptable.                |
    +----------+----------------------------------------------------------+
    | Iceberg  | Only a visible slice is shown on the book. As the        |
    |          | visible part fills, the exchange reloads from the hidden |
    |          | reserve. Multiple fill messages over time.               |
    +----------+----------------------------------------------------------+

    Network messages per order type (typical):
    Market:   order -> ack -> fill                          = 3 msgs
    Limit:    order -> ack -> [wait] -> fill                = 3+ msgs
    IOC:      order -> ack -> partial_fill -> cancel_ack    = 4 msgs
    FOK:      order -> ack -> fill OR reject                = 3 msgs
    Iceberg:  order -> ack -> fill -> fill -> fill -> ...   = many msgs

================================================================================
SECTION 5: ORDER LIFECYCLE AND ACKNOWLEDGMENT LATENCY
================================================================================

    Full Order Lifecycle with Latency Annotations:

    Strategy    OMS        SOR       Gateway    Network    Exchange
       |         |          |          |          |          |
       |--order->|          |          |          |          |  ~1-5 us
       |         |--route-->|          |          |          |  ~1-3 us
       |         |          |--send--->|          |          |  ~1-2 us
       |         |          |          |--FIX---->|          |  ~0.5-1 us
       |         |          |          |          |--wire--->|  ~5-50 us
       |         |          |          |          |          |  (network)
       |         |          |          |          |  match   |  ~1-5 us
       |         |          |          |          |<--fill---|  ~5-50 us
       |         |          |          |<--FIX----|          |  ~0.5-1 us
       |         |          |<--ack----|          |          |  ~1-2 us
       |         |<--fill---|          |          |          |  ~1-3 us
       |<--fill--|          |          |          |          |  ~1-5 us
       |         |          |          |          |          |
       |<========= Total round-trip: ~20-150 us ==========>|

    Latency Budget Breakdown (co-located HFT):
    +----------------------------+------------------+
    | Component                  | Typical Latency  |
    +----------------------------+------------------+
    | Strategy decision          | 1-5 us           |
    | OMS processing             | 1-3 us           |
    | SOR venue selection        | 1-3 us           |
    | FIX encoding + gateway     | 1-3 us           |
    | Network (co-lo switch)     | 1-5 us           |
    | Exchange matching engine   | 1-10 us          |
    | Network (return)           | 1-5 us           |
    | FIX decode + fill process  | 1-3 us           |
    +----------------------------+------------------+
    | TOTAL (co-located)         | ~10-40 us        |
    | TOTAL (cross-datacenter)   | ~100-500 us      |
    +----------------------------+------------------+

INTERVIEW: Why is order acknowledgment latency critical?
    Because the time between sending an order and receiving the ack is the
    "blind window" where the firm does not know the order's state. During
    this window: (1) the market can move against the position, (2) risk
    limits cannot account for the pending order, (3) the strategy cannot
    make informed decisions about the next order. Minimizing this window
    is why HFT firms co-locate, use kernel bypass, and optimize every
    microsecond of the FIX gateway path.

================================================================================
SECTION 6: INTERVIEW Q&A
================================================================================

Q: Why do HFT firms use multiple FIX sessions to the same exchange?
A: Separate sessions for different strategies provide isolation -- a slow
   strategy cannot back-pressure a fast one. Each session has independent
   sequence numbers and flow control. Some firms run separate sessions per
   symbol group to minimize head-of-line blocking.

Q: What is the difference between cancel-on-disconnect and kill switch?
A: Cancel-on-disconnect is exchange-side: if the FIX session drops, the
   exchange cancels all open orders for that session automatically. A kill
   switch is firm-side: the risk system sends explicit cancel messages for
   all open orders. Cancel-on-disconnect is faster (no round-trip needed)
   but less granular.

Q: How does order splitting across venues create reconciliation challenges?
A: A parent order split into 5 child orders across 3 venues produces up
   to 15+ messages (orders, acks, partial fills, final fills). The OMS must
   correlate all child fills back to the parent order in real time, track
   partial fill quantities, and handle venue-specific reject codes. Any
   message loss or reordering can cause position discrepancies.

Q: What network optimization reduces FIX encoding overhead?
A: Binary FIX protocols like FIXT/SBE (Simple Binary Encoding) replace
   the ASCII tag=value format with fixed-width binary fields. This reduces
   message size by 50-70% and eliminates string parsing. Some exchanges
   offer native binary protocols (e.g., OUCH, ITCH) that bypass FIX
   entirely for the lowest latency.

================================================================================
DEMOS
================================================================================
"""

import time
import struct
import hashlib
import threading
import random
import sys
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Demo 1: FIX Message Parser/Builder
# ---------------------------------------------------------------------------

SOH = "|"  # Using pipe as visible delimiter (real FIX uses 0x01)

def fix_build_message(msg_type, sender, target, seq_num, fields):
    """Build a FIX-style message with tag=value encoding."""
    body_fields = OrderedDict()
    body_fields[35] = msg_type
    body_fields[49] = sender
    body_fields[56] = target
    body_fields[34] = str(seq_num)
    body_fields[52] = time.strftime("%Y%m%d-%H:%M:%S.000")
    body_fields.update(fields)

    body = SOH.join(f"{tag}={val}" for tag, val in body_fields.items())
    header = f"8=FIX.4.4{SOH}9={len(body)}"
    raw = f"{header}{SOH}{body}"

    # Compute checksum (sum of ASCII values mod 256)
    checksum = sum(ord(c) for c in raw.replace(SOH, chr(1))) % 256
    return f"{raw}{SOH}10={checksum:03d}{SOH}"


def fix_parse_message(raw):
    """Parse a FIX message string into a dict of tag -> value."""
    pairs = raw.strip(SOH).split(SOH)
    result = OrderedDict()
    for pair in pairs:
        if "=" in pair:
            tag, value = pair.split("=", 1)
            result[int(tag)] = value
    return result


TAG_NAMES = {
    8: "BeginString", 9: "BodyLength", 10: "CheckSum",
    35: "MsgType", 49: "SenderCompID", 56: "TargetCompID",
    34: "MsgSeqNum", 52: "SendingTime", 11: "ClOrdID",
    55: "Symbol", 54: "Side", 44: "Price", 38: "OrderQty",
    40: "OrdType", 59: "TimeInForce", 150: "ExecType",
    39: "OrdStatus", 14: "CumQty", 151: "LeavesQty",
    17: "ExecID", 37: "OrderID", 31: "LastPx", 32: "LastQty",
}


def demo_fix_message_parser():
    """Demonstrate building and parsing FIX protocol messages."""
    print("=" * 60)
    print("DEMO 1: FIX Message Parser/Builder")
    print("=" * 60)

    # Build a New Order Single (MsgType=D)
    order_fields = OrderedDict([
        (11, "ORD-001"),       # ClOrdID
        (55, "AAPL"),          # Symbol
        (54, "1"),             # Side: 1=Buy
        (44, "178.50"),        # Price
        (38, "500"),           # OrderQty
        (40, "2"),             # OrdType: 2=Limit
        (59, "0"),             # TimeInForce: 0=Day
    ])

    msg = fix_build_message("D", "HFTFIRM", "EXCHANGE", 42, order_fields)
    print(f"\n[*] Built New Order Single:")
    print(f"    Raw: {msg}")

    # Parse it back
    parsed = fix_parse_message(msg)
    print(f"\n[*] Parsed fields:")
    for tag, value in parsed.items():
        name = TAG_NAMES.get(tag, f"Tag{tag}")
        print(f"    {tag:>4} ({name:>16}): {value}")

    # Build an Execution Report (MsgType=8) -- fill
    fill_fields = OrderedDict([
        (37, "EXCH-9999"),     # OrderID
        (11, "ORD-001"),       # ClOrdID
        (17, "EXEC-5001"),     # ExecID
        (150, "F"),            # ExecType: F=Fill
        (39, "2"),             # OrdStatus: 2=Filled
        (55, "AAPL"),          # Symbol
        (54, "1"),             # Side
        (31, "178.48"),        # LastPx
        (32, "500"),           # LastQty
        (14, "500"),           # CumQty
        (151, "0"),            # LeavesQty
    ])

    fill_msg = fix_build_message("8", "EXCHANGE", "HFTFIRM", 43, fill_fields)
    print(f"\n[*] Built Execution Report (Fill):")
    print(f"    Raw: {fill_msg}")

    parsed_fill = fix_parse_message(fill_msg)
    print(f"\n[*] Parsed Execution Report:")
    for tag, value in parsed_fill.items():
        name = TAG_NAMES.get(tag, f"Tag{tag}")
        print(f"    {tag:>4} ({name:>16}): {value}")

    # Demonstrate checksum validation
    raw_checksum = int(parsed[10])
    recomputed = sum(
        ord(c) for c in msg.split(f"{SOH}10=")[0].replace(SOH, chr(1))
    ) % 256
    print(f"\n[*] Checksum validation: stored={raw_checksum:03d}, "
          f"computed={recomputed:03d}, valid={raw_checksum == recomputed}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Smart Order Routing Simulator
# ---------------------------------------------------------------------------

class Venue:
    """Simulated trading venue with price, depth, and latency."""
    def __init__(self, name, best_price, depth, latency_us, fee_bps, is_dark=False):
        self.name = name
        self.best_price = best_price
        self.depth = depth
        self.latency_us = latency_us
        self.fee_bps = fee_bps
        self.is_dark = is_dark

    def effective_cost(self, price, qty):
        """Total cost including fees."""
        fee = price * qty * self.fee_bps / 10000
        return price * qty + fee


def demo_smart_order_routing():
    """Simulate SOR venue selection based on price, latency, and depth."""
    print("=" * 60)
    print("DEMO 2: Smart Order Routing Simulator")
    print("=" * 60)

    venues = [
        Venue("NYSE",      178.50, 2000, 12, 0.30),
        Venue("NASDAQ",    178.48, 1500, 10, 0.25),
        Venue("BATS",      178.52, 800,  8,  0.15),
        Venue("IEX",       178.49, 600,  35, 0.09),
        Venue("DarkPool1", 178.47, 5000, 15, 0.05, is_dark=True),
    ]

    # Scenario 1: Small order -- best price wins
    order_qty = 200
    print(f"\n[Scenario 1] BUY {order_qty} shares -- small order, best price wins")
    print(f"    {'Venue':<12} {'Price':>8} {'Depth':>6} {'Latency':>8} "
          f"{'Fee(bps)':>9} {'EffCost':>12} {'Dark':>5}")
    print("    " + "-" * 62)

    scored = []
    for v in venues:
        eff = v.effective_cost(v.best_price, order_qty)
        scored.append((v, eff))
        print(f"    {v.name:<12} {v.best_price:>8.2f} {v.depth:>6} "
              f"{v.latency_us:>6}us {v.fee_bps:>8.2f} {eff:>12.2f} "
              f"{'Yes' if v.is_dark else 'No':>5}")

    best = min(scored, key=lambda x: x[1])
    print(f"    >> SOR routes to: {best[0].name} "
          f"(effective cost: ${best[1]:.2f})")

    # Scenario 2: Large order -- needs splitting
    order_qty = 3000
    print(f"\n[Scenario 2] BUY {order_qty} shares -- large order, needs splitting")

    remaining = order_qty
    allocations = []
    # Sort venues by effective price per share
    ranked = sorted(venues, key=lambda v: v.effective_cost(v.best_price, 1))

    for v in ranked:
        if remaining <= 0:
            break
        fill_qty = min(remaining, v.depth)
        allocations.append((v, fill_qty))
        remaining -= fill_qty

    print(f"    {'Venue':<12} {'Qty':>6} {'Price':>8} {'Cost':>12}")
    print("    " + "-" * 42)
    total_cost = 0
    for v, qty in allocations:
        cost = v.effective_cost(v.best_price, qty)
        total_cost += cost
        print(f"    {v.name:<12} {qty:>6} {v.best_price:>8.2f} {cost:>12.2f}")

    filled = order_qty - remaining
    print(f"    >> Filled {filled}/{order_qty} across {len(allocations)} venues")
    print(f"    >> Total cost: ${total_cost:,.2f} "
          f"(avg: ${total_cost / filled:.2f}/share)")
    if remaining > 0:
        print(f"    >> Unfilled: {remaining} shares (insufficient total depth)")

    # Scenario 3: Latency-sensitive -- fastest venue
    print(f"\n[Scenario 3] IOC sweep -- latency-sensitive, fastest venue first")
    fastest = sorted(venues, key=lambda v: v.latency_us)
    for i, v in enumerate(fastest):
        marker = " << SELECTED" if i == 0 else ""
        print(f"    {v.name:<12} {v.latency_us:>3}us  "
              f"price={v.best_price:.2f}{marker}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Order Lifecycle State Machine
# ---------------------------------------------------------------------------

class OrderStateMachine:
    """Track an order through its lifecycle with latency measurements."""

    STATES = ["CREATED", "SUBMITTED", "PENDING_ACK", "ACKNOWLEDGED",
              "PARTIAL_FILL", "FILLED", "CANCELLED", "REJECTED"]

    VALID_TRANSITIONS = {
        "CREATED":      ["SUBMITTED"],
        "SUBMITTED":    ["PENDING_ACK"],
        "PENDING_ACK":  ["ACKNOWLEDGED", "REJECTED"],
        "ACKNOWLEDGED": ["PARTIAL_FILL", "FILLED", "CANCELLED"],
        "PARTIAL_FILL": ["PARTIAL_FILL", "FILLED", "CANCELLED"],
        "FILLED":       [],
        "CANCELLED":    [],
        "REJECTED":     [],
    }

    def __init__(self, order_id, symbol, side, qty, price):
        self.order_id = order_id
        self.symbol = symbol
        self.side = side
        self.qty = qty
        self.price = price
        self.filled_qty = 0
        self.state = "CREATED"
        self.timestamps = {"CREATED": time.perf_counter_ns()}
        self.transitions = []

    def transition(self, new_state, filled_qty=0):
        if new_state not in self.VALID_TRANSITIONS.get(self.state, []):
            raise ValueError(
                f"Invalid transition: {self.state} -> {new_state}")
        old = self.state
        self.state = new_state
        self.timestamps[new_state] = time.perf_counter_ns()
        self.filled_qty += filled_qty
        self.transitions.append((old, new_state))

    def latency_us(self, from_state, to_state):
        if from_state in self.timestamps and to_state in self.timestamps:
            return (self.timestamps[to_state] -
                    self.timestamps[from_state]) / 1000
        return None

    def report(self):
        lines = [f"Order {self.order_id}: {self.side} {self.qty} "
                 f"{self.symbol} @ {self.price}"]
        lines.append(f"Final state: {self.state} "
                     f"(filled: {self.filled_qty}/{self.qty})")
        lines.append("Transitions:")
        for old, new in self.transitions:
            lat = self.latency_us(old, new)
            lines.append(f"  {old:>15} -> {new:<15} "
                         f"({lat:.1f} us)" if lat else
                         f"  {old:>15} -> {new:<15}")
        total = self.latency_us("CREATED", self.state)
        if total:
            lines.append(f"Total lifecycle: {total:.1f} us")
        return "\n".join(lines)


def demo_order_lifecycle():
    """Simulate a full order lifecycle with latency tracking."""
    print("=" * 60)
    print("DEMO 3: Order Lifecycle State Machine")
    print("=" * 60)

    # Scenario A: Normal fill
    print("\n[Scenario A] Limit order -- full fill")
    order_a = OrderStateMachine("ORD-101", "AAPL", "BUY", 500, 178.50)
    time.sleep(0.000002)
    order_a.transition("SUBMITTED")
    time.sleep(0.000003)
    order_a.transition("PENDING_ACK")
    time.sleep(0.000010)
    order_a.transition("ACKNOWLEDGED")
    time.sleep(0.000015)
    order_a.transition("FILLED", filled_qty=500)
    print(order_a.report())

    # Scenario B: Partial fills
    print("\n[Scenario B] Limit order -- partial fills")
    order_b = OrderStateMachine("ORD-102", "MSFT", "SELL", 1000, 415.20)
    time.sleep(0.000002)
    order_b.transition("SUBMITTED")
    time.sleep(0.000003)
    order_b.transition("PENDING_ACK")
    time.sleep(0.000008)
    order_b.transition("ACKNOWLEDGED")
    time.sleep(0.000020)
    order_b.transition("PARTIAL_FILL", filled_qty=300)
    time.sleep(0.000025)
    order_b.transition("PARTIAL_FILL", filled_qty=400)
    time.sleep(0.000010)
    order_b.transition("FILLED", filled_qty=300)
    print(order_b.report())

    # Scenario C: Rejected order
    print("\n[Scenario C] Order rejected by exchange")
    order_c = OrderStateMachine("ORD-103", "TSLA", "BUY", 10000, 250.00)
    time.sleep(0.000002)
    order_c.transition("SUBMITTED")
    time.sleep(0.000003)
    order_c.transition("PENDING_ACK")
    time.sleep(0.000005)
    order_c.transition("REJECTED")
    print(order_c.report())
    print()


# ---------------------------------------------------------------------------
# Demo 4: Drop Copy Message Relay Simulator
# ---------------------------------------------------------------------------

def demo_drop_copy_relay():
    """Simulate drop copy delivery parallel to the trading path."""
    print("=" * 60)
    print("DEMO 4: Drop Copy Message Relay Simulator")
    print("=" * 60)

    drop_copy_log = []
    trading_log = []
    lock = threading.Lock()

    def exchange_send(exec_id, symbol, qty, price):
        """Simulate exchange sending fill to both trading and drop copy."""
        send_time = time.perf_counter_ns()

        # Trading path (primary -- lower latency)
        trading_latency_us = random.uniform(5, 15)
        time.sleep(trading_latency_us / 1_000_000)
        trading_arrival = time.perf_counter_ns()
        with lock:
            trading_log.append({
                "exec_id": exec_id, "symbol": symbol,
                "qty": qty, "price": price,
                "latency_us": (trading_arrival - send_time) / 1000,
            })

        # Drop copy path (parallel -- slightly higher latency)
        drop_latency_us = random.uniform(10, 30)
        time.sleep(drop_latency_us / 1_000_000)
        drop_arrival = time.perf_counter_ns()
        with lock:
            drop_copy_log.append({
                "exec_id": exec_id, "symbol": symbol,
                "qty": qty, "price": price,
                "latency_us": (drop_arrival - send_time) / 1000,
            })

    # Simulate 6 fills
    fills = [
        ("EXEC-001", "AAPL", 100, 178.50),
        ("EXEC-002", "MSFT", 200, 415.20),
        ("EXEC-003", "GOOGL", 50, 175.30),
        ("EXEC-004", "AAPL", 300, 178.52),
        ("EXEC-005", "NVDA", 150, 130.10),
        ("EXEC-006", "MSFT", 100, 415.18),
    ]

    threads = []
    for fill in fills:
        t = threading.Thread(target=exchange_send, args=fill, daemon=True)
        t.start()
        threads.append(t)

    for t in threads:
        t.join(timeout=2)

    # Report
    print(f"\n{'ExecID':<12} {'Symbol':<7} {'Qty':>5} {'Price':>8} "
          f"{'Trading(us)':>12} {'DropCopy(us)':>13} {'Delta(us)':>10}")
    print("-" * 70)

    trading_by_id = {e["exec_id"]: e for e in trading_log}
    drop_by_id = {e["exec_id"]: e for e in drop_copy_log}

    for fill in fills:
        exec_id = fill[0]
        t_entry = trading_by_id.get(exec_id)
        d_entry = drop_by_id.get(exec_id)
        if t_entry and d_entry:
            delta = d_entry["latency_us"] - t_entry["latency_us"]
            print(f"{exec_id:<12} {t_entry['symbol']:<7} "
                  f"{t_entry['qty']:>5} {t_entry['price']:>8.2f} "
                  f"{t_entry['latency_us']:>10.1f}   "
                  f"{d_entry['latency_us']:>11.1f}   "
                  f"{delta:>8.1f}")

    avg_trading = sum(e["latency_us"] for e in trading_log) / len(trading_log)
    avg_drop = sum(e["latency_us"] for e in drop_copy_log) / len(drop_copy_log)
    print(f"\n[*] Average trading path latency:   {avg_trading:.1f} us")
    print(f"[*] Average drop copy latency:      {avg_drop:.1f} us")
    print(f"[*] Drop copy overhead vs trading:   {avg_drop - avg_trading:.1f} us")
    print("[*] Critical: drop copy NEVER blocks the trading path")
    print()


# ---------------------------------------------------------------------------
# Demo 5: FIX Session Heartbeat Mechanism
# ---------------------------------------------------------------------------

def demo_fix_heartbeat():
    """Simulate FIX session heartbeat and gap detection."""
    print("=" * 60)
    print("DEMO 5: FIX Session Heartbeat Mechanism")
    print("=" * 60)

    class FIXSession:
        """Simplified FIX session with heartbeat and sequence tracking."""
        def __init__(self, comp_id, target_id, heartbeat_interval_ms=100):
            self.comp_id = comp_id
            self.target_id = target_id
            self.heartbeat_interval_ms = heartbeat_interval_ms
            self.outgoing_seq = 1
            self.incoming_seq = 0
            self.last_sent = time.perf_counter()
            self.last_received = time.perf_counter()
            self.sent_messages = []
            self.state = "DISCONNECTED"
            self.gap_detected = False

        def send(self, msg_type, fields=None):
            msg = {
                "seq": self.outgoing_seq,
                "type": msg_type,
                "sender": self.comp_id,
                "target": self.target_id,
                "time": time.perf_counter(),
                "fields": fields or {},
            }
            self.sent_messages.append(msg)
            self.outgoing_seq += 1
            self.last_sent = time.perf_counter()
            return msg

        def receive(self, msg):
            expected = self.incoming_seq + 1
            actual = msg["seq"]
            self.last_received = time.perf_counter()

            if actual > expected:
                self.gap_detected = True
                return ("GAP", expected, actual)
            elif actual < expected:
                return ("DUPLICATE", expected, actual)
            else:
                self.incoming_seq = actual
                return ("OK", expected, actual)

        def needs_heartbeat(self):
            elapsed_ms = (time.perf_counter() - self.last_sent) * 1000
            return elapsed_ms >= self.heartbeat_interval_ms

        def check_timeout(self, timeout_factor=2.5):
            elapsed_ms = (time.perf_counter() - self.last_received) * 1000
            return elapsed_ms >= self.heartbeat_interval_ms * timeout_factor

    # Simulate a session
    initiator = FIXSession("HFTFIRM", "EXCHANGE", heartbeat_interval_ms=50)
    acceptor = FIXSession("EXCHANGE", "HFTFIRM", heartbeat_interval_ms=50)

    print("\n[Phase 1] Session establishment (Logon)")
    logon = initiator.send("Logon")
    initiator.state = "LOGON_SENT"
    print(f"    {initiator.comp_id} -> {acceptor.comp_id}: "
          f"Logon [seq={logon['seq']}]")

    status = acceptor.receive(logon)
    print(f"    {acceptor.comp_id}: received seq={logon['seq']} "
          f"(status={status[0]})")
    logon_ack = acceptor.send("Logon")
    acceptor.state = "ACTIVE"
    print(f"    {acceptor.comp_id} -> {initiator.comp_id}: "
          f"Logon [seq={logon_ack['seq']}]")

    status = initiator.receive(logon_ack)
    initiator.state = "ACTIVE"
    print(f"    {initiator.comp_id}: received seq={logon_ack['seq']} "
          f"(status={status[0]})")
    print(f"    Session ACTIVE. Heartbeat interval: "
          f"{initiator.heartbeat_interval_ms}ms")

    # Phase 2: Heartbeat exchange
    print("\n[Phase 2] Heartbeat exchange (3 rounds)")
    for i in range(3):
        time.sleep(0.01)
        hb = initiator.send("Heartbeat")
        status = acceptor.receive(hb)
        print(f"    Round {i+1}: {initiator.comp_id} -> Heartbeat "
              f"[seq={hb['seq']}] (status={status[0]})")

        hb_resp = acceptor.send("Heartbeat")
        status = initiator.receive(hb_resp)
        print(f"    Round {i+1}: {acceptor.comp_id} -> Heartbeat "
              f"[seq={hb_resp['seq']}] (status={status[0]})")

    # Phase 3: Simulate sequence gap
    print("\n[Phase 3] Sequence gap detection")
    normal_msg = initiator.send("NewOrder")
    print(f"    {initiator.comp_id} -> NewOrder [seq={normal_msg['seq']}]")
    status = acceptor.receive(normal_msg)
    print(f"    {acceptor.comp_id}: received (status={status[0]})")

    # Simulate a lost message by incrementing seq without delivery
    lost_msg = initiator.send("NewOrder")
    print(f"    {initiator.comp_id} -> NewOrder [seq={lost_msg['seq']}] "
          f"** LOST IN TRANSIT **")

    next_msg = initiator.send("NewOrder")
    print(f"    {initiator.comp_id} -> NewOrder [seq={next_msg['seq']}]")
    status = acceptor.receive(next_msg)
    print(f"    {acceptor.comp_id}: received seq={next_msg['seq']} but "
          f"expected seq={status[1]} -> GAP DETECTED!")
    print(f"    {acceptor.comp_id}: requesting resend of "
          f"seq {status[1]} to {next_msg['seq'] - 1}")

    # Phase 4: Resend / gap fill
    print("\n[Phase 4] Gap recovery via resend")
    status = acceptor.receive(lost_msg)
    print(f"    {initiator.comp_id} -> Resend [seq={lost_msg['seq']}] "
          f"(status={status[0]})")
    status = acceptor.receive(next_msg)
    print(f"    {initiator.comp_id} -> Replay [seq={next_msg['seq']}] "
          f"(status={status[0]})")
    print(f"    Sequence recovered. "
          f"Acceptor expected_next={acceptor.incoming_seq + 1}")

    print(f"\n[*] Total messages sent by initiator: "
          f"{initiator.outgoing_seq - 1}")
    print(f"[*] Total messages sent by acceptor: "
          f"{acceptor.outgoing_seq - 1}")
    print()


# ---------------------------------------------------------------------------
# Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    print("""
================================================================================
KEY TAKEAWAYS
================================================================================

1. Smart Order Routing is the brain of HFT execution: it selects venues based
   on price, latency, depth, and fees. Large orders are split across venues to
   minimize market impact and maximize fill probability.

2. FIX protocol has two layers: the session layer (Logon, Heartbeat, sequence
   numbers) guarantees reliable ordered delivery; the application layer (orders,
   fills, cancels) carries the business logic. Sequence gaps trigger resend
   requests for recovery.

3. Drop copies deliver trade confirmations to risk systems over a SEPARATE FIX
   session in PARALLEL with the primary trading path. They add zero latency to
   the critical order-to-fill path.

4. Order types have distinct network profiles: Market orders produce 3 messages,
   IOC adds a cancel confirmation, iceberg orders generate many fill messages
   over time. Each additional message is a latency and bandwidth consideration.

5. Order acknowledgment latency is the "blind window" where the firm cannot see
   the order's state. Co-location, kernel bypass, binary protocols, and FPGA
   gateways all target reducing this window from milliseconds to single-digit
   microseconds.

6. INTERVIEW ESSENTIALS:
   - SOR minimizes market impact via dark pools, order splitting, and
     latency-optimized routing
   - FIX session drops are recovered via sequence number comparison and resend
   - Cancel-on-disconnect is exchange-side protection against session failure
   - Drop copies are independent parallel streams, not inline with trading
   - The full order lifecycle (strategy to fill) is 10-40us co-located,
     100-500us cross-datacenter
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("FIX message parser/builder", demo_fix_message_parser),
        "2": ("Smart order routing simulator", demo_smart_order_routing),
        "3": ("Order lifecycle state machine", demo_order_lifecycle),
        "4": ("Drop copy message relay", demo_drop_copy_relay),
        "5": ("FIX session heartbeat mechanism", demo_fix_heartbeat),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 76: Order Routing and FIX Protocol Demos")
        print("-" * 40)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python {sys.argv[0]} [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - FIX Trading Community — order-entry protocol standards (message types,
#   order lifecycle) — https://www.fixtrading.org/standards/
# - FIX Trading Community — FIXT 1.1 session protocol (logon, heartbeats,
#   sequence-number gap fill / resend) —
#   https://www.fixtrading.org/standards/fixt/
# - SEC — Regulation NMS adopting release (Rel. 34-51808): order-protection
#   and best-execution rules that drive smart order routing —
#   https://www.sec.gov/rules/final/34-51808.pdf
# =============================================================================
