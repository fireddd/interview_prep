"""
=============================================================================
Day 22d — Connection Pools & Client-Side Failover (why the DB recovered but
                            the service stayed down)
=============================================================================

Probed at: Uber, Stripe, Airbnb, DoorDash — any "design a resilient DB client"
or "walk me through an outage" round for a service sitting behind a clustered
database (Day 22b's Postgres/Patroni, Day 22c's Galera, or a plain replica set).

Day 22 introduced a bare `ConnectionPool` (acquire/release, fixed size — see
`day_22_app_tier_data_patterns.py`). This lesson goes deep on the SAME idea:
every knob a production pool (HikariCP, PgBouncer) exposes, why each one
exists, and the incident that makes them non-optional — a VIP failover that
the database survives in seconds but the client turns into a multi-minute
outage because nobody told its connections the old node was gone.

THIS IS A CLEARLY-LABELED IN-PROCESS SIMULATION. There are no real sockets, no
threads, no `time.sleep`. Every "second" is a value on an INJECTED CLOCK — a
plain int we advance by calling functions with an explicit `now`. A "hang" is
modeled by moving the clock forward by the timeout, not by actually blocking.
This makes the incident and its fix fully deterministic and instant to run.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) WHY POOLS EXIST. Opening a connection costs a TCP handshake, then (usually)
   a TLS handshake, then DB auth, then session setup — single-digit to
   double-digit milliseconds, paid on every request if you open-per-request.
   The database also has a hard `max_connections` ceiling and each backend
   costs real memory, so you cannot just open thousands of them. A POOL
   pre-establishes a small set of connections and lends them out:

        borrow() -> use it -> RETURN it (never close it)

   Returning (not closing) is the entire point: the next borrower reuses the
   already-open, already-authenticated socket.

b) THE KNOBS.
   - minSize / maxSize: the pool keeps at least `minSize` warm and never opens
     more than `maxSize`. `maxSize` must be bounded by (DB max_connections) /
     (number of app instances × pools per instance) — every instance getting
     greedy is the classic "database out of connections" outage (Day 22).
   - connectionTimeout (borrow timeout): how long a thread will wait for a
     free connection before giving up. Without this, a burst of demand queues
     threads forever instead of failing fast and shedding load.
   - socketTimeout: the max quiet time allowed on an ESTABLISHED connection
     between packets. THIS is the knob that turns an infinite hang into a
     fast, bounded failure — without it, a dead peer just never answers and
     the OS's own timeout (which can be minutes) is what finally gives up.
     Sizing it: take your slowest *legitimate* query's p99.9 and add headroom.
     Too low kills genuinely slow-but-fine queries; too high means a failover
     stalls for however long you picked.
   - validationQuery ("SELECT 1") + validationInterval: how the pool proves a
     borrowed connection is actually alive before handing it to the app.
     Validating on EVERY borrow adds a round trip to every single query, which
     is real, permanent tax. Validating NEVER means you occasionally hand out
     a dead socket. The interval is the compromise: only re-validate a
     connection that's gone quiet for longer than `validationInterval`.
   - maxConnectionAge (maxLifetime): proactively retire a connection once it
     gets this old, even if it looks fine, so the pool is periodically forced
     to re-resolve DNS/VIP and reconnect. This is the MAIN lever bounding how
     long a pool can cling to a node that is no longer the right one.
   - minIdleTime / idleTimeout: evict a connection that has sat idle longer
     than this — no point paying to keep a socket (and a DB-side backend) open
     for a burst you're done with.

c) THE POOL SWEEPER. A background sweep, run every `evictionInterval`, that:
     1. evicts idle connections past `minIdleTime`,
     2. retires (closes + replaces) connections past `maxConnectionAge`,
     3. tops the pool back up to `minSize` / caps it at `maxSize`,
     4. reclaims connections the app BORROWED and never returned (a leak) —
        past some leak-detection threshold, force them back to idle.
   Nothing above requires the app to do anything right; the sweeper is what
   makes the pool self-healing instead of monotonically decaying.

d) THE FAILOVER INCIDENT — the story this file is really about. A
   multi-primary cluster (Day 22c's Galera, or Day 22b's Postgres+Patroni)
   sits behind a Layer-4 VIP; only ONE node is meant to take writes at a time.

        [ app pool: 20 conns, all -> node-a ]
                     |
                    VIP  ---- (health check fails on node-a) ----
                     |                                            \\
              (was node-a)                                     now routes to
                                                                   node-b

   Step by step:
     1. The VIP flips from node-a to node-b (a real failover, seconds).
     2. Every connection ALREADY IN THE POOL is a live TCP socket that still
        physically terminates on node-a. The VIP move affects NEW TCP
        connections, not ones already established.
     3. In-flight and newly-issued queries on those old sockets get NO
        response — node-a is gone (crashed, partitioned, or demoted and no
        longer listening the same way).
     4. With no `socketTimeout` configured, each thread that borrowed one of
        those connections blocks inside `recv()` for however long the OS
        default takes (can be minutes) — see `OS_DEFAULT_TIMEOUT` below.
     5. Those connections are never returned, because the borrowing thread
        never returns from its query.
     6. The pool empties out. New borrows raise "pool exhausted."
     7. The app's own request-thread pool saturates on borrow-timeouts.
     8. The WHOLE SERVICE is down, even though a perfectly healthy database is
        one fresh TCP connect away on node-b.
   The takeaway interviewers want: observed RTO (recovery time objective) was
   dominated by the CLIENT's blindness, not by how fast the database promoted
   a new primary. The DB team can do everything right and still get paged for
   this.

e) THE FIXES.
   Server side: lower `wait_timeout` (MySQL/MariaDB) so the database itself
   reaps sessions that have gone quiet, freeing backend slots even if the
   client never comes back.
   Client side, in order of what actually breaks the incident:
     - `socketTimeout` — bounds the hang to a known, short number instead of
       the OS default. This is the single highest-leverage fix.
     - a shorter `maxConnectionAge` — bounds how long ANY connection, even a
       currently-fine one, is allowed to keep pointing at a stale peer.
     - a sane `validationInterval` — catches a dead socket on borrow, before
       the app's query ever touches it, without taxing every single borrow.
     - a real `connectionTimeout` (borrow timeout) — a thread that can't get a
       connection fails fast and sheds load instead of queuing forever.
     - retry-with-jitter wrapped around the whole borrow+execute, so a request
       that hits one bad connection gets a second try on a fresh one instead
       of surfacing the failure straight to the caller.
   The deliberate trade: this team REJECTED "validate on every borrow" — it
   adds a network round trip to every write, forever, to protect against an
   event (failover) that happens rarely. They leaned on a shorter
   `maxConnectionAge` plus a periodic `validationInterval` instead: bounded
   staleness paid for in the common case, not a permanent tax on every query.

f) TWO WAYS TO FIND THE NEW PRIMARY — the comparison interviewers actually want.
   SERVER-SIDE ROUTING (LVS/IPVS — the Linux kernel's IP Virtual Server — at
   Layer 4, meaning it routes on the TCP/IP 5-tuple with no HTTP/TLS
   awareness): the app connects to one stable VIP address forever. A
   `keepalived` pair health-checks the backends and speaks VRRP (Virtual
   Router Redundancy Protocol) to each other; on a failure the VIP is FLOATED
   (re-ARPed) from the failed load balancer to the standby, which now answers
   for the same IP. (Note: this is VRRP-floated, NOT anycast — anycast is a
   different, routing-layer technique for announcing the same prefix from
   multiple locations.) The app needs no special driver and never learns the
   backend changed — which is exactly why stale sockets are the risk: nothing
   in this path tells the CLIENT anything either.
   CLIENT-SIDE DISCOVERY (Redis Sentinel, Kafka's bootstrap-server + metadata
   refresh, ZooKeeper/etcd watches): the client library asks a discovery
   service "who is primary right now?" and reconnects when the answer
   changes. There is no VIP; the address itself changes. This needs a
   topology-aware driver, but that same awareness lets it discover replicas
   for read scaling too.
   The trade: server-side routing is transparent to the app but adds a
   network hop and one more component (the LB pair) to run and page on;
   client-side discovery needs a smarter, protocol-aware client library and
   has no extra hop, but only works where such a library exists.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- ANY service that talks to a database or any TCP backend more than once —
  pooling is default-on, not optional, once you're past a toy.
- Any deployment sitting behind an HA database cluster (Day 22b/22c) where a
  failover can move the writable endpoint out from under existing sockets.
- Services with a tight availability SLO where "the DB failed over in 5s but
  we were down for 4 minutes" is an unacceptable postmortem line.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- A short-lived script or a one-shot batch job that opens one connection and
  exits — a pool is pure overhead with nothing to amortize.
- Serverless functions with extremely short, bursty lifetimes where a
  PER-INSTANCE pool can itself become the new "too many connections" problem
  (this is why RDS Proxy / PgBouncer exist as a SEPARATE pooling tier).
- Don't reach for `validateOnBorrow` everywhere as a substitute for a real
  `socketTimeout` + `maxConnectionAge` — it's a permanent tax that treats a
  rare event (failover) as if it happens on every query.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
The leading indicator of THIS incident is borrow wait time, not error rate —
by the time errors spike, the pool is already exhausted.
- Pool ACTIVE / IDLE / WAITING (queued borrowers) counts, sampled continuously.
- BORROW WAIT TIME p99 — climbing before you see a single exhaustion error.
- Pool-exhaustion / borrow-timeout counts.
- Connection CREATION RATE — a spike means churn (mass reconnect, or a
  maxConnectionAge storm all firing near-simultaneously).
- Validation FAILURE count — dead sockets caught before being handed out.
- DB-side `Threads_connected` / `Aborted_connects`, and headroom under
  `max_connections`.
- VIP / keepalived STATE TRANSITIONS (or Sentinel failover events) — the
  upstream cause that should correlate with the client-side spike above.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "The database failed over in 5 seconds. Why was the service down for 4
    minutes?"
   Because the pool's existing connections were live TCP sockets to the OLD
   node, and nothing told them the node was gone. Without a socketTimeout,
   every thread that borrowed one of those sockets blocked in recv() for the
   OS default (which can be minutes), so connections never came back, the
   pool exhausted, and new borrows failed. RTO was set by the client's
   blindness, not the database's actual promotion time.

Q: "Why not validate every connection on every borrow and be done with it?"
   Because it adds a real network round trip to every single query forever,
   to protect against an event that's rare. The better trade is a bounded
   `maxConnectionAge` (so no connection survives too long unchecked) plus a
   periodic `validationInterval` (catch staleness without taxing every call).

Q: "What's the ONE knob you'd add first if you inherited a pool with none of
    this configured?"
   `socketTimeout`. It's the difference between "a thread hangs for the OS
   default" and "a thread fails fast in a bounded, known window." Everything
   else (maxConnectionAge, validationInterval, connectionTimeout) narrows the
   blast radius further, but socketTimeout is what stops it from being
   unbounded in the first place.

Q: "Server-side VIP failover vs client-side service discovery — which do you
    pick?"
   Server-side (LVS/keepalived, VRRP-floated VIP) is transparent to the app —
   no special driver — but adds a hop and a component to operate, and it's
   exactly why STALE SOCKETS are a risk: the app is never told anything
   changed. Client-side (Sentinel/Kafka/ZK-etcd watches) needs a
   topology-aware client but skips the hop and can also route reads to
   replicas. Pick server-side when you want protocol-agnostic transparency;
   client-side when a discovery-aware driver already exists for your store.

Q: "Is `maxConnectionAge` a failover fix or a general hygiene knob?"
   Both — that's the point. It's always good hygiene (forces periodic
   DNS/VIP re-resolution, catches slow leaks), and it DOUBLES as the ceiling
   on how long the pool can cling to a node that's no longer correct, even if
   `socketTimeout` never fires because the old node just silently vanished
   instead of actively resetting the connection.

=============================================================================
SIMULATION (a model, not the real pool/OS/network)
=============================================================================
A `Connection` points at a `peer`. A `FakeServer` has an `active_peer` that
can be VIP-switched. `execute()` succeeds instantly if the connection's peer
matches the active peer; otherwise it "hangs" — consuming `socket_timeout`
clock-seconds (or a huge `OS_DEFAULT_TIMEOUT` if unset) before raising. A
`ConnectionPool` models borrow/release, a sweeper for aged/idle connections,
and interval-gated validation — everything driven by an explicit `now` you
advance by hand, so the whole incident (and its fix) is deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# The OS's own dead-peer detection is typically TCP keepalive-based and can
# take minutes by default (Linux: ~2h+11min worst case for plain keepalive
# defaults; we use a smaller-but-still-huge stand-in so the demo asserts are
# readable without pretending the number is precise).
OS_DEFAULT_TIMEOUT = 900  # seconds — "minutes", stands in for the OS default


class PoolExhausted(Exception):
    """Raised when borrow() is called and no connection is available/creatable."""


class DeadPeer(Exception):
    """Raised by FakeServer.execute() when a query on a stale connection
    finally gives up (either via socket_timeout or the OS default).

    Carries `now` — the clock value AFTER the hang — because a raised
    exception can't also return a value: callers who want the advanced clock
    (i.e. "how long did giving up on this connection cost us") read it off
    the exception, e.g. `except DeadPeer as e: now = e.now`.
    """

    def __init__(self, message: str, now: int) -> None:
        super().__init__(message)
        self.now = now


# -----------------------------------------------------------------------------
# Connection: a pooled handle to one specific peer, with pool-lifecycle stamps
# -----------------------------------------------------------------------------
@dataclass
class Connection:
    conn_id: int
    peer: str
    created_at: int
    last_used_at: int
    alive: bool = True


# -----------------------------------------------------------------------------
# FakeServer: models an active peer that can be VIP-switched underneath the
# app, and a query that hangs when it's issued against the wrong peer.
# -----------------------------------------------------------------------------
class FakeServer:
    def __init__(self, active_peer: str) -> None:
        self.active_peer = active_peer

    def vip_switch_to(self, peer: str) -> None:
        """The VIP fails over: NEW connections will reach `peer`. Existing
        sockets opened against the old peer are unaffected by this call —
        they only discover the switch when they try to use the connection."""
        self.active_peer = peer

    def execute(self, conn: Connection, now: int,
                socket_timeout: Optional[int]) -> int:
        """Run a query on `conn`. Returns the new clock value (`now` plus
        however long the call took). Succeeds instantly on the right peer;
        "hangs" (advances the clock) then raises DeadPeer on the wrong one.
        """
        if conn.peer == self.active_peer and conn.alive:
            return now  # healthy round trip: models as instantaneous
        # Stale/dead connection: the query blocks until something gives up.
        wait = socket_timeout if socket_timeout is not None else OS_DEFAULT_TIMEOUT
        conn.alive = False
        raise DeadPeer(f"conn {conn.conn_id} to {conn.peer} timed out after "
                        f"{wait}s (elapsed clock advances by {wait})",
                        now=now + wait)


# -----------------------------------------------------------------------------
# ConnectionPool: borrow / release / sweep, driven entirely by an injected `now`
# -----------------------------------------------------------------------------
class ConnectionPool:
    """A pool with the knobs described in section 1(b), all clock-driven.

    `server` supplies both the current peer (for new connections) and the
    execute() behavior used by callers via `run(conn, now)`.
    """

    def __init__(self, server: FakeServer, min_size: int, max_size: int,
                 socket_timeout: Optional[int] = None,
                 max_connection_age: Optional[int] = None,
                 validation_interval: Optional[int] = None,
                 min_idle_time: Optional[int] = None,
                 borrow_timeout: int = 0) -> None:
        self.server = server
        self.min_size = min_size
        self.max_size = max_size
        self.socket_timeout = socket_timeout
        self.max_connection_age = max_connection_age
        self.validation_interval = validation_interval
        self.min_idle_time = min_idle_time
        self.borrow_timeout = borrow_timeout

        self._next_id = 0
        self._idle: list[Connection] = []
        self._in_use: dict[int, Connection] = {}
        self._last_validated_at: dict[int, int] = {}

        self.connections_created = 0
        self.connections_closed = 0
        self.validation_failures = 0

    # -- construction ----------------------------------------------------
    def _new_connection(self, now: int) -> Connection:
        self._next_id += 1
        self.connections_created += 1
        return Connection(conn_id=self._next_id, peer=self.server.active_peer,
                           created_at=now, last_used_at=now)

    def warm_up(self, now: int) -> None:
        while len(self._idle) + len(self._in_use) < self.min_size:
            self._idle.append(self._new_connection(now))

    # -- borrow / release --------------------------------------------------
    def _discard(self, conn: Connection) -> None:
        conn.alive = False
        self.connections_closed += 1
        self._last_validated_at.pop(conn.conn_id, None)

    def _needs_validation(self, conn: Connection, now: int) -> bool:
        if self.validation_interval is None:
            return False
        last = self._last_validated_at.get(conn.conn_id, conn.created_at)
        return (now - last) >= self.validation_interval

    def borrow(self, now: int) -> Connection:
        """Hand out a live connection. Discards stale/aged ones found idle,
        validates ones due for a check, and creates fresh ones up to
        max_size. Raises PoolExhausted if none is available/creatable.
        """
        while self._idle:
            conn = self._idle.pop()

            # Proactive retirement: too old, regardless of health.
            if (self.max_connection_age is not None
                    and now - conn.created_at >= self.max_connection_age):
                self._discard(conn)
                continue

            # Interval-gated validation: only check sockets that have gone
            # quiet long enough to be worth the round trip.
            if self._needs_validation(conn, now):
                self._last_validated_at[conn.conn_id] = now
                if conn.peer != self.server.active_peer:
                    self.validation_failures += 1
                    self._discard(conn)
                    continue

            conn.last_used_at = now
            self._in_use[conn.conn_id] = conn
            return conn

        total = len(self._idle) + len(self._in_use)
        if total < self.max_size:
            conn = self._new_connection(now)
            self._in_use[conn.conn_id] = conn
            return conn

        raise PoolExhausted(
            f"no idle connection and pool at max_size={self.max_size} (now={now})"
        )

    def release(self, conn: Connection, now: int) -> None:
        """Return a connection to idle — UNLESS execute() already marked it
        dead, in which case it's discarded instead of recycled."""
        self._in_use.pop(conn.conn_id, None)
        if not conn.alive:
            self._discard(conn)
            return
        conn.last_used_at = now
        self._idle.append(conn)

    def run(self, conn: Connection, now: int) -> int:
        """Convenience: execute a query on `conn` against this pool's server,
        using this pool's configured socket_timeout. Returns new clock."""
        return self.server.execute(conn, now, self.socket_timeout)

    # -- the pool sweeper --------------------------------------------------
    def sweep(self, now: int) -> None:
        """Background maintenance: evict idle-too-long connections, retire
        aged-out connections (replacing them so min_size holds), and top the
        pool back up to min_size. Does NOT touch in-use connections other
        than leaving them alone (borrower still owns them)."""
        survivors: list[Connection] = []
        for conn in self._idle:
            too_old = (self.max_connection_age is not None
                       and now - conn.created_at >= self.max_connection_age)
            too_idle = (self.min_idle_time is not None
                        and now - conn.last_used_at >= self.min_idle_time
                        and len(self._idle) + len(self._in_use) > self.min_size)
            if too_old or too_idle:
                self._discard(conn)
            else:
                survivors.append(conn)
        self._idle = survivors
        self.warm_up(now)

    # -- introspection -------------------------------------------------------
    def stats(self) -> dict[str, int]:
        return {
            "idle": len(self._idle),
            "in_use": len(self._in_use),
            "created": self.connections_created,
            "closed": self.connections_closed,
            "validation_failures": self.validation_failures,
        }


# =============================================================================
# DEMOS
# =============================================================================

def demo_pool_reuses_connections() -> None:
    """Plain borrow/release cycle: the SAME objects get reused, not recreated."""
    server = FakeServer(active_peer="node-a")
    pool = ConnectionPool(server, min_size=2, max_size=5)
    now = 0
    pool.warm_up(now)
    assert pool.connections_created == 2

    for _ in range(20):
        conn = pool.borrow(now)
        now = pool.run(conn, now)
        pool.release(conn, now)

    # 20 borrow/release cycles against a healthy peer -> no new connections.
    assert pool.connections_created == 2, pool.stats()
    assert pool.stats()["idle"] == 2 and pool.stats()["in_use"] == 0
    print(f"[ok] pool reused {pool.connections_created} connections across "
          f"20 borrow/release cycles (no churn)")


def demo_vip_switch_without_socket_timeout_exhausts_pool() -> None:
    """No socketTimeout: a VIP failover strands every connection. THREE
    request threads each borrow one and start a query -- and because none of
    them has a socketTimeout, none of them RETURNS. A fourth thread's borrow
    fails immediately (pool exhausted), long before any stuck query would
    itself time out. Only much later, once each stuck query finally gives up
    against the OS default, are the dead connections discarded."""
    server = FakeServer(active_peer="node-a")
    pool = ConnectionPool(server, min_size=3, max_size=3, socket_timeout=None)
    now = 0
    pool.warm_up(now)
    assert pool.connections_created == 3

    server.vip_switch_to("node-b")  # failover: new conns reach node-b, old ones don't

    # Three request threads borrow a connection each and begin a query. In
    # reality they'd now be blocked inside recv() -- none has returned yet,
    # so all three connections are held IN USE, not idle.
    borrowed = [pool.borrow(now) for _ in range(3)]
    assert pool.stats()["in_use"] == 3 and pool.stats()["idle"] == 0

    # A FOURTH thread tries to borrow while the other three are still stuck.
    # The pool is at max_size with zero idle -> exhausted IMMEDIATELY, well
    # before any of the stuck queries would themselves time out.
    exhausted = False
    try:
        pool.borrow(now)
    except PoolExhausted:
        exhausted = True
    assert exhausted

    # Eventually each stuck query gives up against the OS default and its
    # connection is discarded on release. Modeled sequentially here, so the
    # clock racks up the full OS timeout once per stranded connection.
    elapsed_start = now
    for conn in borrowed:
        try:
            now = pool.run(conn, now)  # would succeed if healthy
        except DeadPeer as e:
            now = e.now  # the hang still cost clock time even though it raised
        pool.release(conn, now)

    stats = pool.stats()
    assert stats["idle"] == 0 and stats["closed"] == 3, stats  # all discarded
    assert all(not c.alive for c in borrowed)

    elapsed = now - elapsed_start
    # 3 connections each blocked for OS_DEFAULT_TIMEOUT before we gave up on them.
    assert elapsed == 3 * OS_DEFAULT_TIMEOUT, elapsed
    print(f"[ok] no socketTimeout: a 4th borrow raised PoolExhausted "
          f"IMMEDIATELY while 3 threads sat stuck, and untangling those 3 "
          f"stranded connections still cost {elapsed}s of clock (OS default "
          f"x3) -- the client's RTO, not the DB's")


def demo_socket_timeout_bounds_the_blast_radius() -> None:
    """Same failover, but WITH socketTimeout: failures are fast, dead
    connections are discarded (not recycled), fresh ones point at the new
    peer, and total elapsed clock is tiny compared to the OS default."""
    server = FakeServer(active_peer="node-a")
    socket_timeout = 5
    pool = ConnectionPool(server, min_size=3, max_size=3,
                           socket_timeout=socket_timeout)
    now = 0
    pool.warm_up(now)

    server.vip_switch_to("node-b")

    elapsed_start = now
    for _ in range(3):
        conn = pool.borrow(now)
        try:
            now = pool.run(conn, now)
        except DeadPeer as e:
            now = e.now  # bounded by socket_timeout instead of the OS default
        pool.release(conn, now)  # dead -> discarded by release()

    elapsed = now - elapsed_start
    assert elapsed == 3 * socket_timeout, elapsed
    assert elapsed < OS_DEFAULT_TIMEOUT  # bounded, not "minutes"
    stats = pool.stats()
    assert stats["idle"] == 0 and stats["closed"] == 3, stats

    # New borrows create FRESH connections against the NEW peer (node-b) --
    # the pool recovers instead of staying stuck at zero.
    conn = pool.borrow(now)
    assert conn.peer == "node-b"
    now = pool.run(conn, now)  # succeeds instantly: right peer now
    pool.release(conn, now)
    print(f"[ok] socketTimeout={socket_timeout}s: 3 stale conns failed fast "
          f"(elapsed {elapsed}s, not {3 * OS_DEFAULT_TIMEOUT}s), fresh conns "
          f"reconnect to the new peer -- recovery time scales with "
          f"socket_timeout, not the OS default")


def demo_sweeper_recycles_aged_connections() -> None:
    """Advance the clock past max_connection_age; sweep() proactively closes
    and replaces aged connections, and the replacements point at whatever
    peer is currently active (picking up a failover even without ever
    touching a dead socket)."""
    server = FakeServer(active_peer="node-a")
    pool = ConnectionPool(server, min_size=2, max_size=2, max_connection_age=100)
    now = 0
    pool.warm_up(now)
    old_ids = {c.conn_id for c in pool._idle}
    assert all(c.peer == "node-a" for c in pool._idle)

    server.vip_switch_to("node-b")  # failover happens while conns sit idle

    now = 150  # past max_connection_age (100), no query was ever attempted
    pool.sweep(now)

    stats = pool.stats()
    assert stats["closed"] == 2, stats           # both aged conns retired
    assert stats["idle"] == 2, stats              # topped back up to min_size
    new_ids = {c.conn_id for c in pool._idle}
    assert new_ids.isdisjoint(old_ids)            # genuinely new objects
    assert all(c.peer == "node-b" for c in pool._idle)  # re-resolved to new VIP peer
    print(f"[ok] sweeper recycled {stats['closed']} aged-out connections at "
          f"maxConnectionAge and replacements point at the new peer "
          f"(node-b) without ever hitting a dead socket")


def demo_validation_interval_catches_dead_sockets() -> None:
    """A stale connection is caught and discarded on borrow once
    validation_interval has elapsed -- but NOT re-validated (and not
    penalized) again within the interval."""
    server = FakeServer(active_peer="node-a")
    pool = ConnectionPool(server, min_size=1, max_size=2,
                           validation_interval=50)
    now = 0
    pool.warm_up(now)
    stale = pool._idle[0]  # warm_up already parked it in idle -- nothing to release

    server.vip_switch_to("node-b")  # the idle connection is now stale

    # Borrow BEFORE the validation interval has elapsed: too soon to check,
    # so the pool (wrongly, but by design/tradeoff) hands out the stale conn.
    early = pool.borrow(now=10)
    assert early.conn_id == stale.conn_id
    assert pool.validation_failures == 0
    pool.release(early, now=10)

    # Borrow again AFTER validation_interval has elapsed since last check:
    # this time it's validated, found pointing at the wrong peer, discarded --
    # and a fresh connection (to node-b) is created to satisfy the borrow.
    later = pool.borrow(now=61)  # 61 - 0 (created_at) >= 50
    assert later.conn_id != stale.conn_id
    assert later.peer == "node-b"
    assert pool.validation_failures == 1
    pool.release(later, now=61)

    # A THIRD borrow right after: the fresh connection was just validated at
    # creation-adjacent time, so within the interval it is NOT re-checked.
    third = pool.borrow(now=65)
    assert third.conn_id == later.conn_id  # same object, not re-validated/discarded
    assert pool.validation_failures == 1   # unchanged -- no re-validation yet
    pool.release(third, now=65)
    print(f"[ok] validation_interval=50: stale socket survived an early "
          f"borrow, was caught+discarded once the interval elapsed "
          f"({pool.validation_failures} failure), and the fresh replacement "
          f"was NOT re-validated on the very next borrow")


def demo_how_real_pools_differ() -> None:
    """One honest print about the gap between this model and a real pool."""
    print(
        "[note] How the real system differs: HikariCP/PgBouncer run a real "
        "background sweeper thread on a wall-clock timer (not a hand-advanced "
        "int), detect and log leaked connections held past a leak-detection "
        "threshold, distinguish TCP-level RST (fast failure) from a truly "
        "silent peer (only caught by socketTimeout or OS keepalive), and sit "
        "behind DNS/VIP resolution that can itself be cached (stale DNS is a "
        "second, independent way to keep talking to a dead node). PgBouncer "
        "specifically adds its OWN pooling tier (session/transaction/statement "
        "pooling) between many app processes and a small number of real "
        "backend connections -- this file models one app-side pool, not that "
        "extra layer."
    )


def main() -> None:
    demo_pool_reuses_connections()
    demo_vip_switch_without_socket_timeout_exhausts_pool()
    demo_socket_timeout_bounds_the_blast_radius()
    demo_sweeper_recycles_aged_connections()
    demo_validation_interval_catches_dead_sockets()
    demo_how_real_pools_differ()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Pools exist to amortize the cost of connecting (TCP+TLS+auth+session) and
#   to respect the DB's max_connections ceiling. Borrow -> use -> RETURN, never
#   close -- reuse is the entire point.
# - A VIP failover moves NEW connections to the new node; connections already
#   established stay pointed at the dead one until something notices. Without
#   socketTimeout, a query on a dead socket blocks for the OS default (can be
#   minutes) -- so observed RTO is set by the CLIENT's blindness, not the DB's
#   actual promotion time.
# - socketTimeout is the single highest-leverage fix: it converts an unbounded
#   hang into a bounded, fast failure. maxConnectionAge is the general-hygiene
#   backstop that bounds staleness even when the old node goes silent instead
#   of actively resetting the connection.
# - validationInterval is a deliberate trade against validate-on-every-borrow:
#   the latter taxes every query with a round trip forever; a periodic check
#   plus a bounded maxConnectionAge pays for the common case, not every call.
# - Server-side VIP routing (LVS/keepalived, VRRP-floated -- not anycast) is
#   transparent to the app but adds a hop and a component; client-side
#   discovery (Sentinel/Kafka/ZK-etcd) needs a topology-aware driver but skips
#   the hop and can route reads to replicas too.
# - Monitor borrow-wait-time p99 as the LEADING indicator of this incident --
#   it climbs well before pool-exhaustion errors start firing.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - HikariCP wiki, "About Pool Sizing" and configuration knobs (connection
#   TestQuery, maxLifetime, connectionTimeout, socket timeouts) --
#   https://github.com/brettwooldridge/HikariCP/wiki
# - PgBouncer docs -- pooling modes and the server/client timeout knobs that
#   bound how long a stale backend connection is tolerated --
#   https://www.pgbouncer.org/config.html
# - Linux Virtual Server project -- IPVS/LVS Layer-4 routing, and keepalived's
#   VRRP-based VIP failover between load balancer pairs --
#   http://www.linuxvirtualserver.org/software/keepalived.html
# - Redis docs, "Sentinel" -- client-side discovery of the current primary and
#   automatic reconnection on failover, contrasted with a floated VIP --
#   https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/
# =============================================================================
