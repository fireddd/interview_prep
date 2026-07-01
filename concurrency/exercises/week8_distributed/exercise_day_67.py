"""
Exercise -- Day 67: Real Networking
=====================================

QUIZ (5 MCQs)
===============
Q1: Why can a single recv() call return fewer bytes than were sent?
    a) The socket is broken
    b) TCP is a byte stream; the OS may split data across kernel buffers
    c) Python limits recv() to 1024 bytes
    d) The sender used sendall() incorrectly

Q2: What does socket.settimeout(3.0) do?
    a) Closes the socket after 3 seconds
    b) Limits total connection lifetime to 3 seconds
    c) Makes blocking operations (recv, accept) raise socket.timeout
       if they don't complete within 3 seconds
    d) Sends a keepalive every 3 seconds

Q3: What is the purpose of length-prefixed message framing?
    a) To compress the message
    b) To know exactly how many bytes to read for a complete message
    c) To encrypt the payload
    d) To limit the message size

Q4: What error do you get when trying to connect to a port with no listener?
    a) socket.timeout
    b) BrokenPipeError
    c) ConnectionRefusedError
    d) OSError

Q5: Why is sendall() preferred over send() for complete message delivery?
    a) sendall() is faster
    b) send() may send only part of the buffer; sendall() retries
       until all bytes are sent
    c) send() doesn't work with TCP
    d) sendall() adds encryption

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=c, Q5=b
"""

import socket
import struct
import threading
import json
import time


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Implement recv_exact
# ---------------------------------------------------------------------------
# recv_exact reads EXACTLY n bytes from a socket, handling partial reads.
# Return None if the connection closes before n bytes are received.

def recv_exact(sock, n):
    """Read exactly n bytes from sock, handling partial reads."""
    # YOUR CODE HERE
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Implement send_message / recv_message
# ---------------------------------------------------------------------------
# Use 4-byte big-endian length prefix + JSON payload.
# send_message: serialize dict to JSON, prepend 4-byte length, sendall.
# recv_message: read 4-byte header, then read that many bytes, decode JSON.
# Return None from recv_message if connection is closed.

def send_msg(sock, data: dict):
    """Send a length-prefixed JSON message."""
    # YOUR CODE HERE
    pass

def recv_msg(sock) -> dict | None:
    """Receive a length-prefixed JSON message. None on disconnect."""
    # YOUR CODE HERE
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Build a KV Server
# ---------------------------------------------------------------------------
# A TCP server that accepts JSON commands: {"op": "SET", "key": ..., "value": ...}
# and {"op": "GET", "key": ...}. Respond with {"ok": True, "value": ...} or
# {"ok": False, "error": ...}. Use a Lock to protect the store dict.
# Handle multiple clients concurrently (one thread per client).

class KVServer:
    def __init__(self):
        self.store = {}
        self.lock = threading.Lock()
        self.running = False
        # YOUR CODE HERE

    def start(self, host="127.0.0.1", port=0) -> int:
        """Start server, return bound port."""
        # YOUR CODE HERE
        pass

    def stop(self):
        # YOUR CODE HERE
        pass


# ---------------------------------------------------------------------------
# Exercise 4: Client with Retry on Timeout
# ---------------------------------------------------------------------------
# Connect to a server. If recv times out, retry up to max_retries times.
# Return the response dict or None if all retries fail.

def send_with_retry(host, port, message, timeout=1.0, max_retries=3):
    """Send message to server, retry on timeout. Return response or None."""
    # YOUR CODE HERE
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def recv_exact_sol(sock, n):
    chunks = []
    remaining = n
    while remaining > 0:
        chunk = sock.recv(min(remaining, 4096))
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)

def send_msg_sol(sock, data: dict):
    payload = json.dumps(data).encode("utf-8")
    header = struct.pack("!I", len(payload))
    sock.sendall(header + payload)

def recv_msg_sol(sock) -> dict | None:
    raw = recv_exact_sol(sock, 4)
    if raw is None:
        return None
    (length,) = struct.unpack("!I", raw)
    payload = recv_exact_sol(sock, length)
    if payload is None:
        return None
    return json.loads(payload.decode("utf-8"))


class KVServerSol:
    def __init__(self):
        self.store = {}
        self.lock = threading.Lock()
        self.running = False
        self.server_socket = None

    def start(self, host="127.0.0.1", port=0) -> int:
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind((host, port))
        self.server_socket.listen(5)
        self.server_socket.settimeout(0.5)
        self.running = True
        bound_port = self.server_socket.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()
        return bound_port

    def stop(self):
        self.running = False
        time.sleep(0.6)
        if self.server_socket:
            self.server_socket.close()

    def _accept_loop(self):
        while self.running:
            try:
                conn, _ = self.server_socket.accept()
            except socket.timeout:
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        conn.settimeout(5.0)
        try:
            while True:
                msg = recv_msg_sol(conn)
                if msg is None:
                    break
                op = msg.get("op", "").upper()
                key = msg.get("key")
                if op == "SET":
                    with self.lock:
                        self.store[key] = msg.get("value")
                    send_msg_sol(conn, {"ok": True})
                elif op == "GET":
                    with self.lock:
                        val = self.store.get(key)
                    send_msg_sol(conn, {"ok": True, "value": val})
                else:
                    send_msg_sol(conn, {"ok": False, "error": f"Unknown op: {op}"})
        except (socket.timeout, ConnectionResetError, BrokenPipeError):
            pass
        finally:
            conn.close()


def send_with_retry_sol(host, port, message, timeout=1.0, max_retries=3):
    for attempt in range(1, max_retries + 1):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
            send_msg_sol(sock, message)
            response = recv_msg_sol(sock)
            return response
        except (socket.timeout, ConnectionRefusedError, ConnectionResetError) as e:
            print(f"    Attempt {attempt}/{max_retries} failed: {type(e).__name__}")
        finally:
            sock.close()
    return None


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("Day 51: Real Networking Exercises")
    print("=" * 60)

    # -- Exercise 1 & 2: Message framing --
    print("\n--- Exercise 1 & 2: Length-Prefixed Framing ---")
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def echo_once():
        conn, _ = srv.accept()
        conn.settimeout(3.0)
        msg = recv_msg_sol(conn)
        send_msg_sol(conn, {"echo": msg})
        conn.close()
        srv.close()

    threading.Thread(target=echo_once, daemon=True).start()
    time.sleep(0.1)

    c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c.settimeout(3.0)
    c.connect(("127.0.0.1", port))
    send_msg_sol(c, {"hello": "world", "number": 42})
    reply = recv_msg_sol(c)
    c.close()
    print(f"  Sent: {{'hello': 'world', 'number': 42}}")
    print(f"  Got:  {reply}")
    assert reply["echo"]["hello"] == "world", "Framing test failed!"
    print("  PASSED")

    # -- Exercise 3: KV Server --
    print("\n--- Exercise 3: KV Server ---")
    kv = KVServerSol()
    kv_port = kv.start()
    time.sleep(0.1)

    def kv_client(ops):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(3.0)
        s.connect(("127.0.0.1", kv_port))
        results = []
        for op in ops:
            send_msg_sol(s, op)
            results.append(recv_msg_sol(s))
        s.close()
        return results

    r = kv_client([
        {"op": "SET", "key": "name", "value": "Alice"},
        {"op": "SET", "key": "age", "value": 30},
        {"op": "GET", "key": "name"},
        {"op": "GET", "key": "age"},
        {"op": "GET", "key": "missing"},
    ])
    print(f"  SET name=Alice -> {r[0]}")
    print(f"  SET age=30     -> {r[1]}")
    print(f"  GET name       -> {r[2]}")
    print(f"  GET age        -> {r[3]}")
    print(f"  GET missing    -> {r[4]}")
    assert r[2]["value"] == "Alice"
    assert r[3]["value"] == 30
    assert r[4]["value"] is None
    print("  PASSED")
    kv.stop()

    # -- Exercise 4: Retry on timeout --
    print("\n--- Exercise 4: Retry with Timeout ---")
    kv2 = KVServerSol()
    kv2_port = kv2.start()
    time.sleep(0.1)

    result = send_with_retry_sol("127.0.0.1", kv2_port,
                                  {"op": "SET", "key": "x", "value": 99})
    print(f"  SET x=99 with retry -> {result}")
    assert result["ok"] is True
    print("  PASSED")
    kv2.stop()

    # Test retry against a dead port
    print("\n  Testing retry against dead server:")
    result = send_with_retry_sol("127.0.0.1", 59998,
                                  {"op": "GET", "key": "x"},
                                  timeout=0.5, max_retries=2)
    print(f"  Result after retries: {result}")
    assert result is None
    print("  PASSED (correctly returned None after retries exhausted)")

    print("\n" + "=" * 60)
    print("All exercises complete.")
    print("=" * 60)
