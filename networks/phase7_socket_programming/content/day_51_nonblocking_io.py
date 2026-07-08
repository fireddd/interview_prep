"""
================================================================================
DAY 51 - NON-BLOCKING I/O AND SOCKET PROGRAMMING
================================================================================

Phase 7: Socket Programming | Non-Blocking I/O Fundamentals

================================================================================
SECTION 1: WHAT IS NON-BLOCKING I/O?
================================================================================

By default, socket operations BLOCK the calling thread until they complete:

    Blocking recv():
    +-----------+         +-----------+
    |  Thread   |  recv() |  Kernel   |
    |           |-------->|           |
    |  BLOCKED  |         | waiting   |
    |  zzzzz... |         | for data  |
    |  zzzzz... |         |           |
    |  WAKES UP |<--------|  data!    |
    +-----------+         +-----------+

    Non-Blocking recv():
    +-----------+         +-----------+
    |  Thread   |  recv() |  Kernel   |
    |           |-------->|           |
    |  EAGAIN!  |<--------|  no data  |   <-- returns immediately
    |  (do work)|         |           |
    |           |  recv() |           |
    |           |-------->|           |
    |  EAGAIN!  |<--------|  no data  |   <-- returns immediately
    |  (do work)|         |           |
    |           |  recv() |           |
    |           |-------->|           |
    |  GOT DATA |<--------|  data!    |   <-- returns with data
    +-----------+         +-----------+

In non-blocking mode, if an operation CANNOT complete immediately, the
kernel returns an error (EAGAIN or EWOULDBLOCK) instead of blocking.

================================================================================
SECTION 2: SETTING NON-BLOCKING MODE
================================================================================

Two mechanisms to set a socket non-blocking:

Method 1 - fcntl (File Control):
    import fcntl, os
    flags = fcntl.fcntl(sock.fileno(), fcntl.F_GETFL)
    fcntl.fcntl(sock.fileno(), fcntl.F_SETFL, flags | os.O_NONBLOCK)

Method 2 - socket.setblocking(False):
    sock.setblocking(False)   # equivalent to sock.settimeout(0.0)

Under the hood, both set the O_NONBLOCK flag on the file descriptor.

    File Descriptor Flags:
    +---+---+---+---+---+---+---+---+
    | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |  <-- O_NONBLOCK bit set
    +---+---+---+---+---+---+---+---+
                      ^
                      O_NONBLOCK (bit 11 on Linux, varies by OS)

================================================================================
SECTION 3: EAGAIN AND EWOULDBLOCK ERRORS
================================================================================

When a non-blocking operation cannot complete:

    Operation        Condition                    Error
    ---------------------------------------------------------------
    recv()           No data available            EAGAIN/EWOULDBLOCK
    send()           Send buffer full             EAGAIN/EWOULDBLOCK
    accept()         No pending connections       EAGAIN/EWOULDBLOCK
    connect()        Connection in progress       EINPROGRESS

On Linux, EAGAIN == EWOULDBLOCK (both are errno 11).
On some BSDs, they may differ. Always check for both.

    import errno
    try:
        data = sock.recv(4096)
    except BlockingIOError:           # Python 3: catches both
        pass  # no data yet
    except OSError as e:
        if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
            pass  # no data yet

INTERVIEW: Why does Python provide BlockingIOError?
    It is a subclass of OSError that specifically catches EAGAIN/EWOULDBLOCK,
    making non-blocking code cleaner. Introduced in Python 3.3 (PEP 3151).

================================================================================
SECTION 4: NON-BLOCKING connect()
================================================================================

A blocking connect() on a TCP socket performs the 3-way handshake and waits:

    Blocking connect():
    Thread blocked for ~1 RTT (round-trip time)

    Non-blocking connect():
    connect() returns immediately with errno EINPROGRESS
    Connection completes asynchronously in the background
    Use select()/poll() to detect when writable = connected

    +--------+     SYN      +--------+
    | Client |------------->| Server |
    |        |              |        |
    | EINPROGRESS returned  |        |   <-- connect() returns here
    |        |   SYN-ACK    |        |
    |        |<-------------|        |
    |        |     ACK      |        |
    |        |------------->|        |
    | Socket now WRITABLE   |        |   <-- select() reports writable
    +--------+              +--------+

    After select() says writable, check for errors:
        err = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if err == 0:  # connected successfully

INTERVIEW: Why is non-blocking connect() critical in HFT?
    A trading system connecting to 50 exchange gateways cannot afford to
    connect sequentially (50 * RTT). Non-blocking connect lets you initiate
    ALL connections simultaneously, reducing total time to max(RTT_i).

================================================================================
SECTION 5: PARTIAL OPERATIONS IN NON-BLOCKING MODE
================================================================================

Non-blocking send() may accept FEWER bytes than requested:

    data = b"x" * 100000   # 100KB to send
    sent = sock.send(data)  # might return 32768 (only 32KB sent!)

    You MUST track what was sent and retry the remainder:

    +------------------+------------------+
    |   SENT (32KB)    |  REMAINING 68KB  |
    +------------------+------------------+
    ^                  ^                  ^
    0              sent=32768        len(data)

    This is why sendall() exists for blocking sockets, but CANNOT be
    used with non-blocking sockets -- it would raise BlockingIOError.

INTERVIEW: How do HFT systems handle partial sends?
    They maintain per-connection write buffers. When send() returns fewer
    bytes than requested, the remainder is queued. When the socket becomes
    writable again (via epoll/kqueue), the system drains the write buffer.
    This is a core pattern in any event-driven network library.

================================================================================
SECTION 6: NON-BLOCKING accept()
================================================================================

A non-blocking listening socket:
    - Returns EAGAIN if no pending connections
    - Returns (conn, addr) if a client is waiting

    while True:
        try:
            conn, addr = server.accept()
            handle_client(conn)
        except BlockingIOError:
            # No pending connections -- do other work
            do_other_work()

INTERVIEW: Why is non-blocking accept() used with epoll?
    In edge-triggered epoll, a single notification fires when new connections
    arrive. You must accept() in a loop until EAGAIN to drain ALL pending
    connections, or you will miss some (the edge won't re-fire).

================================================================================
SECTION 7: HFT PERSPECTIVE - BLOCKING IS UNACCEPTABLE LATENCY
================================================================================

In HFT, every microsecond matters:

    Blocking I/O:
    +-------+  recv()  +--------+  process  +-------+  send()  +--------+
    | Wait  |--------->| Wait   |---------->| Work  |--------->| Wait   |
    | 50us  |          | ???us  |           | 2us   |          | ???us  |
    +-------+          +--------+           +-------+          +--------+
    Total: 50+ us of WASTE per message

    Non-Blocking Spin-Poll:
    +------+------+------+------+------+------+
    | poll | poll | poll | DATA | proc | send |
    | 0.1  | 0.1  | 0.1  | 0.1  | 2us  | 0.1 |
    +------+------+------+------+------+------+
    Total: data-to-response = 2.2us (near zero wait)

    The tradeoff: spin-polling burns 100% CPU on one core.
    HFT firms dedicate entire cores to spin-polling -- the CPU cost
    is trivial compared to the latency savings.

    Busy-Wait Tradeoff Matrix:
    +-------------------+------------------+------------------+
    | Approach          | Latency          | CPU Usage        |
    +-------------------+------------------+------------------+
    | Blocking I/O      | High (variable)  | Low (sleeping)   |
    | select()/poll()   | Medium (~1-10us) | Low-Medium       |
    | epoll/kqueue      | Low (~1-5us)     | Low-Medium       |
    | Busy-wait polling | Lowest (<1us)    | 100% one core    |
    | Kernel bypass     | Ultra-low        | 100% one core    |
    +-------------------+------------------+------------------+

INTERVIEW: When would you NOT use spin-polling?
    When you have thousands of connections (web servers). Spin-polling is
    only viable when you have a small number of critical-path sockets and
    can afford to dedicate CPU cores. In HFT, you typically spin-poll on
    1-5 exchange feeds, not 10000 client connections.

================================================================================
DEMOS
================================================================================
"""

import socket
import select
import time
import errno
import os
import fcntl
import threading
import sys


# ---------------------------------------------------------------------------
# Demo 1: Set socket to non-blocking mode, handle EAGAIN
# ---------------------------------------------------------------------------

def demo_nonblocking_eagain():
    """
    Demonstrate setting a socket to non-blocking mode and handling EAGAIN.

    We create a socket pair, set the reader to non-blocking, and show that
    recv() raises BlockingIOError (EAGAIN) when no data is available.
    """
    print("=" * 70)
    print("DEMO 1: Non-Blocking Mode and EAGAIN Handling")
    print("=" * 70)

    # Create a connected socket pair (like a bidirectional pipe)
    reader, writer = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    # Method 1: Using setblocking(False)
    reader.setblocking(False)
    print("[*] Reader socket set to non-blocking mode via setblocking(False)")

    # Verify with fcntl
    flags = fcntl.fcntl(reader.fileno(), fcntl.F_GETFL)
    is_nonblocking = bool(flags & os.O_NONBLOCK)
    print(f"[*] O_NONBLOCK flag is set: {is_nonblocking}")

    # Attempt recv() with no data available -- should raise EAGAIN
    print("\n[*] Attempting recv() with no data available...")
    eagain_count = 0
    for i in range(5):
        try:
            data = reader.recv(1024)
            print(f"    Attempt {i+1}: Got data: {data}")
        except BlockingIOError:
            eagain_count += 1
            print(f"    Attempt {i+1}: BlockingIOError (EAGAIN) -- no data yet")

    print(f"\n[*] Total EAGAIN errors: {eagain_count}")

    # Now send some data and try again
    writer.send(b"Hello from non-blocking demo!")
    print("\n[*] Data sent to writer socket")

    try:
        data = reader.recv(1024)
        print(f"[*] recv() succeeded: {data.decode()}")
    except BlockingIOError:
        print("[!] Unexpected EAGAIN after data was sent")

    # Method 2: Using fcntl directly (show the low-level approach)
    sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    flags = fcntl.fcntl(sock2.fileno(), fcntl.F_GETFL)
    fcntl.fcntl(sock2.fileno(), fcntl.F_SETFL, flags | os.O_NONBLOCK)
    flags_after = fcntl.fcntl(sock2.fileno(), fcntl.F_GETFL)
    print(f"\n[*] Method 2 (fcntl): O_NONBLOCK set = {bool(flags_after & os.O_NONBLOCK)}")
    sock2.close()

    reader.close()
    writer.close()
    print("[*] Demo 1 complete.\n")


# ---------------------------------------------------------------------------
# Demo 2: Non-blocking connect with EINPROGRESS handling
# ---------------------------------------------------------------------------

def demo_nonblocking_connect():
    """
    Demonstrate non-blocking connect() with EINPROGRESS error handling.

    We start a server, then connect to it non-blocking. The connect() call
    returns immediately with EINPROGRESS, and we use select() to wait for
    the connection to complete.
    """
    print("=" * 70)
    print("DEMO 2: Non-Blocking Connect with EINPROGRESS")
    print("=" * 70)

    HOST = "127.0.0.1"
    PORT = 0  # let OS pick a port

    # Start a simple server in a thread
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    actual_port = server.getsockname()[1]
    server.listen(5)
    print(f"[*] Server listening on {HOST}:{actual_port}")

    def server_thread():
        conn, addr = server.accept()
        conn.send(b"CONNECTED OK")
        conn.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()

    # Create non-blocking client socket
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.setblocking(False)

    # Attempt non-blocking connect
    print("[*] Initiating non-blocking connect()...")
    start_time = time.perf_counter_ns()

    try:
        client.connect((HOST, actual_port))
        print("[*] connect() completed immediately (localhost -- common)")
    except BlockingIOError:
        elapsed_us = (time.perf_counter_ns() - start_time) / 1000
        print(f"[*] connect() raised BlockingIOError (EINPROGRESS)")
        print(f"[*] connect() returned in {elapsed_us:.1f} us (non-blocking!)")

        # Use select() to wait for connection completion
        print("[*] Using select() to wait for connection...")
        _, writable, errors = select.select([], [client], [client], 5.0)

        if client in writable:
            # Check for connection errors
            err = client.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if err == 0:
                total_us = (time.perf_counter_ns() - start_time) / 1000
                print(f"[*] Connection established! Total time: {total_us:.1f} us")
            else:
                print(f"[!] Connection failed with error: {os.strerror(err)}")
        elif client in errors:
            print("[!] Connection failed (socket in error set)")
        else:
            print("[!] Connection timed out")

    # Verify connection works
    try:
        # Socket may still be non-blocking, use select first
        readable, _, _ = select.select([client], [], [], 2.0)
        if readable:
            data = client.recv(1024)
            print(f"[*] Received from server: {data.decode()}")
    except Exception as e:
        print(f"[*] Recv result: {e}")

    client.close()
    server.close()
    t.join(timeout=2)
    print("[*] Demo 2 complete.\n")


# ---------------------------------------------------------------------------
# Demo 3: Non-blocking server accepting multiple clients
# ---------------------------------------------------------------------------

def demo_nonblocking_server():
    """
    Demonstrate a non-blocking server that accepts multiple clients without
    blocking on any single operation.

    The server uses non-blocking accept() and recv(), servicing whatever
    is ready without ever blocking.
    """
    print("=" * 70)
    print("DEMO 3: Non-Blocking Server Accepting Multiple Clients")
    print("=" * 70)

    HOST = "127.0.0.1"
    PORT = 0

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    actual_port = server.getsockname()[1]
    server.listen(5)
    server.setblocking(False)
    print(f"[*] Non-blocking server on {HOST}:{actual_port}")

    NUM_CLIENTS = 4
    clients_done = threading.Event()

    def client_worker(client_id, port):
        """Simulated client that sends a message and disconnects."""
        time.sleep(0.05 * client_id)  # stagger connections
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((HOST, port))
        msg = f"Hello from client {client_id}"
        sock.send(msg.encode())
        time.sleep(0.05)
        sock.close()

    # Launch client threads
    threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i, actual_port), daemon=True)
        t.start()
        threads.append(t)

    # Non-blocking server loop
    connections = []
    messages_received = 0
    poll_count = 0
    accept_eagain = 0
    recv_eagain = 0
    deadline = time.time() + 3.0  # run for max 3 seconds

    while time.time() < deadline and messages_received < NUM_CLIENTS:
        poll_count += 1

        # Try to accept new connections (non-blocking)
        try:
            conn, addr = server.accept()
            conn.setblocking(False)
            connections.append(conn)
            print(f"    [accept] New connection from {addr}")
        except BlockingIOError:
            accept_eagain += 1

        # Try to read from all connections (non-blocking)
        closed = []
        for conn in connections:
            try:
                data = conn.recv(1024)
                if data:
                    print(f"    [recv]   Got: {data.decode()}")
                    messages_received += 1
                else:
                    # Connection closed by client
                    closed.append(conn)
            except BlockingIOError:
                recv_eagain += 1
            except ConnectionResetError:
                closed.append(conn)

        for c in closed:
            connections.remove(c)
            c.close()

    print(f"\n[*] Server stats:")
    print(f"    Poll iterations:  {poll_count}")
    print(f"    accept() EAGAINs: {accept_eagain}")
    print(f"    recv() EAGAINs:   {recv_eagain}")
    print(f"    Messages received: {messages_received}/{NUM_CLIENTS}")

    # Cleanup
    for conn in connections:
        conn.close()
    server.close()
    for t in threads:
        t.join(timeout=2)
    print("[*] Demo 3 complete.\n")


# ---------------------------------------------------------------------------
# Demo 4: Comparison: blocking vs non-blocking recv latency
# ---------------------------------------------------------------------------

def demo_blocking_vs_nonblocking_latency():
    """
    Compare the latency characteristics of blocking vs non-blocking recv().

    Measures the time from data being sent to data being received under
    both modes, showing the latency profile difference.
    """
    print("=" * 70)
    print("DEMO 4: Blocking vs Non-Blocking recv() Latency Comparison")
    print("=" * 70)

    ITERATIONS = 1000

    # --- Blocking mode ---
    r_block, w_block = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    # Default: blocking

    blocking_latencies = []
    for _ in range(ITERATIONS):
        w_block.send(b"X")
        t0 = time.perf_counter_ns()
        data = r_block.recv(1)
        t1 = time.perf_counter_ns()
        blocking_latencies.append(t1 - t0)

    r_block.close()
    w_block.close()

    # --- Non-blocking mode (data already available) ---
    r_nb, w_nb = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    r_nb.setblocking(False)

    nonblocking_latencies = []
    for _ in range(ITERATIONS):
        w_nb.send(b"X")
        # Small sleep to let kernel move data
        t0 = time.perf_counter_ns()
        try:
            data = r_nb.recv(1)
            t1 = time.perf_counter_ns()
            nonblocking_latencies.append(t1 - t0)
        except BlockingIOError:
            # Data not ready yet -- spin until available
            while True:
                try:
                    data = r_nb.recv(1)
                    t1 = time.perf_counter_ns()
                    nonblocking_latencies.append(t1 - t0)
                    break
                except BlockingIOError:
                    pass

    r_nb.close()
    w_nb.close()

    # --- Non-blocking mode (EAGAIN latency measurement) ---
    r_eagain, w_eagain = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    r_eagain.setblocking(False)

    eagain_latencies = []
    for _ in range(ITERATIONS):
        t0 = time.perf_counter_ns()
        try:
            r_eagain.recv(1)
        except BlockingIOError:
            t1 = time.perf_counter_ns()
            eagain_latencies.append(t1 - t0)

    r_eagain.close()
    w_eagain.close()

    # Results
    def stats(latencies):
        latencies.sort()
        avg = sum(latencies) / len(latencies)
        p50 = latencies[len(latencies) // 2]
        p99 = latencies[int(len(latencies) * 0.99)]
        mn = latencies[0]
        mx = latencies[-1]
        return avg, p50, p99, mn, mx

    print(f"\n{'Mode':<30} {'Avg':>8} {'P50':>8} {'P99':>8} {'Min':>8} {'Max':>8}")
    print("-" * 78)
    for name, lats in [("Blocking recv (data ready)", blocking_latencies),
                        ("Non-blocking recv (data ready)", nonblocking_latencies),
                        ("Non-blocking EAGAIN (no data)", eagain_latencies)]:
        avg, p50, p99, mn, mx = stats(lats)
        print(f"{name:<30} {avg/1000:>7.1f}us {p50/1000:>7.1f}us "
              f"{p99/1000:>7.1f}us {mn/1000:>7.1f}us {mx/1000:>7.1f}us")

    print("\n[*] Key Insight: EAGAIN returns are extremely fast (~syscall cost).")
    print("    This makes spin-polling viable -- each 'miss' costs only ~1us.")
    print("[*] Demo 4 complete.\n")


# ---------------------------------------------------------------------------
# Demo 5: Non-blocking partial send handling
# ---------------------------------------------------------------------------

def demo_partial_send():
    """
    Demonstrate handling partial sends in non-blocking mode.

    When the kernel send buffer fills up, send() returns fewer bytes
    than requested. We must track and retry the remainder.
    """
    print("=" * 70)
    print("DEMO 5: Non-Blocking Partial Send Handling")
    print("=" * 70)

    reader, writer = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)

    # Set a small send buffer to force partial sends
    writer.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
    reader.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)

    writer.setblocking(False)
    reader.setblocking(False)

    # Try to send a large chunk of data
    total_to_send = 256 * 1024  # 256KB
    data = b"A" * total_to_send
    total_sent = 0
    send_calls = 0
    eagain_count = 0
    partial_sends = []

    print(f"[*] Attempting to send {total_to_send} bytes with small buffer...")
    print(f"[*] SO_SNDBUF = {writer.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)}")
    print(f"[*] SO_RCVBUF = {reader.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)}")

    # Drain reader periodically in a thread so sends can proceed
    total_received = 0
    drain_stop = threading.Event()

    def drain_reader():
        nonlocal total_received
        while not drain_stop.is_set():
            try:
                chunk = reader.recv(8192)
                if chunk:
                    total_received += len(chunk)
            except BlockingIOError:
                time.sleep(0.001)
            except OSError:
                break

    drain_thread = threading.Thread(target=drain_reader, daemon=True)
    drain_thread.start()

    # Send loop with partial send tracking
    offset = 0
    max_iterations = 50000
    iteration = 0

    while offset < total_to_send and iteration < max_iterations:
        iteration += 1
        try:
            sent = writer.send(data[offset:offset + 65536])
            send_calls += 1
            if sent < min(65536, total_to_send - offset):
                partial_sends.append(sent)
            offset += sent
            total_sent += sent
        except BlockingIOError:
            eagain_count += 1
            time.sleep(0.0001)  # brief yield

    time.sleep(0.1)  # let drain thread catch up
    drain_stop.set()

    print(f"\n[*] Send Results:")
    print(f"    Total bytes sent:     {total_sent}")
    print(f"    Successful send()s:   {send_calls}")
    print(f"    EAGAIN errors:        {eagain_count}")
    print(f"    Partial sends:        {len(partial_sends)}")
    if partial_sends:
        print(f"    Partial send sizes:   {partial_sends[:10]}{'...' if len(partial_sends) > 10 else ''}")
    print(f"    Total bytes received: {total_received}")

    # Show the write buffer management pattern
    print(f"\n[*] Production Pattern - Write Buffer Management:")
    print(f"    class Connection:")
    print(f"        def __init__(self):")
    print(f"            self.write_buffer = bytearray()")
    print(f"        ")
    print(f"        def queue_send(self, data):")
    print(f"            self.write_buffer.extend(data)")
    print(f"        ")
    print(f"        def flush(self):  # called when socket writable")
    print(f"            if self.write_buffer:")
    print(f"                sent = self.sock.send(self.write_buffer)")
    print(f"                del self.write_buffer[:sent]")

    reader.close()
    writer.close()
    drain_thread.join(timeout=2)
    print("[*] Demo 5 complete.\n")


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("""
================================================================================
KEY TAKEAWAYS - NON-BLOCKING I/O
================================================================================

1. O_NONBLOCK makes socket operations return immediately with EAGAIN/EWOULDBLOCK
   if they would otherwise block.

2. Use socket.setblocking(False) or fcntl(fd, F_SETFL, flags | O_NONBLOCK).

3. Non-blocking connect() returns EINPROGRESS; use select/poll to detect
   completion, then check SO_ERROR for the result.

4. Partial sends are normal in non-blocking mode -- always track how many bytes
   were actually sent and retry the remainder.

5. Non-blocking accept() must loop until EAGAIN, especially with edge-triggered
   epoll, to avoid missing connections.

6. INTERVIEW ESSENTIALS:
   - BlockingIOError (Python 3) catches EAGAIN/EWOULDBLOCK portably
   - Spin-polling burns CPU but gives lowest latency (~sub-microsecond)
   - HFT systems dedicate cores to spin-poll critical market data feeds
   - Web servers use epoll/kqueue (efficient for many connections)
   - HFT uses spin-polling (efficient for few, latency-critical connections)

7. HFT-SPECIFIC:
   - Blocking I/O adds variable, unpredictable latency (scheduling jitter)
   - Non-blocking + busy-wait eliminates kernel scheduler from the path
   - The cost is 100% CPU usage on dedicated cores -- acceptable tradeoff
   - Combined with CPU pinning, NUMA awareness, and kernel bypass for
     the absolute lowest latency
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("Non-blocking EAGAIN handling", demo_nonblocking_eagain),
        "2": ("Non-blocking connect (EINPROGRESS)", demo_nonblocking_connect),
        "3": ("Non-blocking server (multiple clients)", demo_nonblocking_server),
        "4": ("Blocking vs non-blocking latency", demo_blocking_vs_nonblocking_latency),
        "5": ("Partial send handling", demo_partial_send),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 51: Non-Blocking I/O Demos")
        print("-" * 40)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print("\nUsage: python day_51_nonblocking_io.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()


# =============================================================================
# FURTHER READING
# =============================================================================
# - fcntl(2) — Linux man page: setting O_NONBLOCK on a socket fd —
#   https://man7.org/linux/man-pages/man2/fcntl.2.html
# - Beej's Guide, "Blocking" — EAGAIN/EWOULDBLOCK and why calls
#   return immediately in non-blocking mode —
#   https://beej.us/guide/bgnet/html/#blocking
# =============================================================================
