"""
Exercise -- Day 54: Socket Options
====================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_54.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: After a TCP server closes a connection, the port enters TIME_WAIT for
    up to 2*MSL (typically 60 seconds). Which socket option allows a new
    server to bind to the same port immediately, bypassing TIME_WAIT?
    A) TCP_NODELAY
    B) SO_REUSEADDR
    C) SO_KEEPALIVE
    D) SO_LINGER

Q2: Nagle's algorithm coalesces small TCP segments to reduce overhead. In
    HFT systems, this is almost always disabled. Which socket option
    disables Nagle's algorithm?
    A) TCP_QUICKACK
    B) SO_SNDBUF
    C) TCP_NODELAY
    D) TCP_CORK

Q3: A process calls setsockopt() to set SO_RCVBUF to 65536 bytes on Linux.
    When it reads back the value with getsockopt(), it sees 131072. Why?
    A) The kernel doubles the requested buffer size to account for internal
       bookkeeping overhead
    B) getsockopt() reports the value in bits, not bytes
    C) The kernel rounds up to the nearest page boundary
    D) This is a bug -- the values should match exactly

Q4: Which of the following best describes the interaction between
    TCP_NODELAY and TCP_QUICKACK on Linux?
    A) They are mutually exclusive -- setting one disables the other
    B) TCP_NODELAY disables Nagle (send side), TCP_QUICKACK disables
       delayed ACKs (receive side) -- both reduce latency and can be
       used together
    C) TCP_QUICKACK is a Windows-only option
    D) TCP_NODELAY affects the receive path, TCP_QUICKACK affects the send path

Q5: In HFT networking, IP_TOS is used to set the DSCP (Differentiated
    Services Code Point) field. What is the primary purpose of this?
    A) Encrypting the packet payload for security
    B) Marking packets with a traffic class so network switches and routers
       can apply priority queuing (e.g., placing trading traffic in a
       low-latency queue)
    C) Compressing the IP header to reduce serialization delay
    D) Enabling TCP fast open for reduced handshake latency

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  SO_REUSEADDR allows binding to a local address that is in TIME_WAIT.
        Without it, bind() fails with EADDRINUSE if the previous socket on
        that port has not fully closed. Critical for rapid server restarts.

Q2 = C  TCP_NODELAY disables Nagle's algorithm, causing each send() to push
        data immediately rather than waiting to coalesce small writes. In
        HFT, every microsecond counts, so Nagle is always disabled.
        TCP_CORK holds data until explicitly uncorked -- different mechanism.

Q3 = A  On Linux, the kernel doubles the value passed to setsockopt() for
        SO_SNDBUF and SO_RCVBUF. The extra space is reserved for internal
        sk_buff metadata and bookkeeping. This is documented in tcp(7).

Q4 = B  TCP_NODELAY operates on the send path (disables Nagle), while
        TCP_QUICKACK operates on the receive path (disables delayed ACKs).
        In latency-sensitive applications, both should be enabled to
        minimize delay in both directions.

Q5 = B  The DSCP field (formerly TOS) allows tagging packets with a
        priority class. Network infrastructure can then apply differentiated
        queuing -- e.g., placing market data or order traffic in a strict
        priority queue with lower latency than best-effort traffic.
"""

import socket
import struct
import time
import threading
import sys
import errno
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Enumerate Socket Options
# =============================================================================
# Create a TCP socket and read the current values of common socket options.
# Return a dict mapping option name (str) to its current value (int).
# Options to query: SO_REUSEADDR, SO_KEEPALIVE, SO_SNDBUF, SO_RCVBUF,
# SO_LINGER, TCP_NODELAY, SO_RCVTIMEO (if available).

def exercise_1():
    """
    Create a TCP socket, query common socket options, and return their values.

    Returns:
        dict: mapping option name -> current value, e.g.:
              {"SO_REUSEADDR": 0, "SO_KEEPALIVE": 0, "SO_SNDBUF": 131072, ...}
              For SO_LINGER, return a tuple (on_off, linger_seconds).
    """
    # TODO: Create a TCP socket (AF_INET, SOCK_STREAM)
    # TODO: Use getsockopt() to read each option
    #       - SOL_SOCKET level: SO_REUSEADDR, SO_KEEPALIVE, SO_SNDBUF,
    #         SO_RCVBUF, SO_LINGER
    #       - IPPROTO_TCP level: TCP_NODELAY
    # TODO: For SO_LINGER, unpack the struct linger {int l_onoff; int l_linger}
    # TODO: Close the socket and return the dict
    pass


# =============================================================================
# EXERCISE 2: Demonstrate SO_REUSEADDR
# =============================================================================
# Show that without SO_REUSEADDR, quickly restarting a server on the same port
# fails with "Address already in use". With SO_REUSEADDR, it succeeds.
#
# Strategy: bind a socket, connect a client to it, close the server socket
# (putting the port into TIME_WAIT or similar state), then try to bind again.

def exercise_2(port=0):
    """
    Demonstrate SO_REUSEADDR behavior.

    If port is 0, let the OS assign one (recommended for testing).

    Returns:
        dict: {
            "port_used": int,
            "rebind_without_reuseaddr": bool,  # True if rebind succeeded
            "rebind_with_reuseaddr": bool,      # True if rebind succeeded
        }

    Expected: rebind_without_reuseaddr=False, rebind_with_reuseaddr=True
    (Note: on some OSes both may succeed -- the test validates the logic.)
    """
    # TODO: Create a server socket with SO_REUSEADDR=1 to get a clean start
    # TODO: Bind to ("127.0.0.1", port), listen, and record the assigned port
    # TODO: Connect a client socket to the server, accept the connection
    # TODO: Close client, accepted, and server sockets (creates TIME_WAIT)
    # TODO: Attempt to bind a NEW socket WITHOUT SO_REUSEADDR to the same port
    #       Record whether bind() succeeds or raises OSError
    # TODO: Attempt to bind a NEW socket WITH SO_REUSEADDR=1 to the same port
    #       Record whether bind() succeeds
    # TODO: Clean up all sockets and return the result dict
    pass


# =============================================================================
# EXERCISE 3: Benchmark TCP_NODELAY Impact
# =============================================================================
# Send many small messages (1-byte each) over a loopback TCP connection with
# and without TCP_NODELAY. Measure total time to send+receive all messages.
# This demonstrates the latency impact of Nagle's algorithm.

def exercise_3(num_messages=500, message_size=1):
    """
    Benchmark sending small messages with and without TCP_NODELAY.

    Args:
        num_messages: number of small messages to send
        message_size: size of each message in bytes

    Returns:
        dict: {
            "nagle_enabled_ms": float,   # total time with Nagle (no TCP_NODELAY)
            "nagle_disabled_ms": float,   # total time with TCP_NODELAY=1
            "speedup_factor": float,      # ratio of enabled/disabled time
        }
    """
    # TODO: Implement _benchmark_send(nodelay: bool) helper:
    #   1. Create server socket bound to loopback, with SO_REUSEADDR
    #   2. Set TCP_NODELAY on server if nodelay=True
    #   3. Spawn a thread for the receiver that accepts and reads
    #      num_messages * message_size bytes total
    #   4. Create client socket, connect, set TCP_NODELAY if nodelay=True
    #   5. Time the loop: send message_size bytes num_messages times,
    #      calling send() for each individual message
    #   6. Wait for receiver thread, close sockets, return elapsed ms
    # TODO: Call _benchmark_send(False) for Nagle enabled
    # TODO: Call _benchmark_send(True) for Nagle disabled
    # TODO: Return results dict with speedup factor
    pass


# =============================================================================
# EXERCISE 4: Socket Buffer Tuning
# =============================================================================
# Set SO_SNDBUF and SO_RCVBUF to requested values, then read them back.
# The kernel may adjust the values (on Linux, it doubles them).
# Explore the relationship between requested and actual buffer sizes.

def exercise_4(requested_sndbuf=32768, requested_rcvbuf=65536):
    """
    Set and verify socket buffer sizes.

    Args:
        requested_sndbuf: desired send buffer size in bytes
        requested_rcvbuf: desired receive buffer size in bytes

    Returns:
        dict: {
            "default_sndbuf": int,       # default SO_SNDBUF before any change
            "default_rcvbuf": int,       # default SO_RCVBUF before any change
            "requested_sndbuf": int,     # what we asked for
            "requested_rcvbuf": int,     # what we asked for
            "actual_sndbuf": int,        # what getsockopt reports after set
            "actual_rcvbuf": int,        # what getsockopt reports after set
            "sndbuf_ratio": float,       # actual / requested
            "rcvbuf_ratio": float,       # actual / requested
        }
    """
    # TODO: Create a TCP socket
    # TODO: Read default SO_SNDBUF and SO_RCVBUF values
    # TODO: Set SO_SNDBUF to requested_sndbuf using setsockopt
    # TODO: Set SO_RCVBUF to requested_rcvbuf using setsockopt
    # TODO: Read back the actual values with getsockopt
    # TODO: Compute the ratio (actual / requested) for each
    # TODO: Close socket and return results
    pass


# =============================================================================
# EXERCISE 5: TCP Keepalive Configuration
# =============================================================================
# Configure TCP keepalive parameters on a socket and read them back.
# On Linux: TCP_KEEPIDLE, TCP_KEEPINTVL, TCP_KEEPCNT.
# On macOS: TCP_KEEPALIVE (idle time only -- interval/count not settable).
# The function should work cross-platform by detecting available options.

def exercise_5(idle_sec=10, interval_sec=5, max_probes=3):
    """
    Enable and configure TCP keepalive on a socket.

    Args:
        idle_sec: seconds of idle time before first keepalive probe
        interval_sec: seconds between subsequent probes (Linux only)
        max_probes: number of unacked probes before connection is dropped (Linux only)

    Returns:
        dict: {
            "keepalive_enabled": bool,
            "idle_sec": int,          # configured idle time
            "interval_sec": int|None, # configured interval (None if unavailable)
            "max_probes": int|None,   # configured probe count (None if unavailable)
            "platform": str,          # "linux" or "darwin" or "other"
        }
    """
    # TODO: Create a TCP socket
    # TODO: Enable SO_KEEPALIVE with setsockopt
    # TODO: Detect platform using sys.platform
    # TODO: On Linux, set TCP_KEEPIDLE, TCP_KEEPINTVL, TCP_KEEPCNT
    # TODO: On macOS, set TCP_KEEPALIVE (the idle interval)
    # TODO: Read back the configured values with getsockopt
    # TODO: Close socket and return results dict
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Enumerate common socket options."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        result = {}
        result["SO_REUSEADDR"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
        result["SO_KEEPALIVE"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
        result["SO_SNDBUF"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        result["SO_RCVBUF"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)

        # SO_LINGER returns struct linger: {int l_onoff, int l_linger}
        linger_data = sock.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8)
        l_onoff, l_linger = struct.unpack("ii", linger_data)
        result["SO_LINGER"] = (l_onoff, l_linger)

        result["TCP_NODELAY"] = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)

        return result
    finally:
        sock.close()


def solution_2(port=0):
    """Demonstrate SO_REUSEADDR."""
    # Step 1: Create a server and establish a connection to generate TIME_WAIT.
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(1)
    used_port = server.getsockname()[1]

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", used_port))
    accepted, _ = server.accept()

    # Close in order that may produce TIME_WAIT on the server port.
    client.close()
    accepted.close()
    server.close()

    # Step 2: Try rebinding WITHOUT SO_REUSEADDR.
    rebind_without = False
    sock_no_reuse = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock_no_reuse.bind(("127.0.0.1", used_port))
        rebind_without = True
    except OSError:
        rebind_without = False
    finally:
        sock_no_reuse.close()

    # Step 3: Try rebinding WITH SO_REUSEADDR.
    rebind_with = False
    sock_reuse = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock_reuse.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock_reuse.bind(("127.0.0.1", used_port))
        rebind_with = True
    except OSError:
        rebind_with = False
    finally:
        sock_reuse.close()

    return {
        "port_used": used_port,
        "rebind_without_reuseaddr": rebind_without,
        "rebind_with_reuseaddr": rebind_with,
    }


def solution_3(num_messages=500, message_size=1):
    """Benchmark TCP_NODELAY impact."""

    def _benchmark_send(nodelay):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        total_bytes = num_messages * message_size
        received = []

        def receiver():
            conn, _ = server.accept()
            if nodelay:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            data = b""
            while len(data) < total_bytes:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            received.append(data)
            conn.close()

        t = threading.Thread(target=receiver)
        t.start()

        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, int(nodelay))
        client.connect(("127.0.0.1", port))

        payload = b"x" * message_size
        start = time.perf_counter()
        for _ in range(num_messages):
            client.sendall(payload)
        client.close()
        t.join()
        elapsed_ms = (time.perf_counter() - start) * 1000

        server.close()
        return elapsed_ms

    nagle_enabled_ms = _benchmark_send(nodelay=False)
    nagle_disabled_ms = _benchmark_send(nodelay=True)

    speedup = nagle_enabled_ms / nagle_disabled_ms if nagle_disabled_ms > 0 else 0.0

    return {
        "nagle_enabled_ms": nagle_enabled_ms,
        "nagle_disabled_ms": nagle_disabled_ms,
        "speedup_factor": speedup,
    }


def solution_4(requested_sndbuf=32768, requested_rcvbuf=65536):
    """Set and verify socket buffer sizes."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        default_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)

        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, requested_sndbuf)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, requested_rcvbuf)

        actual_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        actual_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)

        sndbuf_ratio = actual_sndbuf / requested_sndbuf if requested_sndbuf > 0 else 0.0
        rcvbuf_ratio = actual_rcvbuf / requested_rcvbuf if requested_rcvbuf > 0 else 0.0

        return {
            "default_sndbuf": default_sndbuf,
            "default_rcvbuf": default_rcvbuf,
            "requested_sndbuf": requested_sndbuf,
            "requested_rcvbuf": requested_rcvbuf,
            "actual_sndbuf": actual_sndbuf,
            "actual_rcvbuf": actual_rcvbuf,
            "sndbuf_ratio": sndbuf_ratio,
            "rcvbuf_ratio": rcvbuf_ratio,
        }
    finally:
        sock.close()


def solution_5(idle_sec=10, interval_sec=5, max_probes=3):
    """Configure TCP keepalive parameters."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Enable keepalive.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        enabled = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)

        configured_interval = None
        configured_probes = None
        platform = "other"

        if sys.platform.startswith("linux"):
            platform = "linux"
            # TCP_KEEPIDLE: seconds before first probe
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, idle_sec)
            # TCP_KEEPINTVL: seconds between probes
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, interval_sec)
            # TCP_KEEPCNT: number of probes before dropping connection
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, max_probes)

            configured_idle = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE)
            configured_interval = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL)
            configured_probes = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT)

        elif sys.platform == "darwin":
            platform = "darwin"
            # macOS uses TCP_KEEPALIVE for the idle interval (in seconds).
            tcp_keepalive_opt = getattr(socket, "TCP_KEEPALIVE", 0x10)
            sock.setsockopt(socket.IPPROTO_TCP, tcp_keepalive_opt, idle_sec)
            configured_idle = sock.getsockopt(socket.IPPROTO_TCP, tcp_keepalive_opt)

        else:
            platform = "other"
            configured_idle = idle_sec  # best-effort fallback

        return {
            "keepalive_enabled": bool(enabled),
            "idle_sec": configured_idle,
            "interval_sec": configured_interval,
            "max_probes": configured_probes,
            "platform": platform,
        }
    finally:
        sock.close()


# =============================================================================
# TEST RUNNER
# =============================================================================

def _test_exercise_1():
    print("\n--- Exercise 1: Enumerate Socket Options ---")
    try:
        result = exercise_1()
        expected = solution_1()
        if result is not None:
            for name, val in result.items():
                print(f"  {name}: {val}")
            # Validate that the expected keys are present.
            missing = set(expected.keys()) - set(result.keys())
            if missing:
                print(f"  WARNING: missing options: {missing}")
            else:
                print("  PASS: all options enumerated")
        else:
            print("  [NOT IMPLEMENTED] Expected values:")
            for name, val in expected.items():
                print(f"    {name}: {val}")
    except Exception as e:
        print(f"  Error: {e}")


def _test_exercise_2():
    print("\n--- Exercise 2: SO_REUSEADDR Demonstration ---")
    try:
        result = exercise_2()
        expected = solution_2()
        if result is not None:
            print(f"  Port used: {result['port_used']}")
            print(f"  Rebind WITHOUT SO_REUSEADDR: {result['rebind_without_reuseaddr']}")
            print(f"  Rebind WITH SO_REUSEADDR:    {result['rebind_with_reuseaddr']}")
            if result["rebind_with_reuseaddr"]:
                print("  PASS: SO_REUSEADDR allowed rebind")
            else:
                print("  FAIL: SO_REUSEADDR rebind should succeed")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            print(f"    Port used: {expected['port_used']}")
            print(f"    Without SO_REUSEADDR: {expected['rebind_without_reuseaddr']}")
            print(f"    With SO_REUSEADDR:    {expected['rebind_with_reuseaddr']}")
    except Exception as e:
        print(f"  Error: {e}")


def _test_exercise_3():
    print("\n--- Exercise 3: TCP_NODELAY Benchmark ---")
    try:
        result = exercise_3(num_messages=200, message_size=1)
        if result is not None:
            print(f"  Nagle enabled:  {result['nagle_enabled_ms']:.2f} ms")
            print(f"  Nagle disabled: {result['nagle_disabled_ms']:.2f} ms")
            print(f"  Speedup factor: {result['speedup_factor']:.2f}x")
            if result["speedup_factor"] > 0:
                print("  PASS: benchmark completed")
            else:
                print("  WARN: unexpected speedup value")
        else:
            print("  [NOT IMPLEMENTED] Running solution benchmark...")
            sol = solution_3(num_messages=200, message_size=1)
            print(f"    Nagle enabled:  {sol['nagle_enabled_ms']:.2f} ms")
            print(f"    Nagle disabled: {sol['nagle_disabled_ms']:.2f} ms")
            print(f"    Speedup factor: {sol['speedup_factor']:.2f}x")
    except Exception as e:
        print(f"  Error: {e}")


def _test_exercise_4():
    print("\n--- Exercise 4: Socket Buffer Tuning ---")
    try:
        result = exercise_4()
        expected = solution_4()
        if result is not None:
            print(f"  Default SNDBUF: {result['default_sndbuf']}")
            print(f"  Default RCVBUF: {result['default_rcvbuf']}")
            print(f"  Requested SNDBUF: {result['requested_sndbuf']} -> "
                  f"Actual: {result['actual_sndbuf']} "
                  f"(ratio: {result['sndbuf_ratio']:.2f}x)")
            print(f"  Requested RCVBUF: {result['requested_rcvbuf']} -> "
                  f"Actual: {result['actual_rcvbuf']} "
                  f"(ratio: {result['rcvbuf_ratio']:.2f}x)")
            print("  PASS: buffer tuning completed")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            print(f"    Default SNDBUF: {expected['default_sndbuf']}")
            print(f"    Default RCVBUF: {expected['default_rcvbuf']}")
            print(f"    Requested -> Actual SNDBUF: {expected['requested_sndbuf']} -> "
                  f"{expected['actual_sndbuf']} ({expected['sndbuf_ratio']:.2f}x)")
            print(f"    Requested -> Actual RCVBUF: {expected['requested_rcvbuf']} -> "
                  f"{expected['actual_rcvbuf']} ({expected['rcvbuf_ratio']:.2f}x)")
    except Exception as e:
        print(f"  Error: {e}")


def _test_exercise_5():
    print("\n--- Exercise 5: TCP Keepalive Configuration ---")
    try:
        result = exercise_5()
        expected = solution_5()
        if result is not None:
            print(f"  Platform: {result['platform']}")
            print(f"  Keepalive enabled: {result['keepalive_enabled']}")
            print(f"  Idle time: {result['idle_sec']} sec")
            print(f"  Interval:  {result['interval_sec']} sec")
            print(f"  Max probes: {result['max_probes']}")
            if result["keepalive_enabled"]:
                print("  PASS: keepalive configured")
            else:
                print("  FAIL: keepalive should be enabled")
        else:
            print("  [NOT IMPLEMENTED] Expected:")
            print(f"    Platform: {expected['platform']}")
            print(f"    Keepalive enabled: {expected['keepalive_enabled']}")
            print(f"    Idle: {expected['idle_sec']}s, "
                  f"Interval: {expected['interval_sec']}s, "
                  f"Probes: {expected['max_probes']}")
    except Exception as e:
        print(f"  Error: {e}")


if __name__ == "__main__":
    print("=" * 70)
    print("Day 54: Socket Options")
    print("=" * 70)

    _test_exercise_1()
    _test_exercise_2()
    _test_exercise_3()
    _test_exercise_4()
    _test_exercise_5()

    print("\n" + "=" * 70)
    print("Done! Compare your results with the solutions above.")
    print("=" * 70)
