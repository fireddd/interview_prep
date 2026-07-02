"""
Exercise -- Day 75: Market Data Architecture
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_75.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary role of a feed handler in a market data architecture?
    A) To generate synthetic market data for backtesting
    B) To receive raw exchange data, parse protocol-specific messages,
       and normalize them into a common internal format
    C) To route customer orders to the correct exchange
    D) To store historical tick data in a database

Q2: What does NBBO stand for, and why is it critical for trading?
    A) National Best Bid and Offer -- it represents the best available
       prices across all exchanges and is required for best execution
    B) Networked Binary Broadcast Output -- the protocol for multicast
       market data delivery
    C) Non-Blocking Buffer Overflow -- a memory management technique
       for high-throughput data
    D) National Bureau of Business Operations -- the regulatory body
       overseeing exchanges

Q3: When a feed handler detects a sequence gap in incoming market data,
    what is the typical recovery strategy?
    A) Ignore the gap and continue processing new messages
    B) Shut down the trading system and alert operations
    C) Request retransmission from the exchange or switch to the backup
       feed to fill the gap, then resume normal processing
    D) Interpolate the missing data from surrounding messages

Q4: Why do HFT firms normalize market data from different exchanges into
    a single internal format?
    A) To reduce storage costs in the database
    B) To enable uniform processing logic across all venues, simplifying
       strategy code and enabling cross-venue arbitrage
    C) To comply with SEC reporting requirements
    D) To compress the data for faster network transmission

Q5: In a market data system, what is a "stale quote" and why is it
    dangerous for trading?
    A) A quote from a delisted security that should be filtered out
    B) A quote that has not been updated for longer than expected, which
       may no longer reflect the true market price and could lead to
       adverse fills if traded against
    C) A quote denominated in a foreign currency requiring conversion
    D) A quote from a dark pool that lacks transparency

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  A feed handler is the first component in the market data pipeline.
        It connects to exchange feeds (via multicast UDP, TCP, etc.),
        parses protocol-specific binary formats (ITCH, PITCH, OUCH, etc.),
        and normalizes messages into a common internal representation. This
        decouples downstream consumers from exchange-specific protocols.

Q2 = A  The National Best Bid and Offer is the highest bid and lowest
        offer across all exchanges for a given security. Regulation NMS
        requires brokers to execute at prices at least as good as the NBBO.
        HFT firms compute their own NBBO from direct feeds to get a faster,
        more accurate view than the SIP (Securities Information Processor).

Q3 = C  Sequence gaps indicate lost messages. The standard approach is to
        attempt recovery: check the backup (B) feed for the missing
        sequence range, request retransmission from the exchange gap-fill
        service, or in the worst case, request a full snapshot. Processing
        continues once the gap is filled to maintain a consistent book.

Q4 = B  Each exchange uses its own protocol and message format. Normalizing
        into a unified internal format means strategy code, risk checks,
        and order book logic only need to handle one format. This is
        essential for cross-venue strategies like statistical arbitrage
        and NBBO computation.

Q5 = B  A stale quote is one whose age exceeds a configured threshold,
        suggesting the feed may be delayed or the exchange is not sending
        updates. Trading against stale quotes is dangerous because the
        true market price may have moved, leading to adverse selection.
        Firms implement staleness detection to suppress stale venues.
"""

import struct
import time
import random
from collections import defaultdict, OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Build a Simple Feed Handler
# =============================================================================
def exercise_1():
    """
    Build a feed handler that receives raw exchange messages, parses them,
    and normalizes into a common internal format.

    Raw message format (exchange-specific, simplified):
      Exchange A: "A|<seq>|<symbol>|<side>|<price>|<qty>"
      Exchange B: "<seq>,<symbol>,<side>,<price>,<qty>,B"

    Normalized output format (dict):
      {"exchange": str, "seq": int, "symbol": str,
       "side": "bid"/"ask", "price": float, "qty": int}

    TODO:
    - Parse Exchange A format (pipe-delimited, side is 'B'/'S')
    - Parse Exchange B format (comma-delimited, side is 'BUY'/'SELL')
    - Return list of normalized message dicts
    """
    raw_feed_a = [
        "A|1|AAPL|B|150.25|100",
        "A|2|AAPL|S|150.30|200",
        "A|3|MSFT|B|310.00|50",
        "A|4|GOOG|S|2800.50|10",
        "A|5|AAPL|B|150.20|150",
    ]

    raw_feed_b = [
        "1,AAPL,BUY,150.22,120,B",
        "2,AAPL,SELL,150.35,80,B",
        "3,MSFT,BUY,309.95,75,B",
        "4,MSFT,SELL,310.10,60,B",
        "5,GOOG,BUY,2800.00,15,B",
    ]

    # TODO: Parse and normalize both feeds
    pass


# =============================================================================
# EXERCISE 2: Implement Sequence Gap Detector
# =============================================================================
def exercise_2():
    """
    Implement a sequence gap detector for a market data feed.

    The detector should:
    - Track expected next sequence number per feed
    - Detect gaps when a message arrives with seq > expected
    - Detect duplicates when a message arrives with seq < expected
    - Attempt recovery from the backup feed
    - Report unrecoverable gaps

    TODO:
    - Process primary feed messages in order
    - When a gap is detected, search backup feed for missing sequences
    - Track statistics: total processed, gaps detected, gaps recovered,
      duplicates detected
    - Return stats dict and list of unrecoverable gap ranges
    """
    # Primary feed -- has gaps (missing seq 4, 5, 12, 13, 14)
    primary_feed = [
        {"seq": 1, "data": "msg_1"},
        {"seq": 2, "data": "msg_2"},
        {"seq": 3, "data": "msg_3"},
        # gap: 4, 5 missing
        {"seq": 6, "data": "msg_6"},
        {"seq": 7, "data": "msg_7"},
        {"seq": 8, "data": "msg_8"},
        {"seq": 9, "data": "msg_9"},
        {"seq": 10, "data": "msg_10"},
        {"seq": 11, "data": "msg_11"},
        # gap: 12, 13, 14 missing
        {"seq": 15, "data": "msg_15"},
        {"seq": 16, "data": "msg_16"},
        {"seq": 16, "data": "msg_16_dup"},  # duplicate
        {"seq": 17, "data": "msg_17"},
    ]

    # Backup feed -- has some of the missing messages
    backup_feed = {
        4: {"seq": 4, "data": "msg_4"},
        5: {"seq": 5, "data": "msg_5"},
        # 12, 13, 14 also missing from backup
    }

    # TODO: Implement gap detection and recovery
    pass


# =============================================================================
# EXERCISE 3: Build Order Book from Updates
# =============================================================================
def exercise_3():
    """
    Build and maintain a limit order book from a stream of market data
    updates (add, modify, delete).

    The order book tracks:
    - Bids: sorted by price descending (best bid = highest)
    - Asks: sorted by price ascending (best ask = lowest)
    - Each price level has a total quantity

    Update types:
    - ADD:    add qty at a price level
    - MODIFY: change qty at a price level (absolute, not delta)
    - DELETE: remove a price level entirely

    TODO:
    - Process each update to maintain the book
    - After each update, compute best bid, best ask, spread, mid price
    - Return the final book state and BBO (best bid/offer)
    """
    updates = [
        {"action": "ADD",    "side": "bid", "price": 100.00, "qty": 500},
        {"action": "ADD",    "side": "bid", "price": 99.95,  "qty": 300},
        {"action": "ADD",    "side": "bid", "price": 99.90,  "qty": 800},
        {"action": "ADD",    "side": "ask", "price": 100.05, "qty": 400},
        {"action": "ADD",    "side": "ask", "price": 100.10, "qty": 600},
        {"action": "ADD",    "side": "ask", "price": 100.15, "qty": 200},
        {"action": "MODIFY", "side": "bid", "price": 100.00, "qty": 250},
        {"action": "ADD",    "side": "bid", "price": 100.02, "qty": 150},
        {"action": "DELETE", "side": "ask", "price": 100.05, "qty": 0},
        {"action": "ADD",    "side": "ask", "price": 100.03, "qty": 350},
    ]

    # TODO: Process updates and build the order book
    pass


# =============================================================================
# EXERCISE 4: Calculate NBBO from Multiple Venues
# =============================================================================
def exercise_4():
    """
    Calculate the National Best Bid and Offer (NBBO) from market data
    arriving from multiple exchanges.

    Each exchange provides its own BBO (best bid/offer). The NBBO is:
    - National Best Bid = highest bid across all exchanges
    - National Best Offer = lowest ask across all exchanges

    Additional requirements:
    - Detect locked markets (best bid == best ask across venues)
    - Detect crossed markets (best bid > best ask across venues)
    - Track which exchange is "at the NBBO" for each side
    - Handle stale quotes (age > threshold_ms should be excluded)

    TODO:
    - Process timestamped quotes from multiple exchanges
    - Compute NBBO at each timestamp
    - Flag locked/crossed conditions
    - Exclude stale quotes (older than STALENESS_THRESHOLD_MS)
    - Return list of NBBO snapshots with metadata
    """
    STALENESS_THRESHOLD_MS = 500

    # Timestamped quotes: (timestamp_ms, exchange, bid, bid_qty, ask, ask_qty)
    quotes = [
        (100,  "NYSE",   150.00, 300, 150.05, 200),
        (110,  "NASDAQ", 150.01, 500, 150.04, 400),
        (120,  "BATS",   149.99, 200, 150.06, 300),
        (200,  "ARCA",   150.02, 100, 150.03, 150),
        (300,  "NYSE",   150.03, 250, 150.03, 200),  # locked market
        (400,  "NASDAQ", 150.04, 300, 150.02, 400),  # crossed market
        (950,  "NYSE",   150.01, 200, 150.05, 300),  # BATS quote now stale
    ]

    # TODO: Compute NBBO from multi-venue quotes
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Build a Simple Feed Handler."""
    raw_feed_a = [
        "A|1|AAPL|B|150.25|100",
        "A|2|AAPL|S|150.30|200",
        "A|3|MSFT|B|310.00|50",
        "A|4|GOOG|S|2800.50|10",
        "A|5|AAPL|B|150.20|150",
    ]

    raw_feed_b = [
        "1,AAPL,BUY,150.22,120,B",
        "2,AAPL,SELL,150.35,80,B",
        "3,MSFT,BUY,309.95,75,B",
        "4,MSFT,SELL,310.10,60,B",
        "5,GOOG,BUY,2800.00,15,B",
    ]

    normalized = []

    for raw in raw_feed_a:
        parts = raw.split("|")
        side = "bid" if parts[3] == "B" else "ask"
        normalized.append({
            "exchange": "A",
            "seq": int(parts[1]),
            "symbol": parts[2],
            "side": side,
            "price": float(parts[4]),
            "qty": int(parts[5]),
        })

    for raw in raw_feed_b:
        parts = raw.split(",")
        side = "bid" if parts[2] == "BUY" else "ask"
        normalized.append({
            "exchange": "B",
            "seq": int(parts[0]),
            "symbol": parts[1],
            "side": side,
            "price": float(parts[3]),
            "qty": int(parts[4]),
        })

    print(f"Parsed {len(normalized)} messages total:")
    print(f"  Exchange A: {sum(1 for m in normalized if m['exchange'] == 'A')}")
    print(f"  Exchange B: {sum(1 for m in normalized if m['exchange'] == 'B')}")
    print()
    for msg in normalized:
        print(f"  [{msg['exchange']}] seq={msg['seq']:2d} {msg['symbol']:<5s} "
              f"{msg['side']:<3s} {msg['price']:>10.2f} x {msg['qty']}")

    return normalized


def solution_2():
    """Implement Sequence Gap Detector."""
    primary_feed = [
        {"seq": 1, "data": "msg_1"},
        {"seq": 2, "data": "msg_2"},
        {"seq": 3, "data": "msg_3"},
        {"seq": 6, "data": "msg_6"},
        {"seq": 7, "data": "msg_7"},
        {"seq": 8, "data": "msg_8"},
        {"seq": 9, "data": "msg_9"},
        {"seq": 10, "data": "msg_10"},
        {"seq": 11, "data": "msg_11"},
        {"seq": 15, "data": "msg_15"},
        {"seq": 16, "data": "msg_16"},
        {"seq": 16, "data": "msg_16_dup"},
        {"seq": 17, "data": "msg_17"},
    ]

    backup_feed = {
        4: {"seq": 4, "data": "msg_4"},
        5: {"seq": 5, "data": "msg_5"},
    }

    expected_seq = 1
    processed = []
    gaps_detected = 0
    gaps_recovered = 0
    duplicates = 0
    unrecoverable_gaps = []

    for msg in primary_feed:
        seq = msg["seq"]

        if seq < expected_seq:
            duplicates += 1
            print(f"  DUPLICATE: seq {seq} (expected {expected_seq})")
            continue

        if seq > expected_seq:
            gap_start = expected_seq
            gap_end = seq - 1
            gap_size = gap_end - gap_start + 1
            gaps_detected += gap_size
            print(f"  GAP DETECTED: seq {gap_start}-{gap_end} ({gap_size} messages)")

            recovered_count = 0
            unrecovered = []
            for missing_seq in range(gap_start, gap_end + 1):
                if missing_seq in backup_feed:
                    processed.append(backup_feed[missing_seq])
                    recovered_count += 1
                    print(f"    Recovered seq {missing_seq} from backup feed")
                else:
                    unrecovered.append(missing_seq)
                    print(f"    UNRECOVERABLE: seq {missing_seq}")

            gaps_recovered += recovered_count
            if unrecovered:
                unrecoverable_gaps.append((unrecovered[0], unrecovered[-1]))

        processed.append(msg)
        expected_seq = seq + 1

    stats = {
        "total_processed": len(processed),
        "gaps_detected": gaps_detected,
        "gaps_recovered": gaps_recovered,
        "gaps_unrecoverable": gaps_detected - gaps_recovered,
        "duplicates": duplicates,
    }

    print(f"\nGap Detection Stats:")
    for key, val in stats.items():
        print(f"  {key}: {val}")
    if unrecoverable_gaps:
        print(f"  Unrecoverable ranges: {unrecoverable_gaps}")

    return {"stats": stats, "unrecoverable_gaps": unrecoverable_gaps}


def solution_3():
    """Build Order Book from Updates."""
    updates = [
        {"action": "ADD",    "side": "bid", "price": 100.00, "qty": 500},
        {"action": "ADD",    "side": "bid", "price": 99.95,  "qty": 300},
        {"action": "ADD",    "side": "bid", "price": 99.90,  "qty": 800},
        {"action": "ADD",    "side": "ask", "price": 100.05, "qty": 400},
        {"action": "ADD",    "side": "ask", "price": 100.10, "qty": 600},
        {"action": "ADD",    "side": "ask", "price": 100.15, "qty": 200},
        {"action": "MODIFY", "side": "bid", "price": 100.00, "qty": 250},
        {"action": "ADD",    "side": "bid", "price": 100.02, "qty": 150},
        {"action": "DELETE", "side": "ask", "price": 100.05, "qty": 0},
        {"action": "ADD",    "side": "ask", "price": 100.03, "qty": 350},
    ]

    bids = {}  # price -> qty
    asks = {}  # price -> qty

    for i, update in enumerate(updates):
        action = update["action"]
        side = update["side"]
        price = update["price"]
        qty = update["qty"]
        book = bids if side == "bid" else asks

        if action == "ADD":
            book[price] = book.get(price, 0) + qty
        elif action == "MODIFY":
            book[price] = qty
        elif action == "DELETE":
            book.pop(price, None)

        best_bid = max(bids.keys()) if bids else None
        best_ask = min(asks.keys()) if asks else None

        if best_bid and best_ask:
            spread = best_ask - best_bid
            mid = (best_bid + best_ask) / 2
        else:
            spread = None
            mid = None

        print(f"  Update {i+1}: {action:6s} {side:3s} {price:>8.2f} x {qty:>4d}  |  "
              f"BBO: {best_bid or 0:.2f} / {best_ask or 0:.2f}  "
              f"spread: {spread:.2f}" if spread is not None else
              f"  Update {i+1}: {action:6s} {side:3s} {price:>8.2f} x {qty:>4d}  |  "
              f"BBO: building...")

    print("\nFinal Order Book:")
    print("  BIDS:")
    for price in sorted(bids.keys(), reverse=True):
        marker = " <-- best" if price == max(bids.keys()) else ""
        print(f"    {price:>8.2f} x {bids[price]:>5d}{marker}")
    print("  ASKS:")
    for price in sorted(asks.keys()):
        marker = " <-- best" if price == min(asks.keys()) else ""
        print(f"    {price:>8.2f} x {asks[price]:>5d}{marker}")

    best_bid = max(bids.keys())
    best_ask = min(asks.keys())
    spread = best_ask - best_bid
    mid = (best_bid + best_ask) / 2

    print(f"\n  Best Bid: {best_bid:.2f}, Best Ask: {best_ask:.2f}")
    print(f"  Spread: {spread:.2f}, Mid: {mid:.4f}")

    return {
        "bids": dict(sorted(bids.items(), reverse=True)),
        "asks": dict(sorted(asks.items())),
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread": spread,
        "mid": mid,
    }


def solution_4():
    """Calculate NBBO from Multiple Venues."""
    STALENESS_THRESHOLD_MS = 500

    quotes = [
        (100,  "NYSE",   150.00, 300, 150.05, 200),
        (110,  "NASDAQ", 150.01, 500, 150.04, 400),
        (120,  "BATS",   149.99, 200, 150.06, 300),
        (200,  "ARCA",   150.02, 100, 150.03, 150),
        (300,  "NYSE",   150.03, 250, 150.03, 200),
        (400,  "NASDAQ", 150.04, 300, 150.02, 400),
        (950,  "NYSE",   150.01, 200, 150.05, 300),
    ]

    venue_quotes = {}  # exchange -> (timestamp, bid, bid_qty, ask, ask_qty)
    nbbo_snapshots = []

    for ts, exchange, bid, bid_qty, ask, ask_qty in quotes:
        venue_quotes[exchange] = (ts, bid, bid_qty, ask, ask_qty)

        # Filter out stale quotes
        active_venues = {}
        for ex, (ex_ts, ex_bid, ex_bqty, ex_ask, ex_aqty) in venue_quotes.items():
            age = ts - ex_ts
            if age <= STALENESS_THRESHOLD_MS:
                active_venues[ex] = (ex_bid, ex_bqty, ex_ask, ex_aqty)
            else:
                pass  # stale, excluded

        if not active_venues:
            continue

        # Compute NBBO
        best_bid = -1
        best_bid_ex = None
        best_ask = float('inf')
        best_ask_ex = None

        for ex, (ex_bid, ex_bqty, ex_ask, ex_aqty) in active_venues.items():
            if ex_bid > best_bid:
                best_bid = ex_bid
                best_bid_ex = ex
                best_bid_qty = ex_bqty
            if ex_ask < best_ask:
                best_ask = ex_ask
                best_ask_ex = ex
                best_ask_qty = ex_aqty

        locked = abs(best_bid - best_ask) < 1e-9
        crossed = best_bid > best_ask + 1e-9
        spread = best_ask - best_bid

        condition = "NORMAL"
        if locked:
            condition = "LOCKED"
        elif crossed:
            condition = "CROSSED"

        stale_venues = set(venue_quotes.keys()) - set(active_venues.keys())

        snapshot = {
            "timestamp_ms": ts,
            "trigger_exchange": exchange,
            "nbbo_bid": best_bid,
            "nbbo_bid_exchange": best_bid_ex,
            "nbbo_ask": best_ask,
            "nbbo_ask_exchange": best_ask_ex,
            "spread": round(spread, 4),
            "condition": condition,
            "active_venues": len(active_venues),
            "stale_venues": list(stale_venues),
        }
        nbbo_snapshots.append(snapshot)

        flag = ""
        if condition != "NORMAL":
            flag = f"  *** {condition} ***"
        stale_info = f"  (stale: {list(stale_venues)})" if stale_venues else ""
        print(f"  t={ts:4d}ms  NBBO: {best_bid:.2f} ({best_bid_ex}) / "
              f"{best_ask:.2f} ({best_ask_ex})  spread={spread:.2f}"
              f"{flag}{stale_info}")

    return nbbo_snapshots


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("Day 75 -- Market Data Architecture")
    print("=" * 70)

    exercises = [
        ("Exercise 1: Simple Feed Handler", exercise_1, solution_1),
        ("Exercise 2: Sequence Gap Detector", exercise_2, solution_2),
        ("Exercise 3: Order Book from Updates", exercise_3, solution_3),
        ("Exercise 4: NBBO from Multiple Venues", exercise_4, solution_4),
    ]

    for title, exercise_fn, solution_fn in exercises:
        print(f"\n{'~' * 70}")
        print(f"  {title}")
        print(f"{'~' * 70}")
        result = exercise_fn()
        if result is None:
            print("  [not implemented yet -- showing solution]")
            solution_fn()
        else:
            print(f"  Result: {result}")
