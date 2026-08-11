# Extensions — API Gateway

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

All three turn on the same fact, so it is worth stating once. `RouteBuilder.build()` sorts a
route's filters by their declared `order`, ascending, and `FilterChain.run` folds them so that
**lower numbers wrap higher ones**. A filter's band is therefore not decoration — it decides
whether the filter sits inside or outside retry and the circuit breaker, which decides whether it
works at all. Every extension here has one band that is right and at least one neighbouring band
that is silently wrong, and each solution file runs the wrong one as a control.

## Extension 1 — Per-attempt timeouts *(SDE-1)*

**Ask.** A hung upstream currently holds a gateway thread forever, and the circuit breaker never
notices, because a breaker only trips on failures it hears about and a slow call is not an error.
Give each attempt a time budget, and make blowing it a failure the rest of the chain understands.

**Requirements.**
1. A `TimeoutFilter` with an injected clock enforces a per-attempt budget and raises when it is
   exceeded, producing a 504.
2. Every retry attempt gets its own fresh budget rather than sharing one.
3. The circuit breaker must count an expired budget as a failure and trip on it.
4. Forward the remaining budget to the upstream as a header — the gateway can refuse to wait, but
   only the upstream can actually stop working.
5. Zero changes to `ApiGateway`, `RetryFilter` or `CircuitBreakerFilter`.

**Contract delta.** One new status: a route carrying the filter can answer 504. `handle` still
never raises. Nothing else moves.

**Why this tier.** `Filter` plus the ordering bands are already the seam; the whole feature is one
new class and a number. The only real decision is that the number must put the deadline *inside*
the breaker, and that `DeadlineExceededError` must subclass `UpstreamError` so the breaker and the
retry filter both already know what to do with it.

Solution: [`extension_1_timeouts.py`](extension_1_timeouts.py)

## Extension 2 — Response cache with single-flight *(Senior)*

**Ask.** Hot read endpoints hit the same upstream thousands of times a second for the same answer.
Add a TTL response cache. The part that matters is what happens on a cold key under load: a plain
cache turns one miss into N simultaneous upstream calls, so it stampedes hardest exactly when the
upstream is least able to take it. The first miss should make the call and the rest should wait
for its result.

**Requirements.**
1. Cache GET responses with a 200 status for a TTL, keyed on the caller-visible request; serve
   hits without calling downstream. Mark hits with `X-Cache`.
2. N concurrent misses on one key produce exactly **one** upstream call. Real threads, and the
   assertion has to prove the coalescing rather than merely observing a small number.
3. Decide what followers get when the leader fails, and defend it.
4. A hit must still require authentication and must still spend a rate-limit token.
5. A hit must be servable while that route's circuit breaker is open.
6. Routes whose body varies by caller must not share entries with other callers.

**Contract delta.** `handle` may answer from cache — a response the upstream did not produce for
this request, bounded by the TTL — and a cached route can return 200 while its circuit is open.
Freshness is traded for availability. Auth and quota are unaffected: a hit is free for the
upstream, not for the caller.

**Why this tier.** It adds state with a lifecycle (fresh, expired, in-flight) that has to hold
under concurrency, and it is the first filter in the system that genuinely needs a lock — the
README leaves the rate limiter and the breaker racy on purpose, but "exactly one call" is not a
property a check-then-act can have. The band decision is load-bearing in both directions: outside
retry and the breaker so a hit costs nothing and survives an outage, inside auth and the quota so
the cache is not an authorization bypass and a free unmetered API.

Solution: [`extension_2_response_cache.py`](extension_2_response_cache.py)

## Extension 3 — What may be retried, and what the gateway demands for it *(Staff)*

**Ask.** `RetryFilter` decides whether to replay a request by asking `Method.idempotent`. So it
replays a `PUT /pay/{order}` on faith — and if the handler behind it appends a charge row, the
customer is billed twice, the client is handed a 200, and since `handle` never raises, nobody
finds out. It also refuses POST and calls that safety. Decide what the gateway may retry, what it
must refuse to retry, and what it requires of callers in exchange. Then demonstrate the double
charge the design prevents.

**Requirements.**
1. Show the failure first: a retried PUT that charges twice and still returns 200.
2. Show that refusing POST does not fix it — a 502 means "I do not know", the client retries, and
   the charge lands twice anyway.
3. Distinguish a failure that provably never reached the handler from an ambiguous one, and let
   the distinction, not the verb, drive the retry decision.
4. Replay an ambiguous write only when the request carries an idempotency key that every attempt
   shares and the route declares its upstream deduplicates. Otherwise fail closed.
5. Let a write route require a client-supplied key and reject writes without one before any
   upstream work.
6. State honestly what a gateway-minted key does and does not buy, and demonstrate it.

**Contract delta.** A new 400 for a write to a key-required route with no `Idempotency-Key`, which
**breaks** the shipped promise that a failed POST comes back 502 with the retry counter untouched
— some POSTs now never reach the upstream at all. Retries are no longer derived from
`Method.idempotent`: a POST *is* retried when the failure provably did not land, and a PUT is
*not* retried on a route that declares no dedupe. The new guarantee is deliberately narrow: all
attempts at one request reach the upstream under one idempotency key.

**The tension.** The gateway is asked to be safe about writes it does not own. It cannot make a
write idempotent — only the upstream can, by storing the key in the same transaction as the
effect — so any promise of at-most-once billing would be a promise about somebody else's code.
Two requirements collide underneath that: replaying an ambiguous failure risks a double charge,
and *not* replaying it hands the same risk to a client that is even less equipped to judge it.
The resolution is to stop guessing and split the promise. The gateway guarantees only the half it
owns — every attempt at one logical request is indistinguishable to the upstream — and converts
the other half into a stated requirement on the caller (send a key) and on the route (declare
that the upstream honours it). Where neither holds, it fails closed rather than silently choosing
one of the two ways to be wrong. The band is what makes even that half true: the key filter must
sit outside the retry loop, because the same filter one band deeper mints a fresh key per attempt
and double-charges through a fully wired idempotency system without raising a thing.

Solution: [`extension_3_idempotency.py`](extension_3_idempotency.py)
