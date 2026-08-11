# Connection Pool

> Build a bounded pool of expensive, reusable resources: borrow, return, health-check, evict when
> idle, and notice when a caller forgets to give one back.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/connection-pool)

## Problem


Opening a database connection costs a TCP handshake, a TLS negotiation and an authentication round
trip — tens of milliseconds, against a query that takes one. So you open a few, keep them, and
hand them out. That is the entire idea, and it is where the question starts rather than ends.

The first real decision is what happens when everyone wants a connection at once. The pool has a
hard ceiling — the database has a connection limit, and exceeding it takes down the database
rather than slowing it down — so the pool must block or reject, and the answer is both: block for
a bounded time, then reject. A counting semaphore expresses that in one primitive: acquire a
permit before you get a connection, release it when you give the connection back. A caller that
cannot get a permit within its timeout fails fast, which is what stops a slow database from
turning into a thread pile-up in every service that talks to it.

The second is that pooled connections rot. The server closes idle connections, a firewall drops
long-lived NAT entries, a failover moves the database to a new host. A connection that was
perfectly good when it went into the pool can be dead when it comes out, so the pool needs a
health check — but checking on every borrow adds a round trip to every operation, which is
exactly the cost the pool exists to avoid. That tension is a policy, not a constant.

The third is leaks. A caller that takes a connection and never returns it permanently shrinks the
pool, and after enough of them the pool is at zero permits and every request times out. The pool
cannot distinguish "leaked" from "slow", so it uses a threshold and reports; the real fix is
making the correct usage automatic with a context manager, so returning is not something a caller
can forget.

## Requirements


### Functional

1. `borrow(timeout)` returns a live connection or raises `PoolExhaustedError` on timeout.
2. `release(connection)` returns it to the pool; returning twice is an error, not a free permit.
3. `connection()` is a context manager that always returns, and retires the connection if the
   caller's block raised.
4. The pool never exceeds `max_size` live connections and keeps at least `min_idle` warm.
5. Health checking is pluggable: never, on every borrow, or only after an idle threshold.
6. A connection failing validation is destroyed and transparently replaced.
7. Connections older than `max_lifetime` are retired even when healthy.
8. `evict_idle()` closes connections idle beyond a threshold without dropping below `min_idle`.
9. `detect_leaks()` reports connections held past a threshold, with the borrower's name, and can
   optionally reclaim them.
10. Connection creation is behind a factory, so what is being pooled is not the pool's business.

### Non-functional

Borrow and release are O(1) and take no locks across I/O. The size bound holds under arbitrary
concurrency, which the demo asserts with a peak-live watermark. Timeouts are real: a caller
specifying 50 ms waits roughly 50 ms, not indefinitely. Age, idle and leak decisions come from an
injected clock so they can be asserted without sleeping. A failed connection creation must not
consume a permit.

### Out of scope

Real network I/O, driver semantics and transaction state — `FakeConnection` stands in. Prepared
statement caching and per-connection session state, which is what makes connection reuse subtle in
practice. Multiple pools per host with failover routing. Fairness beyond what the semaphore gives,
and priority classes for callers.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `borrow(timeout=5.0, *, borrower=None) -> Connection`
- **Guarantees** the returned connection is exclusively yours until released, and is not known-broken.
- **Blocks** up to `timeout`, then **raises** `PoolExhaustedError`. **Raises** `PoolClosedError`
  after `close()`.
- **Caller must** release it. This is the obligation the whole contract turns on.

### `release(connection, *, broken=False) -> None`
- **`broken=True` retires the connection** instead of pooling it — use it whenever the connection
  errored, or you will hand a dead socket to the next borrower.
- **Raises** `NotBorrowedError` on double-release or a foreign connection.

### The context manager — *use this one*
Returning is not optional any more. Releases on the exception path too, which manual
`borrow`/`release` reliably forgets.

### `evict_idle() -> int`
Closes over-idle connections while keeping `min_idle` warm. Returns the count closed.

### `detect_leaks(*, reclaim=False) -> list[LeakReport]`
Connections held past the threshold. With `reclaim=True` they are forcibly returned —
**the borrower's reference becomes invalid**, so only reclaim when you accept that.

### `close() -> None`
Graceful. Idle connections close immediately; borrowed ones close as they come back. Subsequent
`borrow` raises.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
