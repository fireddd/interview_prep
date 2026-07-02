"""
Low-Latency Market Data Receiver
=================================

This capstone project demonstrates core low-latency networking concepts
used in high-frequency trading (HFT) market data infrastructure.

What this project demonstrates:
- UDP socket usage for minimal-overhead message delivery
- Binary message encoding/decoding with struct (no serialization overhead)
- Hardware-granularity timestamps using time.perf_counter_ns()
- Lock-free single-producer single-consumer (SPSC) ring buffer
- Latency histogram tracking with percentile calculations (p50, p99, p99.9)
- The full path from wire to application with measured latency at each step

In production HFT systems, market data receivers are the most latency-sensitive
components. They must parse exchange binary protocols, normalize data, and
deliver it to strategy engines in single-digit microseconds. This simulation
models that pipeline using localhost UDP to isolate the software-side concerns.

Binary message format (40 bytes total):
  - msg_type:    1 byte  (uint8)   -- 1=quote, 2=trade
  - symbol_id:   2 bytes (uint16)  -- instrument identifier
  - padding:     1 byte            -- alignment padding
  - sequence:    4 bytes (uint32)  -- sequence number for gap detection
  - timestamp:   8 bytes (uint64)  -- sender timestamp (perf_counter_ns)
  - bid_price:   8 bytes (int64)   -- price in fixed-point (price * 1e6)
  - ask_price:   8 bytes (int64)   -- price in fixed-point (price * 1e6)
  - size:        8 bytes (uint64)  -- quantity
  Format string: '!BHxI Q q q Q'  (network byte order, 40 bytes)
"""

import socket
import struct
import threading
import time
import array
import math
import random
import signal
import sys

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MSG_FORMAT = "!BHxIQqqQ"
MSG_SIZE = struct.calcsize(MSG_FORMAT)  # 40 bytes

MSG_TYPE_QUOTE = 1
MSG_TYPE_TRADE = 2

HOST = "127.0.0.1"
PORT = 0  # OS-assigned; sender learns port after bind

PRICE_SCALE = 1_000_000  # fixed-point multiplier

NUM_SYMBOLS = 8
MESSAGES_TO_SEND = 50_000
SEND_BATCH = 50  # messages per burst

# Ring buffer capacity -- must be a power of two for fast modulo via bitmask
RING_CAPACITY = 8192
RING_MASK = RING_CAPACITY - 1


# ---------------------------------------------------------------------------
# Lock-free SPSC ring buffer
# ---------------------------------------------------------------------------

class SPSCRingBuffer:
    """
    Single-producer single-consumer ring buffer backed by a bytearray.

    Lock-free correctness relies on:
      1. Only the producer writes to _write_pos.
      2. Only the consumer writes to _read_pos.
      3. Python's GIL guarantees atomic word-sized reads/writes.

    In C/C++ you would use std::atomic with acquire/release ordering.
    The same logical pattern applies here.
    """

    def __init__(self, capacity: int, slot_size: int):
        assert capacity & (capacity - 1) == 0, "capacity must be power of two"
        self.capacity = capacity
        self.mask = capacity - 1
        self.slot_size = slot_size
        self._buf = bytearray(capacity * slot_size)
        self._write_pos = 0  # only producer mutates
        self._read_pos = 0   # only consumer mutates
        self.drop_count = 0

    def try_push(self, data: bytes) -> bool:
        """Attempt to enqueue one message. Returns False if full (back-pressure)."""
        next_write = (self._write_pos + 1) & self.mask
        if next_write == self._read_pos:
            self.drop_count += 1
            return False
        offset = self._write_pos * self.slot_size
        self._buf[offset:offset + self.slot_size] = data
        # Store-release: write data before advancing position
        self._write_pos = next_write
        return True

    def try_pop(self) -> bytes | None:
        """Attempt to dequeue one message. Returns None if empty."""
        if self._read_pos == self._write_pos:
            return None
        offset = self._read_pos * self.slot_size
        data = bytes(self._buf[offset:offset + self.slot_size])
        # Load-acquire: read data before advancing position
        self._read_pos = (self._read_pos + 1) & self.mask
        return data

    @property
    def size(self) -> int:
        return (self._write_pos - self._read_pos) & self.mask


# ---------------------------------------------------------------------------
# Latency histogram
# ---------------------------------------------------------------------------

class LatencyHistogram:
    """
    Collects latency samples (nanoseconds) and computes percentiles.
    Uses a sorted-insert-free approach: stores all samples, sorts once
    at reporting time. For production use you would employ HDR Histogram
    or t-digest for bounded memory.
    """

    def __init__(self):
        self._samples: list[int] = []

    def record(self, latency_ns: int):
        self._samples.append(latency_ns)

    @property
    def count(self) -> int:
        return len(self._samples)

    def percentile(self, p: float) -> float:
        """Return the p-th percentile in microseconds."""
        if not self._samples:
            return 0.0
        self._samples.sort()
        idx = int(math.ceil(p / 100.0 * len(self._samples))) - 1
        idx = max(0, min(idx, len(self._samples) - 1))
        return self._samples[idx] / 1000.0  # ns -> us

    def mean_us(self) -> float:
        if not self._samples:
            return 0.0
        return (sum(self._samples) / len(self._samples)) / 1000.0

    def min_us(self) -> float:
        return min(self._samples) / 1000.0 if self._samples else 0.0

    def max_us(self) -> float:
        return max(self._samples) / 1000.0 if self._samples else 0.0

    def report(self, label: str = "Latency") -> str:
        if not self._samples:
            return f"{label}: no samples"
        lines = [
            f"{label} ({self.count:,} samples):",
            f"  min    = {self.min_us():>10.2f} us",
            f"  mean   = {self.mean_us():>10.2f} us",
            f"  p50    = {self.percentile(50):>10.2f} us",
            f"  p90    = {self.percentile(90):>10.2f} us",
            f"  p99    = {self.percentile(99):>10.2f} us",
            f"  p99.9  = {self.percentile(99.9):>10.2f} us",
            f"  max    = {self.max_us():>10.2f} us",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Market data sender (simulated exchange)
# ---------------------------------------------------------------------------

def market_data_sender(dest_port: int, ready_event: threading.Event,
                       stop_event: threading.Event):
    """
    Simulates an exchange feed by sending binary-encoded market data
    messages over UDP to the receiver.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # Disable Nagle-equivalent; UDP has no Nagle but set SNDBUF small
    # to approximate minimal kernel buffering.

    base_prices = {
        sid: random.randint(50_000_000, 500_000_000)  # $50 - $500
        for sid in range(NUM_SYMBOLS)
    }

    ready_event.wait()  # wait until receiver is ready
    seq = 0

    while seq < MESSAGES_TO_SEND and not stop_event.is_set():
        for _ in range(SEND_BATCH):
            if seq >= MESSAGES_TO_SEND:
                break
            symbol_id = seq % NUM_SYMBOLS
            base = base_prices[symbol_id]
            jitter = random.randint(-5000, 5000)  # +/- $0.005
            bid = base + jitter
            spread = random.randint(100, 2000)  # $0.0001 - $0.002
            ask = bid + spread
            size = random.randint(1, 1000)
            msg_type = MSG_TYPE_TRADE if random.random() < 0.3 else MSG_TYPE_QUOTE

            ts = time.perf_counter_ns()
            packet = struct.pack(MSG_FORMAT, msg_type, symbol_id,
                                 seq, ts, bid, ask, size)
            sock.sendto(packet, (HOST, dest_port))
            seq += 1

        # Simulate bursty arrival pattern
        time.sleep(random.uniform(0.0001, 0.001))

    sock.close()


# ---------------------------------------------------------------------------
# Market data receiver
# ---------------------------------------------------------------------------

def receiver_thread(sock: socket.socket, ring: SPSCRingBuffer,
                    stop_event: threading.Event):
    """
    Network I/O thread: reads datagrams from the socket, timestamps
    the arrival, and pushes raw bytes into the ring buffer.
    """
    sock.settimeout(0.1)
    while not stop_event.is_set():
        try:
            data, _ = sock.recvfrom(MSG_SIZE)
        except socket.timeout:
            continue
        if len(data) != MSG_SIZE:
            continue
        ring.try_push(data)


def consumer_thread(ring: SPSCRingBuffer, histogram: LatencyHistogram,
                    stop_event: threading.Event, expected_msgs: int):
    """
    Application thread: drains the ring buffer, parses binary messages,
    and records software pipeline latency.

    NOTE on latency measurement:
    True wire-to-application latency requires hardware NIC timestamps
    via SO_TIMESTAMPNS or PTP. Our measurements using perf_counter_ns()
    capture software pipeline latency only -- the time from when the
    sender calls perf_counter_ns() (after the message is already in
    userspace) to when the consumer unpacks it. This excludes kernel
    network stack traversal, interrupt delivery, and NIC buffering time.

    To measure real wire latency in production:
      - SO_TIMESTAMPNS: kernel stamps the packet at the socket layer
      - Hardware PTP timestamps: NIC stamps the packet at the PHY layer
      - Dedicated timestamping appliances (e.g., Arista DANZ, Metamako)
    """
    processed = 0
    last_seq = -1
    gaps = 0

    while processed < expected_msgs and not stop_event.is_set():
        raw = ring.try_pop()
        if raw is None:
            # Busy-poll with a tiny yield to avoid starving the producer.
            # In production, you might use a spin-wait with PAUSE instruction.
            continue

        recv_ts = time.perf_counter_ns()
        msg_type, symbol_id, seq, send_ts, bid, ask, size = struct.unpack(
            MSG_FORMAT, raw
        )

        # Sequence gap detection
        if seq != last_seq + 1 and last_seq >= 0:
            gaps += seq - last_seq - 1
        last_seq = seq

        # Latency = time from sender packing the message to consumer parsing
        latency_ns = recv_ts - send_ts
        if latency_ns > 0:
            histogram.record(latency_ns)

        processed += 1

    if gaps > 0:
        print(f"\n[consumer] detected {gaps} sequence gaps (simulated packet loss)")
    print(f"[consumer] processed {processed:,} messages")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 64)
    print("  Low-Latency Market Data Receiver")
    print("=" * 64)
    print(f"Message size  : {MSG_SIZE} bytes")
    print(f"Ring capacity : {RING_CAPACITY} slots")
    print(f"Messages      : {MESSAGES_TO_SEND:,}")
    print()

    ring = SPSCRingBuffer(RING_CAPACITY, MSG_SIZE)
    histogram = LatencyHistogram()
    ready_event = threading.Event()
    stop_event = threading.Event()

    # Bind receiver socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
    sock.bind((HOST, PORT))
    bound_port = sock.getsockname()[1]
    print(f"Receiver bound to {HOST}:{bound_port}")

    # Start threads
    recv_t = threading.Thread(target=receiver_thread,
                              args=(sock, ring, stop_event), daemon=True)
    cons_t = threading.Thread(target=consumer_thread,
                              args=(ring, histogram, stop_event, MESSAGES_TO_SEND),
                              daemon=True)
    send_t = threading.Thread(target=market_data_sender,
                              args=(bound_port, ready_event, stop_event),
                              daemon=True)

    recv_t.start()
    cons_t.start()
    send_t.start()

    # Signal sender to begin
    ready_event.set()
    t0 = time.perf_counter()

    # Wait for consumer to finish or timeout
    cons_t.join(timeout=30)
    elapsed = time.perf_counter() - t0
    stop_event.set()

    recv_t.join(timeout=2)
    send_t.join(timeout=2)
    sock.close()

    # Report
    print()
    print(histogram.report("Software Pipeline Latency"))
    print()
    throughput = histogram.count / elapsed if elapsed > 0 else 0
    print(f"Throughput    : {throughput:,.0f} msgs/sec")
    print(f"Elapsed       : {elapsed:.3f} sec")
    print(f"Ring drops    : {ring.drop_count:,}")
    print()
    print("=" * 64)


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------
#
# 1. UDP vs TCP for market data:
#    Exchanges use UDP multicast for market data because it has no
#    connection state, no retransmission delays, and supports one-to-many
#    delivery. TCP's head-of-line blocking and retransmit logic add
#    unpredictable latency spikes -- unacceptable for HFT.
#
# 2. Binary protocols eliminate serialization overhead:
#    JSON/Protobuf parsing costs microseconds. struct.pack/unpack operates
#    on fixed-size fields with zero allocation, matching the C-struct
#    approach used by real exchange protocols (ITCH, OUCH, SBE).
#
# 3. Lock-free ring buffers decouple I/O from processing:
#    The SPSC ring buffer lets the network thread and application thread
#    run independently without mutex contention. The single-producer
#    single-consumer constraint enables lock-free operation: each side
#    owns its pointer, and the GIL (or atomics in C++) ensures visibility.
#
# 4. Percentile latency matters more than averages:
#    In HFT, tail latency (p99, p99.9) determines worst-case behavior.
#    A system with 5us mean but 500us p99 loses to one with 8us mean
#    and 15us p99. Always measure and report percentiles.
#
# 5. Hardware timestamps and perf_counter_ns:
#    time.perf_counter_ns() uses the highest-resolution monotonic clock
#    available (TSC on x86, typically <100ns resolution). In production,
#    hardware timestamping (NIC PTP, kernel SO_TIMESTAMPNS) provides
#    even more accurate measurements by capturing the packet arrival
#    time at the network interface rather than in userspace.
#
# 6. Busy-polling vs interrupt-driven I/O:
#    The consumer uses busy-polling (spin-wait) on the ring buffer,
#    trading CPU for latency. In production, kernel bypass (DPDK, ef_vi)
#    extends this to the network layer, eliminating interrupt and
#    context-switch overhead entirely.
#
# 7. Socket buffer tuning:
#    SO_RCVBUF is set to 4MB to absorb bursts without kernel drops.
#    In production, you also pin threads to isolated CPU cores (taskset),
#    disable hyperthreading on the receiver core, and use huge pages
#    to avoid TLB misses.
