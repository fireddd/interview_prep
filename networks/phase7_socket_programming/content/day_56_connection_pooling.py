"""
================================================================================
DAY 56 - CONNECTION POOLING: PRE-CONNECTED SOCKETS, RECONNECTION, HEALTH CHECKS
================================================================================

Phase 7: Socket Programming | Connection Pooling for High-Performance Systems

Topics Covered:
    - Connection pool architecture and lifecycle
    - Pre-warming connections to eliminate handshake latency
    - Health checking strategies (keepalive, heartbeat, probe-on-checkout)
    - Reconnection with exponential backoff and jitter
    - Circuit breaker pattern for fault tolerance
    - HFT-specific connection management and failover

=============================================================================
SECTION 1: WHY CONNECTION POOLING
=============================================================================

Every TCP connection requires a three-way handshake before data can flow.
This costs 1.5 round-trip times (RTT) -- an eternity in latency-sensitive
systems.

    TCP Handshake Cost:
    -------------------
    Client                          Server
      |  -------- SYN -------->       |     \
      |  <----- SYN+ACK ------       |      > 1.5 RTT
      |  -------- ACK -------->       |     /
      |  -------- DATA ------->       |  (first byte can flow)
      |                               |
      Total setup cost: 1.5 RTT
      At 100us RTT (colocation): 150 us wasted
      At 1ms RTT (cross-DC):     1.5 ms wasted
      At 50ms RTT (cross-region): 75 ms wasted

Connection pooling eliminates this cost by maintaining a set of pre-
established, ready-to-use connections.

    Pool Architecture:
    +---------------------------------------------------------+
    |                   Connection Pool                       |
    |                                                         |
    |  +--------+  +--------+  +--------+  +--------+        |
    |  | conn 1 |  | conn 2 |  | conn 3 |  | conn 4 |        |
    |  | IDLE   |  | IN-USE |  | IDLE   |  | STALE  |        |
    |  +--------+  +--------+  +--------+  +--------+        |
    |       |                       |            |            |
    |       v                       v            v            |
    |  [available queue]       [available]   [evict/replace]  |
    |                                                         |
    |  Config: min_size=2, max_size=8, idle_timeout=60s       |
    |  Health: probe_interval=5s, probe_timeout=1s            |
    +---------------------------------------------------------+
          |            ^
          | acquire()  | release()
          v            |
    +-------------------+
    |   Application     |
    |   (trading engine)|
    +-------------------+

Without pooling, every request pays the handshake tax:
    Request 1: [connect 150us] [send/recv 10us]  total = 160us
    Request 2: [connect 150us] [send/recv 10us]  total = 160us
    Request 3: [connect 150us] [send/recv 10us]  total = 160us

With pooling, only the first request pays:
    Startup:   [connect 150us x N]  (one-time, before trading begins)
    Request 1: [send/recv 10us]     total = 10us
    Request 2: [send/recv 10us]     total = 10us
    Request 3: [send/recv 10us]     total = 10us

[HFT Note] Pre-warming connections during the pre-market phase (before
    04:00 ET for US equities) ensures that when the first quote arrives,
    no handshake latency contaminates the critical path. Some firms
    maintain hundreds of pre-connected sockets to exchange gateways,
    matching engines, and internal services.

=============================================================================
SECTION 2: POOL DESIGN
=============================================================================

A well-designed pool manages connections through their full lifecycle:

    Connection States:
    ------------------
    IDLE      -- in the pool, available for checkout
    IN_USE    -- checked out by application code
    STALE     -- idle too long, needs re-validation or replacement
    FAILED    -- connection error detected, must be discarded

    State Machine:
    +-------+    acquire()    +--------+
    | IDLE  | -------------> | IN_USE |
    +-------+ <------------- +--------+
        |       release()        |
        |                        | error
        v                        v
    +-------+               +--------+
    | STALE | ------------> | FAILED |
    +-------+  probe fails  +--------+
        |                        |
        | probe OK               | discard + replace
        v                        v
    +-------+               +--------+
    | IDLE  |               |  NEW   | -- connect & add to pool
    +-------+               +--------+

Pool Sizing:
    min_size   -- connections kept alive even when idle (warm standby)
    max_size   -- hard cap to prevent resource exhaustion
    idle_timeout -- how long an idle connection lives before eviction

    Too few connections:  requests queue waiting for a free slot
    Too many connections: file descriptor exhaustion, memory waste,
                          exchange-imposed connection limits

Checkout Order -- LIFO vs FIFO:

    FIFO (First-In, First-Out):
    +----+----+----+----+
    | c1 | c2 | c3 | c4 |  <-- release adds to tail
    +----+----+----+----+
      ^
      acquire takes from head (oldest connection)

    LIFO (Last-In, First-Out):
    +----+----+----+----+
    | c1 | c2 | c3 | c4 |  <-- release adds to top
    +----+----+----+----+
                       ^
                       acquire takes from top (most recently used)

    LIFO advantages for latency-sensitive systems:
    - Most recently used connection is warmest in CPU cache
    - TCP congestion window is fresh (no slow-start penalty)
    - Idle connections at the bottom naturally age out
    - Fewer connections stay hot = smaller working set

[HFT Note] LIFO checkout is strongly preferred in trading systems.
    A connection that was used 1ms ago has its TCP state (congestion
    window, RTT estimates) fully warmed. A connection idle for 30s
    may trigger TCP slow-start on the first send, adding latency.

=============================================================================
SECTION 3: HEALTH CHECKING
=============================================================================

Connections can fail silently. A socket may appear open but the remote
end has crashed, a router has dropped the route, or a firewall has
timed out the NAT entry. The pool must detect and remove dead connections.

Three Health Check Strategies:

    1. TCP Keepalive (kernel-level)
    --------------------------------
    The kernel sends empty ACK probes after an idle period.
    Default: 2 hours idle, then probe every 75s, 9 probes.
    HFT tuning: 10s idle, probe every 1s, 3 probes (detect in 13s).

    Pros: No application code needed, works for any TCP socket
    Cons: Coarse granularity, cannot check application-layer health

    2. Application-Level Heartbeat
    --------------------------------
    The application sends a "ping" message on the protocol layer.
    FIX: Heartbeat(35=0) sent every 30s with TestRequest for probing.
    Custom: periodic "PING" -> expect "PONG" within timeout.

    Pros: Detects application-level failures (process hung, etc.)
    Cons: Requires protocol support, adds traffic

    3. Probe-on-Checkout vs Background Probing
    ---------------------------------------------

    Probe-on-Checkout:
    +--------+   acquire()   +-------+   probe OK   +--------+
    |  App   | ----------->  | Pool  | ---------->  | Return |
    +--------+               +-------+              +--------+
                                |
                                | probe FAIL
                                v
                             +--------+
                             | Evict, |
                             | get    |
                             | next   |
                             +--------+

    Background Probing:
    +--------+     periodic     +-------+
    | Probe  | --------------> | Check |
    | Thread |     (every 5s)  | each  |
    +--------+                 | conn  |
                               +-------+
                                |    |
                          healthy    unhealthy
                           (keep)    (evict)

    Probe-on-checkout adds latency to every acquire() call.
    Background probing keeps acquire() fast but may miss failures
    between probe intervals.

    Best practice: Background probing + lightweight on-checkout check
    (e.g., check a "last_validated" timestamp, only probe if stale).

Detecting Half-Open Connections:
    A half-open connection occurs when one side has closed (or crashed)
    without sending FIN/RST, and the other side still thinks the
    connection is alive.

    Causes:
    - Remote host crash (no FIN sent)
    - Network partition (packets black-holed)
    - Firewall/NAT timeout (silently drops mapping)

    Detection methods:
    - TCP keepalive probes (kernel sends ACK, expects ACK back)
    - Application heartbeat timeout
    - Write succeeds but read times out (data black-holed)
    - Write triggers SIGPIPE/EPIPE (remote RST received)

[HFT Note] Exchange connections are particularly vulnerable to half-open
    states during network maintenance windows. A firm that relies solely
    on TCP keepalive with default 2-hour timeout may trade on a dead
    connection for minutes before detecting the failure. Aggressive
    application-level heartbeats (1-5 second interval) are standard.

=============================================================================
SECTION 4: RECONNECTION STRATEGIES
=============================================================================

When a connection fails, the reconnection strategy determines how quickly
service is restored without overwhelming the remote endpoint.

Exponential Backoff:
    Attempt 1: wait 100ms
    Attempt 2: wait 200ms
    Attempt 3: wait 400ms
    Attempt 4: wait 800ms
    Attempt 5: wait 1600ms (capped at max_delay)

    Formula: delay = min(base_delay * 2^attempt, max_delay)

    Problem: If 100 clients disconnect simultaneously (e.g., exchange
    restart), they all retry at the same intervals -- thundering herd.

Exponential Backoff + Jitter:
    Add randomness to spread out reconnection attempts:

    Full jitter:   delay = random(0, min(base * 2^attempt, max_delay))
    Equal jitter:  delay = base/2 + random(0, base * 2^(attempt-1))
    Decorrelated:  delay = random(base, prev_delay * 3)

    Thundering herd comparison:
    +-------+--------------------------------------------+
    | Time  | Without jitter     | With jitter           |
    +-------+--------------------------------------------+
    | T+100 | 100 clients retry  | ~10 clients retry     |
    | T+200 | 100 clients retry  | ~15 clients retry     |
    | T+400 | 100 clients retry  | ~20 clients retry     |
    +-------+--------------------------------------------+

    [HFT Note] Full jitter is preferred for exchange reconnection.
    After an exchange outage, hundreds of participants reconnect
    simultaneously. Jitter prevents the exchange gateway from being
    overwhelmed by a synchronized retry storm.

Error Codes Triggering Reconnection:
    ECONNRESET   -- remote peer reset the connection (RST received)
    EPIPE        -- write to a closed socket (remote already closed)
    ETIMEDOUT    -- connection or operation timed out
    ECONNREFUSED -- remote port not listening (server not yet up)
    EHOSTUNREACH -- no route to host (network issue)

Circuit Breaker Pattern:
    Prevents a failing connection from consuming resources with
    repeated futile reconnection attempts.

    States:
    +--------+    failure_count     +---------+
    | CLOSED | --> >= threshold --> |  OPEN   |
    | (OK)   |                     | (FAIL)  |
    +--------+                     +---------+
        ^                              |
        |   success                    | timeout expires
        |                              v
    +--------+                     +-----------+
    | CLOSED | <-- success ------- | HALF-OPEN |
    +--------+                     | (TESTING) |
                                   +-----------+
                                       |
                                       | failure
                                       v
                                   +---------+
                                   |  OPEN   |
                                   +---------+

    CLOSED:    requests flow normally, failures counted
    OPEN:      all requests fail immediately (fast-fail, no wait)
    HALF-OPEN: one test request allowed; success -> CLOSED, fail -> OPEN

    Parameters:
    failure_threshold = 5    (consecutive failures before opening)
    open_timeout      = 30s  (time in OPEN before trying HALF-OPEN)
    success_threshold = 1    (successes in HALF-OPEN to close)

=============================================================================
SECTION 5: HFT CONNECTION MANAGEMENT
=============================================================================

Trading systems have unique requirements that go beyond standard pooling:

Pre-Connected Warm Standby:
    Primary connections are always active. Backup connections to
    secondary gateways are pre-established and kept warm with
    periodic heartbeats, ready for instant failover.

    +--------+  active   +-----------+
    | Engine | =======>  | Gateway A |  (primary, carrying orders)
    +--------+  standby  +-----------+
         |       |
         +-------+-----> +-----------+
            warm         | Gateway B |  (backup, heartbeats only)
            standby      +-----------+

Session Persistence for FIX:
    FIX protocol connections carry sequence numbers that survive
    reconnection. After a disconnect:
    1. Reconnect TCP socket
    2. Send Logon(35=A) with last known MsgSeqNum
    3. Exchange sends gap-fill for any missed messages
    4. Session resumes without message loss

    This means the pool cannot simply replace a dead FIX connection
    with a fresh one -- session state must be preserved and the
    same logical session must be re-established.

Failover Pool Design:
    +---------------------------------------------------+
    |              Failover Pool Manager                |
    |                                                   |
    |  +-----------+         +-----------+              |
    |  | Primary   |  fail   | Backup    |              |
    |  | Pool      | ------> | Pool      |              |
    |  | (GW-A)    |         | (GW-B)    |              |
    |  | 4 conns   |         | 4 conns   |              |
    |  +-----------+         +-----------+              |
    |       |                     |                     |
    |  health OK             health OK                  |
    |  latency: 50us         latency: 55us              |
    |                                                   |
    |  Policy: failover if >3 consecutive failures      |
    |          or if latency > 200us for 10 probes      |
    |          failback after 60s of primary stability   |
    +---------------------------------------------------+

    [HFT Note] Some firms maintain active-active pools where orders
    are load-balanced across gateways. Others use strict primary-
    backup to avoid split-brain scenarios where the same order could
    be sent to two gateways. The choice depends on exchange rules
    about duplicate order detection.

Connection Affinity:
    Certain exchanges assign session-level state (risk limits, order
    IDs) to a specific connection. Losing that connection means
    re-authenticating and potentially losing position in the order
    queue. Pools must support "sticky" connections for these cases.

=============================================================================
SECTION 6: HFT INTERVIEW Q&A
=============================================================================

Q1: Why do HFT systems pre-establish connections rather than connect
    on demand?
A1: TCP's three-way handshake costs 1.5 RTT -- at 100us RTT in a
    colocation facility, that is 150us of pure overhead on the first
    order. In HFT, the entire order-to-fill cycle target is often
    under 10us. Pre-establishing connections during the pre-market
    phase (before trading begins) ensures zero handshake latency on
    the critical path. Additionally, TLS handshakes (if required) add
    another 1-2 RTT. Pre-connection also allows warming the TCP
    congestion window so the first real data transfer does not trigger
    slow-start behavior.

Q2: How do you detect a half-open TCP connection?
A2: A half-open connection is one where the remote side has closed or
    crashed without sending FIN/RST. Detection methods:
    (1) TCP keepalive probes -- kernel sends periodic ACKs; if no
    response after configured retries, the socket is marked dead.
    (2) Application-level heartbeats -- send a PING message and expect
    PONG within a timeout (e.g., 1-2 seconds). This catches application
    hangs that TCP keepalive misses.
    (3) Write detection -- a write() may succeed (data buffered in
    kernel) but the next write triggers EPIPE or ECONNRESET when the
    kernel discovers the peer is gone.
    Best practice: use both TCP keepalive (10s idle, 1s interval, 3
    probes) AND application heartbeats (5s interval) for defense in
    depth.

Q3: Explain exponential backoff with jitter for reconnection.
A3: Exponential backoff increases the delay between retries
    exponentially: 100ms, 200ms, 400ms, 800ms, capped at a maximum.
    This prevents a recovering server from being overwhelmed by rapid
    retries. Jitter adds randomness to each delay so that clients who
    disconnected simultaneously do not all retry at the same instant
    (thundering herd problem). Full jitter computes:
        delay = random(0, min(base * 2^attempt, max_delay))
    This spreads retries uniformly across the backoff window. Without
    jitter, N clients retrying with identical backoff create N
    synchronized spikes. With full jitter, load is smoothed.

Q4: What is the circuit breaker pattern and when would you use it?
A4: The circuit breaker has three states: CLOSED (normal operation,
    failures counted), OPEN (all requests fail immediately without
    attempting the connection), and HALF-OPEN (a single probe request
    is allowed to test recovery). After N consecutive failures, the
    breaker opens and remains open for a timeout period. It then
    transitions to half-open and allows one test. If the test succeeds,
    it closes; if it fails, it reopens.
    Use cases in HFT: protecting against a failing exchange gateway
    (stop sending orders that will never be acknowledged), preventing
    cascading failures when a downstream risk service is overloaded,
    and avoiding wasted cycles on connections that are known to be dead.
    The key insight is that failing fast is better than waiting for a
    timeout on every request.

Q5: LIFO vs FIFO connection checkout -- which is better for latency?
A5: LIFO (Last-In, First-Out) is superior for latency. The most
    recently returned connection has the warmest TCP state -- its
    congestion window is current, RTT estimates are fresh, and its
    socket buffer data may still be in CPU cache. With FIFO, the
    oldest connection is returned first, but it has been idle the
    longest and may trigger TCP slow-start. LIFO also naturally
    concentrates usage on a few connections while letting others
    age out, which reduces the active working set and improves
    cache behavior. The tradeoff is that LIFO can leave some
    connections permanently idle, but this is acceptable when those
    idle connections serve as warm standbys.

Q6: How do you handle connection failover to a backup exchange gateway?
A6: The failover pool maintains pre-established connections to both
    primary and backup gateways. Health checks continuously monitor
    the primary pool. Failover triggers include: consecutive failure
    count exceeding a threshold, latency exceeding a percentile target,
    or explicit exchange notification of maintenance. On failover:
    (1) Mark primary pool as draining -- complete in-flight orders but
    accept no new ones. (2) Switch the acquire() path to the backup
    pool. (3) For FIX sessions, initiate a Logon on the backup
    connection with the correct sequence numbers. (4) After primary
    recovery, perform failback only after a stability period (e.g.,
    60 seconds of clean health checks). Automatic failback must be
    configurable -- some firms prefer manual failback to avoid
    oscillation between gateways.

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Pre-warm all connections before the trading session begins. TCP
   handshake latency (1.5 RTT) must never appear on the critical path.

2. Use LIFO checkout to keep a small set of connections hot. The most
   recently used connection has the warmest TCP and CPU cache state.

3. Combine TCP keepalive (kernel-level) with application heartbeats
   (protocol-level) for robust detection of dead and half-open connections.

4. Apply exponential backoff WITH jitter for all reconnection logic.
   Without jitter, synchronized retries create thundering herd storms.

5. Implement the circuit breaker pattern to fail fast when a downstream
   service is confirmed dead -- waiting for timeouts wastes precious
   microseconds on the trading hot path.

6. Maintain pre-connected warm standby pools to backup gateways. Failover
   must be automatic, sub-second, and preserve session state (especially
   for FIX protocol connections with sequence number continuity).

================================================================================
"""

import threading
import time
import random
import enum
import collections


# =============================================================================
# DEMO 1: Connection Pool with Acquire/Release
# =============================================================================

class ConnectionState(enum.Enum):
    IDLE = "IDLE"
    IN_USE = "IN_USE"
    STALE = "STALE"
    FAILED = "FAILED"


class SimulatedConnection:
    """Simulated network connection for demonstration purposes."""

    _id_counter = 0
    _lock = threading.Lock()

    def __init__(self, host, port):
        with SimulatedConnection._lock:
            SimulatedConnection._id_counter += 1
            self.conn_id = SimulatedConnection._id_counter
        self.host = host
        self.port = port
        self.state = ConnectionState.IDLE
        self.created_at = time.monotonic()
        self.last_used = time.monotonic()
        self.last_validated = time.monotonic()
        self.use_count = 0
        self._alive = True

    def send(self, data):
        if not self._alive:
            raise ConnectionError(f"Connection {self.conn_id} is dead")
        self.last_used = time.monotonic()
        self.use_count += 1
        return len(data)

    def recv(self):
        if not self._alive:
            raise ConnectionError(f"Connection {self.conn_id} is dead")
        self.last_used = time.monotonic()
        return b"OK"

    def close(self):
        self._alive = False
        self.state = ConnectionState.FAILED

    def is_alive(self):
        return self._alive

    def kill(self):
        """Simulate remote side dropping connection."""
        self._alive = False

    def __repr__(self):
        age = time.monotonic() - self.created_at
        return (f"Conn(id={self.conn_id}, state={self.state.value}, "
                f"age={age:.1f}s, uses={self.use_count})")


class ConnectionPool:
    """
    Thread-safe connection pool with LIFO checkout, min/max sizing,
    idle timeout, and health validation.
    """

    def __init__(self, host, port, min_size=2, max_size=8,
                 idle_timeout=30.0, validate_on_acquire=True):
        self.host = host
        self.port = port
        self.min_size = min_size
        self.max_size = max_size
        self.idle_timeout = idle_timeout
        self.validate_on_acquire = validate_on_acquire

        self._lock = threading.Lock()
        self._available = []  # stack (LIFO)
        self._in_use = set()
        self._total_created = 0
        self._total_failed = 0

        # Pre-warm minimum connections
        for _ in range(min_size):
            conn = self._create_connection()
            self._available.append(conn)

    def _create_connection(self):
        conn = SimulatedConnection(self.host, self.port)
        self._total_created += 1
        return conn

    def _validate(self, conn):
        """Check if connection is still usable."""
        if not conn.is_alive():
            return False
        idle_time = time.monotonic() - conn.last_used
        if idle_time > self.idle_timeout:
            return False
        return True

    def acquire(self, timeout=5.0):
        """Acquire a connection from the pool (LIFO)."""
        deadline = time.monotonic() + timeout

        with self._lock:
            while self._available:
                # LIFO: pop from end (most recently returned)
                conn = self._available.pop()

                if self.validate_on_acquire and not self._validate(conn):
                    conn.close()
                    self._total_failed += 1
                    continue

                conn.state = ConnectionState.IN_USE
                self._in_use.add(conn)
                return conn

            # No available connections -- create new if under max
            if len(self._in_use) < self.max_size:
                conn = self._create_connection()
                conn.state = ConnectionState.IN_USE
                self._in_use.add(conn)
                return conn

        # Pool exhausted
        raise TimeoutError(
            f"Pool exhausted: {len(self._in_use)}/{self.max_size} in use, "
            f"no connections available within {timeout}s"
        )

    def release(self, conn):
        """Return a connection to the pool."""
        with self._lock:
            self._in_use.discard(conn)

            if not conn.is_alive():
                conn.state = ConnectionState.FAILED
                self._total_failed += 1
                # Replenish to min_size
                while len(self._available) + len(self._in_use) < self.min_size:
                    new_conn = self._create_connection()
                    self._available.append(new_conn)
                return

            conn.state = ConnectionState.IDLE
            conn.last_used = time.monotonic()
            # LIFO: append to end
            self._available.append(conn)

    def stats(self):
        with self._lock:
            return {
                "available": len(self._available),
                "in_use": len(self._in_use),
                "total_created": self._total_created,
                "total_failed": self._total_failed,
            }

    def close_all(self):
        with self._lock:
            for conn in self._available:
                conn.close()
            for conn in self._in_use:
                conn.close()
            self._available.clear()
            self._in_use.clear()


def demo_connection_pool():
    """
    Demonstrate a connection pool with LIFO checkout, acquire/release,
    min/max sizing, and connection validation.
    """
    print("=" * 70)
    print("DEMO 1: Connection Pool with Acquire/Release")
    print("=" * 70)

    pool = ConnectionPool("exchange.example.com", 9100,
                          min_size=2, max_size=5, idle_timeout=10.0)
    print(f"\n[1] Pool initialized (pre-warmed with min_size connections):")
    print(f"    {pool.stats()}")

    # Acquire and use connections
    print(f"\n[2] Acquiring connections:")
    conns = []
    for i in range(4):
        c = pool.acquire()
        c.send(f"ORDER-{i+1}".encode())
        c.recv()
        conns.append(c)
        print(f"    Acquired: {c}")
    print(f"    Pool stats: {pool.stats()}")

    # Release connections
    print(f"\n[3] Releasing connections:")
    for c in conns:
        pool.release(c)
    print(f"    Pool stats after release: {pool.stats()}")

    # Demonstrate LIFO behavior
    print(f"\n[4] LIFO checkout verification:")
    c1 = pool.acquire()
    print(f"    First acquire  -> conn_id={c1.conn_id} (should be most recently released)")
    c2 = pool.acquire()
    print(f"    Second acquire -> conn_id={c2.conn_id} (should be second most recent)")
    pool.release(c1)
    pool.release(c2)

    # Simulate a failed connection
    print(f"\n[5] Handling failed connections:")
    c = pool.acquire()
    print(f"    Acquired: {c}")
    c.kill()  # Simulate remote side dropping
    print(f"    Connection killed (simulated remote crash)")
    pool.release(c)
    print(f"    Released dead connection -- pool auto-replenishes to min_size")
    print(f"    Pool stats: {pool.stats()}")

    # Pool exhaustion
    print(f"\n[6] Pool exhaustion (max_size=5):")
    held = []
    for i in range(5):
        held.append(pool.acquire())
    print(f"    Acquired {len(held)} connections (pool at max)")
    try:
        pool.acquire(timeout=0.1)
    except TimeoutError as e:
        print(f"    TimeoutError: {e}")
    for c in held:
        pool.release(c)

    pool.close_all()
    print(f"\n    TAKEAWAY: LIFO checkout returns the warmest connection.")
    print(f"    Pre-warming eliminates handshake cost from the hot path.")


# =============================================================================
# DEMO 2: Health Checker
# =============================================================================

def demo_health_checker():
    """
    Background health check that probes connections, marks stale ones,
    and removes failed connections from the pool.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: Background Health Checker")
    print("=" * 70)

    pool = ConnectionPool("exchange.example.com", 9100,
                          min_size=4, max_size=8, idle_timeout=60.0,
                          validate_on_acquire=False)

    stop_event = threading.Event()
    health_log = []

    def health_check_loop(pool, interval, stop_event):
        """Background thread that probes idle connections."""
        while not stop_event.is_set():
            with pool._lock:
                healthy = 0
                removed = 0
                checked = len(pool._available)
                survivors = []
                for conn in pool._available:
                    if conn.is_alive():
                        conn.last_validated = time.monotonic()
                        healthy += 1
                        survivors.append(conn)
                    else:
                        conn.state = ConnectionState.FAILED
                        pool._total_failed += 1
                        removed += 1
                pool._available = survivors

                # Replenish to min_size
                while (len(pool._available) + len(pool._in_use)) < pool.min_size:
                    new_conn = pool._create_connection()
                    pool._available.append(new_conn)
                    healthy += 1

            health_log.append({
                "time": time.monotonic(),
                "checked": checked,
                "healthy": healthy,
                "removed": removed,
            })
            stop_event.wait(interval)

    print(f"\n[1] Starting health checker (interval=0.2s):")
    print(f"    Initial pool: {pool.stats()}")

    checker = threading.Thread(
        target=health_check_loop,
        args=(pool, 0.2, stop_event),
        daemon=True
    )
    checker.start()

    # Let it run a couple of cycles
    time.sleep(0.5)

    # Kill some connections to simulate failures
    print(f"\n[2] Killing 2 connections to simulate remote failures:")
    with pool._lock:
        killed = 0
        for conn in pool._available:
            if killed < 2:
                conn.kill()
                killed += 1
                print(f"    Killed conn_id={conn.conn_id}")

    # Wait for health checker to detect and replace
    time.sleep(0.5)

    print(f"\n[3] After health checker detects failures:")
    print(f"    Pool stats: {pool.stats()}")

    # Print health check log
    print(f"\n[4] Health check log:")
    print(f"    {'Cycle':>6} {'Checked':>8} {'Healthy':>8} {'Removed':>8}")
    print(f"    {'-'*6} {'-'*8} {'-'*8} {'-'*8}")
    for i, entry in enumerate(health_log):
        print(f"    {i+1:>6} {entry['checked']:>8} {entry['healthy']:>8} {entry['removed']:>8}")

    stop_event.set()
    checker.join(timeout=1)
    pool.close_all()

    print(f"\n    TAKEAWAY: Background health checks detect dead connections")
    print(f"    between usage intervals, keeping acquire() latency low.")


# =============================================================================
# DEMO 3: Reconnection with Exponential Backoff + Jitter
# =============================================================================

def demo_reconnection_backoff():
    """
    Demonstrate exponential backoff with jitter for reconnection.
    Shows timing of retry attempts and thundering herd mitigation.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: Reconnection with Exponential Backoff + Jitter")
    print("=" * 70)

    def compute_backoff_no_jitter(attempt, base_ms=100, max_ms=5000):
        """Pure exponential backoff without jitter."""
        delay = min(base_ms * (2 ** attempt), max_ms)
        return delay

    def compute_backoff_full_jitter(attempt, base_ms=100, max_ms=5000):
        """Exponential backoff with full jitter (AWS-recommended)."""
        cap = min(base_ms * (2 ** attempt), max_ms)
        return random.uniform(0, cap)

    def compute_backoff_equal_jitter(attempt, base_ms=100, max_ms=5000):
        """Exponential backoff with equal jitter."""
        cap = min(base_ms * (2 ** attempt), max_ms)
        half = cap / 2
        return half + random.uniform(0, half)

    # Show retry timing for each strategy
    print(f"\n[1] Retry timing comparison (base=100ms, max=5000ms):")
    print(f"    {'Attempt':>8} {'No Jitter':>12} {'Full Jitter':>13} {'Equal Jitter':>14}")
    print(f"    {'-'*8} {'-'*12} {'-'*13} {'-'*14}")

    random.seed(42)  # Reproducible demo
    for attempt in range(8):
        no_j = compute_backoff_no_jitter(attempt)
        full_j = compute_backoff_full_jitter(attempt)
        equal_j = compute_backoff_equal_jitter(attempt)
        print(f"    {attempt:>8} {no_j:>10.0f}ms {full_j:>11.1f}ms {equal_j:>12.1f}ms")

    # Simulate reconnection with backoff
    print(f"\n[2] Simulated reconnection sequence (server comes up at attempt 4):")
    random.seed(123)
    server_up_at_attempt = 4
    base_ms = 100
    max_ms = 3000
    total_wait = 0.0

    for attempt in range(7):
        delay = compute_backoff_full_jitter(attempt, base_ms, max_ms)
        total_wait += delay

        if attempt < server_up_at_attempt:
            status = "ECONNREFUSED"
        else:
            status = "CONNECTED"

        print(f"    Attempt {attempt}: wait {delay:7.1f}ms, "
              f"total_elapsed={total_wait:8.1f}ms -> {status}")
        if status == "CONNECTED":
            break

    # Thundering herd simulation
    print(f"\n[3] Thundering herd simulation (50 clients, attempt #3):")
    random.seed(None)  # Truly random
    n_clients = 50

    # Without jitter -- all retry at same time
    no_jitter_times = [compute_backoff_no_jitter(3)] * n_clients

    # With full jitter -- spread out
    jitter_times = [compute_backoff_full_jitter(3) for _ in range(n_clients)]

    # Bucket into 100ms windows
    def bucket_count(times, bucket_size=100):
        buckets = collections.defaultdict(int)
        for t in times:
            b = int(t / bucket_size) * bucket_size
            buckets[b] += 1
        return dict(sorted(buckets.items()))

    print(f"\n    Without jitter (all clients retry at {no_jitter_times[0]:.0f}ms):")
    no_j_buckets = bucket_count(no_jitter_times)
    for window, count in no_j_buckets.items():
        bar = "#" * count
        print(f"      {window:>5}-{window+100:<5}ms: {bar} ({count})")

    print(f"\n    With full jitter (spread across 0-{compute_backoff_no_jitter(3):.0f}ms):")
    j_buckets = bucket_count(jitter_times)
    for window, count in sorted(j_buckets.items()):
        bar = "#" * count
        print(f"      {window:>5}-{window+100:<5}ms: {bar} ({count})")

    # Error code handling
    print(f"\n[4] Error codes that trigger reconnection:")
    error_codes = [
        ("ECONNRESET",   104, "Remote peer sent RST (connection reset)"),
        ("EPIPE",         32, "Write to closed socket (broken pipe)"),
        ("ETIMEDOUT",    110, "Connection or operation timed out"),
        ("ECONNREFUSED", 111, "Remote port not listening"),
        ("EHOSTUNREACH", 113, "No route to host"),
    ]
    print(f"    {'Error':<16} {'Code':>5} {'Meaning'}")
    print(f"    {'-'*16} {'-'*5} {'-'*45}")
    for name, code, meaning in error_codes:
        print(f"    {name:<16} {code:>5} {meaning}")

    print(f"\n    TAKEAWAY: Full jitter smooths reconnection load by 5-10x,")
    print(f"    preventing synchronized retry storms after outages.")


# =============================================================================
# DEMO 4: Circuit Breaker
# =============================================================================

class CircuitBreakerState(enum.Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    """
    Circuit breaker that protects against repeated failures.
    CLOSED -> OPEN after failure_threshold consecutive failures.
    OPEN -> HALF_OPEN after open_timeout seconds.
    HALF_OPEN -> CLOSED on success, OPEN on failure.
    """

    def __init__(self, failure_threshold=3, open_timeout=2.0,
                 success_threshold=1):
        self.failure_threshold = failure_threshold
        self.open_timeout = open_timeout
        self.success_threshold = success_threshold

        self.state = CircuitBreakerState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time = 0.0
        self.total_calls = 0
        self.total_blocked = 0
        self._lock = threading.Lock()

    def allow_request(self):
        """Check if a request should be allowed through."""
        with self._lock:
            self.total_calls += 1

            if self.state == CircuitBreakerState.CLOSED:
                return True

            if self.state == CircuitBreakerState.OPEN:
                elapsed = time.monotonic() - self.last_failure_time
                if elapsed >= self.open_timeout:
                    self.state = CircuitBreakerState.HALF_OPEN
                    self.success_count = 0
                    return True
                self.total_blocked += 1
                return False

            if self.state == CircuitBreakerState.HALF_OPEN:
                return True

        return False

    def record_success(self):
        with self._lock:
            if self.state == CircuitBreakerState.HALF_OPEN:
                self.success_count += 1
                if self.success_count >= self.success_threshold:
                    self.state = CircuitBreakerState.CLOSED
                    self.failure_count = 0
            else:
                self.failure_count = 0

    def record_failure(self):
        with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.monotonic()

            if self.state == CircuitBreakerState.HALF_OPEN:
                self.state = CircuitBreakerState.OPEN
            elif self.failure_count >= self.failure_threshold:
                self.state = CircuitBreakerState.OPEN


def demo_circuit_breaker():
    """
    Implement and demonstrate a circuit breaker with closed/open/half-open
    state transitions.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: Circuit Breaker Pattern")
    print("=" * 70)

    cb = CircuitBreaker(failure_threshold=3, open_timeout=1.0,
                        success_threshold=1)

    server_healthy = True
    call_log = []

    def simulate_call(breaker, call_num):
        """Simulate a network call through the circuit breaker."""
        if not breaker.allow_request():
            call_log.append((call_num, breaker.state.value, "BLOCKED"))
            return

        # Simulate the actual call
        if server_healthy:
            breaker.record_success()
            call_log.append((call_num, breaker.state.value, "SUCCESS"))
        else:
            breaker.record_failure()
            call_log.append((call_num, breaker.state.value, "FAILURE"))

    # Phase 1: Normal operation
    print(f"\n[1] Normal operation (server healthy):")
    for i in range(3):
        simulate_call(cb, i + 1)
    print(f"    State: {cb.state.value}, failures: {cb.failure_count}")

    # Phase 2: Server goes down
    print(f"\n[2] Server goes down -- failures accumulate:")
    server_healthy = False
    for i in range(5):
        simulate_call(cb, i + 4)
    print(f"    State: {cb.state.value}, failures: {cb.failure_count}")
    print(f"    Blocked calls: {cb.total_blocked}")

    # Phase 3: Wait for open timeout
    print(f"\n[3] Waiting for open_timeout ({cb.open_timeout}s)...")
    time.sleep(cb.open_timeout + 0.1)

    # Phase 4: Half-open -- server still down
    print(f"\n[4] Circuit half-open, probe fails (server still down):")
    simulate_call(cb, 9)
    print(f"    State: {cb.state.value}")

    # Phase 5: Wait again, server recovers
    time.sleep(cb.open_timeout + 0.1)
    server_healthy = True
    print(f"\n[5] Server recovers, circuit half-open, probe succeeds:")
    simulate_call(cb, 10)
    print(f"    State: {cb.state.value}")

    # Phase 6: Back to normal
    print(f"\n[6] Circuit closed, normal operation resumed:")
    for i in range(3):
        simulate_call(cb, i + 11)
    print(f"    State: {cb.state.value}")

    # Print full call log
    print(f"\n[7] Full call log:")
    print(f"    {'Call#':>6} {'CB State':>12} {'Result':>10}")
    print(f"    {'-'*6} {'-'*12} {'-'*10}")
    for call_num, state, result in call_log:
        print(f"    {call_num:>6} {state:>12} {result:>10}")

    print(f"\n    Stats: total_calls={cb.total_calls}, "
          f"total_blocked={cb.total_blocked}")
    print(f"\n    TAKEAWAY: Circuit breakers prevent wasting time on known-dead")
    print(f"    connections. Fail-fast saves microseconds on every blocked call.")


# =============================================================================
# DEMO 5: HFT Failover Pool
# =============================================================================

def demo_hft_failover_pool():
    """
    Simulate primary/backup connection pools with automatic failover
    and failback, modeled after exchange gateway redundancy.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: HFT Failover Pool (Primary/Backup)")
    print("=" * 70)

    class FailoverPool:
        """Manages primary and backup connection pools with auto-failover."""

        def __init__(self):
            self.primary = ConnectionPool(
                "exchange-gw-a.example.com", 9100,
                min_size=3, max_size=6
            )
            self.backup = ConnectionPool(
                "exchange-gw-b.example.com", 9200,
                min_size=2, max_size=6
            )
            self.active_pool = "primary"
            self.consecutive_failures = 0
            self.failover_threshold = 3
            self.failback_stability_time = 1.0  # seconds
            self.last_failover_time = 0.0
            self.failover_count = 0
            self._lock = threading.Lock()
            self.event_log = []

        def _log_event(self, event):
            self.event_log.append((time.monotonic(), event))

        def acquire(self):
            with self._lock:
                pool = self.primary if self.active_pool == "primary" else self.backup
                pool_name = self.active_pool
            try:
                conn = pool.acquire(timeout=0.5)
                with self._lock:
                    self.consecutive_failures = 0
                return conn, pool_name
            except (TimeoutError, ConnectionError):
                with self._lock:
                    self.consecutive_failures += 1
                    if self.consecutive_failures >= self.failover_threshold:
                        self._do_failover()
                raise

        def release(self, conn, pool_name):
            pool = self.primary if pool_name == "primary" else self.backup
            pool.release(conn)

        def _do_failover(self):
            """Switch to backup pool. Must be called with _lock held."""
            old = self.active_pool
            self.active_pool = "backup" if old == "primary" else "primary"
            self.consecutive_failures = 0
            self.failover_count += 1
            self.last_failover_time = time.monotonic()
            self._log_event(f"FAILOVER: {old} -> {self.active_pool}")

        def attempt_failback(self):
            """Try to fail back to primary if it is healthy."""
            with self._lock:
                if self.active_pool == "primary":
                    return False
                elapsed = time.monotonic() - self.last_failover_time
                if elapsed < self.failback_stability_time:
                    return False

            # Test primary health
            try:
                test_conn = self.primary.acquire(timeout=0.5)
                test_conn.send(b"HEALTH_CHECK")
                test_conn.recv()
                self.primary.release(test_conn)

                with self._lock:
                    self.active_pool = "primary"
                    self.consecutive_failures = 0
                    self._log_event("FAILBACK: backup -> primary")
                return True
            except (TimeoutError, ConnectionError):
                return False

        def stats(self):
            return {
                "active": self.active_pool,
                "primary": self.primary.stats(),
                "backup": self.backup.stats(),
                "failover_count": self.failover_count,
            }

        def close_all(self):
            self.primary.close_all()
            self.backup.close_all()

    fp = FailoverPool()

    # Normal operation on primary
    print(f"\n[1] Normal operation on primary gateway:")
    print(f"    Active pool: {fp.active_pool}")
    for i in range(5):
        conn, pool_name = fp.acquire()
        conn.send(f"ORDER-{i+1}".encode())
        conn.recv()
        fp.release(conn, pool_name)
    print(f"    Sent 5 orders via {fp.active_pool}")
    print(f"    Stats: {fp.stats()}")

    # Simulate primary failure
    print(f"\n[2] Simulating primary gateway failure:")
    with fp.primary._lock:
        for conn in fp.primary._available:
            conn.kill()
        print(f"    Killed all primary connections")

    print(f"\n[3] Orders trigger failover after {fp.failover_threshold} failures:")
    for i in range(5):
        try:
            conn, pool_name = fp.acquire()
            conn.send(f"ORDER-{i+6}".encode())
            conn.recv()
            fp.release(conn, pool_name)
            print(f"    Order {i+6}: sent via {pool_name}")
        except (TimeoutError, ConnectionError) as e:
            print(f"    Order {i+6}: FAILED ({type(e).__name__})")

    print(f"    Active pool after failover: {fp.active_pool}")
    print(f"    Failover count: {fp.failover_count}")

    # Continue on backup
    print(f"\n[4] Continued operation on backup gateway:")
    for i in range(3):
        conn, pool_name = fp.acquire()
        conn.send(f"ORDER-{i+11}".encode())
        conn.recv()
        fp.release(conn, pool_name)
    print(f"    Sent 3 more orders via {fp.active_pool}")

    # Simulate primary recovery and failback
    print(f"\n[5] Primary recovers -- attempting failback:")
    # Re-warm primary pool
    fp.primary = ConnectionPool(
        "exchange-gw-a.example.com", 9100, min_size=3, max_size=6
    )
    time.sleep(fp.failback_stability_time + 0.1)
    success = fp.attempt_failback()
    print(f"    Failback successful: {success}")
    print(f"    Active pool: {fp.active_pool}")

    # Show event log
    print(f"\n[6] Failover event log:")
    for ts, event in fp.event_log:
        print(f"    [{ts:.3f}] {event}")

    fp.close_all()

    print(f"\n    TAKEAWAY: Automatic failover with pre-warmed backup pools")
    print(f"    ensures sub-second recovery from gateway failures.")


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Run all connection pooling demonstrations."""
    print("Connection Pooling: Pre-Connected Sockets, Reconnection, Health Checks")
    print("=" * 70)
    print()

    demo_connection_pool()
    demo_health_checker()
    demo_reconnection_backoff()
    demo_circuit_breaker()
    demo_hft_failover_pool()

    # Key Takeaways
    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
1. Pre-warm all connections before the trading session. TCP handshake
   latency (1.5 RTT = 150us in colo) must never appear on the hot path.

2. Use LIFO checkout so the most recently used (warmest) connection is
   always returned first. CPU cache and TCP congestion window stay hot.

3. Combine kernel-level TCP keepalive with application-level heartbeats.
   Background probing keeps acquire() latency low while detecting half-
   open connections that TCP keepalive alone might miss for minutes.

4. Always add jitter to exponential backoff. Without jitter, synchronized
   retries from hundreds of clients create a thundering herd that can
   crash a recovering exchange gateway.

5. Implement circuit breakers on every external connection. Failing fast
   (returning an error immediately) is far cheaper than waiting for a
   TCP timeout on a connection known to be dead.

6. Maintain pre-connected warm standby pools to backup gateways with
   automatic failover AND controlled failback. FIX session state must
   survive failover -- sequence numbers and session identity are critical.
""")

    print("=" * 70)
    print("ALL DEMOS COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - tcp(7) — Linux man page: SO_KEEPALIVE and TCP keepalive tuning
#   for detecting dead pooled connections —
#   https://man7.org/linux/man-pages/man7/tcp.7.html
# - AWS Architecture Blog, "Exponential Backoff And Jitter" —
#   reconnection backoff that avoids thundering herds —
#   https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/
# - Martin Fowler, "CircuitBreaker" — fail-fast pattern for
#   connections known to be dead —
#   https://martinfowler.com/bliki/CircuitBreaker.html
# =============================================================================
