"""
Day 67: Real Networking -- Sockets, Timeouts, and Failure Modes
================================================================

All the distributed systems content so far used threads and queues to
SIMULATE network communication. That is useful for learning algorithms,
but it hides the messy reality of real networks:

    - Connections can be refused (server is down)
    - Data can arrive in fragments (partial reads)
    - The other side can go silent (timeouts)
    - Messages need framing (where does one message end?)

This day builds a real TCP client-server system using only the stdlib
`socket` module so you experience these failure modes firsthand.

=============================================================================
1. TCP SOCKETS -- THE BASICS
=============================================================================

    A socket is an endpoint for sending/receiving data across a network.
    TCP gives you a reliable, ordered byte stream -- but NOT message
    boundaries. If you send "hello" then "world", the receiver might get
    "helloworld" in one recv(), or "hel" then "loworld" in two.

    Server lifecycle:
        socket() -> bind(addr) -> listen() -> accept() -> recv/send -> close

    Client lifecycle:
        socket() -> connect(addr) -> send/recv -> close

    ┌──────────────────┐         ┌───────────────────┐
    │     SERVER       │         │      CLIENT       │
    │                  │         │                   │
    │  socket()        │         │  socket()         │
    │  bind(host,port) │         │                   │
    │  listen()        │         │                   │
    │  accept() ◄──────┼── TCP ──┼── connect()       │
    │     │            │  3-way  │     │             │
    │     ▼            │ handshk │     ▼             │
    │  recv() ◄────────┼─────────┼── send()          │
    │  send() ─────────┼─────────┼─► recv()          │
    │  close()         │         │  close()          │
    └──────────────────┘         └───────────────────┘

=============================================================================
2. MESSAGE FRAMING
=============================================================================

    TCP is a BYTE STREAM, not a message stream. You must define your own
    message boundaries. Common approaches:

    a) Length-prefixed: send 4-byte big-endian length, then the payload.
       This is what we use below -- simple and unambiguous.

       ┌──────────┬─────────────────────────┐
       │ 4 bytes  │      N bytes            │
       │ (length) │     (payload)           │
       └──────────┴─────────────────────────┘

    b) Delimiter-based: use '\\n' or '\\0' to mark message ends.
       Simpler but payload cannot contain the delimiter.

    c) Fixed-size: every message is exactly N bytes. Rigid but fast.

=============================================================================
3. FAILURE MODES YOU WILL SEE
=============================================================================

    ConnectionRefusedError  -- server not running or port wrong
    socket.timeout          -- peer took too long to respond
    ConnectionResetError    -- peer crashed mid-connection
    Partial recv()          -- got fewer bytes than expected (normal!)
    BrokenPipeError         -- writing to a closed connection

    INTERVIEW: "How do TCP sockets work and why do you need message framing?" -->
    A TCP socket provides a reliable, ordered BYTE STREAM between two
    endpoints via a 3-way handshake (SYN, SYN-ACK, ACK).  TCP guarantees
    delivery and ordering but NOT message boundaries.  If you send "hello"
    then "world", the receiver may get "helloworld" in one recv or "hel"
    and "loworld" in two.  You need framing to know where one message ends
    and the next begins -- the standard approach is length-prefixed: send
    a 4-byte big-endian length, then the payload.  The receiver reads
    exactly 4 bytes, unpacks the length, then reads exactly that many
    payload bytes.

    INTERVIEW: "What failure modes do you see with real network I/O?" -->
    ConnectionRefusedError (server down), socket.timeout (peer too slow),
    ConnectionResetError (peer crashed), partial recv (fewer bytes than
    expected -- this is NORMAL, not an error), and BrokenPipeError
    (writing to a closed connection).  Robust code must handle all of
    these: use timeouts on every socket, loop on recv until you have the
    full message, and catch + retry on transient failures.
"""

import socket
import struct
import threading
import time
import json


# =============================================================================
# Helpers: length-prefixed message framing
# =============================================================================

def send_message(sock: socket.socket, data: dict) -> None:
    """Send a JSON message with a 4-byte length prefix."""
    payload = json.dumps(data).encode("utf-8")
    header = struct.pack("!I", len(payload))
    sock.sendall(header + payload)


def recv_message(sock: socket.socket) -> dict | None:
    """Receive a length-prefixed JSON message. Returns None on disconnect."""
    raw_header = _recv_exact(sock, 4)
    if raw_header is None:
        return None
    (length,) = struct.unpack("!I", raw_header)
    raw_payload = _recv_exact(sock, length)
    if raw_payload is None:
        return None
    return json.loads(raw_payload.decode("utf-8"))


def _recv_exact(sock: socket.socket, num_bytes: int) -> bytes | None:
    """Read exactly num_bytes from sock, handling partial reads."""
    chunks = []
    remaining = num_bytes
    while remaining > 0:
        chunk = sock.recv(min(remaining, 4096))
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


# =============================================================================
# DEMO 1: Threaded Echo Server + Client
# =============================================================================

class EchoServer:
    """A threaded TCP server that echoes JSON messages back with metadata."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0):
        self.host = host
        self.port = port
        self.server_socket = None
        self.running = False
        self._thread = None
        self._client_count = 0
        self._lock = threading.Lock()

    def start(self) -> int:
        """Start the server in a background thread. Returns the bound port."""
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind((self.host, self.port))
        self.server_socket.listen(5)
        self.server_socket.settimeout(0.5)
        self.port = self.server_socket.getsockname()[1]
        self.running = True
        self._thread = threading.Thread(target=self._accept_loop,
                                        name="EchoServer", daemon=True)
        self._thread.start()
        return self.port

    def stop(self):
        self.running = False
        if self._thread:
            self._thread.join(timeout=3)
        if self.server_socket:
            self.server_socket.close()

    def _accept_loop(self):
        while self.running:
            try:
                client_sock, addr = self.server_socket.accept()
            except socket.timeout:
                continue
            with self._lock:
                self._client_count += 1
                cid = self._client_count
            t = threading.Thread(target=self._handle_client,
                                 args=(client_sock, addr, cid),
                                 name=f"Client-{cid}", daemon=True)
            t.start()

    def _handle_client(self, sock: socket.socket, addr, cid: int):
        sock.settimeout(5.0)
        try:
            while self.running:
                msg = recv_message(sock)
                if msg is None:
                    break
                response = {
                    "echo": msg,
                    "client_id": cid,
                    "server_time": time.time(),
                }
                send_message(sock, response)
        except socket.timeout:
            print(f"    [Server] Client {cid} timed out")
        except (ConnectionResetError, BrokenPipeError):
            print(f"    [Server] Client {cid} disconnected abruptly")
        finally:
            sock.close()


def demo_echo_server():
    """Launch an echo server, connect clients, exchange messages."""
    print("=" * 60)
    print("DEMO 1: Threaded Echo Server with Real Sockets")
    print("=" * 60)

    server = EchoServer()
    port = server.start()
    print(f"\n  Server listening on 127.0.0.1:{port}")

    def client_work(client_id, messages):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3.0)
        sock.connect(("127.0.0.1", port))
        for msg in messages:
            send_message(sock, {"from": client_id, "text": msg})
            response = recv_message(sock)
            print(f"    [Client {client_id}] sent '{msg}' -> "
                  f"got echo, server_cid={response['client_id']}")
        sock.close()

    threads = [
        threading.Thread(target=client_work,
                         args=(1, ["hello", "world"])),
        threading.Thread(target=client_work,
                         args=(2, ["foo", "bar", "baz"])),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    server.stop()
    print(f"  Server stopped. Handled {server._client_count} clients.\n")


# =============================================================================
# DEMO 2: Connection Refused -- Server Not Running
# =============================================================================

def demo_connection_refused():
    """Show what happens when the server isn't running."""
    print("=" * 60)
    print("DEMO 2: ConnectionRefusedError")
    print("=" * 60)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2.0)
    try:
        sock.connect(("127.0.0.1", 59999))
        print("  Connected (unexpected!)")
    except ConnectionRefusedError:
        print("\n  ConnectionRefusedError: no server on port 59999")
        print("  This is what happens when the target process isn't listening.")
    except socket.timeout:
        print("\n  Timed out trying to connect (port may be firewalled)")
    finally:
        sock.close()
    print()


# =============================================================================
# DEMO 3: Timeout -- Slow Server
# =============================================================================

def demo_timeout():
    """Show socket.timeout when a server is too slow to respond."""
    print("=" * 60)
    print("DEMO 3: Socket Timeout (Slow Server)")
    print("=" * 60)

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    server_sock.listen(1)
    port = server_sock.getsockname()[1]

    def slow_server():
        conn, _ = server_sock.accept()
        time.sleep(3.0)
        conn.close()
        server_sock.close()

    threading.Thread(target=slow_server, daemon=True).start()
    time.sleep(0.1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    client.settimeout(0.5)

    start = time.perf_counter()
    try:
        data = client.recv(1024)
        print(f"  Received: {data}")
    except socket.timeout:
        elapsed = time.perf_counter() - start
        print(f"\n  socket.timeout after {elapsed:.2f}s (limit was 0.5s)")
        print("  The server accepted the connection but never sent data.")
        print("  In distributed systems, this is the hardest failure to handle:")
        print("  the peer is alive but unresponsive.")
    finally:
        client.close()
    print()


# =============================================================================
# DEMO 4: Partial Reads -- TCP Byte Stream Reality
# =============================================================================

def demo_partial_reads():
    """Show that recv() can return fewer bytes than sent."""
    print("=" * 60)
    print("DEMO 4: Partial Reads (TCP is a byte stream)")
    print("=" * 60)

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    server_sock.listen(1)
    port = server_sock.getsockname()[1]

    large_payload = b"X" * 100_000

    def sender():
        conn, _ = server_sock.accept()
        conn.sendall(large_payload)
        conn.close()
        server_sock.close()

    threading.Thread(target=sender, daemon=True).start()
    time.sleep(0.1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    client.settimeout(3.0)

    recv_calls = 0
    total_received = 0
    recv_sizes = []
    while True:
        chunk = client.recv(4096)
        if not chunk:
            break
        recv_calls += 1
        recv_sizes.append(len(chunk))
        total_received += len(chunk)

    client.close()

    print(f"\n  Sent {len(large_payload):,} bytes in one sendall() call")
    print(f"  Received in {recv_calls} recv() calls")
    print(f"  Total received: {total_received:,} bytes")
    print(f"  First 5 chunk sizes: {recv_sizes[:5]}")
    print(f"\n  This is why you need _recv_exact() -- a single recv()")
    print(f"  call almost never returns exactly the number of bytes you want.")
    print()


# =============================================================================
# DEMO 5: Simple RPC Over Sockets
# =============================================================================

class RPCServer:
    """A minimal JSON-RPC server to show request-response over TCP."""

    def __init__(self):
        self.methods = {}
        self.server_socket = None
        self.running = False

    def register(self, name, func):
        self.methods[name] = func

    def start(self, host="127.0.0.1", port=0) -> int:
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind((host, port))
        self.server_socket.listen(5)
        self.server_socket.settimeout(0.5)
        self.running = True
        bound_port = self.server_socket.getsockname()[1]
        self._thread = threading.Thread(target=self._serve,
                                        name="RPCServer", daemon=True)
        self._thread.start()
        return bound_port

    def stop(self):
        self.running = False
        self._thread.join(timeout=3)
        self.server_socket.close()

    def _serve(self):
        while self.running:
            try:
                conn, _ = self.server_socket.accept()
            except socket.timeout:
                continue
            conn.settimeout(5.0)
            try:
                while True:
                    request = recv_message(conn)
                    if request is None:
                        break
                    method = request.get("method")
                    args = request.get("args", [])
                    if method in self.methods:
                        try:
                            result = self.methods[method](*args)
                            send_message(conn, {"result": result, "error": None})
                        except Exception as e:
                            send_message(conn, {"result": None,
                                                "error": f"{type(e).__name__}: {e}"})
                    else:
                        send_message(conn, {"result": None,
                                            "error": f"Unknown method: {method}"})
            except (socket.timeout, ConnectionResetError, BrokenPipeError):
                pass
            finally:
                conn.close()


class RPCClient:
    """Client that calls methods on the RPCServer."""

    def __init__(self, host: str, port: int):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(5.0)
        self.sock.connect((host, port))

    def call(self, method: str, *args):
        send_message(self.sock, {"method": method, "args": list(args)})
        response = recv_message(self.sock)
        if response is None:
            raise ConnectionError("Server disconnected")
        if response["error"]:
            raise RuntimeError(response["error"])
        return response["result"]

    def close(self):
        self.sock.close()


def demo_rpc():
    """Build a simple RPC system over raw sockets."""
    print("=" * 60)
    print("DEMO 5: Simple RPC Over Sockets")
    print("=" * 60)

    server = RPCServer()
    server.register("add", lambda a, b: a + b)
    server.register("multiply", lambda a, b: a * b)
    server.register("upper", lambda s: s.upper())
    port = server.start()
    print(f"\n  RPC server on port {port}")

    client = RPCClient("127.0.0.1", port)

    results = []
    for method, args in [("add", (3, 7)), ("multiply", (6, 9)),
                          ("upper", ("hello distributed world",))]:
        result = client.call(method, *args)
        results.append((method, args, result))
        print(f"    {method}{args} -> {result}")

    try:
        client.call("nonexistent")
    except RuntimeError as e:
        print(f"    nonexistent() -> Error: {e}")

    client.close()
    server.stop()
    print(f"\n  RPC works over real TCP sockets -- same concept as gRPC/Thrift")
    print(f"  but without the framework overhead.\n")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("\n" + "#" * 60)
    print("# DAY 67: REAL NETWORKING -- SOCKETS & FAILURE MODES")
    print("#" * 60 + "\n")

    demo_echo_server()
    demo_connection_refused()
    demo_timeout()
    demo_partial_reads()
    demo_rpc()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. TCP is a BYTE STREAM, not a message stream. You must frame
       your messages (length-prefix, delimiter, or fixed-size).

    2. recv() can return fewer bytes than you asked for -- this is
       normal, not an error. Always loop until you have all the data.

    3. Real failure modes you must handle in distributed systems:
       - ConnectionRefusedError: peer not listening
       - socket.timeout: peer alive but unresponsive
       - ConnectionResetError: peer crashed
       - BrokenPipeError: writing to closed connection

    4. settimeout() is essential. Without it, a recv() on a dead
       connection blocks forever -- your thread is stuck.

    5. A threaded server (one thread per client) is the simplest
       model but doesn't scale past ~1000 clients. For higher scale,
       use asyncio (Week 5) or a framework like aiohttp.

    6. RPC is just request-response messages over a socket with a
       method name and arguments. Frameworks like gRPC add schema
       validation, code generation, and HTTP/2 transport.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Beej's Guide to Network Programming — the classic hands-on socket
#   tutorial: framing, partial reads, select/poll, and blocking vs non-
#   blocking —
#   https://beej.us/guide/bgnet/html/
# - Dan Kegel, "The C10K Problem" — why one-thread-per-connection stops
#   scaling and how event-driven I/O models solve it —
#   http://www.kegel.com/c10k.html
# - Birrell & Nelson, "Implementing Remote Procedure Calls" (1984, PDF) —
#   the paper that defined RPC: turning a network round-trip into a function
#   call, and its failure modes —
#   https://www.cs.princeton.edu/courses/archive/fall03/cs518/papers/rpc.pdf
# =============================================================================
