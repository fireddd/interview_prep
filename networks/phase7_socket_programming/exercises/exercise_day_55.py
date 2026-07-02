"""
Exercise -- Day 55: Advanced Sockets
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_55.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In HFT systems, why are AF_UNIX (Unix domain) sockets preferred over
    TCP loopback (127.0.0.1) for inter-process communication on the same host?
    A) Unix sockets support larger payload sizes
    B) Unix sockets bypass the TCP/IP stack (no routing, checksums, or
       protocol overhead), yielding lower latency and higher throughput
    C) Unix sockets encrypt data automatically, improving security
    D) Unix sockets use UDP internally, which is faster than TCP

Q2: What does socketpair() return, and what is its primary use case?
    A) Two unconnected sockets that must call connect() before use
    B) A pair of pre-connected sockets suitable for bidirectional IPC,
       commonly used between parent and child processes
    C) A socket and a file descriptor for shared memory access
    D) Two sockets bound to consecutive port numbers on localhost

Q3: What is SCM_RIGHTS used for in sendmsg/recvmsg ancillary data?
    A) Setting file permissions on the socket file
    B) Passing open file descriptors from one process to another
       over a Unix domain socket
    C) Granting root privileges to the receiving process
    D) Encrypting the payload with access-control credentials

Q4: What distinguishes SOCK_SEQPACKET from SOCK_STREAM and SOCK_DGRAM?
    A) SOCK_SEQPACKET is connectionless like SOCK_DGRAM but reliable
    B) SOCK_SEQPACKET provides connection-oriented, reliable, message-
       boundary-preserving delivery (combines STREAM reliability with
       DGRAM message boundaries)
    C) SOCK_SEQPACKET only works with TCP/IP, not Unix sockets
    D) SOCK_SEQPACKET is an alias for SOCK_RAW

Q5: On Linux, what is the abstract socket namespace for AF_UNIX?
    A) A namespace where socket paths must start with "/" (absolute paths)
    B) A namespace where the socket address starts with a null byte ('\0'),
       existing only in memory with no filesystem entry, avoiding cleanup
       issues with stale socket files
    C) A DNS-based naming system for Unix sockets
    D) A namespace that maps Unix sockets to TCP port numbers

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Unix domain sockets skip the full TCP/IP stack: no IP routing
        decisions, no TCP checksum computation, no protocol header
        marshalling. The kernel transfers data via memory copies between
        socket buffers. In HFT, this can save 2-10 microseconds per
        message compared to TCP loopback.

Q2 = B  socketpair() creates two already-connected sockets. Each end can
        both send and receive, making it ideal for bidirectional IPC.
        Commonly used with fork() -- the parent uses one end, the child
        uses the other.

Q3 = B  SCM_RIGHTS is an ancillary message type that allows passing open
        file descriptors over a Unix socket. The kernel translates the
        sender's fd numbers into valid fd numbers in the receiver's
        process. This is used in process managers, container runtimes,
        and multi-process servers (e.g., passing a listening socket fd
        from a master process to workers).

Q4 = B  SOCK_SEQPACKET combines the reliability and connection semantics
        of SOCK_STREAM with the message-boundary preservation of
        SOCK_DGRAM. Each send() corresponds to exactly one recv() with
        the complete message. This is valuable in IPC where fixed-size
        messages must not be coalesced or fragmented.

Q5 = B  Abstract sockets (Linux-specific) live in kernel memory only.
        Their address begins with a null byte (e.g., b'\0my_socket').
        They vanish automatically when all references close, avoiding
        the need to unlink() stale socket files -- useful in HFT systems
        where clean shutdown is not always guaranteed.
"""

import socket
import os
import struct
import threading
import time
import sys
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Unix Domain Socket Server/Client for Local IPC
# =============================================================================
# Create a Unix domain socket server that listens for connections and echoes
# messages back with a timestamp prefix. The client sends a message and
# receives the echoed response. This pattern is the foundation of IPC in
# HFT systems where market data and order routing processes communicate
# on the same host.

SOCKET_PATH = "/tmp/exercise_day55_uds.sock"

def exercise_1_server(ready_event, message_count=3):
    """
    Unix domain socket echo server.

    - Create an AF_UNIX, SOCK_STREAM socket
    - Bind to SOCKET_PATH (remove stale file first)
    - Listen and accept one connection
    - For each received message, echo it back prefixed with the
      current time as an integer nanosecond timestamp: "<timestamp>:<message>"
    - Close everything when message_count messages have been echoed

    Args:
        ready_event: threading.Event to signal when server is listening
        message_count: number of messages to echo before shutting down
    """
    # TODO: Create AF_UNIX SOCK_STREAM socket
    # TODO: Remove SOCKET_PATH if it already exists, then bind
    # TODO: Listen and signal ready_event
    # TODO: Accept a connection
    # TODO: Loop message_count times: recv up to 1024 bytes, prepend
    #       timestamp, send back
    # TODO: Close connection and socket, remove socket file
    pass


def exercise_1_client(messages):
    """
    Unix domain socket client.

    - Connect to SOCKET_PATH
    - For each message in messages, send it and receive the echoed response
    - Return a list of (sent, received) tuples

    Args:
        messages: list of str messages to send

    Returns:
        list of (str, str) tuples: (original_message, server_response)
    """
    # TODO: Create AF_UNIX SOCK_STREAM socket
    # TODO: Connect to SOCKET_PATH
    # TODO: For each message: send encoded, recv response, decode
    # TODO: Return list of (sent, received) tuples
    pass


# =============================================================================
# EXERCISE 2: socketpair() Bidirectional IPC
# =============================================================================
# Use socketpair() to create a pre-connected pair of sockets. Simulate
# parent/child communication using threads. The "parent" sends a request,
# the "child" processes it and sends a response. This avoids the overhead
# of bind/listen/accept.

def exercise_2(requests):
    """
    Use socketpair() for bidirectional IPC between two threads.

    - Create a socketpair (AF_UNIX, SOCK_STREAM)
    - Spawn a "child" thread that:
        - Reads each request from its end of the pair
        - Reverses the string
        - Sends the reversed string back
        - Stops when it receives "QUIT"
    - The "parent" (this function) sends each request from the requests list,
      collects responses, then sends "QUIT"
    - Return the list of (request, response) tuples

    Args:
        requests: list of str messages to send

    Returns:
        list of (str, str) tuples: (original, reversed_response)
    """
    # TODO: Create socketpair
    # TODO: Define child_worker function that reads, reverses, responds
    # TODO: Start child thread with child's socket end
    # TODO: Parent sends each request, collects response
    # TODO: Send "QUIT", join thread, close sockets
    # TODO: Return results
    pass


# =============================================================================
# EXERCISE 3: sendmsg/recvmsg with Ancillary Data
# =============================================================================
# Demonstrate sendmsg/recvmsg by passing structured metadata alongside
# a payload over a Unix socket. The ancillary data carries a sender ID
# and a sequence number packed as two 32-bit unsigned integers using
# socket.SOL_SOCKET and a custom cmsg type.
#
# Note: On platforms where socket-level ancillary data types are restricted,
# we encode metadata into the payload itself using a framing protocol:
#   [4 bytes: sender_id][4 bytes: seq_num][payload bytes]
# This simulates what sendmsg ancillary data achieves, in a portable way.

def exercise_3_send(sock, payload, sender_id, seq_num):
    """
    Send a message with metadata through the socket.

    Frame format (big-endian):
        [4 bytes: sender_id (uint32)][4 bytes: seq_num (uint32)][payload]

    Args:
        sock: connected socket
        payload: bytes to send
        sender_id: integer sender identifier
        seq_num: integer sequence number
    """
    # TODO: Pack sender_id and seq_num as big-endian uint32 using struct
    # TODO: Concatenate header + payload
    # TODO: Send the framed message via sock.sendall()
    pass


def exercise_3_recv(sock, bufsize=4096):
    """
    Receive a message and extract metadata from the frame header.

    Args:
        sock: connected socket
        bufsize: max receive buffer size

    Returns:
        tuple: (payload: bytes, sender_id: int, seq_num: int)
    """
    # TODO: Receive data from socket
    # TODO: Unpack the first 8 bytes as two big-endian uint32 values
    # TODO: The remainder is the payload
    # TODO: Return (payload, sender_id, seq_num)
    pass


# =============================================================================
# EXERCISE 4: Unix Socket vs TCP Loopback Latency Benchmark
# =============================================================================
# Measure round-trip latency for Unix domain sockets vs TCP loopback.
# Send a fixed number of small messages and measure the average RTT.
# This quantifies the TCP/IP stack overhead that HFT systems avoid
# by using Unix sockets.

TCP_BENCH_PORT = 0  # Use port 0 for OS-assigned ephemeral port

def exercise_4(num_messages=1000, message_size=64):
    """
    Benchmark Unix socket vs TCP loopback round-trip latency.

    For each transport (unix, tcp):
        - Start a server thread that echoes each received message back
        - Client sends num_messages of message_size bytes
        - Measure total round-trip time with time.perf_counter_ns()
        - Compute average RTT in nanoseconds

    Returns:
        dict: {
            "unix_avg_rtt_ns": float,
            "tcp_avg_rtt_ns": float,
            "tcp_overhead_ns": float,    # tcp - unix
            "tcp_overhead_pct": float    # ((tcp - unix) / unix) * 100
        }
    """
    # TODO: Implement _bench_unix(num_messages, message_size) helper
    #       that creates AF_UNIX server/client, measures RTT
    # TODO: Implement _bench_tcp(num_messages, message_size) helper
    #       that creates TCP loopback server/client, measures RTT
    # TODO: Run both benchmarks
    # TODO: Calculate overhead and return results dict
    pass


# =============================================================================
# EXERCISE 5: IPC Protocol with Message Types
# =============================================================================
# Implement a simple binary IPC protocol over Unix sockets with three
# message types: REQUEST, RESPONSE, and HEARTBEAT.
#
# Wire format (big-endian):
#   [1 byte: msg_type][4 bytes: payload_length][payload_length bytes: payload]
#
# Message types:
#   REQUEST   = 0x01
#   RESPONSE  = 0x02
#   HEARTBEAT = 0x03

MSG_REQUEST   = 0x01
MSG_RESPONSE  = 0x02
MSG_HEARTBEAT = 0x03

MSG_TYPE_NAMES = {
    MSG_REQUEST: "REQUEST",
    MSG_RESPONSE: "RESPONSE",
    MSG_HEARTBEAT: "HEARTBEAT",
}

def exercise_5_encode(msg_type, payload=b""):
    """
    Encode a message into the wire format.

    Wire format: [1 byte type][4 bytes length (big-endian)][payload]

    Args:
        msg_type: one of MSG_REQUEST, MSG_RESPONSE, MSG_HEARTBEAT
        payload: bytes payload (can be empty for HEARTBEAT)

    Returns:
        bytes: the encoded message
    """
    # TODO: Pack msg_type as unsigned byte (B) and len(payload) as
    #       big-endian unsigned int (>I)
    # TODO: Concatenate header + payload
    pass


def exercise_5_decode(data):
    """
    Decode a message from wire format.

    Args:
        data: bytes in wire format

    Returns:
        tuple: (msg_type: int, payload: bytes)

    Raises:
        ValueError: if data is too short or payload length mismatches
    """
    # TODO: Validate minimum header size (5 bytes)
    # TODO: Unpack msg_type and payload_length from header
    # TODO: Validate total length matches header + payload_length
    # TODO: Return (msg_type, payload)
    pass


def exercise_5_server(ready_event, socket_path, num_cycles=3):
    """
    IPC protocol server over Unix sockets.

    For each cycle:
        - Wait for a REQUEST message
        - Process the payload (convert to uppercase)
        - Send a RESPONSE with the processed payload
        - Send a HEARTBEAT after each response

    Args:
        ready_event: threading.Event to signal when listening
        socket_path: path for the Unix socket
        num_cycles: number of request/response cycles
    """
    # TODO: Create AF_UNIX SOCK_STREAM socket
    # TODO: Bind, listen, signal ready
    # TODO: Accept connection
    # TODO: For each cycle: recv REQUEST, send RESPONSE (uppercased payload),
    #       send HEARTBEAT
    # TODO: Clean up
    pass


def exercise_5_client(socket_path, messages):
    """
    IPC protocol client over Unix sockets.

    For each message:
        - Encode and send a REQUEST
        - Receive and decode the RESPONSE
        - Receive and decode the HEARTBEAT

    Args:
        socket_path: path for the Unix socket
        messages: list of str messages to send as requests

    Returns:
        list of dicts: [{"request": str, "response": str,
                         "heartbeat_received": bool}, ...]
    """
    # TODO: Connect to socket_path
    # TODO: For each message: send REQUEST, recv RESPONSE, recv HEARTBEAT
    # TODO: Return list of result dicts
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_server(ready_event, message_count=3):
    """Unix domain socket echo server."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if os.path.exists(SOCKET_PATH):
            os.unlink(SOCKET_PATH)
        server.bind(SOCKET_PATH)
        server.listen(1)
        ready_event.set()

        conn, _ = server.accept()
        try:
            for _ in range(message_count):
                data = conn.recv(1024)
                if not data:
                    break
                timestamp = time.perf_counter_ns()
                response = f"{timestamp}:{data.decode()}"
                conn.sendall(response.encode())
        finally:
            conn.close()
    finally:
        server.close()
        if os.path.exists(SOCKET_PATH):
            os.unlink(SOCKET_PATH)


def solution_1_client(messages):
    """Unix domain socket client."""
    results = []
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.connect(SOCKET_PATH)
        for msg in messages:
            client.sendall(msg.encode())
            response = client.recv(1024).decode()
            results.append((msg, response))
    finally:
        client.close()
    return results


def solution_2(requests):
    """socketpair() bidirectional IPC."""
    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    def child_worker(sock):
        try:
            while True:
                data = sock.recv(1024).decode()
                if data == "QUIT":
                    break
                sock.sendall(data[::-1].encode())
        finally:
            sock.close()

    child_thread = threading.Thread(target=child_worker, args=(child_sock,))
    child_thread.start()

    results = []
    try:
        for req in requests:
            parent_sock.sendall(req.encode())
            resp = parent_sock.recv(1024).decode()
            results.append((req, resp))
        parent_sock.sendall(b"QUIT")
    finally:
        parent_sock.close()

    child_thread.join()
    return results


def solution_3_send(sock, payload, sender_id, seq_num):
    """Send message with metadata header."""
    header = struct.pack(">II", sender_id, seq_num)
    sock.sendall(header + payload)


def solution_3_recv(sock, bufsize=4096):
    """Receive message and extract metadata."""
    data = sock.recv(bufsize)
    if len(data) < 8:
        raise ValueError("Received data too short for header")
    sender_id, seq_num = struct.unpack(">II", data[:8])
    payload = data[8:]
    return (payload, sender_id, seq_num)


def solution_4(num_messages=1000, message_size=64):
    """Benchmark Unix socket vs TCP loopback."""
    test_data = b"X" * message_size

    def echo_handler(conn):
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        finally:
            conn.close()

    # -- Unix socket benchmark --
    uds_path = "/tmp/exercise_day55_bench.sock"
    if os.path.exists(uds_path):
        os.unlink(uds_path)

    uds_server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    uds_server.bind(uds_path)
    uds_server.listen(1)

    ready = threading.Event()

    def uds_accept():
        conn, _ = uds_server.accept()
        ready.set()
        echo_handler(conn)

    t = threading.Thread(target=uds_accept)
    t.start()

    uds_client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    uds_client.connect(uds_path)
    ready.wait()

    start = time.perf_counter_ns()
    for _ in range(num_messages):
        uds_client.sendall(test_data)
        resp = uds_client.recv(4096)
    unix_total = time.perf_counter_ns() - start

    uds_client.close()
    t.join()
    uds_server.close()
    os.unlink(uds_path)

    # -- TCP loopback benchmark --
    tcp_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_server.bind(("127.0.0.1", 0))
    tcp_port = tcp_server.getsockname()[1]
    tcp_server.listen(1)

    ready2 = threading.Event()

    def tcp_accept():
        conn, _ = tcp_server.accept()
        ready2.set()
        echo_handler(conn)

    t2 = threading.Thread(target=tcp_accept)
    t2.start()

    tcp_client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    tcp_client.connect(("127.0.0.1", tcp_port))
    ready2.wait()

    start = time.perf_counter_ns()
    for _ in range(num_messages):
        tcp_client.sendall(test_data)
        resp = tcp_client.recv(4096)
    tcp_total = time.perf_counter_ns() - start

    tcp_client.close()
    t2.join()
    tcp_server.close()

    unix_avg = unix_total / num_messages
    tcp_avg = tcp_total / num_messages
    overhead_ns = tcp_avg - unix_avg
    overhead_pct = (overhead_ns / unix_avg) * 100 if unix_avg > 0 else 0.0

    return {
        "unix_avg_rtt_ns": unix_avg,
        "tcp_avg_rtt_ns": tcp_avg,
        "tcp_overhead_ns": overhead_ns,
        "tcp_overhead_pct": overhead_pct,
    }


def solution_5_encode(msg_type, payload=b""):
    """Encode a message into wire format."""
    header = struct.pack(">BI", msg_type, len(payload))
    return header + payload


def solution_5_decode(data):
    """Decode a message from wire format."""
    if len(data) < 5:
        raise ValueError(f"Data too short: {len(data)} bytes, need at least 5")
    msg_type, payload_len = struct.unpack(">BI", data[:5])
    if len(data) != 5 + payload_len:
        raise ValueError(
            f"Length mismatch: header says {payload_len} payload bytes, "
            f"but got {len(data) - 5}"
        )
    return (msg_type, data[5:])


def solution_5_server(ready_event, socket_path, num_cycles=3):
    """IPC protocol server."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if os.path.exists(socket_path):
            os.unlink(socket_path)
        server.bind(socket_path)
        server.listen(1)
        ready_event.set()

        conn, _ = server.accept()
        try:
            for _ in range(num_cycles):
                req_data = conn.recv(4096)
                if not req_data:
                    break
                msg_type, payload = solution_5_decode(req_data)
                assert msg_type == MSG_REQUEST

                response_payload = payload.upper()
                conn.sendall(solution_5_encode(MSG_RESPONSE, response_payload))

                conn.sendall(solution_5_encode(MSG_HEARTBEAT))
        finally:
            conn.close()
    finally:
        server.close()
        if os.path.exists(socket_path):
            os.unlink(socket_path)


def solution_5_client(socket_path, messages):
    """IPC protocol client."""
    results = []
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.connect(socket_path)
        for msg in messages:
            request = solution_5_encode(MSG_REQUEST, msg.encode())
            client.sendall(request)

            resp_data = client.recv(4096)
            resp_type, resp_payload = solution_5_decode(resp_data)

            hb_data = client.recv(4096)
            hb_type, _ = solution_5_decode(hb_data)

            results.append({
                "request": msg,
                "response": resp_payload.decode(),
                "heartbeat_received": hb_type == MSG_HEARTBEAT,
            })
    finally:
        client.close()
    return results


# =============================================================================
# TEST RUNNER
# =============================================================================

def test_exercise_1():
    """Test Unix domain socket server/client."""
    print("\n--- Exercise 1: Unix Domain Socket IPC ---")
    messages = ["hello", "hft_data", "ping"]
    ready = threading.Event()

    try:
        server_thread = threading.Thread(
            target=solution_1_server, args=(ready, len(messages))
        )
        server_thread.start()
        ready.wait(timeout=2)

        result = exercise_1_client(messages)
        if result is not None:
            for sent, received in result:
                print(f"  Sent: {sent!r}  ->  Received: {received!r}")
                parts = received.split(":", 1)
                assert len(parts) == 2, "Response should be timestamp:message"
                assert parts[1] == sent, f"Echo mismatch: {parts[1]} != {sent}"
            print("  PASSED")
        else:
            print("  [NOT IMPLEMENTED] Running solution demo...")
            ready2 = threading.Event()
            server_thread.join()
            s2 = threading.Thread(
                target=solution_1_server, args=(ready2, len(messages))
            )
            s2.start()
            ready2.wait(timeout=2)
            result = solution_1_client(messages)
            for sent, received in result:
                print(f"  Sent: {sent!r}  ->  Received: {received!r}")
            s2.join()
            return

        server_thread.join(timeout=2)
    except Exception as e:
        print(f"  Error: {e}")


def test_exercise_2():
    """Test socketpair() bidirectional IPC."""
    print("\n--- Exercise 2: socketpair() Bidirectional IPC ---")
    requests = ["alpha", "bravo", "charlie"]
    try:
        result = exercise_2(requests)
        if result is not None:
            for req, resp in result:
                print(f"  Sent: {req!r}  ->  Got: {resp!r}")
                assert resp == req[::-1], f"Expected {req[::-1]!r}, got {resp!r}"
            print("  PASSED")
        else:
            print("  [NOT IMPLEMENTED] Running solution demo...")
            result = solution_2(requests)
            for req, resp in result:
                print(f"  Sent: {req!r}  ->  Got: {resp!r}")
    except Exception as e:
        print(f"  Error: {e}")


def test_exercise_3():
    """Test sendmsg/recvmsg with metadata framing."""
    print("\n--- Exercise 3: sendmsg/recvmsg with Ancillary Data ---")
    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        test_payload = b"market_data_tick"
        test_sender_id = 42
        test_seq_num = 1001

        # Try student's send, fall back to solution for the other end
        sent_by_student = False
        try:
            exercise_3_send(parent_sock, test_payload, test_sender_id, test_seq_num)
            sent_by_student = True
        except TypeError:
            solution_3_send(parent_sock, test_payload, test_sender_id, test_seq_num)

        received_by_student = False
        try:
            payload, sid, seq = exercise_3_recv(child_sock)
            received_by_student = True
        except TypeError:
            payload, sid, seq = solution_3_recv(child_sock)

        if sent_by_student or received_by_student:
            print(f"  Payload: {payload!r}")
            print(f"  Sender ID: {sid}, Seq: {seq}")
            assert payload == test_payload
            assert sid == test_sender_id
            assert seq == test_seq_num
            print("  PASSED")
        else:
            print("  [NOT IMPLEMENTED] Running solution demo...")
            # Re-create sockets since previous ones consumed data
            parent_sock.close()
            child_sock.close()
            parent_sock, child_sock = socket.socketpair(
                socket.AF_UNIX, socket.SOCK_STREAM
            )
            solution_3_send(
                parent_sock, test_payload, test_sender_id, test_seq_num
            )
            payload, sid, seq = solution_3_recv(child_sock)
            print(f"  Payload: {payload!r}")
            print(f"  Sender ID: {sid}, Seq: {seq}")
    except Exception as e:
        print(f"  Error: {e}")
    finally:
        parent_sock.close()
        child_sock.close()


def test_exercise_4():
    """Test Unix vs TCP benchmark."""
    print("\n--- Exercise 4: Unix Socket vs TCP Loopback Benchmark ---")
    try:
        result = exercise_4(num_messages=500, message_size=64)
        if result is not None:
            print(f"  Unix avg RTT:    {result['unix_avg_rtt_ns']:.0f} ns")
            print(f"  TCP avg RTT:     {result['tcp_avg_rtt_ns']:.0f} ns")
            print(f"  TCP overhead:    {result['tcp_overhead_ns']:.0f} ns "
                  f"({result['tcp_overhead_pct']:.1f}%)")
            print("  PASSED")
        else:
            print("  [NOT IMPLEMENTED] Running solution demo...")
            result = solution_4(num_messages=500, message_size=64)
            print(f"  Unix avg RTT:    {result['unix_avg_rtt_ns']:.0f} ns")
            print(f"  TCP avg RTT:     {result['tcp_avg_rtt_ns']:.0f} ns")
            print(f"  TCP overhead:    {result['tcp_overhead_ns']:.0f} ns "
                  f"({result['tcp_overhead_pct']:.1f}%)")
    except Exception as e:
        print(f"  Error: {e}")


def test_exercise_5():
    """Test IPC protocol with message types."""
    print("\n--- Exercise 5: IPC Protocol with Message Types ---")

    # First test encode/decode independently
    print("  Testing encode/decode...")
    try:
        encoded = exercise_5_encode(MSG_REQUEST, b"test")
        if encoded is not None:
            msg_type, payload = solution_5_decode(encoded)
            assert msg_type == MSG_REQUEST
            assert payload == b"test"
            print("    encode: PASSED")
        else:
            print("    encode: [NOT IMPLEMENTED]")
            encoded = solution_5_encode(MSG_REQUEST, b"test")
    except TypeError:
        print("    encode: [NOT IMPLEMENTED]")
        encoded = solution_5_encode(MSG_REQUEST, b"test")

    try:
        msg_type, payload = exercise_5_decode(encoded)
        assert msg_type == MSG_REQUEST
        assert payload == b"test"
        print("    decode: PASSED")
    except TypeError:
        print("    decode: [NOT IMPLEMENTED]")

    # Test full server/client interaction using solutions
    print("  Testing full IPC protocol...")
    ipc_path = "/tmp/exercise_day55_ipc.sock"
    messages = ["hello", "world", "hft"]
    ready = threading.Event()

    try:
        server_thread = threading.Thread(
            target=solution_5_server, args=(ready, ipc_path, len(messages))
        )
        server_thread.start()
        ready.wait(timeout=2)

        result = exercise_5_client(ipc_path, messages)
        if result is not None:
            for r in result:
                print(f"    {r['request']} -> {r['response']} "
                      f"(heartbeat: {r['heartbeat_received']})")
                assert r["response"] == r["request"].upper()
                assert r["heartbeat_received"] is True
            print("  PASSED")
        else:
            print("  [NOT IMPLEMENTED] Running solution demo...")
            ready2 = threading.Event()
            server_thread.join()
            s2 = threading.Thread(
                target=solution_5_server, args=(ready2, ipc_path, len(messages))
            )
            s2.start()
            ready2.wait(timeout=2)
            result = solution_5_client(ipc_path, messages)
            for r in result:
                print(f"    {r['request']} -> {r['response']} "
                      f"(heartbeat: {r['heartbeat_received']})")
            s2.join()
            return

        server_thread.join(timeout=2)
    except Exception as e:
        print(f"  Error: {e}")


if __name__ == "__main__":
    print("=" * 70)
    print("Day 55: Advanced Sockets")
    print("=" * 70)

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
