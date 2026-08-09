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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `BreakerState` | The three states, with `_LEGAL` declaring the permitted transitions. |
| `Outcome` | Success, failure, or rejected — the third kept distinct so unmade calls never count as failures. |
| `Transition` | Immutable record of one state change: when, from, to, and why. |
| `Metrics` | Counters for calls, successes, failures, rejections and trips. |
| `FailureDetector` | Strategy deciding whether an exception indicates an unhealthy dependency. |
| `AnyExceptionDetector` | Everything counts. |
| `TypedFailureDetector` | Only listed exception types count; an ignore list wins over them. |
| `TripPolicy` | Strategy consuming outcomes and answering "should the circuit open now?" |
| `ConsecutiveFailurePolicy` | Trips after N failures in a row; one success clears the streak. |
| `FailureRatePolicy` | Trips on failure rate over a rolling window, gated by a minimum sample count. |
| `StateListener` | Observer interface for transitions. |
| `TransitionLog` | Records every transition for the audit trail. |
| `AlertCounter` | Counts only the transitions that would page someone. |
| `BreakerConfig` | Cool-down, probe budget, successes needed to close — with validation. |
| `CircuitBreaker` | The state machine, the admission logic, the probe accounting, the lock, and `call`/`guard`. |
| `BreakerRegistry` | One breaker per dependency name, created lazily. |
| `CircuitBreakerError` | Base exception; `CircuitOpenError`, `TooManyProbesError` and `InvalidConfigError` specialise it. |
| `FakeClock` | Injected clock double driving the cool-down deterministically. |
| `FlakyService` | Scripted dependency for the demo. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — count exceptions, open after five, sleep it off

A counter incremented in an `except`, opened at five, and a timer thread that resets it after
thirty seconds. The shape everyone draws on the whiteboard, and the right shape.

**What breaks.** It trips on the wrong signal. Five requests for items that do not exist raise
`NotFound` — five *correct* answers from a healthy dependency — and the breaker takes the service
out for everybody. Rejected calls also count as failures, so the streak never clears and the
circuit cannot recover from its own outage.

### V2 — classify the exception, keep rejections separate

`TypedFailureDetector` counts `UpstreamDown` and ignores `NotFound`, recording a correct negative
answer as a *success*. `Outcome.REJECTED` is a third value that `FailureRatePolicy.record` drops —
a call you never made says nothing about the dependency.

**What breaks.** The threshold. A dependency failing 40% of the time never produces five
consecutive failures, so `ConsecutiveFailurePolicy` sits closed through a real brownout. Swap in a
raw failure *rate* and the first failed call is 1 out of 1 — 100% — and it flaps on startup.

### V3 — a pluggable trip policy with a sample floor

`FailureRatePolicy` evicts samples older than `window_seconds` and refuses to trip below
`minimum_calls`, which is the difference between a working breaker and one that opens on the first
request after a deploy. The cool-down is checked lazily in `_maybe_half_open` — no timer thread.

**What breaks.** Recovery. The cool-down elapses, all four hundred waiting threads see HALF_OPEN
at once, and the "probe" is a second stampede onto a convalescing dependency. And a breaker
holding its lock across `fn()` queues every thread on the mutex, turning a partial outage total.

### V4 — reserve the probe under the lock, call outside it

`_admit` increments `_probes_started` inside the critical section, so N threads arriving together
admit exactly `half_open_max_probes` and the rest get `TooManyProbesError`. `call` then releases
the lock before invoking `fn`. One failed probe reopens immediately, and `_transition` is the sole
mutation point — a breaker that opens silently is an unexplainable outage.

**What it costs.** With the call outside the lock, `_probes_started` counts dispatch and
`_probes_in_flight` counts completion — a probe that never returns holds its slot forever, and
there are no timeouts here. Listeners *are* notified under the lock, so a slow one stalls the
breaker. And a configured `fallback` swallows the exception, so callers see degraded as normal.

## Design patterns

**State machine** is the core, and it is explicit rather than implied. `_LEGAL` maps each state to
its permitted successors, and `_transition` is the single method through which every state change
in the class passes — it validates against the table, records a `Transition`, resets the
per-state counters, and notifies listeners. Centralising it is what makes "closing resets the trip
policy" and "opening resets the probe budget" impossible to forget, because there is exactly one
place they can be written.

**Strategy** appears twice, on the two genuine axes of variation. `TripPolicy` decides when to
open: `ConsecutiveFailurePolicy` and `FailureRatePolicy` produce materially different behaviour,
which the demo proves by running identical alternating-failure traffic through both and showing one
tripping while the other stays closed. `FailureDetector` decides what counts as a failure at all,
which is the difference between a breaker that protects you and one that opens because a client
asked for a missing record.

**Observer** appears as `StateListener`. Transitions are the thing an operations team needs to see,
and alerting is exactly the kind of code that must not be able to affect the state machine.
`TransitionLog` and `AlertCounter` both subscribe and neither is known to the breaker.

**Decorator** appears as `CircuitBreaker.guard`, which wraps an arbitrary callable in `call` while
preserving its signature and metadata via `functools.wraps`. It is what makes adoption cheap: an
existing client method gets protection without its body changing.

**Registry with lazy creation** is `BreakerRegistry`. One breaker per dependency is not a
convenience — sharing a breaker across two dependencies means one failing service opens the
circuit for the healthy one, which is the most damaging misconfiguration of this pattern.

## Key decisions and trade-offs

I chose to release the lock before invoking the guarded function, holding it only for admission
and for recording the outcome. This is the decision that matters most. Holding a mutex across a
call to a dependency that is timing out serialises every thread behind the slowest possible
operation, which is precisely the failure the breaker exists to prevent — the cure becoming the
disease. The cost is that admission and completion are two separate critical sections, so the
probe budget must be *reserved* at admission rather than counted at completion. That is why
`_probes_started` and `_probes_in_flight` are separate counters, and why the demo's concurrency
test parks probes inside the call to prove the reservation holds.

I chose lazy cool-down evaluation over a timer thread. `_maybe_half_open` is called on every state
read and every admission, so the OPEN-to-HALF_OPEN transition happens on the first request after
the cool-down elapses rather than at the instant it expires. This means no scheduler, no thread per
breaker, and no wake-ups for a breaker nobody is calling. The trade-off is that the state a
dashboard reports is only correct if something asks — which is fine, because `state` itself applies
the cool-down before answering.

I chose to re-open on a single failed probe rather than after the probe budget is exhausted.
HALF_OPEN is a trial, and the cheapest correct interpretation of a failed trial is "still sick,
back off." Waiting for two failed probes doubles the load on a service that has just told you it
is not ready. I would only relax this for a dependency with a known-flaky baseline error rate, and
then the right answer is a `FailureRatePolicy` evaluated over the probes rather than a probe count.

I chose to make `Outcome.REJECTED` a distinct value that trip policies explicitly ignore. It is
tempting to treat a rejection as a failure — it is, after all, a request that did not succeed — and
doing so creates a feedback loop where the breaker's own rejections keep it open forever. The
`FailureRatePolicy.record` early return for rejections is three characters of code and it is the
difference between a breaker that recovers and one that does not.

I chose the fallback to be a callable taking the exception, invoked for both open-circuit
rejections and genuine failures, rather than a static value. Returning a static value cannot
distinguish "we did not try" from "we tried and it broke," and the degraded response often differs
between those cases. The trade-off is that a fallback swallows the original exception entirely,
which is why it is opt-in: a breaker with no fallback re-raises and the caller decides.

I chose `RLock` over `Lock` because `_on_failure` calls `_transition`, `state` calls
`_maybe_half_open` which calls `_transition`, and `status` calls `state`. Reentrancy keeps the
internal helpers callable from anywhere in the class without maintaining lock-free duplicates of
each. The cost is that reentrancy hides accidental double-locking, so every helper documents
whether the caller must already hold the lock.

## Concurrency and failure modes

The shared mutable state is the current state, the probe counters, the metrics and the trip
policy's internals. All of it is guarded by one `RLock`. The genuinely interesting race is in
HALF_OPEN: the cool-down elapses and every waiting thread arrives at once. If the probe budget
were checked without a lock, or checked at completion rather than at admission, all of them would
be admitted and the recovering dependency would get the full backlog. `_admit` increments
`_probes_started` under the lock *before* the call is dispatched, so the budget is a reservation.
The demo verifies this with real threads rather than by assertion: five threads race into a
half-open circuit whose probes park on an event, so every thread is admitted or rejected before any
probe completes, and exactly two pass every run.

The second race is between `_maybe_half_open` and a concurrent trip. Because both go through
`_transition` under the same lock, and `_transition` validates against `_LEGAL`, a thread that
arrives late cannot drive an already-OPEN breaker into an illegal state — it either finds the
transition legal or raises rather than corrupting the counters.

What still breaks. Because the lock is released across the guarded call, a probe that hangs
forever holds its reservation forever, and the breaker stays half-open with a permanently reduced
budget; a real implementation pairs the breaker with a call timeout, and the absence of that
timeout is the most important thing missing here. A slow listener runs inside `_transition` and
therefore inside the lock, so alerting can stall admission — the fix is to collect transitions and
dispatch outside the lock. State is per-process, so ten instances behind a load balancer each keep
their own view and a failing dependency sees up to ten times the probe traffic during recovery;
sharing state is possible but adds a dependency to the component whose job is surviving dependency
failure, which is usually the wrong trade. `FailureRatePolicy` keeps one sample per call in its
window, so a very high-throughput endpoint with a long window uses real memory — bucketed counters
are the standard fix. And a clock that steps backwards makes the cool-down appear longer, leaving
the breaker open past its intended window; monotonic clocks make that unlikely rather than
impossible.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The cool-down elapses and every blocked thread arrives at once. The probe
> budget has to be *reserved* at admission — counting probes at completion admits all of them,
> because none has finished yet — and the breaker must re-open on the first failed probe rather
> than waiting for the budget to drain.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Three states exist with guarded transitions; the breaker trips on failures and rejects calls when open.
- State is an enum with a transition table, and the guarded call is invoked through the breaker rather than around it.

### Senior — expected
- The lock is released across the guarded call — holding a mutex while a dependency times out is the cure becoming the disease.
- The probe budget is reserved at admission under the lock, so probes-started and probes-in-flight are separate counters.
- Cool-down is evaluated lazily on read and on admission; no timer thread, and `state` applies it before answering so no caller sees a stale OPEN.
- What counts as a failure is a pluggable decision, so an expected business error does not trip the circuit.

### Staff — differentiators
- Keeps rejections as a distinct outcome that trip policies ignore, and can explain the feedback loop where a breaker's own rejections hold it open forever.
- Names the missing timeout as the most important gap: a probe that hangs holds its reservation forever and leaves the breaker permanently half-open with a reduced budget.
- Says state is per-process, works out that N instances behind a load balancer give a recovering dependency N times the probe traffic, and argues against sharing state because it adds a dependency to the component whose job is surviving dependency failure.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×1 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Letting all waiting traffic through when the cool-down expires. This is the half-open storm, and it
is the single most common error on this problem: the recovering service gets the entire backlog in
one burst and the breaker immediately re-trips, producing a sawtooth that never converges. A
bounded probe count, reserved at admission, is the fix.

Holding the lock across the guarded call. Every thread now waits on the slowest call to a
dependency that is by definition slow, so the breaker becomes the bottleneck. It usually passes
review because the code looks tidier.

Counting every exception as a failure. A 404, a validation error, an authorisation refusal — these
are correct answers. Counting them means a well-behaved dependency looks unhealthy whenever a
client sends bad input.

Counting rejections as failures. The breaker then feeds its own denial back into the trip policy
and never recovers. It is subtle because it only manifests once the circuit is already open.

Tripping on a failure rate with no minimum sample count. The first call after startup fails, the
rate is 100%, and the breaker opens on one data point. Every real implementation has this guard and
every first draft forgets it.

Modelling the states as booleans. `is_open` plus `is_half_open` admits a state that means nothing
and is reachable. An enum with an explicit transition table costs five lines and eliminates the
category.

Sharing one breaker across several dependencies. A failure in one opens the circuit for the others,
turning an isolated outage into a broad one — the exact opposite of the pattern's purpose.

Using a background timer to move OPEN to HALF_OPEN. It works and it means a thread per breaker, plus
a scheduling dependency for something that is a subtraction.

Retrying inside the breaker. Three retries of one logical call record three failures, so the
threshold is reached three times faster than configured and the numbers no longer mean what the
operator thinks. Retry outside.

## Follow-up questions

1. **How do you stop a hung probe from wedging the half-open state?** Pair the breaker with a call
   timeout, and treat the timeout as a probe failure. Without it, a reservation is held forever.
   This is why circuit breakers and timeouts are always deployed together.
2. **How would you share breaker state across a fleet?** You mostly should not — the component
   whose job is surviving dependency failure should not itself depend on a shared store. If you
   must, gossip aggregate failure rates and keep the state machine local, so a partition degrades
   to independent per-instance breakers.
3. **How does this interact with retries?** Retries go outside: the caller retries the breaker, and
   the breaker rejects instantly once open, which is what makes retry-with-backoff safe. Retrying
   inside multiplies the recorded failures per logical call.
4. **How would you add a bulkhead?** Cap concurrent in-flight calls per dependency with a
   semaphore acquired in `_admit` and released on completion. It is the same reservation shape as
   the probe budget, which is a hint that both belong in the same admission method.
5. **Which trip policy would you choose in production?** Failure rate over a rolling window with a
   minimum sample count, because consecutive-failure is blind to a steady 40% error rate that is
   destroying a fraction of your traffic. Consecutive-failure is right when the dependency fails
   totally or not at all.
6. **How do you avoid flapping between open and closed?** Require several successful probes to
   close (configurable here), and consider an exponentially increasing cool-down across successive
   trips so a persistently sick dependency is probed less often.
7. **Should the breaker time out the call itself?** It is the pragmatic choice, since a breaker
   without timeouts cannot protect against the slow-failure mode that matters most. Keeping it out
   here is a deliberate narrowing; wiring it in means the guarded call runs on an executor with a
   deadline.
8. **How would you test this?** Exactly as the demo does: inject the clock so the cool-down is a
   variable rather than a wait, script the dependency's outcomes so the state sequence is
   deterministic, and use a parked probe with a gate to make the concurrent admission race
   reproducible instead of hoping to catch it.
9. **What should the breaker do about a dependency that is slow but not failing?** Nothing, as
   written — which is a real gap. The fix is to record latency alongside outcome and let a policy
   trip on a latency percentile, which slots in as a third `TripPolicy` implementation with no
   change to the state machine.

## Complexity

Let `N` be the trip threshold, `W` the number of calls in a rate policy's window, and `D` the
number of distinct dependencies in the registry.

`CircuitBreaker.call` adds O(1) work around the guarded function in the CLOSED and OPEN paths:
one lock acquisition for admission, one for the outcome, and a constant-time policy update.
`ConsecutiveFailurePolicy` is O(1) time and O(1) space — a single integer.

`FailureRatePolicy.record` is O(1) amortised (each sample is appended once and evicted once) with
O(W) space, and `should_trip` is O(W) because it counts failures across the window. That linear
scan is fine at demo scale and is the thing to replace with running counters or fixed-size time
buckets under real throughput — it would reduce both to O(1) time and O(number of buckets) space.

`_transition` is O(listeners). `_maybe_half_open` is O(1), so applying the cool-down on every state
read costs nothing. `BreakerRegistry.get` is O(1) under a lock; `states()` is O(D).

Space is O(1) per breaker plus the policy's window plus the transition log, which grows without
bound and would be a ring buffer in production.

## Run it

```bash
python3 problems/circuit-breaker/solution.py
```

The demo drives one breaker through the full state machine on a fake clock. It shows five
`NotFound` errors being ignored by the failure detector, then three genuine failures tripping the
circuit and paging the alert listener. It confirms the open circuit rejects without touching the
dependency at all, advances past the cool-down into half-open, and shows a single failed probe
re-opening immediately. It then races five real threads into a half-open circuit with probes parked
on a gate, proving exactly two are admitted and three rejected by the budget. Afterwards it
exercises the fallback hook serving degraded responses, the decorator form, and a side-by-side
comparison where identical alternating-failure traffic trips the failure-rate policy while leaving
the consecutive-failure policy closed. It closes with configuration validation, the per-dependency
registry, and a printed transition log with timestamps and reasons.
