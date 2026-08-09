"""API gateway: route matching to upstreams, with auth, rate limiting, transformation,
retries and circuit breaking composed as an ordered filter chain.

The central abstraction is the Filter — a per-route, ordered interceptor over
(GatewayRequest -> GatewayResponse) — plus a RouteTable that maps an inbound path and method
to an upstream service and its filter list.
Patterns: Chain of Responsibility (FilterChain), Strategy (LoadBalancer, Filter), State
machine (CircuitBreaker), Registry (RouteTable, ServiceRegistry), Builder (RouteBuilder).
"""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterator, Mapping, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class GatewayError(Exception):
    """Base for gateway-side failures, all of which become an HTTP status."""

    status = 500


class NoRouteError(GatewayError):
    status = 404


class NoHealthyUpstreamError(GatewayError):
    status = 503


class UpstreamError(GatewayError):
    """The upstream itself failed. Retryable if the verb is idempotent."""

    status = 502


class CircuitOpenError(GatewayError):
    status = 503


class RateLimitExceededError(GatewayError):
    status = 429


class UnauthorizedError(GatewayError):
    status = 401


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


class Method(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"

    @property
    def idempotent(self) -> bool:
        """Only idempotent verbs may be retried. Retrying a POST duplicates orders."""
        return self in (Method.GET, Method.PUT, Method.DELETE)


@dataclass(slots=True)
class GatewayRequest:
    """Mutable on the way in: transformation filters rewrite path and headers."""

    method: Method
    path: str
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None
    params: dict[str, str] = field(default_factory=dict)
    client_id: str = "anonymous"

    def copy(self) -> "GatewayRequest":
        return GatewayRequest(self.method, self.path, dict(self.headers), self.body,
                              dict(self.params), self.client_id)


@dataclass(slots=True)
class GatewayResponse:
    status: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400


# ---------------------------------------------------------------------------
# Upstreams and load balancing
# ---------------------------------------------------------------------------


class Upstream(ABC):
    """One backend instance. In production this is an HTTP client; here it is a callable
    so the demo can script failures deterministically."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.calls = 0

    @abstractmethod
    def handle(self, request: GatewayRequest) -> GatewayResponse: ...


class ScriptedUpstream(Upstream):
    """Fails its first `fail_times` calls, then serves. No randomness, no sleeps."""

    def __init__(self, name: str, fail_times: int = 0,
                 responder: Callable[[GatewayRequest], Any] | None = None) -> None:
        super().__init__(name)
        self.fail_times = fail_times
        self._responder = responder or (lambda r: {"served_by": name, "path": r.path})

    def handle(self, request: GatewayRequest) -> GatewayResponse:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise UpstreamError(f"{self.name} unavailable (call {self.calls})")
        return GatewayResponse(200, self._responder(request), {"X-Upstream": self.name})


class LoadBalancer(ABC):
    """Strategy for picking among healthy instances."""

    @abstractmethod
    def pick(self, instances: Sequence[Upstream]) -> Upstream: ...


class RoundRobinBalancer(LoadBalancer):
    def __init__(self) -> None:
        self._cursor = 0

    def pick(self, instances: Sequence[Upstream]) -> Upstream:
        if not instances:
            raise NoHealthyUpstreamError("no instances")
        chosen = instances[self._cursor % len(instances)]
        self._cursor += 1
        return chosen


class LeastCallsBalancer(LoadBalancer):
    """Second implementation, so 'how would you add least-connections' is already answered."""

    def pick(self, instances: Sequence[Upstream]) -> Upstream:
        if not instances:
            raise NoHealthyUpstreamError("no instances")
        return min(instances, key=lambda u: u.calls)


class ServiceRegistry:
    """Named service -> instances + balancing strategy."""

    def __init__(self) -> None:
        self._services: dict[str, tuple[list[Upstream], LoadBalancer]] = {}

    def register(self, service: str, instances: Sequence[Upstream],
                 balancer: LoadBalancer | None = None) -> None:
        self._services[service] = (list(instances), balancer or RoundRobinBalancer())

    def pick(self, service: str) -> Upstream:
        try:
            instances, balancer = self._services[service]
        except KeyError as exc:
            raise NoHealthyUpstreamError(service) from exc
        return balancer.pick(instances)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

_PARAM = re.compile(r"\{(\w+)\}")


@dataclass(frozen=True, slots=True)
class Route:
    """Inbound pattern -> upstream service, with a rewrite rule and its own filters."""

    pattern: str
    regex: re.Pattern[str]
    methods: frozenset[Method]
    service: str
    rewrite: str | None
    filters: tuple["Filter", ...]
    name: str

    def match(self, path: str) -> dict[str, str] | None:
        m = self.regex.fullmatch(path)
        return m.groupdict() if m else None


class RouteTable:
    """Registry of routes, scanned in registration order. First match wins, so more
    specific routes must be registered first — stated here so nobody has to guess."""

    def __init__(self) -> None:
        self._routes: list[Route] = []

    def add(self, route: Route) -> None:
        self._routes.append(route)

    def __iter__(self) -> Iterator[Route]:
        return iter(self._routes)

    def resolve(self, request: GatewayRequest) -> tuple[Route, dict[str, str]]:
        for route in self._routes:
            params = route.match(request.path)
            if params is not None and request.method in route.methods:
                return route, params
        raise NoRouteError(f"{request.method.value} {request.path}")


class RouteBuilder:
    """Fluent builder. Filters are ordered by their declared `order`, so a route's chain is
    deterministic no matter what sequence the calls were made in."""

    def __init__(self, pattern: str, service: str) -> None:
        self._pattern = pattern
        self._service = service
        self._methods: set[Method] = {Method.GET}
        self._rewrite: str | None = None
        self._filters: list[Filter] = []
        self._name = f"{service}:{pattern}"

    def methods(self, *methods: Method) -> "RouteBuilder":
        self._methods = set(methods)
        return self

    def rewrite(self, template: str) -> "RouteBuilder":
        self._rewrite = template
        return self

    def filter(self, *filters: "Filter") -> "RouteBuilder":
        self._filters.extend(filters)
        return self

    def named(self, name: str) -> "RouteBuilder":
        self._name = name
        return self

    @staticmethod
    def compile(pattern: str) -> re.Pattern[str]:
        pos, parts = 0, []
        for m in _PARAM.finditer(pattern):
            parts.append(re.escape(pattern[pos : m.start()]))
            parts.append(f"(?P<{m.group(1)}>[^/]+)")
            pos = m.end()
        parts.append(re.escape(pattern[pos:]))
        return re.compile("".join(parts))

    def build(self) -> Route:
        ordered = tuple(sorted(self._filters, key=lambda f: f.order))
        return Route(self._pattern, self.compile(self._pattern), frozenset(self._methods),
                     self._service, self._rewrite, ordered, self._name)


# ---------------------------------------------------------------------------
# Filters (Chain of Responsibility)
# ---------------------------------------------------------------------------


class FilterOrder:
    """Ordering bands. Auth before rate limit means an unauthenticated flood does not eat
    a tenant's quota; both before transform means we never pay to rewrite a rejected call."""

    OBSERVE = 10
    TRANSLATE_ERRORS = 15
    AUTHENTICATE = 20
    RATE_LIMIT = 30
    TRANSFORM_REQUEST = 40
    RETRY = 50
    CIRCUIT_BREAK = 60
    TRANSFORM_RESPONSE = 70


class Filter(ABC):
    """One link. Same shape as the middleware pipeline problem, but here the terminal is
    always 'call the upstream' and filters are attached per route rather than globally."""

    order: int = FilterOrder.OBSERVE
    name: str = "filter"

    @abstractmethod
    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse: ...

    def __repr__(self) -> str:
        return f"{self.name}({self.order})"


class AccessLogFilter(Filter):
    """Outermost, and it reads the path *before* calling inward — a rewrite filter further
    in mutates `request.path`, and an access log that reports internal paths is useless."""

    order, name = FilterOrder.OBSERVE, "access-log"

    def __init__(self) -> None:
        self.entries: list[str] = []

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        line = f"{request.method.value} {request.path}"
        response = nxt(request)
        self.entries.append(f"{line} -> {response.status}")
        return response


class ErrorTranslationFilter(Filter):
    """Converts every GatewayError into a response. It sits just inside the access log so
    that rejected requests are still logged with their real status — putting error
    translation outside the chain is the classic way to lose every 4xx from your metrics."""

    order, name = FilterOrder.TRANSLATE_ERRORS, "errors"

    def __init__(self) -> None:
        self.translated: list[str] = []

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        try:
            return nxt(request)
        except GatewayError as exc:
            self.translated.append(f"{type(exc).__name__}: {exc}")
            return GatewayResponse(exc.status,
                                   {"error": str(exc), "type": type(exc).__name__})


class ApiKeyAuthFilter(Filter):
    order, name = FilterOrder.AUTHENTICATE, "auth"

    def __init__(self, keys: Mapping[str, str]) -> None:
        self._keys = dict(keys)  # api key -> client id

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        client = self._keys.get(request.headers.get("X-Api-Key", ""))
        if client is None:
            raise UnauthorizedError("missing or invalid API key")
        request.client_id = client  # downstream filters key their quotas off this
        return nxt(request)


class RateLimitFilter(Filter):
    """Per-client token bucket with an injected clock. Buckets are per client id, which is
    why auth must run first — otherwise every anonymous caller shares one bucket."""

    order, name = FilterOrder.RATE_LIMIT, "rate-limit"

    def __init__(self, capacity: int, refill_per_second: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._capacity = float(capacity)
        self._refill = refill_per_second
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        now = self._clock()
        tokens, last = self._buckets.get(request.client_id, (self._capacity, now))
        tokens = min(self._capacity, tokens + (now - last) * self._refill)
        if tokens < 1:
            self._buckets[request.client_id] = (tokens, now)
            raise RateLimitExceededError(f"quota exhausted for {request.client_id}")
        self._buckets[request.client_id] = (tokens - 1, now)
        return nxt(request)


class PathRewriteFilter(Filter):
    """Request transformation: `/api/v1/users/{uid}` in, `/internal/users/{uid}` out.
    Keeps the public contract stable while the upstream's URLs move."""

    order, name = FilterOrder.TRANSFORM_REQUEST, "rewrite"

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        template = request.params.get("__rewrite__")
        if template:
            request.path = template.format(**request.params)
        request.headers["X-Forwarded-By"] = "gateway"
        return nxt(request)


class ResponseEnvelopeFilter(Filter):
    """Response transformation: uniform envelope so clients see one shape from N services."""

    order, name = FilterOrder.TRANSFORM_RESPONSE, "envelope"

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        response = nxt(request)
        response.body = {"data": response.body, "route": request.path}
        return response


class RetryFilter(Filter):
    """Retries only idempotent verbs. Backoff uses an injected sleeper so the demo is fast
    and deterministic; in production this would be exponential with jitter."""

    order, name = FilterOrder.RETRY, "retry"

    def __init__(self, attempts: int = 3, sleeper: Callable[[float], None] = time.sleep) -> None:
        self._attempts = attempts
        self._sleep = sleeper
        self.retries = 0

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        if not request.method.idempotent:
            return nxt(request)
        last: GatewayError | None = None
        for attempt in range(1, self._attempts + 1):
            try:
                return nxt(request.copy())  # fresh copy: a filter inside may have mutated it
            except CircuitOpenError:
                raise  # an open circuit is a decision, not a transient failure
            except UpstreamError as exc:
                last = exc
                if attempt < self._attempts:
                    self.retries += 1
                    self._sleep(0.001 * attempt)
        raise last  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Circuit breaker (state machine)
# ---------------------------------------------------------------------------


class BreakerState(Enum):
    CLOSED = "closed"      # traffic flows, failures counted
    OPEN = "open"          # traffic rejected immediately
    HALF_OPEN = "half"     # one probe allowed through


class CircuitBreakerFilter(Filter):
    """Per-service breaker. Trips after `threshold` consecutive failures, rejects for
    `cooldown` seconds, then lets exactly one probe through: success closes it, failure
    re-opens it.

    It sits *inside* the retry filter (order 60 vs 50), which is the arrangement
    resilience4j recommends: every individual attempt is recorded, so a retry storm trips
    the breaker quickly instead of counting as one failure. The corollary is that retry
    must not treat an open circuit as a transient error — see the explicit re-raise in
    RetryFilter, without which the gateway would spin against a breaker it just tripped."""

    order, name = FilterOrder.CIRCUIT_BREAK, "circuit"

    def __init__(self, threshold: int = 3, cooldown: float = 5.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._threshold = threshold
        self._cooldown = cooldown
        self._clock = clock
        self.state = BreakerState.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self.transitions: list[str] = []

    def _to(self, state: BreakerState) -> None:
        if state is not self.state:
            self.transitions.append(f"{self.state.value}->{state.value}")
            self.state = state

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        if self.state is BreakerState.OPEN:
            if self._clock() - self._opened_at < self._cooldown:
                raise CircuitOpenError(f"circuit open for {request.path}")
            self._to(BreakerState.HALF_OPEN)
        try:
            response = nxt(request)
        except UpstreamError:
            self._failures += 1
            if self.state is BreakerState.HALF_OPEN or self._failures >= self._threshold:
                self._opened_at = self._clock()
                self._to(BreakerState.OPEN)
            raise
        self._failures = 0
        self._to(BreakerState.CLOSED)
        return response


# ---------------------------------------------------------------------------
# The gateway
# ---------------------------------------------------------------------------


class FilterChain:
    """Folds a route's filters around the upstream call. Built per request because the
    terminal closure captures the resolved upstream, which differs per request."""

    def __init__(self, filters: Sequence[Filter],
                 terminal: Callable[[GatewayRequest], GatewayResponse]) -> None:
        self._filters = list(filters)
        self._terminal = terminal

    def run(self, request: GatewayRequest) -> GatewayResponse:
        chain = self._terminal
        for f in reversed(self._filters):
            chain = self._link(f, chain)
        return chain(request)

    @staticmethod
    def _link(f: Filter, nxt: Callable[[GatewayRequest], GatewayResponse],
              ) -> Callable[[GatewayRequest], GatewayResponse]:
        return lambda request: f.apply(request, nxt)


class ApiGateway:
    """Front door. One reason to change: how a request is matched and dispatched. Policy
    lives in filters, upstream selection in the registry, matching in the route table."""

    def __init__(self, routes: RouteTable, registry: ServiceRegistry,
                 globals_: Sequence[Filter] = ()) -> None:
        self._routes = routes
        self._registry = registry
        self._globals = list(globals_)

    def handle(self, request: GatewayRequest) -> GatewayResponse:
        try:
            route, params = self._routes.resolve(request)
        except NoRouteError as exc:
            # Global filters still run for an unmatched path: a 404 that never reaches the
            # access log is a 404 nobody finds out about.
            return self._run(sorted(self._globals, key=lambda f: f.order),
                             self._raise(exc), request)
        request.params.update(params)
        if route.rewrite:
            request.params["__rewrite__"] = route.rewrite
        filters = sorted([*self._globals, *route.filters], key=lambda f: f.order)
        return self._run(filters, self._forward(route), request)

    def _run(self, filters: Sequence[Filter],
             terminal: Callable[[GatewayRequest], GatewayResponse],
             request: GatewayRequest) -> GatewayResponse:
        try:
            return FilterChain(filters, terminal).run(request)
        except GatewayError as exc:  # only reachable if nobody installed an error filter
            return self._error(exc)

    @staticmethod
    def _raise(exc: GatewayError) -> Callable[[GatewayRequest], GatewayResponse]:
        def terminal(request: GatewayRequest) -> GatewayResponse:
            raise exc

        return terminal

    def _forward(self, route: Route) -> Callable[[GatewayRequest], GatewayResponse]:
        def call(request: GatewayRequest) -> GatewayResponse:
            upstream = self._registry.pick(route.service)
            return upstream.handle(request)

        return call

    @staticmethod
    def _error(exc: GatewayError) -> GatewayResponse:
        return GatewayResponse(exc.status, {"error": str(exc), "type": type(exc).__name__})

    def describe(self) -> list[str]:
        return [f"{r.name}: {sorted(m.value for m in r.methods)} {r.pattern} -> {r.service} "
                f"{[f.name for f in r.filters]}" for r in self._routes]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def build_gateway(clock: FakeClock) -> tuple[ApiGateway, dict[str, Any]]:
    users_a = ScriptedUpstream("users-1")
    users_b = ScriptedUpstream("users-2")
    orders = ScriptedUpstream("orders-1", fail_times=2)
    payments = ScriptedUpstream("payments-1", fail_times=99)  # permanently sick

    registry = ServiceRegistry()
    registry.register("users", [users_a, users_b], RoundRobinBalancer())
    registry.register("orders", [orders], LeastCallsBalancer())
    registry.register("payments", [payments])

    access_log = AccessLogFilter()
    auth = ApiKeyAuthFilter({"key-ada": "ada", "key-grace": "grace"})
    limiter = RateLimitFilter(capacity=3, refill_per_second=1.0, clock=clock)
    retry = RetryFilter(attempts=3, sleeper=lambda _: None)
    breaker = CircuitBreakerFilter(threshold=2, cooldown=5.0, clock=clock)

    table = RouteTable()
    table.add(RouteBuilder("/api/users/{uid}", "users")
              .named("users-read")
              .rewrite("/internal/users/{uid}")
              .filter(PathRewriteFilter(), ResponseEnvelopeFilter(), retry)
              .build())
    table.add(RouteBuilder("/api/orders", "orders")
              .named("orders-list")
              .filter(retry, ResponseEnvelopeFilter())
              .build())
    table.add(RouteBuilder("/api/payments", "payments")
              .named("payments-charge")
              .methods(Method.GET, Method.POST)
              .filter(retry, breaker)
              .build())
    errors = ErrorTranslationFilter()
    gateway = ApiGateway(table, registry, globals_=[access_log, errors, auth, limiter])
    parts = {"log": access_log, "limiter": limiter, "retry": retry, "breaker": breaker,
             "users_a": users_a, "users_b": users_b, "orders": orders, "errors": errors}
    return gateway, parts


def get(path: str, key: str = "key-ada", method: Method = Method.GET) -> GatewayRequest:
    return GatewayRequest(method, path, {"X-Api-Key": key})


def demo() -> None:
    clock = FakeClock()
    gateway, parts = build_gateway(clock)

    print("== route table ==")
    for line in gateway.describe():
        print(f"  {line}")

    print("\n== happy path: match, auth, rewrite, forward, envelope ==")
    response = gateway.handle(get("/api/users/42"))
    assert response.status == 200, response
    assert response.body["data"]["path"] == "/internal/users/42", response.body
    print(f"  {response.status} {response.body}")
    print(f"  upstream saw the rewritten path, client saw {response.body['route']!r}")

    print("\n== load balancing across instances ==")
    served = [gateway.handle(get("/api/users/1")).body["data"]["served_by"] for _ in range(2)]
    assert served == ["users-2", "users-1"], served
    print(f"  round robin: {served}")

    print("\n== auth rejects before anything expensive runs ==")
    before = parts["users_a"].calls + parts["users_b"].calls
    response = gateway.handle(get("/api/users/1", key="bogus"))
    assert response.status == 401, response
    assert parts["users_a"].calls + parts["users_b"].calls == before
    print(f"  {response.status} {response.body['error']} (upstream never called)")

    print("\n== rate limit is per client, so auth must run first ==")
    limited = gateway.handle(get("/api/users/1"))
    assert limited.status == 429, limited
    print(f"  ada's 4th call in the same instant: {limited.status} {limited.body['error']}")
    other = gateway.handle(get("/api/users/1", key="key-grace"))
    assert other.status == 200, other
    print(f"  grace has her own bucket: {other.status}")
    clock.advance(3.0)
    assert gateway.handle(get("/api/users/1")).status == 200
    print("  after 3s of refill ada is allowed again")

    print("\n== retry rescues a flaky upstream ==")
    response = gateway.handle(get("/api/orders"))
    assert response.status == 200 and parts["orders"].calls == 3, parts["orders"].calls
    print(f"  {response.status} after {parts['retry'].retries} retries "
          f"({parts['orders'].calls} upstream calls)")

    print("\n== retry refuses to replay a non-idempotent verb ==")
    clock.advance(10.0)
    before = parts["retry"].retries
    response = gateway.handle(get("/api/payments", method=Method.POST))
    assert response.status == 502, response
    assert parts["retry"].retries == before, "POST must not be retried"
    print(f"  POST /api/payments -> {response.status}, retries still {parts['retry'].retries}")

    print("\n== circuit breaker trips, rejects, then probes ==")
    clock.advance(10.0)
    response = gateway.handle(get("/api/payments"))  # GET is retried; each attempt counts
    assert response.status == 503 and response.body["type"] == "CircuitOpenError", response
    assert parts["breaker"].state is BreakerState.OPEN, parts["breaker"].state
    print(f"  the retry loop tripped it mid-flight: state={parts['breaker'].state.value} "
          f"transitions={parts['breaker'].transitions}")
    print("  retry re-raised CircuitOpenError instead of spinning against a dead upstream")
    response = gateway.handle(get("/api/payments"))
    assert response.status == 503 and response.body["type"] == "CircuitOpenError"
    print(f"  next call fails fast: {response.status} {response.body['error']}")
    clock.advance(6.0)  # past the cooldown
    response = gateway.handle(get("/api/payments"))
    assert parts["breaker"].transitions[-1] == "half->open", parts["breaker"].transitions
    print(f"  after cooldown one probe went through and re-opened: "
          f"{parts['breaker'].transitions[-2:]}")

    print("\n== unknown route ==")
    response = gateway.handle(get("/api/nope"))
    assert response.status == 404, response
    print(f"  {response.status} {response.body['error']}")

    print("\n== access log (global filter saw every request, successes and failures) ==")
    for line in parts["log"].entries[-5:]:
        print(f"  {line}")
    assert len(parts["log"].entries) == 13, len(parts["log"].entries)
    statuses = sorted({int(e.rsplit(" ", 1)[1]) for e in parts["log"].entries})
    assert statuses == [200, 401, 404, 429, 502, 503], statuses
    print(f"  {len(parts['log'].entries)} requests logged, statuses seen: {statuses}")
    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
