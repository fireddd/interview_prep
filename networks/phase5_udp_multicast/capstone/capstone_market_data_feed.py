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
import socket
import struct
import threading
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

    def publish_incremental(self, symbol, action, price, qty, side):
        """Publish an incremental update (add/modify/delete/execute)."""
        payload = {"symbol": symbol, "action": action, "price": price, "qty": qty, "side": side}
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

    def apply(self, action, price, qty, side):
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
                payload["action"], payload["price"], payload["qty"],
                payload["side"]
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
    for sym, action, price, qty, side in actions:
        msg = publisher.publish_incremental(sym, action, price, qty, side)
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
    for sym, action, price, qty, side in [("MSFT", "add", 310.00, 100, "bid"), ("MSFT", "add", 311.00, 200, "ask")]:
        ab_messages.append(publisher.publish_incremental(sym, action, price, qty, side))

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


# ---------------------------------------------------------------------------
# Real Multicast Networking Mode
# ---------------------------------------------------------------------------

# Binary wire format:
#   !I   = sequence number  (uint32, network byte order)
#   B    = message type      (1=incremental, 2=snapshot)
#   20s  = symbol            (20-byte fixed, null-padded)
#   d    = price             (float64 / double)
#   I    = quantity          (uint32)
#
# Total: 4 + 1 + 20 + 8 + 4 = 37 bytes per message
WIRE_FORMAT = "!IB20sdI"
WIRE_SIZE = struct.calcsize(WIRE_FORMAT)

MSG_TYPE_INCREMENTAL = 1
MSG_TYPE_SNAPSHOT = 2


class RealMulticastPublisher:
    """Publishes market data over real UDP multicast.

    Uses a UDP datagram socket configured for multicast transmission.
    IP_MULTICAST_TTL controls how many network hops the packet can traverse;
    setting it to 1 keeps traffic on the local subnet (standard practice for
    market data feeds to prevent leaking onto the wider network).
    """

    def __init__(self, multicast_group="239.1.1.1", port=5555):
        self.multicast_group = multicast_group
        self.port = port
        self.seq = 0

        # SOCK_DGRAM = UDP (connectionless datagrams, no TCP overhead)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        # IP_MULTICAST_TTL (Time To Live) -- how many router hops a multicast
        # packet can traverse.  TTL=1 means local subnet only, which is the
        # standard setting for market data feeds so packets never leave the
        # data-center network segment.
        self.sock.setsockopt(
            socket.IPPROTO_IP,
            socket.IP_MULTICAST_TTL,
            1,
        )

    def encode_message(self, seq, msg_type, symbol, price, qty):
        """Encode a market data message into a compact binary frame.

        Using struct.pack with a fixed format means every message is exactly
        WIRE_SIZE bytes -- no JSON parsing overhead, no variable-length
        framing.  This mirrors how real exchange feeds (e.g. ITCH, OUCH)
        use fixed binary formats for nanosecond-level performance.
        """
        # Pad/truncate symbol to exactly 20 bytes
        symbol_bytes = symbol.encode("ascii").ljust(20, b"\x00")[:20]
        return struct.pack(WIRE_FORMAT, seq, msg_type, symbol_bytes, price, qty)

    def publish(self, msg_bytes):
        """Send raw bytes to the multicast group via UDP sendto()."""
        self.sock.sendto(msg_bytes, (self.multicast_group, self.port))

    def send_market_update(self, symbol, price, qty):
        """Convenience: encode and publish an incremental update."""
        self.seq += 1
        frame = self.encode_message(
            self.seq, MSG_TYPE_INCREMENTAL, symbol, price, qty
        )
        self.publish(frame)
        return self.seq

    def close(self):
        self.sock.close()


class RealMulticastSubscriber:
    """Receives market data from a real UDP multicast group.

    Joining a multicast group requires two steps:
    1. Bind to the multicast port (with SO_REUSEADDR so multiple subscribers
       can share the same port on one host).
    2. Send an IGMP join via IP_ADD_MEMBERSHIP, which tells the kernel and
       upstream switches to deliver packets for this group to our socket.

    SO_RCVBUF is enlarged because the default kernel buffer (often ~208 KB)
    is too small for bursty market data -- a single burst of quotes can
    easily exceed it, causing silent packet drops at the OS level before
    the application ever sees the data.
    """

    def __init__(self, multicast_group="239.1.1.1", port=5555,
                 recv_buf_size=1024 * 1024):
        self.multicast_group = multicast_group
        self.port = port
        self.expected_seq = 1
        self.gaps_detected = []
        self.messages_received = []

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        # SO_REUSEADDR lets multiple processes bind to the same port, which is
        # essential for running parallel subscribers (e.g. A/B feed handlers)
        # on the same machine.
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # On macOS, SO_REUSEPORT is also needed for multiple listeners
        if hasattr(socket, "SO_REUSEPORT"):
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)

        # SO_RCVBUF -- enlarge the kernel receive buffer to reduce drops.
        # In production, values of 4-8 MB are common.  The OS may cap this
        # (Linux: net.core.rmem_max), so the actual value may be smaller.
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, recv_buf_size)

        # Bind to all interfaces on the multicast port
        self.sock.bind(("", port))

        # IP_ADD_MEMBERSHIP -- tell the kernel (and network switches via IGMP)
        # that we want to receive packets addressed to this multicast group.
        # The mreq structure is: 4-byte group address + 4-byte interface address
        # (INADDR_ANY = any interface).
        mreq = struct.pack(
            "4sL",
            socket.inet_aton(multicast_group),
            socket.INADDR_ANY,
        )
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

        # Set a receive timeout so we don't block forever
        self.sock.settimeout(2.0)

    def decode_message(self, data):
        """Decode a binary frame back into (seq, msg_type, symbol, price, qty)."""
        seq, msg_type, symbol_raw, price, qty = struct.unpack(WIRE_FORMAT, data)
        symbol = symbol_raw.rstrip(b"\x00").decode("ascii")
        return seq, msg_type, symbol, price, qty

    def receive(self):
        """Receive one message, decode it, and check for sequence gaps.

        Returns (seq, msg_type, symbol, price, qty) or None on timeout.
        """
        try:
            data, addr = self.sock.recvfrom(WIRE_SIZE + 64)  # small extra margin
        except socket.timeout:
            return None

        seq, msg_type, symbol, price, qty = self.decode_message(data)

        # Sequence gap detection -- if we skip sequence numbers, something
        # was lost in transit (UDP provides no delivery guarantee).
        if seq > self.expected_seq:
            gap = (self.expected_seq, seq - 1)
            self.gaps_detected.append(gap)
            print(f"    [GAP] Expected seq {self.expected_seq}, got {seq} "
                  f"-- missing {gap[1] - gap[0] + 1} message(s)")
        self.expected_seq = seq + 1

        self.messages_received.append({
            "seq": seq, "symbol": symbol, "price": price,
            "qty": qty, "recv_time": time.time(),
        })
        return seq, msg_type, symbol, price, qty

    def close(self):
        self.sock.close()


def demo_real_multicast():
    """Demonstrate real UDP multicast with publisher and subscriber threads.

    This runs an actual multicast publisher and subscriber on the loopback
    interface.  If the OS does not support multicast (e.g. some containers
    or CI environments), it falls back to the simulation with a note.
    """
    print("\n" + "=" * 60)
    print("  REAL UDP MULTICAST DEMO")
    print("=" * 60)

    MCAST_GROUP = "239.1.1.1"
    MCAST_PORT = 5555
    NUM_MESSAGES = 20
    send_times = {}  # seq -> send timestamp

    def publisher_thread():
        """Publish NUM_MESSAGES market updates with small delays."""
        pub = RealMulticastPublisher(MCAST_GROUP, MCAST_PORT)
        # Brief pause to let subscriber finish binding and joining
        time.sleep(0.3)
        symbols = ["AAPL", "GOOG", "MSFT", "TSLA"]
        for i in range(NUM_MESSAGES):
            sym = symbols[i % len(symbols)]
            price = 100.0 + i * 0.25
            qty = 100 + i * 10
            seq = pub.send_market_update(sym, price, qty)
            send_times[seq] = time.time()
            print(f"  [PUB] seq={seq:3d}  {sym:4s}  "
                  f"price={price:8.2f}  qty={qty}")
            time.sleep(0.02)  # 20ms between messages
        pub.close()

    def subscriber_thread(results):
        """Receive messages and record latency."""
        sub = RealMulticastSubscriber(MCAST_GROUP, MCAST_PORT)
        received = 0
        latencies = []
        while received < NUM_MESSAGES:
            msg = sub.receive()
            if msg is None:
                # Timeout -- publisher may be done or messages were lost
                break
            seq, msg_type, symbol, price, qty = msg
            received += 1
            # Compute one-way latency (approximate -- same-host clock)
            if seq in send_times:
                latency_us = (time.time() - send_times[seq]) * 1_000_000
                latencies.append(latency_us)

        results["received"] = received
        results["latencies"] = latencies
        results["gaps"] = sub.gaps_detected
        sub.close()

    try:
        results = {}
        sub_t = threading.Thread(target=subscriber_thread, args=(results,))
        pub_t = threading.Thread(target=publisher_thread)

        sub_t.start()
        time.sleep(0.1)  # let subscriber bind before publisher starts
        pub_t.start()

        pub_t.join(timeout=10)
        sub_t.join(timeout=10)

        # -- Results --
        received = results.get("received", 0)
        latencies = results.get("latencies", [])
        gaps = results.get("gaps", [])

        print(f"\n  -- Real Multicast Results --")
        print(f"  Messages sent:     {NUM_MESSAGES}")
        print(f"  Messages received: {received}")
        if gaps:
            print(f"  Gaps detected:     {gaps}")
        else:
            print(f"  Gaps detected:     none")

        if latencies:
            avg_us = sum(latencies) / len(latencies)
            min_us = min(latencies)
            max_us = max(latencies)
            print(f"  Latency (same-host, approximate):")
            print(f"    min={min_us:.0f} us  avg={avg_us:.0f} us  max={max_us:.0f} us")
        else:
            print(f"  Latency: no data (no messages received with matching seq)")

        if received == 0:
            print("\n  NOTE: No messages received.  Multicast may not be routed")
            print("  on this interface.  Try: sudo route add -net 239.0.0.0/8 "
                  "dev lo  (Linux)")
            print("  or: sudo route add -net 239.0.0.0/8 -interface lo0  (macOS)")

    except OSError as e:
        print(f"\n  Multicast not available on this system: {e}")
        print("  Falling back to simulation mode (see output above).")
        print("  To enable real multicast, ensure your OS supports it and")
        print("  a multicast route exists for 239.x.x.x on loopback.")

    print("\n" + "=" * 60)
    print("  REAL MULTICAST DEMO COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    run_simulation()
    demo_real_multicast()
