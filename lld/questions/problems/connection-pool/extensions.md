# Extensions — Connection Pool

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Failover generations *(SDE-1)*

**Ask.** The database fails over to a new host. Every connection currently in the pool points at a
machine that is gone, or at a demoted replica that will serve stale reads without complaining. The
sockets are still open locally, so nothing notices. When the topology watcher tells us a failover
happened, the whole pool must be considered dead and replaced — but only as connections are
actually needed, not in a thundering herd at the moment of the alert.

**Requirements.**
1. Something outside the pool (a health checker, an admin endpoint) can declare a new generation.
2. Connections created in an older generation are treated as unusable.
3. The first borrow after a failover retires the stale connections and returns a live one.
4. A connection borrowed *before* the failover and returned *after* it must not go back in the pool.
5. No change to `ConnectionPool`, `PooledConnection`, or `_acquire_usable`.

**Contract delta.** None. `borrow` still returns a connection that is "not known-broken"; the
definition of known-broken widened to include "minted in a previous generation". Callers see one
slower borrow after a failover.

**Why this tier.** `ConnectionFactory` is the seam for *what a connection is*, so a generation
stamp is a factory decorator whose `is_valid()` answers "no" once the epoch moves. The pool's
existing destroy-and-replace path in `_acquire_usable`, and the `is_valid()` check already in
`release`, do all the work. If you reached for a `generation` field on `PooledConnection`, the
seam was there and you walked past it.

Solution: [`extension_1_failover_generation.py`](extension_1_failover_generation.py)

## Extension 2 — Priority lanes with a reserved headroom *(Senior)*

**Ask.** A nightly report generator and a liveness probe draw from the same pool. The report is
happy to wait; the probe has a 200 ms budget, and a failed probe pulls the instance out of the load
balancer. Under a flat semaphore the batch job wins on volume and a healthy host declares itself
dead. Reserve capacity that low-priority callers structurally cannot consume.

**Requirements.**
1. `borrow` takes a priority. `HIGH` goes straight at the pool; `LOW` must first take a permit from
   a smaller lane of `max_size - reserved`.
2. A `LOW` caller is refused with `PoolExhaustedError` while connections are still idle — that is
   the feature, not a bug.
3. `HIGH` is still bounded by `max_size`. A reserve is a floor, not a bypass.
4. The lane permit is returned on **every** exit path: normal release, borrow timeout, factory
   failure, exception in the caller's block.
5. A double release raises and must not widen the lane.
6. The pool's size invariant is not touched — the wrapper can only make callers less likely to get
   a connection, never more.

**Contract delta.** `borrow` gains `priority`. `PoolExhaustedError` acquires a second cause ("the
low-priority lane is full") that a caller can hit with capacity visibly free. Exclusive ownership,
timeouts and the release obligation are unchanged.

**Why this tier.** The second semaphore is easy; what makes it Senior is that it inherits the
pool's defining bug one layer up. Every path between "took the lane permit" and "recorded the
connection" has to give it back, and the failure paths that matter (timeout, creation error) are
exactly the ones nobody writes a test for. The proof is a watermark: under contention, `LOW`
callers must never hold more than `max_size - reserved` connections at once.

Solution: [`extension_2_priority_reserve.py`](extension_2_priority_reserve.py)

## Extension 3 — A shutdown that is both graceful and bounded *(Staff)*

**Ask.** An orchestrator is draining the host: SIGTERM now, SIGKILL in 30 seconds. `close()` today
waits for borrowers indefinitely, and a leaked connection means it waits forever. Give the operator
a shutdown with a deadline — and decide what happens to a connection still held when the deadline
arrives, and to the callers parked inside `borrow` when the drain begins.

**Requirements.**
1. `drain(*, grace, force=False)` stops admitting, waits up to `grace`, then reports.
2. Callers blocked in `borrow` are released promptly with `PoolClosedError` rather than burning
   their full timeout — and are never handed a connection out of a closing pool.
3. Without `force`, nothing is taken from anybody; the outstanding borrows are returned as a report.
4. With `force`, connections still held at the deadline are closed and reclaimed, each reported
   with its borrower name.
5. A borrower whose connection was reclaimed and who then calls `release()` must not be punished
   for it. A genuine double release on a pool that never drained still raises.

**Contract delta.** `close()` unchanged. New `drain()`. `borrow` may now raise `PoolClosedError`
while blocked, not only on entry. After a forced drain, `release` on a reclaimed connection is a
counted no-op instead of `NotBorrowedError`.

**The tension.** `borrow` promises a connection is "exclusively yours until released" and `close()`
promises borrowed connections die only as they come back. Together those make shutdown time
unbounded — it is whatever the slowest borrower takes, and *never* if one leaked. A deadline and
that pair of promises cannot both hold: either a query gets killed mid-flight, or the drain runs
past SIGKILL and every connection dies anyway, uncontrolled and unreported.

The resolution keeps graceful as the default and exact — a plain `drain` never takes anything —
and renegotiates exactly one clause behind an explicit `force`: yours until you release it *or the
pool is force-drained past its deadline*. That is not a new capability; `detect_leaks(reclaim=True)`
already carries the note that "the borrower's reference becomes invalid". The extension makes that
footnote load-bearing and pays its stated price: a yanked connection is closed under a running
query, so the borrower gets `ConnectionDeadError` rather than silent corruption, and every reclaim
names its borrower. Punishing a reclaimed borrower for calling `release` would be misattributing an
operator's decision to application code, so late returns are counted instead.

Two things fall out. The base pool reads `self._closed` *before* the semaphore wait, so a thread
already parked in `_permits.acquire()` when `close()` lands can be handed a connection from a
closed pool; draining has to close that window. And Python semaphores cannot be interrupted, so
admission is re-checked on a slice boundary — the wake-up latency is bounded by `wake_interval`
(20 ms) and that is a stated cost, not an accident.

Solution: [`extension_3_bounded_drain.py`](extension_3_bounded_drain.py)
