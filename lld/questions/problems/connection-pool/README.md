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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `ConnectionPool` | Admission control, idle stack, maintenance, statistics |
| `Connection` | Abstract pooled resource: validate, execute, close |
| `FakeConnection` | Test double that can be killed to simulate a server-side hangup |
| `ConnectionFactory` | Abstract creator; the pool never constructs a connection itself |
| `FakeConnectionFactory` | Always succeeds, ids increase so reuse is visible |
| `FlakyConnectionFactory` | Fails the first N attempts, to prove permits are not leaked |
| `ValidationPolicy` | Abstract seam: when to spend a round trip on a health check |
| `NeverValidate` | Fastest, and callers must tolerate a dead connection |
| `ValidateOnBorrow` | Safest, and pays a probe on every checkout |
| `ValidateIfIdleLongerThan` | The pragmatic middle, and the default |
| `Checkpoint` | Enum naming where in the lifecycle a validation decision happens |
| `PooledConnection` | The pool's record: age, idle time, borrower, use count |
| `PoolStats` | Created, destroyed, timeouts, validation failures, leaks, peak live |
| `LeakReport` | One suspected leak with enough context to find the call site |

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

## Design evolution

### V1 — a list of connections, pop and append

Pre-create a few, `borrow` pops one or builds a fresh one when the list is empty, `release`
appends, a lock covers both.

**What breaks.** There is no bound. A burst of 200 threads creates 200 connections against a server
configured for 100, and the failures land on the database rather than in your process. A caller who
should have waited 50 ms gets a refusal instead.

### V2 — a counting semaphore and a LIFO idle stack

`max_size` permits; `borrow(timeout)` acquires one or raises `PoolExhaustedError`. A connection
exists only while its holder owns a permit, so the bound is correct by construction — twelve
threads against four keep the watermark at four.

**What breaks.** Permits count permits, not connections. The factory throws after a permit is
acquired, nothing gives it back, and capacity drops by one — invisibly, until every borrow times
out. And a pooled connection is not a live one: the server hangs up idle sockets after 60 seconds.

### V3 — validate on the way out, and never lose a permit

Every early exit between the permit and the recorded connection releases it
(`except BaseException: release; raise`). Probe before handing over; a failure destroys and
replaces transparently.

**What breaks.** Probing every checkout adds a round trip that can double the latency of a fast
query, and almost all deaths happen while idle. Worse, the probe is I/O: hold `_lock` across it and
one slow database blocks even the threads trying to *return* connections.

### V4 — validation behind a policy, obligations made automatic

`ValidationPolicy` takes a `Checkpoint`, so `ValidateIfIdleLongerThan` probes only connections that
outlasted the server's idle timeout, and test-on-return is a new class, not a flag.
`_acquire_usable` pops under the lock and validates outside it, and `connection()` makes release
unforgettable — retiring, not pooling, a connection whose block raised.

**What it costs.** Validation is a time-of-check-to-time-of-use race no probing closes, so callers
still retry. Leak *reclaim* stays off by default: the pool cannot tell a leak from a slow query,
and reclaiming a live connection hands it to two threads.

## Design patterns

**Object Pool** is the problem itself: expensive-to-create objects are reused rather than
recreated, with the pool owning the lifecycle. The interesting part of the pattern is not
`borrow`, it is that the pool must be able to *destroy* an object mid-life — for age, for
validation failure, for a caller that reported it broken — without disturbing the size accounting.

**Strategy** on both axes that vary. `ConnectionFactory` decides what a connection is, so the same
pool serves databases, HTTP clients and message-broker channels. `ValidationPolicy` decides when
to health-check, and it takes a `Checkpoint` rather than being named `validate_on_borrow`, which
leaves room for test-on-return and test-while-idle without changing the interface.

**Context Manager** is `connection()`, and it is the most valuable ten lines in the file. It makes
returning automatic, and it distinguishes a clean exit from an exception — a connection released
after an exception is retired rather than pooled, because a driver that raised mid-statement often
leaves the connection with an open transaction or unread result set.

**Value Object** for `PoolStats` and `LeakReport`. The leak report carries the borrower name
captured at checkout, which is the difference between an actionable alert and a number on a
dashboard.

## Key decisions and trade-offs

I chose a counting semaphore for the bound rather than checking `len(in_use) < max_size` under a
lock. The semaphore gives blocking with a timeout, roughly FIFO wakeups, and a bound that is
correct by construction, all in one primitive. A lock-plus-condition-variable version is
equivalent and about three times the code, and its correctness depends on getting the predicate
loop right. The semaphore's weakness is that it counts permits, not connections, so every early
exit between acquiring a permit and recording the connection has to release it — which is why the
borrow path has an explicit `except BaseException: release; raise`.

I chose `ValidateIfIdleLongerThan` as the default over validating every borrow. Validating always
is safest and adds a network round trip to every single checkout, which can easily double the
latency of a fast query. Almost all deaths happen while a connection sits idle, so probing only
connections that have been idle longer than the server's own idle timeout catches nearly all of
them for nearly none of the cost. I would flip to `ValidateOnBorrow` if the workload were
long-running batch jobs where a round trip is noise, or if the network sat behind a load balancer
that resets connections unpredictably.

I chose a LIFO idle stack over FIFO. Returning the most recently used connection keeps a small
working set hot and lets the rest go genuinely idle, which is what makes idle eviction able to
shrink the pool during a quiet period. FIFO rotates through every connection evenly and therefore
keeps them all marginally alive, which is exactly wrong if you want the pool to shrink. FIFO is
better if the server enforces a maximum connection age and you want the retirement spread out.

I chose to report leaks by default and reclaim only on request. The pool cannot tell a leak from a
slow query; reclaiming a connection that a caller is still using hands the same connection to two
threads, which is a data-corruption bug rather than a resource bug. Reporting with the borrower
name turns it into a fixable defect. Reclaiming exists because a genuinely leaked connection never
comes back, and a pool at zero permits is an outage — so it is the emergency lever, not the
default.

I chose to hold `_lock` only for pointer moves and never across `is_valid()` or `close()`. Those
are network calls in a real implementation, and holding a lock across I/O converts a slow database
into a hung process where even threads that want to *return* connections are blocked. That is why
`_acquire_usable` pops under the lock and validates outside it.

## Concurrency and failure modes

The size bound is the invariant, and it survives because a connection can only exist while its
holder owns a permit. The demo runs twelve threads against a pool of four and asserts the
watermark never exceeded four. The bug that breaks this is releasing the permit before the
connection is fully accounted for, or releasing twice — which is why `release` looks the
connection up in `_in_use` and raises `NotBorrowedError` if it is absent, rather than trusting the
caller. A double release that silently succeeded would add a permit, letting the pool exceed
`max_size` forever after.

Failed creation is the second race worth naming. A permit is acquired, the factory throws, and if
that path does not release the permit the pool's effective capacity drops by one — permanently,
and invisibly, until it reaches zero and every borrow times out. The demo forces a factory failure
and then proves the pool still works.

Validation is inherently a time-of-check-to-time-of-use race. A connection can pass `is_valid()`
and die before the caller's first statement. This is unavoidable — no amount of checking closes
it — so the honest design admits it: callers must handle a failed operation and retry, and the
context manager makes sure the failed connection is retired rather than returned to the pool.

What still breaks: `close()` marks the pool closed and drops idle connections, but borrowed ones
keep working until returned, so a shutdown while a long query runs is graceful rather than
immediate. `evict_idle` and `detect_leaks` are explicit calls, so in production they need a
housekeeping thread — kept out here to keep the demo deterministic. And nothing tracks whether a
returned connection has an open transaction; a real pool issues a rollback on return, because
otherwise the next borrower inherits somebody else's uncommitted state.

## Expectations by level

Target level: **Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A borrower that never returns its connection. The pool must not simply deadlock at exhaustion — leaks have to be detectable, and ideally reclaimable.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Connections are pooled and reused rather than created per call.
- borrow/release work single-threaded.

### Senior — expected
- Permit acquisition and connection creation are separate steps — never both under one lock, or the pool serializes on connection setup.
- `borrow` blocks up to a timeout and raises rather than waiting forever.
- A broken connection is retired, not returned to the pool.
- The context manager is the sanctioned API precisely because manual release gets skipped.
- `close()` is graceful: idle connections die now, borrowed ones as they return.

### Staff — differentiators
- Treats leak detection as a first-class feature with an age threshold, not an afterthought.
- Keeps `min_idle` warm so a traffic spike does not pay connection-setup latency.
- Can argue why the permit semaphore must be released exactly once on every path, including exceptions.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Creating connections lazily without a bound, so a traffic spike opens five hundred connections and
takes the database down. The pool exists to be a ceiling before it exists to be a cache.

Blocking forever when the pool is empty. An unbounded wait converts a database slowdown into a
total outage of every calling service, because every thread ends up parked on the pool. A timeout
plus a specific exception lets callers shed load.

Forgetting to release the permit on every failure path. This is the defining bug of hand-rolled
pools, and its signature is a pool that works fine for a week and then wedges permanently.

Trusting a pooled connection without any health check. Works in development, fails at 3am after a
database failover, and produces errors that look like application bugs.

Returning a connection to the pool after the caller's transaction blew up. The next borrower gets
a connection with an open transaction or an unconsumed result set, and the bug surfaces in
unrelated code.

Reclaiming suspected leaks automatically. Two threads using one connection is worse than a pool
one connection short.

Holding the pool lock while opening or validating a connection. It serialises everything the pool
was supposed to parallelise.

## Follow-up questions

1. **How do you size the pool?** Little's law: concurrency equals arrival rate times service time.
   Measure the query latency and the request rate; the pool should be a little above that product
   and always below what the database can accept from all clients combined.
2. **What should happen when the pool is exhausted?** Fail fast with a timeout and shed load
   upward. Queueing indefinitely just moves the queue somewhere with less visibility, and the
   caller usually has a deadline the pool does not know about.
3. **How would you make the pool grow and shrink automatically?** It already grows to `max_size`
   on demand; shrinking is `evict_idle` on a housekeeping thread. The knob that matters is how
   fast you shrink, since re-establishing connections during a traffic recovery is expensive.
4. **How do you handle a database failover?** Retire everything: a generation counter that
   invalidates all connections created before the failover, checked in the borrow path exactly
   where `max_lifetime` is checked.
5. **How do you detect leaks in production without a threshold false-positive storm?** Capture the
   stack trace at checkout behind a debug flag, and alert on the *rate* of long-held connections
   rather than on any individual one.
6. **What changes if connections are stateful — prepared statements, session variables, temp
   tables?** Reset on return (rollback, `DISCARD ALL`) or partition the pool by session
   configuration. Otherwise reuse leaks state between unrelated callers.
7. **How would you support priority callers?** Two semaphores over one budget, or a reserved
   sub-pool that only high-priority callers can draw from. Plain fairness is not always what you
   want when a health check and a batch job compete.
8. **Why LIFO and not FIFO for the idle stack?** LIFO keeps a small hot subset and lets the rest
   age out, so the pool can actually shrink. FIFO spreads use evenly, which is better if you want
   uniform connection ages for a server that enforces a maximum lifetime.

## Complexity

`borrow` is O(1) in the common case: one semaphore acquire, one stack pop, one dict insert. It
degrades to O(k) when k consecutive idle connections fail validation or are past their lifetime,
which is bounded by the pool size and self-limiting since each failure destroys a connection.
`release` is O(1). `evict_idle` is O(idle) and `detect_leaks` is O(in_use), both intended to run
on a housekeeping thread rather than a request path. Space is O(max_size) records plus whatever
each connection itself holds. Wait time is bounded by the caller's timeout by construction.

## Run it

```bash
python3 problems/connection-pool/solution.py
```

The demo warms the pool, shows a context-managed borrow reusing the same connection, drives the
pool to its ceiling so the next caller is rejected in 50 ms, kills a connection while it sits idle
and watches the health check replace it, evicts idle connections down to `min_idle`, retires one
by age, names a leaked connection's borrower and reclaims it, proves a failing factory does not eat
a permit, and finishes with twelve threads contending over a pool of four.
