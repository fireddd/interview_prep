"""
Exercise -- Day 49: TCP Client-Server
=======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_49.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: During the TCP three-way handshake, which socket API call on the client
    side triggers the SYN packet?
    A) socket()
    B) bind()
    C) connect()
    D) send()

Q2: The backlog parameter in listen(backlog) controls:
    A) The maximum number of bytes the kernel will buffer per connection
    B) The maximum number of connections that can be simultaneously established
    C) The maximum length of the queue for pending (not yet accepted) connections
    D) The maximum number of threads the server can spawn

Q3: In an HFT system, recv(4096) returns 200 bytes even though the sender
    sent 4096 bytes in a single send() call. What explains this?
    A) The kernel detected corruption and truncated the message
    B) TCP is a byte-stream protocol; recv() may return any available
       portion of the stream, not necessarily a complete application message
    C) The MTU was 200 bytes
    D) The socket buffer was set to 200 bytes via SO_RCVBUF

Q4: An HFT market data handler sets TCP_NODELAY on its sockets. What does
    this accomplish and why is it critical?
    A) It disables the receive buffer, forcing immediate delivery to userspace
    B) It disables Nagle's algorithm, preventing the kernel from coalescing
       small writes into fewer TCP segments -- reducing latency for small,
       time-sensitive messages
    C) It enables zero-copy transmission by bypassing the kernel send buffer
    D) It forces the kernel to send RST instead of FIN on close, avoiding
       TIME_WAIT

Q5: A TCP server binds to port 9000, but on restart it gets
    "Address already in use" (EADDRINUSE). The recommended fix is:
    A) Use a different port each time the server restarts
    B) Set SO_REUSEADDR before bind() to allow binding to an address in
       TIME_WAIT state
    C) Call close() twice to force immediate socket cleanup
    D) Set SO_LINGER with a zero timeout to skip TIME_WAIT

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  connect() initiates the three-way handshake. The kernel sends SYN,
        waits for SYN-ACK, sends ACK, and connect() returns once the
        connection is established (or times out).

Q2 = C  The backlog is the kernel's queue length for connections that have
        completed the three-way handshake but have not yet been returned
        by accept(). If this queue is full, new SYNs may be dropped -- a
        concern for HFT servers handling bursts of connections.

Q3 = B  TCP provides a byte stream, not message boundaries. A single send()
        of 4096 bytes may arrive as multiple recv() calls returning partial
        data. Applications must implement their own framing (e.g., length
        prefixes) to reconstruct messages. This is one of the most common
        TCP programming bugs.

Q4 = B  Nagle's algorithm (RFC 896) delays small segments to coalesce them,
        adding up to ~200ms of latency. For HFT, where every microsecond
        matters, TCP_NODELAY is mandatory on order-entry and market data
        connections to ensure immediate segment transmission.

Q5 = B  When a TCP connection closes, the socket enters TIME_WAIT for ~2x MSL
        (typically 60s). SO_REUSEADDR lets a new socket bind to the same
        address even while old sockets are in TIME_WAIT. This is standard
        practice for any server that needs fast restarts. SO_LINGER with
        zero timeout (option D) sends RST and avoids TIME_WAIT but is
        generally not recommended as it can cause data loss.
"""

import socket
import struct
import threading
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Simple TCP Echo Server
# =============================================================================
# Build a TCP echo server that:
#   - Binds to ("127.0.0.1", port)
#   - Listens for one client connection
#   - Reads data in a loop, echoes each chunk back to the client
#   - Stops when the client closes the connection (recv returns b"")
#   - Closes both the client socket and the listening socket
#
# Also implement the client function that connects, sends a message,
# receives the echo, and returns it.

def echo_server(port):
    """
    Run a single-client TCP echo server on 127.0.0.1:port.

    The server should:
      1. Create a TCP socket and set SO_REUSEADDR
      2. Bind to ("127.0.0.1", port)
      3. Listen with a backlog of 1
      4. Accept one connection
      5. Loop: recv up to 4096 bytes, sendall back, until recv returns b""
      6. Close both sockets
    """
    # TODO: Implement the echo server
    pass


def echo_client(port, message):
    """
    Connect to the echo server, send message, receive the echo, return it.

    Args:
        port: server port
        message: bytes to send

    Returns:
        bytes: the echoed data
    """
    # TODO: Implement the echo client
    pass


def test_exercise_1():
    port = 44001
    server_ready = threading.Event()

    def _run_server():
        # Patch: signal readiness after listen
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        server_ready.set()
        conn, addr = srv.accept()
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=_run_server, daemon=True)
    t.start()
    server_ready.wait(timeout=2)

    result = echo_client(port, b"Hello, HFT world!")
    assert result == b"Hello, HFT world!", f"Expected b'Hello, HFT world!', got {result}"

    t.join(timeout=2)
    print("[PASS] Exercise 1: TCP echo server/client")


# =============================================================================
# EXERCISE 2: Handle Partial recv -- recv_exactly
# =============================================================================
# TCP is a byte stream. recv(n) can return fewer than n bytes. Implement
# a function that keeps calling recv() until exactly n bytes are collected.
# If the connection closes before n bytes arrive, raise ConnectionError.

def recv_exactly(sock, n):
    """
    Receive exactly n bytes from sock, looping as needed.

    Args:
        sock: connected TCP socket
        n: exact number of bytes to receive

    Returns:
        bytes: exactly n bytes

    Raises:
        ConnectionError: if the peer closes before n bytes are received
    """
    # TODO: Implement recv_exactly
    # Hint: Accumulate chunks in a bytearray or list, track remaining bytes.
    pass


def test_exercise_2():
    port = 44002
    server_ready = threading.Event()
    total_data = b"A" * 100 + b"B" * 100 + b"C" * 56  # 256 bytes total

    def _fragmented_sender():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        server_ready.set()
        conn, _ = srv.accept()
        # Send in small fragments to simulate partial delivery
        offset = 0
        chunk_size = 17  # deliberately odd size to stress partial handling
        while offset < len(total_data):
            end = min(offset + chunk_size, len(total_data))
            conn.sendall(total_data[offset:end])
            offset = end
            time.sleep(0.005)  # small delay between fragments
        conn.close()
        srv.close()

    t = threading.Thread(target=_fragmented_sender, daemon=True)
    t.start()
    server_ready.wait(timeout=2)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))

    result = recv_exactly(client, 256)
    assert result == total_data, f"Expected {len(total_data)} bytes, got {len(result)}"
    assert len(result) == 256

    # Verify ConnectionError on short read
    try:
        recv_exactly(client, 1)
        assert False, "Should have raised ConnectionError"
    except ConnectionError:
        pass

    client.close()
    t.join(timeout=2)
    print("[PASS] Exercise 2: recv_exactly handles partial recv")


# =============================================================================
# EXERCISE 3: Length-Prefixed Message Framing
# =============================================================================
# TCP has no message boundaries. A common framing protocol is:
#   [4-byte big-endian length][payload of that length]
#
# Implement send_message and recv_message using this framing. This is the
# standard approach in HFT for framing order/execution messages over TCP.

def send_message(sock, data):
    """
    Send a length-prefixed message.

    Wire format: [4 bytes: big-endian uint32 length of data][data]

    Args:
        sock: connected TCP socket
        data: bytes payload to send
    """
    # TODO: Pack len(data) as a 4-byte big-endian unsigned int
    # TODO: sendall the header followed by the data
    pass


def recv_message(sock):
    """
    Receive a length-prefixed message.

    Returns:
        bytes: the payload (without the length header)

    Raises:
        ConnectionError: if the connection closes mid-message
    """
    # TODO: recv_exactly 4 bytes for the length header
    # TODO: Unpack the length as big-endian uint32
    # TODO: recv_exactly that many bytes for the payload
    # TODO: Return the payload
    pass


def test_exercise_3():
    port = 44003
    server_ready = threading.Event()
    messages = [
        b"AAPL BUY 100 @ 185.50",
        b"MSFT SELL 200 @ 420.00",
        b"",  # empty message -- edge case
        b"X" * 10000,  # large message
    ]
    received = []

    def _framing_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        server_ready.set()
        conn, _ = srv.accept()
        try:
            for _ in messages:
                msg = recv_message(conn)
                received.append(msg)
        except ConnectionError:
            pass
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=_framing_server, daemon=True)
    t.start()
    server_ready.wait(timeout=2)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    for msg in messages:
        send_message(client, msg)
    client.close()

    t.join(timeout=3)
    assert received == messages, f"Framing mismatch: got {len(received)} messages"
    print("[PASS] Exercise 3: Length-prefixed message framing")


# =============================================================================
# EXERCISE 4: Graceful Shutdown with shutdown(SHUT_WR)
# =============================================================================
# Implement a protocol where the client:
#   1. Sends all its data
#   2. Calls shutdown(socket.SHUT_WR) to signal "I'm done sending"
#   3. Continues to recv() any remaining data from the server until EOF
#
# The server:
#   1. Reads all client data until recv returns b"" (client did SHUT_WR)
#   2. Sends a response back
#   3. Closes the connection
#
# This is critical for protocols where both sides need to finish sending
# before the connection is torn down (e.g., flushing buffered market data).

def graceful_client(port, data_to_send):
    """
    Send data, perform graceful half-close, then drain server response.

    Steps:
      1. Connect to ("127.0.0.1", port)
      2. sendall(data_to_send)
      3. shutdown(socket.SHUT_WR)  -- half-close: no more sending
      4. Loop recv(4096) until b"" to collect the server's response
      5. Close the socket
      6. Return the collected server response

    Args:
        port: server port
        data_to_send: bytes to send before half-close

    Returns:
        bytes: all data received from the server after half-close
    """
    # TODO: Implement graceful client with half-close
    pass


def graceful_server(port, ready_event, response_data):
    """
    Accept one client, read until EOF, then send response_data back.

    Steps:
      1. Create, bind, listen on ("127.0.0.1", port) with SO_REUSEADDR
      2. Signal ready_event
      3. Accept one connection
      4. Loop recv(4096) until b"" (client half-closed)
      5. sendall(response_data)
      6. Close connection and listening socket
      7. Return all data received from the client

    Returns:
        bytes: all data received from client before their half-close
    """
    # TODO: Implement graceful server
    pass


def test_exercise_4():
    port = 44004
    ready = threading.Event()
    client_payload = b"REQUEST: GET_POSITIONS"
    server_response = b"POSITIONS: AAPL=1000,MSFT=500,GOOG=200"
    server_received = [None]

    def _run_server():
        server_received[0] = graceful_server(port, ready, server_response)

    t = threading.Thread(target=_run_server, daemon=True)
    t.start()
    ready.wait(timeout=2)

    client_result = graceful_client(port, client_payload)
    t.join(timeout=3)

    assert server_received[0] == client_payload, (
        f"Server should have received {client_payload!r}, got {server_received[0]!r}"
    )
    assert client_result == server_response, (
        f"Client should have received {server_response!r}, got {client_result!r}"
    )
    print("[PASS] Exercise 4: Graceful shutdown with SHUT_WR")


# =============================================================================
# EXERCISE 5: Multi-Client TCP Server Using Threading
# =============================================================================
# Build a TCP server that handles multiple simultaneous clients. Each client
# connection is handled in its own thread. The server should:
#   - Use length-prefixed framing (reuse send_message / recv_message)
#   - Echo each received message back with a "ECHO:" prefix
#   - Track total messages processed (thread-safe counter)
#   - Stop accepting new connections when a stop_event is set

class MultiClientServer:
    """
    A threaded TCP server that handles multiple clients concurrently.

    Each client communicates using length-prefixed messages.
    The server echoes each message back with b"ECHO:" prepended.
    """

    def __init__(self, port):
        self.port = port
        self.message_count = 0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server_sock = None

    def _handle_client(self, conn, addr):
        """
        Handle a single client connection in its own thread.

        Loop:
          - recv_message() to get a message
          - Prepend b"ECHO:" and send_message() back
          - Increment self.message_count (use self._lock for thread safety)
          - Stop on ConnectionError (client disconnected)
        """
        # TODO: Implement client handler
        pass

    def start(self, ready_event):
        """
        Start the server. Call ready_event.set() once listening.

        Loop accepting connections until self._stop_event is set.
        For each accepted connection, spawn a daemon thread running
        self._handle_client.

        Hint: set a timeout on the server socket so accept() does not
        block forever -- check self._stop_event periodically.
        """
        # TODO: Implement server main loop
        pass

    def stop(self):
        """Signal the server to stop accepting new connections."""
        self._stop_event.set()


def test_exercise_5():
    port = 44005
    server = MultiClientServer(port)
    ready = threading.Event()

    server_thread = threading.Thread(target=server.start, args=(ready,), daemon=True)
    server_thread.start()
    ready.wait(timeout=2)

    def _client_session(client_id, messages):
        """Send messages, collect echoes, return them."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(("127.0.0.1", port))
        results = []
        for msg in messages:
            send_message(sock, msg)
            reply = recv_message(sock)
            results.append(reply)
        sock.close()
        return results

    # Run 3 clients concurrently
    results = [None, None, None]
    client_messages = [
        [b"AAPL BUY 100", b"MSFT SELL 50"],
        [b"GOOG BUY 200"],
        [b"TSLA SELL 75", b"NVDA BUY 300", b"META SELL 150"],
    ]

    threads = []
    for i in range(3):
        def _run(idx=i):
            results[idx] = _client_session(idx, client_messages[idx])
        t = threading.Thread(target=_run)
        threads.append(t)
        t.start()

    for t in threads:
        t.join(timeout=5)

    # Verify echoes
    for i, msgs in enumerate(client_messages):
        expected = [b"ECHO:" + m for m in msgs]
        assert results[i] == expected, (
            f"Client {i}: expected {expected}, got {results[i]}"
        )

    # Verify total message count
    total_expected = sum(len(m) for m in client_messages)
    assert server.message_count == total_expected, (
        f"Expected {total_expected} total messages, got {server.message_count}"
    )

    server.stop()
    server_thread.join(timeout=3)
    print("[PASS] Exercise 5: Multi-client threaded TCP server")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_echo_server(port):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    conn, addr = srv.accept()
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                break
            conn.sendall(data)
    finally:
        conn.close()
        srv.close()


def solution_echo_client(port, message):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(("127.0.0.1", port))
    sock.sendall(message)
    sock.shutdown(socket.SHUT_WR)
    chunks = []
    while True:
        data = sock.recv(4096)
        if not data:
            break
        chunks.append(data)
    sock.close()
    return b"".join(chunks)


def solution_recv_exactly(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError(
                f"Connection closed after {len(buf)} bytes, expected {n}"
            )
        buf.extend(chunk)
    return bytes(buf)


def solution_send_message(sock, data):
    header = struct.pack("!I", len(data))
    sock.sendall(header + data)


def solution_recv_message(sock):
    header = solution_recv_exactly(sock, 4)
    length = struct.unpack("!I", header)[0]
    if length == 0:
        return b""
    return solution_recv_exactly(sock, length)


def solution_graceful_client(port, data_to_send):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(("127.0.0.1", port))
    sock.sendall(data_to_send)
    sock.shutdown(socket.SHUT_WR)
    chunks = []
    while True:
        data = sock.recv(4096)
        if not data:
            break
        chunks.append(data)
    sock.close()
    return b"".join(chunks)


def solution_graceful_server(port, ready_event, response_data):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    ready_event.set()
    conn, _ = srv.accept()
    chunks = []
    while True:
        data = conn.recv(4096)
        if not data:
            break
        chunks.append(data)
    received = b"".join(chunks)
    conn.sendall(response_data)
    conn.close()
    srv.close()
    return received


class SolutionMultiClientServer:
    def __init__(self, port):
        self.port = port
        self.message_count = 0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server_sock = None

    def _handle_client(self, conn, addr):
        try:
            while True:
                msg = solution_recv_message(conn)
                reply = b"ECHO:" + msg
                solution_send_message(conn, reply)
                with self._lock:
                    self.message_count += 1
        except (ConnectionError, struct.error, OSError):
            pass
        finally:
            conn.close()

    def start(self, ready_event):
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind(("127.0.0.1", self.port))
        self._server_sock.listen(8)
        self._server_sock.settimeout(0.5)
        ready_event.set()
        while not self._stop_event.is_set():
            try:
                conn, addr = self._server_sock.accept()
                t = threading.Thread(
                    target=self._handle_client, args=(conn, addr), daemon=True
                )
                t.start()
            except socket.timeout:
                continue
        self._server_sock.close()

    def stop(self):
        self._stop_event.set()


# =============================================================================
# RUN ALL TESTS
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 49: TCP Client-Server Exercises")
    print("=" * 60)
    print()

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print()
    print("=" * 60)
    print("All exercises passed!")
    print("=" * 60)
