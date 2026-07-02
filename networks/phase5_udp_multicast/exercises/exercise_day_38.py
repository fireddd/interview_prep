"""
Exercise Day 38: Market Data Feeds
===================================

Market data feeds are the lifeblood of electronic trading. Exchanges typically
publish real-time market data over UDP multicast using redundant A/B feeds for
reliability. Feed handlers must arbitrate between feeds, maintain order books,
detect sequence gaps, parse binary messages, and track performance statistics.

This exercise covers the core components of a production feed handler:
  1. A/B feed arbitration (first-wins deduplication by sequence number)
  2. Order book construction from add/modify/delete/execute messages
  3. Sequence gap detection with snapshot recovery
  4. Binary message parsing using struct
  5. Feed statistics and latency tracking

All exercises use Python stdlib only. No external dependencies required.
"""

import struct
import time
import collections
from typing import Dict, List, Tuple, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================
"""
QUIZ: Market Data Feed Concepts

Q1: In A/B feed arbitration, what does "first-wins" mean?
    A) The feed with the lowest latency always wins
    B) Whichever feed delivers a given sequence number first is accepted; the
       duplicate from the other feed is discarded
    C) Feed A always has priority over Feed B
    D) The first feed to connect is used exclusively for the session

Q2: What is the difference between snapshot and incremental feeds?
    A) Snapshots are sent over TCP; incrementals over UDP
    B) Snapshots contain the full order book state; incrementals contain
       individual changes (adds, deletes, modifies) applied to that state
    C) Snapshots are slower but more accurate than incrementals
    D) There is no difference; the terms are interchangeable

Q3: Which order book operation reduces the quantity at a price level without
    removing the order?
    A) Add
    B) Delete
    C) Modify (with reduced quantity)
    D) Execute (partial fill)

Q4: When a feed handler detects a sequence gap, what is the standard recovery
    procedure?
    A) Ignore the gap and continue processing
    B) Request a retransmission of missed messages, or if the gap is too large,
       request a full snapshot and re-sync
    C) Switch exclusively to the other feed
    D) Reconnect to the multicast group

Q5: In a feed handler architecture, why are messages typically parsed in a
    separate stage from network I/O?
    A) Parsing is always done on the GPU
    B) To allow the network thread to minimize time in the critical receive
       path, reducing the chance of kernel buffer overflows and packet loss
    C) Parsing cannot be done on binary data
    D) The operating system requires it
"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================
"""
QUIZ ANSWERS:

Q1: B) Whichever feed delivers a given sequence number first is accepted; the
       duplicate from the other feed is discarded.
    Explanation: Exchanges send identical messages on both A and B feeds for
    redundancy. The arbitrator tracks the highest processed sequence number
    and accepts the first arrival, discarding the duplicate.

Q2: B) Snapshots contain the full order book state; incrementals contain
       individual changes applied to that state.
    Explanation: Incrementals are lightweight delta messages (add, modify,
    delete). A snapshot provides a complete picture of the book at a point
    in time and is used for initial sync or gap recovery.

Q3: D) Execute (partial fill) reduces the quantity at a price level when an
       order is partially filled. Modify could also reduce quantity, but
       execute specifically represents a trade occurring.
    Explanation: A partial execution reduces the resting order's quantity
    by the fill amount. The order remains in the book with reduced size.

Q4: B) Request a retransmission of missed messages, or if the gap is too
       large, request a full snapshot and re-sync.
    Explanation: Small gaps can be recovered via retransmission requests.
    Large gaps (where retransmission would take too long) require
    requesting a snapshot to rebuild the book from a known-good state.

Q5: B) To allow the network thread to minimize time in the critical receive
       path, reducing the chance of kernel buffer overflows and packet loss.
    Explanation: UDP has no flow control. If the application spends too
    long processing in the receive loop, the kernel socket buffer fills
    and packets are dropped. Separating I/O from parsing keeps the
    receive path fast.
"""


# =============================================================================
# EXERCISE FUNCTIONS
# =============================================================================

def exercise_1():
    """
    Exercise 1: A/B Feed Arbitrator

    TODO: Implement an ABArbitrator class that deduplicates messages arriving
    on redundant A and B feeds.

    Requirements:
    - Track the highest processed sequence number
    - Accept the first message for each sequence number (first-wins)
    - Discard duplicates (same sequence number seen on the other feed)
    - Detect out-of-order messages (sequence number below the high-water mark)
    - Return a tuple (accepted: bool, reason: str) for each message

    The arbitrator should handle:
    - Normal sequential messages on either feed
    - Duplicate messages arriving on the alternate feed
    - Out-of-order messages
    - Messages arriving interleaved between feeds

    Test with a realistic scenario where A and B feeds deliver the same
    sequence numbers but with different arrival times and ordering.
    """
    pass


def exercise_2():
    """
    Exercise 2: Order Book Builder

    TODO: Implement an OrderBook class that processes market data messages
    to maintain a price-level aggregated order book.

    Requirements:
    - Support four message types: ADD, MODIFY, DELETE, EXECUTE
    - ADD: Insert an order (order_id, side, price, quantity)
    - MODIFY: Change the quantity of an existing order
    - DELETE: Remove an order entirely
    - EXECUTE: Partially or fully fill an order (reduce quantity, remove if zero)
    - Maintain price-level aggregation: total quantity at each price
    - Track individual orders by order_id for modify/delete/execute
    - Provide methods to get top N bid and ask levels

    The book should have separate bid and ask sides, sorted appropriately
    (bids descending, asks ascending by price).
    """
    pass


def exercise_3():
    """
    Exercise 3: Gap Detector with Recovery

    TODO: Implement a GapDetector class that monitors incoming sequence
    numbers and triggers recovery when gaps are found.

    Requirements:
    - Track the expected next sequence number
    - Detect gaps (missing sequence numbers) when a message arrives
    - For small gaps (< threshold), queue out-of-order messages and request
      retransmission of the missing range
    - For large gaps (>= threshold), trigger a snapshot recovery
    - After snapshot recovery, reset the expected sequence to snapshot_seq + 1
    - Buffer messages that arrive during recovery and replay them after
    - Track gap statistics (total gaps, messages recovered, snapshots triggered)

    Use a configurable gap_threshold (default 10) to decide between
    retransmission and snapshot recovery.
    """
    pass


def exercise_4():
    """
    Exercise 4: Market Data Message Parser

    TODO: Implement functions to parse binary market data messages using
    the struct module.

    Message format (all fields big-endian / network byte order):
    Header (16 bytes):
      - msg_type:   uint8   (1 byte)  -- 1=Add, 2=Modify, 3=Delete, 4=Execute
      - flags:      uint8   (1 byte)  -- bit 0: last_msg_in_packet
      - seq_num:    uint32  (4 bytes)
      - timestamp:  uint64  (8 bytes) -- nanoseconds since midnight
      - payload_len: uint16 (2 bytes)

    Add Payload (29 bytes):
      - order_id:   uint64  (8 bytes)
      - side:       uint8   (1 byte)  -- 0=Buy, 1=Sell
      - price:      int64   (8 bytes) -- price in fixed-point (price * 10000)
      - quantity:   uint32  (4 bytes)
      - symbol:     char[8] (8 bytes) -- padded with null bytes

    Modify Payload (12 bytes):
      - order_id:   uint64  (8 bytes)
      - quantity:   uint32  (4 bytes)

    Delete Payload (8 bytes):
      - order_id:   uint64  (8 bytes)

    Execute Payload (12 bytes):
      - order_id:   uint64  (8 bytes)
      - fill_qty:   uint32  (4 bytes)

    Implement:
    - parse_header(data: bytes) -> dict
    - parse_payload(msg_type: int, data: bytes) -> dict
    - build_message(msg_type, seq_num, timestamp_ns, **payload_fields) -> bytes
    - parse_packet(data: bytes) -> list[dict]  (a packet may contain multiple messages)
    """
    pass


def exercise_5():
    """
    Exercise 5: Feed Statistics Tracker

    TODO: Implement a FeedStats class that tracks real-time performance
    metrics for a market data feed handler.

    Requirements:
    - Track message rates (messages per second) using a sliding window
    - Track message latency (exchange timestamp vs local receive time):
      min, max, mean, and p99
    - Count total messages processed, duplicates discarded, gaps detected
    - Track feed switchover events (when primary feed changes from A to B
      or vice versa)
    - Provide a summary report method that returns all stats as a dict
    - Support reset() to clear all statistics

    Use collections.deque with maxlen for sliding windows.
    Latency values should be stored in microseconds.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Solution 1: A/B Feed Arbitrator"""

    class ABArbitrator:
        def __init__(self):
            self.high_water_mark = 0
            self.seen_sequences = set()
            self.accepted_count = 0
            self.duplicate_count = 0
            self.out_of_order_count = 0

        def process_message(self, feed: str, seq_num: int,
                            payload: str) -> Tuple[bool, str]:
            if seq_num <= self.high_water_mark and seq_num in self.seen_sequences:
                self.duplicate_count += 1
                return (False, f"duplicate: seq {seq_num} already processed")

            if seq_num < self.high_water_mark and seq_num not in self.seen_sequences:
                self.out_of_order_count += 1
                self.seen_sequences.add(seq_num)
                self.accepted_count += 1
                return (True, f"accepted out-of-order: seq {seq_num} from feed {feed}")

            self.seen_sequences.add(seq_num)
            self.accepted_count += 1
            if seq_num > self.high_water_mark:
                self.high_water_mark = seq_num
            return (True, f"accepted: seq {seq_num} from feed {feed}")

        def stats(self) -> Dict:
            return {
                "high_water_mark": self.high_water_mark,
                "accepted": self.accepted_count,
                "duplicates": self.duplicate_count,
                "out_of_order": self.out_of_order_count,
            }

    arb = ABArbitrator()

    # Simulate interleaved A/B feed messages
    # Each tuple: (feed_name, sequence_number, payload)
    feed_messages = [
        ("A", 1, "AAPL add 150.00 100"),
        ("B", 1, "AAPL add 150.00 100"),   # duplicate
        ("A", 2, "AAPL add 150.05 200"),
        ("A", 3, "GOOG add 2800.00 50"),
        ("B", 2, "AAPL add 150.05 200"),   # duplicate
        ("B", 3, "GOOG add 2800.00 50"),   # duplicate
        ("B", 4, "GOOG add 2800.10 75"),   # B wins this one
        ("A", 4, "GOOG add 2800.10 75"),   # duplicate
        ("A", 5, "AAPL modify 150"),
        ("B", 6, "AAPL delete"),           # B wins seq 6
        ("A", 6, "AAPL delete"),           # duplicate
        ("B", 5, "AAPL modify 150"),       # duplicate (already got from A)
        ("A", 7, "GOOG execute 25"),
    ]

    print("=== A/B Feed Arbitrator ===")
    print(f"{'Feed':<6} {'Seq':<5} {'Result':<10} {'Reason'}")
    print("-" * 65)

    for feed, seq, payload in feed_messages:
        accepted, reason = arb.process_message(feed, seq, payload)
        status = "ACCEPT" if accepted else "DISCARD"
        print(f"{feed:<6} {seq:<5} {status:<10} {reason}")

    print(f"\nStatistics: {arb.stats()}")


def solution_2():
    """Solution 2: Order Book Builder"""

    class Order:
        __slots__ = ("order_id", "side", "price", "quantity")

        def __init__(self, order_id: int, side: str, price: float, quantity: int):
            self.order_id = order_id
            self.side = side
            self.price = price
            self.quantity = quantity

    class OrderBook:
        def __init__(self, symbol: str):
            self.symbol = symbol
            self.orders: Dict[int, Order] = {}
            self.bid_levels: Dict[float, int] = collections.defaultdict(int)
            self.ask_levels: Dict[float, int] = collections.defaultdict(int)
            self.trade_count = 0
            self.total_volume = 0

        def _get_side_levels(self, side: str) -> Dict[float, int]:
            return self.bid_levels if side == "BUY" else self.ask_levels

        def add_order(self, order_id: int, side: str, price: float, quantity: int):
            order = Order(order_id, side, price, quantity)
            self.orders[order_id] = order
            levels = self._get_side_levels(side)
            levels[price] += quantity

        def modify_order(self, order_id: int, new_quantity: int):
            if order_id not in self.orders:
                return
            order = self.orders[order_id]
            levels = self._get_side_levels(order.side)
            qty_diff = new_quantity - order.quantity
            levels[order.price] += qty_diff
            if levels[order.price] <= 0:
                del levels[order.price]
            order.quantity = new_quantity

        def delete_order(self, order_id: int):
            if order_id not in self.orders:
                return
            order = self.orders.pop(order_id)
            levels = self._get_side_levels(order.side)
            levels[order.price] -= order.quantity
            if levels[order.price] <= 0:
                del levels[order.price]

        def execute_order(self, order_id: int, fill_qty: int):
            if order_id not in self.orders:
                return
            order = self.orders[order_id]
            levels = self._get_side_levels(order.side)
            actual_fill = min(fill_qty, order.quantity)
            levels[order.price] -= actual_fill
            order.quantity -= actual_fill
            self.trade_count += 1
            self.total_volume += actual_fill
            if order.quantity <= 0:
                del self.orders[order_id]
                if levels.get(order.price, 0) <= 0:
                    levels.pop(order.price, None)

        def get_top_levels(self, side: str, n: int = 5) -> List[Tuple[float, int]]:
            levels = self._get_side_levels(side)
            reverse = (side == "BUY")
            sorted_levels = sorted(levels.items(), key=lambda x: x[0], reverse=reverse)
            return sorted_levels[:n]

        def get_bbo(self) -> Tuple[Optional[Tuple[float, int]], Optional[Tuple[float, int]]]:
            best_bid = self.get_top_levels("BUY", 1)
            best_ask = self.get_top_levels("SELL", 1)
            return (
                best_bid[0] if best_bid else None,
                best_ask[0] if best_ask else None,
            )

        def display(self, depth: int = 5):
            asks = self.get_top_levels("SELL", depth)
            bids = self.get_top_levels("BUY", depth)
            print(f"\n--- {self.symbol} Order Book ---")
            print(f"{'Price':>12}  {'Qty':>8}  Side")
            print("-" * 35)
            for price, qty in reversed(asks):
                print(f"{price:>12.2f}  {qty:>8}  ASK")
            print(f"{'--- spread ---':^35}")
            for price, qty in bids:
                print(f"{price:>12.2f}  {qty:>8}  BID")
            bid, ask = self.get_bbo()
            if bid and ask:
                spread = ask[0] - bid[0]
                print(f"Spread: {spread:.2f} | Trades: {self.trade_count} "
                      f"| Volume: {self.total_volume}")

    book = OrderBook("AAPL")

    messages = [
        ("ADD",     1001, "BUY",  150.00, 100),
        ("ADD",     1002, "BUY",  149.95, 200),
        ("ADD",     1003, "BUY",  149.90, 300),
        ("ADD",     1004, "BUY",  150.00, 150),  # adds to existing level
        ("ADD",     1005, "SELL", 150.10, 100),
        ("ADD",     1006, "SELL", 150.15, 200),
        ("ADD",     1007, "SELL", 150.20, 150),
        ("ADD",     1008, "SELL", 150.10, 50),   # adds to existing level
        ("EXECUTE", 1005, None,   None,   60),   # partial fill on ask
        ("MODIFY",  1002, None,   None,   100),  # reduce bid qty
        ("DELETE",  1003, None,   None,   None), # remove a bid level
        ("EXECUTE", 1001, None,   None,   100),  # full fill removes order
    ]

    print("=== Order Book Builder ===")
    for msg in messages:
        action = msg[0]
        if action == "ADD":
            _, oid, side, price, qty = msg
            book.add_order(oid, side, price, qty)
            print(f"ADD    order={oid} {side} {qty}@{price:.2f}")
        elif action == "MODIFY":
            _, oid, _, _, new_qty = msg
            book.modify_order(oid, new_qty)
            print(f"MODIFY order={oid} new_qty={new_qty}")
        elif action == "DELETE":
            _, oid, _, _, _ = msg
            book.delete_order(oid)
            print(f"DELETE order={oid}")
        elif action == "EXECUTE":
            _, oid, _, _, fill_qty = msg
            book.execute_order(oid, fill_qty)
            print(f"EXEC   order={oid} fill_qty={fill_qty}")

    book.display()


def solution_3():
    """Solution 3: Gap Detector with Recovery"""

    class GapDetector:
        def __init__(self, gap_threshold: int = 10):
            self.expected_seq = 1
            self.gap_threshold = gap_threshold
            self.buffered: Dict[int, str] = {}
            self.recovering = False
            self.total_gaps = 0
            self.messages_recovered = 0
            self.snapshots_triggered = 0
            self.processed = []

        def process_message(self, seq_num: int, payload: str) -> List[str]:
            events = []

            if self.recovering:
                self.buffered[seq_num] = payload
                events.append(f"BUFFERED seq={seq_num} (recovery in progress)")
                return events

            if seq_num == self.expected_seq:
                self._accept(seq_num, payload)
                events.append(f"ACCEPTED seq={seq_num}")
                # Check if buffered messages can now be replayed
                replay_events = self._replay_buffered()
                events.extend(replay_events)

            elif seq_num > self.expected_seq:
                gap_size = seq_num - self.expected_seq
                self.total_gaps += 1
                events.append(
                    f"GAP DETECTED: expected={self.expected_seq}, "
                    f"got={seq_num}, missing={gap_size} messages"
                )

                if gap_size >= self.gap_threshold:
                    self.recovering = True
                    self.snapshots_triggered += 1
                    self.buffered[seq_num] = payload
                    events.append(
                        f"SNAPSHOT RECOVERY triggered (gap={gap_size} "
                        f">= threshold={self.gap_threshold})"
                    )
                else:
                    self.buffered[seq_num] = payload
                    missing_range = list(range(self.expected_seq, seq_num))
                    events.append(
                        f"RETRANSMIT REQUEST for seq {missing_range}"
                    )

            else:
                # seq_num < expected: late/duplicate
                events.append(f"LATE/DUPLICATE seq={seq_num}, ignoring")

            return events

        def receive_retransmission(self, seq_num: int, payload: str) -> List[str]:
            events = []
            if seq_num == self.expected_seq:
                self._accept(seq_num, payload)
                self.messages_recovered += 1
                events.append(f"RETRANSMIT ACCEPTED seq={seq_num}")
                replay_events = self._replay_buffered()
                events.extend(replay_events)
            else:
                self.buffered[seq_num] = payload
                events.append(f"RETRANSMIT BUFFERED seq={seq_num}")
            return events

        def apply_snapshot(self, snapshot_seq: int) -> List[str]:
            events = []
            self.recovering = False
            self.expected_seq = snapshot_seq + 1
            events.append(
                f"SNAPSHOT APPLIED at seq={snapshot_seq}, "
                f"next_expected={self.expected_seq}"
            )
            # Replay any buffered messages after the snapshot sequence
            old_buffered = dict(self.buffered)
            self.buffered.clear()
            for bseq in sorted(old_buffered):
                if bseq >= self.expected_seq:
                    self.buffered[bseq] = old_buffered[bseq]
            replay_events = self._replay_buffered()
            events.extend(replay_events)
            return events

        def _accept(self, seq_num: int, payload: str):
            self.processed.append((seq_num, payload))
            self.expected_seq = seq_num + 1

        def _replay_buffered(self) -> List[str]:
            events = []
            while self.expected_seq in self.buffered:
                payload = self.buffered.pop(self.expected_seq)
                self._accept(self.expected_seq, payload)
                self.messages_recovered += 1
                events.append(f"REPLAYED buffered seq={self.expected_seq - 1}")
            return events

        def stats(self) -> Dict:
            return {
                "expected_seq": self.expected_seq,
                "total_gaps": self.total_gaps,
                "messages_recovered": self.messages_recovered,
                "snapshots_triggered": self.snapshots_triggered,
                "buffered_count": len(self.buffered),
                "processed_count": len(self.processed),
            }

    detector = GapDetector(gap_threshold=5)

    print("=== Gap Detector with Recovery ===\n")

    # Scenario 1: Normal flow then small gap
    print("-- Small gap (retransmission recovery) --")
    for seq in [1, 2, 3, 5, 6]:  # gap at seq 4
        events = detector.process_message(seq, f"msg_{seq}")
        for e in events:
            print(f"  {e}")

    # Simulate retransmission of seq 4
    events = detector.receive_retransmission(4, "msg_4")
    for e in events:
        print(f"  {e}")

    print(f"  Stats: {detector.stats()}\n")

    # Scenario 2: Large gap triggers snapshot
    print("-- Large gap (snapshot recovery) --")
    # Jump from seq 7 to seq 20 (gap of 13, exceeds threshold of 5)
    events = detector.process_message(7, "msg_7")
    for e in events:
        print(f"  {e}")

    events = detector.process_message(20, "msg_20")
    for e in events:
        print(f"  {e}")

    # Messages arrive during recovery
    events = detector.process_message(21, "msg_21")
    for e in events:
        print(f"  {e}")

    # Snapshot arrives at seq 19
    events = detector.apply_snapshot(19)
    for e in events:
        print(f"  {e}")

    # Continue normal processing
    events = detector.process_message(22, "msg_22")
    for e in events:
        print(f"  {e}")

    print(f"\n  Final stats: {detector.stats()}")


def solution_4():
    """Solution 4: Market Data Message Parser"""

    HEADER_FORMAT = "!BBIQH"  # msg_type, flags, seq_num, timestamp, payload_len
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # 16 bytes

    ADD_FORMAT = "!QBqI8s"       # order_id, side, price, quantity, symbol
    MODIFY_FORMAT = "!QI"        # order_id, quantity
    DELETE_FORMAT = "!Q"         # order_id
    EXECUTE_FORMAT = "!QI"       # order_id, fill_qty

    MSG_TYPES = {1: "ADD", 2: "MODIFY", 3: "DELETE", 4: "EXECUTE"}
    PAYLOAD_FORMATS = {1: ADD_FORMAT, 2: MODIFY_FORMAT, 3: DELETE_FORMAT, 4: EXECUTE_FORMAT}

    def parse_header(data: bytes) -> dict:
        msg_type, flags, seq_num, timestamp, payload_len = struct.unpack_from(
            HEADER_FORMAT, data
        )
        return {
            "msg_type": msg_type,
            "msg_type_name": MSG_TYPES.get(msg_type, "UNKNOWN"),
            "flags": flags,
            "last_in_packet": bool(flags & 0x01),
            "seq_num": seq_num,
            "timestamp_ns": timestamp,
            "payload_len": payload_len,
        }

    def parse_payload(msg_type: int, data: bytes) -> dict:
        if msg_type == 1:  # ADD
            oid, side, price_fp, qty, symbol_raw = struct.unpack(ADD_FORMAT, data)
            return {
                "order_id": oid,
                "side": "BUY" if side == 0 else "SELL",
                "price": price_fp / 10000.0,
                "quantity": qty,
                "symbol": symbol_raw.rstrip(b"\x00").decode("ascii"),
            }
        elif msg_type == 2:  # MODIFY
            oid, qty = struct.unpack(MODIFY_FORMAT, data)
            return {"order_id": oid, "quantity": qty}
        elif msg_type == 3:  # DELETE
            (oid,) = struct.unpack(DELETE_FORMAT, data)
            return {"order_id": oid}
        elif msg_type == 4:  # EXECUTE
            oid, fill_qty = struct.unpack(EXECUTE_FORMAT, data)
            return {"order_id": oid, "fill_qty": fill_qty}
        else:
            raise ValueError(f"Unknown message type: {msg_type}")

    def build_message(msg_type: int, seq_num: int, timestamp_ns: int,
                      last_in_packet: bool = False, **kwargs) -> bytes:
        flags = 0x01 if last_in_packet else 0x00

        if msg_type == 1:  # ADD
            symbol_bytes = kwargs["symbol"].encode("ascii").ljust(8, b"\x00")[:8]
            price_fp = int(kwargs["price"] * 10000)
            side_byte = 0 if kwargs["side"] == "BUY" else 1
            payload = struct.pack(
                ADD_FORMAT, kwargs["order_id"], side_byte, price_fp,
                kwargs["quantity"], symbol_bytes
            )
        elif msg_type == 2:  # MODIFY
            payload = struct.pack(MODIFY_FORMAT, kwargs["order_id"], kwargs["quantity"])
        elif msg_type == 3:  # DELETE
            payload = struct.pack(DELETE_FORMAT, kwargs["order_id"])
        elif msg_type == 4:  # EXECUTE
            payload = struct.pack(EXECUTE_FORMAT, kwargs["order_id"], kwargs["fill_qty"])
        else:
            raise ValueError(f"Unknown message type: {msg_type}")

        header = struct.pack(
            HEADER_FORMAT, msg_type, flags, seq_num, timestamp_ns, len(payload)
        )
        return header + payload

    def parse_packet(data: bytes) -> List[dict]:
        messages = []
        offset = 0
        while offset < len(data):
            if offset + HEADER_SIZE > len(data):
                break
            header = parse_header(data[offset:offset + HEADER_SIZE])
            offset += HEADER_SIZE
            payload_end = offset + header["payload_len"]
            if payload_end > len(data):
                break
            payload = parse_payload(header["msg_type"], data[offset:payload_end])
            offset = payload_end
            messages.append({**header, **payload})
        return messages

    print("=== Market Data Message Parser ===\n")

    # Build a packet with multiple messages
    ts = 34_200_000_000_000  # 09:30:00.000 in nanoseconds since midnight
    msg1 = build_message(1, seq_num=1, timestamp_ns=ts,
                         order_id=5001, side="BUY", price=150.25,
                         quantity=100, symbol="AAPL")
    msg2 = build_message(1, seq_num=2, timestamp_ns=ts + 1000,
                         order_id=5002, side="SELL", price=150.30,
                         quantity=200, symbol="AAPL")
    msg3 = build_message(4, seq_num=3, timestamp_ns=ts + 5000,
                         last_in_packet=True,
                         order_id=5001, fill_qty=50)

    packet = msg1 + msg2 + msg3

    print(f"Packet size: {len(packet)} bytes ({len(msg1)}+{len(msg2)}+{len(msg3)})")
    print(f"Header size: {HEADER_SIZE} bytes\n")

    parsed = parse_packet(packet)
    for i, msg in enumerate(parsed):
        print(f"Message {i + 1}:")
        for key, val in msg.items():
            print(f"  {key}: {val}")
        print()

    # Verify round-trip
    rebuilt = b""
    for msg in [msg1, msg2, msg3]:
        rebuilt += msg
    assert rebuilt == packet, "Round-trip failed"
    print("Round-trip verification: PASSED")


def solution_5():
    """Solution 5: Feed Statistics Tracker"""

    class FeedStats:
        def __init__(self, rate_window_sec: float = 1.0, latency_capacity: int = 10000):
            self.rate_window = rate_window_sec
            self.msg_timestamps = collections.deque()
            self.latencies_us = collections.deque(maxlen=latency_capacity)
            self.total_messages = 0
            self.duplicates_discarded = 0
            self.gaps_detected = 0
            self.switchover_events = []
            self.current_primary_feed = "A"
            self._start_time = time.monotonic()

        def record_message(self, exchange_timestamp_ns: int,
                           receive_timestamp_ns: int):
            now = time.monotonic()
            self.msg_timestamps.append(now)
            self.total_messages += 1
            latency_ns = receive_timestamp_ns - exchange_timestamp_ns
            latency_us = latency_ns / 1000.0
            self.latencies_us.append(latency_us)
            # Prune old timestamps outside the rate window
            cutoff = now - self.rate_window
            while self.msg_timestamps and self.msg_timestamps[0] < cutoff:
                self.msg_timestamps.popleft()

        def record_duplicate(self):
            self.duplicates_discarded += 1

        def record_gap(self, gap_size: int):
            self.gaps_detected += 1

        def record_switchover(self, from_feed: str, to_feed: str, reason: str):
            self.current_primary_feed = to_feed
            self.switchover_events.append({
                "time": time.monotonic() - self._start_time,
                "from": from_feed,
                "to": to_feed,
                "reason": reason,
            })

        def get_message_rate(self) -> float:
            now = time.monotonic()
            cutoff = now - self.rate_window
            while self.msg_timestamps and self.msg_timestamps[0] < cutoff:
                self.msg_timestamps.popleft()
            if not self.msg_timestamps:
                return 0.0
            return len(self.msg_timestamps) / self.rate_window

        def get_latency_stats(self) -> Dict:
            if not self.latencies_us:
                return {"min": 0, "max": 0, "mean": 0, "p99": 0}
            sorted_lat = sorted(self.latencies_us)
            n = len(sorted_lat)
            p99_idx = min(int(n * 0.99), n - 1)
            return {
                "min_us": round(sorted_lat[0], 2),
                "max_us": round(sorted_lat[-1], 2),
                "mean_us": round(sum(sorted_lat) / n, 2),
                "p99_us": round(sorted_lat[p99_idx], 2),
            }

        def summary(self) -> Dict:
            return {
                "total_messages": self.total_messages,
                "message_rate_per_sec": round(self.get_message_rate(), 1),
                "duplicates_discarded": self.duplicates_discarded,
                "gaps_detected": self.gaps_detected,
                "latency": self.get_latency_stats(),
                "current_primary_feed": self.current_primary_feed,
                "switchover_count": len(self.switchover_events),
                "switchovers": self.switchover_events,
            }

        def reset(self):
            self.msg_timestamps.clear()
            self.latencies_us.clear()
            self.total_messages = 0
            self.duplicates_discarded = 0
            self.gaps_detected = 0
            self.switchover_events.clear()
            self.current_primary_feed = "A"
            self._start_time = time.monotonic()

    stats = FeedStats(rate_window_sec=1.0)

    print("=== Feed Statistics Tracker ===\n")

    # Simulate a burst of messages with varying latencies
    base_exchange_ts = 34_200_000_000_000  # 09:30:00.000 ns since midnight
    import random
    random.seed(42)

    for i in range(100):
        exchange_ts = base_exchange_ts + i * 1_000_000  # 1ms apart
        # Simulate network latency: 5-50 microseconds
        latency_ns = random.randint(5000, 50000)
        receive_ts = exchange_ts + latency_ns
        stats.record_message(exchange_ts, receive_ts)

    # Record some duplicates and gaps
    for _ in range(12):
        stats.record_duplicate()
    stats.record_gap(3)
    stats.record_gap(1)

    # Record a feed switchover
    stats.record_switchover("A", "B", "Feed A latency spike detected")

    # Process more messages on feed B
    for i in range(50):
        exchange_ts = base_exchange_ts + (100 + i) * 1_000_000
        latency_ns = random.randint(5000, 30000)
        receive_ts = exchange_ts + latency_ns
        stats.record_message(exchange_ts, receive_ts)

    stats.record_switchover("B", "A", "Feed A recovered, lower latency")

    summary = stats.summary()
    print("Feed Handler Statistics:")
    print(f"  Total messages:      {summary['total_messages']}")
    print(f"  Message rate:        {summary['message_rate_per_sec']}/sec")
    print(f"  Duplicates:          {summary['duplicates_discarded']}")
    print(f"  Gaps detected:       {summary['gaps_detected']}")
    print(f"  Current primary:     Feed {summary['current_primary_feed']}")
    print(f"  Switchover count:    {summary['switchover_count']}")
    print()
    lat = summary["latency"]
    print("  Latency (microseconds):")
    print(f"    Min:  {lat['min_us']}")
    print(f"    Max:  {lat['max_us']}")
    print(f"    Mean: {lat['mean_us']}")
    print(f"    P99:  {lat['p99_us']}")
    print()
    print("  Switchover events:")
    for sw in summary["switchovers"]:
        print(f"    {sw['from']} -> {sw['to']}: {sw['reason']}")

    # Test reset
    stats.reset()
    assert stats.summary()["total_messages"] == 0
    print("\n  Reset verification: PASSED")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 38: Market Data Feeds")
    print("=" * 70)

    solution_1()
    print("\n")
    solution_2()
    print("\n")
    solution_3()
    print("\n")
    solution_4()
    print("\n")
    solution_5()

    print("\n" + "=" * 70)
    print("All solutions completed.")
    print("=" * 70)
