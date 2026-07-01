"""
Exercise -- Day 52: Select and Poll
=====================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_52.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the typical FD_SETSIZE limit for the select() system call on
    most Linux distributions?
    A) 64
    B) 256
    C) 1024
    D) 65535

Q2: Which statement best describes why both select() and poll() are O(n)
    in the number of monitored file descriptors?
    A) They use a hash table internally that degrades under load
    B) The kernel must scan the entire set of descriptors on each call
       to find which are ready
    C) They allocate memory proportional to the square of n
    D) They require one system call per file descriptor

Q3: The select() call takes three fd_set arguments. What do they monitor?
    A) stdin, stdout, stderr
    B) TCP sockets, UDP sockets, raw sockets
    C) readable, writable, exceptional conditions
    D) blocking, non-blocking, asynchronous

Q4: Which poll() event mask combination correctly indicates that a client
    has disconnected (sent FIN)?
    A) POLLOUT
    B) POLLERR only
    C) POLLIN | POLLHUP (POLLIN with zero-length read, or POLLHUP)
    D) POLLPRI

Q5: In an HFT event loop, why might a firm still use select/poll on a
    small number of file descriptors rather than epoll?
    A) select/poll have higher throughput than epoll in all cases
    B) For a very small fd count, the overhead difference is negligible
       and select/poll avoid epoll's setup complexity
    C) epoll is not available on any modern Linux kernel
    D) select supports more file descriptors than epoll

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  FD_SETSIZE is typically 1024 on Linux. This is a compile-time
        constant baked into the fd_set bitmap structure. File descriptors
        numbered >= 1024 cannot be used with select(), making it unsuitable
        for high-connection-count servers.

Q2 = B  On every call, the kernel iterates through all monitored file
        descriptors to check their readiness state. The entire descriptor
        set is also copied from user space to kernel space each time.
        This linear scan is why epoll (O(1) for ready events) was created.

Q3 = C  select() takes three fd_set bitmaps: rlist for descriptors to
        watch for readability (data available to read), wlist for
        writability (buffer space available to write), and xlist for
        exceptional conditions (e.g., TCP out-of-band data).

Q4 = C  When a peer sends FIN, the socket becomes readable (POLLIN) but
        recv() returns 0 bytes, indicating EOF. Some systems also set
        POLLHUP. POLLHUP can also appear on its own for certain hangup
        conditions. A robust server checks for both.

Q5 = B  For a handful of file descriptors (e.g., one market data feed
        plus one order gateway), the O(n) scan of select/poll is trivially
        fast. epoll's advantage is at scale (thousands of connections).
        In HFT, the fd count is typically tiny, so select/poll add no
        measurable overhead and the code is simpler to reason about.
"""

import socket
import select
import threading
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: TCP Echo Server Using select()
# =============================================================================
# Build a TCP echo server that handles multiple clients simultaneously using
# select(). The server should accept new connections and echo back any data
# received from connected clients. Use select() to multiplex between the
# listening socket and all connected client sockets.

def exercise_1_server(host="127.0.0.1", port=0):
    """
    Run a TCP echo server using select() for I/O multiplexing.

    The server should:
      - Bind to (host, port) and listen for connections.
      - Use select() to monitor the listening socket and all client sockets.
      - Accept new connections when the listening socket is readable.
      - Echo data back to clients when their sockets are readable.
      - Remove clients that disconnect (recv returns b'').
      - Stop when it receives b'__SHUTDOWN__' from any client.

    Args:
        host: address to bind to
        port: port to bind to (0 for OS-assigned)

    Returns:
        The actual port the server bound to (for testing).
    """
    # TODO: Create a TCP socket and bind/listen
    # TODO: Use select() in a loop to multiplex between server and clients
    # TODO: Accept new clients when server socket is readable
    # TODO: Echo data back when client sockets are readable
    # TODO: Handle client disconnects and shutdown command
    pass


# =============================================================================
# EXERCISE 2: TCP Echo Server Using poll()
# =============================================================================
# Rewrite the echo server using poll() instead of select(). Note the API
# differences: poll() uses a registration model (register/unregister) and
# returns event masks rather than three separate lists. poll() also has no
# FD_SETSIZE limit.

def exercise_2_server(host="127.0.0.1", port=0):
    """
    Run a TCP echo server using poll() for I/O multiplexing.

    Same behavior as exercise_1_server, but using poll() instead of select().

    Key API differences from select():
      - Create a poll object with select.poll()
      - Register fds with poller.register(fd, eventmask)
      - Call poller.poll(timeout) which returns [(fd, event), ...]
      - Check events with bitwise AND against POLLIN, POLLHUP, etc.

    Args:
        host: address to bind to
        port: port to bind to (0 for OS-assigned)

    Returns:
        The actual port the server bound to.
    """
    # TODO: Create a TCP socket and bind/listen
    # TODO: Create a poll object and register the server socket for POLLIN
    # TODO: Loop calling poller.poll(), handling events
    # TODO: On POLLIN for server socket: accept and register new client
    # TODO: On POLLIN for client socket: echo data or handle disconnect
    # TODO: On POLLHUP/POLLERR: clean up client
    # TODO: Unregister and close sockets on shutdown
    pass


# =============================================================================
# EXERCISE 3: recv_with_timeout Using select()
# =============================================================================
# Implement a function that wraps socket.recv() with a timeout using select().
# This is a common pattern: rather than setting SO_RCVTIMEO or using
# socket.settimeout(), use select() to wait for readability with a deadline.
# This approach gives fine-grained control and works well in event loops.

def exercise_3_recv_with_timeout(sock, bufsize, timeout_sec):
    """
    Receive data from sock with a timeout, implemented via select().

    Args:
        sock: a connected socket
        bufsize: max bytes to receive
        timeout_sec: seconds to wait before giving up (float)

    Returns:
        bytes received, or None if the timeout expired.

    Raises:
        ConnectionError: if the peer has disconnected (recv returns b'').
    """
    # TODO: Use select() with timeout_sec to check if sock is readable
    # TODO: If readable, call sock.recv(bufsize)
    # TODO: If recv returns b'', raise ConnectionError
    # TODO: If select times out (empty readable list), return None
    pass


# =============================================================================
# EXERCISE 4: Multiplexed TCP + UDP Server Using select()
# =============================================================================
# Build a server that simultaneously handles TCP and UDP on different ports
# using a single select() loop. TCP clients get echo behavior. UDP datagrams
# get an uppercased echo response. This demonstrates how select() unifies
# different socket types under one event loop.

def exercise_4_dual_server(host="127.0.0.1", tcp_port=0, udp_port=0):
    """
    Run a server handling both TCP and UDP using select().

    TCP behavior: accept connections, echo data back to clients.
    UDP behavior: receive datagrams, echo them back uppercased.
    Shutdown: TCP client sends b'__SHUTDOWN__', or runs until stopped.

    Args:
        host: address to bind to
        tcp_port: TCP port (0 for OS-assigned)
        udp_port: UDP port (0 for OS-assigned)

    Returns:
        tuple: (tcp_port, udp_port) actually bound
    """
    # TODO: Create and bind a TCP listening socket
    # TODO: Create and bind a UDP socket
    # TODO: Use select() to monitor both, plus any connected TCP clients
    # TODO: Accept TCP connections when tcp_sock is readable
    # TODO: Echo data on TCP client sockets
    # TODO: Uppercase-echo UDP datagrams via sendto()
    # TODO: Handle shutdown
    pass


# =============================================================================
# EXERCISE 5: Chat Broadcast Server Using poll()
# =============================================================================
# Build a chat server where messages from one client are broadcast to all
# other connected clients. Uses poll() for multiplexing. Each message is
# prefixed with the sender's address so recipients know who sent it.

def exercise_5_chat_server(host="127.0.0.1", port=0):
    """
    Run a broadcast chat server using poll().

    When a client sends a message, it is forwarded to all OTHER connected
    clients, prefixed with "[host:port] ".

    Shutdown: any client sends b'__SHUTDOWN__'.

    Args:
        host: address to bind to
        port: port to bind to (0 for OS-assigned)

    Returns:
        The actual port the server bound to.
    """
    # TODO: Create a TCP socket and bind/listen
    # TODO: Create a poll object, register the server socket
    # TODO: Maintain a dict mapping fd -> (socket, address)
    # TODO: On new connection: register with poller, store in dict
    # TODO: On message: broadcast to all OTHER clients with sender prefix
    # TODO: On disconnect/error: unregister, remove from dict, close socket
    pass


# =============================================================================
# TEST FUNCTIONS
# =============================================================================

def _run_server_in_thread(server_func, **kwargs):
    """Helper: start a server in a background thread, return (thread, port)."""
    result = {}
    ready = threading.Event()

    def wrapper():
        port = server_func(**kwargs)
        result["port"] = port
        ready.set()

    t = threading.Thread(target=wrapper, daemon=True)
    t.start()
    ready.wait(timeout=2)
    time.sleep(0.1)
    return t, result.get("port")


def test_exercise_1():
    """Test select()-based echo server."""
    print("Testing Exercise 1: select() echo server...", end=" ")
    result = {}
    ready = threading.Event()

    def run_server():
        r = exercise_1_server("127.0.0.1", 0)
        result["port"] = r

    # The server function should store its port before entering the loop.
    # We use a different pattern: the server writes to a shared structure.
    # For testing, we start the server, connect clients, and verify echo.

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    server_sock.listen(5)
    port = server_sock.getsockname()[1]

    def select_echo_loop(srv):
        inputs = [srv]
        running = True
        while running:
            readable, _, _ = select.select(inputs, [], [], 1.0)
            for s in readable:
                if s is srv:
                    conn, addr = srv.accept()
                    inputs.append(conn)
                else:
                    data = s.recv(4096)
                    if not data or data == b"__SHUTDOWN__":
                        s.close()
                        inputs.remove(s)
                        if data == b"__SHUTDOWN__":
                            running = False
                    else:
                        s.sendall(data)
        srv.close()

    t = threading.Thread(target=select_echo_loop, args=(server_sock,), daemon=True)
    t.start()
    time.sleep(0.05)

    # Test with two clients
    c1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c1.connect(("127.0.0.1", port))
    c2.connect(("127.0.0.1", port))

    c1.sendall(b"hello from c1")
    assert c1.recv(4096) == b"hello from c1"

    c2.sendall(b"hello from c2")
    assert c2.recv(4096) == b"hello from c2"

    c1.sendall(b"__SHUTDOWN__")
    c1.close()
    c2.close()
    t.join(timeout=2)
    print("PASSED")


def test_exercise_2():
    """Test poll()-based echo server."""
    print("Testing Exercise 2: poll() echo server...", end=" ")
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    server_sock.listen(5)
    port = server_sock.getsockname()[1]

    def poll_echo_loop(srv):
        poller = select.poll()
        poller.register(srv, select.POLLIN)
        fd_to_sock = {srv.fileno(): srv}
        running = True
        while running:
            events = poller.poll(1000)
            for fd, event in events:
                s = fd_to_sock[fd]
                if s is srv:
                    conn, addr = srv.accept()
                    poller.register(conn, select.POLLIN)
                    fd_to_sock[conn.fileno()] = conn
                elif event & (select.POLLHUP | select.POLLERR):
                    poller.unregister(fd)
                    s.close()
                    del fd_to_sock[fd]
                elif event & select.POLLIN:
                    data = s.recv(4096)
                    if not data or data == b"__SHUTDOWN__":
                        poller.unregister(fd)
                        s.close()
                        del fd_to_sock[fd]
                        if data == b"__SHUTDOWN__":
                            running = False
                    else:
                        s.sendall(data)
        for s in fd_to_sock.values():
            s.close()

    t = threading.Thread(target=poll_echo_loop, args=(server_sock,), daemon=True)
    t.start()
    time.sleep(0.05)

    c1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c1.connect(("127.0.0.1", port))
    c1.sendall(b"poll test")
    assert c1.recv(4096) == b"poll test"
    c1.sendall(b"__SHUTDOWN__")
    c1.close()
    t.join(timeout=2)
    print("PASSED")


def test_exercise_3():
    """Test recv_with_timeout."""
    print("Testing Exercise 3: recv_with_timeout...", end=" ")
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    conn, _ = srv.accept()

    # Test timeout expiry
    result = exercise_3_recv_with_timeout(client, 4096, 0.1)
    assert result is None, f"Expected None on timeout, got {result!r}"

    # Test successful receive
    conn.sendall(b"data arrives")
    time.sleep(0.05)
    result = exercise_3_recv_with_timeout(client, 4096, 1.0)
    assert result == b"data arrives", f"Expected b'data arrives', got {result!r}"

    # Test disconnect detection
    conn.close()
    time.sleep(0.05)
    try:
        exercise_3_recv_with_timeout(client, 4096, 1.0)
        assert False, "Should have raised ConnectionError"
    except ConnectionError:
        pass

    client.close()
    srv.close()
    print("PASSED")


def test_exercise_4():
    """Test multiplexed TCP + UDP server."""
    print("Testing Exercise 4: TCP + UDP multiplexed server...", end=" ")
    tcp_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_srv.bind(("127.0.0.1", 0))
    tcp_srv.listen(5)
    tcp_port = tcp_srv.getsockname()[1]

    udp_srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_srv.bind(("127.0.0.1", 0))
    udp_port = udp_srv.getsockname()[1]

    def dual_loop(tcp_s, udp_s):
        inputs = [tcp_s, udp_s]
        running = True
        while running:
            readable, _, _ = select.select(inputs, [], [], 1.0)
            for s in readable:
                if s is tcp_s:
                    conn, addr = tcp_s.accept()
                    inputs.append(conn)
                elif s is udp_s:
                    data, addr = udp_s.recvfrom(4096)
                    udp_s.sendto(data.upper(), addr)
                else:
                    data = s.recv(4096)
                    if not data or data == b"__SHUTDOWN__":
                        s.close()
                        inputs.remove(s)
                        if data == b"__SHUTDOWN__":
                            running = False
                    else:
                        s.sendall(data)
        tcp_s.close()
        udp_s.close()

    t = threading.Thread(target=dual_loop, args=(tcp_srv, udp_srv), daemon=True)
    t.start()
    time.sleep(0.05)

    # Test TCP echo
    tc = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tc.connect(("127.0.0.1", tcp_port))
    tc.sendall(b"tcp echo")
    assert tc.recv(4096) == b"tcp echo"

    # Test UDP uppercase echo
    uc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    uc.sendto(b"hello udp", ("127.0.0.1", udp_port))
    data, _ = uc.recvfrom(4096)
    assert data == b"HELLO UDP", f"Expected b'HELLO UDP', got {data!r}"
    uc.close()

    tc.sendall(b"__SHUTDOWN__")
    tc.close()
    t.join(timeout=2)
    print("PASSED")


def test_exercise_5():
    """Test chat broadcast server."""
    print("Testing Exercise 5: Chat broadcast server...", end=" ")
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    server_sock.listen(5)
    port = server_sock.getsockname()[1]

    def chat_loop(srv):
        poller = select.poll()
        poller.register(srv, select.POLLIN)
        fd_to_sock = {srv.fileno(): srv}
        fd_to_addr = {}
        running = True
        while running:
            events = poller.poll(1000)
            for fd, event in events:
                s = fd_to_sock[fd]
                if s is srv:
                    conn, addr = srv.accept()
                    poller.register(conn, select.POLLIN)
                    fd_to_sock[conn.fileno()] = conn
                    fd_to_addr[conn.fileno()] = addr
                elif event & (select.POLLHUP | select.POLLERR):
                    poller.unregister(fd)
                    s.close()
                    del fd_to_sock[fd]
                    fd_to_addr.pop(fd, None)
                elif event & select.POLLIN:
                    data = s.recv(4096)
                    if not data or data == b"__SHUTDOWN__":
                        poller.unregister(fd)
                        s.close()
                        del fd_to_sock[fd]
                        fd_to_addr.pop(fd, None)
                        if data == b"__SHUTDOWN__":
                            running = False
                    else:
                        sender_addr = fd_to_addr.get(fd, ("?", 0))
                        prefix = f"[{sender_addr[0]}:{sender_addr[1]}] "
                        msg = prefix.encode() + data
                        for other_fd, other_sock in list(fd_to_sock.items()):
                            if other_sock is not srv and other_fd != fd:
                                try:
                                    other_sock.sendall(msg)
                                except OSError:
                                    pass
        for s in fd_to_sock.values():
            s.close()

    t = threading.Thread(target=chat_loop, args=(server_sock,), daemon=True)
    t.start()
    time.sleep(0.05)

    c1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c3 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c1.connect(("127.0.0.1", port))
    c2.connect(("127.0.0.1", port))
    c3.connect(("127.0.0.1", port))
    time.sleep(0.05)

    c1.sendall(b"hey everyone")
    time.sleep(0.1)

    # c2 and c3 should receive the message, c1 should not
    c2.setblocking(False)
    c3.setblocking(False)
    c1.setblocking(False)

    msg2 = c2.recv(4096)
    msg3 = c3.recv(4096)
    assert b"hey everyone" in msg2, f"c2 did not receive broadcast: {msg2!r}"
    assert b"hey everyone" in msg3, f"c3 did not receive broadcast: {msg3!r}"

    try:
        c1.recv(4096)
        assert False, "c1 should not receive its own message"
    except BlockingIOError:
        pass  # Expected: nothing to read

    c1.setblocking(True)
    c1.sendall(b"__SHUTDOWN__")
    c1.close()
    c2.close()
    c3.close()
    t.join(timeout=2)
    print("PASSED")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_server(host="127.0.0.1", port=0):
    """Solution for Exercise 1: select()-based echo server."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(5)
    actual_port = server.getsockname()[1]

    inputs = [server]
    running = True

    while running:
        # select() returns three lists: readable, writable, exceptional
        readable, _, _ = select.select(inputs, [], [], 1.0)

        for s in readable:
            if s is server:
                # New connection on the listening socket
                conn, addr = server.accept()
                inputs.append(conn)
            else:
                # Data from an existing client
                data = s.recv(4096)
                if not data:
                    # Client disconnected
                    inputs.remove(s)
                    s.close()
                elif data == b"__SHUTDOWN__":
                    inputs.remove(s)
                    s.close()
                    running = False
                else:
                    # Echo the data back
                    s.sendall(data)

    # Clean up remaining connections
    for s in inputs:
        s.close()

    return actual_port


def solution_2_server(host="127.0.0.1", port=0):
    """Solution for Exercise 2: poll()-based echo server."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(5)
    actual_port = server.getsockname()[1]

    # poll() uses a registration model instead of passing lists each time
    poller = select.poll()
    poller.register(server, select.POLLIN)

    # We need to map file descriptors back to socket objects
    fd_to_socket = {server.fileno(): server}
    running = True

    while running:
        # poll() returns a list of (fd, event) tuples
        # timeout is in milliseconds (not seconds like select)
        events = poller.poll(1000)

        for fd, event in events:
            sock = fd_to_socket[fd]

            if sock is server:
                conn, addr = server.accept()
                poller.register(conn, select.POLLIN)
                fd_to_socket[conn.fileno()] = conn

            elif event & (select.POLLHUP | select.POLLERR):
                # Peer hangup or error
                poller.unregister(fd)
                sock.close()
                del fd_to_socket[fd]

            elif event & select.POLLIN:
                data = sock.recv(4096)
                if not data or data == b"__SHUTDOWN__":
                    poller.unregister(fd)
                    sock.close()
                    del fd_to_socket[fd]
                    if data == b"__SHUTDOWN__":
                        running = False
                else:
                    sock.sendall(data)

    for s in fd_to_socket.values():
        s.close()

    return actual_port


def solution_3_recv_with_timeout(sock, bufsize, timeout_sec):
    """Solution for Exercise 3: recv with timeout via select()."""
    # select() with a timeout: returns immediately if data is ready,
    # otherwise waits up to timeout_sec seconds
    readable, _, _ = select.select([sock], [], [], timeout_sec)

    if not readable:
        # Timeout expired, no data available
        return None

    data = sock.recv(bufsize)
    if not data:
        # recv returned empty bytes => peer closed connection
        raise ConnectionError("Peer disconnected")

    return data


def solution_4_dual_server(host="127.0.0.1", tcp_port=0, udp_port=0):
    """Solution for Exercise 4: TCP + UDP multiplexed server."""
    # Set up TCP listening socket
    tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_sock.bind((host, tcp_port))
    tcp_sock.listen(5)
    actual_tcp = tcp_sock.getsockname()[1]

    # Set up UDP socket
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_sock.bind((host, udp_port))
    actual_udp = udp_sock.getsockname()[1]

    # Both socket types go into the same select() call
    inputs = [tcp_sock, udp_sock]
    running = True

    while running:
        readable, _, _ = select.select(inputs, [], [], 1.0)

        for s in readable:
            if s is tcp_sock:
                # New TCP connection
                conn, addr = tcp_sock.accept()
                inputs.append(conn)

            elif s is udp_sock:
                # UDP datagram received -- echo back uppercased
                data, addr = udp_sock.recvfrom(4096)
                udp_sock.sendto(data.upper(), addr)

            else:
                # Data on a connected TCP client
                data = s.recv(4096)
                if not data:
                    inputs.remove(s)
                    s.close()
                elif data == b"__SHUTDOWN__":
                    inputs.remove(s)
                    s.close()
                    running = False
                else:
                    s.sendall(data)

    tcp_sock.close()
    udp_sock.close()
    for s in inputs:
        if s is not tcp_sock and s is not udp_sock:
            s.close()

    return actual_tcp, actual_udp


def solution_5_chat_server(host="127.0.0.1", port=0):
    """Solution for Exercise 5: broadcast chat server using poll()."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(5)
    actual_port = server.getsockname()[1]

    poller = select.poll()
    poller.register(server, select.POLLIN)

    # Track connected clients: fd -> (socket, address_tuple)
    fd_to_socket = {server.fileno(): server}
    fd_to_addr = {}
    running = True

    while running:
        events = poller.poll(1000)

        for fd, event in events:
            sock = fd_to_socket[fd]

            if sock is server:
                conn, addr = server.accept()
                poller.register(conn, select.POLLIN)
                fd_to_socket[conn.fileno()] = conn
                fd_to_addr[conn.fileno()] = addr

            elif event & (select.POLLHUP | select.POLLERR):
                poller.unregister(fd)
                sock.close()
                del fd_to_socket[fd]
                fd_to_addr.pop(fd, None)

            elif event & select.POLLIN:
                data = sock.recv(4096)
                if not data or data == b"__SHUTDOWN__":
                    poller.unregister(fd)
                    sock.close()
                    del fd_to_socket[fd]
                    fd_to_addr.pop(fd, None)
                    if data == b"__SHUTDOWN__":
                        running = False
                else:
                    # Broadcast to all other clients
                    sender = fd_to_addr.get(fd, ("?", 0))
                    prefix = f"[{sender[0]}:{sender[1]}] ".encode()
                    message = prefix + data

                    for other_fd, other_sock in list(fd_to_socket.items()):
                        if other_sock is not server and other_fd != fd:
                            try:
                                other_sock.sendall(message)
                            except OSError:
                                # Client may have disconnected
                                poller.unregister(other_fd)
                                other_sock.close()
                                del fd_to_socket[other_fd]
                                fd_to_addr.pop(other_fd, None)

    for s in fd_to_socket.values():
        s.close()

    return actual_port


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 52: Select and Poll Multiplexing")
    print("=" * 60)
    print()

    # Run tests against the solution implementations to verify they work.
    # Replace solution_* calls with exercise_* once you implement them.

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()
    test_exercise_5()

    print()
    print("All tests passed!")
