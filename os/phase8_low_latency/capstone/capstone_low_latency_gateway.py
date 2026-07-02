#!/usr/bin/env python3
"""
Capstone: Simulated Low-Latency Order Gateway
==============================================

Simulates an HFT order gateway pipeline -- the critical path from receiving
market data to sending orders to an exchange.  In production this path is
measured in single-digit microseconds; here we replicate the *architecture*
in pure Python to study the OS concepts that make such latency possible.

Architecture:
    Market Data Feed --> SPSC Ring Buffer --> Strategy Engine --> Order Sender
     (UDP-style ticks)   (lock-free queue)   (threshold logic)   (TCP_NODELAY)
                                                                      |
                                                                      v
                                                               Exchange Simulator
                                                                (loopback echo)

Key OS concepts demonstrated:
    1. CPU affinity -- core pinning to avoid context switches (documented
       in comments; Python GIL prevents true pinning).
    2. Lock-free SPSC ring buffer -- power-of-2 capacity, bitwise-AND masking,
       no mutexes, no CAS.  Safe because exactly one producer, one consumer.
    3. TCP_NODELAY -- disables Nagle's algorithm for immediate sends.
    4. Monotonic clocks -- time.monotonic_ns() immune to NTP/DST adjustments.
    5. Busy-spin vs. sleep trade-offs -- spin-waits quantified via counters.

Run:  python3 capstone_low_latency_gateway.py
"""

import math, os, platform, random, socket, struct, threading, time

# -- Configuration --
RING_CAPACITY    = 1 << 14       # 16384 slots, must be power of 2
RING_MASK        = RING_CAPACITY - 1
TICK_COUNT       = 50_000        # total synthetic ticks to generate
TICK_INTERVAL_US = 50            # microseconds between ticks (~20k ticks/sec)
BASE_PRICE       = 100.00
SPREAD_BPS       = 2             # spread in basis points (0.02%)
VOLATILITY       = 0.0005        # per-tick random walk sigma
BUY_THRESHOLD    = 100.10        # strategy fires buy when bid >= this
EXCHANGE_HOST    = "127.0.0.1"
EXCHANGE_PORT    = 0             # 0 = OS picks free port
REPORT_BUCKET_US = 50            # histogram bucket width in microseconds
REPORT_BUCKETS   = 40

# -- Wire formats (fixed-size for deterministic serialization) --
TICK_FMT  = "!QQdd";   TICK_SIZE  = struct.calcsize(TICK_FMT)   # 32 bytes
ORDER_FMT = "!QQBdI";  ORDER_SIZE = struct.calcsize(ORDER_FMT)  # 25 bytes
ACK_FMT   = "!QQ";     ACK_SIZE   = struct.calcsize(ACK_FMT)    # 16 bytes


class SPSCRingBuffer:
    """Single-Producer / Single-Consumer lock-free ring buffer.

    Power-of-2 capacity so (index & mask) replaces (index % capacity).
    Only the producer increments head; only the consumer increments tail.
    No locks, no CAS.  In C/C++ you'd need acquire/release memory barriers;
    in CPython, bytecode-level int stores are atomic under the GIL.
    """
    def __init__(self, capacity: int):
        assert capacity > 0 and (capacity & (capacity - 1)) == 0
        self.capacity = capacity
        self.mask = capacity - 1
        self.buf: list = [None] * capacity
        self.head = 0               # next write position (producer owns)
        self.tail = 0               # next read position  (consumer owns)
        self.producer_spins = 0     # contention counters
        self.consumer_spins = 0
        self.max_fill = 0

    def try_push(self, item) -> bool:
        if self._size() == self.capacity:
            self.producer_spins += 1
            return False
        self.buf[self.head & self.mask] = item
        fill = self._size() + 1
        if fill > self.max_fill:
            self.max_fill = fill
        self.head += 1
        return True

    def try_pop(self):
        if self._size() == 0:
            self.consumer_spins += 1
            return None
        item = self.buf[self.tail & self.mask]
        self.tail += 1
        return item

    def _size(self) -> int:
        return self.head - self.tail


class ExchangeSimulator(threading.Thread):
    """Minimal exchange: accepts TCP connection, reads orders, echoes ACKs."""
    def __init__(self):
        super().__init__(daemon=True, name="ExchangeSimulator")
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind((EXCHANGE_HOST, EXCHANGE_PORT))
        self.port = self.server_sock.getsockname()[1]
        self.server_sock.listen(1)
        self.orders_received = 0
        self.ready = threading.Event()

    def run(self):
        self.ready.set()
        conn, _ = self.server_sock.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        buf = b""
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                buf += data
                while len(buf) >= ORDER_SIZE:
                    order_bytes = buf[:ORDER_SIZE]
                    buf = buf[ORDER_SIZE:]
                    seq, ts, side, price, qty = struct.unpack(ORDER_FMT, order_bytes)
                    self.orders_received += 1
                    conn.sendall(struct.pack(ACK_FMT, seq, time.monotonic_ns()))
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        finally:
            conn.close()
            self.server_sock.close()


class MarketDataReceiver(threading.Thread):
    """Simulates a market data feed handler (normally UDP multicast from exchange).

    Production: this thread would be pinned to an isolated core via
    pthread_setaffinity_np / sched_setaffinity.  The NIC would use
    kernel-bypass (DPDK / Solarflare OpenOnload) for zero-syscall receives.
    Here we synthesize ticks with a geometric random walk.
    """
    def __init__(self, ring: SPSCRingBuffer, tick_count: int):
        super().__init__(daemon=True, name="MarketDataReceiver")
        self.ring = ring
        self.tick_count = tick_count
        self.ticks_produced = 0

    def run(self):
        # CPU affinity: on Linux call os.sched_setaffinity(0, {CORE_ID})
        # macOS has no public API; thread affinity tags are advisory only.
        price = BASE_PRICE
        spread = BASE_PRICE * SPREAD_BPS / 10_000
        interval_s = TICK_INTERVAL_US / 1_000_000

        for seq in range(self.tick_count):
            price *= math.exp(random.gauss(0, VOLATILITY))
            bid = round(price - spread / 2, 4)
            ask = round(price + spread / 2, 4)
            ts = time.monotonic_ns()
            tick = struct.pack(TICK_FMT, seq, ts, bid, ask)
            # Spin until room -- production: should never happen if ring sized
            # correctly relative to burst rate
            while not self.ring.try_push(tick):
                pass  # busy-wait mimics real HFT spin loop
            self.ticks_produced += 1
            # Pace the feed (in production, pacing comes from the exchange)
            if seq % 64 == 0:
                time.sleep(interval_s * 32)


class StrategyEngine(threading.Thread):
    """Reads ticks from ring buffer, applies threshold strategy, sends orders.

    Production: this thread pinned to a *different* isolated core than the
    market data thread.  Strategy would be compiled C++; here we use Python
    as an architectural sketch.
    """
    def __init__(self, ring: SPSCRingBuffer, exchange_port: int, tick_count: int):
        super().__init__(daemon=True, name="StrategyEngine")
        self.ring = ring
        self.exchange_port = exchange_port
        self.tick_count = tick_count
        self.ticks_consumed = 0
        self.orders_sent = 0
        self.order_seq = 0
        self.tick_to_decision_ns: list[int] = []
        self.tick_to_ack_ns: list[int] = []
        self.done = threading.Event()

    def run(self):
        # TCP_NODELAY: disables Nagle's algorithm which batches small writes
        # to fill MSS-sized segments, adding up to 200ms delay.  For HFT,
        # every order must leave immediately -- one write() == one packet.
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.connect((EXCHANGE_HOST, self.exchange_port))
        try:
            self._consume_loop(sock)
        finally:
            sock.close()
            self.done.set()

    def _consume_loop(self, sock: socket.socket):
        consumed = 0
        while consumed < self.tick_count:
            raw = self.ring.try_pop()
            if raw is None:
                continue  # spin-wait: never sleep to avoid scheduler latency
            seq, tick_ts, bid, ask = struct.unpack(TICK_FMT, raw)
            consumed += 1
            self.ticks_consumed = consumed
            decision_ts = time.monotonic_ns()
            self.tick_to_decision_ns.append(decision_ts - tick_ts)
            if bid >= BUY_THRESHOLD:
                self._send_order(sock, tick_ts, bid, qty=100)

    def _send_order(self, sock: socket.socket, tick_ts: int,
                    price: float, qty: int):
        self.order_seq += 1
        order = struct.pack(ORDER_FMT, self.order_seq, time.monotonic_ns(),
                            1, price, qty)  # side=1 (BUY)
        sock.sendall(order)
        self.orders_sent += 1
        # Read ACK (blocking; production would use async / io_uring)
        ack_data = b""
        while len(ack_data) < ACK_SIZE:
            chunk = sock.recv(ACK_SIZE - len(ack_data))
            if not chunk:
                return
            ack_data += chunk
        _, ack_ts = struct.unpack(ACK_FMT, ack_data)
        self.tick_to_ack_ns.append(ack_ts - tick_ts)


# -- Reporting utilities --

def percentile(sorted_data: list[int], p: float) -> int:
    if not sorted_data:
        return 0
    k = (len(sorted_data) - 1) * p / 100.0
    f = int(math.floor(k))
    c = min(f + 1, len(sorted_data) - 1)
    return int(sorted_data[f] + (k - f) * (sorted_data[c] - sorted_data[f]))

def ns_to_us(ns: int) -> float:
    return ns / 1_000

def print_latency_report(label: str, latencies_ns: list[int]):
    if not latencies_ns:
        print(f"\n  {label}: no samples collected.\n")
        return
    data = sorted(latencies_ns)
    n = len(data)
    p50  = percentile(data, 50)
    p90  = percentile(data, 90)
    p99  = percentile(data, 99)
    p999 = percentile(data, 99.9)
    mean = sum(data) // n

    print(f"\n  {label}  ({n:,} samples)")
    print(f"  {'='*55}")
    print(f"  {'Metric':<12} {'Latency':>14}")
    print(f"  {'-'*55}")
    for name, val in [("mean",mean),("p50",p50),("p90",p90),
                      ("p99",p99),("p99.9",p999),("max",data[-1])]:
        print(f"  {name:<12} {ns_to_us(val):>13.1f} us")

    # ASCII histogram
    bucket_ns = REPORT_BUCKET_US * 1_000
    buckets = [0] * REPORT_BUCKETS
    overflow = 0
    for v in data:
        idx = int(v // bucket_ns)
        if idx < REPORT_BUCKETS:
            buckets[idx] += 1
        else:
            overflow += 1
    max_count = max(max(buckets), 1)
    bar_w = 40
    print(f"\n  Histogram (each bucket = {REPORT_BUCKET_US} us)")
    print(f"  {'-'*62}")
    for i, count in enumerate(buckets):
        if count == 0 and i > 0 and all(b == 0 for b in buckets[i:]):
            break
        lo, hi = i * REPORT_BUCKET_US, (i + 1) * REPORT_BUCKET_US
        bar = "#" * int(count / max_count * bar_w)
        print(f"  [{lo:>5}-{hi:>5}) us | {bar:<{bar_w}} | {count:>6}")
    if overflow:
        bar = "#" * int(overflow / max_count * bar_w)
        print(f"  [  >= {REPORT_BUCKETS * REPORT_BUCKET_US:>4}) us | {bar:<{bar_w}} | {overflow:>6}")
    print()


def main():
    print("=" * 65)
    print("  LOW-LATENCY ORDER GATEWAY SIMULATION")
    print("=" * 65)
    print(f"  Platform : {platform.system()} {platform.machine()}")
    print(f"  PID      : {os.getpid()}")
    print(f"  Ticks    : {TICK_COUNT:,}")
    print(f"  Ring cap : {RING_CAPACITY:,} slots (2^{int(math.log2(RING_CAPACITY))})")
    print(f"  Strategy : BUY when bid >= {BUY_THRESHOLD}")
    print(f"  Clock    : time.monotonic_ns  (resolution: nanosecond)\n")

    # 1. Start exchange simulator
    exchange = ExchangeSimulator()
    exchange.start()
    exchange.ready.wait()
    print(f"  Exchange simulator listening on 127.0.0.1:{exchange.port}")

    # 2. Create ring buffer
    ring = SPSCRingBuffer(RING_CAPACITY)

    # 3. Start strategy (consumer) first so it is ready when ticks arrive
    strategy = StrategyEngine(ring, exchange.port, TICK_COUNT)
    strategy.start()

    # 4. Start market data producer
    md = MarketDataReceiver(ring, TICK_COUNT)
    wall_start = time.monotonic()
    md.start()
    print(f"  Market data feed started ({TICK_COUNT:,} ticks to generate)")
    print("  Running... ", end="", flush=True)

    # 5. Wait for completion
    md.join()
    strategy.done.wait(timeout=30)
    wall_elapsed = time.monotonic() - wall_start
    print(f"done in {wall_elapsed:.2f}s\n")

    # -- Results --
    print("=" * 65)
    print("  RESULTS")
    print("=" * 65)
    tps = md.ticks_produced / wall_elapsed if wall_elapsed > 0 else 0
    ops = strategy.orders_sent / wall_elapsed if wall_elapsed > 0 else 0
    print(f"\n  Throughput")
    print(f"  {'-'*55}")
    print(f"  Ticks produced   : {md.ticks_produced:>10,}")
    print(f"  Ticks consumed   : {strategy.ticks_consumed:>10,}")
    print(f"  Orders sent      : {strategy.orders_sent:>10,}")
    print(f"  Orders acked     : {exchange.orders_received:>10,}")
    print(f"  Tick throughput   : {tps:>10,.0f} ticks/sec")
    print(f"  Order throughput  : {ops:>10,.0f} orders/sec")
    print(f"\n  Ring Buffer Stats")
    print(f"  {'-'*55}")
    print(f"  Capacity          : {ring.capacity:>10,}")
    print(f"  Max fill level    : {ring.max_fill:>10,}  "
          f"({100*ring.max_fill/ring.capacity:.1f}%)")
    print(f"  Producer spins    : {ring.producer_spins:>10,}  (buffer full)")
    print(f"  Consumer spins    : {ring.consumer_spins:>10,}  (buffer empty)")

    print_latency_report("Tick-to-Decision Latency", strategy.tick_to_decision_ns)
    print_latency_report("Tick-to-Trade Latency (end-to-end)", strategy.tick_to_ack_ns)

    print("=" * 65)
    print("  Simulation complete.")
    print("=" * 65)


if __name__ == "__main__":
    main()
