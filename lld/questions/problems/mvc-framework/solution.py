"""MVC web framework: front controller, regex router, middleware chain, view resolution.

The central abstraction is the Request -> Response pipeline: a FrontController owns a Router
that matches a path to a Route, a HandlerAdapter that normalises differently-shaped handlers
into one callable signature, and a ViewResolver that turns a handler's return value into bytes.
Patterns: Front Controller, Chain of Responsibility (middleware), Adapter (handler signatures),
Template Method (ViewResolver.render), Strategy (view engines), Registry (routes).
"""

from __future__ import annotations

import inspect
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, Mapping, Protocol, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class FrameworkError(Exception):
    """Base class so applications can catch everything the framework raises."""


class RouteNotFoundError(FrameworkError):
    """No route pattern matched the request path."""


class MethodNotAllowedError(FrameworkError):
    """Path matched, but not for this HTTP verb."""


class UnsupportedHandlerError(FrameworkError):
    """No HandlerAdapter knows how to invoke this handler."""


class ViewNotResolvableError(FrameworkError):
    """No ViewResolver claimed the handler's return value."""


class HttpError(FrameworkError):
    """Application-level abort carrying a status code."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# HTTP value objects
# ---------------------------------------------------------------------------


class Method(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"


@dataclass(frozen=True, slots=True)
class Request:
    """Immutable inbound request. `params` is filled in by the router after matching."""

    method: Method
    path: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any = None
    params: Mapping[str, str] = field(default_factory=dict)
    query: Mapping[str, str] = field(default_factory=dict)

    def with_params(self, params: Mapping[str, str]) -> "Request":
        return Request(self.method, self.path, self.headers, self.body, params, self.query)


@dataclass(slots=True)
class Response:
    """Mutable on the way out: middleware is allowed to decorate headers."""

    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str = "text/plain"

    def text(self) -> str:
        return self.body.decode("utf-8")


# ---------------------------------------------------------------------------
# Router: pattern compilation + registry
# ---------------------------------------------------------------------------

_PARAM = re.compile(r"<(?:(?P<conv>int|str):)?(?P<name>\w+)>")
_CONVERTERS: dict[str, str] = {"int": r"[0-9]+", "str": r"[^/]+"}


@dataclass(frozen=True, slots=True)
class Route:
    """A compiled URL pattern bound to a handler and a verb set."""

    rule: str
    regex: re.Pattern[str]
    methods: frozenset[Method]
    handler: Callable[..., Any]
    name: str

    def match(self, path: str) -> dict[str, str] | None:
        m = self.regex.fullmatch(path)
        return m.groupdict() if m else None


class Router:
    """Registry of routes. Compiles `/users/<int:uid>` into an anchored regex once, at
    registration time, so dispatch is a linear scan of pre-compiled patterns."""

    def __init__(self) -> None:
        self._routes: list[Route] = []

    @staticmethod
    def compile_rule(rule: str) -> re.Pattern[str]:
        pos, parts = 0, []
        for m in _PARAM.finditer(rule):
            parts.append(re.escape(rule[pos : m.start()]))
            conv = m.group("conv") or "str"
            parts.append(f"(?P<{m.group('name')}>{_CONVERTERS[conv]})")
            pos = m.end()
        parts.append(re.escape(rule[pos:]))
        return re.compile("".join(parts))

    def add(
        self,
        rule: str,
        handler: Callable[..., Any],
        methods: Iterable[Method] = (Method.GET,),
        name: str | None = None,
    ) -> Route:
        route = Route(rule, self.compile_rule(rule), frozenset(methods), handler,
                      name or getattr(handler, "__name__", rule))
        self._routes.append(route)
        return route

    def route(self, rule: str, methods: Iterable[Method] = (Method.GET,)) -> Callable[..., Any]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.add(rule, fn, methods)
            return fn

        return decorator

    def resolve(self, method: Method, path: str) -> tuple[Route, dict[str, str]]:
        """Two-phase match so we can distinguish 404 from 405 the way HTTP requires."""
        path_matched = False
        for route in self._routes:
            params = route.match(path)
            if params is None:
                continue
            path_matched = True
            if method in route.methods:
                return route, params
        if path_matched:
            raise MethodNotAllowedError(f"{method.value} not allowed for {path}")
        raise RouteNotFoundError(path)


# ---------------------------------------------------------------------------
# Handler adapters (Adapter pattern)
# ---------------------------------------------------------------------------


class HandlerAdapter(ABC):
    """Normalises the many shapes a handler may take into `(Request) -> Any`."""

    @abstractmethod
    def supports(self, handler: Callable[..., Any]) -> bool: ...

    @abstractmethod
    def invoke(self, handler: Callable[..., Any], request: Request) -> Any: ...


class RequestHandlerAdapter(HandlerAdapter):
    """Handlers declaring a single `request` parameter get the whole Request."""

    def supports(self, handler: Callable[..., Any]) -> bool:
        names = list(inspect.signature(handler).parameters)
        return names == ["request"]

    def invoke(self, handler: Callable[..., Any], request: Request) -> Any:
        return handler(request)


class PathParamAdapter(HandlerAdapter):
    """Handlers whose parameter names are all path params get them as keywords,
    coerced using the annotation (so `uid: int` arrives as an int, not a string)."""

    def supports(self, handler: Callable[..., Any]) -> bool:
        return "request" not in inspect.signature(handler).parameters

    def invoke(self, handler: Callable[..., Any], request: Request) -> Any:
        # eval_str=True is required: `from __future__ import annotations` makes every
        # annotation a string, so `param.annotation is int` would silently never match.
        sig = inspect.signature(handler, eval_str=True)
        kwargs: dict[str, Any] = {}
        for name, param in sig.parameters.items():
            raw = request.params.get(name)
            if raw is None:
                if param.default is inspect.Parameter.empty:
                    raise UnsupportedHandlerError(f"missing path param {name!r}")
                continue
            kwargs[name] = param.annotation(raw) if param.annotation is int else raw
        return handler(**kwargs)


class AdapterRegistry:
    """First adapter that claims the handler wins; order is the priority."""

    def __init__(self, adapters: Sequence[HandlerAdapter]) -> None:
        self._adapters = list(adapters)

    def invoke(self, handler: Callable[..., Any], request: Request) -> Any:
        for adapter in self._adapters:
            if adapter.supports(handler):
                return adapter.invoke(handler, request)
        raise UnsupportedHandlerError(getattr(handler, "__name__", repr(handler)))


# ---------------------------------------------------------------------------
# View resolution (Template Method + Strategy)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ModelAndView:
    """What a handler returns when it wants a template rendered."""

    template: str
    model: Mapping[str, Any]


class ViewResolver(ABC):
    """Template Method: `render` fixes the sequence (claim -> serialise -> wrap in a
    Response); subclasses only supply the serialisation step and the content type."""

    content_type: str = "text/plain"

    def render(self, value: Any) -> Response:
        body = self.serialise(value)
        return Response(status=200, body=body, content_type=self.content_type,
                        headers={"Content-Type": self.content_type})

    @abstractmethod
    def supports(self, value: Any) -> bool: ...

    @abstractmethod
    def serialise(self, value: Any) -> bytes: ...


class JsonViewResolver(ViewResolver):
    content_type = "application/json"

    def supports(self, value: Any) -> bool:
        return isinstance(value, (dict, list))

    def serialise(self, value: Any) -> bytes:
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


class TemplateViewResolver(ViewResolver):
    """Deliberately tiny engine: `{name}` substitution is enough to show the seam."""

    content_type = "text/html"

    def __init__(self, templates: Mapping[str, str]) -> None:
        self._templates = dict(templates)

    def supports(self, value: Any) -> bool:
        return isinstance(value, ModelAndView)

    def serialise(self, value: Any) -> bytes:
        mav: ModelAndView = value
        template = self._templates.get(mav.template)
        if template is None:
            raise ViewNotResolvableError(f"unknown template {mav.template!r}")
        return template.format(**mav.model).encode()


class PlainTextViewResolver(ViewResolver):
    def supports(self, value: Any) -> bool:
        return isinstance(value, str)

    def serialise(self, value: Any) -> bytes:
        return str(value).encode()


class ViewResolverChain:
    def __init__(self, resolvers: Sequence[ViewResolver]) -> None:
        self._resolvers = list(resolvers)

    def resolve(self, value: Any) -> Response:
        if isinstance(value, Response):
            return value
        for resolver in self._resolvers:
            if resolver.supports(value):
                return resolver.render(value)
        raise ViewNotResolvableError(type(value).__name__)


# ---------------------------------------------------------------------------
# Middleware (Chain of Responsibility)
# ---------------------------------------------------------------------------


class Middleware(Protocol):
    def __call__(self, request: Request, nxt: Callable[[Request], Response]) -> Response: ...


def request_id_middleware(request: Request, nxt: Callable[[Request], Response]) -> Response:
    """Deterministic id derived from the path: no uuid4, so the demo output is stable."""
    response = nxt(request)
    response.headers["X-Request-Id"] = f"req-{abs(hash(request.path)) % 997:03d}"
    return response


def auth_middleware(request: Request, nxt: Callable[[Request], Response]) -> Response:
    """Short-circuits by *returning* rather than raising, so middleware further out still
    runs its post-processing. Raising would skip every outer response decorator."""
    if request.path.startswith("/admin") and request.headers.get("Authorization") != "Bearer t0k":
        return FrontController.error_response(401, "unauthorized")
    return nxt(request)


class AccessLogMiddleware:
    """Class-based middleware, to show a stateful link in the chain."""

    def __init__(self) -> None:
        self.entries: list[str] = []

    def __call__(self, request: Request, nxt: Callable[[Request], Response]) -> Response:
        response = nxt(request)
        self.entries.append(f"{request.method.value} {request.path} -> {response.status}")
        return response


# ---------------------------------------------------------------------------
# Front controller
# ---------------------------------------------------------------------------


class FrontController:
    """Single entry point. Owns the router, the adapter registry, the view chain and the
    middleware stack; `handle` is the only public method the server needs."""

    def __init__(
        self,
        router: Router,
        views: ViewResolverChain,
        adapters: AdapterRegistry | None = None,
        middleware: Sequence[Middleware] = (),
    ) -> None:
        self._router = router
        self._views = views
        self._adapters = adapters or AdapterRegistry([RequestHandlerAdapter(), PathParamAdapter()])
        self._middleware = list(middleware)

    def handle(self, request: Request) -> Response:
        # Fold the middleware list into a nested closure. Reversed so that the first
        # registered middleware is the outermost — the ordering guarantee callers expect.
        # Exception translation sits *inside* the chain (`_guarded_dispatch`) so a 404 is
        # an ordinary Response by the time middleware sees it on the way out.
        chain: Callable[[Request], Response] = self._guarded_dispatch
        for mw in reversed(self._middleware):
            chain = self._link(mw, chain)
        try:
            return chain(request)
        except FrameworkError as exc:  # a buggy middleware, not an application error
            return self.error_response(500, str(exc))

    @staticmethod
    def _link(mw: Middleware, nxt: Callable[[Request], Response]) -> Callable[[Request], Response]:
        return lambda request: mw(request, nxt)

    def _guarded_dispatch(self, request: Request) -> Response:
        try:
            return self._dispatch(request)
        except HttpError as exc:
            return self.error_response(exc.status, exc.message)
        except RouteNotFoundError as exc:
            return self.error_response(404, f"no route for {exc}")
        except MethodNotAllowedError as exc:
            return self.error_response(405, str(exc))
        except FrameworkError as exc:
            return self.error_response(500, str(exc))

    def _dispatch(self, request: Request) -> Response:
        route, params = self._router.resolve(request.method, request.path)
        result = self._adapters.invoke(route.handler, request.with_params(params))
        return self._views.resolve(result)

    @staticmethod
    def error_response(status: int, message: str) -> Response:
        body = json.dumps({"error": message}).encode()
        return Response(status=status, body=body, content_type="application/json",
                        headers={"Content-Type": "application/json"})


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_app() -> tuple[FrontController, AccessLogMiddleware]:
    router = Router()
    users = {1: "ada", 2: "grace"}

    @router.route("/health")
    def health(request: Request) -> str:
        return "ok"

    @router.route("/users/<int:uid>")
    def get_user(uid: int) -> dict[str, Any]:
        if uid not in users:
            raise HttpError(404, f"user {uid} not found")
        return {"id": uid, "name": users[uid]}

    @router.route("/users", methods=[Method.POST])
    def create_user(request: Request) -> dict[str, Any]:
        uid = max(users) + 1
        users[uid] = str(request.body["name"])
        return {"id": uid, "name": users[uid]}

    @router.route("/greet/<name>")
    def greet(name: str) -> ModelAndView:
        return ModelAndView("hello.html", {"name": name})

    @router.route("/admin/stats")
    def admin_stats(request: Request) -> dict[str, Any]:
        return {"users": len(users)}

    views = ViewResolverChain([
        JsonViewResolver(),
        TemplateViewResolver({"hello.html": "<h1>Hello, {name}!</h1>"}),
        PlainTextViewResolver(),
    ])
    access_log = AccessLogMiddleware()
    app = FrontController(router, views,
                          middleware=[request_id_middleware, access_log, auth_middleware])
    return app, access_log


def demo() -> None:
    app, access_log = build_app()

    print("== happy path ==")
    r = app.handle(Request(Method.GET, "/health"))
    assert r.status == 200 and r.text() == "ok", r
    print(f"GET /health -> {r.status} {r.text()!r} ({r.content_type})")

    r = app.handle(Request(Method.GET, "/users/1"))
    assert r.status == 200 and json.loads(r.text()) == {"id": 1, "name": "ada"}
    print(f"GET /users/1 -> {r.status} {r.text()}")

    r = app.handle(Request(Method.POST, "/users", body={"name": "linus"}))
    assert json.loads(r.text())["id"] == 3, r.text()
    print(f"POST /users -> {r.status} {r.text()}")

    r = app.handle(Request(Method.GET, "/greet/world"))
    assert r.text() == "<h1>Hello, world!</h1>" and r.content_type == "text/html"
    print(f"GET /greet/world -> {r.status} {r.text()}")

    print("\n== middleware ordering and short-circuit ==")
    r = app.handle(Request(Method.GET, "/admin/stats"))
    assert r.status == 401, r
    print(f"GET /admin/stats (no token) -> {r.status} {r.text()}")
    # request_id runs outside auth, so even a rejected request carries the header.
    assert "X-Request-Id" in r.headers, r.headers
    print(f"  outer middleware still stamped {r.headers['X-Request-Id']}")

    r = app.handle(Request(Method.GET, "/admin/stats", headers={"Authorization": "Bearer t0k"}))
    assert r.status == 200 and json.loads(r.text())["users"] == 3
    print(f"GET /admin/stats (token) -> {r.status} {r.text()}")

    print("\n== routing edge cases ==")
    r = app.handle(Request(Method.GET, "/users/abc"))
    assert r.status == 404, r  # int converter refuses to match a non-numeric segment
    print(f"GET /users/abc -> {r.status} (int converter did not match)")

    r = app.handle(Request(Method.DELETE, "/users/1"))
    assert r.status == 405, r
    print(f"DELETE /users/1 -> {r.status} (path matched, verb did not)")

    r = app.handle(Request(Method.GET, "/users/99"))
    assert r.status == 404 and "not found" in r.text()
    print(f"GET /users/99 -> {r.status} {r.text()}")

    print("\n== access log (every request traversed the whole chain, errors included) ==")
    for line in access_log.entries:
        print(f"  {line}")
    assert len(access_log.entries) == 9, access_log.entries
    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
