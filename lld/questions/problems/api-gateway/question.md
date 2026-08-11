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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
