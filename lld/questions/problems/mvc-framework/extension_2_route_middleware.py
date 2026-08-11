"""Extension 2 (Senior) — Per-route middleware, with a route-scoped token-bucket rate limiter.

The global chain wraps everything; a route-local chain wraps only the handler for one route.
`/reports` gets a 2-request bucket refilling at 1/s; `/health` is untouched and stays free.

The whole difficulty is *where* the route-local fold goes, because the solution deliberately puts
exception translation inside the middleware chain (`_guarded_dispatch`) rather than around it. That
one decision splits middleware into two populations with different failure semantics:

  global chain   -> outside `_guarded_dispatch`. Raising is a framework bug: the outer
                    `except FrameworkError` in `handle` turns even an `HttpError(418)` into a 500.
  route chain    -> inside `_guarded_dispatch`, and *after* `resolve` (you cannot know which
                    route's middleware to run until the route is known). Raising `HttpError(429)`
                    is therefore translated normally, and the global access log still records the
                    429 on the way out.

So a route middleware may abort by raising, and a global one must abort by returning. The demo
asserts both halves of that asymmetry, because getting it backwards is silent: you find out when
your rate limiter starts emitting 500s.

The other consequence worth noticing: routing failures happen before the route chain exists, so a
404 runs every global link and zero route links. Asserted below.

Client contract delta: `Route` gains an optional middleware list, attached via a side table so the
frozen `Route` dataclass is untouched. Ordering guarantee extended to: global middleware are
outermost in registration order, then route middleware in attachment order, then the handler. New
guarantee: a route middleware raising `HttpError` is translated like a handler's; the existing
"a `FrameworkError` out of *global* middleware is a 500" clause is unchanged and now explicitly
does not apply to route-local links.

    python3 problems/mvc-framework/extension_2_route_middleware.py
"""
from __future__ import annotations

import json
from typing import Any, Callable, Sequence

from solution import (
    AccessLogMiddleware,
    AdapterRegistry,
    FrontController,
    HttpError,
    JsonViewResolver,
    Method,
    Middleware,
    PlainTextViewResolver,
    Request,
    Response,
    Route,
    Router,
    ViewResolverChain,
    request_id_middleware,
)


class FakeClock:
    """Injected clock: the bucket refills because we say so, not because the test slept."""

    def __init__(self, t: float = 0.0) -> None:
        self._t = t

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class RouteMiddlewareTable:
    """Side table keyed by `Route`.

    `Route` is a frozen, slotted dataclass — you cannot bolt a `middleware` field onto it without
    editing `solution.py`. Keying a dict by the route object the registry already handed back keeps
    the core untouched and keeps attachment next to registration:

        table.attach(router.add("/reports", reports), limiter)
    """

    def __init__(self) -> None:
        self._table: dict[Route, tuple[Middleware, ...]] = {}

    def attach(self, route: Route, *middleware: Middleware) -> Route:
        self._table[route] = self._table.get(route, ()) + middleware
        return route

    def for_route(self, route: Route) -> tuple[Middleware, ...]:
        return self._table.get(route, ())


class RoutedController(FrontController):
    """Subclasses `FrontController` to override exactly one private method, `_dispatch`.

    It has to be a subclass: the route-local chain must be folded *between* `_guarded_dispatch`
    and the handler, and that seam is inside `_dispatch`. Everything else — the global fold, the
    translation table, the view chain — is inherited untouched.
    """

    def __init__(
        self,
        router: Router,
        views: ViewResolverChain,
        adapters: AdapterRegistry | None = None,
        middleware: Sequence[Middleware] = (),
        route_middleware: RouteMiddlewareTable | None = None,
    ) -> None:
        super().__init__(router, views, adapters, middleware)
        self._route_middleware = route_middleware or RouteMiddlewareTable()

    def _dispatch(self, request: Request) -> Response:
        route, params = self._router.resolve(request.method, request.path)

        def terminal(req: Request) -> Response:
            return self._views.resolve(self._adapters.invoke(route.handler, req))

        chain: Callable[[Request], Response] = terminal
        for mw in reversed(self._route_middleware.for_route(route)):
            chain = self._link(mw, chain)
        return chain(request.with_params(params))


class RateLimitMiddleware:
    """Token bucket, one instance per route — attaching the same instance to two routes would
    share the budget, which is a policy decision, not an accident of the design."""

    def __init__(self, capacity: int, refill_per_second: float, now: Callable[[], float]) -> None:
        self._capacity = float(capacity)
        self._rate = refill_per_second
        self._now = now
        self._tokens = float(capacity)
        self._last = now()

    def _take(self) -> bool:
        t = self._now()
        self._tokens = min(self._capacity, self._tokens + (t - self._last) * self._rate)
        self._last = t
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True

    def __call__(self, request: Request, nxt: Callable[[Request], Response]) -> Response:
        if not self._take():
            # Raising is correct *here* and wrong in a global link. See the module docstring.
            raise HttpError(429, f"rate limit exceeded for {request.path}")
        response = nxt(request)
        response.headers["X-RateLimit-Remaining"] = str(int(self._tokens))
        return response


class Recorder:
    """Emits ->label on the way in and <-label on the way out, so ordering is assertable."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def link(self, label: str) -> Middleware:
        def middleware(request: Request, nxt: Callable[[Request], Response]) -> Response:
            self.events.append(f"->{label}")
            response = nxt(request)
            self.events.append(f"<-{label}")
            return response

        return middleware

    def drain(self) -> list[str]:
        events, self.events = self.events, []
        return events


def build_app(clock: FakeClock) -> tuple[RoutedController, AccessLogMiddleware, Recorder]:
    router = Router()
    table = RouteMiddlewareTable()
    recorder = Recorder()

    def reports(request: Request) -> dict[str, Any]:
        return {"rows": 42}

    def health(request: Request) -> str:
        return "ok"

    table.attach(
        router.add("/reports", reports),
        recorder.link("route"),
        RateLimitMiddleware(capacity=2, refill_per_second=1.0, now=clock.now),
    )
    router.add("/health", health)  # no route middleware at all

    views = ViewResolverChain([JsonViewResolver(), PlainTextViewResolver()])
    access_log = AccessLogMiddleware()
    app = RoutedController(
        router,
        views,
        middleware=[request_id_middleware, access_log, recorder.link("global")],
        route_middleware=table,
    )
    return app, access_log, recorder


def main() -> None:
    clock = FakeClock()
    app, access_log, recorder = build_app(clock)

    print("== nesting order: global outermost, route inner, handler last ==")
    r = app.handle(Request(Method.GET, "/reports"))
    assert r.status == 200 and json.loads(r.text()) == {"rows": 42}, r
    assert recorder.drain() == ["->global", "->route", "<-route", "<-global"]
    assert r.headers["X-RateLimit-Remaining"] == "1", r.headers
    print(f"GET /reports -> {r.status} remaining={r.headers['X-RateLimit-Remaining']}")

    r = app.handle(Request(Method.GET, "/reports"))
    assert r.headers["X-RateLimit-Remaining"] == "0", r.headers
    recorder.drain()
    print(f"GET /reports -> {r.status} remaining={r.headers['X-RateLimit-Remaining']}")

    print("\n== the bucket empties, and the 429 is a translated Response, not an exception ==")
    r = app.handle(Request(Method.GET, "/reports"))
    assert r.status == 429, r
    assert json.loads(r.text()) == {"error": "rate limit exceeded for /reports"}, r.text()
    # The route link never completed, but every global link still ran its post-processing:
    # translation happens between the two chains.
    assert recorder.drain() == ["->global", "->route", "<-global"]
    assert "X-Request-Id" in r.headers, r.headers
    assert "X-RateLimit-Remaining" not in r.headers, r.headers
    print(f"GET /reports -> {r.status} {r.text()} (outer stamped {r.headers['X-Request-Id']})")

    print("\n== the limit is route-scoped, and it refills on the injected clock ==")
    r = app.handle(Request(Method.GET, "/health"))
    assert r.status == 200 and r.text() == "ok", r
    assert recorder.drain() == ["->global", "<-global"], "no route chain on an unattached route"
    print(f"GET /health -> {r.status} {r.text()!r} (unaffected by /reports' bucket)")

    clock.advance(1.0)
    r = app.handle(Request(Method.GET, "/reports"))
    assert r.status == 200, r
    assert r.headers["X-RateLimit-Remaining"] == "0", r.headers
    recorder.drain()
    print(f"clock +1.0s, GET /reports -> {r.status} (one token refilled)")

    clock.advance(9.0)  # ten seconds' worth of refill into a two-token bucket
    r = app.handle(Request(Method.GET, "/reports"))
    assert r.headers["X-RateLimit-Remaining"] == "1", "bucket must cap at capacity, not accumulate"
    recorder.drain()
    print(f"clock +9.0s, GET /reports -> {r.status} remaining=1 (capped at capacity)")

    print("\n== routing failures precede the route chain ==")
    r = app.handle(Request(Method.GET, "/nope"))
    assert r.status == 404, r
    assert recorder.drain() == ["->global", "<-global"], "route middleware cannot run before resolve"
    r = app.handle(Request(Method.POST, "/reports"))
    assert r.status == 405, r
    assert recorder.drain() == ["->global", "<-global"]
    print("GET /nope -> 404 and POST /reports -> 405, both with zero route links run")

    print("\n== the asymmetry: raise in a route link, return in a global link ==")
    boom = HttpError(418, "kettle empty")

    def raising(request: Request, nxt: Callable[[Request], Response]) -> Response:
        raise boom

    router2 = Router()
    table2 = RouteMiddlewareTable()
    table2.attach(router2.add("/tea", lambda request: "leaves"), raising)
    views2 = ViewResolverChain([PlainTextViewResolver()])
    route_scoped = RoutedController(router2, views2, route_middleware=table2)
    r = route_scoped.handle(Request(Method.GET, "/tea"))
    assert r.status == 418, r
    assert json.loads(r.text()) == {"error": "kettle empty"}, r.text()
    print(f"route link raises HttpError(418) -> {r.status} (translated)")

    router3 = Router()
    router3.add("/tea", lambda request: "leaves")
    global_scoped = FrontController(router3, ViewResolverChain([PlainTextViewResolver()]),
                                    middleware=[raising])
    r = global_scoped.handle(Request(Method.GET, "/tea"))
    assert r.status == 500, r
    assert json.loads(r.text()) == {"error": "kettle empty"}, r.text()
    print(f"global link raises the same error -> {r.status} (outside the translator)")

    print("\n== access log saw every request, 429 included ==")
    for line in access_log.entries:
        print(f"  {line}")
    assert access_log.entries == [
        "GET /reports -> 200",
        "GET /reports -> 200",
        "GET /reports -> 429",
        "GET /health -> 200",
        "GET /reports -> 200",
        "GET /reports -> 200",
        "GET /nope -> 404",
        "POST /reports -> 405",
    ], access_log.entries

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
