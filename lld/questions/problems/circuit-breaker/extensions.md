# Extensions — Circuit Breaker

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Composite trip policy *(SDE-1)*

**Ask.** Ops want both trip signals at once. Consecutive-failure fences off a hard outage after
three calls but is blind to a service that has been failing 40% of requests all afternoon.
Failure-rate catches that bleed but sits out the first three hard failures because it has not met
its minimum sample count. Give one breaker both, without a second set of thresholds bolted onto
`CircuitBreaker`.

**Requirements.**
1. A `TripPolicy` that holds other `TripPolicy` objects and trips as soon as any member would.
2. `record` fans out to every member; each member keeps its own view of the traffic.
3. `reset` fans out too — the breaker resets the policy when it closes, and a composite that
   resets only itself leaves a full rate window behind and re-trips on the next single failure.
4. `describe` names the member that fired, because the breaker passes it straight into the
   transition reason and "50% over 7 calls" is a different page than "3 in a row".
5. Zero changes to `CircuitBreaker`.

**Contract delta.** None. `call` behaves identically; only the transition reason gets richer.

**Why this tier.** It drops straight into the `TripPolicy` Strategy seam — the breaker already
talks to the interface and never asks what is behind it.

Solution: [`extension_1_composite_policy.py`](extension_1_composite_policy.py)

## Extension 2 — Bulkhead *(Senior)*

**Ask.** An open circuit protects you from a dependency that *fails*. It does nothing about one
that *hangs*: the breaker stays CLOSED and happy while every worker thread parks inside `fn`, and
one sick downstream takes the whole process with it. Cap the number of calls that may be in flight
against a dependency, and shed the rest immediately instead of queueing on the dependency itself.

**Requirements.**
1. A per-dependency concurrency limit, reserved at admission and released on completion — the same
   reservation shape as the half-open probe budget.
2. Shed calls must never reach `fn`, and must never be counted as dependency failures: a traffic
   spike against a healthy service must not open its circuit.
3. The limit must hold under a real race — N threads arriving at once produce exactly the limit's
   worth of concurrent calls.
4. Decide where the bulkhead sits relative to the breaker's own admission, and defend it. An
   optional bounded wait for a slot is allowed; an unbounded one is not.

**Contract delta.** `call` may now raise `BulkheadFullError` **while the circuit is CLOSED** — it
means "we are saturated", not "the dependency is down", and carries no `retry_after` because
recovery depends on other callers finishing, not on a clock. A rejected call still never reaches
`fn` and still never touches the trip policy or the probe budget. Because the bulkhead sits
outside the breaker, a fallback configured on the breaker does not see `BulkheadFullError`.

**Why this tier.** Ordering is the whole question, and both wrong answers are things people
actually write. Take the slot *inside* the guarded call and the failure detector reads saturation
as a dependency failure — your own back-pressure trips a healthy circuit, and in HALF_OPEN one
shed call kills the trial. Take it in `_admit` *after* the probe reservation (which is what the
README's follow-up suggests, and it is a trap) and a shed caller leaks a reservation it can never
report an outcome for: the budget shrinks permanently and the breaker wedges in HALF_OPEN forever,
because no cool-down applies to HALF_OPEN. The solution file demonstrates both failures through
the public API before showing the ordering that works.

Solution: [`extension_2_bulkhead.py`](extension_2_bulkhead.py)

## Extension 3 — Partial outages and quorum escalation *(Staff)*

**Ask.** The datastore's primary is gone. Reads are served perfectly; every write fails. Today the
write failures trip the one breaker for that dependency and reads — which were working — are
rejected for a full cool-down. Make the breaker handle a dependency that is up for one kind of
work and down for another.

**Requirements.**
1. Admission is per (dependency, operation class), so one class failing cannot fence off another.
2. Say what `state` means now that there is no single answer, and what a caller may do with it.
3. Handle the total outage: with three partitions at a threshold of three, a dependency that is
   completely dead now costs nine failed calls instead of three before it is fully fenced off.
4. Whatever mechanism fixes (3) must be bounded — it will sometimes be wrong, and a breaker that
   rejects healthy traffic is worse than no breaker at all.
5. Do it by composition. `CircuitBreaker` and `BreakerRegistry` are unchanged.

**Contract delta.** `call(op_class, fn)` now names its class, and an undeclared class is a config
error rather than a silent new partition. `state` becomes an aggregate (worst-of) and is
**reporting only** — `states()` is the real view. New: a call may be rejected with
`CircuitOpenError` for a class that has never failed once, because a quorum of its siblings is
open; `retry_after` is that partition's own full cool-down measured from the escalation.
Unchanged: an open partition never touches the dependency, no lock is held across `fn`, and
per-partition probe budgets are still enforced at admission.

**The tension.** "One breaker per dependency" is a stated contract in the README, and this
extension violates it deliberately — which means the read-only view and the admission decision now
disagree: the aggregate can report OPEN in the same millisecond a read succeeds. The base
contract's "never branch on `state`, then call" stops being advice and becomes load-bearing.
Partitioning then multiplies the cost of a total outage, so the resolution is **quorum
escalation**: when a quorum of classes is open *simultaneously*, presume the shared substrate is
dead and force-open the rest, including classes that have not failed. That promise is explicitly
probabilistic and can be wrong, so being wrong is bounded — an escalated partition opens for
exactly one cool-down and then probes like any other, and a partition that closes on its own
probes is never re-escalated until the quorum breaks and re-forms. Evidence beats presumption;
escalation is a guess with an expiry, not a latch. Escalation is evaluated lazily at admission
(matching the cool-down's design, so there is still no timer thread) and deliberately **not** from
a `StateListener`: listeners run inside the transitioning breaker's lock, so force-opening a
sibling from there is a lock-order inversion that deadlocks when two partitions trip at once —
and the component whose job is surviving failure may not contain one.

Solution: [`extension_3_partial_outage.py`](extension_3_partial_outage.py)
