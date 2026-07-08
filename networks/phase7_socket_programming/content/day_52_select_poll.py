"""
================================================================================
DAY 52 - SELECT() AND POLL() SYSTEM CALLS
================================================================================

Phase 7: Socket Programming | I/O Multiplexing with select() and poll()

================================================================================
SECTION 1: I/O MULTIPLEXING - THE PROBLEM
================================================================================

Problem: A server must handle multiple clients. Options:

    Option 1: One thread per client
    +--------+   +--------+   +--------+
    | Thread |   | Thread |   | Thread |
    | Client1|   | Client2|   | Client3|   <-- does not scale (10K threads?)
    +--------+   +--------+   +--------+

    Option 2: Non-blocking poll loop (busy wait)
    while True:
        for sock in all_sockets:
            try: data = sock.recv()   # non-blocking
            except EAGAIN: pass       <-- burns CPU checking EVERY socket

    Option 3: I/O Multiplexing (select/poll)
    ready = select(all_sockets)       <-- kernel tells us WHO is ready
    for sock in ready:
        data = sock.recv()            <-- guaranteed not to block

    I/O multiplexing lets one thread efficiently monitor MANY file descriptors
    and only act on those that are ready.

================================================================================
SECTION 2: select() SYSTEM CALL
================================================================================

    #include <sys/select.h>
    int select(int nfds, fd_set *readfds, fd_set *writefds,
               fd_set *exceptfds, struct timeval *timeout);

    Python: readable, writable, exceptional = select.select(rlist, wlist, xlist, timeout)

    How it works:
    1. Caller passes THREE sets of fds to monitor: read, write, exception
    2. Kernel scans ALL fds linearly -- O(n) per call
    3. Returns modified sets containing ONLY ready fds

    +---+---+---+---+---+---+---+---+---+---+
    | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |  fd_set (bitmap)
    +---+---+---+---+---+---+---+---+---+---+
    | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 1 | 0 |  input: monitor fds 3, 5, 8
    +---+---+---+---+---+---+---+---+---+---+
                  |       |       |
                  v       v       v
              kernel checks each one
                  |       |
                  v       v
    | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |  output: 3 and 8 are ready
    +---+---+---+---+---+---+---+---+---+---+

    Critical Limitations:
    - FD_SETSIZE = 1024 on most systems (hard limit!)
    - fd_set is a fixed-size bitmap -- cannot monitor fd > 1023
    - The ENTIRE fd_set is copied to kernel and back EVERY call
    - Kernel scans ALL bits -- O(n) even if only 2 fds are set

INTERVIEW: Why is FD_SETSIZE 1024 a problem?
    A busy server can easily have > 1024 concurrent connections.
    select() simply CANNOT monitor file descriptors beyond 1023.
    This is a compile-time constant in the C library -- changing it
    requires recompilation. This is why poll() was invented.

================================================================================
SECTION 3: poll() SYSTEM CALL
================================================================================

    #include <poll.h>
    int poll(struct pollfd *fds, nfds_t nfds, int timeout);

    struct pollfd {
        int   fd;         // file descriptor
        short events;     // requested events (POLLIN, POLLOUT, etc.)
        short revents;    // returned events (filled by kernel)
    };

    Python: poll_obj = select.poll()
            poll_obj.register(fd, eventmask)
            events = poll_obj.poll(timeout_ms)

    Comparison with select():
    +--------------------+-------------------------+------------------------+
    | Aspect             | select()                | poll()                 |
    +--------------------+-------------------------+------------------------+
    | FD limit           | FD_SETSIZE (1024)       | No limit (uses array)  |
    | Data structure     | Bitmap (fd_set)         | Array of pollfd        |
    | Modification       | Modifies input sets     | Separate events/revents|
    | Portability        | POSIX + Windows         | POSIX only (no Windows)|
    | Kernel scanning    | O(n) per call           | O(n) per call          |
    | Copy overhead      | 3 bitmaps each call     | 1 array each call      |
    +--------------------+-------------------------+------------------------+

    poll() advantages:
    - No fd number limit (can monitor fd #5000)
    - Cleaner API (events vs revents, no bitmap manipulation)
    - Does not modify the input (events field unchanged)

    poll() still has O(n) scanning -- same as select().

    Event flags:
    +----------+--------------------------------------------+
    | POLLIN   | Data available to read                     |
    | POLLOUT  | Ready for writing (buffer space available)  |
    | POLLERR  | Error condition                            |
    | POLLHUP  | Hang up (peer closed connection)           |
    | POLLNVAL | Invalid fd (not open)                      |
    +----------+--------------------------------------------+

================================================================================
SECTION 4: TIMEOUT HANDLING
================================================================================

    Three timeout modes for both select() and poll():

    +-------------------+------------------+------------------------------+
    | Mode              | Timeout Value    | Behavior                     |
    +-------------------+------------------+------------------------------+
    | Block forever     | None / -1        | Wait until an fd is ready    |
    | Non-blocking poll | 0                | Return immediately           |
    | Timed wait        | > 0              | Wait up to N seconds/ms      |
    +-------------------+------------------+------------------------------+

    Python select.select() uses seconds (float).
    Python select.poll().poll() uses milliseconds (int).

    Timeline of timed select(timeout=2.0):
    +-------+-----------------------------+-------+
    | call  |       kernel waiting        | return|
    | t=0   |                             | t<2s  |  <-- fd became ready
    +-------+-----------------------------+-------+

    +-------+---------------------------------------+-------+
    | call  |           kernel waiting               | empty |
    | t=0   |                                       | t=2s  |  <-- timeout
    +-------+---------------------------------------+-------+

INTERVIEW: What is the difference between readiness and completion?
    select/poll report READINESS -- the fd is ready for a non-blocking
    operation. This does NOT mean the operation will complete fully:
    - "readable" means recv() will return SOME data (even 1 byte)
    - "writable" means send() will accept SOME data (even 1 byte)
    Contrast with IOCP (Windows) which reports COMPLETION -- the kernel
    tells you the I/O is done and data is already in your buffer.

================================================================================
SECTION 5: LEVEL-TRIGGERED SEMANTICS
================================================================================

    Both select() and poll() are LEVEL-TRIGGERED:

    Level-Triggered:
    "As long as the condition exists, keep reporting it."

    Data arrives (100 bytes):
    +-------+       +-------+       +-------+
    | select|       | select|       | select|
    | ready |       | ready |       | NOT   |
    +-------+       +-------+       +-------+
     100 bytes       read 50 bytes   read remaining
     available       50 still left   0 bytes left

    If you read only 50 bytes, the NEXT select() call STILL reports readable
    because 50 bytes remain. This is forgiving -- you cannot miss data.

    vs. Edge-Triggered (epoll with EPOLLET):
    "Report ONCE when the condition changes."

    Data arrives (100 bytes):
    +-------+       +-------+       +-------+
    | epoll |       | epoll |       | epoll |
    | ready |       | NOT!  |       | NOT   |
    +-------+       +-------+       +-------+
     100 bytes       50 still left   must read ALL
     available       edge already    to re-arm
                     fired

    With edge-triggered, you MUST read ALL available data, or you will
    never be notified again until NEW data arrives.

INTERVIEW: Why do HFT systems prefer edge-triggered?
    Fewer syscalls. With level-triggered, if a socket has data and you
    are not ready to process it, epoll_wait keeps returning it every
    call. Edge-triggered fires once, letting you process at your pace
    without redundant notifications. Fewer syscalls = lower latency.

================================================================================
SECTION 6: USING SELECT FOR CONNECT TIMEOUT
================================================================================

    Non-blocking connect + select = connection with a timeout:

    sock.setblocking(False)
    try:
        sock.connect((host, port))
    except BlockingIOError:
        pass

    # Wait for connection with timeout
    _, writable, _ = select.select([], [sock], [], timeout=3.0)
    if writable:
        err = sock.getsockopt(SOL_SOCKET, SO_ERROR)
        if err == 0:
            # Connected!
    else:
        # Timed out

    This is the standard pattern for implementing connect timeouts
    without threads. Essential for HFT systems connecting to multiple
    exchanges with strict timeout requirements.

================================================================================
SECTION 7: HFT PERSPECTIVE - WHY SELECT/POLL ARE NOT ENOUGH
================================================================================

    Performance scaling:

    Number of FDs     select() overhead     poll() overhead
    ----------------------------------------------------------
    10                ~2 us                  ~2 us
    100               ~5 us                  ~4 us
    1,000             ~40 us                 ~30 us
    10,000            IMPOSSIBLE (FD_SETSIZE) ~200 us
    100,000           IMPOSSIBLE             ~2000 us

    Both are O(n) per call. Every call copies data to kernel and scans
    ALL monitored fds, even if only 1 is active.

    HFT systems typically:
    1. Use epoll/kqueue for connection management (O(1) per ready fd)
    2. Use spin-polling for critical market data (bypass kernel entirely)
    3. Use kernel bypass (DPDK, Solarflare OpenOnload) for lowest latency

INTERVIEW: When IS select() appropriate?
    - Small number of fds (< 100)
    - Maximum portability needed (works on Windows, unlike poll)
    - Simple utilities and tools
    - Implementing connect() timeouts
    - Multiplexing stdin + network (common in chat clients)

================================================================================
DEMOS
================================================================================
"""

import socket
import select
import threading
import time
import sys
import os
import errno


# ---------------------------------------------------------------------------
# Demo 1: select()-based echo server
# ---------------------------------------------------------------------------

def demo_select_echo_server():
    """
    Build an echo server using select() that handles multiple clients
    with a single thread.
    """
    print("=" * 70)
    print("DEMO 1: select()-Based Echo Server")
    print("=" * 70)

    HOST = "127.0.0.1"
    PORT = 0

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    actual_port = server.getsockname()[1]
    server.listen(5)
    server.setblocking(False)
    print(f"[*] select() echo server on {HOST}:{actual_port}")

    NUM_CLIENTS = 3
    stop_event = threading.Event()

    def client_worker(client_id, port):
        """Send messages and check echoes."""
        time.sleep(0.1 * client_id)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((HOST, port))
        for i in range(3):
            msg = f"Client{client_id}-Msg{i}"
            sock.send(msg.encode())
            echo = sock.recv(1024)
            print(f"    [Client {client_id}] Sent: {msg} -> Echo: {echo.decode()}")
            time.sleep(0.05)
        sock.close()

    # Launch clients
    threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i, actual_port), daemon=True)
        t.start()
        threads.append(t)

    # select() event loop
    inputs = [server]  # sockets to monitor for reading
    outputs = []       # sockets to monitor for writing
    message_queues = {}  # fd -> list of pending outgoing messages
    total_echoed = 0
    select_calls = 0

    deadline = time.time() + 5.0

    while time.time() < deadline and (inputs or outputs):
        select_calls += 1

        readable, writable, exceptional = select.select(
            inputs, outputs, inputs, 0.5  # 500ms timeout
        )

        for s in readable:
            if s is server:
                # New connection
                conn, addr = s.accept()
                conn.setblocking(False)
                inputs.append(conn)
                message_queues[conn] = []
                print(f"    [Server] Accepted connection from {addr}")
            else:
                # Data from existing client
                try:
                    data = s.recv(1024)
                    if data:
                        # Echo back: queue the data for sending
                        message_queues[s].append(data)
                        if s not in outputs:
                            outputs.append(s)
                    else:
                        # Client disconnected
                        if s in outputs:
                            outputs.remove(s)
                        inputs.remove(s)
                        del message_queues[s]
                        s.close()
                except ConnectionResetError:
                    if s in outputs:
                        outputs.remove(s)
                    inputs.remove(s)
                    if s in message_queues:
                        del message_queues[s]
                    s.close()

        for s in writable:
            if s in message_queues and message_queues[s]:
                msg = message_queues[s].pop(0)
                try:
                    s.send(msg)
                    total_echoed += 1
                except (BrokenPipeError, ConnectionResetError):
                    pass
                if not message_queues.get(s):
                    outputs.remove(s)

        for s in exceptional:
            inputs.remove(s)
            if s in outputs:
                outputs.remove(s)
            if s in message_queues:
                del message_queues[s]
            s.close()

        # Check if all clients done
        if len(inputs) == 1 and not outputs:  # only server left
            break

    print(f"\n[*] Server stats:")
    print(f"    select() calls: {select_calls}")
    print(f"    Messages echoed: {total_echoed}")

    server.close()
    for t in threads:
        t.join(timeout=2)
    print("[*] Demo 1 complete.\n")


# ---------------------------------------------------------------------------
# Demo 2: poll()-based echo server
# ---------------------------------------------------------------------------

def demo_poll_echo_server():
    """
    Build an echo server using poll() for comparison with select().
    poll() has no FD_SETSIZE limit and a cleaner API.
    """
    print("=" * 70)
    print("DEMO 2: poll()-Based Echo Server")
    print("=" * 70)

    if not hasattr(select, 'poll'):
        print("[!] select.poll() not available on this platform.")
        print("    (macOS Python may not expose poll; using select as fallback)")
        print("    Skipping this demo -- see Demo 1 for equivalent behavior.")
        print("[*] Demo 2 skipped.\n")
        return

    HOST = "127.0.0.1"
    PORT = 0

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    actual_port = server.getsockname()[1]
    server.listen(5)
    server.setblocking(False)
    print(f"[*] poll() echo server on {HOST}:{actual_port}")

    NUM_CLIENTS = 3

    def client_worker(client_id, port):
        time.sleep(0.1 * client_id)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((HOST, port))
        for i in range(3):
            msg = f"Poll-Client{client_id}-Msg{i}"
            sock.send(msg.encode())
            echo = sock.recv(1024)
            print(f"    [Client {client_id}] Echo: {echo.decode()}")
            time.sleep(0.05)
        sock.close()

    threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i, actual_port), daemon=True)
        t.start()
        threads.append(t)

    # poll() event loop
    poller = select.poll()
    poller.register(server.fileno(), select.POLLIN)

    fd_to_socket = {server.fileno(): server}
    message_queues = {}
    total_echoed = 0
    poll_calls = 0

    READ_ONLY = select.POLLIN | select.POLLPRI | select.POLLHUP | select.POLLERR
    READ_WRITE = READ_ONLY | select.POLLOUT

    deadline = time.time() + 5.0

    while time.time() < deadline:
        poll_calls += 1
        events = poller.poll(500)  # 500ms timeout

        if not events and len(fd_to_socket) == 1:
            break

        for fd, flag in events:
            s = fd_to_socket.get(fd)
            if s is None:
                continue

            if flag & (select.POLLIN | select.POLLPRI):
                if s is server:
                    conn, addr = s.accept()
                    conn.setblocking(False)
                    fd_to_socket[conn.fileno()] = conn
                    message_queues[conn.fileno()] = []
                    poller.register(conn.fileno(), READ_ONLY)
                    print(f"    [Server] Accepted from {addr}")
                else:
                    try:
                        data = s.recv(1024)
                        if data:
                            message_queues[fd].append(data)
                            poller.modify(fd, READ_WRITE)
                        else:
                            poller.unregister(fd)
                            del fd_to_socket[fd]
                            if fd in message_queues:
                                del message_queues[fd]
                            s.close()
                    except (ConnectionResetError, OSError):
                        poller.unregister(fd)
                        del fd_to_socket[fd]
                        if fd in message_queues:
                            del message_queues[fd]
                        s.close()

            elif flag & select.POLLOUT:
                if fd in message_queues and message_queues[fd]:
                    msg = message_queues[fd].pop(0)
                    try:
                        s.send(msg)
                        total_echoed += 1
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    if not message_queues.get(fd):
                        poller.modify(fd, READ_ONLY)

            elif flag & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
                poller.unregister(fd)
                del fd_to_socket[fd]
                if fd in message_queues:
                    del message_queues[fd]
                s.close()

    print(f"\n[*] Server stats:")
    print(f"    poll() calls: {poll_calls}")
    print(f"    Messages echoed: {total_echoed}")

    server.close()
    for t in threads:
        t.join(timeout=2)
    print("[*] Demo 2 complete.\n")


# ---------------------------------------------------------------------------
# Demo 3: select() timeout for connection management
# ---------------------------------------------------------------------------

def demo_select_connect_timeout():
    """
    Use select() to implement connection timeout -- essential for
    connecting to multiple endpoints without blocking.
    """
    print("=" * 70)
    print("DEMO 3: select() for Connection Timeout Management")
    print("=" * 70)

    # Test 1: Connect to a real local server (should succeed quickly)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    def connect_with_timeout(host, port, timeout):
        """Non-blocking connect with select()-based timeout."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setblocking(False)

        start = time.perf_counter_ns()
        try:
            sock.connect((host, port))
            elapsed_us = (time.perf_counter_ns() - start) / 1000
            return sock, "immediate", elapsed_us
        except BlockingIOError:
            pass

        # Wait for connection with timeout
        _, writable, errors = select.select([], [sock], [sock], timeout)

        elapsed_us = (time.perf_counter_ns() - start) / 1000

        if writable:
            err = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if err == 0:
                return sock, "connected", elapsed_us
            else:
                sock.close()
                return None, f"error: {os.strerror(err)}", elapsed_us
        else:
            sock.close()
            return None, "timeout", elapsed_us

    # Test 1: Local server (should connect)
    print("[*] Test 1: Connect to local server (should succeed)...")
    sock, status, elapsed = connect_with_timeout("127.0.0.1", port, 2.0)
    print(f"    Result: {status} in {elapsed:.1f} us")
    if sock:
        sock.close()

    # Test 2: Simulate multiple concurrent connects (HFT pattern)
    print("\n[*] Test 2: Multiple concurrent non-blocking connects...")
    servers = []
    ports = []
    for i in range(5):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.listen(1)
        servers.append(s)
        ports.append(p)

    # Initiate all connections simultaneously (non-blocking)
    connect_sockets = []
    start = time.perf_counter_ns()
    for p in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setblocking(False)
        try:
            sock.connect(("127.0.0.1", p))
        except BlockingIOError:
            pass
        connect_sockets.append(sock)

    # Wait for ALL to complete
    _, writable, _ = select.select([], connect_sockets, [], 2.0)
    total_us = (time.perf_counter_ns() - start) / 1000

    connected = 0
    for sock in connect_sockets:
        err = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if err == 0:
            connected += 1

    print(f"    Connected {connected}/{len(ports)} in {total_us:.1f} us total")
    print(f"    (Sequential would take ~{len(ports)}x longer)")

    # Test 3: Connection to unreachable host (should timeout)
    print("\n[*] Test 3: Connect to unreachable address (should timeout)...")
    # Use a non-routable address for timeout test
    sock_timeout = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock_timeout.setblocking(False)
    try:
        # 192.0.2.1 is TEST-NET, should not be routable
        sock_timeout.connect(("192.0.2.1", 9999))
    except BlockingIOError:
        pass
    except OSError:
        pass

    timeout_start = time.perf_counter()
    _, writable, errors = select.select([], [sock_timeout], [sock_timeout], 0.5)
    timeout_elapsed = time.perf_counter() - timeout_start

    if writable:
        err = sock_timeout.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        print(f"    Result: writable (SO_ERROR={err}) in {timeout_elapsed:.3f}s")
    else:
        print(f"    Result: timed out after {timeout_elapsed:.3f}s (as expected)")
    sock_timeout.close()

    # Cleanup
    for sock in connect_sockets:
        sock.close()
    for s in servers:
        s.close()
    server.close()
    print("[*] Demo 3 complete.\n")


# ---------------------------------------------------------------------------
# Demo 4: Comparing select vs poll with increasing fd count
# ---------------------------------------------------------------------------

def demo_select_vs_poll_scaling():
    """
    Measure how select() and poll() performance degrades as the
    number of monitored file descriptors increases.
    """
    print("=" * 70)
    print("DEMO 4: select() vs poll() Scaling with FD Count")
    print("=" * 70)

    has_poll = hasattr(select, 'poll')

    # We create socket pairs and monitor the reader side.
    # Only ONE will have data -- measuring scan overhead for the rest.
    fd_counts = [10, 50, 100, 200, 500]

    print(f"\n{'FDs':<8} {'select avg (us)':<18} ", end="")
    if has_poll:
        print(f"{'poll avg (us)':<18}", end="")
    print(f"  {'Notes'}")
    print("-" * 70)

    for n_fds in fd_counts:
        pairs = []
        readers = []
        writers = []
        for _ in range(n_fds):
            r, w = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            r.setblocking(False)
            pairs.append((r, w))
            readers.append(r)
            writers.append(w)

        ITERATIONS = 500

        # --- Benchmark select() ---
        select_times = []
        for i in range(ITERATIONS):
            # Send data on ONE random socket to make one fd ready
            target = i % n_fds
            writers[target].send(b"X")

            t0 = time.perf_counter_ns()
            readable, _, _ = select.select(readers, [], [], 0)
            t1 = time.perf_counter_ns()
            select_times.append(t1 - t0)

            # Drain the data
            for r in readable:
                try:
                    r.recv(1024)
                except BlockingIOError:
                    pass

        select_avg = sum(select_times) / len(select_times) / 1000  # us

        # --- Benchmark poll() ---
        poll_avg = None
        if has_poll:
            poller = select.poll()
            for r in readers:
                poller.register(r.fileno(), select.POLLIN)

            poll_times = []
            for i in range(ITERATIONS):
                target = i % n_fds
                writers[target].send(b"X")

                t0 = time.perf_counter_ns()
                events = poller.poll(0)
                t1 = time.perf_counter_ns()
                poll_times.append(t1 - t0)

                for fd, flag in events:
                    try:
                        os.read(fd, 1024)
                    except BlockingIOError:
                        pass

            poll_avg = sum(poll_times) / len(poll_times) / 1000

            for r in readers:
                poller.unregister(r.fileno())

        note = ""
        if n_fds >= 500:
            note = " <-- O(n) cost becoming visible"

        print(f"{n_fds:<8} {select_avg:<18.1f}", end="")
        if has_poll:
            print(f" {poll_avg:<18.1f}", end="")
        else:
            print(f" {'N/A':<18}", end="")
        print(f"  {note}")

        for r, w in pairs:
            r.close()
            w.close()

    print("\n[*] Both scale O(n). With 10K+ fds, consider epoll/kqueue.")
    if not has_poll:
        print("[*] poll() not available on this platform (macOS Python).")
        print("    On Linux, poll() is always available and slightly faster")
        print("    than select() due to avoiding bitmap copies.")
    print("[*] Demo 4 complete.\n")


# ---------------------------------------------------------------------------
# Demo 5: Multiplexed TCP + UDP server using select
# ---------------------------------------------------------------------------

def demo_multiplexed_tcp_udp():
    """
    Use select() to multiplex a TCP echo server and a UDP echo server
    on the same thread. This demonstrates select()'s ability to monitor
    heterogeneous socket types simultaneously.
    """
    print("=" * 70)
    print("DEMO 5: Multiplexed TCP + UDP Server Using select()")
    print("=" * 70)

    HOST = "127.0.0.1"

    # Create TCP server
    tcp_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_server.bind((HOST, 0))
    tcp_port = tcp_server.getsockname()[1]
    tcp_server.listen(5)
    tcp_server.setblocking(False)

    # Create UDP server
    udp_server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_server.bind((HOST, 0))
    udp_port = udp_server.getsockname()[1]
    udp_server.setblocking(False)

    print(f"[*] TCP echo server on port {tcp_port}")
    print(f"[*] UDP echo server on port {udp_port}")
    print(f"[*] Both handled by a single select() loop\n")

    # Client threads
    def tcp_client(port, client_id):
        time.sleep(0.1)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((HOST, port))
        for i in range(2):
            msg = f"TCP-{client_id}-{i}"
            sock.send(msg.encode())
            echo = sock.recv(1024)
            print(f"    [TCP Client {client_id}] {msg} -> {echo.decode()}")
            time.sleep(0.05)
        sock.close()

    def udp_client(port, client_id):
        time.sleep(0.15)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for i in range(2):
            msg = f"UDP-{client_id}-{i}"
            sock.sendto(msg.encode(), (HOST, port))
            echo, _ = sock.recvfrom(1024)
            print(f"    [UDP Client {client_id}] {msg} -> {echo.decode()}")
            time.sleep(0.05)
        sock.close()

    threads = []
    for i in range(2):
        threads.append(threading.Thread(target=tcp_client, args=(tcp_port, i), daemon=True))
        threads.append(threading.Thread(target=udp_client, args=(udp_port, i), daemon=True))
    for t in threads:
        t.start()

    # Unified select() event loop
    inputs = [tcp_server, udp_server]
    tcp_clients_list = []
    tcp_echoed = 0
    udp_echoed = 0
    select_calls = 0

    deadline = time.time() + 5.0

    while time.time() < deadline:
        select_calls += 1
        all_inputs = [tcp_server, udp_server] + tcp_clients_list
        readable, _, _ = select.select(all_inputs, [], [], 0.5)

        if not readable and not tcp_clients_list:
            # Check if all client threads are done
            if all(not t.is_alive() for t in threads):
                break

        for s in readable:
            if s is tcp_server:
                conn, addr = s.accept()
                conn.setblocking(False)
                tcp_clients_list.append(conn)

            elif s is udp_server:
                data, client_addr = s.recvfrom(1024)
                if data:
                    s.sendto(data, client_addr)
                    udp_echoed += 1

            else:
                # TCP client socket
                try:
                    data = s.recv(1024)
                    if data:
                        s.send(data)
                        tcp_echoed += 1
                    else:
                        tcp_clients_list.remove(s)
                        s.close()
                except (ConnectionResetError, OSError):
                    if s in tcp_clients_list:
                        tcp_clients_list.remove(s)
                    s.close()

    print(f"\n[*] Unified server stats:")
    print(f"    select() calls:      {select_calls}")
    print(f"    TCP messages echoed:  {tcp_echoed}")
    print(f"    UDP messages echoed:  {udp_echoed}")
    print(f"    Total:                {tcp_echoed + udp_echoed}")
    print(f"\n[*] Key: ONE thread, ONE select() call monitors BOTH protocols")

    tcp_server.close()
    udp_server.close()
    for c in tcp_clients_list:
        c.close()
    for t in threads:
        t.join(timeout=2)
    print("[*] Demo 5 complete.\n")


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("""
================================================================================
KEY TAKEAWAYS - SELECT() AND POLL()
================================================================================

1. select() monitors up to FD_SETSIZE (1024) file descriptors using bitmaps.
   It is the most portable (works on Windows, macOS, Linux, BSDs).

2. poll() removes the FD_SETSIZE limit by using a pollfd array. No fd number
   restriction, but still O(n) scanning per call.

3. Both are LEVEL-TRIGGERED: they keep reporting a ready fd until its condition
   is cleared (data is read, buffer space is consumed, etc.).

4. Three timeout modes: block forever (None/-1), non-blocking (0), timed (>0).
   Use timed selects for connect timeouts and health-check loops.

5. select() is ideal for: small fd counts, portability requirements, mixing
   socket types (TCP + UDP), implementing connect timeouts.

6. INTERVIEW ESSENTIALS:
   - select() limit: FD_SETSIZE = 1024 (fd number, not count)
   - Both are O(n) per call -- every fd is checked by the kernel
   - Level-triggered vs edge-triggered: LT re-reports, ET fires once
   - Readiness != completion: "readable" means SOME data, not ALL
   - poll() is NOT available on Windows

7. HFT-SPECIFIC:
   - O(n) scanning is too slow for thousands of connections
   - epoll/kqueue provide O(1) per-event notification
   - For < 50 fds, select/poll overhead is negligible
   - select() is still used for connect-timeout patterns in HFT code
   - The real bottleneck is kernel involvement -- HFT uses kernel bypass
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("select()-based echo server", demo_select_echo_server),
        "2": ("poll()-based echo server", demo_poll_echo_server),
        "3": ("select() connect timeout", demo_select_connect_timeout),
        "4": ("select vs poll scaling", demo_select_vs_poll_scaling),
        "5": ("Multiplexed TCP+UDP server", demo_multiplexed_tcp_udp),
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
        print("Day 52: select() and poll() Demos")
        print("-" * 40)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print("\nUsage: python day_52_select_poll.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - select(2) — Linux man page: fd_set, nfds, and the timeval
#   timeout — https://man7.org/linux/man-pages/man2/select.2.html
# - poll(2) — Linux man page: the pollfd array that escapes the
#   FD_SETSIZE limit — https://man7.org/linux/man-pages/man2/poll.2.html
# - Beej's Guide, "poll() — Synchronous I/O Multiplexing" — a
#   worked multi-client example —
#   https://beej.us/guide/bgnet/html/#poll
# =============================================================================
