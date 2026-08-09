"""Extension 3 (Staff) — Installing and removing plugin routes while the server is serving.

Plugins ship route tables. They are loaded and unloaded from an admin endpoint, long after the
first request, which walks straight into the one thing the contract explicitly refuses to promise.

**The tension.** The client contract says two things that a plugin loader breaks:

  1. "Register every route before the first `handle` call. The route table is built at startup and
     read without a lock afterwards; registering while serving is a race the framework does not
     defend against."
  2. "First registration wins when two rules match the same path. There is no specificity sort."

(1) is the hard one. `Router.resolve` iterates `self._routes` with no lock; a concurrent
`list.append` can grow the list mid-scan, and a multi-route plugin can be half-visible — a request
that sees `/plugin/echo/<word>` but not `/plugin/version` gets a 404 for a route the operator
believes is installed. Adding a lock to `resolve` fixes it and puts a contended mutex on the
hottest path in the framework, to defend against a write that happens once a week.

Resolution — copy-on-write, and a **weaker but stateable** guarantee. Writers build a whole new
tuple under a lock and publish it with one attribute rebind; readers take no lock at all. The
promise changes from *"the table never changes while you serve"* to:

    Every `resolve` is served by exactly one generation of the table. A plugin is atomically
    visible or atomically absent, never half-installed. A request that starts before the swap may
    still be served by the previous generation: staleness is bounded by one generation and by the
    duration of a single `resolve`.

That is deliberately per-*resolve*, not per-*request*: `handle` resolves once today, so the two
coincide, but the moment something resolves twice in a request (an internal redirect, a
route-local chain that re-resolves) the two calls could straddle a swap. Promising per-request
would be a lie the code does not enforce.

The pleasing part is what this costs: `Router.resolve` is inherited **unchanged**. `for route in
self._routes` binds the attribute once, so publishing by rebinding an immutable tuple is already
atomic under it. Only `add` — which mutated the list in place — had to go.

(2) is the second, quieter break. Under first-registration-wins, a plugin route shadowed by a core
route is silently dead code; the author cannot inspect the table and cannot know. So the two
registration paths get **deliberately different** semantics: at startup, shadowing stays silent
(Flask-like, and the author can see the whole file); at runtime it raises `RouteShadowedError`.
The asymmetry is the point — a silent no-op is acceptable when you can read the cause, and a
support ticket when you cannot.

Shadow detection is an explicit approximation, and its bound is named: we probe with one synthetic
path per rule (`1` for `<int:>`, a sentinel for `<str:>`) and ask whether an earlier route with an
overlapping verb set already claims it. Full regex containment is the exact question and is not
worth its cost here. A false positive needs an existing rule containing the sentinel literally; a
false negative is possible for partially-overlapping rules, and `allow_shadowed=True` is the
escape hatch for an author who knows their overlap is intentional.

Client contract delta: `Router.add` is startup-only and raises after `freeze()`. `install` /
`uninstall` are the runtime path, atomic per plugin, and reject shadowed rules. `resolve` gains
the per-generation guarantee above and keeps its lock-free reader. Everything a handler,
middleware or view sees is unchanged.

    python3 problems/mvc-framework/extension_3_hot_routes.py
"""
from __future__ import annotations

import json
import threading
from typing import Any, Callable, Iterable, Sequence

from solution import (
    FrameworkError,
    FrontController,
    JsonViewResolver,
    Method,
    PlainTextViewResolver,
    Request,
    Route,
    Router,
    ViewResolverChain,
    _PARAM,  # rule-parameter regex; private today, and a real Router would expose it
)

RouteSpec = tuple[str, Callable[..., Any], Iterable[Method]]

_PROBE = {"int": "1", "str": "__probe__"}


class RouterFrozenError(FrameworkError):
    """`add` was called after `freeze()`. Use `install` for runtime routes."""


class RouteShadowedError(FrameworkError):
    """A hot-installed rule would be unreachable behind an earlier one."""


class PluginConflictError(FrameworkError):
    """That plugin name is already installed."""


class _Table(tuple):
    """Immutable route table that carries its own generation.

    The generation lives *on* the tuple rather than in a sibling attribute so a reader that reads
    `self._routes` once has both the routes and the version. Two attributes could straddle a swap
    and report a generation that never described that route set.
    """

    generation: int

    def __new__(cls, routes: Sequence[Route], generation: int) -> "_Table":
        table = super().__new__(cls, routes)
        table.generation = generation
        return table


class HotRouter(Router):
    """Copy-on-write `Router`. Readers inherit `resolve` untouched; writers rebind a new tuple."""

    def __init__(self) -> None:
        super().__init__()
        self._routes = _Table((), 0)  # replaces the base class's mutable list
        self._lock = threading.Lock()
        self._frozen = False
        self._plugins: dict[str, tuple[Route, ...]] = {}

    # -- startup path ------------------------------------------------------

    def add(
        self,
        rule: str,
        handler: Callable[..., Any],
        methods: Iterable[Method] = (Method.GET,),
        name: str | None = None,
    ) -> Route:
        """Startup-only. Shadowing is *not* checked here: first-registration-wins is the
        documented behaviour and the author is looking at the whole table."""
        with self._lock:
            if self._frozen:
                raise RouterFrozenError(f"router frozen; use install() for {rule!r}")
            route = self._compile(rule, handler, methods, name)
            self._publish(self._routes + (route,))
            return route

    def freeze(self) -> None:
        """Close the startup window. Everything after this goes through `install`."""
        self._frozen = True

    # -- runtime path ------------------------------------------------------

    def install(self, plugin: str, specs: Sequence[RouteSpec], *, allow_shadowed: bool = False) -> int:
        """Publish a plugin's whole route table in one swap. Returns the new generation."""
        with self._lock:
            if plugin in self._plugins:
                raise PluginConflictError(plugin)
            staged: list[Route] = []
            for rule, handler, methods in specs:
                route = self._compile(rule, handler, methods, None)
                if not allow_shadowed:
                    # Validate against the live table *plus* what we have staged, so a plugin
                    # cannot shadow itself either. Raising here publishes nothing at all.
                    self._reject_if_shadowed(route, tuple(self._routes) + tuple(staged))
                staged.append(route)
            self._plugins[plugin] = tuple(staged)
            return self._publish(self._routes + tuple(staged))

    def uninstall(self, plugin: str) -> int:
        with self._lock:
            doomed = {id(r) for r in self._plugins.pop(plugin)}
            return self._publish(tuple(r for r in self._routes if id(r) not in doomed))

    def snapshot(self) -> _Table:
        """One atomic read. Callers get routes and generation that describe the same instant."""
        return self._routes

    # -- internals ---------------------------------------------------------

    def _compile(
        self, rule: str, handler: Callable[..., Any], methods: Iterable[Method], name: str | None
    ) -> Route:
        """Reuse `Router.add`'s compilation and default-naming by running it on a scratch router,
        rather than copying those four lines out of `solution.py`."""
        return Router().add(rule, handler, methods, name)

    def _publish(self, routes: tuple[Route, ...]) -> int:
        table = _Table(routes, self._routes.generation + 1)
        self._routes = table  # the entire concurrency story: one rebind, no reader lock
        return table.generation

    @staticmethod
    def probe_path(rule: str) -> str:
        return _PARAM.sub(lambda m: _PROBE[m.group("conv") or "str"], rule)

    @classmethod
    def _reject_if_shadowed(cls, route: Route, existing: Sequence[Route]) -> None:
        probe = cls.probe_path(route.rule)
        for other in existing:
            if other.match(probe) is not None and other.methods & route.methods:
                raise RouteShadowedError(
                    f"{route.rule!r} is shadowed by {other.rule!r} (both match {probe!r})"
                )


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

PLUGIN_SPECS: Sequence[RouteSpec] = (
    ("/plugin/version", lambda request: {"version": "1.4.0"}, (Method.GET,)),
    ("/plugin/echo/<str:word>", lambda word: {"echo": word}, (Method.GET,)),
)
PLUGIN_RULES = {"/plugin/version", "/plugin/echo/<str:word>"}


def build_app() -> tuple[FrontController, HotRouter]:
    router = HotRouter()
    router.add("/health", lambda request: "ok")
    router.add("/users/<str:name>", lambda name: {"name": name})
    router.freeze()
    views = ViewResolverChain([JsonViewResolver(), PlainTextViewResolver()])
    return FrontController(router, views), router


def main() -> None:
    app, router = build_app()

    print("== startup window closes ==")
    assert router.snapshot().generation == 2, router.snapshot().generation
    try:
        router.add("/late", lambda request: "late")
    except RouterFrozenError as exc:
        print(f"add() after freeze -> {type(exc).__name__}: {exc}")
    else:
        raise AssertionError("frozen router accepted add()")
    assert app.handle(Request(Method.GET, "/plugin/version")).status == 404

    print("\n== a plugin installs atomically: one generation, all routes or none ==")
    gen = router.install("metrics", PLUGIN_SPECS)
    assert gen == 3, gen
    assert {r.rule for r in router.snapshot()} >= PLUGIN_RULES
    r = app.handle(Request(Method.GET, "/plugin/echo/hi"))
    assert r.status == 200 and json.loads(r.text()) == {"echo": "hi"}, r.text()
    print(f"install -> generation {gen}, GET /plugin/echo/hi -> {r.status} {r.text()}")
    assert router.uninstall("metrics") == 4
    assert not ({r.rule for r in router.snapshot()} & PLUGIN_RULES)
    assert app.handle(Request(Method.GET, "/plugin/echo/hi")).status == 404
    print("uninstall -> generation 4, both plugin routes gone in the same swap")

    print("\n== a shadowed hot route is loud, and its plugin publishes nothing ==")
    before = router.snapshot().generation
    shadowed: Sequence[RouteSpec] = (
        ("/plugin/version", lambda request: {"version": "0"}, (Method.GET,)),
        ("/users/<int:uid>", lambda uid: {"uid": uid}, (Method.GET,)),  # dead behind /users/<str:>
    )
    try:
        router.install("legacy", shadowed)
    except RouteShadowedError as exc:
        print(f"install -> {type(exc).__name__}: {exc}")
    else:
        raise AssertionError("shadowed rule was accepted")
    assert router.snapshot().generation == before, "a rejected install must not bump the table"
    assert app.handle(Request(Method.GET, "/plugin/version")).status == 404, "partial install!"
    assert "legacy" not in router._plugins
    print("nothing published: /plugin/version still 404, generation still", before)

    # Same rule at *startup* is silently unreachable — which is exactly why runtime differs.
    quiet = Router()
    quiet.add("/users/<str:name>", lambda name: {"name": name})
    quiet.add("/users/<int:uid>", lambda uid: {"uid": uid})
    assert quiet.resolve(Method.GET, "/users/7")[0].rule == "/users/<str:name>"
    print("plain Router: the same rule registers fine at startup and is silently dead")

    # A verb that does not overlap is not shadowed at all: /users/<int:uid> for POST is reachable.
    assert router.install("writer", (("/users/<int:uid>", lambda uid: {"uid": uid},
                                      (Method.POST,)),)) == before + 1
    r = app.handle(Request(Method.POST, "/users/7"))
    assert r.status == 200 and json.loads(r.text()) == {"uid": "7"}, r.text()
    router.uninstall("writer")
    print("verb-disjoint rule installs cleanly (shadow check is per verb set)")

    print("\n== 4 readers scanning while a writer churns the table ==")
    violations: list[tuple[Any, ...]] = []
    start = threading.Barrier(5)
    gen_before = router.snapshot().generation

    def reader() -> None:
        last_gen = -1
        start.wait()
        for _ in range(250):
            table = router.snapshot()
            rules = {r.rule for r in table}
            seen = rules & PLUGIN_RULES
            if seen and seen != PLUGIN_RULES:
                violations.append(("half-installed plugin", table.generation, sorted(seen)))
            if table.generation < last_gen:
                violations.append(("generation went backwards", table.generation, last_gen))
            last_gen = table.generation
            resp = app.handle(Request(Method.GET, "/plugin/version"))
            if resp.status not in (200, 404):
                violations.append(("unexpected status", resp.status))
            if resp.status == 200 and resp.text() != '{"version":"1.4.0"}':
                violations.append(("torn body", resp.text()))
            core = app.handle(Request(Method.GET, "/health"))
            if core.status != 200 or core.text() != "ok":
                violations.append(("core route disturbed", core.status, core.text()))

    def writer() -> None:
        start.wait()
        for _ in range(20):
            router.install("metrics", PLUGIN_SPECS)
            router.uninstall("metrics")
        router.install("metrics", PLUGIN_SPECS)  # leave it installed

    threads = [threading.Thread(target=reader) for _ in range(4)] + [threading.Thread(target=writer)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert violations == [], violations[:5]
    final = router.snapshot()
    assert final.generation == gen_before + 41, final.generation  # 20 pairs + 1, nothing lost
    r = app.handle(Request(Method.GET, "/plugin/version"))
    assert r.status == 200 and json.loads(r.text()) == {"version": "1.4.0"}, r.text()
    print(f"2000 lock-free resolves against 41 swaps: 0 torn reads, generation {final.generation}")
    print(f"GET /plugin/version -> {r.status} {r.text()}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
