# Rate Limiter

> One interface, four algorithms, a bucket per client, and a clock you can move by hand.

**Archetype:** Rate Limiting / Throttling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/rate-limiter)

## Problem

You are building the component that sits in front of an API and decides, for each incoming
request, whether it is allowed through. The decision is per client — an API key, a user id, an IP
— and it has to be fast, because every request pays for it, and correct, because the whole point
is to protect something downstream that will fall over if you get it wrong.

The interesting part is that there is no single right algorithm. A token bucket lets a client who
has been quiet for a minute spend a whole minute's budget at once, which is exactly what you want
for a user-facing API and exactly what you do not want in front of a fragile legacy service. A
fixed window counter is one integer and it lets twice the limit through across a window boundary.
A sliding window log is exactly correct and costs memory proportional to the limit for every key
you have ever seen. A sliding window counter approximates the log in two integers and is what most
production systems actually run.

So the design question is not "implement a rate limiter." It is: what is the interface such that
all four of these are drop-in interchangeable, where does the per-key state live, how do you keep
the lock granularity from making the limiter itself the bottleneck, and how do you test any of it
without sleeping. That last one has a specific answer that shapes the entire design — the current
time is a parameter, not something the algorithm reads.

## Requirements

### Functional

1. Decide allow or deny for a (key, cost) pair, returning enough information to build a `429`
   response: remaining budget, retry-after, and the configured limit.
2. Implement token bucket, sliding window log, sliding window counter and fixed window behind one
   interface, interchangeable without any caller change.
3. Maintain independent state per key, created lazily on first sight.
4. Support a request cost greater than one, so an expensive endpoint spends more of the budget.
5. Offer both a non-throwing form returning a decision and an enforcing form that raises.
6. Compose limiters into tiers, so a request must clear per-second and per-minute limits together.
7. Evict keys that have been idle, so the registry cannot grow without bound.
8. Report current usage per key for observability.

### Non-functional

Thread safety is the requirement, not a nice-to-have: a limiter serves every request in the
process. Requests for different keys must not contend with each other, which rules out a single
global lock. Every algorithm must be a pure function of its state, the supplied time and the cost,
so the whole thing is deterministic and testable without a single `sleep`. Memory per key must be
bounded and known — that is the axis on which the four algorithms differ most. A clock that steps
backwards must not create budget out of nothing.

### Out of scope

Distributed rate limiting across a fleet, where the state lives in Redis and the interesting
problems are atomicity of the check-and-decrement and what to do during a partition. Adaptive or
concurrency-based limiting, where the limit itself is derived from observed downstream latency.
Queueing and shaping — this limiter rejects, it does not delay. Persistence of counters across
restarts. Deciding what the limits should be, which is a product question.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Decision` | Immutable verdict: allowed, remaining, retry-after, limit, plus the standard header trio. |
| `RateLimitStrategy` | The interface every algorithm implements: `try_acquire(now, cost)`. |
| `TokenBucketStrategy` | Capacity with lazy refill at a fixed rate; tolerates bursts up to capacity. |
| `SlidingWindowLogStrategy` | Timestamp per admitted request, evicted as the window slides; exactly correct. |
| `SlidingWindowCounterStrategy` | Two counters, the previous one weighted by remaining overlap; constant memory. |
| `FixedWindowStrategy` | One counter per aligned window; kept because its boundary flaw is instructive. |
| `StrategyFactory` | Protocol for building a fresh strategy when a new key appears. |
| `_Bucket` | One key's strategy, its own lock, and its last-seen time for eviction. |
| `RateLimiter` | Per-key registry, two-tier locking, and both the throwing and non-throwing entry points. |
| `TieredRateLimiter` | Composes several limiters so a request must clear every tier. |
| `RateLimitError` | Base exception; `RateLimitExceeded` and `InvalidLimitError` specialise it. |
| `FakeClock` | Test clock, the reason `now` is a parameter at all. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `try_acquire(key, cost=1) -> Decision`
The hot path. Every request in the process pays for this call.
- **Caller must** treat the returned `Decision` as the *record of an action already taken*. This
  is not a query. If `allowed` is true the budget has **already been spent**; there is no
  release, refund or commit step, and dropping the decision on the floor still costs the client.
- **Guarantees** the check and the spend are one atomic step for a given key. Under any number of
  concurrent callers the total granted across a window never exceeds the configured limit — no
  two callers can both observe the last token.
- **Guarantees** calls for different keys never block each other. Throughput does not degrade
  because an unrelated client is hot.
- **Guarantees** a first-seen key is admitted against a full, fresh budget. There is no
  registration step and no cold-start penalty.
- **Guarantees** `remaining`, `retry_after` and `limit` on the decision are consistent with the
  same instant the verdict was computed, so `headers()` never needs the caller to redo arithmetic.
- **Guarantees** a clock that steps backwards does not mint budget. It may make the limiter
  *stricter* than configured, never looser.
- **Never raises.** A caller that wants an exception wants `acquire`.

### `acquire(key, cost=1) -> Decision`
Identical semantics, enforcing form.
- **Raises** `RateLimitExceeded` carrying the same `Decision`, so middleware can build the `429`
  from the exception without a second call — a second call would consume budget again.

### `usage(key) -> float`
Fraction of the budget currently consumed.
- **Snapshot only**, and stale the moment it returns. Never branch on it: `usage(k) < 1.0`
  followed by `try_acquire(k)` is exactly the check-then-act race the atomic form exists to
  remove.
- **Warning:** this read is not side-effect free. Answering it advances lazy refill and window
  eviction for that key. It is an observability call, not a pure function.

### `evict_idle(idle_for) -> int`
Returns the number of keys reclaimed. Purely a memory-reclamation call.
- **Guarantees nothing about correctness**: an evicted key is indistinguishable from one never
  seen, which means it is admitted against a full budget. Evicting more aggressively than the
  longest configured window is therefore a way to hand out free budget.

### `TieredRateLimiter.try_acquire(key, cost=1) -> tuple[str | None, Decision]`
Returns the name of the **first tier that denied**, or `None` when every tier allowed.
- **Guarantees** a request that is allowed has cleared every tier.
- **Explicitly does not guarantee** clean accounting on a denial: tiers are consumed in order, so
  a request rejected by the per-minute tier has already spent a per-second token. The caller
  should expect a rejected client to be slightly over-charged. This is a deliberate trade, not an
  oversight — exact accounting needs a two-phase check-then-commit across all tiers.

### Read-only views
`tracked_keys` is the current registry size, for monitoring the unbounded-growth failure mode.
A snapshot; do not assert on it in a concurrent test.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a counter per key, reset each window

`dict[str, int]` plus the window index: increment on each request, refuse past the limit, zero it
when the window rolls. `FixedWindowStrategy` is still exactly this, kept on purpose.

**What breaks.** The boundary. A client with a 100/min limit sends 100 requests at 11:59:59.9 and
another 100 at 12:00:00.1 — 200 requests inside 200 milliseconds, both windows perfectly legal.
You advertised 100/min and you enforce 200 per instant.

### V2 — keep a timestamp per admitted request

`SlidingWindowLogStrategy` appends `now` to a deque and evicts anything older than the window. No
boundary artefact exists because there is no boundary; this is the reference the others are
checked against.

**What breaks.** Memory. A 1000/min limit across 50,000 keys is fifty million floats resident, and
the eviction walk scales with the traffic in the window. Exactness is the one thing you cannot
afford at the front door.

### V3 — constant memory behind one interface

`try_acquire(now, cost)` takes time as an argument, so every algorithm is a pure function of
state, time and cost. `TokenBucketStrategy` refills lazily and tolerates a burst up to capacity;
`SlidingWindowCounterStrategy` keeps two integers and weights the previous window by its remaining
overlap. `FakeClock` replaces every sleep.

**What breaks.** The clock. `_refill` derives budget from `now - _updated_at`. Point a naive
version at `time.time()`, let NTP step it back four seconds, and `_updated_at` is left in the
future: the next call computes a huge elapsed and mints a full bucket. The limiter stops limiting
precisely while the clock is being corrected.

### V4 — clamp time, split the locks, sweep the keys

`_refill` uses `elapsed = max(0.0, now - _updated_at)` and `_updated_at = max(_updated_at, now)`,
so time only ever moves forward from the bucket's view, and the default clock is `time.monotonic`.
`RateLimiter` holds a registry lock for the dictionary lookup alone and a per-`_Bucket` lock for
the strategy, so two keys never contend. `evict_idle` sweeps cold keys.

**What it costs.** Two lock acquisitions per request rather than one. Eviction is caller-driven
and resets budget, so a client idle past `idle_for` returns to a full bucket — an unbounded leak
traded for a small exploit. And tiers are deliberately not two-phase: a denial at tier two has
already spent tier one's budget.

## Design patterns

**Strategy** is the spine of the design. `RateLimitStrategy.try_acquire(now, cost) -> Decision` is
implemented four times, and everything around it — the registry, the locking, the clock, the tier
composition, the header generation — is written once and works with all four. The demo drives all
four through one loop and asserts each admits exactly the same number of requests, which is the
concrete proof that the seam holds.

**Factory** appears as `StrategyFactory`, a `Protocol` rather than an ABC because the
implementations in practice are lambdas. `RateLimiter` never constructs a strategy directly; it
calls the factory when a key is first seen. That is what keeps the registry generic over the
algorithm family, and it means per-key parameters (a premium customer with a bigger bucket) are a
factory change rather than a `RateLimiter` change.

**Dependency injection of the clock** deserves naming as a pattern here because it is doing real
work. `now` is passed into `try_acquire` rather than read inside it, which makes every strategy a
pure function of state, time and cost. That single decision is what lets the demo prove the fixed
window boundary flaw, the sliding counter's correction of it, the exact retry-after arithmetic and
the backwards-clock guard — all in microseconds, with exact assertions, and no flaky sleeps.

**Composite**, loosely, is `TieredRateLimiter`: it presents the same allow/deny question as a
single limiter while delegating to several. It deliberately returns which tier denied, because a
client that hit the per-minute limit needs a different retry-after than one that hit the
per-second limit.

## Key decisions and trade-offs

I chose to pass `now` into the strategy rather than let it call `time.monotonic()`. This is the
single most consequential decision in the file. It makes the algorithms pure, makes the tests
exact rather than statistical, and makes it possible to demonstrate a backwards clock step. The
cost is that every caller must obtain the time first, and that the limiter and its strategies must
agree on the same clock instance — a real coupling, and the reason `RateLimiter` owns the clock and
the strategies never see it directly.

I chose two-tier locking — a registry lock for the key dictionary and a separate lock per key —
over a single global lock. A rate limiter is on the path of every request in the process, so a
global lock makes it the contention point it exists to prevent. The registry lock is held only for
a dictionary lookup or insert; the per-key lock is held for the strategy's arithmetic. The cost is
one extra lock object per key, which is real memory across millions of keys, and the honest
alternative at that scale is lock striping over a fixed array of locks rather than one per key.
I would make that switch as soon as key cardinality got large.

I chose to keep `FixedWindowStrategy` even though it is the algorithm you should not ship. It is
four fewer lines than the sliding counter and it lets the demo *show* the boundary burst — ten
requests in a two-second span against a limit of five per ten seconds — immediately followed by
the sliding counter refusing the same traffic. Naming the flaw is worth more than omitting the
implementation, and it is the follow-up question the interviewer is going to ask.

I chose lazy refill in the token bucket over a background timer thread. A timer per key does not
scale and introduces a scheduling dependency for something that is pure arithmetic; computing
`elapsed times rate` at read time is exactly equivalent and costs nothing when the key is idle.
The subtlety is the `max(0.0, ...)` guard on elapsed time, without which a clock that steps
backwards mints tokens — and monotonic clocks are only monotonic within a process.

I chose to return a `Decision` object rather than a bare boolean. A boolean forces the caller to
recompute retry-after, which means the arithmetic lives in two places and drifts. Putting
`remaining`, `retry_after` and `limit` on the decision is what makes `headers()` a three-line
method instead of a policy scattered through middleware.

I chose to have the tiered limiter consume budget at each tier as it goes, and to say so in the
docstring rather than fix it. Exact multi-tier accounting requires a two-phase check-then-commit
across all tiers, which doubles the lock acquisitions on the hot path to correct an over-count that
only occurs on requests that are being rejected anyway. That is a bad trade, but it is a trade, and
the interviewer will ask about it.

## Concurrency and failure modes

The shared mutable state is the key-to-bucket dictionary and, inside each bucket, the strategy's
counters. The race in the dictionary is two threads seeing a key as absent and both creating a
bucket, so the loser's bucket is discarded along with whatever it granted; `_bucket_for` holds the
registry lock across the check and the insert. The race inside a strategy is the classic lost
update: two threads both read three tokens remaining and both decrement, producing one token spent
where two were granted. Each bucket therefore has its own lock, held across the whole of
`try_acquire` — refill, check and decrement are one critical section in every one of the four
algorithms. The demo proves this rather than asserting it: eight threads make thirty attempts each
against a fifty-token bucket on a frozen clock, and exactly fifty are granted, every run.

`usage` takes the per-key lock too, because `snapshot` mutates — the token bucket refills and the
window strategies evict as a side effect of being asked. A read method that mutates is worth the
comment it gets, and it is why there is no lock-free fast path here.

What still breaks. `evict_idle` takes the registry lock but not the per-key locks, so it can
delete a bucket that a request thread is mid-way through using; that thread finishes against an
orphaned object and its grant is lost from the accounting. Harmless in practice — the key was idle
by definition — but it is a real race and the fix is to check `last_seen` under the bucket lock
too. `time.monotonic()` is per-process, so two processes behind the same load balancer have
independent state and a client effectively gets N times the limit; that is the argument for
distributed state and it is the first thing to say when asked to scale this out. The tiered
limiter over-consumes lower tiers on a rejection, as described above. And a clock stepping
backwards is guarded in the token bucket but not in the window strategies, where it simply makes
the window appear to include future timestamps — a real gap, and the reason production limiters
prefer monotonic sources and reject non-monotonic input at the boundary.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Lazy refill must clamp at capacity. An idle bucket that refills unbounded hands out a burst far above the configured limit on the next request.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A token bucket refills over time and rejects when empty.
- Limits are per key, not global.

### Senior — expected
- Refill is lazy and clamped to capacity; elapsed time is never allowed to go negative.
- Algorithms are strategies behind one interface — token bucket, sliding window log and sliding window counter coexist without branching in the limiter.
- The rejection response carries a real retry-after computed from the deficit and rate, not a constant.
- Clock is monotonic and injected, so an NTP step cannot mint free capacity.

### Staff — differentiators
- Bounds the sliding window log's memory and prunes amortized O(1).
- Can state the accuracy-versus-memory tradeoff between log and counter without prompting.
- Knows the distributed answers (static division, central store, gossip) and each one's failure mode.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×1 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Reading the clock inside the algorithm. Everything downstream gets worse: tests need sleeps, they
become flaky, and the interesting boundary cases become untestable. Passing `now` in costs nothing
and is the difference between a design that can be verified and one that can only be asserted
about.

A single global lock around everything. It works, it passes every correctness test, and it makes
the rate limiter the slowest thing in the request path.

Checking and then decrementing in two lock scopes, or with no lock at all. This is the same
time-of-check-to-time-of-use bug as every allocation problem, and under load a rate limiter sees it
constantly rather than occasionally.

Shipping a fixed window and not knowing it admits twice the limit at the boundary. It is not that
fixed windows are unusable — it is that a candidate who cannot state the failure mode has not
finished the analysis.

Never evicting keys. The registry grows with the number of distinct clients ever seen, which for
an IP-keyed limiter facing the internet is unbounded. This is the memory leak that every
first-pass rate limiter has.

Returning a bare boolean. The caller then cannot build a correct `Retry-After` header, so it either
guesses or the arithmetic gets duplicated in middleware.

Implementing the sliding window log and calling it done. It is exactly correct and its memory cost
is proportional to the limit for every active key; the whole reason the sliding counter exists is
that this matters at scale.

Refilling the token bucket with a background thread. One timer per key does not scale, and lazy
refill computes the identical answer with no scheduler involved.

## Follow-up questions

1. **How would you make this work across a fleet of servers?** Move the state to Redis and make
   the check-and-decrement atomic with a Lua script; the `RateLimitStrategy` interface survives
   unchanged, with the implementation issuing one round trip. The new trade-off is latency per
   request versus accuracy, which is usually resolved by a local token bucket that periodically
   syncs a share of the global budget.
2. **What happens during a Redis partition?** You choose fail-open or fail-closed, and the choice
   depends on what the limiter protects: fail-open for abuse prevention on a scalable service,
   fail-closed in front of something that will actually break. Saying which and why is the answer.
3. **Which algorithm would you actually pick?** Token bucket for user-facing APIs where bursts are
   legitimate and smoothing matters; sliding window counter for quota enforcement where the
   boundary flaw is unacceptable and per-key memory must be constant; sliding window log only when
   the limit is small and exactness is contractual.
4. **How do you rate limit by more than one dimension at once — per user and per IP?** Two
   `RateLimiter` instances with different key extractors, composed the way `TieredRateLimiter`
   composes windows. The key is a function of the request, so the extractor is the seam.
5. **How would you support different limits for different customers?** The factory already takes no
   arguments per key; make it take the key and look up a plan. That is a one-line signature change
   to `StrategyFactory` and no change anywhere else.
6. **How do you avoid the thundering herd when many clients are told to retry at the same time?**
   Jitter the `retry_after` you return, and make the client honour it with backoff. The limiter
   computes the exact value; the response layer perturbs it.
7. **Should the limiter reject or queue?** Rejecting keeps latency bounded and pushes the decision
   to the client. Queueing turns a rate limiter into a shaper and hides load as latency, which is
   usually worse — but it is right for background jobs where nobody is waiting.
8. **How would you implement a leaky bucket, and how does it differ from a token bucket?** A leaky
   bucket drains at a constant rate and admits only when there is room, so it enforces a smooth
   output rate with no burst allowance. It is another `RateLimitStrategy` implementation, and the
   fact that it drops straight in is the argument for the interface.
9. **How do you observe whether the limits are right?** `snapshot` per key plus a counter of
   denials by key and tier. Without that you cannot tell a limit that is protecting you from one
   that is silently breaking a customer's integration.

## Complexity

Let `L` be the configured limit and `K` the number of tracked keys.

`TokenBucketStrategy.try_acquire` is O(1) time and O(1) space — two floats per key, and the
cheapest of the four on both axes. `FixedWindowStrategy` is likewise O(1) in both, with one integer
and one window index.

`SlidingWindowCounterStrategy` is O(1) time and O(1) space: two counters and a window start,
regardless of the limit. This is why it is the production default.

`SlidingWindowLogStrategy` is O(1) amortised in time — each timestamp is appended once and popped
once, so the eviction loop is amortised constant — but O(L) in space per key, and O(L) in the worst
case for a single call that evicts a full window at once. For a limit of ten thousand requests per
hour, that is ten thousand floats per active key.

`RateLimiter.try_acquire` adds one registry lock acquisition and one per-key lock acquisition to
whichever of the above runs. `evict_idle` is O(K) and holds the registry lock throughout, so it
should run on a timer rather than inline. `TieredRateLimiter.try_acquire` is O(tiers) with an early
exit on the first denial.

Overall space is O(K) buckets plus the per-strategy cost above, which is the whole reason the
choice between the log and the counter matters.

## Run it

```bash
python3 problems/rate-limiter/solution.py
```

The demo runs twelve scenarios on a fake clock. It shows a token bucket absorbing a burst and then
refilling lazily, keys staying isolated from each other, and a sliding window log denying with an
exact retry-after and then sliding. It then puts the fixed window and the sliding counter through
the identical boundary-crossing traffic so the classic double-the-limit flaw and its fix appear
side by side. It drives all four algorithms through one loop to prove the interface holds, exercises
weighted costs and the throwing form, composes per-second and per-minute tiers, steps the clock
backwards to show no tokens are minted, rejects an invalid configuration, sweeps idle keys, and
finally runs eight threads against one bucket to show exactly fifty grants from two hundred and
forty attempts.
