"""
Exercise -- Day 51: Non-blocking I/O
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_51.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What happens when you call recv() on a blocking socket and no data is
    available?
    A) It returns an empty bytes object immediately
    B) It raises BlockingIOError
    C) The thread blocks (sleeps) until data arrives or the connection closes
    D) It returns None

Q2: After calling sock.setblocking(False), what error is raised when recv()
    is called but no data is available?
    A) TimeoutError
    B) ConnectionRefusedError
    C) BlockingIOError (errno EAGAIN / EWOULDBLOCK)
    D) OSError with errno EPIPE

Q3: When a non-blocking connect() is in progress, what errno indicates the
    connection attempt has not yet completed?
    A) EAGAIN
    B) EWOULDBLOCK
    C) EINPROGRESS
    D) ECONNREFUSED

Q4: Why do HFT systems strongly prefer non-blocking sockets over blocking
    sockets?
    A) Non-blocking sockets have higher throughput due to larger TCP windows
    B) Blocking calls surrender CPU control to the scheduler, adding
       unpredictable latency from context switches and wake-up delays
    C) Blocking sockets cannot use TCP_NODELAY
    D) Non-blocking sockets bypass the kernel networking stack entirely

Q5: What is the main drawback of a busy-wait (spin) loop on a non-blocking
    socket compared to an event-driven approach using select/poll/epoll?
    A) Busy-waiting has higher latency
    B) Busy-waiting consumes 100% of a CPU core even when idle, whereas
       event-driven approaches can sleep until activity occurs
    C) Busy-waiting cannot detect new connections
    D) Event-driven approaches are always faster in all scenarios

Q6: On Linux, which fcntl flag sets a file descriptor to non-blocking mode
    at the OS level?
    A) O_ASYNC
    B) O_NONBLOCK
    C) O_DIRECT
    D) O_SYNC

Q7: In Python, which of the following is equivalent to sock.setblocking(False)?
    A) sock.settimeout(0.0)
    B) sock.settimeout(None)
    C) sock.settimeout(-1)
    D) sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVTIMEO, 0)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  A blocking recv() causes the calling thread to sleep in the kernel
        until data arrives, the peer closes the connection, or a signal
        interrupts the call.

Q2 = C  On a non-blocking socket, recv() raises BlockingIOError when no data
        is available. The underlying errno is EAGAIN or EWOULDBLOCK (they are
        the same value on Linux).

Q3 = C  A non-blocking connect() returns immediately with errno EINPROGRESS
        to indicate the TCP handshake is underway. You then use select() or
        poll() to detect when the socket becomes writable (connection done).

Q4 = B  Blocking calls hand control to the OS scheduler. The thread may be
        descheduled, and the wake-up path involves interrupt handling and
        context switching -- all sources of jitter. HFT systems spin-poll on
        non-blocking sockets to keep the thread on-core with deterministic
        latency.

Q5 = B  Busy-waiting (spinning) keeps the CPU core at 100% utilization even
        when there is nothing to process. Event-driven mechanisms let the OS
        wake the thread only when I/O is ready, saving power and freeing the
        core. However, in latency-critical HFT, the CPU cost is accepted in
        exchange for lower wake-up latency.

Q6 = B  fcntl(fd, F_SETFL, flags | O_NONBLOCK) sets the file descriptor to
        non-blocking mode at the OS level.

Q7 = A  sock.settimeout(0.0) puts the socket in non-blocking mode, which is
        equivalent to sock.setblocking(False). settimeout(None) sets blocking
        mode (the default).
"""

import socket
import select
import errno
import time
import threading
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Non-blocking recv with EAGAIN handling
# =============================================================================
# Create a function that sets a socket to non-blocking mode and attempts to
# receive data.  If no data is available, catch the expected error and return
# None instead of crashing.

def exercise_1_nb_recv(sock):
    """
    Attempt a non-blocking recv on the given socket.

    Steps:
        1. Set the socket to non-blocking mode.
        2. Try to recv up to 4096 bytes.
        3. If data is received, return it.
        4. If BlockingIOError (EAGAIN/EWOULDBLOCK) is raised, return None.

    Args:
        sock: a connected socket.Socket object

    Returns:
        bytes if data was available, None if EAGAIN/EWOULDBLOCK
    """
    # TODO: Set socket to non-blocking
    # TODO: Try recv(4096), catch BlockingIOError, return None on EAGAIN
    pass


def test_exercise_1():
    """Validate exercise 1 using a loopback socket pair."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    peer, _ = server.accept()

    try:
        # No data sent yet -- should return None
        result = exercise_1_nb_recv(client)
        assert result is None, f"Expected None when no data available, got {result!r}"

        # Send data and give it a moment
        peer.sendall(b"hello")
        time.sleep(0.05)

        # Now data is available -- should return it
        result = exercise_1_nb_recv(client)
        assert result == b"hello", f"Expected b'hello', got {result!r}"
        print("  PASSED")
    finally:
        client.close()
        peer.close()
        server.close()


# =============================================================================
# EXERCISE 2: Non-blocking connect with timeout using select
# =============================================================================
# Implement a non-blocking connect that uses select() to wait for the
# connection to complete, with a configurable timeout.

def exercise_2_nb_connect(host, port, timeout=2.0):
    """
    Perform a non-blocking TCP connect with timeout detection.

    Steps:
        1. Create a TCP socket and set it to non-blocking.
        2. Call connect_ex() -- it should return EINPROGRESS (or 0 if instant).
        3. Use select() to wait for the socket to become writable within the
           given timeout.
        4. Check for connection errors via getsockopt(SO_ERROR).
        5. Return the connected socket on success, or None on timeout/error.
           Close the socket on failure.

    Args:
        host: hostname or IP
        port: port number
        timeout: max seconds to wait for connection

    Returns:
        connected socket on success, None on timeout or error
    """
    # TODO: Create socket and set non-blocking
    # TODO: connect_ex() and check for EINPROGRESS
    # TODO: select() for writability with timeout
    # TODO: getsockopt(SO_ERROR) to verify connection success
    pass


def test_exercise_2():
    """Validate exercise 2 by connecting to a local listener."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    try:
        # Should connect successfully
        sock = exercise_2_nb_connect("127.0.0.1", port, timeout=2.0)
        assert sock is not None, "Expected successful connection"
        peer, _ = server.accept()
        peer.sendall(b"connected")
        data = sock.recv(1024)
        assert data == b"connected", f"Expected b'connected', got {data!r}"
        sock.close()
        peer.close()

        # Should fail with a very short timeout to an unreachable address
        # Use a non-routable address (RFC 5737 TEST-NET)
        result = exercise_2_nb_connect("192.0.2.1", 9999, timeout=0.1)
        assert result is None, "Expected None for unreachable host"
        print("  PASSED")
    finally:
        server.close()


# =============================================================================
# EXERCISE 3: Non-blocking TCP echo server (single-threaded, polling)
# =============================================================================
# Build a single-threaded TCP server that uses non-blocking sockets and a
# polling loop (select) to accept and echo data from multiple clients.

def exercise_3_nb_echo_server(host, port, run_duration=1.0):
    """
    Run a non-blocking echo server for `run_duration` seconds.

    The server should:
        1. Create a listening socket, set SO_REUSEADDR, bind, listen.
        2. Set the listening socket to non-blocking.
        3. Use select() in a loop with a short timeout (e.g. 0.1s).
        4. Accept new connections (non-blocking) and add them to a list.
        5. For each readable client socket, recv data and echo it back.
        6. Remove and close sockets that send empty data (disconnect).
        7. After run_duration seconds, close all sockets and return the
           total number of bytes echoed.

    Args:
        host: bind address
        port: bind port
        run_duration: how many seconds to run the server loop

    Returns:
        int: total bytes echoed across all clients
    """
    # TODO: Set up listening socket (non-blocking, SO_REUSEADDR)
    # TODO: Main loop using select with time-based termination
    # TODO: Accept new clients, echo data, handle disconnects
    # TODO: Return total bytes echoed
    pass


def test_exercise_3():
    """Validate exercise 3 by running the server and connecting clients."""
    host = "127.0.0.1"
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, 0))
    port = server_sock.getsockname()[1]
    server_sock.close()

    result_holder = [None]

    def run_server():
        result_holder[0] = exercise_3_nb_echo_server(host, port, run_duration=1.5)

    server_thread = threading.Thread(target=run_server)
    server_thread.start()
    time.sleep(0.2)  # Let server start

    total_sent = 0
    clients = []
    try:
        for i in range(3):
            c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            c.connect((host, port))
            msg = f"client{i}".encode()
            c.sendall(msg)
            total_sent += len(msg)
            clients.append(c)

        time.sleep(0.3)
        for c in clients:
            data = c.recv(1024)
            assert len(data) > 0, "Expected echoed data"
            c.close()
    finally:
        server_thread.join(timeout=3)

    assert result_holder[0] is not None, "Server returned None (not implemented?)"
    assert result_holder[0] >= total_sent, (
        f"Expected at least {total_sent} bytes echoed, got {result_holder[0]}"
    )
    print("  PASSED")


# =============================================================================
# EXERCISE 4: Non-blocking recv_all
# =============================================================================
# Implement a function that accumulates data from a non-blocking socket across
# multiple calls, returning only when a complete message (terminated by a
# delimiter) has been received or a timeout expires.

def exercise_4_nb_recv_all(sock, delimiter=b"\n", timeout=2.0):
    """
    Accumulate data from a non-blocking socket until the delimiter is found
    or the timeout expires.

    Steps:
        1. Record the start time.
        2. Maintain a buffer (bytearray or bytes).
        3. Loop: use select() to wait for readability (with remaining timeout).
        4. On readable, recv() data and append to buffer.
        5. If delimiter is found in buffer, return everything up to and
           including the delimiter.
        6. If recv returns b"" (peer closed), return whatever is in the buffer.
        7. If timeout expires, return whatever is in the buffer (may be empty).

    Args:
        sock: a connected, non-blocking socket
        delimiter: byte sequence marking end of message
        timeout: max seconds to wait

    Returns:
        bytes: accumulated data (may or may not contain delimiter)
    """
    # TODO: Loop with select, accumulate recv data until delimiter or timeout
    pass


def test_exercise_4():
    """Validate exercise 4 with fragmented sends."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    client.setblocking(False)
    peer, _ = server.accept()

    try:
        # Send data in fragments with a small delay
        def send_fragments():
            time.sleep(0.05)
            peer.sendall(b"part1-")
            time.sleep(0.05)
            peer.sendall(b"part2-")
            time.sleep(0.05)
            peer.sendall(b"part3\n")

        t = threading.Thread(target=send_fragments)
        t.start()

        result = exercise_4_nb_recv_all(client, delimiter=b"\n", timeout=2.0)
        t.join()

        assert result is not None, "Result should not be None"
        assert result == b"part1-part2-part3\n", f"Expected full message, got {result!r}"
        print("  PASSED")
    finally:
        client.close()
        peer.close()
        server.close()


# =============================================================================
# EXERCISE 5: Benchmark blocking vs non-blocking socket overhead
# =============================================================================
# Measure the overhead difference between blocking and non-blocking recv()
# when data IS available (best-case path). This isolates the per-call cost
# of the non-blocking flag.

def exercise_5_benchmark(num_iterations=5000):
    """
    Benchmark blocking vs non-blocking recv when data is always available.

    Setup:
        - Create a connected socket pair using socket.socketpair().
        - For each iteration, send a small message on one end, recv on the
          other.
        - Measure total time for `num_iterations` send/recv cycles in both
          blocking and non-blocking modes.

    Returns:
        dict: {
            "blocking_avg_ns": float,    # average per-cycle time (blocking)
            "nonblocking_avg_ns": float, # average per-cycle time (non-blocking)
            "overhead_ns": float,        # nonblocking - blocking (may be negative)
            "overhead_pct": float,       # percentage overhead
        }
    """
    # TODO: Create socketpair
    # TODO: Benchmark blocking mode: send+recv loop, measure with perf_counter_ns
    # TODO: Benchmark non-blocking mode: same loop
    # TODO: Calculate and return comparison metrics
    pass


def test_exercise_5():
    """Validate exercise 5 returns sensible benchmark data."""
    result = exercise_5_benchmark(num_iterations=1000)
    assert result is not None, "Result should not be None"
    assert "blocking_avg_ns" in result, "Missing blocking_avg_ns"
    assert "nonblocking_avg_ns" in result, "Missing nonblocking_avg_ns"
    assert result["blocking_avg_ns"] > 0, "blocking_avg_ns should be positive"
    assert result["nonblocking_avg_ns"] > 0, "nonblocking_avg_ns should be positive"
    print("  PASSED")
    print(f"    Blocking avg:     {result['blocking_avg_ns']:.0f} ns/cycle")
    print(f"    Non-blocking avg: {result['nonblocking_avg_ns']:.0f} ns/cycle")
    print(f"    Overhead:         {result['overhead_ns']:.0f} ns ({result['overhead_pct']:.1f}%)")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_nb_recv(sock):
    """Non-blocking recv with EAGAIN handling."""
    sock.setblocking(False)
    try:
        data = sock.recv(4096)
        return data if data else None
    except BlockingIOError:
        return None


def solution_2_nb_connect(host, port, timeout=2.0):
    """Non-blocking connect with timeout via select."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setblocking(False)

    err = sock.connect_ex((host, port))
    if err == 0:
        # Connected immediately (common on localhost)
        return sock
    if err != errno.EINPROGRESS:
        sock.close()
        return None

    # Wait for socket to become writable (connection complete)
    _, writable, _ = select.select([], [sock], [], timeout)
    if not writable:
        sock.close()
        return None

    # Check for connection error
    so_error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
    if so_error != 0:
        sock.close()
        return None

    return sock


def solution_3_nb_echo_server(host, port, run_duration=1.0):
    """Non-blocking echo server using select."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((host, port))
    listener.listen(5)
    listener.setblocking(False)

    clients = []
    total_echoed = 0
    start_time = time.monotonic()

    try:
        while time.monotonic() - start_time < run_duration:
            readable_candidates = [listener] + clients
            readable, _, _ = select.select(readable_candidates, [], [], 0.1)

            for s in readable:
                if s is listener:
                    try:
                        conn, addr = listener.accept()
                        conn.setblocking(False)
                        clients.append(conn)
                    except BlockingIOError:
                        pass
                else:
                    try:
                        data = s.recv(4096)
                        if data:
                            s.sendall(data)
                            total_echoed += len(data)
                        else:
                            clients.remove(s)
                            s.close()
                    except BlockingIOError:
                        pass
                    except (ConnectionResetError, BrokenPipeError):
                        clients.remove(s)
                        s.close()
    finally:
        for c in clients:
            c.close()
        listener.close()

    return total_echoed


def solution_4_nb_recv_all(sock, delimiter=b"\n", timeout=2.0):
    """Accumulate data from non-blocking socket until delimiter or timeout."""
    buf = bytearray()
    start = time.monotonic()

    while True:
        remaining = timeout - (time.monotonic() - start)
        if remaining <= 0:
            return bytes(buf)

        readable, _, _ = select.select([sock], [], [], min(remaining, 0.1))
        if readable:
            try:
                chunk = sock.recv(4096)
                if not chunk:
                    # Peer closed
                    return bytes(buf)
                buf.extend(chunk)
                if delimiter in buf:
                    idx = buf.index(delimiter) + len(delimiter)
                    return bytes(buf[:idx])
            except BlockingIOError:
                continue

    return bytes(buf)


def solution_5_benchmark(num_iterations=5000):
    """Benchmark blocking vs non-blocking socket recv overhead."""
    msg = b"x" * 64

    # -- Blocking mode --
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    a.setblocking(True)
    b.setblocking(True)
    # Warm up
    for _ in range(100):
        a.sendall(msg)
        b.recv(128)

    start = time.perf_counter_ns()
    for _ in range(num_iterations):
        a.sendall(msg)
        b.recv(128)
    blocking_total = time.perf_counter_ns() - start
    a.close()
    b.close()

    # -- Non-blocking mode --
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    a.setblocking(False)
    b.setblocking(False)
    # Warm up
    for _ in range(100):
        try:
            a.sendall(msg)
        except BlockingIOError:
            pass
        try:
            b.recv(128)
        except BlockingIOError:
            pass

    time.sleep(0.05)  # Drain any buffered data
    try:
        while b.recv(4096):
            pass
    except BlockingIOError:
        pass

    start = time.perf_counter_ns()
    for _ in range(num_iterations):
        a.sendall(msg)
        b.recv(128)
    nonblocking_total = time.perf_counter_ns() - start
    a.close()
    b.close()

    blocking_avg = blocking_total / num_iterations
    nonblocking_avg = nonblocking_total / num_iterations
    overhead_ns = nonblocking_avg - blocking_avg
    overhead_pct = (overhead_ns / blocking_avg * 100) if blocking_avg > 0 else 0.0

    return {
        "blocking_avg_ns": blocking_avg,
        "nonblocking_avg_ns": nonblocking_avg,
        "overhead_ns": overhead_ns,
        "overhead_pct": overhead_pct,
    }


# =============================================================================
# TEST RUNNER
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 51: Non-blocking I/O")
    print("=" * 70)

    # Test Exercise 1
    print("\n--- Exercise 1: Non-blocking recv with EAGAIN handling ---")
    try:
        test_exercise_1()
    except AssertionError as e:
        print(f"  FAILED: {e}")
    except Exception as e:
        print(f"  ERROR: {e}")

    # Test Exercise 2
    print("\n--- Exercise 2: Non-blocking connect with timeout ---")
    try:
        test_exercise_2()
    except AssertionError as e:
        print(f"  FAILED: {e}")
    except Exception as e:
        print(f"  ERROR: {e}")

    # Test Exercise 3
    print("\n--- Exercise 3: Non-blocking echo server ---")
    try:
        test_exercise_3()
    except AssertionError as e:
        print(f"  FAILED: {e}")
    except Exception as e:
        print(f"  ERROR: {e}")

    # Test Exercise 4
    print("\n--- Exercise 4: Non-blocking recv_all ---")
    try:
        test_exercise_4()
    except AssertionError as e:
        print(f"  FAILED: {e}")
    except Exception as e:
        print(f"  ERROR: {e}")

    # Test Exercise 5
    print("\n--- Exercise 5: Blocking vs non-blocking benchmark ---")
    try:
        test_exercise_5()
    except AssertionError as e:
        print(f"  FAILED: {e}")
    except Exception as e:
        print(f"  ERROR: {e}")

    print("\n" + "=" * 70)
    print("Done! Review the solutions at the bottom of this file.")
    print("=" * 70)
