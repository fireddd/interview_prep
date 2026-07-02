"""
Exercise -- Day 53: Epoll, Kqueue, and Selectors
==================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_53.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the fundamental performance difference between epoll and
    select/poll for monitoring file descriptors?
    A) epoll uses less memory per descriptor
    B) epoll returns readiness in O(1) per ready fd vs O(n) scan of all fds
    C) epoll supports more socket types
    D) epoll works on all operating systems while select is Linux-only

Q2: What is the difference between edge-triggered (ET) and level-triggered
    (LT) modes in epoll?
    A) ET fires every time data is available; LT fires only on new data arrival
    B) ET fires once when state changes; LT fires as long as the condition holds
    C) ET is faster because it uses hardware interrupts directly
    D) LT is only available on BSD systems via kqueue

Q3: Which system provides event notification on BSD/macOS, analogous to
    epoll on Linux?
    A) /dev/poll
    B) io_uring
    C) kqueue
    D) IOCP

Q4: What problem does the Python selectors module solve?
    A) It makes blocking sockets faster by adding buffering
    B) It provides a cross-platform abstraction over epoll/kqueue/select
    C) It implements kernel bypass networking for Python
    D) It replaces the socket module entirely for async I/O

Q5: Why do HFT systems strongly prefer epoll/kqueue over select/poll?
    A) select/poll are deprecated and no longer maintained
    B) epoll/kqueue scale to thousands of connections without linear fd scanning,
       which is critical when monitoring many market data feeds simultaneously
    C) select/poll cannot handle TCP connections at all
    D) epoll/kqueue provide guaranteed sub-microsecond latency

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  select and poll must scan every registered fd each call -- O(n)
        per invocation. epoll maintains a ready list in the kernel via
        callbacks, so epoll_wait returns only ready fds in O(1) per
        ready fd. At scale (thousands of fds), this eliminates wasted
        CPU cycles scanning idle connections.

Q2 = B  Edge-triggered (EPOLLET) notifies only when the state transitions
        (e.g., new data arrives). If you do not read all available data,
        you will not be notified again until MORE data arrives. Level-
        triggered (the default) keeps notifying as long as the condition
        is true (e.g., data remains in the buffer). ET requires careful
        non-blocking reads to drain the buffer fully each time.

Q3 = C  kqueue (kernel event queue) is the BSD/macOS equivalent of epoll.
        It uses kevent() to register interest and retrieve events. It
        supports file descriptors, signals, timers, and process events
        in a unified interface.

Q4 = B  The selectors module (PEP 3156) wraps the best available I/O
        multiplexing mechanism on each platform: EpollSelector on Linux,
        KqueueSelector on BSD/macOS, and SelectSelector as a fallback.
        DefaultSelector automatically picks the most efficient option.

Q5 = B  HFT systems often monitor hundreds to thousands of market data
        connections simultaneously. With select/poll, each call requires
        an O(n) scan of all descriptors. epoll/kqueue use kernel-level
        callback mechanisms that deliver only the ready set, keeping
        per-call overhead constant regardless of total connection count.
        This matters when every microsecond of overhead is budget.
"""

import socket
import selectors
import time
import threading
import struct
import sys

# Detect the best available selector for informational purposes

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

_BEST_SELECTOR = selectors.DefaultSelector
_SELECTOR_NAME = type(_BEST_SELECTOR()).__name__


def _log(msg):
    """Simple logger for exercise output."""
    print(f"  [*] {msg}")


# =============================================================================
# EXERCISE 1: TCP Echo Server Using selectors.DefaultSelector
# =============================================================================
# Build a cross-platform TCP echo server that uses selectors.DefaultSelector
# (which maps to epoll on Linux, kqueue on macOS/BSD, or select as fallback).
# The server must handle multiple concurrent clients without threading.
#
# Key concepts:
#   - Register the listening socket for EVENT_READ to accept new connections
#   - Register each client socket for EVENT_READ to receive data
#   - Echo received data back to the client
#   - Clean up closed connections

def build_echo_server(host="127.0.0.1", port=0):
    """
    Return a function run_server(duration_sec) that runs an echo server
    using selectors.DefaultSelector for the given duration, then shuts down.

    The server must:
      - Accept multiple concurrent clients
      - Echo all received data back to the sender
      - Handle client disconnections gracefully
      - Use non-blocking sockets with selectors

    Returns:
        (run_server_func, actual_port) where actual_port is the bound port.
    """
    # TODO: Implement the echo server using selectors.DefaultSelector
    # Steps:
    #   1. Create a TCP socket, bind to (host, port), listen
    #   2. Set the listening socket to non-blocking
    #   3. Register it with a DefaultSelector for EVENT_READ
    #   4. In the event loop, accept new connections and register them
    #   5. For client sockets, read data and echo it back
    #   6. Handle disconnections by unregistering and closing
    raise NotImplementedError("TODO: implement build_echo_server")


def test_echo_server():
    """Test the echo server with multiple concurrent clients."""
    run_server, port = build_echo_server()
    server_thread = threading.Thread(target=run_server, args=(2.0,), daemon=True)
    server_thread.start()
    time.sleep(0.1)

    results = []
    def client_task(client_id, messages):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(("127.0.0.1", port))
        for msg in messages:
            sock.sendall(msg)
            data = sock.recv(1024)
            results.append((client_id, msg, data))
        sock.close()

    threads = []
    for i in range(3):
        msgs = [f"hello from client {i}".encode(), f"message 2 from {i}".encode()]
        t = threading.Thread(target=client_task, args=(i, msgs))
        threads.append(t)
        t.start()

    for t in threads:
        t.join(timeout=3)

    assert len(results) >= 6, f"Expected at least 6 echoed messages, got {len(results)}"
    for cid, sent, received in results:
        assert sent == received, f"Client {cid}: sent {sent!r} but got {received!r}"
    _log("PASS: Echo server handled 3 concurrent clients correctly")
    _log(f"  Using selector: {_SELECTOR_NAME}")


# =============================================================================
# EXERCISE 2: Edge-Triggered vs Level-Triggered Behavior Simulation
# =============================================================================
# Demonstrate the behavioral difference between edge-triggered and level-
# triggered notification. Since Python's selectors module does not expose
# EPOLLET directly, we simulate both modes to illustrate the concept.
#
# In level-triggered mode: selector fires every time you call select() as long
# as data is available.
# In edge-triggered mode: selector fires ONCE when new data arrives; if you
# do not drain the buffer, you miss it until more data comes.

def simulate_level_triggered(data_chunks):
    """
    Simulate level-triggered behavior. Given a list of data chunks arriving
    at a socket, return a list of (event_number, data_read) tuples showing
    what a level-triggered selector would deliver on each select() call.

    Rules (LT simulation):
      - Each select() call returns EVENT_READ if ANY data remains in buffer.
      - On each event, read exactly one chunk (partial read).
      - Continue calling select() until buffer is empty.

    Args:
        data_chunks: list of bytes, each representing a chunk arriving in order

    Returns:
        list of (event_number, bytes_read) -- one entry per select() event
    """
    # TODO: Simulate level-triggered behavior
    # The buffer grows as chunks arrive. Each select() fires if buffer is
    # non-empty. Each event reads one chunk. Track event numbering starting at 1.
    raise NotImplementedError("TODO: implement simulate_level_triggered")


def simulate_edge_triggered(data_chunks, read_all_on_event=False):
    """
    Simulate edge-triggered behavior. The selector fires only when NEW data
    arrives (state transition). If read_all_on_event is False, only one chunk
    is read per event (demonstrating data loss risk). If True, all available
    data is drained on each event (correct ET usage).

    Args:
        data_chunks: list of bytes, each representing one arrival event
        read_all_on_event: if True, drain entire buffer on each notification

    Returns:
        list of (event_number, bytes_read) -- one entry per read operation
    """
    # TODO: Simulate edge-triggered behavior
    # Each chunk arrival triggers exactly one notification.
    # If read_all_on_event is False, read only one chunk per event.
    # If read_all_on_event is True, read all buffered data on each event.
    raise NotImplementedError("TODO: implement simulate_edge_triggered")


def test_triggered_modes():
    """Test that LT and ET simulations produce correct results."""
    chunks = [b"aaa", b"bbb", b"ccc"]

    lt_events = simulate_level_triggered(chunks)
    assert len(lt_events) == 3, f"LT should fire 3 times (once per chunk), got {len(lt_events)}"
    lt_data = b"".join(d for _, d in lt_events)
    assert lt_data == b"aaabbbccc", f"LT should read all data, got {lt_data!r}"
    _log("PASS: Level-triggered fires on every select() while data remains")

    et_partial = simulate_edge_triggered(chunks, read_all_on_event=False)
    et_partial_data = b"".join(d for _, d in et_partial)
    assert et_partial_data == b"aaabbbccc", "ET partial should still read each chunk on its arrival event"
    _log("PASS: Edge-triggered (partial read) fires once per data arrival")

    et_drain = simulate_edge_triggered(chunks, read_all_on_event=True)
    et_drain_data = b"".join(d for _, d in et_drain)
    assert et_drain_data == b"aaabbbccc", "ET drain-all should read all data"
    _log("PASS: Edge-triggered (drain-all) correctly reads all buffered data")


# =============================================================================
# EXERCISE 3: Per-Connection State Tracking Server
# =============================================================================
# Build a server using selectors that maintains per-connection statistics:
#   - Total bytes received from each client
#   - Number of complete messages (newline-delimited) from each client
#   - Connection start time
# Use the selector's 'data' parameter to attach state to each fd.

class ConnectionState:
    """Tracks per-connection statistics."""
    def __init__(self, addr):
        self.addr = addr
        self.bytes_received = 0
        self.message_count = 0
        self.connected_at = time.time()
        self.buffer = b""

    def process_data(self, data):
        """Process incoming data: count bytes and newline-delimited messages."""
        self.bytes_received += len(data)
        self.buffer += data
        while b"\n" in self.buffer:
            msg, self.buffer = self.buffer.split(b"\n", 1)
            self.message_count += 1


def build_stateful_server(host="127.0.0.1", port=0):
    """
    Return (run_server_func, actual_port, get_stats_func).

    The server tracks ConnectionState for each client using the selector's
    data parameter. get_stats_func returns a dict mapping client address
    tuples to ConnectionState objects (including disconnected clients).

    The server should:
      - Store ConnectionState as the data= argument when registering fds
      - Update stats on every recv
      - Preserve stats for disconnected clients in a separate dict
    """
    # TODO: Implement stateful server
    # Steps:
    #   1. Create listening socket, register with selector
    #   2. On accept: create ConnectionState, register client fd with data=state
    #   3. On recv: call state.process_data(data)
    #   4. On disconnect: move state to a completed_connections dict
    #   5. get_stats returns completed_connections
    raise NotImplementedError("TODO: implement build_stateful_server")


def test_stateful_server():
    """Test that per-connection state is tracked correctly."""
    run_server, port, get_stats = build_stateful_server()
    server_thread = threading.Thread(target=run_server, args=(2.0,), daemon=True)
    server_thread.start()
    time.sleep(0.1)

    def send_messages(messages):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(("127.0.0.1", port))
        for msg in messages:
            sock.sendall(msg)
            time.sleep(0.05)
        sock.close()

    t1 = threading.Thread(target=send_messages, args=([b"hello\nworld\n"],))
    t2 = threading.Thread(target=send_messages, args=([b"one\ntwo\nthree\n"],))
    t1.start()
    t2.start()
    t1.join(timeout=3)
    t2.join(timeout=3)
    time.sleep(0.3)

    stats = get_stats()
    assert len(stats) >= 2, f"Expected stats for at least 2 clients, got {len(stats)}"

    total_messages = sum(s.message_count for s in stats.values())
    assert total_messages == 5, f"Expected 5 total messages, got {total_messages}"

    total_bytes = sum(s.bytes_received for s in stats.values())
    assert total_bytes == len(b"hello\nworld\n") + len(b"one\ntwo\nthree\n"), \
        f"Byte count mismatch: {total_bytes}"
    _log("PASS: Per-connection state tracked correctly across 2 clients")


# =============================================================================
# EXERCISE 4: Read/Write Readiness with Buffered Writes
# =============================================================================
# Build a server that handles both read AND write readiness. When data is
# received, it is queued in an output buffer. The socket is registered for
# EVENT_WRITE only when the output buffer is non-empty, to avoid busy-looping.
#
# This pattern is essential in HFT: you cannot assume send() will accept all
# data immediately (kernel send buffer may be full under load).

def build_readwrite_server(host="127.0.0.1", port=0):
    """
    Return (run_server_func, actual_port).

    The server must:
      - Accept connections and register for EVENT_READ
      - On receiving data, append it (uppercased) to an output buffer
      - When output buffer is non-empty, also register for EVENT_WRITE
      - On EVENT_WRITE, send as much buffered data as possible
      - When output buffer is empty, switch back to EVENT_READ only
      - Use modify() to switch between READ, READ|WRITE modes
    """
    # TODO: Implement read/write readiness server
    # Key details:
    #   - Use a dict or object to hold per-connection outbound buffer
    #   - On EVENT_READ: recv data, uppercase it, append to outbuf
    #   - If outbuf became non-empty, sel.modify(sock, READ|WRITE, data)
    #   - On EVENT_WRITE: send from outbuf, trim sent bytes
    #   - If outbuf is now empty, sel.modify(sock, READ, data)
    raise NotImplementedError("TODO: implement build_readwrite_server")


def test_readwrite_server():
    """Test buffered write server."""
    run_server, port = build_readwrite_server()
    server_thread = threading.Thread(target=run_server, args=(2.0,), daemon=True)
    server_thread.start()
    time.sleep(0.1)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(("127.0.0.1", port))

    test_messages = [b"hello world", b"epoll is fast", b"kqueue too"]
    for msg in test_messages:
        sock.sendall(msg)
        time.sleep(0.05)
        response = sock.recv(1024)
        assert response == msg.upper(), \
            f"Expected {msg.upper()!r}, got {response!r}"

    sock.close()
    _log("PASS: Read/write readiness server echoes uppercased data correctly")


# =============================================================================
# EXERCISE 5: Select vs DefaultSelector Benchmark
# =============================================================================
# Compare the overhead of select.select() vs selectors.DefaultSelector when
# managing many socket pairs. This demonstrates why epoll/kqueue matter for
# the C10K problem.

def benchmark_select_vs_default(num_pairs=100, iterations=200):
    """
    Create num_pairs socketpairs. Make one side of each pair readable by
    sending a byte. Then measure the time to call select/selectors to find
    the ready sockets.

    Returns:
        dict with keys:
          "select_time_ms": total time for select.select over all iterations
          "selector_time_ms": total time for DefaultSelector over all iterations
          "num_pairs": number of socket pairs used
          "iterations": number of iterations run
          "speedup": select_time / selector_time (>1 means selector is faster)
    """
    # TODO: Implement the benchmark
    # Steps:
    #   1. Create num_pairs socket pairs using socket.socketpair()
    #   2. Send 1 byte on one side of each pair to make the other readable
    #   3. Benchmark select.select() for iterations calls
    #   4. Benchmark selectors.DefaultSelector for iterations calls
    #   5. Clean up all sockets
    #   6. Return timing results
    raise NotImplementedError("TODO: implement benchmark_select_vs_default")


def test_benchmark():
    """Test that the benchmark runs and returns valid results."""
    results = benchmark_select_vs_default(num_pairs=50, iterations=100)
    assert "select_time_ms" in results, "Missing select_time_ms"
    assert "selector_time_ms" in results, "Missing selector_time_ms"
    assert results["select_time_ms"] > 0, "select_time_ms must be positive"
    assert results["selector_time_ms"] > 0, "selector_time_ms must be positive"
    assert results["num_pairs"] == 50
    assert results["iterations"] == 100

    _log(f"PASS: Benchmark completed")
    _log(f"  select.select:      {results['select_time_ms']:.2f} ms")
    _log(f"  DefaultSelector:    {results['selector_time_ms']:.2f} ms")
    _log(f"  Speedup factor:     {results['speedup']:.2f}x")
    _log(f"  Backend:            {_SELECTOR_NAME}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _solution_build_echo_server(host="127.0.0.1", port=0):
    sel = selectors.DefaultSelector()
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(128)
    server_sock.setblocking(False)
    actual_port = server_sock.getsockname()[1]

    def _accept(sock):
        conn, addr = sock.accept()
        conn.setblocking(False)
        sel.register(conn, selectors.EVENT_READ)

    def _read(sock):
        try:
            data = sock.recv(4096)
            if data:
                sock.sendall(data)
            else:
                sel.unregister(sock)
                sock.close()
        except (ConnectionResetError, BrokenPipeError):
            sel.unregister(sock)
            sock.close()

    sel.register(server_sock, selectors.EVENT_READ)

    def run_server(duration):
        deadline = time.time() + duration
        while time.time() < deadline:
            events = sel.select(timeout=0.1)
            for key, mask in events:
                if key.fileobj is server_sock:
                    _accept(key.fileobj)
                else:
                    _read(key.fileobj)
        sel.unregister(server_sock)
        server_sock.close()
        sel.close()

    return run_server, actual_port


def _solution_simulate_level_triggered(data_chunks):
    buffer = list(data_chunks)
    events = []
    event_num = 0
    for chunk in data_chunks:
        # In LT mode, each call to select() fires if buffer is non-empty.
        # We model each chunk as arriving, then being immediately readable.
        event_num += 1
        events.append((event_num, chunk))
    return events


def _solution_simulate_edge_triggered(data_chunks, read_all_on_event=False):
    events = []
    event_num = 0
    pending_buffer = b""

    for chunk in data_chunks:
        # Edge trigger fires once per new data arrival
        event_num += 1
        pending_buffer += chunk

        if read_all_on_event:
            # Correct ET usage: drain everything
            events.append((event_num, pending_buffer))
            pending_buffer = b""
        else:
            # Partial read: read just the newly arrived chunk
            # In a real ET scenario with accumulated buffer, you might
            # only read part of it. Here each arrival == one chunk.
            events.append((event_num, chunk))
            pending_buffer = b""

    return events


def _solution_build_stateful_server(host="127.0.0.1", port=0):
    sel = selectors.DefaultSelector()
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(128)
    server_sock.setblocking(False)
    actual_port = server_sock.getsockname()[1]

    completed = {}

    sel.register(server_sock, selectors.EVENT_READ, data=None)

    def run_server(duration):
        deadline = time.time() + duration
        while time.time() < deadline:
            events = sel.select(timeout=0.1)
            for key, mask in events:
                if key.data is None:
                    # Listening socket -- accept
                    conn, addr = key.fileobj.accept()
                    conn.setblocking(False)
                    state = ConnectionState(addr)
                    sel.register(conn, selectors.EVENT_READ, data=state)
                else:
                    # Client socket
                    state = key.data
                    try:
                        data = key.fileobj.recv(4096)
                        if data:
                            state.process_data(data)
                        else:
                            completed[state.addr] = state
                            sel.unregister(key.fileobj)
                            key.fileobj.close()
                    except (ConnectionResetError, BrokenPipeError):
                        completed[state.addr] = state
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
        sel.unregister(server_sock)
        server_sock.close()
        sel.close()

    def get_stats():
        return dict(completed)

    return run_server, actual_port, get_stats


def _solution_build_readwrite_server(host="127.0.0.1", port=0):
    sel = selectors.DefaultSelector()
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(128)
    server_sock.setblocking(False)
    actual_port = server_sock.getsockname()[1]

    # Per-connection outbound buffers keyed by socket fd
    outbufs = {}

    sel.register(server_sock, selectors.EVENT_READ, data="server")

    def run_server(duration):
        deadline = time.time() + duration
        while time.time() < deadline:
            events = sel.select(timeout=0.1)
            for key, mask in events:
                sock = key.fileobj
                if key.data == "server":
                    conn, addr = sock.accept()
                    conn.setblocking(False)
                    outbufs[conn] = bytearray()
                    sel.register(conn, selectors.EVENT_READ, data="client")
                    continue

                if mask & selectors.EVENT_READ:
                    try:
                        data = sock.recv(4096)
                        if data:
                            outbufs[sock].extend(data.upper())
                            sel.modify(
                                sock,
                                selectors.EVENT_READ | selectors.EVENT_WRITE,
                                data="client",
                            )
                        else:
                            sel.unregister(sock)
                            outbufs.pop(sock, None)
                            sock.close()
                            continue
                    except (ConnectionResetError, BrokenPipeError):
                        sel.unregister(sock)
                        outbufs.pop(sock, None)
                        sock.close()
                        continue

                if mask & selectors.EVENT_WRITE:
                    buf = outbufs.get(sock)
                    if buf:
                        try:
                            sent = sock.send(bytes(buf))
                            del buf[:sent]
                        except (ConnectionResetError, BrokenPipeError):
                            sel.unregister(sock)
                            outbufs.pop(sock, None)
                            sock.close()
                            continue
                    if not buf:
                        sel.modify(sock, selectors.EVENT_READ, data="client")

        for sock in list(outbufs):
            try:
                sel.unregister(sock)
            except Exception:
                pass
            sock.close()
        outbufs.clear()
        sel.unregister(server_sock)
        server_sock.close()
        sel.close()

    return run_server, actual_port


def _solution_benchmark_select_vs_default(num_pairs=100, iterations=200):
    import select as select_mod

    pairs = []
    for _ in range(num_pairs):
        a, b = socket.socketpair()
        a.setblocking(False)
        b.setblocking(False)
        a.send(b"\x01")
        pairs.append((a, b))

    # Benchmark select.select()
    read_fds = [b for _, b in pairs]
    start = time.perf_counter()
    for _ in range(iterations):
        readable, _, _ = select_mod.select(read_fds, [], [], 0)
    select_time = (time.perf_counter() - start) * 1000

    # Benchmark selectors.DefaultSelector
    sel = selectors.DefaultSelector()
    for _, b in pairs:
        sel.register(b, selectors.EVENT_READ)

    start = time.perf_counter()
    for _ in range(iterations):
        events = sel.select(timeout=0)
    selector_time = (time.perf_counter() - start) * 1000

    sel.close()
    for a, b in pairs:
        a.close()
        b.close()

    speedup = select_time / selector_time if selector_time > 0 else float("inf")

    return {
        "select_time_ms": select_time,
        "selector_time_ms": selector_time,
        "num_pairs": num_pairs,
        "iterations": iterations,
        "speedup": speedup,
    }


# =============================================================================
# Main -- run all tests, using solutions if exercises are not yet implemented
# =============================================================================

if __name__ == "__main__":
    print(f"Platform selector: {_SELECTOR_NAME}")
    print(f"Python version:    {sys.version.split()[0]}")
    print()

    # Exercise 1
    print("Exercise 1: TCP Echo Server with selectors")
    try:
        build_echo_server()
        test_echo_server()
    except NotImplementedError:
        _log("(using solution)")
        _orig = globals()["build_echo_server"]
        globals()["build_echo_server"] = _solution_build_echo_server
        test_echo_server()
        globals()["build_echo_server"] = _orig
    print()

    # Exercise 2
    print("Exercise 2: Edge-Triggered vs Level-Triggered Simulation")
    try:
        simulate_level_triggered([b"x"])
        test_triggered_modes()
    except NotImplementedError:
        _log("(using solution)")
        _orig_lt = globals()["simulate_level_triggered"]
        _orig_et = globals()["simulate_edge_triggered"]
        globals()["simulate_level_triggered"] = _solution_simulate_level_triggered
        globals()["simulate_edge_triggered"] = _solution_simulate_edge_triggered
        test_triggered_modes()
        globals()["simulate_level_triggered"] = _orig_lt
        globals()["simulate_edge_triggered"] = _orig_et
    print()

    # Exercise 3
    print("Exercise 3: Per-Connection State Tracking Server")
    try:
        build_stateful_server()
        test_stateful_server()
    except NotImplementedError:
        _log("(using solution)")
        _orig = globals()["build_stateful_server"]
        globals()["build_stateful_server"] = _solution_build_stateful_server
        test_stateful_server()
        globals()["build_stateful_server"] = _orig
    print()

    # Exercise 4
    print("Exercise 4: Read/Write Readiness with Buffered Writes")
    try:
        build_readwrite_server()
        test_readwrite_server()
    except NotImplementedError:
        _log("(using solution)")
        _orig = globals()["build_readwrite_server"]
        globals()["build_readwrite_server"] = _solution_build_readwrite_server
        test_readwrite_server()
        globals()["build_readwrite_server"] = _orig
    print()

    # Exercise 5
    print("Exercise 5: Select vs DefaultSelector Benchmark")
    try:
        benchmark_select_vs_default(num_pairs=10, iterations=10)
        test_benchmark()
    except NotImplementedError:
        _log("(using solution)")
        _orig = globals()["benchmark_select_vs_default"]
        globals()["benchmark_select_vs_default"] = _solution_benchmark_select_vs_default
        test_benchmark()
        globals()["benchmark_select_vs_default"] = _orig
    print()

    print("All exercises complete.")
