"""
Exercise -- Day 56: Connection Pooling
========================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_56.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why does connection pooling dramatically reduce latency in HFT systems?
    A) It compresses data before sending
    B) It avoids repeated TCP 3-way handshake and TLS negotiation overhead
    C) It uses UDP instead of TCP under the hood
    D) It enables kernel bypass for all connections

Q2: What is the primary risk of setting a connection pool size too large?
    A) Connections become faster but less reliable
    B) The kernel merges connections automatically
    C) File descriptors and memory are wasted on idle connections,
       and the remote server may reject excess connections
    D) TCP handshakes become slower

Q3: Which strategy is most appropriate for detecting stale connections
    in a pool before handing them to a caller?
    A) Rely on the OS to garbage-collect dead sockets
    B) Send a lightweight probe (e.g., TCP keepalive or application-level
       ping) and verify a response before returning the connection
    C) Check only whether the socket file descriptor is a positive integer
    D) Assume all connections are healthy if they were created recently

Q4: In a pre-warmed connection pool for HFT, what is the purpose of
    establishing connections before any trading activity begins?
    A) To reduce memory allocation during trading hours
    B) To ensure the first trade does not pay the TCP handshake and
       slow-start penalty, keeping worst-case latency predictable
    C) To prevent the OS from throttling new connections
    D) To allow the pool to resize itself dynamically

Q5: What is the correct way to make a connection pool thread-safe?
    A) Use a global interpreter lock and avoid all synchronization
    B) Create a separate pool per thread so no sharing occurs
    C) Protect shared pool state with a mutex (e.g., threading.Lock)
       and use a condition variable or semaphore for blocking waits
    D) Disable multi-threading in the application entirely

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Each new TCP connection requires a 3-way handshake (1 RTT
        minimum). With TLS, add 1-2 more round trips. Pooling reuses
        established connections, eliminating this overhead on every
        request -- critical when microseconds matter.

Q2 = C  Over-sized pools hold open sockets that consume file descriptors
        and kernel memory. The remote server may also enforce a maximum
        connection count, causing rejections. Right-sizing the pool to
        actual concurrency is essential.

Q3 = B  A lightweight probe (TCP keepalive, application ping, or a
        no-op command) verifies the connection is actually usable.
        Relying on FD checks or creation time misses connections
        broken by network failures, server restarts, or idle timeouts.

Q4 = B  Pre-warming ensures all connections are through handshake and
        TCP slow-start before the first trade. Without it, the initial
        request suffers unpredictable latency -- unacceptable when
        order-to-fill times are measured in microseconds.

Q5 = C  A mutex serializes access to the pool's internal data
        structures. A condition variable lets threads block efficiently
        when the pool is exhausted, waking up when a connection is
        returned. Per-thread pools waste resources; GIL alone does not
        protect application-level invariants across bytecode boundaries.
"""

import socket
import threading
import time
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Basic Connection Pool
# ============================================================================
# Implement a connection pool that manages a fixed number of TCP connections.
# The pool should hand out connections on request and accept them back.

class ConnectionPool:
    """
    A basic connection pool with a maximum size limit.

    Usage:
        pool = ConnectionPool(host, port, max_size=5)
        conn = pool.get_connection()
        # ... use conn ...
        pool.return_connection(conn)
        pool.close_all()
    """

    def __init__(self, host, port, max_size=5):
        """
        Args:
            host: Remote host to connect to
            port: Remote port to connect to
            max_size: Maximum number of connections the pool can hold
        """
        # TODO: Initialize the pool
        # - Store host, port, max_size
        # - Create a list/deque for available (idle) connections
        # - Track the total number of connections created (idle + in-use)
        pass

    def _create_connection(self):
        """Create a new TCP connection to the configured host:port."""
        # TODO: Create and return a new socket connection
        # - Create a socket.socket (AF_INET, SOCK_STREAM)
        # - Connect to (self.host, self.port)
        # - Return the connected socket
        pass

    def get_connection(self):
        """
        Get a connection from the pool.

        Returns an idle connection if available, otherwise creates a new
        one if under max_size. Raises RuntimeError if pool is exhausted.

        Returns:
            A connected socket object
        """
        # TODO: Implement get logic
        # 1. If idle connections are available, pop and return one
        # 2. If total connections < max_size, create a new one,
        #    increment total count, and return it
        # 3. Otherwise raise RuntimeError("Pool exhausted")
        pass

    def return_connection(self, conn):
        """Return a connection back to the pool for reuse."""
        # TODO: Append the connection back to the idle list
        pass

    def close_all(self):
        """Close all idle connections and reset the pool."""
        # TODO: Close every idle connection, clear the list, reset count
        pass


# ============================================================================
# Exercise 2: Connection Health Checks
# ============================================================================
# Extend the pool to validate connections before handing them out.
# A stale or broken connection should be discarded, not returned to callers.

class HealthCheckedPool:
    """
    Connection pool that validates connections before returning them.
    """

    def __init__(self, host, port, max_size=5):
        self.host = host
        self.port = port
        self.max_size = max_size
        self.idle = collections.deque()
        self.total_created = 0

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def is_alive(self, conn):
        """
        Check whether a connection is still usable.

        Returns:
            True if the connection appears healthy, False otherwise.
        """
        # TODO: Implement health check
        # Strategy: use a non-blocking recv peek to detect closed connections.
        # 1. Save the current socket timeout
        # 2. Set a very short timeout (e.g., 0.0001 seconds)
        # 3. Try conn.recv(1, socket.MSG_PEEK)
        #    - If recv returns b"" (empty bytes), the peer closed -> False
        #    - If recv raises socket.timeout or BlockingIOError, the
        #      connection is alive but no data waiting -> True
        #    - If recv raises OSError / socket.error -> False
        # 4. Restore the original timeout
        pass

    def get_connection(self):
        """
        Get a healthy connection from the pool.

        Discards connections that fail the health check and tries the
        next idle one. Creates new connections if needed.

        Returns:
            A connected, health-checked socket object
        """
        # TODO: Implement health-checked get
        # 1. While idle connections are available:
        #    a. Pop a connection
        #    b. If is_alive(conn), return it
        #    c. Otherwise, close it, decrement total_created, continue
        # 2. If total_created < max_size, create and return a new one
        # 3. Raise RuntimeError("Pool exhausted")
        pass

    def return_connection(self, conn):
        self.idle.append(conn)

    def close_all(self):
        while self.idle:
            c = self.idle.pop()
            c.close()
        self.total_created = 0


# ============================================================================
# Exercise 3: Automatic Reconnection
# ============================================================================
# Build a resilient connection wrapper that detects broken connections
# during send/recv and transparently reconnects.

class ResilientConnection:
    """
    A connection wrapper that automatically reconnects on failure.

    Usage:
        rc = ResilientConnection("localhost", 9999, max_retries=3)
        rc.connect()
        rc.send(b"hello")   # reconnects if broken
        data = rc.recv(1024) # reconnects if broken
        rc.close()
    """

    def __init__(self, host, port, max_retries=3, retry_delay=0.1):
        """
        Args:
            host: Remote host
            port: Remote port
            max_retries: Number of reconnection attempts before giving up
            retry_delay: Seconds to wait between retry attempts
        """
        # TODO: Store parameters and initialize self.sock = None
        pass

    def connect(self):
        """Establish the initial connection."""
        # TODO: Create a socket, connect to host:port, store in self.sock
        pass

    def _reconnect(self):
        """
        Attempt to reconnect up to max_retries times.

        Raises:
            ConnectionError if all retries are exhausted.
        """
        # TODO: Implement reconnection loop
        # 1. Close existing socket if any (ignore errors)
        # 2. Loop max_retries times:
        #    a. Try to create a new socket and connect
        #    b. If successful, return
        #    c. If failed, sleep(retry_delay) and try again
        # 3. If all retries fail, raise ConnectionError
        pass

    def send(self, data):
        """
        Send data, reconnecting if the connection is broken.

        Returns:
            Number of bytes sent
        """
        # TODO: Try self.sock.sendall(data)
        # If it raises (OSError, BrokenPipeError, ConnectionError):
        #   call self._reconnect() and retry sendall once
        # Return len(data) on success
        pass

    def recv(self, bufsize):
        """
        Receive data, reconnecting if the connection is broken.

        Returns:
            Bytes received
        """
        # TODO: Try self.sock.recv(bufsize)
        # If empty bytes or exception, reconnect and retry once
        # Return received data
        pass

    def close(self):
        """Close the connection."""
        # TODO: Close self.sock if it exists, set to None
        pass


# ============================================================================
# Exercise 4: Idle Timeout Eviction
# ============================================================================
# Connections sitting idle too long may be silently closed by firewalls or
# servers. Implement a pool that tracks last-use timestamps and evicts
# connections that have been idle beyond a threshold.

class IdleTimeoutPool:
    """
    Connection pool that automatically evicts connections idle for too long.

    Each idle connection is stored as (socket, last_used_timestamp).
    """

    def __init__(self, host, port, max_size=5, idle_timeout=30.0):
        """
        Args:
            host: Remote host
            port: Remote port
            max_size: Maximum pool size
            idle_timeout: Seconds after which an idle connection is evicted
        """
        # TODO: Initialize pool state
        # - Store config parameters
        # - self.idle: deque of (conn, last_used_time) tuples
        # - self.total_created: int
        pass

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def _evict_expired(self):
        """
        Remove and close all connections that have exceeded idle_timeout.
        """
        # TODO: Implement eviction
        # 1. Get current time
        # 2. While the front of self.idle has a timestamp older than
        #    (now - idle_timeout):
        #    a. Pop it from the left
        #    b. Close the socket
        #    c. Decrement total_created
        pass

    def get_connection(self):
        """
        Get a connection, first evicting any expired idle connections.

        Returns:
            A connected socket
        """
        # TODO: Implement
        # 1. Call self._evict_expired()
        # 2. If idle connections remain, pop one (take the socket,
        #    discard the timestamp) and return it
        # 3. If total_created < max_size, create new and return
        # 4. Raise RuntimeError("Pool exhausted")
        pass

    def return_connection(self, conn):
        """Return a connection to the pool with the current timestamp."""
        # TODO: Append (conn, time.time()) to self.idle
        pass

    def close_all(self):
        while self.idle:
            conn, _ = self.idle.pop()
            conn.close()
        self.total_created = 0


# ============================================================================
# Exercise 5: Thread-Safe Connection Pool
# ============================================================================
# Build a pool safe for concurrent use from multiple threads. Use
# threading.Lock for mutual exclusion and threading.Condition (or
# threading.Semaphore) so threads can block when the pool is exhausted
# until a connection is returned.

class ThreadSafePool:
    """
    A thread-safe connection pool with blocking get and bounded size.

    Threads that call get_connection() when the pool is exhausted will
    block (up to `wait_timeout` seconds) until a connection is returned
    by another thread.
    """

    def __init__(self, host, port, max_size=5, wait_timeout=5.0):
        """
        Args:
            host: Remote host
            port: Remote port
            max_size: Maximum connections (idle + in-use combined)
            wait_timeout: Seconds to block waiting for a free connection
        """
        # TODO: Initialize
        # - Store config
        # - self.idle = collections.deque()
        # - self.total_created = 0
        # - self.lock = threading.Lock()
        # - self.not_empty = threading.Condition(self.lock)
        pass

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def get_connection(self):
        """
        Acquire a connection (thread-safe, blocking).

        Returns:
            A connected socket

        Raises:
            TimeoutError if wait_timeout is exceeded
        """
        # TODO: Implement thread-safe get
        # 1. Acquire self.lock (use 'with self.not_empty:')
        # 2. If idle connections available, pop and return
        # 3. If total_created < max_size, create new, increment, return
        # 4. Otherwise, wait on self.not_empty with timeout
        # 5. After waking, try again to pop from idle
        # 6. If still nothing, raise TimeoutError
        pass

    def return_connection(self, conn):
        """
        Return a connection to the pool and notify waiting threads.
        """
        # TODO: Implement thread-safe return
        # 1. Acquire lock
        # 2. Append conn to idle
        # 3. Notify one waiting thread via self.not_empty.notify()
        pass

    def close_all(self):
        """Close all idle connections (thread-safe)."""
        # TODO: Acquire lock, close all idle conns, reset total_created
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

class _SolutionConnectionPool:
    """Solution for Exercise 1."""

    def __init__(self, host, port, max_size=5):
        self.host = host
        self.port = port
        self.max_size = max_size
        self.idle = collections.deque()
        self.total_created = 0

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def get_connection(self):
        if self.idle:
            return self.idle.pop()
        if self.total_created < self.max_size:
            conn = self._create_connection()
            self.total_created += 1
            return conn
        raise RuntimeError("Pool exhausted")

    def return_connection(self, conn):
        self.idle.append(conn)

    def close_all(self):
        while self.idle:
            self.idle.pop().close()
        self.total_created = 0


class _SolutionHealthCheckedPool:
    """Solution for Exercise 2."""

    def __init__(self, host, port, max_size=5):
        self.host = host
        self.port = port
        self.max_size = max_size
        self.idle = collections.deque()
        self.total_created = 0

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def is_alive(self, conn):
        original_timeout = conn.gettimeout()
        try:
            conn.settimeout(0.0001)
            data = conn.recv(1, socket.MSG_PEEK)
            if data == b"":
                return False
            return True
        except (socket.timeout, BlockingIOError):
            return True
        except (OSError, socket.error):
            return False
        finally:
            try:
                conn.settimeout(original_timeout)
            except OSError:
                pass

    def get_connection(self):
        while self.idle:
            conn = self.idle.pop()
            if self.is_alive(conn):
                return conn
            conn.close()
            self.total_created -= 1
        if self.total_created < self.max_size:
            conn = self._create_connection()
            self.total_created += 1
            return conn
        raise RuntimeError("Pool exhausted")

    def return_connection(self, conn):
        self.idle.append(conn)

    def close_all(self):
        while self.idle:
            self.idle.pop().close()
        self.total_created = 0


class _SolutionResilientConnection:
    """Solution for Exercise 3."""

    def __init__(self, host, port, max_retries=3, retry_delay=0.1):
        self.host = host
        self.port = port
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.sock = None

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((self.host, self.port))

    def _reconnect(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        for attempt in range(self.max_retries):
            try:
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.sock.connect((self.host, self.port))
                return
            except OSError:
                if self.sock is not None:
                    try:
                        self.sock.close()
                    except OSError:
                        pass
                    self.sock = None
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
        raise ConnectionError(
            f"Failed to reconnect after {self.max_retries} attempts"
        )

    def send(self, data):
        try:
            self.sock.sendall(data)
            return len(data)
        except (OSError, BrokenPipeError, ConnectionError):
            self._reconnect()
            self.sock.sendall(data)
            return len(data)

    def recv(self, bufsize):
        try:
            data = self.sock.recv(bufsize)
            if data == b"":
                self._reconnect()
                data = self.sock.recv(bufsize)
            return data
        except (OSError, ConnectionError):
            self._reconnect()
            return self.sock.recv(bufsize)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


class _SolutionIdleTimeoutPool:
    """Solution for Exercise 4."""

    def __init__(self, host, port, max_size=5, idle_timeout=30.0):
        self.host = host
        self.port = port
        self.max_size = max_size
        self.idle_timeout = idle_timeout
        self.idle = collections.deque()
        self.total_created = 0

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def _evict_expired(self):
        now = time.time()
        while self.idle:
            conn, last_used = self.idle[0]
            if now - last_used > self.idle_timeout:
                self.idle.popleft()
                try:
                    conn.close()
                except OSError:
                    pass
                self.total_created -= 1
            else:
                break

    def get_connection(self):
        self._evict_expired()
        if self.idle:
            conn, _ = self.idle.pop()
            return conn
        if self.total_created < self.max_size:
            conn = self._create_connection()
            self.total_created += 1
            return conn
        raise RuntimeError("Pool exhausted")

    def return_connection(self, conn):
        self.idle.append((conn, time.time()))

    def close_all(self):
        while self.idle:
            conn, _ = self.idle.pop()
            try:
                conn.close()
            except OSError:
                pass
        self.total_created = 0


class _SolutionThreadSafePool:
    """Solution for Exercise 5."""

    def __init__(self, host, port, max_size=5, wait_timeout=5.0):
        self.host = host
        self.port = port
        self.max_size = max_size
        self.wait_timeout = wait_timeout
        self.idle = collections.deque()
        self.total_created = 0
        self.lock = threading.Lock()
        self.not_empty = threading.Condition(self.lock)

    def _create_connection(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((self.host, self.port))
        return sock

    def get_connection(self):
        with self.not_empty:
            if self.idle:
                return self.idle.pop()
            if self.total_created < self.max_size:
                self.total_created += 1
                # Release lock during connect (IO-bound)
                conn = self._create_connection()
                return conn
            # Pool exhausted -- wait for a return
            if not self.not_empty.wait(timeout=self.wait_timeout):
                raise TimeoutError(
                    "Timed out waiting for a connection from the pool"
                )
            if self.idle:
                return self.idle.pop()
            raise TimeoutError("No connection available after wake-up")

    def return_connection(self, conn):
        with self.not_empty:
            self.idle.append(conn)
            self.not_empty.notify()

    def close_all(self):
        with self.lock:
            while self.idle:
                try:
                    self.idle.pop().close()
                except OSError:
                    pass
            self.total_created = 0


# ============================================================================
# Test Helpers
# ============================================================================

def _start_echo_server(ready_event, shutdown_event, host="127.0.0.1",
                       port=0, result_holder=None):
    """Start a simple echo server in a thread. Returns actual port via
    result_holder (a list)."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(32)
    server.settimeout(0.5)
    if result_holder is not None:
        result_holder.append(server.getsockname()[1])
    ready_event.set()

    clients = []
    while not shutdown_event.is_set():
        try:
            client, _ = server.accept()
            client.settimeout(0.5)
            clients.append(client)
            t = threading.Thread(target=_echo_handler,
                                 args=(client, shutdown_event), daemon=True)
            t.start()
        except socket.timeout:
            continue
    for c in clients:
        try:
            c.close()
        except OSError:
            pass
    server.close()


def _echo_handler(client, shutdown_event):
    """Echo received data back to the client."""
    while not shutdown_event.is_set():
        try:
            data = client.recv(4096)
            if not data:
                break
            client.sendall(data)
        except (socket.timeout, OSError):
            break
    try:
        client.close()
    except OSError:
        pass


# ============================================================================
# Test Harness
# ============================================================================

def run_tests():
    print("=" * 60)
    print("Day 56: Connection Pooling -- Tests")
    print("=" * 60)

    # Start a background echo server for testing
    ready = threading.Event()
    shutdown = threading.Event()
    port_holder = []
    server_thread = threading.Thread(
        target=_start_echo_server,
        args=(ready, shutdown, "127.0.0.1", 0, port_holder),
        daemon=True,
    )
    server_thread.start()
    ready.wait(timeout=3.0)
    test_port = port_holder[0]
    test_host = "127.0.0.1"

    try:
        _test_basic_pool(test_host, test_port)
        _test_health_checks(test_host, test_port)
        _test_reconnection(test_host, test_port)
        _test_idle_timeout(test_host, test_port)
        _test_thread_safe_pool(test_host, test_port)
    finally:
        shutdown.set()
        server_thread.join(timeout=3.0)

    print("\n" + "=" * 60)
    print("All tests passed!")
    print("=" * 60)


def _test_basic_pool(host, port):
    print("\n[Exercise 1] Basic Connection Pool")
    Pool = ConnectionPool if ConnectionPool.__init__ is not object.__init__ \
        else _SolutionConnectionPool
    pool = Pool(host, port, max_size=3)

    # Get connections up to max
    conns = []
    for i in range(3):
        c = pool.get_connection()
        conns.append(c)
    print(f"  Acquired 3 connections (max_size=3)")

    # Pool should be exhausted
    exhausted = False
    try:
        pool.get_connection()
    except RuntimeError:
        exhausted = True
    assert exhausted, "Pool should raise RuntimeError when exhausted"
    print(f"  Pool correctly raises RuntimeError when exhausted")

    # Return one, get it back
    pool.return_connection(conns.pop())
    c = pool.get_connection()
    conns.append(c)
    print(f"  Returned and re-acquired a connection")

    # Verify connections work (echo test)
    conns[0].sendall(b"ping")
    resp = conns[0].recv(1024)
    assert resp == b"ping", f"Expected b'ping', got {resp!r}"
    print(f"  Echo test passed on pooled connection")

    for c in conns:
        c.close()
    pool.close_all()
    print("  PASSED")


def _test_health_checks(host, port):
    print("\n[Exercise 2] Connection Health Checks")
    Pool = HealthCheckedPool \
        if HealthCheckedPool.is_alive is not None \
        and HealthCheckedPool.is_alive.__code__.co_code != b'd\x00S\x00' \
        else _SolutionHealthCheckedPool
    pool = Pool(host, port, max_size=3)

    # Get a connection, verify it is alive
    conn = pool.get_connection()
    alive = pool.is_alive(conn)
    assert alive, "Fresh connection should be alive"
    print(f"  Fresh connection is_alive() = True")

    # Close it manually to simulate a broken connection, then return it
    peer_fd = conn.fileno()
    conn.close()
    pool.idle.append(conn)
    pool.total_created += 0  # already counted

    # Getting a connection should skip the dead one and create a new one
    conn2 = pool.get_connection()
    conn2.sendall(b"health")
    resp = conn2.recv(1024)
    assert resp == b"health", f"Expected b'health', got {resp!r}"
    print(f"  Skipped dead connection, got a healthy one")

    conn2.close()
    pool.close_all()
    print("  PASSED")


def _test_reconnection(host, port):
    print("\n[Exercise 3] Automatic Reconnection")
    RC = ResilientConnection \
        if ResilientConnection.__init__ is not object.__init__ \
        else _SolutionResilientConnection
    rc = RC(host, port, max_retries=3, retry_delay=0.05)
    rc.connect()

    # Normal send/recv
    rc.send(b"test1")
    data = rc.recv(1024)
    assert data == b"test1", f"Expected b'test1', got {data!r}"
    print(f"  Normal send/recv works")

    # Simulate a broken connection by closing the underlying socket
    rc.sock.close()

    # The next send should trigger a reconnect
    rc.send(b"test2")
    data = rc.recv(1024)
    assert data == b"test2", f"Expected b'test2', got {data!r}"
    print(f"  Transparent reconnection after broken connection works")

    rc.close()
    print("  PASSED")


def _test_idle_timeout(host, port):
    print("\n[Exercise 4] Idle Timeout Eviction")
    Pool = IdleTimeoutPool \
        if IdleTimeoutPool.__init__ is not object.__init__ \
        else _SolutionIdleTimeoutPool

    # Use a very short timeout for testing
    pool = Pool(host, port, max_size=3, idle_timeout=0.3)

    c1 = pool.get_connection()
    c2 = pool.get_connection()
    pool.return_connection(c1)
    pool.return_connection(c2)
    assert len(pool.idle) == 2, "Should have 2 idle connections"
    print(f"  Returned 2 connections to pool (idle_timeout=0.3s)")

    # Wait for timeout
    time.sleep(0.5)

    # Getting a connection should evict expired ones and create fresh
    c3 = pool.get_connection()
    c3.sendall(b"timeout_test")
    resp = c3.recv(1024)
    assert resp == b"timeout_test"
    print(f"  After 0.5s sleep, expired connections were evicted")
    print(f"  Pool created a fresh connection (total_created={pool.total_created})")
    assert pool.total_created == 1, \
        f"Expected 1 active connection, got {pool.total_created}"

    c3.close()
    pool.close_all()
    print("  PASSED")


def _test_thread_safe_pool(host, port):
    print("\n[Exercise 5] Thread-Safe Connection Pool")
    Pool = ThreadSafePool \
        if ThreadSafePool.__init__ is not object.__init__ \
        else _SolutionThreadSafePool
    pool = Pool(host, port, max_size=3, wait_timeout=3.0)

    errors = []
    successes = [0]
    lock = threading.Lock()

    def worker(worker_id):
        try:
            conn = pool.get_connection()
            msg = f"worker{worker_id}".encode()
            conn.sendall(msg)
            data = conn.recv(1024)
            assert data == msg, f"Worker {worker_id}: expected {msg!r}, got {data!r}"
            time.sleep(0.05)  # simulate work
            pool.return_connection(conn)
            with lock:
                successes[0] += 1
        except Exception as e:
            with lock:
                errors.append((worker_id, str(e)))

    # Launch more threads than pool size to force contention
    threads = []
    for i in range(8):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()

    for t in threads:
        t.join(timeout=10.0)

    if errors:
        for wid, msg in errors:
            print(f"  Worker {wid} error: {msg}")
    assert not errors, f"Thread-safe pool had errors: {errors}"
    assert successes[0] == 8, f"Expected 8 successes, got {successes[0]}"
    print(f"  8 concurrent workers shared 3 connections successfully")

    pool.close_all()
    print("  PASSED")


if __name__ == "__main__":
    run_tests()
