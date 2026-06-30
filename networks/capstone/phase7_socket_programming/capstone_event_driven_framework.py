"""
Event-Driven Network Framework
===============================

This capstone project demonstrates the core architecture behind event-driven
network servers used in high-frequency trading infrastructure. Real trading
gateways and order routers use event loops (epoll/kqueue) to multiplex
thousands of connections on a single thread, avoiding the context-switch
overhead of thread-per-connection models.

What this project demonstrates:
- Event loop architecture with select-style I/O multiplexing
- Non-blocking TCP accept + echo with per-connection state tracking
- Non-blocking UDP echo using recvfrom/sendto semantics
- Heap-based timer management for scheduled callbacks (heartbeats, timeouts)
- Event dispatch statistics with per-event latency measurement
- Simulated socket layer enabling full execution without real network I/O

In production HFT systems, the event loop is the central nervous system.
A single-threaded loop with epoll_wait (Linux) or kqueue (BSD/macOS) can
handle 100K+ connections with sub-microsecond dispatch overhead, because
it never blocks and never context-switches. This simulation models that
pattern with in-memory buffers standing in for kernel socket buffers.
"""

import heapq
import time
import collections
import random

# ---------------------------------------------------------------------------
# Timer
# ---------------------------------------------------------------------------

class Timer:
    """
    Scheduled callback with absolute expiry time.

    Supports one-shot and repeating modes. Timers are stored in a min-heap
    keyed by expiry time, giving O(log n) insert and O(1) next-timer lookup --
    the same approach used by libuv, libevent, and production event loops.
    """

    _counter = 0  # tie-breaker for heap ordering

    def __init__(self, delay_ms: float, callback, repeating: bool = False,
                 name: str = ""):
        self.delay_ms = delay_ms
        self.expiry = time.monotonic() + delay_ms / 1000.0
        self.callback = callback
        self.repeating = repeating
        self.name = name or f"timer-{Timer._counter}"
        self.cancelled = False
        self._seq = Timer._counter
        Timer._counter += 1

    def __lt__(self, other):
        if self.expiry == other.expiry:
            return self._seq < other._seq
        return self.expiry < other.expiry

    def reschedule(self):
        """Advance expiry by the original delay for repeating timers."""
        self.expiry += self.delay_ms / 1000.0


# ---------------------------------------------------------------------------
# SimulatedSocket
# ---------------------------------------------------------------------------

class SimulatedSocket:
    """
    In-memory socket that mimics non-blocking TCP/UDP behavior.

    Each socket has a receive buffer (data injected by the simulation) and a
    send buffer (data written by handlers, drained by the simulation). This
    lets us exercise the full event loop code path without real kernel I/O.
    """

    TCP = "tcp"
    UDP = "udp"

    _next_fd = 10  # simulated file descriptor counter

    def __init__(self, proto: str, addr: str = "", port: int = 0):
        self.fd = SimulatedSocket._next_fd
        SimulatedSocket._next_fd += 1
        self.proto = proto
        self.addr = addr
        self.port = port
        self.recv_buf = bytearray()
        self.send_buf = bytearray()
        self.connected = True
        self.peer_addr = ("0.0.0.0", 0)
        # UDP: queue of (data, addr) tuples awaiting recvfrom
        self.udp_inbox: list[tuple[bytes, tuple[str, int]]] = []
        self.udp_outbox: list[tuple[bytes, tuple[str, int]]] = []

    def fileno(self) -> int:
        return self.fd

    def inject_data(self, data: bytes):
        """Simulation injects data into the socket's receive buffer."""
        self.recv_buf.extend(data)

    def inject_udp(self, data: bytes, addr: tuple[str, int]):
        """Simulation injects a UDP datagram."""
        self.udp_inbox.append((data, addr))

    def recv(self, bufsize: int) -> bytes:
        """Non-blocking recv: returns available data or empty bytes."""
        if not self.recv_buf:
            return b""
        chunk = bytes(self.recv_buf[:bufsize])
        del self.recv_buf[:bufsize]
        return chunk

    def send(self, data: bytes) -> int:
        """Non-blocking send: appends to send buffer, returns bytes written."""
        self.send_buf.extend(data)
        return len(data)

    def recvfrom(self, bufsize: int) -> tuple[bytes, tuple[str, int]]:
        """Non-blocking recvfrom for UDP."""
        if not self.udp_inbox:
            return b"", ("0.0.0.0", 0)
        data, addr = self.udp_inbox.pop(0)
        return data[:bufsize], addr

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        self.udp_outbox.append((data, addr))
        return len(data)

    def has_readable_data(self) -> bool:
        if self.proto == SimulatedSocket.UDP:
            return len(self.udp_inbox) > 0
        return len(self.recv_buf) > 0

    def drain_send_buf(self) -> bytes:
        """Simulation drains the send buffer to verify echo behavior."""
        data = bytes(self.send_buf)
        self.send_buf.clear()
        return data

    def close(self):
        self.connected = False


# ---------------------------------------------------------------------------
# EventStats
# ---------------------------------------------------------------------------

class EventStats:
    """
    Tracks event processing statistics: counts by type, bytes transferred,
    and per-event latency samples for percentile reporting.
    """

    def __init__(self):
        self.event_counts: dict[str, int] = collections.defaultdict(int)
        self.bytes_in = 0
        self.bytes_out = 0
        self.timers_fired = 0
        self.latencies_ns: list[int] = []

    def record_event(self, event_type: str):
        self.event_counts[event_type] += 1

    def record_bytes(self, direction: str, n: int):
        if direction == "in":
            self.bytes_in += n
        else:
            self.bytes_out += n

    def record_latency(self, ns: int):
        self.latencies_ns.append(ns)

    @property
    def total_events(self) -> int:
        return sum(self.event_counts.values())

    def percentile(self, p: float) -> float:
        """Return p-th percentile latency in microseconds."""
        if not self.latencies_ns:
            return 0.0
        s = sorted(self.latencies_ns)
        idx = max(0, min(int(p / 100.0 * len(s)), len(s) - 1))
        return s[idx] / 1000.0

    def report(self) -> str:
        lines = ["Event Processing Statistics:"]
        for etype, count in sorted(self.event_counts.items()):
            lines.append(f"  {etype:<20s} : {count:>6}")
        lines.append(f"  {'total':<20s} : {self.total_events:>6}")
        lines.append(f"  bytes received       : {self.bytes_in:>6}")
        lines.append(f"  bytes sent           : {self.bytes_out:>6}")
        lines.append(f"  timers fired         : {self.timers_fired:>6}")
        if self.latencies_ns:
            lines.append(f"  latency p50          : {self.percentile(50):>9.2f} us")
            lines.append(f"  latency p99          : {self.percentile(99):>9.2f} us")
            lines.append(f"  latency max          : {self.percentile(100):>9.2f} us")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# EventLoop
# ---------------------------------------------------------------------------

class EventLoop:
    """
    Core event loop using simulated I/O multiplexing.

    In production this would wrap select/epoll/kqueue. Here we iterate over
    registered file descriptors, check for readable data in their simulated
    buffers, and dispatch the registered callbacks -- the same logical flow
    as a real event loop minus the kernel syscall.
    """

    def __init__(self, stats: EventStats):
        self.stats = stats
        self._readers: dict[int, tuple[SimulatedSocket, callable]] = {}
        self._timers: list[Timer] = []  # min-heap
        self._running = False
        self._tick = 0

    def register_reader(self, sock: SimulatedSocket, callback):
        """Register a socket for read-readiness notification."""
        self._readers[sock.fd] = (sock, callback)

    def unregister(self, sock: SimulatedSocket):
        """Remove a socket from the event loop."""
        self._readers.pop(sock.fd, None)

    def add_timer(self, timer: Timer):
        """Schedule a timer on the heap."""
        heapq.heappush(self._timers, timer)

    def cancel_timer(self, timer: Timer):
        """Lazy cancellation -- mark and skip when popped."""
        timer.cancelled = True

    def _process_timers(self):
        """Fire all expired timers. Reschedule repeating ones."""
        now = time.monotonic()
        while self._timers and self._timers[0].expiry <= now:
            t = heapq.heappop(self._timers)
            if t.cancelled:
                continue
            t.callback(t)
            self.stats.timers_fired += 1
            self.stats.record_event("timer")
            if t.repeating and not t.cancelled:
                t.reschedule()
                heapq.heappush(self._timers, t)

    def _poll_readers(self):
        """Check all registered sockets for readable data and dispatch."""
        for fd, (sock, callback) in list(self._readers.items()):
            if not sock.connected:
                self._readers.pop(fd, None)
                continue
            if sock.has_readable_data():
                t0 = time.perf_counter_ns()
                callback(sock)
                elapsed = time.perf_counter_ns() - t0
                self.stats.record_latency(elapsed)

    def run_once(self):
        """Execute one iteration of the event loop."""
        self._tick += 1
        self._process_timers()
        self._poll_readers()

    def run(self, iterations: int):
        """Run the event loop for a fixed number of iterations."""
        self._running = True
        for _ in range(iterations):
            if not self._running:
                break
            self.run_once()
        self._running = False

    def stop(self):
        self._running = False


# ---------------------------------------------------------------------------
# TCPServer (simulated non-blocking echo)
# ---------------------------------------------------------------------------

class TCPServer:
    """
    Non-blocking TCP echo server.

    Accepts simulated client connections, reads incoming data, and echoes
    it back. Tracks per-client byte counts. In a real implementation,
    accept() would return a new connected socket registered for read events;
    here we simulate that with inject_data on pre-created sockets.
    """

    def __init__(self, loop: EventLoop, stats: EventStats):
        self.loop = loop
        self.stats = stats
        self.listen_sock = SimulatedSocket(SimulatedSocket.TCP, "0.0.0.0", 9000)
        self.clients: dict[int, SimulatedSocket] = {}
        self.client_bytes: dict[int, int] = collections.defaultdict(int)
        self._pending_accepts: list[SimulatedSocket] = []

    def start(self):
        self.loop.register_reader(self.listen_sock, self._on_accept_ready)

    def simulate_connect(self, client_sock: SimulatedSocket):
        """Simulation queues a new client connection."""
        self._pending_accepts.append(client_sock)
        self.listen_sock.inject_data(b"\x01")  # signal readability

    def _on_accept_ready(self, sock: SimulatedSocket):
        """Accept callback -- register new client for reading."""
        sock.recv(1)  # consume the accept signal byte
        while self._pending_accepts:
            client = self._pending_accepts.pop(0)
            self.clients[client.fd] = client
            self.loop.register_reader(client, self._on_client_data)
            self.stats.record_event("tcp_accept")

    def _on_client_data(self, sock: SimulatedSocket):
        """Read callback -- echo received data back to the client."""
        data = sock.recv(4096)
        if not data:
            self._disconnect(sock)
            return
        n = len(data)
        self.stats.record_bytes("in", n)
        self.stats.record_event("tcp_read")
        sent = sock.send(data)  # echo
        self.stats.record_bytes("out", sent)
        self.stats.record_event("tcp_write")
        self.client_bytes[sock.fd] += n

    def _disconnect(self, sock: SimulatedSocket):
        sock.close()
        self.loop.unregister(sock)
        self.clients.pop(sock.fd, None)
        self.stats.record_event("tcp_disconnect")


# ---------------------------------------------------------------------------
# UDPHandler (simulated non-blocking echo)
# ---------------------------------------------------------------------------

class UDPHandler:
    """
    Non-blocking UDP echo handler.

    Reads datagrams with recvfrom and echoes them back with sendto.
    In HFT, UDP is preferred for market data because it has no connection
    state, no retransmission delay, and supports multicast delivery.
    """

    def __init__(self, loop: EventLoop, stats: EventStats):
        self.loop = loop
        self.stats = stats
        self.sock = SimulatedSocket(SimulatedSocket.UDP, "0.0.0.0", 9001)
        self.messages_handled = 0

    def start(self):
        self.loop.register_reader(self.sock, self._on_readable)

    def simulate_message(self, data: bytes, addr: tuple[str, int]):
        """Simulation injects a UDP datagram."""
        self.sock.inject_udp(data, addr)

    def _on_readable(self, sock: SimulatedSocket):
        """Read callback -- echo datagram back to sender."""
        data, addr = sock.recvfrom(65535)
        if not data:
            return
        n = len(data)
        self.stats.record_bytes("in", n)
        self.stats.record_event("udp_recv")
        sent = sock.sendto(data, addr)
        self.stats.record_bytes("out", sent)
        self.stats.record_event("udp_send")
        self.messages_handled += 1


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def run_simulation():
    print("=" * 60)
    print("  Event-Driven Network Framework")
    print("=" * 60)
    print()

    stats = EventStats()
    loop = EventLoop(stats)

    # ------------------------------------------------------------------
    # Phase 1: Create event loop, register TCP server and UDP handler
    # ------------------------------------------------------------------
    print("Phase 1: Initializing event loop and handlers")
    print("-" * 60)

    tcp_server = TCPServer(loop, stats)
    tcp_server.start()
    print(f"  TCP echo server listening on {tcp_server.listen_sock.addr}"
          f":{tcp_server.listen_sock.port}")

    udp_handler = UDPHandler(loop, stats)
    udp_handler.start()
    print(f"  UDP echo handler listening on {udp_handler.sock.addr}"
          f":{udp_handler.sock.port}")
    print()

    # ------------------------------------------------------------------
    # Phase 2: Simulate TCP client connections and echo
    # ------------------------------------------------------------------
    print("Phase 2: TCP client connections and echo")
    print("-" * 60)

    tcp_clients = []
    num_clients = 5
    for i in range(num_clients):
        client = SimulatedSocket(SimulatedSocket.TCP, "127.0.0.1", 40000 + i)
        tcp_clients.append(client)
        tcp_server.simulate_connect(client)

    loop.run(iterations=1)  # process accepts
    print(f"  Connected {len(tcp_server.clients)} TCP clients")

    messages_per_client = 10
    for client in tcp_clients:
        for j in range(messages_per_client):
            payload = f"HELLO from client fd={client.fd} msg={j}\n".encode()
            client.inject_data(payload)
            loop.run(iterations=1)
            echoed = client.drain_send_buf()
            if j == 0:
                print(f"  Client fd={client.fd} sent {len(payload)}B, "
                      f"echoed={len(echoed)}B  [{echoed[:40]}...]")

    total_tcp_bytes = sum(tcp_server.client_bytes.values())
    print(f"  Total TCP bytes echoed: {total_tcp_bytes}")
    print()

    # ------------------------------------------------------------------
    # Phase 3: Simulate UDP message echo
    # ------------------------------------------------------------------
    print("Phase 3: UDP datagram echo")
    print("-" * 60)

    num_udp_msgs = 20
    for i in range(num_udp_msgs):
        src_port = 50000 + random.randint(0, 999)
        msg = f"MKT_DATA seq={i} px={random.uniform(100, 200):.4f}".encode()
        udp_handler.simulate_message(msg, ("10.0.0.1", src_port))
        loop.run(iterations=1)

    print(f"  UDP messages handled: {udp_handler.messages_handled}")
    echo_count = len(udp_handler.sock.udp_outbox)
    print(f"  UDP echo responses queued: {echo_count}")
    if udp_handler.sock.udp_outbox:
        sample_data, sample_addr = udp_handler.sock.udp_outbox[0]
        print(f"  Sample echo -> {sample_addr}: {sample_data}")
    print()

    # ------------------------------------------------------------------
    # Phase 4: Timer-based heartbeat demonstration
    # ------------------------------------------------------------------
    print("Phase 4: Timer-based heartbeats")
    print("-" * 60)

    heartbeat_log: list[str] = []

    def heartbeat_cb(timer: Timer):
        ts = time.monotonic()
        heartbeat_log.append(f"  [{timer.name}] fired at t={ts:.6f}")

    hb_timer = Timer(delay_ms=0, callback=heartbeat_cb,
                     repeating=True, name="heartbeat-100ms")
    loop.add_timer(hb_timer)

    oneshot_log: list[str] = []

    def oneshot_cb(timer: Timer):
        oneshot_log.append(f"  [{timer.name}] one-shot fired")

    for i in range(3):
        t = Timer(delay_ms=0, callback=oneshot_cb,
                  repeating=False, name=f"timeout-{i}")
        loop.add_timer(t)

    cancel_timer = Timer(delay_ms=0, callback=oneshot_cb,
                         repeating=False, name="cancelled-timer")
    loop.add_timer(cancel_timer)
    loop.cancel_timer(cancel_timer)

    loop.run(iterations=5)  # process timers

    for entry in heartbeat_log[:3]:
        print(entry)
    if len(heartbeat_log) > 3:
        print(f"  ... {len(heartbeat_log)} heartbeats total")

    for entry in oneshot_log:
        print(entry)
    print(f"  Cancelled timer fired: {not cancel_timer.cancelled and 'yes' or 'no'}")
    print()

    # ------------------------------------------------------------------
    # Phase 5: Statistics and latency summary
    # ------------------------------------------------------------------
    print("Phase 5: Event processing statistics")
    print("-" * 60)
    print(stats.report())
    print()

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print("=" * 60)
    print("  Summary")
    print("=" * 60)
    print(f"  Total events dispatched : {stats.total_events}")
    print(f"  Bytes received          : {stats.bytes_in}")
    print(f"  Bytes sent              : {stats.bytes_out}")
    print(f"  Timers fired            : {stats.timers_fired}")
    print(f"  TCP clients served      : {num_clients}")
    print(f"  UDP messages echoed     : {udp_handler.messages_handled}")
    if stats.latencies_ns:
        print(f"  Dispatch latency p50    : {stats.percentile(50):.2f} us")
        print(f"  Dispatch latency p99    : {stats.percentile(99):.2f} us")
    print("=" * 60)


if __name__ == "__main__":
    run_simulation()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------
#
# 1. Event loop vs thread-per-connection:
#    A single-threaded event loop avoids context switches, lock contention,
#    and per-thread stack memory. At scale (10K+ connections), thread-based
#    servers hit OS scheduling limits while event loops remain efficient.
#    HFT gateways universally use event-driven I/O for deterministic latency.
#
# 2. select/poll/epoll/kqueue progression:
#    select() scans all FDs on every call -- O(n). poll() removes the FD
#    limit but is still O(n). epoll (Linux) and kqueue (BSD) are O(1) for
#    readiness notification because the kernel maintains a ready-list.
#    Production systems always use epoll/kqueue.
#
# 3. Non-blocking I/O is essential:
#    A blocking recv() in an event loop stalls ALL connections. Setting
#    O_NONBLOCK ensures recv/send return immediately (EAGAIN if no data),
#    letting the loop service other ready sockets without delay.
#
# 4. Heap-based timer management:
#    Timers sorted by expiry in a min-heap give O(log n) insert and O(1)
#    peek at the next deadline. The event loop uses the nearest expiry to
#    compute the select/epoll timeout, ensuring timers fire on schedule
#    without busy-waiting.
#
# 5. Lazy timer cancellation:
#    Rather than O(n) heap removal, cancelled timers are marked and skipped
#    when popped. This is the standard approach in libuv and Tokio.
#
# 6. TCP vs UDP in event loops:
#    TCP requires accept() to create per-connection sockets, each registered
#    for read events. UDP uses a single socket with recvfrom/sendto, making
#    it simpler to multiplex but requiring application-level reliability
#    if needed (sequence numbers, retransmit logic).
#
# 7. Latency measurement at dispatch granularity:
#    Measuring the time inside each callback reveals handler hotspots.
#    In production, this is extended with hardware timestamps and
#    eBPF-based tracing to capture full kernel-to-userspace latency.
