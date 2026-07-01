"""
Exercise -- Day 52: TCP Deep Dive
===================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_52.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why must TCP_NODELAY ALWAYS be enabled in HFT systems?
    A) It increases the maximum segment size (MSS) for larger payloads
    B) It disables Nagle's algorithm, which otherwise buffers small writes
       and waits up to 200ms before sending -- adding unacceptable latency
       to every order and quote message
    C) It enables TCP Fast Open for faster connection setup
    D) It disables checksums to reduce CPU overhead

Q2: What causes the infamous "200ms latency trap" in TCP connections?
    A) DNS resolution timeout defaults to 200ms
    B) The interaction between Nagle's algorithm (sender buffers small
       writes waiting for ACK) and delayed ACK (receiver waits 40-200ms
       before ACKing) -- each side waits for the other
    C) TCP's maximum retransmission timeout is 200ms
    D) The kernel's socket buffer flush interval is 200ms

Q3: How long does a TCP socket remain in TIME_WAIT state, and why?
    A) 30 seconds, to allow the OS to reclaim resources
    B) 2 * MSL (typically 60 seconds), to ensure delayed duplicate
       segments from the old connection expire and cannot corrupt a new
       connection on the same 4-tuple
    C) 10 seconds, as a courtesy to the peer
    D) Until the process exits, to prevent port reuse

Q4: After the connection initiator calls close() and receives an ACK for
    its FIN, but has NOT yet received the peer's FIN, the socket is in
    which TCP state?
    A) CLOSE_WAIT
    B) LAST_ACK
    C) FIN_WAIT_2
    D) CLOSING

Q5: In TCP slow start, the initial congestion window (ICV) is typically
    10 segments (since Linux 2.6.39). Why does this matter for HFT?
    A) It does not matter -- HFT uses UDP exclusively
    B) The first burst of data on a new connection is limited to ~14KB
       (10 * 1460 bytes). If an HFT system creates connections per-trade,
       the first message burst may be throttled by the small initial window
    C) It only affects file downloads over 1GB
    D) The initial window only applies to connections over public internet

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Nagle's algorithm (RFC 896) coalesces small writes: it holds data
        if there is unacknowledged data in flight AND the write is smaller
        than MSS. In HFT, every order is a small message (~100 bytes).
        With Nagle on, the second order would be held until the first is
        ACKed -- adding round-trip latency. TCP_NODELAY = 1 disables
        Nagle, sending every write() immediately as its own segment.

Q2 = B  Nagle says: "don't send small data if previous data is unACKed."
        Delayed ACK says: "don't ACK immediately, wait up to 200ms for
        piggyback opportunity." When a sender writes a small message and
        the receiver has nothing to send back, the sender waits for the
        ACK (Nagle), and the receiver waits to piggyback (delayed ACK).
        The deadlock resolves when delayed ACK's 200ms timer fires. This
        is why TCP_NODELAY is mandatory in latency-sensitive systems.

Q3 = B  TIME_WAIT lasts 2 * MSL (Maximum Segment Lifetime), typically
        60 seconds on Linux (MSL=30s). It exists to: (1) ensure the final
        ACK reaches the peer (if lost, the peer retransmits FIN and the
        TIME_WAIT socket re-sends ACK), and (2) let old duplicate segments
        expire so they cannot be misdelivered to a new connection reusing
        the same source/dest IP:port 4-tuple.

Q4 = C  FIN_WAIT_2: the initiator has sent FIN, received ACK for it, and
        now waits for the peer's FIN. CLOSE_WAIT (A) is the peer's state
        after receiving the initiator's FIN. LAST_ACK (B) is after the
        peer sends its own FIN. CLOSING (D) occurs when both sides send
        FIN simultaneously before receiving each other's FIN.

Q5 = B  IW=10 means a fresh TCP connection can only send ~14KB before it
        must wait for ACKs. If an HFT system reconnects per-trade or
        per-session, the first burst of market data or orders is throttled.
        Long-lived connections grow their cwnd and are not affected. This
        is another reason to use persistent connections and connection
        pools in HFT.
"""

import socket
import time
import threading
import struct
import os
import sys
import subprocess
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"

# =============================================================================
# EXERCISE 1: TCP State Machine Validator
# =============================================================================
def exercise_1():
    """
    TODO: Implement a TCP state machine validator.

    The TCP state machine has 11 states:
        CLOSED, LISTEN, SYN_SENT, SYN_RECEIVED, ESTABLISHED,
        FIN_WAIT_1, FIN_WAIT_2, CLOSE_WAIT, CLOSING, LAST_ACK, TIME_WAIT

    Events (inputs):
        "passive_open", "active_open", "recv_syn", "recv_syn_ack",
        "recv_ack", "recv_fin", "close", "recv_rst", "timeout"

    Steps:
        1. Define a dict mapping (current_state, event) -> next_state for
           all valid TCP transitions.
        2. Implement validate_sequence(events) that takes a list of events,
           starts in CLOSED, and returns a list of (event, old_state, new_state)
           tuples. Raise ValueError on invalid transitions.
        3. Test with these scenarios:
            a) Normal client: ["active_open", "recv_syn_ack", "recv_ack"]
               -> should reach ESTABLISHED
            b) Normal server: ["passive_open", "recv_syn", "recv_ack"]
               -> should reach ESTABLISHED
            c) Client close: from ESTABLISHED, ["close", "recv_ack", "recv_fin",
               "recv_ack"] -> TIME_WAIT -> (timeout) -> CLOSED
            d) Simultaneous close: from ESTABLISHED, ["close", "recv_fin",
               "recv_ack"] -> should reach TIME_WAIT
        4. Return a dict with results for each scenario.
    """
    pass


# =============================================================================
# EXERCISE 2: Nagle vs TCP_NODELAY Latency Benchmark
# =============================================================================
def exercise_2():
    """
    TODO: Measure the latency impact of Nagle's algorithm vs TCP_NODELAY.

    Steps:
        1. Create a TCP server socket on localhost (127.0.0.1) that:
            - Accepts one connection
            - Echoes back every message it receives
        2. Create a TCP client that:
            - Connects to the server
            - Sends 100 small messages (64 bytes each) one at a time
            - Measures round-trip time for each send+recv
        3. Run this test twice:
            a) With Nagle ON (TCP_NODELAY=0) -- the default
            b) With Nagle OFF (TCP_NODELAY=1)
        4. Return a dict with:
            - "nagle_on_mean_us": mean RTT with Nagle on (microseconds)
            - "nagle_off_mean_us": mean RTT with Nagle off (microseconds)
            - "speedup": nagle_on_mean / nagle_off_mean
            - "nagle_on_p99_us": p99 RTT with Nagle on
            - "nagle_off_p99_us": p99 RTT with Nagle off

    Hint: Use threading for the server. On loopback, the Nagle effect
    may be subtle since ACKs are fast. The delayed ACK interaction is
    more visible with a request-response pattern where the responder
    does a small write followed by another small write.
    """
    pass


# =============================================================================
# EXERCISE 3: TIME_WAIT State Counter
# =============================================================================
def exercise_3():
    """
    TODO: Demonstrate TIME_WAIT accumulation from rapid connect/close cycles.

    Steps:
        1. Create a TCP server on localhost.
        2. Rapidly create 50 client connections, send a byte, then close
           (client initiates close first to enter TIME_WAIT).
        3. After all connections are closed, count TIME_WAIT sockets:
            - On Linux: parse /proc/net/tcp or use `ss -tan state time-wait`
            - On macOS: use `netstat -an -p tcp` and count TIME_WAIT lines
            - Fallback: use `netstat -an` and grep for TIME_WAIT
        4. Return a dict with:
            - "connections_made": number of connections created
            - "time_wait_count": number of TIME_WAIT sockets observed
            - "server_port": the port used
            - "time_wait_duration_s": expected TIME_WAIT duration (2*MSL)
            - "hft_impact": string explaining why this matters for HFT

    Note: TIME_WAIT sockets from this test should be on 127.0.0.1:port.
    The count may be less than 50 if the OS reuses ports aggressively.
    """
    pass


# =============================================================================
# EXERCISE 4: TCP Connection Parameter Inspector
# =============================================================================
def exercise_4():
    """
    TODO: Connect to localhost and inspect all TCP socket options.

    Steps:
        1. Create a TCP server on localhost.
        2. Connect a client to it.
        3. On the connected client socket, read and report:
            - TCP_NODELAY (Nagle)
            - TCP_MAXSEG (MSS)
            - SO_RCVBUF, SO_SNDBUF
            - SO_KEEPALIVE
            - SO_REUSEADDR
            - TCP_KEEPINTVL, TCP_KEEPCNT (if available on platform)
            - SO_LINGER
            - TCP_INFO (Linux only -- contains RTT, cwnd, ssthresh, etc.)
        4. Apply HFT-optimal settings (TCP_NODELAY=1, large buffers, etc.)
           and re-read to confirm.
        5. Return a dict with:
            - "default_options": dict of option values before tuning
            - "tuned_options": dict of option values after HFT tuning
            - "changes": list of (option, before, after) tuples

    Note: Some options are platform-specific. Handle gracefully with try/except.
    """
    pass


# =============================================================================
# EXERCISE 5: Congestion Window Growth Simulation
# =============================================================================
def exercise_5():
    """
    TODO: Simulate TCP congestion window (cwnd) growth through slow start
    and congestion avoidance phases.

    Steps:
        1. Simulate cwnd growth with these parameters:
            - Initial window: IW = 10 segments (10 MSS)
            - MSS = 1460 bytes
            - ssthresh (slow start threshold) = 65535 bytes
            - Simulate 30 RTTs of transmission
        2. For each RTT:
            - If cwnd < ssthresh: SLOW START -- cwnd doubles each RTT
              (cwnd += cwnd, i.e., exponential growth)
            - If cwnd >= ssthresh: CONGESTION AVOIDANCE -- cwnd grows
              by ~1 MSS per RTT (cwnd += MSS, i.e., linear growth)
        3. Simulate a packet loss at RTT 15:
            - Record cwnd at loss as "cwnd_at_loss"
            - Set ssthresh = cwnd_at_loss / 2
            - Reset cwnd to 1 MSS (TCP Reno behavior)
            - Resume growth from new cwnd with new ssthresh
        4. Return a dict with:
            - "cwnd_history": list of cwnd values (in bytes) at each RTT
            - "phase_history": list of phase names at each RTT
            - "cwnd_at_loss": cwnd when loss occurred (bytes)
            - "new_ssthresh": ssthresh after loss
            - "max_cwnd_bytes": maximum cwnd achieved
            - "max_throughput_mbps": max_cwnd / (assumed 1ms RTT) in Mbps
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """TCP state machine validator."""

    # TCP state transition table: (state, event) -> next_state
    transitions = {
        # Connection setup -- client side
        ("CLOSED", "active_open"):       "SYN_SENT",
        ("SYN_SENT", "recv_syn_ack"):    "ESTABLISHED",
        ("SYN_SENT", "recv_syn"):        "SYN_RECEIVED",

        # Connection setup -- server side
        ("CLOSED", "passive_open"):      "LISTEN",
        ("LISTEN", "recv_syn"):          "SYN_RECEIVED",
        ("SYN_RECEIVED", "recv_ack"):    "ESTABLISHED",

        # Simultaneous open
        ("SYN_SENT", "recv_syn"):        "SYN_RECEIVED",
        ("SYN_RECEIVED", "recv_ack"):    "ESTABLISHED",

        # Connection teardown -- initiator (active close)
        ("ESTABLISHED", "close"):        "FIN_WAIT_1",
        ("FIN_WAIT_1", "recv_ack"):      "FIN_WAIT_2",
        ("FIN_WAIT_2", "recv_fin"):      "TIME_WAIT",
        ("TIME_WAIT", "timeout"):        "CLOSED",

        # Connection teardown -- responder (passive close)
        ("ESTABLISHED", "recv_fin"):     "CLOSE_WAIT",
        ("CLOSE_WAIT", "close"):         "LAST_ACK",
        ("LAST_ACK", "recv_ack"):        "CLOSED",

        # Simultaneous close
        ("FIN_WAIT_1", "recv_fin"):      "CLOSING",
        ("CLOSING", "recv_ack"):         "TIME_WAIT",

        # FIN_WAIT_1 shortcut: receive FIN+ACK together
        ("FIN_WAIT_1", "recv_fin_ack"):  "TIME_WAIT",

        # Reset from any state
        ("SYN_SENT", "recv_rst"):        "CLOSED",
        ("SYN_RECEIVED", "recv_rst"):    "CLOSED",
        ("ESTABLISHED", "recv_rst"):     "CLOSED",
        ("FIN_WAIT_1", "recv_rst"):      "CLOSED",
        ("FIN_WAIT_2", "recv_rst"):      "CLOSED",
        ("CLOSE_WAIT", "recv_rst"):      "CLOSED",

        # Listen close
        ("LISTEN", "close"):             "CLOSED",

        # SYN_SENT close
        ("SYN_SENT", "close"):           "CLOSED",
    }

    def validate_sequence(events, start_state="CLOSED"):
        """Validate a sequence of events against the TCP state machine."""
        state = start_state
        trace = []
        for event in events:
            key = (state, event)
            if key not in transitions:
                raise ValueError(
                    f"Invalid transition: ({state}, {event}) -- "
                    f"no valid transition from state {state} on event {event}"
                )
            new_state = transitions[key]
            trace.append((event, state, new_state))
            state = new_state
        return trace, state

    # Test scenarios
    scenarios = {}

    # a) Normal client handshake
    events_a = ["active_open", "recv_syn_ack"]
    trace_a, final_a = validate_sequence(events_a)
    scenarios["client_handshake"] = {
        "events": events_a, "trace": trace_a, "final_state": final_a
    }

    # b) Normal server handshake
    events_b = ["passive_open", "recv_syn", "recv_ack"]
    trace_b, final_b = validate_sequence(events_b)
    scenarios["server_handshake"] = {
        "events": events_b, "trace": trace_b, "final_state": final_b
    }

    # c) Client-initiated close (full teardown)
    events_c = ["close", "recv_ack", "recv_fin", "timeout"]
    trace_c, final_c = validate_sequence(events_c, start_state="ESTABLISHED")
    scenarios["client_close"] = {
        "events": events_c, "trace": trace_c, "final_state": final_c
    }

    # d) Simultaneous close
    events_d = ["close", "recv_fin", "recv_ack"]
    trace_d, final_d = validate_sequence(events_d, start_state="ESTABLISHED")
    scenarios["simultaneous_close"] = {
        "events": events_d, "trace": trace_d, "final_state": final_d
    }

    # e) Invalid transition test
    try:
        validate_sequence(["recv_ack"], start_state="CLOSED")
        scenarios["invalid"] = {"caught": False}
    except ValueError as e:
        scenarios["invalid"] = {"caught": True, "error": str(e)}

    print("  TCP State Machine Validation:")
    for name, info in scenarios.items():
        if name == "invalid":
            print(f"\n  Scenario: {name}")
            print(f"    Invalid transition caught: {info['caught']}")
            if info['caught']:
                print(f"    Error: {info['error']}")
            continue
        print(f"\n  Scenario: {name}")
        print(f"    {'Event':<20} {'From':<16} {'To':<16}")
        print(f"    {'-' * 52}")
        for event, old, new in info["trace"]:
            print(f"    {event:<20} {old:<16} {new:<16}")
        print(f"    Final state: {info['final_state']}")

    return scenarios


def _echo_server(server_sock, num_clients=1):
    """Simple echo server for benchmarks."""
    for _ in range(num_clients):
        conn, _ = server_sock.accept()
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                conn.sendall(data)
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            conn.close()


def solution_2():
    """Benchmark Nagle vs TCP_NODELAY latency."""
    msg_size = 64
    num_messages = 100
    msg = b"X" * msg_size

    results = {}

    for label, nodelay_val in [("nagle_on", 0), ("nagle_off", 1)]:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)

        # Server echoes in a thread
        srv_thread = threading.Thread(target=_echo_server, args=(server, 1))
        srv_thread.daemon = True
        srv_thread.start()

        # Client
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, nodelay_val)
        client.connect(("127.0.0.1", port))

        # Also set nodelay on server side via accepted socket indirectly
        # (server thread already accepted; for this test, client-side matters most)

        rtts = []
        for _ in range(num_messages):
            t0 = time.perf_counter()
            client.sendall(msg)
            resp = b""
            while len(resp) < msg_size:
                chunk = client.recv(msg_size - len(resp))
                if not chunk:
                    break
                resp += chunk
            elapsed_us = (time.perf_counter() - t0) * 1e6
            rtts.append(elapsed_us)

        client.close()
        server.close()
        srv_thread.join(timeout=2)

        rtts.sort()
        n = len(rtts)
        results[label] = {
            "mean_us": round(sum(rtts) / n, 2),
            "median_us": round(rtts[n // 2], 2),
            "p99_us": round(rtts[int(n * 0.99)], 2),
            "min_us": round(rtts[0], 2),
            "max_us": round(rtts[-1], 2),
        }

    speedup = (results["nagle_on"]["mean_us"] / results["nagle_off"]["mean_us"]
               if results["nagle_off"]["mean_us"] > 0 else float("inf"))

    output = {
        "nagle_on_mean_us": results["nagle_on"]["mean_us"],
        "nagle_off_mean_us": results["nagle_off"]["mean_us"],
        "speedup": round(speedup, 2),
        "nagle_on_p99_us": results["nagle_on"]["p99_us"],
        "nagle_off_p99_us": results["nagle_off"]["p99_us"],
    }

    print(f"  Nagle vs TCP_NODELAY ({num_messages} messages of {msg_size} bytes):")
    print(f"  {'Metric':<16} {'Nagle ON':>12} {'Nagle OFF':>12}")
    print(f"  {'-' * 42}")
    for metric in ["mean_us", "median_us", "p99_us", "min_us", "max_us"]:
        print(f"  {metric:<16} {results['nagle_on'][metric]:>12.2f} "
              f"{results['nagle_off'][metric]:>12.2f}")
    print(f"\n  Speedup (mean): {speedup:.2f}x")
    print(f"\n  Note: On loopback, ACKs return quickly so the Nagle+delayed ACK")
    print(f"  deadlock may not trigger. On a real network with 50-200us RTT,")
    print(f"  Nagle can add 40-200ms of delay (delayed ACK timer).")
    return output


def solution_3():
    """Demonstrate TIME_WAIT accumulation."""
    num_connections = 50

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(num_connections + 5)

    # Server thread: accept and let client close first
    def accept_all(srv, count):
        conns = []
        for _ in range(count):
            try:
                conn, _ = srv.accept()
                conns.append(conn)
            except OSError:
                break
        # Wait a moment, then close server-side (after client already closed)
        time.sleep(0.5)
        for c in conns:
            try:
                c.close()
            except OSError:
                pass

    srv_thread = threading.Thread(target=accept_all, args=(server, num_connections))
    srv_thread.daemon = True
    srv_thread.start()

    # Client: rapidly connect, send a byte, close
    for i in range(num_connections):
        try:
            c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            c.connect(("127.0.0.1", port))
            c.sendall(b"\x00")
            c.close()  # Client closes first -> client enters TIME_WAIT
        except OSError:
            pass

    # Wait for server to finish accepting
    time.sleep(1.0)

    # Count TIME_WAIT sockets
    tw_count = 0
    try:
        if IS_LINUX:
            result = subprocess.run(
                ["ss", "-tan", "state", "time-wait"],
                capture_output=True, text=True, timeout=5
            )
            # Count lines matching our port
            for line in result.stdout.splitlines():
                if str(port) in line:
                    tw_count += 1
        else:
            # macOS / fallback
            result = subprocess.run(
                ["netstat", "-an", "-p", "tcp"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if "TIME_WAIT" in line and str(port) in line:
                    tw_count += 1
    except (subprocess.TimeoutExpired, FileNotFoundError):
        # Fallback: generic netstat
        try:
            result = subprocess.run(
                ["netstat", "-an"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if "TIME_WAIT" in line and str(port) in line:
                    tw_count += 1
        except Exception:
            tw_count = -1  # Could not determine

    server.close()
    srv_thread.join(timeout=2)

    hft_impact = (
        "Each TIME_WAIT socket occupies kernel memory and a slot in the "
        "connection table for 60 seconds (2*MSL). In HFT, rapidly creating "
        "and tearing down connections (e.g., per-order TCP to exchange) causes "
        "TIME_WAIT accumulation that can exhaust ephemeral ports (default "
        "range: 32768-60999 = ~28K ports). Mitigation: use persistent "
        "connections, enable SO_REUSEADDR, and on Linux consider "
        "tcp_tw_reuse=1 in sysctl."
    )

    output = {
        "connections_made": num_connections,
        "time_wait_count": tw_count,
        "server_port": port,
        "time_wait_duration_s": 60,
        "hft_impact": hft_impact,
    }

    print(f"  TIME_WAIT accumulation test:")
    print(f"    Connections made:      {num_connections}")
    print(f"    Server port:           {port}")
    print(f"    TIME_WAIT observed:    {tw_count}")
    print(f"    Expected duration:     60s (2 * MSL=30s)")
    print(f"\n  HFT impact: {hft_impact}")
    return output


def solution_4():
    """TCP connection parameter inspector."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    # Accept in a thread
    accepted = [None]
    def accept_one(srv):
        conn, _ = srv.accept()
        accepted[0] = conn

    srv_thread = threading.Thread(target=accept_one, args=(server,))
    srv_thread.daemon = True
    srv_thread.start()

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    srv_thread.join(timeout=2)

    # Options to inspect
    option_defs = [
        ("TCP_NODELAY",  socket.IPPROTO_TCP, socket.TCP_NODELAY),
        ("SO_RCVBUF",    socket.SOL_SOCKET,  socket.SO_RCVBUF),
        ("SO_SNDBUF",    socket.SOL_SOCKET,  socket.SO_SNDBUF),
        ("SO_KEEPALIVE", socket.SOL_SOCKET,  socket.SO_KEEPALIVE),
        ("SO_REUSEADDR", socket.SOL_SOCKET,  socket.SO_REUSEADDR),
    ]

    # Platform-specific options
    if hasattr(socket, "TCP_MAXSEG"):
        option_defs.append(("TCP_MAXSEG", socket.IPPROTO_TCP, socket.TCP_MAXSEG))
    if hasattr(socket, "TCP_KEEPINTVL"):
        option_defs.append(("TCP_KEEPINTVL", socket.IPPROTO_TCP, socket.TCP_KEEPINTVL))
    if hasattr(socket, "TCP_KEEPCNT"):
        option_defs.append(("TCP_KEEPCNT", socket.IPPROTO_TCP, socket.TCP_KEEPCNT))

    # Read default options
    default_options = {}
    for name, level, optname in option_defs:
        try:
            val = client.getsockopt(level, optname)
            default_options[name] = val
        except OSError:
            default_options[name] = "N/A"

    # Read SO_LINGER separately (returns struct)
    try:
        linger_data = client.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8)
        l_onoff, l_linger = struct.unpack("ii", linger_data)
        default_options["SO_LINGER"] = {"l_onoff": l_onoff, "l_linger": l_linger}
    except OSError:
        default_options["SO_LINGER"] = "N/A"

    # Try TCP_INFO on Linux
    if IS_LINUX:
        try:
            TCP_INFO = 11
            info = client.getsockopt(socket.IPPROTO_TCP, TCP_INFO, 256)
            # First few fields of struct tcp_info (all u8/u32)
            # state, ca_state, retransmits, probes, backoff, options
            state = info[0]
            default_options["TCP_INFO_state"] = state
            # rto (u32 at offset 8), ato (u32 at offset 12)
            if len(info) >= 16:
                rto, ato = struct.unpack_from("II", info, 8)
                default_options["TCP_INFO_rto_us"] = rto
                default_options["TCP_INFO_ato_us"] = ato
        except OSError:
            pass

    # Apply HFT tuning
    hft_settings = {
        "TCP_NODELAY": (socket.IPPROTO_TCP, socket.TCP_NODELAY, 1),
        "SO_RCVBUF": (socket.SOL_SOCKET, socket.SO_RCVBUF, 212992),
        "SO_SNDBUF": (socket.SOL_SOCKET, socket.SO_SNDBUF, 212992),
        "SO_KEEPALIVE": (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 0),
        "SO_REUSEADDR": (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1),
    }

    for name, (level, optname, val) in hft_settings.items():
        try:
            client.setsockopt(level, optname, val)
        except OSError:
            pass

    # Disable linger
    try:
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                          struct.pack("ii", 0, 0))
    except OSError:
        pass

    # Read tuned options
    tuned_options = {}
    for name, level, optname in option_defs:
        try:
            val = client.getsockopt(level, optname)
            tuned_options[name] = val
        except OSError:
            tuned_options[name] = "N/A"

    try:
        linger_data = client.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8)
        l_onoff, l_linger = struct.unpack("ii", linger_data)
        tuned_options["SO_LINGER"] = {"l_onoff": l_onoff, "l_linger": l_linger}
    except OSError:
        tuned_options["SO_LINGER"] = "N/A"

    # Compute changes
    changes = []
    for name in default_options:
        before = default_options.get(name)
        after = tuned_options.get(name, before)
        if before != after:
            changes.append((name, before, after))

    result = {
        "default_options": default_options,
        "tuned_options": tuned_options,
        "changes": changes,
    }

    print("  TCP Connection Parameter Inspector:")
    print(f"  {'Option':<18} {'Default':>12} {'HFT Tuned':>12}")
    print(f"  {'-' * 44}")
    all_keys = list(dict.fromkeys(
        list(default_options.keys()) + list(tuned_options.keys())
    ))
    for name in all_keys:
        dval = default_options.get(name, "N/A")
        tval = tuned_options.get(name, "N/A")
        if isinstance(dval, dict):
            dval = f"on={dval.get('l_onoff', '?')}"
        if isinstance(tval, dict):
            tval = f"on={tval.get('l_onoff', '?')}"
        changed = " *" if dval != tval else ""
        print(f"  {name:<18} {str(dval):>12} {str(tval):>12}{changed}")

    if changes:
        print(f"\n  Changes applied ({len(changes)}):")
        for name, before, after in changes:
            print(f"    {name}: {before} -> {after}")

    client.close()
    if accepted[0]:
        accepted[0].close()
    server.close()
    return result


def solution_5():
    """Simulate congestion window growth with loss event."""
    mss = 1460  # bytes
    iw = 10 * mss  # initial window: 10 segments
    ssthresh = 65535  # initial slow start threshold (bytes)
    total_rtts = 30
    loss_rtt = 15  # loss occurs at this RTT

    cwnd = iw
    cwnd_history = []
    phase_history = []
    cwnd_at_loss = 0
    new_ssthresh = 0

    for rtt in range(total_rtts):
        # Record state before this RTT
        if cwnd < ssthresh:
            phase = "slow_start"
        else:
            phase = "congestion_avoidance"

        cwnd_history.append(cwnd)
        phase_history.append(phase)

        # Check for loss event
        if rtt == loss_rtt:
            cwnd_at_loss = cwnd
            new_ssthresh = max(cwnd // 2, 2 * mss)  # RFC floor: 2*MSS
            ssthresh = new_ssthresh
            cwnd = mss  # TCP Reno: reset to 1 MSS
            phase_history[-1] = "loss_event"
            continue

        # Grow cwnd
        if cwnd < ssthresh:
            # Slow start: double cwnd each RTT
            # (each ACK increases cwnd by 1 MSS, and we get cwnd/MSS ACKs)
            cwnd = cwnd * 2
        else:
            # Congestion avoidance: increase by ~1 MSS per RTT
            cwnd = cwnd + mss

    max_cwnd = max(cwnd_history)
    # Throughput assuming 1ms RTT: cwnd bytes per 1ms = cwnd * 1000 bytes/sec
    assumed_rtt_ms = 1.0
    max_throughput_bps = (max_cwnd * 8) / (assumed_rtt_ms / 1000)
    max_throughput_mbps = max_throughput_bps / 1e6

    result = {
        "cwnd_history": cwnd_history,
        "phase_history": phase_history,
        "cwnd_at_loss": cwnd_at_loss,
        "new_ssthresh": new_ssthresh,
        "max_cwnd_bytes": max_cwnd,
        "max_throughput_mbps": round(max_throughput_mbps, 2),
    }

    print("  Congestion Window Growth Simulation (TCP Reno):")
    print(f"  MSS={mss}, IW={iw // mss} segments, ssthresh={65535} bytes")
    print(f"  Loss at RTT {loss_rtt}\n")
    print(f"  {'RTT':>4} {'Phase':<24} {'cwnd (bytes)':>14} {'cwnd (segs)':>12} {'ssthresh':>10}")
    print(f"  {'-' * 68}")

    for rtt in range(total_rtts):
        cwnd_val = cwnd_history[rtt]
        phase = phase_history[rtt]
        segs = cwnd_val / mss
        marker = " <-- LOSS" if phase == "loss_event" else ""
        ss = ssthresh if rtt > loss_rtt else 65535
        if rtt == loss_rtt:
            ss = new_ssthresh
        print(f"  {rtt:>4} {phase:<24} {cwnd_val:>14,} {segs:>12.1f} {ss:>10,}{marker}")

    print(f"\n  Loss event at RTT {loss_rtt}:")
    print(f"    cwnd at loss:     {cwnd_at_loss:>10,} bytes ({cwnd_at_loss // mss} segments)")
    print(f"    New ssthresh:     {new_ssthresh:>10,} bytes ({new_ssthresh // mss} segments)")
    print(f"    cwnd after loss:  {mss:>10,} bytes (1 segment -- TCP Reno)")
    print(f"\n  Max cwnd achieved:    {max_cwnd:>10,} bytes ({max_cwnd // mss} segments)")
    print(f"  Max throughput (1ms RTT): {max_throughput_mbps:.2f} Mbps")
    print(f"\n  HFT insight: Slow start limits initial burst to IW={iw // mss} segments")
    print(f"  ({iw:,} bytes). Use persistent connections so cwnd is already grown.")
    print(f"  A single loss event halves ssthresh and resets cwnd to 1 MSS,")
    print(f"  requiring many RTTs to recover -- devastating for HFT throughput.")
    return result


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 52: TCP DEEP DIVE")
    print("=" * 60)

    print("\n--- Solution 1: TCP State Machine Validator ---")
    solution_1()

    print("\n--- Solution 2: Nagle vs TCP_NODELAY Benchmark ---")
    solution_2()

    print("\n--- Solution 3: TIME_WAIT Counter ---")
    solution_3()

    print("\n--- Solution 4: TCP Connection Parameter Inspector ---")
    solution_4()

    print("\n--- Solution 5: Congestion Window Growth Simulation ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
