"""
Exercise -- Day 76: Order Routing
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_76.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a Smart Order Router (SOR), what is the PRIMARY objective when
    splitting a large order across multiple venues?
    A) Minimizing the number of connections to exchanges
    B) Achieving best execution by optimizing price, liquidity, and fees
    C) Ensuring all venues receive equal order flow
    D) Reducing the total number of FIX messages sent

Q2: In the FIX protocol, what does tag 35 (MsgType) value "D" represent?
    A) Execution Report
    B) Order Cancel Request
    C) New Order Single
    D) Market Data Request

Q3: What is a "drop copy" in the context of order routing?
    A) A mechanism to discard duplicate orders
    B) A real-time copy of execution reports sent to a secondary system
       for risk management and compliance
    C) A backup order that is sent if the primary order fails
    D) A technique to reduce message size by dropping optional fields

Q4: When selecting a venue for a marketable order, which factor has the
    MOST impact on effective cost in HFT?
    A) The venue's geographic location
    B) Maker-rebate minus taker-fee combined with available liquidity
       at the NBBO
    C) The FIX protocol version supported by the venue
    D) The number of other participants on the venue

Q5: What is the purpose of the ClOrdID (tag 11) in FIX protocol?
    A) It identifies the exchange where the order is routed
    B) It is a unique client-assigned identifier that tracks an order
       through its entire lifecycle
    C) It specifies the order type (limit, market, etc.)
    D) It contains the checksum for message integrity

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  SOR aims for best execution: splitting across venues to capture
        the best available prices, sufficient liquidity, and minimize
        total fees including maker/taker rebates.

Q2 = C  MsgType "D" is New Order Single. "8" is Execution Report,
        "F" is Order Cancel Request, "V" is Market Data Request.

Q3 = B  Drop copies provide real-time duplicates of execution data to
        risk systems, compliance engines, and backup facilities without
        being in the critical trading path.

Q4 = B  Effective cost = price impact + fees. Maker-taker economics and
        displayed liquidity at NBBO directly determine realized cost per
        share. Geographic location affects latency, not direct cost.

Q5 = B  ClOrdID is assigned by the client (OMS) and uniquely identifies
        an order throughout its lifecycle including cancels and replaces,
        enabling correlation of all messages related to one order.
"""

import struct
import time
import hashlib
from collections import defaultdict
from typing import Dict, List, Tuple, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Simple Smart Order Router
# ============================================================================
# Implement a SOR that splits a large order across venues to achieve
# best execution. Consider price, available quantity, and fees.

class Venue:
    """Represents a trading venue with its order book and fee schedule."""
    def __init__(self, name: str, taker_fee: float, maker_rebate: float):
        self.name = name
        self.taker_fee = taker_fee      # fee per share for taking liquidity
        self.maker_rebate = maker_rebate  # rebate per share for adding liquidity
        # Order book: list of (price, quantity) tuples, sorted best first
        self.asks: List[Tuple[float, int]] = []
        self.bids: List[Tuple[float, int]] = []

    def add_ask(self, price: float, qty: int):
        self.asks.append((price, qty))
        self.asks.sort(key=lambda x: x[0])  # ascending for asks

    def add_bid(self, price: float, qty: int):
        self.bids.append((price, qty))
        self.bids.sort(key=lambda x: -x[0])  # descending for bids


def smart_order_route(venues: List[Venue], side: str, total_qty: int) -> List[dict]:
    """
    Route a buy or sell order across venues for best execution.

    For a BUY: sweep asks starting from lowest effective price (price + taker_fee).
    For a SELL: sweep bids starting from highest effective price (price - taker_fee).

    Args:
        venues: list of Venue objects with populated order books
        side: "BUY" or "SELL"
        total_qty: total shares to fill

    Returns:
        List of dicts: [{"venue": name, "price": float, "qty": int,
                         "effective_price": float}, ...]
        Orders should be sorted by execution sequence (best price first).
    """
    # TODO: Implement smart order routing
    # 1. Gather all available levels across venues with effective prices
    # 2. Sort by effective price (ascending for BUY, descending for SELL)
    # 3. Fill from best to worst until total_qty is reached
    # 4. Return the list of fills
    pass


# ============================================================================
# Exercise 2: FIX Message Parser
# ============================================================================
# Parse FIX protocol messages. FIX uses SOH (0x01) as delimiter between
# tag=value pairs. Implement parsing, validation, and field extraction.

FIX_SOH = "\x01"

FIX_MSG_TYPES = {
    "0": "Heartbeat",
    "A": "Logon",
    "5": "Logout",
    "D": "NewOrderSingle",
    "F": "OrderCancelRequest",
    "8": "ExecutionReport",
    "V": "MarketDataRequest",
}

FIX_TAGS = {
    8: "BeginString", 9: "BodyLength", 10: "CheckSum",
    11: "ClOrdID", 35: "MsgType", 38: "OrderQty",
    40: "OrdType", 44: "Price", 49: "SenderCompID",
    54: "Side", 55: "Symbol", 56: "TargetCompID",
    60: "TransactTime",
}


def parse_fix_message(raw: str) -> dict:
    """
    Parse a FIX message string into a dictionary of tag -> value.

    Args:
        raw: FIX message with SOH delimiters (e.g., "8=FIX.4.2|9=...|10=...")
             where | represents SOH (0x01)

    Returns:
        Dict with integer tags as keys and string values.
        Example: {8: "FIX.4.2", 35: "D", 55: "AAPL", ...}

    Raises:
        ValueError if checksum (tag 10) doesn't match.
    """
    # TODO: Implement FIX message parsing
    # 1. Split on SOH delimiter
    # 2. Parse each tag=value pair
    # 3. Validate checksum: sum of all bytes before tag 10, mod 256
    # 4. Return dict of parsed fields
    pass


def build_fix_new_order(sender: str, target: str, cl_ord_id: str,
                        symbol: str, side: str, qty: int,
                        price: float) -> str:
    """
    Build a FIX NewOrderSingle (MsgType=D) message.

    Must include: BeginString(8), BodyLength(9), MsgType(35),
    SenderCompID(49), TargetCompID(56), ClOrdID(11), Symbol(55),
    Side(54), OrderQty(38), OrdType(40)=2(Limit), Price(44),
    CheckSum(10).

    Returns:
        Complete FIX message as string with SOH delimiters.
    """
    # TODO: Implement FIX message builder
    # 1. Build body fields (everything between BodyLength and CheckSum)
    # 2. Calculate body length
    # 3. Build header with BeginString and BodyLength
    # 4. Calculate and append checksum
    pass


# ============================================================================
# Exercise 3: Order Lifecycle Simulator
# ============================================================================
# Simulate the full lifecycle of an order: New -> Acknowledged ->
# Partially Filled -> Filled (or Cancelled).

class OrderState:
    PENDING = "PENDING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class Order:
    def __init__(self, cl_ord_id: str, symbol: str, side: str,
                 qty: int, price: float):
        self.cl_ord_id = cl_ord_id
        self.symbol = symbol
        self.side = side
        self.qty = qty
        self.price = price
        self.filled_qty = 0
        self.avg_fill_price = 0.0
        self.state = OrderState.PENDING
        self.events: List[dict] = []

    def remaining_qty(self) -> int:
        return self.qty - self.filled_qty


class OrderLifecycleSimulator:
    """
    Simulates order state transitions and fill events.
    Validates that transitions are legal (e.g., cannot fill a cancelled order).
    """

    VALID_TRANSITIONS = {
        OrderState.PENDING: {OrderState.ACKNOWLEDGED, OrderState.REJECTED},
        OrderState.ACKNOWLEDGED: {OrderState.PARTIALLY_FILLED,
                                  OrderState.FILLED, OrderState.CANCELLED},
        OrderState.PARTIALLY_FILLED: {OrderState.PARTIALLY_FILLED,
                                      OrderState.FILLED, OrderState.CANCELLED},
        OrderState.FILLED: set(),
        OrderState.CANCELLED: set(),
        OrderState.REJECTED: set(),
    }

    def __init__(self):
        self.orders: Dict[str, Order] = {}

    def submit_order(self, order: Order) -> str:
        """Register a new order. Returns the cl_ord_id."""
        # TODO: Implement
        pass

    def acknowledge(self, cl_ord_id: str) -> bool:
        """Transition order to ACKNOWLEDGED. Returns True if valid."""
        # TODO: Implement state transition with validation
        pass

    def fill(self, cl_ord_id: str, fill_qty: int, fill_price: float) -> bool:
        """
        Apply a fill to an order. Update filled_qty, avg_fill_price, and
        transition to PARTIALLY_FILLED or FILLED.
        Returns True if valid.
        """
        # TODO: Implement fill logic
        # 1. Validate state allows filling
        # 2. Check fill_qty doesn't exceed remaining
        # 3. Update avg_fill_price as weighted average
        # 4. Transition to FILLED if fully filled, else PARTIALLY_FILLED
        pass

    def cancel(self, cl_ord_id: str) -> bool:
        """Cancel an order. Returns True if valid."""
        # TODO: Implement
        pass


# ============================================================================
# Exercise 4: Venue Selection Model
# ============================================================================
# Score and rank venues based on multiple factors relevant to HFT:
# latency, fill rate, fee structure, queue position, and toxicity.

class VenueScore:
    """Multi-factor venue scoring for order routing decisions."""

    def __init__(self, name: str, latency_us: float, fill_rate: float,
                 taker_fee: float, maker_rebate: float,
                 avg_queue_depth: int, toxicity: float):
        """
        Args:
            name: venue identifier
            latency_us: round-trip latency in microseconds
            fill_rate: historical fill rate 0.0 to 1.0
            taker_fee: cost per share for taking liquidity
            maker_rebate: rebate per share for providing liquidity
            avg_queue_depth: average shares ahead in queue at best price
            toxicity: fraction of fills that see adverse movement (0.0-1.0)
        """
        self.name = name
        self.latency_us = latency_us
        self.fill_rate = fill_rate
        self.taker_fee = taker_fee
        self.maker_rebate = maker_rebate
        self.avg_queue_depth = avg_queue_depth
        self.toxicity = toxicity


def rank_venues(venues: List[VenueScore], strategy: str = "aggressive") -> List[Tuple[str, float]]:
    """
    Rank venues by composite score based on strategy.

    Scoring weights by strategy:
        "aggressive" (taker): latency 0.3, fill_rate 0.3, fee 0.2, toxicity 0.2
        "passive" (maker): rebate 0.3, queue_depth 0.3, toxicity 0.2, fill_rate 0.2

    Normalize each factor to [0, 1] across the venue set.
    Higher score = better venue.

    Returns:
        List of (venue_name, score) sorted by score descending.
    """
    # TODO: Implement venue ranking
    # 1. Normalize each factor across venues (min-max scaling)
    # 2. For latency, queue_depth, taker_fee, toxicity: invert (lower is better)
    # 3. For fill_rate, maker_rebate: keep as-is (higher is better)
    # 4. Apply weights based on strategy
    # 5. Return sorted results
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_smart_order_route(venues, side, total_qty):
    all_levels = []
    for v in venues:
        book = v.asks if side == "BUY" else v.bids
        fee = v.taker_fee
        for price, qty in book:
            eff = price + fee if side == "BUY" else price - fee
            all_levels.append((eff, price, qty, v.name))
    if side == "BUY":
        all_levels.sort(key=lambda x: x[0])
    else:
        all_levels.sort(key=lambda x: -x[0])
    fills = []
    remaining = total_qty
    for eff, price, qty, venue_name in all_levels:
        if remaining <= 0:
            break
        fill_qty = min(qty, remaining)
        fills.append({"venue": venue_name, "price": price,
                       "qty": fill_qty, "effective_price": eff})
        remaining -= fill_qty
    return fills


def _solution_parse_fix_message(raw):
    pairs = raw.split(FIX_SOH)
    if pairs and pairs[-1] == "":
        pairs = pairs[:-1]
    result = {}
    checksum_pos = None
    for i, pair in enumerate(pairs):
        if "=" not in pair:
            continue
        tag_str, value = pair.split("=", 1)
        tag = int(tag_str)
        result[tag] = value
        if tag == 10:
            checksum_pos = i
    if 10 in result:
        body = FIX_SOH.join(pairs[:checksum_pos]) + FIX_SOH
        calc_sum = sum(ord(c) for c in body) % 256
        expected = int(result[10])
        if calc_sum != expected:
            raise ValueError(
                f"Checksum mismatch: calculated {calc_sum:03d}, "
                f"expected {int(result[10]):03d}")
    return result


def _solution_build_fix_new_order(sender, target, cl_ord_id, symbol,
                                   side, qty, price):
    side_val = "1" if side == "BUY" else "2"
    body_fields = (
        f"35=D{FIX_SOH}"
        f"49={sender}{FIX_SOH}"
        f"56={target}{FIX_SOH}"
        f"11={cl_ord_id}{FIX_SOH}"
        f"55={symbol}{FIX_SOH}"
        f"54={side_val}{FIX_SOH}"
        f"38={qty}{FIX_SOH}"
        f"40=2{FIX_SOH}"
        f"44={price}{FIX_SOH}"
    )
    body_len = len(body_fields)
    header = f"8=FIX.4.2{FIX_SOH}9={body_len}{FIX_SOH}"
    msg_without_checksum = header + body_fields
    checksum = sum(ord(c) for c in msg_without_checksum) % 256
    return msg_without_checksum + f"10={checksum:03d}{FIX_SOH}"


def _solution_order_lifecycle():
    class Sol(OrderLifecycleSimulator):
        def submit_order(self, order):
            self.orders[order.cl_ord_id] = order
            order.events.append({"action": "SUBMIT", "state": order.state})
            return order.cl_ord_id

        def acknowledge(self, cl_ord_id):
            order = self.orders.get(cl_ord_id)
            if not order:
                return False
            if OrderState.ACKNOWLEDGED not in self.VALID_TRANSITIONS[order.state]:
                return False
            order.state = OrderState.ACKNOWLEDGED
            order.events.append({"action": "ACK", "state": order.state})
            return True

        def fill(self, cl_ord_id, fill_qty, fill_price):
            order = self.orders.get(cl_ord_id)
            if not order:
                return False
            targets = {OrderState.PARTIALLY_FILLED, OrderState.FILLED}
            if not targets & self.VALID_TRANSITIONS[order.state]:
                return False
            if fill_qty > order.remaining_qty():
                return False
            total_cost = (order.avg_fill_price * order.filled_qty
                          + fill_price * fill_qty)
            order.filled_qty += fill_qty
            order.avg_fill_price = total_cost / order.filled_qty
            if order.filled_qty >= order.qty:
                order.state = OrderState.FILLED
            else:
                order.state = OrderState.PARTIALLY_FILLED
            order.events.append({"action": "FILL", "qty": fill_qty,
                                  "price": fill_price, "state": order.state})
            return True

        def cancel(self, cl_ord_id):
            order = self.orders.get(cl_ord_id)
            if not order:
                return False
            if OrderState.CANCELLED not in self.VALID_TRANSITIONS[order.state]:
                return False
            order.state = OrderState.CANCELLED
            order.events.append({"action": "CANCEL", "state": order.state})
            return True
    return Sol()


def _solution_rank_venues(venues, strategy="aggressive"):
    if not venues:
        return []

    def normalize(values, invert=False):
        mn, mx = min(values), max(values)
        if mx == mn:
            return [0.5] * len(values)
        normed = [(v - mn) / (mx - mn) for v in values]
        if invert:
            normed = [1.0 - n for n in normed]
        return normed

    lats = normalize([v.latency_us for v in venues], invert=True)
    fills = normalize([v.fill_rate for v in venues])
    fees = normalize([v.taker_fee for v in venues], invert=True)
    rebates = normalize([v.maker_rebate for v in venues])
    queues = normalize([v.avg_queue_depth for v in venues], invert=True)
    toxics = normalize([v.toxicity for v in venues], invert=True)

    results = []
    for i, v in enumerate(venues):
        if strategy == "aggressive":
            score = (0.3 * lats[i] + 0.3 * fills[i]
                     + 0.2 * fees[i] + 0.2 * toxics[i])
        else:
            score = (0.3 * rebates[i] + 0.3 * queues[i]
                     + 0.2 * toxics[i] + 0.2 * fills[i])
        results.append((v.name, round(score, 4)))
    results.sort(key=lambda x: -x[1])
    return results


# ============================================================================
# Test Harness
# ============================================================================

if __name__ == "__main__":
    passed = 0
    failed = 0

    def check(name, got, expected):
        global passed, failed
        if got == expected:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name}: expected {expected}, got {got}")

    # -- Test SOR --
    print("=== Exercise 1: Smart Order Router ===")
    v1 = Venue("NASDAQ", taker_fee=0.003, maker_rebate=0.002)
    v1.add_ask(100.01, 200)
    v1.add_ask(100.05, 500)
    v2 = Venue("ARCA", taker_fee=0.002, maker_rebate=0.001)
    v2.add_ask(100.02, 300)
    v2.add_ask(100.03, 400)

    result = smart_order_route([v1, v2], "BUY", 600)
    sol = _solution_smart_order_route([v1, v2], "BUY", 600)
    if result is not None:
        check("SOR fill count", len(result), len(sol))
        total = sum(f["qty"] for f in result)
        check("SOR total qty", total, 600)
        check("SOR first venue", result[0]["venue"], sol[0]["venue"])
    else:
        failed += 1
        print("  [FAIL] SOR returned None")

    # -- Test FIX Parser --
    print("\n=== Exercise 2: FIX Message Parser ===")
    test_msg = _solution_build_fix_new_order("CLIENT", "EXCHANGE",
                                              "ORD001", "AAPL", "BUY",
                                              100, 150.25)
    parsed = parse_fix_message(test_msg) if parse_fix_message else None
    sol_parsed = _solution_parse_fix_message(test_msg)
    if parsed is not None:
        check("FIX MsgType", parsed.get(35), "D")
        check("FIX Symbol", parsed.get(55), "AAPL")
        check("FIX ClOrdID", parsed.get(11), "ORD001")
    else:
        failed += 1
        print("  [FAIL] FIX parser returned None")

    built = build_fix_new_order("ME", "EXCH", "O2", "MSFT", "SELL", 50, 300.0)
    if built is not None:
        reparsed = _solution_parse_fix_message(built)
        check("FIX build MsgType", reparsed.get(35), "D")
        check("FIX build Side", reparsed.get(54), "2")
    else:
        failed += 1
        print("  [FAIL] FIX builder returned None")

    # -- Test Order Lifecycle --
    print("\n=== Exercise 3: Order Lifecycle ===")
    sim = OrderLifecycleSimulator()
    sol_sim = _solution_order_lifecycle()

    o = Order("CLO1", "AAPL", "BUY", 1000, 150.0)
    sim.submit_order(o)
    o2 = Order("CLO1s", "AAPL", "BUY", 1000, 150.0)
    sol_sim.submit_order(o2)

    ack_res = sim.acknowledge("CLO1")
    sol_sim.acknowledge("CLO1s")
    if ack_res is not None:
        check("Lifecycle ack", ack_res, True)
    else:
        failed += 1
        print("  [FAIL] acknowledge returned None")

    fill_res = sim.fill("CLO1", 400, 149.95)
    sol_sim.fill("CLO1s", 400, 149.95)
    if fill_res is not None:
        check("Lifecycle partial fill", fill_res, True)
        check("Lifecycle state", o.state, OrderState.PARTIALLY_FILLED)
    else:
        failed += 1
        print("  [FAIL] fill returned None")

    # -- Test Venue Ranking --
    print("\n=== Exercise 4: Venue Selection ===")
    venues_score = [
        VenueScore("NASDAQ", 50, 0.85, 0.003, 0.002, 1000, 0.15),
        VenueScore("ARCA", 45, 0.80, 0.002, 0.001, 800, 0.20),
        VenueScore("BATS", 40, 0.90, 0.0025, 0.0018, 600, 0.10),
    ]
    result = rank_venues(venues_score, "aggressive")
    sol_rank = _solution_rank_venues(venues_score, "aggressive")
    if result is not None:
        check("Venue rank count", len(result), 3)
        check("Venue top pick", result[0][0], sol_rank[0][0])
    else:
        failed += 1
        print("  [FAIL] rank_venues returned None")

    print(f"\n{'='*50}")
    print(f"Results: {passed} passed, {failed} failed")
