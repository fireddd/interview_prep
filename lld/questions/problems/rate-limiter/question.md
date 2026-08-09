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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
