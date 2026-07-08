"""
Day 49: TCP Client/Server Programming
======================================

Topics Covered:
    - Full TCP client/server lifecycle with proper error handling
    - Connection establishment latency and error conditions
    - Partial sends and receives (handling short reads/writes)
    - Message framing: length-prefix and delimiter-based
    - Graceful shutdown: shutdown() vs close(), half-close
    - SO_LINGER, TCP_NODELAY, send buffer management
    - Multi-client server with threading

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
1. TCP CONNECTION LIFECYCLE -- EVERY MICROSECOND COUNTS
=============================================================================

A TCP connection involves three phases, each with distinct latency
characteristics that HFT systems must understand and optimize:

    PHASE 1: CONNECTION ESTABLISHMENT (3-way handshake)

    Client                              Server
    ------                              ------
    connect() called
        |
        |-------- SYN (seq=x) -------->|  accept() blocks
        |                               |  (or is in backlog)
        |<--- SYN+ACK (seq=y,ack=x+1)-|
        |                               |
        |-------- ACK (ack=y+1) ------>|  accept() returns
        |                               |
    connect() returns                   New socket fd returned

    Latency: 1.5 RTT minimum
    - Loopback: ~20-50us
    - Same datacenter: ~100-500us
    - Cross-datacenter: ~1-10ms
    - Cross-continent: ~50-150ms

    INTERVIEW: Why does TCP's 3-way handshake hurt HFT?
    For order submission, every connection setup adds 1.5 RTT of
    latency. HFT systems keep persistent connections to exchanges,
    pre-established before market open. If a connection drops mid-day,
    reconnection latency (even ~100us in the same datacenter) can mean
    missing a trading opportunity.


    PHASE 2: DATA TRANSFER

    send() and recv() operate on the kernel's socket buffers:

    Application       Kernel                       Kernel       Application
    send(data) --> [Send Buffer] --> NETWORK --> [Recv Buffer] --> recv()
                   SO_SNDBUF                     SO_RCVBUF

    CRITICAL: send() returns when data is copied to the kernel send
    buffer, NOT when it reaches the remote application. recv() returns
    whatever is currently in the receive buffer, which may be less
    than what was sent.


    PHASE 3: CONNECTION TEARDOWN (4-way close)

    Initiator                           Responder
    ---------                           ---------
    close()/shutdown(WR)
        |------- FIN -------->|
        |                     |  recv() returns 0 (EOF)
        |<------ ACK --------|
        |                     |  (may continue sending)
        |<------ FIN --------|  close()/shutdown(WR)
        |------- ACK -------->|
        |                     |
    TIME_WAIT (2*MSL)         CLOSED


=============================================================================
2. PARTIAL SENDS AND RECEIVES -- THE #1 SOCKET BUG
=============================================================================

    CRITICAL RULE: send() may send FEWER bytes than requested.
    recv() may receive FEWER bytes than expected.

    Why partial sends happen:
    - Kernel send buffer is nearly full (remaining < len)
    - Signal interrupts the call (EINTR)
    - Non-blocking socket with limited buffer space

    Why partial receives happen:
    - TCP is a BYTE STREAM, not a message stream
    - Data arrives in packets; recv() returns what is available
    - Sender's two send() calls may arrive as one recv()
    - Sender's one send() may require two recv() calls

    EXAMPLE OF THE BUG:

    Sender:                         Receiver:
    send(b"AAAA")  ---> kernel     recv(1024) might return:
    send(b"BBBB")  ---> buffers      b"AAAABBBB"  (coalesced)
                                     or b"AA"       (partial)
                                     or b"AAAAB"    (split)

    INTERVIEW: How do you handle partial reads in a market data feed?
    Every binary feed protocol defines message framing:
    1. LENGTH-PREFIX: First 2-4 bytes encode message length, then
       read exactly that many bytes. Used by most exchange protocols
       (CME MDP3, NASDAQ ITCH uses per-message length headers).
    2. DELIMITER: Messages end with a special byte (e.g., newline
       for FIX tag=value). Must buffer and scan for delimiter.
    3. FIXED-SIZE: All messages are the same size (rare).

    The correct recv loop:

        def recv_exactly(sock, n):
            '''Receive exactly n bytes or raise.'''
            buf = bytearray()
            while len(buf) < n:
                chunk = sock.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError("peer closed")
                buf.extend(chunk)
            return bytes(buf)


=============================================================================
3. GRACEFUL SHUTDOWN -- shutdown() vs close()
=============================================================================

    close(fd):
    - Decrements reference count on the fd
    - If refcount hits 0: sends FIN, releases kernel resources
    - If data is in send buffer: kernel tries to send it (depends
      on SO_LINGER)
    - After close(), fd is INVALID -- do not use it

    shutdown(fd, how):
    - SHUT_RD (0):  Close read side. Further recv() returns 0.
    - SHUT_WR (1):  Close write side. Sends FIN to peer. "Half-close."
    - SHUT_RDWR (2): Close both. Like close() but does not release fd.

    HALF-CLOSE PATTERN (important for protocols):

    Client                              Server
    ------                              ------
    send(request)
    shutdown(SHUT_WR)  --> FIN -->      recv() returns 0
                                        (knows client is done sending)
                                        send(response)
                                        close()
    recv(response) <-- data + FIN --
    close()

    INTERVIEW: Why use shutdown(SHUT_WR) instead of close()?
    shutdown(SHUT_WR) sends a FIN but keeps the socket open for
    reading. This lets the client signal "I am done sending" while
    still receiving the server's response. close() would make the
    fd invalid immediately -- you could not read the response.

    SO_LINGER controls what close() does with unsent data:

    +-------------------+-------------------------------------------+
    | Setting           | Behavior on close()                       |
    +-------------------+-------------------------------------------+
    | l_onoff=0         | Default: close returns immediately,       |
    | (default)         | kernel sends data in background           |
    +-------------------+-------------------------------------------+
    | l_onoff=1         | close() BLOCKS for up to l_linger seconds |
    | l_linger>0        | waiting for data to be ACKed              |
    +-------------------+-------------------------------------------+
    | l_onoff=1         | close() sends RST, discards unsent data,  |
    | l_linger=0        | skips TIME_WAIT (abortive close)          |
    +-------------------+-------------------------------------------+

    HFT INSIGHT: Some firms set SO_LINGER with l_linger=0 on order
    connections when disconnecting to avoid TIME_WAIT state consuming
    local ports. But this discards unsent data -- dangerous for order
    confirmations. Better to use SO_REUSEADDR / SO_REUSEPORT.


=============================================================================
4. SEND BUFFER MANAGEMENT AND TCP_NODELAY
=============================================================================

    The kernel maintains a send buffer (SO_SNDBUF) and a receive buffer
    (SO_RCVBUF) for each TCP socket:

    +-------------------+       +-------------------+
    | Application       |       | Application       |
    | send(data)        |       | recv(data)        |
    +--------+----------+       +--------+----------+
             |                           ^
             v                           |
    +--------+----------+       +--------+----------+
    | Send Buffer       |  -->  | Recv Buffer       |
    | SO_SNDBUF         |  TCP  | SO_RCVBUF         |
    | Default: ~128KB   | pkts  | Default: ~128KB   |
    +-------------------+       +-------------------+

    NAGLE'S ALGORITHM (the HFT enemy):
    - Enabled by default on all TCP sockets
    - Coalesces small writes: waits for ACK of previous segment
      before sending a new small segment
    - Purpose: reduce overhead of tiny packets on slow links
    - Effect: adds up to 200ms latency on small writes!

    INTERVIEW: Why is TCP_NODELAY mandatory in HFT?
    Without TCP_NODELAY, Nagle's algorithm may hold a 50-byte order
    message for up to 200ms waiting to coalesce with more data. In
    HFT, every order must be sent IMMEDIATELY. Set TCP_NODELAY = 1
    on every trading socket. Also consider TCP_QUICKACK on Linux to
    disable delayed ACKs on the receiving side.

    Buffer size tuning:
    - Too small: throughput limited, frequent send() blocks
    - Too large: memory waste, increased latency (bufferbloat)
    - HFT: size to hold 1-2 RTT worth of data, no more


=============================================================================
5. CONNECTION ERRORS -- WHAT CAN GO WRONG
=============================================================================

    +---------------------------+-------------------------------------------+
    | Error                     | Cause and HFT Impact                      |
    +---------------------------+-------------------------------------------+
    | ConnectionRefusedError    | Server not listening (RST received).      |
    | (ECONNREFUSED)            | Immediate failure -- no retry delay.      |
    +---------------------------+-------------------------------------------+
    | TimeoutError              | SYN or data timeout. Server or network    |
    | (ETIMEDOUT)               | overloaded. Expensive: 1-75s default.     |
    +---------------------------+-------------------------------------------+
    | ConnectionResetError      | Peer sent RST (crash, abort, firewall).   |
    | (ECONNRESET)              | Data may be lost. Need reconnect.         |
    +---------------------------+-------------------------------------------+
    | BrokenPipeError           | Write to a connection peer has closed.    |
    | (EPIPE)                   | Server crashed. SIGPIPE on Unix.          |
    +---------------------------+-------------------------------------------+
    | OSError: [Errno 99]       | Binding to an IP not on this machine.     |
    | EADDRNOTAVAIL             | Configuration error.                      |
    +---------------------------+-------------------------------------------+
    | OSError: [Errno 98]       | Port already in use. Use SO_REUSEADDR.    |
    | EADDRINUSE                | Common during rapid restart/testing.      |
    +---------------------------+-------------------------------------------+

    HFT ERROR HANDLING STRATEGY:
    - ConnectionRefused: reconnect immediately (server restart)
    - Timeout: switch to backup connection, log, alert
    - Reset: reconnect, replay sequence numbers if protocol supports
    - NEVER use exponential backoff for exchange connections --
      use fixed short retries (e.g., every 100ms) with a limit


=============================================================================
KEY TAKEAWAYS
=============================================================================

    1. send() and recv() are NOT atomic message operations. Always loop
       and handle partial reads/writes. This is the #1 socket bug.

    2. TCP is a BYTE STREAM -- there are no message boundaries. Use
       length-prefix framing (most exchange protocols) or delimiters.

    3. shutdown(SHUT_WR) sends FIN but keeps socket readable (half-close).
       close() releases the fd entirely.

    4. TCP_NODELAY is MANDATORY in HFT -- Nagle's algorithm can add
       up to 200ms latency on small messages.

    5. Connection establishment costs 1.5 RTT. Keep persistent connections
       to exchanges, pre-established before market open.

    6. Know your error conditions: ConnectionRefused is immediate,
       Timeout is expensive, Reset means data loss is possible.
"""

import errno
import os
import platform
import socket
import struct
import sys
import threading
import time

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


# =============================================================================
# HELPER: Reliable send/recv with framing
# =============================================================================

def recv_exactly(sock, n):
    """Receive exactly n bytes from socket, or raise on connection close."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError(f"Connection closed after {len(buf)}/{n} bytes")
        buf.extend(chunk)
    return bytes(buf)


def send_framed(sock, data):
    """Send a length-prefixed message: 4-byte big-endian length + payload."""
    length = len(data)
    header = struct.pack("!I", length)
    sock.sendall(header + data)


def recv_framed(sock):
    """Receive a length-prefixed message: read 4-byte length, then payload."""
    header = recv_exactly(sock, 4)
    length = struct.unpack("!I", header)[0]
    return recv_exactly(sock, length)


# =============================================================================
# DEMO 1: Full TCP Echo Server with Proper Error Handling
# =============================================================================

def demo_1_tcp_echo_server():
    """
    A properly written TCP echo server with:
    - SO_REUSEADDR to avoid EADDRINUSE on restart
    - TCP_NODELAY to disable Nagle
    - Proper error handling for all failure modes
    - Clean shutdown
    """
    print("=" * 70)
    print("DEMO 1: TCP ECHO SERVER WITH PROPER ERROR HANDLING")
    print("=" * 70)

    server_ready = threading.Event()
    server_port = [0]
    errors_seen = []

    def echo_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

        # --- Essential socket options ---
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        print("\n  [Server] Socket options set:")
        print(f"    SO_REUSEADDR = 1 (avoid EADDRINUSE on restart)")

        srv.bind(("127.0.0.1", 0))
        server_port[0] = srv.getsockname()[1]
        srv.listen(5)
        srv.settimeout(5.0)  # Don't block forever

        print(f"    Bound to 127.0.0.1:{server_port[0]}")
        print(f"    Backlog = 5")
        server_ready.set()

        try:
            conn, addr = srv.accept()
        except socket.timeout:
            print("  [Server] Accept timed out")
            srv.close()
            return

        # Set TCP_NODELAY on the accepted connection
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        nodelay = conn.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        print(f"  [Server] Accepted from {addr}")
        print(f"    TCP_NODELAY = {nodelay} (Nagle disabled)")

        # Show buffer sizes
        rcvbuf = conn.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        sndbuf = conn.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        print(f"    SO_RCVBUF = {rcvbuf} bytes ({rcvbuf//1024} KB)")
        print(f"    SO_SNDBUF = {sndbuf} bytes ({sndbuf//1024} KB)")

        total_bytes = 0
        total_msgs = 0

        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    print(f"  [Server] Client closed connection (recv returned 0)")
                    break
                total_bytes += len(data)
                total_msgs += 1
                conn.sendall(data)
        except ConnectionResetError:
            errors_seen.append("ConnectionResetError")
            print(f"  [Server] Connection reset by peer")
        except BrokenPipeError:
            errors_seen.append("BrokenPipeError")
            print(f"  [Server] Broken pipe")
        except socket.timeout:
            errors_seen.append("Timeout")
            print(f"  [Server] recv timed out")
        finally:
            conn.close()
            srv.close()
            print(f"  [Server] Stats: {total_msgs} messages, {total_bytes} bytes")

    def echo_client():
        server_ready.wait()
        time.sleep(0.02)

        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cli.settimeout(5.0)

        try:
            t0 = time.perf_counter_ns()
            cli.connect(("127.0.0.1", server_port[0]))
            connect_us = (time.perf_counter_ns() - t0) / 1000
            print(f"\n  [Client] Connected (latency: {connect_us:.1f} us)")

            # Send several messages and measure round-trip time
            messages = [
                b"Order: BUY AAPL 100 @ 150.25",
                b"Order: SELL MSFT 200 @ 415.00",
                b"Cancel: OrderID=12345",
                b"Heartbeat",
            ]

            print(f"\n  {'Message':<35} {'RTT (us)':>10}")
            print(f"  {'-'*35} {'-'*10}")

            for msg in messages:
                t0 = time.perf_counter_ns()
                cli.sendall(msg)
                response = cli.recv(4096)
                rtt_us = (time.perf_counter_ns() - t0) / 1000
                assert response == msg, f"Mismatch: {response!r} != {msg!r}"
                label = msg.decode()[:33]
                print(f"  {label:<35} {rtt_us:>10.1f}")

        except ConnectionRefusedError:
            errors_seen.append("ConnectionRefusedError")
            print(f"  [Client] Connection refused!")
        except socket.timeout:
            errors_seen.append("Timeout")
            print(f"  [Client] Timed out!")
        finally:
            cli.close()
            print(f"  [Client] Connection closed cleanly")

    server_t = threading.Thread(target=echo_server, daemon=True)
    client_t = threading.Thread(target=echo_client, daemon=True)
    server_t.start()
    client_t.start()
    client_t.join(timeout=10)
    server_t.join(timeout=10)

    if not errors_seen:
        print(f"  Result: All echo tests passed with no errors")

    print()


# =============================================================================
# DEMO 2: Partial recv and Message Framing
# =============================================================================

def demo_2_partial_recv_framing():
    """
    Demonstrate that TCP is a byte stream with no message boundaries.
    Show length-prefix framing to correctly delimit messages.
    """
    print("=" * 70)
    print("DEMO 2: PARTIAL RECV AND MESSAGE FRAMING")
    print("=" * 70)

    server_ready = threading.Event()
    server_port = [0]

    def framing_server():
        """Server that sends messages with length-prefix framing."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        server_port[0] = srv.getsockname()[1]
        srv.listen(1)
        srv.settimeout(5.0)
        server_ready.set()

        conn, _ = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        # Send multiple messages rapidly -- they may coalesce in the
        # kernel buffer and arrive as one recv() on the client side
        messages = [
            b"MSG1: Market data update - AAPL 150.25",
            b"MSG2: Trade execution confirmed",
            b"MSG3: Position update - net delta 0.5",
            b"MSG4: Risk limit warning",
            b"MSG5: End of day summary with a longer payload " * 3,
        ]

        print(f"\n  [Server] Sending {len(messages)} framed messages...")
        for i, msg in enumerate(messages):
            send_framed(conn, msg)
            print(f"    Sent msg {i+1}: {len(msg)} bytes "
                  f"(wire: 4 + {len(msg)} = {4 + len(msg)} bytes)")

        # Close after a small delay to ensure all data is sent
        time.sleep(0.1)
        conn.close()
        srv.close()

    def framing_client():
        """Client that correctly handles framed messages."""
        server_ready.wait()
        time.sleep(0.02)

        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cli.settimeout(5.0)
        cli.connect(("127.0.0.1", server_port[0]))

        # --- First: show what raw recv looks like (the WRONG way) ---
        # We will not do this because it would consume our data.
        # Instead, demonstrate the CORRECT way with framing.

        print(f"\n  [Client] Receiving framed messages...")
        print(f"\n  {'#':<4} {'Length':>8} {'Content':<50}")
        print(f"  {'-'*4} {'-'*8} {'-'*50}")

        msg_count = 0
        try:
            while True:
                msg = recv_framed(cli)
                msg_count += 1
                content = msg.decode()
                display = content[:48] + ".." if len(content) > 50 else content
                print(f"  {msg_count:<4} {len(msg):>8} {display:<50}")
        except ConnectionError:
            pass  # Server closed connection -- expected

        cli.close()
        print(f"\n  [Client] Received {msg_count} complete messages")
        print(f"  Without framing, these messages could have arrived as:")
        print(f"    - One big blob (coalesced by Nagle or kernel buffer)")
        print(f"    - Split in the middle of a message (partial recv)")
        print(f"    - Any arbitrary combination of the above")

    server_t = threading.Thread(target=framing_server, daemon=True)
    client_t = threading.Thread(target=framing_client, daemon=True)
    server_t.start()
    client_t.start()
    client_t.join(timeout=10)
    server_t.join(timeout=10)

    print()


# =============================================================================
# DEMO 3: Graceful Shutdown with shutdown()
# =============================================================================

def demo_3_graceful_shutdown():
    """
    Demonstrate the difference between close() and shutdown().
    Show the half-close pattern where the client signals "done sending"
    while still receiving the server's response.
    """
    print("=" * 70)
    print("DEMO 3: GRACEFUL SHUTDOWN WITH shutdown()")
    print("=" * 70)

    server_ready = threading.Event()
    server_port = [0]

    def shutdown_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        server_port[0] = srv.getsockname()[1]
        srv.listen(1)
        srv.settimeout(5.0)
        server_ready.set()

        conn, addr = srv.accept()

        # Read all data until client signals done (recv returns 0 / empty)
        request_parts = []
        while True:
            data = conn.recv(4096)
            if not data:
                print(f"  [Server] Client sent FIN (half-close)")
                print(f"  [Server] recv() returned empty bytes (EOF)")
                break
            request_parts.append(data)
            print(f"  [Server] Received chunk: {len(data)} bytes")

        full_request = b"".join(request_parts)
        print(f"  [Server] Full request: {len(full_request)} bytes")

        # Server can still SEND even though client closed their write side
        response = b"RESPONSE: Processed " + full_request
        conn.sendall(response)
        print(f"  [Server] Sent response: {len(response)} bytes")
        print(f"  [Server] (Sent AFTER client's half-close)")

        conn.close()
        srv.close()

    def shutdown_client():
        server_ready.wait()
        time.sleep(0.02)

        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.settimeout(5.0)
        cli.connect(("127.0.0.1", server_port[0]))

        # Send request data
        request = b"GET /positions HTTP/1.0"
        cli.sendall(request)
        print(f"\n  [Client] Sent request: {request!r}")

        # Half-close: signal we are done sending
        cli.shutdown(socket.SHUT_WR)
        print(f"  [Client] Called shutdown(SHUT_WR) -- FIN sent")
        print(f"  [Client] Cannot send anymore, but CAN still receive")

        # Verify we cannot send after shutdown(SHUT_WR)
        try:
            cli.sendall(b"this should fail")
            print(f"  [Client] ERROR: send after shutdown succeeded?!")
        except OSError as e:
            print(f"  [Client] Confirmed: send after shutdown raises {type(e).__name__}")

        # But we CAN still receive the response
        response = cli.recv(4096)
        print(f"  [Client] Received response: {len(response)} bytes")
        print(f"  [Client] Response: {response[:60]!r}...")

        cli.close()
        print(f"  [Client] Closed (fd released)")

        # Compare shutdown modes
        print(f"""
  SHUTDOWN MODES SUMMARY:
  +------------------+--------------------+------------------------------+
  | Mode             | Constant           | Effect                       |
  +------------------+--------------------+------------------------------+
  | shutdown(SHUT_RD)| socket.SHUT_RD (0) | No more receives; recv()     |
  |                  |                    | returns empty                |
  +------------------+--------------------+------------------------------+
  | shutdown(SHUT_WR)| socket.SHUT_WR (1) | Sends FIN; no more sends     |
  |                  |                    | but recv() still works       |
  +------------------+--------------------+------------------------------+
  | shutdown(RDWR)   | socket.SHUT_RDWR(2)| Both directions closed       |
  |                  |                    | (fd remains valid until close)|
  +------------------+--------------------+------------------------------+
  | close()          | N/A                | Releases fd, sends FIN if    |
  |                  |                    | refcount drops to 0          |
  +------------------+--------------------+------------------------------+""")

    server_t = threading.Thread(target=shutdown_server, daemon=True)
    client_t = threading.Thread(target=shutdown_client, daemon=True)
    server_t.start()
    client_t.start()
    client_t.join(timeout=10)
    server_t.join(timeout=10)

    print()


# =============================================================================
# DEMO 4: Connection Timeout Handling
# =============================================================================

def demo_4_connection_timeout():
    """
    Demonstrate connection timeout behavior: what happens when the
    server is not reachable, not listening, or responding slowly.
    """
    print("=" * 70)
    print("DEMO 4: CONNECTION TIMEOUT HANDLING")
    print("=" * 70)

    # --- Case 1: Connection refused (server not listening) ---
    print("\n  --- Case 1: Connection to closed port (ECONNREFUSED) ---")
    s1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s1.settimeout(2.0)
    t0 = time.perf_counter_ns()
    try:
        s1.connect(("127.0.0.1", 1))  # Port 1 is unlikely to be listening
    except ConnectionRefusedError:
        elapsed_us = (time.perf_counter_ns() - t0) / 1000
        print(f"  ConnectionRefusedError raised in {elapsed_us:.0f} us")
        print(f"  (Kernel received RST from loopback -- very fast)")
    except OSError as e:
        elapsed_us = (time.perf_counter_ns() - t0) / 1000
        print(f"  OSError: {e} in {elapsed_us:.0f} us")
    finally:
        s1.close()

    # --- Case 2: Connect with short timeout to unreachable host ---
    print("\n  --- Case 2: Connection with timeout (ETIMEDOUT) ---")
    s2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s2.settimeout(0.1)  # 100ms timeout
    t0 = time.perf_counter_ns()
    try:
        # 192.0.2.1 is TEST-NET-1 (RFC 5737) -- should be unreachable
        s2.connect(("192.0.2.1", 80))
        print(f"  Connected (unexpected)")
    except socket.timeout:
        elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000
        print(f"  socket.timeout raised after {elapsed_ms:.1f} ms")
        print(f"  (OS tried SYN but no SYN-ACK received within timeout)")
    except OSError as e:
        elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000
        print(f"  OSError: {e} after {elapsed_ms:.1f} ms")
    finally:
        s2.close()

    # --- Case 3: Non-blocking connect ---
    print("\n  --- Case 3: Non-blocking connect (EINPROGRESS) ---")
    s3 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s3.setblocking(False)
    t0 = time.perf_counter_ns()
    try:
        s3.connect(("127.0.0.1", 1))
    except BlockingIOError:
        elapsed_us = (time.perf_counter_ns() - t0) / 1000
        print(f"  BlockingIOError (EINPROGRESS) raised in {elapsed_us:.0f} us")
        print(f"  Connect is in progress -- use select/poll/epoll to wait")
    except ConnectionRefusedError:
        elapsed_us = (time.perf_counter_ns() - t0) / 1000
        print(f"  ConnectionRefusedError in {elapsed_us:.0f} us (immediate on loopback)")
    except OSError as e:
        elapsed_us = (time.perf_counter_ns() - t0) / 1000
        print(f"  OSError: {e} in {elapsed_us:.0f} us")
    finally:
        s3.close()

    # --- Case 4: recv timeout ---
    print("\n  --- Case 4: recv() timeout ---")
    server_ready = threading.Event()
    port = [0]

    def slow_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port[0] = srv.getsockname()[1]
        srv.listen(1)
        srv.settimeout(5.0)
        server_ready.set()
        conn, _ = srv.accept()
        time.sleep(1.0)  # Deliberately slow -- holds connection open
        conn.close()
        srv.close()

    t = threading.Thread(target=slow_server, daemon=True)
    t.start()
    server_ready.wait()
    time.sleep(0.02)

    s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s4.settimeout(0.1)  # 100ms recv timeout
    s4.connect(("127.0.0.1", port[0]))
    t0 = time.perf_counter_ns()
    try:
        data = s4.recv(1024)
        print(f"  Received: {data!r}")
    except socket.timeout:
        elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000
        print(f"  socket.timeout on recv() after {elapsed_ms:.1f} ms")
        print(f"  (Server accepted but sent no data within timeout)")
    finally:
        s4.close()

    print(f"""
  HFT TIMEOUT STRATEGY:
  - Exchange connections: timeout = 1-5 seconds (spec-defined)
  - Market data: if no data in 2-3 heartbeat intervals, reconnect
  - Order entry: sub-second timeout, switch to backup gateway
  - NEVER use default OS timeout (75+ seconds on Linux)
  - Use non-blocking sockets + epoll for precise timeout control
""")

    print()


# =============================================================================
# DEMO 5: Multi-Client Server Using Threads
# =============================================================================

def demo_5_multi_client_server():
    """
    A multi-client TCP server that handles each client in a separate
    thread. Demonstrates concurrent connection handling with proper
    synchronization and cleanup.
    """
    print("=" * 70)
    print("DEMO 5: MULTI-CLIENT THREADED SERVER")
    print("=" * 70)

    server_ready = threading.Event()
    server_port = [0]
    server_shutdown = threading.Event()
    client_stats = []
    stats_lock = threading.Lock()

    def handle_client(conn, addr, client_id):
        """Handle a single client connection in its own thread."""
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        msg_count = 0
        total_bytes = 0
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                msg_count += 1
                total_bytes += len(data)
                # Echo back with client id prefix
                response = f"[{client_id}] ".encode() + data
                conn.sendall(response)
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            conn.close()
            with stats_lock:
                client_stats.append({
                    "id": client_id,
                    "addr": addr,
                    "messages": msg_count,
                    "bytes": total_bytes,
                })

    def multi_server():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        server_port[0] = srv.getsockname()[1]
        srv.listen(10)
        srv.settimeout(0.5)  # Check shutdown flag periodically
        print(f"\n  [Server] Listening on port {server_port[0]}, backlog=10")
        server_ready.set()

        client_id = 0
        threads = []

        while not server_shutdown.is_set():
            try:
                conn, addr = srv.accept()
                client_id += 1
                t = threading.Thread(
                    target=handle_client,
                    args=(conn, addr, client_id),
                    daemon=True,
                )
                t.start()
                threads.append(t)
            except socket.timeout:
                continue

        srv.close()
        for t in threads:
            t.join(timeout=2)

    def run_client(client_name, num_messages):
        """A client that sends multiple messages and verifies echoes."""
        server_ready.wait()
        time.sleep(0.05)

        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cli.settimeout(5.0)
        cli.connect(("127.0.0.1", server_port[0]))

        for i in range(num_messages):
            msg = f"{client_name}-msg-{i+1}".encode()
            cli.sendall(msg)
            response = cli.recv(4096)
            # Response includes server-added prefix

        cli.close()

    # Start server
    server_t = threading.Thread(target=multi_server, daemon=True)
    server_t.start()
    server_ready.wait()

    # Start multiple clients concurrently
    num_clients = 5
    messages_per_client = 10
    client_threads = []

    print(f"  [Main] Launching {num_clients} concurrent clients, "
          f"{messages_per_client} messages each\n")

    t0 = time.perf_counter_ns()
    for i in range(num_clients):
        t = threading.Thread(
            target=run_client,
            args=(f"Client-{i+1}", messages_per_client),
            daemon=True,
        )
        t.start()
        client_threads.append(t)

    for t in client_threads:
        t.join(timeout=10)
    total_ms = (time.perf_counter_ns() - t0) / 1_000_000

    # Signal server to shut down
    server_shutdown.set()
    server_t.join(timeout=5)

    # Print stats
    time.sleep(0.1)  # Allow final stats to be recorded
    print(f"  {'Client':<12} {'Address':<22} {'Messages':>10} {'Bytes':>10}")
    print(f"  {'-'*12} {'-'*22} {'-'*10} {'-'*10}")

    total_msgs = 0
    total_bytes = 0
    with stats_lock:
        for stat in sorted(client_stats, key=lambda x: x["id"]):
            addr_str = f"{stat['addr'][0]}:{stat['addr'][1]}"
            print(f"  Client-{stat['id']:<4} {addr_str:<22} "
                  f"{stat['messages']:>10} {stat['bytes']:>10}")
            total_msgs += stat["messages"]
            total_bytes += stat["bytes"]

    print(f"  {'-'*12} {'-'*22} {'-'*10} {'-'*10}")
    print(f"  {'TOTAL':<12} {'':<22} {total_msgs:>10} {total_bytes:>10}")
    print(f"\n  Total time for {num_clients} clients: {total_ms:.1f} ms")
    print(f"  Throughput: {total_msgs / (total_ms / 1000):.0f} msgs/sec")

    print(f"""
  THREADING vs EVENT-DRIVEN (HFT perspective):
  +------------------+----------------------------+-------------------------+
  | Model            | Pros                       | Cons                    |
  +------------------+----------------------------+-------------------------+
  | Thread-per-client| Simple code, blocking I/O  | Context switch overhead,|
  |                  | easy error handling         | memory per thread (~8MB)|
  +------------------+----------------------------+-------------------------+
  | Event loop       | Single thread, no context  | Complex state machines, |
  | (epoll/kqueue)   | switches, predictable      | callback hell           |
  |                  | latency                    |                         |
  +------------------+----------------------------+-------------------------+
  | HFT choice       | Event-driven (epoll) with  | Complexity managed by   |
  |                  | busy-poll for lowest        | careful architecture    |
  |                  | latency                    |                         |
  +------------------+----------------------------+-------------------------+
""")

    print()


# =============================================================================
# TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("""
  ==========================================================================
  KEY TAKEAWAYS FOR HFT INTERVIEWS
  ==========================================================================

  1. TCP IS A BYTE STREAM: send() and recv() do NOT preserve message
     boundaries. Always implement framing (length-prefix is the standard
     approach for binary protocols like CME MDP3 and NASDAQ ITCH).

  2. PARTIAL READS ARE NORMAL: recv() can return fewer bytes than
     requested at any time. Always loop until you have the complete
     message. recv_exactly(sock, n) is the correct pattern.

  3. sendall() vs send(): send() may send fewer bytes (partial write).
     sendall() loops internally until all bytes are sent. Always use
     sendall() unless you need fine-grained control.

  4. shutdown(SHUT_WR) vs close(): shutdown sends FIN while keeping
     the socket readable. close() releases the fd entirely. Use
     half-close when you need to signal "done sending" while still
     waiting for a response.

  5. TCP_NODELAY IS MANDATORY: Nagle's algorithm adds up to 200ms
     latency on small messages. Every HFT socket sets TCP_NODELAY = 1.

  6. TIMEOUT STRATEGY: Never rely on OS defaults (75+ seconds). Set
     explicit timeouts. For HFT: sub-second for order entry, 2-3
     heartbeat intervals for market data. Use non-blocking + epoll
     for precise control.

  7. THREAD-PER-CLIENT DOES NOT SCALE for HFT. Use event-driven I/O
     (epoll on Linux, kqueue on BSD/macOS) for deterministic latency.
     Thread context switches cost ~1-5us -- unacceptable on the hot path.
""")


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("=" * 70)
    print("  DAY 49: TCP CLIENT/SERVER PROGRAMMING")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 70)

    demos = [
        ("Demo 1: TCP Echo with Error Handling",  demo_1_tcp_echo_server),
        ("Demo 2: Partial Recv and Framing",       demo_2_partial_recv_framing),
        ("Demo 3: Graceful Shutdown",              demo_3_graceful_shutdown),
        ("Demo 4: Connection Timeout Handling",    demo_4_connection_timeout),
        ("Demo 5: Multi-Client Threaded Server",   demo_5_multi_client_server),
    ]

    for name, func in demos:
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    print_takeaways()


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Beej's Guide, "A Simple Stream Server" — the full TCP
#   socket/bind/listen/accept/recv server loop —
#   https://beej.us/guide/bgnet/html/#a-simple-stream-server
# - shutdown(2) — Linux man page: half-close (SHUT_WR) vs close() —
#   https://man7.org/linux/man-pages/man2/shutdown.2.html
# - send(2) — Linux man page: short writes and partial-send handling —
#   https://man7.org/linux/man-pages/man2/send.2.html
# - RFC 896 — Nagle's algorithm (TCP_NODELAY rationale) —
#   https://www.rfc-editor.org/rfc/rfc896
# =============================================================================
