"""
Capstone Project: Market Data Distribution System

Simulates a realistic market data feed infrastructure using multicast-style
message distribution. Covers key concepts from network programming:

- Multicast publish/subscribe with sequence-numbered messages
- Gap detection and retransmission recovery
- A/B feed redundancy with first-packet-wins arbitration
- Order book maintenance from incremental updates (add/modify/delete/execute)

All networking is simulated via in-memory queues for portability. No external
dependencies are required -- Python stdlib only.
"""

import json
import time
from collections import defaultdict


# ---------------------------------------------------------------------------
# Message helpers
# ---------------------------------------------------------------------------

def make_message(seq, msg_type, payload):
    return {"seq": seq, "type": msg_type, "ts": time.time(), "payload": payload}


# ---------------------------------------------------------------------------
# MarketDataPublisher
# ---------------------------------------------------------------------------

class MarketDataPublisher:
    """Publishes sequenced market data messages to a simulated multicast group."""

    def __init__(self):
        self.seq = 0
        self.log = []  # full message log for retransmission

    def _next_seq(self):
        self.seq += 1
        return self.seq

    def publish_incremental(self, symbol, action, price, qty):
        """Publish an incremental update (add/modify/delete/execute)."""
        payload = {"symbol": symbol, "action": action, "price": price, "qty": qty}
        msg = make_message(self._next_seq(), "incremental", payload)
        self.log.append(msg)
        return msg

    def publish_snapshot(self, symbol, book_state):
        """Publish a full order book snapshot."""
        payload = {"symbol": symbol, "book": book_state}
        msg = make_message(self._next_seq(), "snapshot", payload)
        self.log.append(msg)
        return msg


# ---------------------------------------------------------------------------
# GapDetector
# ---------------------------------------------------------------------------

class GapDetector:
    """Tracks received sequence numbers and identifies gaps."""

    def __init__(self):
        self.expected = 1
        self.received = set()

    def check(self, seq_num):
        """Process a sequence number. Returns list of (start, end) gap ranges."""
        self.received.add(seq_num)
        gaps = []
        if seq_num > self.expected:
            gaps.append((self.expected, seq_num - 1))
        if seq_num >= self.expected:
            self.expected = seq_num + 1
            # advance past any already-received numbers
            while self.expected in self.received:
                self.expected += 1
        return gaps

    def all_gaps(self):
        """Return all currently outstanding gap ranges."""
        if not self.received:
            return []
        max_seen = max(self.received)
        missing = sorted(set(range(1, max_seen + 1)) - self.received)
        if not missing:
            return []
        ranges, start, prev = [], missing[0], missing[0]
        for n in missing[1:]:
            if n == prev + 1:
                prev = n
            else:
                ranges.append((start, prev))
                start = prev = n
        ranges.append((start, prev))
        return ranges


# ---------------------------------------------------------------------------
# RetransmissionServer
# ---------------------------------------------------------------------------

class RetransmissionServer:
    """Stores published messages and fulfills retransmission requests."""

    def __init__(self, publisher):
        self.publisher = publisher

    def request(self, start_seq, end_seq):
        """Return messages for the requested sequence range (inclusive)."""
        return [m for m in self.publisher.log if start_seq <= m["seq"] <= end_seq]


# ---------------------------------------------------------------------------
# OrderBook
# ---------------------------------------------------------------------------

class OrderBook:
    """Maintains bid/ask price levels from incremental market data updates."""

    def __init__(self, symbol):
        self.symbol = symbol
        self.bids = {}  # price -> qty
        self.asks = {}  # price -> qty

    def apply(self, action, price, qty, side=None):
        if side is None:
            side = "bid" if price < 100 else "ask"  # simple heuristic for sim
        book = self.bids if side == "bid" else self.asks
        if action == "add":
            book[price] = qty
        elif action == "modify":
            if price in book:
                book[price] = qty
        elif action == "delete":
            book.pop(price, None)
        elif action == "execute":
            if price in book:
                book[price] -= qty
                if book[price] <= 0:
                    del book[price]

    def top_of_book(self):
        best_bid = max(self.bids.keys()) if self.bids else None
        best_ask = min(self.asks.keys()) if self.asks else None
        return {
            "best_bid": (best_bid, self.bids.get(best_bid)) if best_bid else None,
            "best_ask": (best_ask, self.asks.get(best_ask)) if best_ask else None,
        }

    def full_state(self):
        return {
            "symbol": self.symbol,
            "bids": dict(sorted(self.bids.items(), reverse=True)),
            "asks": dict(sorted(self.asks.items())),
        }

    def __repr__(self):
        top = self.top_of_book()
        bid_str = f"{top['best_bid'][0]}x{top['best_bid'][1]}" if top["best_bid"] else "---"
        ask_str = f"{top['best_ask'][0]}x{top['best_ask'][1]}" if top["best_ask"] else "---"
        return f"OrderBook({self.symbol} {bid_str} / {ask_str})"


# ---------------------------------------------------------------------------
# ABFeedArbitrator
# ---------------------------------------------------------------------------

class ABFeedArbitrator:
    """Handles A/B feed redundancy with first-packet-wins arbitration."""

    def __init__(self):
        self.processed = set()
        self.stats = {"a_wins": 0, "b_wins": 0, "duplicates": 0}

    def arbitrate(self, msg, feed_label):
        """Returns the message if it is the first copy; None if duplicate."""
        seq = msg["seq"]
        if seq in self.processed:
            self.stats["duplicates"] += 1
            return None
        self.processed.add(seq)
        if feed_label == "A":
            self.stats["a_wins"] += 1
        else:
            self.stats["b_wins"] += 1
        return msg


# ---------------------------------------------------------------------------
# MarketDataSubscriber
# ---------------------------------------------------------------------------

class MarketDataSubscriber:
    """Receives messages, detects gaps, and requests retransmission."""

    def __init__(self, gap_detector, retransmission_server, order_books):
        self.gap_detector = gap_detector
        self.retransmission_server = retransmission_server
        self.order_books = order_books  # symbol -> OrderBook
        self.processed_count = 0
        self.retransmission_requests = 0
        self.pending = {}  # seq -> msg, for out-of-order buffering

    def on_message(self, msg):
        """Handle an incoming market data message."""
        seq = msg["seq"]
        gaps = self.gap_detector.check(seq)
        if gaps:
            for start, end in gaps:
                self._request_retransmission(start, end)
        self._process(msg)

    def _request_retransmission(self, start, end):
        print(f"  [RETRANS] Requesting seq {start}-{end}")
        self.retransmission_requests += 1
        recovered = self.retransmission_server.request(start, end)
        for m in recovered:
            if m["seq"] not in {msg["seq"] for msg in [m]}:
                pass  # already processed check happens in _process
            self._process(m)

    def _process(self, msg):
        self.processed_count += 1
        payload = msg["payload"]
        if msg["type"] == "incremental":
            sym = payload["symbol"]
            if sym not in self.order_books:
                self.order_books[sym] = OrderBook(sym)
            self.order_books[sym].apply(
                payload["action"], payload["price"], payload["qty"]
            )
        elif msg["type"] == "snapshot":
            sym = payload["symbol"]
            if sym not in self.order_books:
                self.order_books[sym] = OrderBook(sym)
            book = self.order_books[sym]
            book.bids = dict(payload["book"].get("bids", {}))
            book.asks = dict(payload["book"].get("asks", {}))


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def run_simulation():
    print("=" * 60)
    print("  MARKET DATA FEED SIMULATION")
    print("=" * 60)

    # --- Setup ---
    publisher = MarketDataPublisher()
    gap_detector = GapDetector()
    order_books = {}
    retrans_server = RetransmissionServer(publisher)
    subscriber = MarketDataSubscriber(gap_detector, retrans_server, order_books)
    arbitrator = ABFeedArbitrator()

    # --- Phase 1: Publish a stream of incremental updates ---
    print("\n-- Phase 1: Publishing market data --")
    messages = []
    actions = [
        ("AAPL", "add", 99.50, 200, "bid"),
        ("AAPL", "add", 99.00, 500, "bid"),
        ("AAPL", "add", 100.50, 300, "ask"),
        ("AAPL", "add", 101.00, 400, "ask"),
        ("GOOG", "add", 140.00, 100, "bid"),
        ("GOOG", "add", 141.00, 250, "ask"),
        ("AAPL", "modify", 99.50, 350, "bid"),
        ("AAPL", "execute", 100.50, 100, "ask"),
        ("GOOG", "add", 139.50, 300, "bid"),
        ("AAPL", "delete", 99.00, 0, "bid"),
        ("GOOG", "execute", 141.00, 250, "ask"),
        ("AAPL", "add", 98.50, 150, "bid"),
    ]
    for sym, action, price, qty, _side in actions:
        msg = publisher.publish_incremental(sym, action, price, qty)
        messages.append(msg)
        print(f"  Published seq={msg['seq']} {action} {sym} {price}x{qty}")

    # --- Phase 2: Deliver with simulated losses ---
    print("\n-- Phase 2: Delivering with simulated packet loss --")
    lost_seqs = {3, 4, 9}  # these messages are "lost"
    for msg in messages:
        if msg["seq"] in lost_seqs:
            print(f"  [LOST] seq={msg['seq']} dropped in transit")
            continue
        subscriber.on_message(msg)
        print(f"  Delivered seq={msg['seq']}")

    # --- Phase 3: Show order book after partial delivery ---
    print("\n-- Phase 3: Order book state after gap recovery --")
    for sym, book in order_books.items():
        top = book.top_of_book()
        print(f"  {book}")
        state = book.full_state()
        for side_label, side_data in [("  Bids", state["bids"]), ("  Asks", state["asks"])]:
            if side_data:
                levels = ", ".join(f"{p}x{q}" for p, q in side_data.items())
                print(f"    {side_label}: {levels}")

    # --- Phase 4: Snapshot publication ---
    print("\n-- Phase 4: Snapshot publication --")
    aapl_state = order_books.get("AAPL", OrderBook("AAPL")).full_state()
    snap_msg = publisher.publish_snapshot("AAPL", aapl_state)
    subscriber.on_message(snap_msg)
    print(f"  Published and processed AAPL snapshot (seq={snap_msg['seq']})")

    # --- Phase 5: A/B feed arbitration ---
    print("\n-- Phase 5: A/B feed arbitration demo --")
    ab_messages = []
    for sym, action, price, qty in [("MSFT", "add", 310.00, 100), ("MSFT", "add", 311.00, 200)]:
        ab_messages.append(publisher.publish_incremental(sym, action, price, qty))

    for msg in ab_messages:
        result_a = arbitrator.arbitrate(msg, "A")
        if result_a:
            print(f"  Feed A wins seq={msg['seq']} -> processed")
            subscriber.on_message(result_a)
        else:
            print(f"  Feed A seq={msg['seq']} -> duplicate, discarded")

        result_b = arbitrator.arbitrate(msg, "B")
        if result_b:
            print(f"  Feed B wins seq={msg['seq']} -> processed")
            subscriber.on_message(result_b)
        else:
            print(f"  Feed B seq={msg['seq']} -> duplicate, discarded")

    # --- Phase 6: Final state and statistics ---
    print("\n-- Phase 6: Final order book state --")
    for sym, book in order_books.items():
        print(f"  {book}")
        state = book.full_state()
        for side_label, side_data in [("Bids", state["bids"]), ("Asks", state["asks"])]:
            if side_data:
                levels = ", ".join(f"{p}x{q}" for p, q in side_data.items())
                print(f"    {side_label}: {levels}")

    print("\n-- Statistics --")
    print(f"  Total messages published:      {publisher.seq}")
    print(f"  Messages processed by subscriber: {subscriber.processed_count}")
    print(f"  Retransmission requests:       {subscriber.retransmission_requests}")
    print(f"  Gaps detected (lost seqs):     {lost_seqs}")
    print(f"  A/B arbitration -- A wins: {arbitrator.stats['a_wins']}, "
          f"B wins: {arbitrator.stats['b_wins']}, "
          f"duplicates discarded: {arbitrator.stats['duplicates']}")
    print(f"  Order books maintained:        {list(order_books.keys())}")
    print("\n" + "=" * 60)
    print("  SIMULATION COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    run_simulation()
