# Circuit Breaker

> Stop calling a dependency that is already failing, probe it carefully, and let it back in only
> when it has proved itself.

**Archetype:** Rate Limiting / Throttling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/circuit-breaker)

## Problem


A service you depend on starts failing. Every request to it now takes the full timeout before it
errors, which means your threads are blocked, your queues back up, and a problem in one downstream
system becomes an outage in yours. Worse, your retries add load to something that is already
struggling, so the dependency cannot recover even if the original cause has passed.

The circuit breaker is the standard answer, and it is a state machine with exactly three states.
CLOSED is normal: calls go through and failures are counted. When the failure signal crosses a
threshold the breaker trips to OPEN, and every subsequent call is rejected immediately without
touching the dependency at all — that is the point, fail fast rather than fail slow. After a
cool-down, the breaker moves to HALF_OPEN, where a strictly limited number of probe calls are
allowed through. If they succeed, it closes; if one fails, it opens again and the cool-down
restarts.

The two places candidates get this wrong are both in HALF_OPEN. The first is letting all waiting
traffic through the moment the cool-down elapses, which hammers a barely-recovering service with
the entire backlog and immediately re-trips the breaker — a half-open storm. The budget has to be
a small number of probes, enforced against concurrent callers, not a time window. The second is
deciding what counts as a failure. A 404 from a downstream service is a correct answer to a
question about something that does not exist; counting it towards the threshold means one client
requesting a missing record can open the circuit for everybody. Both of those are policy
decisions, which means both of them belong behind interfaces rather than inside the state machine.

## Requirements


### Functional

1. Implement CLOSED, OPEN and HALF_OPEN with explicitly guarded transitions; any illegal
   transition raises.
2. Trip from CLOSED to OPEN when a pluggable trip policy says so; ship both consecutive-failure
   and windowed-failure-rate policies.
3. Reject calls in OPEN immediately, without invoking the guarded function, reporting how long
   until the next probe.
4. Move to HALF_OPEN after a configurable cool-down, checked lazily rather than by a timer
   thread.
5. Admit at most N probes in HALF_OPEN, enforced correctly when several threads arrive at once;
   reject the rest with a distinct error.
6. Close after a configured number of successful probes; re-open immediately on a single failed
   probe.
7. Classify exceptions through a pluggable failure detector, so expected business errors do not
   count as dependency failures.
8. Support an optional fallback hook that returns a degraded result instead of raising.
9. Offer a decorator form so an existing client method can be wrapped without editing it.
10. Notify listeners on every transition, and expose metrics and a per-dependency registry.

### Non-functional

Thread safety is mandatory — a breaker is shared across every request thread touching a
dependency. Critically, the lock must never be held across the guarded call: holding a mutex while
waiting on an already-slow dependency converts a partial outage into a total one. The cool-down is
driven by an injected clock so every timing assertion is exact and no test sleeps. State
transitions must be observable, because a breaker that opens silently is an outage nobody can
explain.

### Out of scope

Retries and backoff, which are a complementary concern and belong outside the breaker (retrying
through a breaker is fine; retrying inside it corrupts the failure accounting). Bulkheads and
thread-pool isolation. Timeouts on the guarded call itself — assumed to be the caller's
responsibility, though in practice a breaker without timeouts is half a solution. Distributed
breaker state shared across a fleet. Adaptive thresholds derived from observed latency.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `call(fn) -> T`
The whole component, in one method.
- **Guarantees** that when the circuit is OPEN, `fn` is **not invoked at all**. Not invoked with a
  short timeout, not invoked and discarded — the dependency is never touched. That is the entire
  value proposition, and a caller may build on it: `call` on an open breaker is bounded by local
  work only.
- **Guarantees** the breaker's lock is **never held while `fn` runs**. A dependency that hangs
  stalls its own caller and nobody else; the breaker cannot convert a partial outage into a total
  one by serialising every thread behind the slowest call.
- **Guarantees** in HALF_OPEN that at most the configured number of probes are in flight,
  **enforced at admission**, not at completion. Ten threads arriving the instant the cool-down
  elapses produce exactly the probe budget's worth of calls and no more — the recovering
  dependency never receives the backlog.
- **Guarantees** a single failed probe re-opens the circuit and restarts the cool-down. HALF_OPEN
  is a trial, and one failure ends it.
- **Guarantees** the cool-down is evaluated **lazily, on this call**. There is no timer thread, so
  a breaker nobody calls costs nothing and never wakes up.
- **Guarantees** exceptions the configured detector does not classify as dependency failures
  **propagate untouched and do not count** toward tripping. A 404 from a healthy service is a
  correct answer, and one client asking for a missing record must not open the circuit for
  everybody.
- **Raises** `CircuitOpenError`, carrying how long until the next probe, when the circuit is open;
  `TooManyProbesError` when the probe budget for this half-open window is already reserved. These
  are deliberately distinct — one means "come back later", the other means "somebody else is
  already testing the water, retry immediately elsewhere".
- **Unless a fallback is configured**, in which case both of the above *and* genuine failures are
  passed to it and its return value is handed back. A fallback **swallows the original
  exception**; that is why it is opt-in.

### `guard(fn) -> Callable`
Decorator form of `call`, preserving the wrapped function's signature and metadata. Identical
semantics; it exists so an existing client method gets protection without its body changing.

### `force_open(reason='manual') -> None`
Operator override. **Guarantees** the circuit opens immediately regardless of the trip policy, and
that the cool-down starts from now — so a manual trip recovers by the same path as an automatic
one rather than needing a manual reset.

### `subscribe(listener) -> None`
- **Guarantees** every state transition is delivered, in order, with its reason.
- **Guarantees nothing about isolation:** listeners run **synchronously inside the lock**, so a
  slow listener stalls admission for every thread. Keep handlers trivial; alerting must never be
  able to affect the state machine.

### Read-only views
`state` and `status()`. Both **apply the cool-down before answering**, so a caller never observes
a stale OPEN on a breaker whose window has already elapsed — reading the state can itself cause
the OPEN-to-HALF_OPEN transition. Both are **snapshots**: never branch on `state` and then call.
Ask `call` and handle `CircuitOpenError`; the check-then-act version has a window in which the
circuit trips between your read and your call, which is precisely what this API exists to remove.

### Registry
`get(name)` returns the breaker for one dependency, creating it on first use; `states()` is a
snapshot for dashboards. **One breaker per dependency is a contract, not a convention** — sharing
a breaker across two dependencies means one failing service opens the circuit for the healthy one.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
