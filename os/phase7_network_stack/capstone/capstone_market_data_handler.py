#!/usr/bin/env python3
"""
Capstone: Market Data Feed Handler
====================================

UDP multicast market data feed handler -- the component between the exchange
network and a trading engine. Covers binary protocol parsing, multicast I/O,
sequence gap detection, and latency measurement.

ARCHITECTURE:
  Exchange Simulator (sender thread)  --UDP multicast 239.1.1.1:5555-->
  Feed Handler (receiver thread)  --struct.unpack, gap detection-->
  queue.Queue  -->  Processing Thread (order book, stats)

WHY MULTICAST: Exchanges broadcast to all participants via UDP multicast. One
send reaches every subscriber -- no per-client TCP connections. The tradeoff:
UDP has no retransmission. Missing a packet requires gap detection via sequence
numbers and recovery from a separate channel.

BINARY PROTOCOLS: Real feeds (ITCH, PITCH, OUCH) use tightly packed binary --
no JSON/XML. A 64-byte message at 10M msgs/sec = 5 Gbps. struct.pack/unpack
mirrors C packed structs.

HFT RELEVANCE:
  - Feed-to-trade latency is the critical path. recv() to order submission
    determines spread capture vs adverse selection.
  - Gap detection drives recovery. Missed message = stale book = losses.
  - Production handlers use kernel bypass (DPDK/ef_vi), CPU pinning, and
    zero-allocation hot paths. This demo shows the architecture in Python.
"""

import collections
import queue
import socket
import struct
import threading
import time
from typing import Dict, List, Tuple

# ===================================================================
# Section 1: Binary Protocol Definitions
# ===================================================================

MSG_TRADE, MSG_QUOTE = 0x01, 0x02

# Header: seq(u32) + timestamp_ns(u64) + msg_type(u8) + symbol_id(u16) + payload_len(u16)
HEADER_FMT = "!IQBHH"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 17 bytes

# Trade: price(f64) + quantity(u32) + side(u8)
TRADE_FMT = "!dIB"
TRADE_SIZE = struct.calcsize(TRADE_FMT)  # 13 bytes

# Quote: bid_price(f64) + ask_price(f64) + bid_qty(u32) + ask_qty(u32)
QUOTE_FMT = "!ddII"
QUOTE_SIZE = struct.calcsize(QUOTE_FMT)  # 24 bytes

MCAST_GROUP = "239.1.1.1"
MCAST_PORT = 5555
SYMBOLS = {0: "AAPL", 1: "MSFT", 2: "GOOG", 3: "TSLA", 4: "NVDA"}
BASE_PRICES = {0: 195.50, 1: 420.25, 2: 178.10, 3: 255.75, 4: 130.40}

# ===================================================================
# Section 2: Message Encoding / Decoding
# ===================================================================

def encode_trade(seq: int, sym: int, price: float, qty: int, side: int) -> bytes:
    ts = time.monotonic_ns()
    payload = struct.pack(TRADE_FMT, price, qty, side)
    return struct.pack(HEADER_FMT, seq, ts, MSG_TRADE, sym, len(payload)) + payload

def encode_quote(seq: int, sym: int, bp: float, ap: float,
                 bq: int, aq: int) -> bytes:
    ts = time.monotonic_ns()
    payload = struct.pack(QUOTE_FMT, bp, ap, bq, aq)
    return struct.pack(HEADER_FMT, seq, ts, MSG_QUOTE, sym, len(payload)) + payload

def decode_header(data: bytes) -> Tuple[int, int, int, int, int]:
    """-> (seq, timestamp_ns, msg_type, symbol_id, payload_len)"""
    return struct.unpack(HEADER_FMT, data[:HEADER_SIZE])

def decode_trade(payload: bytes) -> Tuple[float, int, int]:
    """-> (price, quantity, side)"""
    return struct.unpack(TRADE_FMT, payload[:TRADE_SIZE])

def decode_quote(payload: bytes) -> Tuple[float, float, int, int]:
    """-> (bid_price, ask_price, bid_qty, ask_qty)"""
    return struct.unpack(QUOTE_FMT, payload[:QUOTE_SIZE])

# ===================================================================
# Section 3: Exchange Simulator (Multicast Sender)
# ===================================================================

class ExchangeSimulator(threading.Thread):
    """Sends binary-encoded market data over UDP multicast."""

    def __init__(self, stop: threading.Event, rate: int = 1000):
        super().__init__(daemon=True, name="ExchangeSimulator")
        self.stop = stop
        self.rate = rate
        self.seq = 0
        self.prices = dict(BASE_PRICES)
        self._rng = 12345  # LCG state

    def _rand(self) -> float:
        self._rng = (self._rng * 1103515245 + 12345) & 0x7FFFFFFF
        return self._rng / 0x7FFFFFFF

    def _tick(self, sid: int) -> None:
        self.prices[sid] = round(self.prices[sid] + (self._rand() - 0.5) * 0.10, 2)

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
        interval = 1.0 / self.rate
        nsym = len(SYMBOLS)

        while not self.stop.is_set():
            sid = self.seq % nsym
            self._tick(sid)
            p = self.prices[sid]

            if self.seq % 5 < 3:  # ~60% quotes, ~40% trades
                sp = 0.01 + self._rand() * 0.04
                pkt = encode_quote(self.seq, sid, round(p - sp/2, 2),
                                   round(p + sp/2, 2),
                                   100 + int(self._rand() * 900),
                                   100 + int(self._rand() * 900))
            else:
                pkt = encode_trade(self.seq, sid, p,
                                   100 + int(self._rand() * 400),
                                   0 if self._rand() < 0.5 else 1)
            try:
                sock.sendto(pkt, (MCAST_GROUP, MCAST_PORT))
            except OSError:
                break
            self.seq += 1
            time.sleep(interval)

        sock.close()

# ===================================================================
# Section 4: Feed Handler (Multicast Receiver)
# ===================================================================

class FeedHandler(threading.Thread):
    """Receives multicast packets, parses binary data, detects sequence gaps."""

    def __init__(self, stop: threading.Event, out_q: queue.Queue,
                 stats: "Statistics"):
        super().__init__(daemon=True, name="FeedHandler")
        self.stop = stop
        self.out_q = out_q
        self.stats = stats
        self.expected_seq = 0

    def _bind(self) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        sock.bind(("", MCAST_PORT))
        mreq = struct.pack("4s4s", socket.inet_aton(MCAST_GROUP),
                           socket.inet_aton("0.0.0.0"))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.settimeout(0.2)
        return sock

    def run(self) -> None:
        sock = self._bind()

        while not self.stop.is_set():
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            if len(data) < HEADER_SIZE:
                continue

            seq, ts_ns, mtype, sid, plen = decode_header(data)
            payload = data[HEADER_SIZE:HEADER_SIZE + plen]

            # Gap detection
            if seq > self.expected_seq:
                self.stats.record_gap(self.expected_seq, seq)
            self.expected_seq = seq + 1

            # Parse payload
            parsed = None
            if mtype == MSG_TRADE and len(payload) >= TRADE_SIZE:
                price, qty, side = decode_trade(payload)
                parsed = {"type": "trade", "seq": seq, "symbol_id": sid,
                          "price": price, "quantity": qty,
                          "side": "BUY" if side == 0 else "SELL"}
            elif mtype == MSG_QUOTE and len(payload) >= QUOTE_SIZE:
                bp, ap, bq, aq = decode_quote(payload)
                parsed = {"type": "quote", "seq": seq, "symbol_id": sid,
                          "bid_price": bp, "ask_price": ap,
                          "bid_qty": bq, "ask_qty": aq}

            if parsed is not None:
                self.stats.record_message(mtype, len(data), ts_ns)
                self.out_q.put(parsed)

        # Leave multicast group
        mreq = struct.pack("4s4s", socket.inet_aton(MCAST_GROUP),
                           socket.inet_aton("0.0.0.0"))
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_DROP_MEMBERSHIP, mreq)
        except OSError:
            pass
        sock.close()

# ===================================================================
# Section 5: Statistics Tracker
# ===================================================================

class Statistics:
    """Thread-safe latency, throughput, and gap metrics."""

    def __init__(self):
        self._lock = threading.Lock()
        self.total_msgs = 0
        self.total_bytes = 0
        self.type_counts: Dict[int, int] = {MSG_TRADE: 0, MSG_QUOTE: 0}
        self.latencies_us: List[float] = []
        self.gaps: List[Tuple[int, int]] = []
        self._recv_times: collections.deque = collections.deque()

    def record_message(self, mtype: int, nbytes: int, send_ns: int) -> None:
        latency_us = (time.monotonic_ns() - send_ns) / 1000.0
        with self._lock:
            self.total_msgs += 1
            self.total_bytes += nbytes
            self.type_counts[mtype] = self.type_counts.get(mtype, 0) + 1
            if latency_us >= 0:
                self.latencies_us.append(latency_us)
            self._recv_times.append(time.monotonic())

    def record_gap(self, expected: int, received: int) -> None:
        with self._lock:
            self.gaps.append((expected, received))

    def msgs_per_second(self) -> float:
        now = time.monotonic()
        with self._lock:
            while self._recv_times and self._recv_times[0] < now - 1.0:
                self._recv_times.popleft()
            return float(len(self._recv_times))

    def report(self) -> str:
        with self._lock:
            lines = [
                "", "=" * 65,
                "  MARKET DATA FEED HANDLER -- STATISTICS REPORT",
                "=" * 65, "",
                f"  Total messages received : {self.total_msgs:>10,}",
                f"  Total bytes received    : {self.total_bytes:>10,}",
                f"  Trade messages          : {self.type_counts.get(MSG_TRADE, 0):>10,}",
                f"  Quote messages          : {self.type_counts.get(MSG_QUOTE, 0):>10,}",
                f"  Sequence gaps detected  : {len(self.gaps):>10}",
            ]
            if self.gaps:
                lines.append("\n  Gap details (first 5):")
                for exp, got in self.gaps[:5]:
                    lines.append(f"    expected seq {exp}, got {got} "
                                 f"(missed {got - exp})")
            if self.latencies_us:
                lat = sorted(self.latencies_us)
                n = len(lat)
                lines += [
                    "",
                    "  Latency (send-to-parse, same-host, microseconds):",
                    f"    min : {lat[0]:>10.1f} us    p50 : {lat[n//2]:>10.1f} us",
                    f"    p90 : {lat[int(n*0.9)]:>10.1f} us    "
                    f"p99 : {lat[min(int(n*0.99), n-1)]:>10.1f} us",
                    f"    max : {lat[-1]:>10.1f} us    N   : {n:>10,}",
                ]
            lines += ["", "=" * 65]
            return "\n".join(lines)

# ===================================================================
# Section 6: Processing Thread (Simple Order Book)
# ===================================================================

class BookProcessor(threading.Thread):
    """Consumes parsed messages, maintains best bid/ask per symbol."""

    def __init__(self, stop: threading.Event, in_q: queue.Queue,
                 verbose: bool = False):
        super().__init__(daemon=True, name="BookProcessor")
        self.stop = stop
        self.in_q = in_q
        self.verbose = verbose
        self.books: Dict[int, Tuple[float, float, int, int]] = {}
        self.trade_count = 0
        self.quote_count = 0

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                msg = self.in_q.get(timeout=0.1)
            except queue.Empty:
                continue

            sid = msg["symbol_id"]
            name = SYMBOLS.get(sid, f"SYM{sid}")

            if msg["type"] == "quote":
                self.books[sid] = (msg["bid_price"], msg["ask_price"],
                                   msg["bid_qty"], msg["ask_qty"])
                self.quote_count += 1
                if self.verbose:
                    print(f"  [BOOK] {name}: {msg['bid_qty']}@"
                          f"{msg['bid_price']:.2f} | "
                          f"{msg['ask_price']:.2f}@{msg['ask_qty']}")
            elif msg["type"] == "trade":
                self.trade_count += 1
                if self.verbose:
                    print(f"  [TRADE] {name}: {msg['side']} "
                          f"{msg['quantity']}@{msg['price']:.2f}")

    def snapshot(self) -> str:
        if not self.books:
            return "  (no book data)"
        lines = []
        for sid in sorted(self.books):
            bid, ask, bq, aq = self.books[sid]
            name = SYMBOLS.get(sid, f"SYM{sid}")
            spread_bps = ((ask - bid) / ((ask + bid) / 2)) * 10000
            lines.append(f"    {name:>5s}: {bq:>5d} @ {bid:>8.2f}  |  "
                         f"{ask:>8.2f} @ {aq:<5d}  "
                         f"(spread {spread_bps:.1f} bps)")
        return "\n".join(lines)

# ===================================================================
# Section 7: Main -- Wire Everything Together
# ===================================================================

def main(duration: float = 5.0, rate: int = 1000, verbose: bool = False) -> None:
    print(f"Market Data Feed Handler")
    print(f"  multicast  : {MCAST_GROUP}:{MCAST_PORT}")
    print(f"  target rate: {rate} msgs/sec    duration: {duration}s")
    print(f"  wire sizes : header={HEADER_SIZE}B  "
          f"trade={HEADER_SIZE+TRADE_SIZE}B  quote={HEADER_SIZE+QUOTE_SIZE}B\n")

    stop = threading.Event()
    stats = Statistics()
    msg_q: queue.Queue = queue.Queue(maxsize=50_000)

    sender = ExchangeSimulator(stop, rate=rate)
    receiver = FeedHandler(stop, msg_q, stats)
    processor = BookProcessor(stop, msg_q, verbose=verbose)

    # Start receiver first so it listens before sender transmits
    receiver.start()
    time.sleep(0.1)
    processor.start()
    sender.start()
    print(f"  All threads started. Running for {duration}s ...\n")

    start = time.monotonic()
    tick = 0
    while not stop.is_set():
        time.sleep(1.0)
        tick += 1
        if time.monotonic() - start >= duration:
            break
        print(f"  [{tick}s] {stats.msgs_per_second():.0f} msgs/sec, "
              f"total: {stats.total_msgs:,}, gaps: {len(stats.gaps)}")

    stop.set()
    sender.join(timeout=2.0)
    receiver.join(timeout=2.0)
    processor.join(timeout=2.0)

    # Drain remaining queue items into book
    while not msg_q.empty():
        try:
            msg = msg_q.get_nowait()
            if msg["type"] == "quote":
                processor.books[msg["symbol_id"]] = (
                    msg["bid_price"], msg["ask_price"],
                    msg["bid_qty"], msg["ask_qty"])
        except queue.Empty:
            break

    print(stats.report())
    print(f"\n  Final Order Book Snapshot:")
    print(processor.snapshot())
    print(f"\n  Processed: {processor.trade_count} trades, "
          f"{processor.quote_count} quotes\n")


if __name__ == "__main__":
    main(duration=5.0, rate=1000, verbose=False)
