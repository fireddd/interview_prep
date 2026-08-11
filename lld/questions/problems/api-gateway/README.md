# API Gateway

> One front door for many services: match a request to an upstream, then run auth, quotas,
> transformation, retries and circuit breaking as an ordered chain of filters around the call.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/api-gateway)

## Problem

Once a system is more than one service, every client faces the same set of problems: which host do
I talk to, how do I authenticate, what happens when the service is being redeployed, and why does
each team's API return a different error shape. An API gateway centralises the answers. It owns
one public URL space, maps it onto internal services, and applies the policies that should not be
reimplemented in each backend — authentication, per-tenant quotas, request and response shaping,
retries, and the circuit breaking that keeps a sick service from taking the whole fleet's threads
with it.

The design pressure comes from the fact that these policies are not independent. Authentication
has to run before rate limiting, because quotas are per client and you cannot key a bucket on a
client you have not identified yet — otherwise every anonymous request shares one bucket and one
attacker starves your real customers. Retries have to know whether the verb is idempotent, or the
gateway will cheerfully charge a card three times. And retries and circuit breakers interact:
whichever is outermost decides whether a burst of retries counts as one failure or as several,
and whether a tripped breaker gets retried against.

The other half of the problem is that the gateway is on the critical path for everything. It has
to fail in useful ways — a 503 with a reason, not a hung socket — and it has to observe itself, so
the ordering of the access log relative to error translation is a real design decision, not
plumbing.

## Requirements

### Functional

1. Match an inbound method and path to a route, extracting path parameters.
2. Forward to a named upstream service, choosing among instances with a pluggable balancing
   strategy.
3. Authenticate by API key and attach the resolved client identity to the request.
4. Enforce a per-client token-bucket quota that refills over time.
5. Rewrite the request path and headers before forwarding, and wrap the response in a uniform
   envelope after.
6. Retry failed calls, but only for idempotent verbs, with a bounded attempt count.
7. Trip a per-service circuit breaker after consecutive failures, reject immediately while open,
   and allow a single probe after a cooldown.
8. Apply global filters to every request and route-specific filters to the routes that declare
   them, in a deterministic order derived from each filter's declared band.
9. Turn every gateway failure into a status code and a JSON error body, and log every request
   including the failures.

### Non-functional

Route resolution is a linear scan of pre-compiled patterns; the filter chain is composed per
request because its terminal closure captures the chosen upstream. Everything on the request path
must be deterministic given the clock, which is injected rather than read inline. Filter order
must not depend on registration order across teams. Failure containment is the point of the whole
component: no single sick upstream may consume unbounded gateway resources.

### Out of scope

No real network I/O, TLS, connection pooling or HTTP parsing — upstreams are callables. No service
discovery or health checking (the registry is static), no response caching, no request
aggregation or GraphQL-style fan-out, no WebSocket or streaming proxying, no JWT verification or
OAuth flows beyond a key lookup. Thread safety of the rate limiter and breaker is discussed but
not implemented; both are single-instance state that a real deployment would move to a shared
store anyway.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Method` | HTTP verbs, and whether each one is idempotent |
| `GatewayRequest` | Inbound request: verb, path, headers, body, params, resolved client |
| `GatewayResponse` | Status, body, headers |
| `Upstream` | One backend instance |
| `ScriptedUpstream` | Test double that fails a scripted number of times, then serves |
| `LoadBalancer` | Strategy for choosing among instances |
| `RoundRobinBalancer`, `LeastCallsBalancer` | Two balancing strategies |
| `ServiceRegistry` | Named service to instances plus its balancer |
| `Route` | Compiled inbound pattern, verbs, target service, rewrite rule, filters |
| `RouteTable` | Ordered registry of routes; resolves a request to a route |
| `RouteBuilder` | Fluent builder that sorts a route's filters by declared order |
| `FilterOrder` | Named ordering bands for the filter chain |
| `Filter` | One interceptor: `(request, next) -> response` |
| `AccessLogFilter` | Outermost observation; records the original path and final status |
| `ErrorTranslationFilter` | Converts gateway errors into responses, inside the access log |
| `ApiKeyAuthFilter` | Rejects unknown keys and resolves the client id |
| `RateLimitFilter` | Per-client token bucket with an injected clock |
| `PathRewriteFilter` | Request transformation before forwarding |
| `ResponseEnvelopeFilter` | Response transformation on the way out |
| `RetryFilter` | Bounded retries, idempotent verbs only |
| `BreakerState` | Closed, open, half-open |
| `CircuitBreakerFilter` | Per-service breaker state machine |
| `FilterChain` | Folds a route's filters around the upstream call |
| `ApiGateway` | Front door: resolve, compose, dispatch, translate |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two callers: the operator wiring routes, services and filters at startup, and the request path,
which touches exactly one method.

### `RouteBuilder(pattern, service).methods(...).rewrite(template).filter(*filters).named(name).build() -> Route`
- **Guarantees** a route's filters are sorted by their declared band at `build()`, not by the order
  you passed them. You cannot sort a chain you have already folded, which is why building is a
  separate phase.
- Fluent; every step but `build` returns the builder.

### `RouteTable.add(route)` / `resolve(request) -> tuple[Route, dict[str, str]]`
- **Guarantees** first match wins, scanned in registration order. A more specific pattern must be
  registered before a more general one that would also match it.
- **Raises** `NoRouteError`.

### `ServiceRegistry.register(service, instances, balancer=None)` / `pick(service) -> Upstream`
- **Raises** `NoHealthyUpstreamError` for an unknown or empty service.
- **Guarantees** the instance choice is made **per request**, inside the chain's terminal — not
  when the chain is composed. Caching a composed chain across requests would pin every request to
  one instance, which is the subtle version of "just build it once".

### `ApiGateway.handle(request) -> GatewayResponse`
The only method on the request path, and where every guarantee that matters lives.
- **Guarantees a response, never an exception.** Every gateway failure becomes a status and a JSON
  error body: 401 for an unknown key, 429 for an exhausted quota, 404 for no route, 502 for an
  upstream failure, 503 for an open circuit.
- **Guarantees global filters run even when no route matched**, with a terminal that raises
  `NoRouteError`. A 404 that never reaches the access log is a 404 nobody finds out about. Stated
  plainly: an unmatched request therefore still spends a quota token.
- **Guarantees the access log records failures**, because error translation is a filter just inside
  the log rather than a `try`/`except` wrapped around the chain. The wrapped-around version reports
  a permanent error rate of zero.
- **Guarantees retries only for idempotent verbs.** A failed POST comes back 502 with the retry
  counter untouched. A route that wants a POST retried has to say so explicitly, because the
  correct fix is an idempotency key, not a braver gateway.
- **Guarantees at most one probe** through a half-open breaker per cooldown, and that a retry never
  retries a `CircuitOpenError` — otherwise the gateway burns its attempts against a decision it
  made itself a microsecond earlier.
- **Does not guarantee a bounded response time.** There is no timeout, so a hung upstream holds a
  gateway thread indefinitely — and because a breaker only trips on failures it hears about,
  latency failures never trip it. This is the largest hole in the contract and it is deliberate.
- **Mutates the request you hand it.** The rewrite filter changes `request.path` in place, which is
  why anything that wants the client's original path must read it before calling inward. Retries
  hand each attempt a copy, so a transformation does not compound across attempts.
- **Not atomic under concurrency.** Two threads can both spend the last token in a bucket, and two
  can both observe `HALF_OPEN` and both probe. The round-robin cursor also races, benignly. Named
  rather than locked, because knowing which of the three actually needs a lock is the point.

### Filter contract — `(request, next) -> GatewayResponse`
- Each filter declares an `order` band, and the bands are the design. Authentication is before rate
  limiting *in the enum, not in a comment*: a quota keyed on an unauthenticated identity is not a
  quota, because one attacker starves the shared anonymous bucket and every real client sees 429.
- Signal failure by **raising** a `GatewayError`; the translation filter normalises it into a
  response. Short-circuit successfully by returning without calling `next`.
- A filter may call `next` more than once — that is exactly how retry works, and it is why the
  chain is folded rather than indexed.

### Read-only views
`describe()` renders the route table — verbs, pattern, target service and filter names in weave
order — which is the artefact to read when a policy is not firing. `GatewayResponse.ok` and
`Method.idempotent` are the two derived properties callers may rely on.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — resolve the route, then do the policy inline

`dispatch` matches the path against a table, checks the API key, decrements a counter, rewrites the
path and calls the upstream. One method, top to bottom, and you can read the whole request
lifecycle in one screen.

**What breaks.** Policy is per route, not global. `/public/status` needs no key, `/orders` needs a
quota, `/legacy/*` needs a rewrite — so the one method fills with flags and every combination is a
new branch. The component whose job is to let teams add policy requires a core edit to add any.

### V2 — policies become filters folded around the call

`Filter` is `(request, next) -> response`, and `FilterChain.run` folds a route's filters into
nested closures with the upstream call as the terminal. Global filters apply everywhere,
route-specific ones where declared.

**What breaks.** Order is registration order. Put `RateLimitFilter` outside `ApiKeyAuthFilter` and
the bucket is keyed on a client nobody has identified yet — every anonymous request shares one
bucket, so one attacker starves your paying customers with 429s. Two teams registering filters from
two modules have no reliable relative order at all.

### V3 — ordering bands declared per filter

`FilterOrder` gives every filter class a band and `RouteBuilder.build()` sorts by it, so a route's
chain is identical whichever module registered what. Auth is before quota by construction, not by
comment.

**What breaks.** Containment. `RetryFilter` triples the load on an upstream that is already failing,
and it retries a POST, so a card is charged three times. Meanwhile the obvious try/except around
the whole chain means every 4xx and 5xx unwinds past `AccessLogFilter` before becoming a response —
the failures are exactly the requests missing from your log.

### V4 — fail fast, fail visibly

`Method.idempotent` gates retries where HTTP already defines the rule, so retrying a POST needs an
explicit decision (and the right fix is an idempotency key, not a braver gateway). Retry sits
*outside* `CircuitBreakerFilter` so each attempt is counted and a storm trips the breaker within one
client request — which forces the guard in `RetryFilter` not to retry `CircuitOpenError`.
`ErrorTranslationFilter` sits at band 15, just inside the log at band 10, so every rejection is
logged with its real status. Global filters run even when no route matches, with a terminal that
raises `NoRouteError`.

**What this costs.** An unmatched request still consumes a quota token — defensible, since it is
still work, but worth saying. And the breaker and bucket are single-instance state: run two
gateways and each trips independently, which is why a real deployment moves both to a shared store.

## Design patterns

**Chain of Responsibility.** `FilterChain.run` folds filters into nested closures, with the
upstream call as the terminal. Every policy — auth, quota, retry, breaker — is a link, so adding
request signing or response compression is a class and a registration. The fold, rather than an
index-driven loop, is what allows `RetryFilter` to call `next` several times.

**Strategy, twice.** `LoadBalancer` has two implementations so the "how would you do least
connections" question is answered by the code. `Filter` itself is a strategy family: the gateway
knows only the interface.

**State machine.** `CircuitBreakerFilter` is a three-state machine — closed, open, half-open —
with all transitions funnelled through `_to`, which also records a transition log. Keeping the
transitions in one method is what makes the half-open probe correct: exactly one request gets
through, and its outcome decides the next state.

**Registry.** `RouteTable` maps patterns to routes; `ServiceRegistry` maps service names to
instances. Separating them is what lets two routes target one service with different filters.

**Builder.** `RouteBuilder` collects a route's configuration fluently and sorts its filters by
declared band at `build()`. You cannot sort a chain you have already folded, which is why the
builder exists as a separate phase.

**Ordering bands as data.** `FilterOrder` is not a pattern with a Gang-of-Four name, but it is the
most important structural decision in the file: composition order is declared per filter class
rather than derived from call order, so a route's chain is identical no matter which module
registered what.

## Key decisions and trade-offs

I chose to put error translation *inside* the access log rather than outside the filter chain.
Wrapping the whole chain in a try/except at the gateway's edge is the obvious implementation and
it silently loses every 4xx and 5xx from your access log and metrics, because the exception
unwinds past the logging filter before it becomes a response. Putting an `ErrorTranslationFilter`
at band 15, just inside the log at band 10, means every rejected request is logged with its real
status — the demo asserts that all six distinct statuses appear in the log. The cost is one more
filter and the rule that filters signal failure by raising, which the chain then normalises.

I chose retry outside the circuit breaker, which is the arrangement resilience4j recommends. Each
individual attempt is recorded by the breaker, so a retry storm against a dead upstream trips it in
one client request rather than three. The consequence is that retry must explicitly *not* retry a
`CircuitOpenError` — the guard is in `RetryFilter` and without it the gateway would spin against a
breaker it just tripped. The alternative arrangement, breaker outside retry, counts a whole retry
sequence as one failure and takes three times as long to trip; I would choose it only if the
breaker's threshold were tuned in units of client requests rather than backend calls.

I chose to gate retries on verb idempotency rather than on a per-route flag. `Method.idempotent`
puts the rule where HTTP already defines it, and a route that wants to retry a POST has to say so
explicitly — which is the right friction, because the correct fix is an idempotency key, not a
braver gateway. The demo shows a failed POST returning 502 with the retry counter untouched.

I chose auth before rate limiting, and stated it in the ordering enum rather than a comment.
Quotas keyed on an unauthenticated identity are not quotas: one attacker exhausts the shared
anonymous bucket and every real client sees 429. The demo makes this concrete by showing ada
exhausted while grace is unaffected.

I chose to run global filters even when no route matched, with a terminal that raises
`NoRouteError`. A 404 that never reaches the access log is a 404 nobody finds out about, and
"clients are calling a path we removed" is exactly the signal a gateway should surface. The
trade-off is that an unmatched request still consumes a quota token, which is defensible — it is
still work — but worth stating.

I chose a static `ServiceRegistry` over health-checked discovery. That is a deliberate narrowing:
the balancing strategy interface is the seam where discovery plugs in, and adding it does not
change any filter.

## Concurrency and failure modes

A real gateway serves every request on a different thread, and this file has three pieces of
shared mutable state that would race. `RateLimitFilter._buckets` does read-modify-write on a
per-client tuple with no lock, so under concurrency two threads can both observe one remaining
token and both spend it — the bucket admits more than its capacity. `CircuitBreakerFilter` has a
worse version: two threads can both see `HALF_OPEN` and both send a probe, which defeats the
entire purpose of half-open. `RoundRobinBalancer._cursor` races benignly — the worst outcome is a
slightly uneven distribution. The correct fixes are a lock per bucket (or an atomic
compare-and-swap on the token count), a single-permit gate on the half-open state, and nothing at
all for the cursor. I have left them unlocked and named them rather than sprinkling locks,
because the version of this answer that matters in an interview is knowing which of the three
actually needs one.

The deeper point is that in a multi-instance deployment none of this state is shared anyway: ten
gateway pods mean ten independent token buckets and ten independent breakers, so the effective
rate limit is ten times what you configured. That is why production rate limiting lives in Redis
and why breakers are usually deliberately kept local — a local breaker fails independently, which
is what you want, whereas a distributed one is a shared point of failure.

Failure modes the design handles: an upstream that throws becomes a 502, retried if the verb
allows; repeated failures trip the breaker to 503 and stop consuming upstream capacity; after a
cooldown exactly one probe is allowed and its failure re-opens the breaker without a thundering
herd; an unknown key is 401 before any upstream work; an exhausted quota is 429; an unmatched path
is 404 and is still logged.

What still breaks. There is no timeout, so a hung upstream holds a gateway thread forever — which
is the single most important thing missing, because a breaker only trips on failures it hears
about. `RetryFilter` copies the request per attempt so a transformation filter's mutation does not
compound, but there is no jitter in the backoff, so N clients retry in lockstep. The breaker
counts consecutive failures rather than a failure rate over a window, so a service at 40 percent
error rate never trips. And `request.path` is mutated in place by the rewrite filter, which is why
the access log has to read it before calling inward.

## Expectations by level

Target level: **Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The retry filter meeting the circuit breaker it just tripped. With retry
> outside the breaker each attempt is counted, so the breaker opens mid-retry — which means retry
> must explicitly re-raise `CircuitOpenError` instead of treating it as one more transient failure.
> Then after the cooldown, exactly one probe may pass, not all of them.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Requests match a route and forward to a named upstream; auth and quota exist as separate objects
  rather than lines inside the dispatcher.
- Filters are objects with one method, not a sequence of `if`s on the request path.

### Senior — expected
- The filter chain is folded rather than indexed, so retry can call `next` several times.
- Filter order is a declared band per filter class, and authentication comes before rate limiting
  for a reason the candidate can state.
- Error translation is a filter *inside* the access log, so every 4xx and 5xx is logged with its
  real status.
- The breaker has a genuine half-open state admitting exactly one probe, whose outcome decides
  whether it closes or re-opens.

### Staff — differentiators
- Chooses retry-outside-breaker or breaker-outside-retry deliberately, and says what each
  arrangement counts as one failure.
- Names the missing timeout as the most important gap and explains why: a breaker only trips on
  failures it hears about, and the common real failure is latency, not errors.
- Points out that ten gateway pods mean ten token buckets and ten breakers — wrong for quotas,
  which belong in a shared store, and deliberately right for breakers, which should fail
  independently.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Rate limiting before authentication. It looks harmless and it means your quotas are keyed on
nothing.

Retrying every verb. The gateway is the one place where a retry is invisible to the client, which
makes duplicate POSTs the gateway's fault and nobody else's.

Catching exceptions outside the filter chain, so the access log and the metrics only ever see
successes. Then someone asks what your error rate is and the honest answer is zero.

A breaker that has no half-open state: it either stays open forever or slams the full load back
onto a service that has had five seconds to recover. The single-probe transition is the entire
value of the pattern.

Retrying an open circuit. Without the explicit re-raise, the retry filter treats "I refuse to call
this" as a transient error and burns its attempts against a decision it already made.

Logging the rewritten path. The access log exists to tell you what clients asked for; after the
rewrite filter runs, `request.path` is an internal URL nobody outside recognises.

Putting business logic in the gateway. Every "just this one transformation" makes the gateway a
deployment bottleneck shared by every team. Filters should be policy, not product behaviour.

Building the filter chain once and reusing it across requests, which is fine — until the terminal
closure needs to capture a per-request load balancer decision, at which point the cached chain
pins every request to one instance.

## Follow-up questions

1. **Where do timeouts go?** A `TimeoutFilter` just outside the breaker, so a slow call becomes a
   failure the breaker can count. Without it a breaker never trips on the most common real
   failure, which is latency rather than errors.
2. **How would you make rate limiting correct across instances?** Move the bucket to Redis with an
   atomic Lua script, or shard clients to instances consistently so each bucket has one owner.
   Local buckets with the limit divided by instance count is the cheap approximation and it
   misbehaves when instances scale.
3. **How would you add response caching?** A filter at a band outside the breaker and retry, keyed
   on method plus path plus a varying header set, short-circuiting by returning. Because it owns
   the call to `next`, a hit costs nothing downstream — the same mechanism the cache filter uses in
   the middleware pipeline problem.
4. **How does service discovery slot in?** `ServiceRegistry.pick` becomes a call into a discovery
   client, and instances gain a health field the balancer filters on. No filter changes, which is
   the test of whether the seam is in the right place.
5. **How would you support canary routing — 5 percent to v2?** A weighted balancer, or a route
   predicate on a header set by an upstream experiment filter. The balancer is the cheaper place
   because it needs no per-route configuration.
6. **What changes for a fan-out endpoint that aggregates three services?** The terminal stops being
   "call one upstream" and becomes a composite that calls several and merges. Filters do not
   notice, which is the argument for keeping the terminal behind a closure.
7. **How do you propagate tracing context?** The rewrite filter already injects `X-Forwarded-By`;
   trace propagation is the same idea with `traceparent`, generated at the gateway if absent. The
   gateway is the natural trace root because it is the first thing that sees the request.
8. **What is the failure mode if the gateway itself is down?** Everything is. That is the honest
   cost of the pattern, and it is why gateways are deployed as many small stateless instances
   behind a dumb L4 load balancer, and why the breaker state is deliberately per-instance.

## Complexity

Route resolution is O(R) `fullmatch` calls for R routes, each O(len(path)); a segment trie makes it
O(len(path)) and is worth it above a few hundred routes. Filter chain composition is O(F) closures
per request plus O(F log F) for the merge sort of global and route filters — that sort could be
precomputed per route at build time and is the first optimisation I would make. Rate limiting is
O(1) per request with O(clients) memory, which is unbounded and needs an LRU or a TTL in
production. Breaker checks are O(1). A retried request costs up to `attempts` times the downstream
work, which is exactly why the attempt count is bounded and why the breaker exists.

## Run it

```bash
python3 problems/api-gateway/solution.py
```

The demo wires three routes over four upstream instances and walks a request through the full
chain: matched, authenticated, quota-checked, path-rewritten, load-balanced, and enveloped. It
then shows each policy doing its job — round robin across instances, a bad key rejected before any
upstream is touched, one client's quota exhausted while another's is untouched and then refilled by
advancing an injected clock, a flaky upstream rescued by two retries, and a POST refused a retry.
It finishes with the circuit breaker tripping mid-retry, rejecting the next call in 503 without
touching the upstream, and allowing exactly one probe after the cooldown before re-opening — and
prints an access log proving all six status codes were observed, failures included.
