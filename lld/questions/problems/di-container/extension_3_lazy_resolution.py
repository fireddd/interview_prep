"""Extension 3 (Staff) — Lazy[T]: deferring an edge without deferring the errors.

`OrderService` needs to notify, `NotificationService` needs to read the order it is notifying
about. That is a legitimate cycle, and the base container refuses it — correctly, because
constructing either one eagerly requires the other to already exist. README follow-up 3 says to
inject a lazy proxy so one side of the cycle is resolved on first use instead of at construction.

**The tension.** The container's whole selling point is the startup gate:

    validate() == []  =>  every type-registered key is constructible, and a resolve that returns
                          has a fully built graph behind it.

A lazy edge breaks that implication. `Lazy[T]` hands the caller an object whose dependency has not
been resolved yet, so a wiring mistake behind that edge no longer fails at `build()` or at
`resolve()` — it fails on the first request that happens to force it, in production, days later.
Worse, some lazy graphs do not fail at all; they quietly produce the *wrong* graph. If every node
on the cycle is `TRANSIENT`, forcing the lazy builds a **second copy** of the object that holds it,
so `orders.notifier.get().orders is not orders`. Nothing raises. The wiring is simply a lie.

**The resolution.** Do not defer the errors, only the construction. Laziness is a property of an
*edge*, and an edge is visible statically in the annotation — `Lazy[NotificationService]` names its
target as plainly as `NotificationService` does. So `validate()` keeps walking through lazy edges;
it just stops treating them as construction edges for cycle purposes. The new promise:

    validate() == []  =>  every deferred edge has a binding, and every deferred cycle converges:
                          forcing a Lazy returns an object on the same graph the resolve produced.
                          The only failure left at first use is *timing* — the caller forcing a
                          Lazy against a scope it already closed — which is a caller error, not a
                          wiring error, and it raises naming the key.

Three static checks buy that back, all of them cycle-aware rather than edge-at-a-time:

1. A cycle made only of eager edges is fatal, exactly as before. Laziness must not make the
   accidental cycle quieter.
2. A cycle that uses a lazy edge is legal **only if some node on it has a cached lifetime**
   (singleton or scoped). That is the real convergence condition, and it is not obvious: the lazy
   proxy alone does not break the cycle, the cache does. An all-transient lazy cycle is reported.
3. A singleton holding `Lazy[<scoped>]` is a captive dependency reported at startup. Deferring the
   resolve makes it *worse*, not better: the scope it would resolve against may be closed, or may
   be a different request's scope entirely.

Built entirely on existing seams: `Scope.knows` and `Resolver.resolve` are the two hooks, so
`Resolver.construct` — the signature walk — is inherited untouched and never learns what a `Lazy`
is. `Container.validate` is overridden rather than extended, because `_DryRunResolver` walks the
graph to *check constructibility*, and the new checks are about lifetimes and cycle shape, which
that walk has no vocabulary for.

Client contract delta:
  * New: `Lazy[T]` is accepted as a constructor annotation, and `Lazy.get()` memoises — an
    injection site sees one instance, the same as an eager parameter, even for a transient target.
  * Changed: `validate()` now also reports deferred-cycle and captive-lazy problems, and reports
    one line per cycle instead of one per participating key. A cycle is one wiring defect; the
    base container's per-key duplication was noise.
  * Unchanged: `resolve()` still raises `CircularDependencyError` with the full chain for an eager
    cycle, and `ScopeRequiredError` for a scoped key at the root — including through a Lazy.
  * Still not guaranteed: factories remain opaque. A `Lazy` built by hand inside a lambda is
    invisible to every check above, same as everything else in a lambda.

    python3 problems/di-container/extension_3_lazy_resolution.py
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Generic, TypeVar, get_args, get_origin

from solution import (
    Alpha,
    Beta,
    Clock,
    Config,
    Connection,
    Container,
    ContainerError,
    Ghost,
    Lifetime,
    Registration,
    Resolver,
    Scope,
    ScopeRequiredError,
    ServiceCollection,
    TypeProvider,
)

T = TypeVar("T")

CACHED_LIFETIMES = (Lifetime.SINGLETON, Lifetime.SCOPED)


class LazyForceError(ContainerError):
    """Forcing a Lazy against a scope that has already been disposed."""


class DeferredCycleError(ContainerError):
    """A cycle broken by a Lazy that cannot converge, because nothing on it is cached."""


class CaptiveDependencyError(ContainerError):
    """A longer-lived service holding a deferred handle to a shorter-lived one."""


# ---------------------------------------------------------------------------
# Lazy handle
# ---------------------------------------------------------------------------


class Lazy(Generic[T]):
    """A resolved-on-first-use handle to one dependency.

    It captures the *scope*, not the resolver: the resolver is a single in-flight resolution and
    its cycle stack is meaningless by the time anyone calls `get()`. Capturing the scope is also
    what makes the lifetime rules survive deferral — a scoped target still comes from the scope
    that asked for it, and a dead scope stays dead.
    """

    __slots__ = ("_key", "_scope", "_value", "_forced")

    def __init__(self, key: type, scope: "LazyScope") -> None:
        self._key = key
        self._scope = scope
        self._value: Any = None
        self._forced = False

    @property
    def key(self) -> type:
        return self._key

    @property
    def forced(self) -> bool:
        return self._forced

    def get(self) -> T:
        if self._forced:
            return self._value  # memoised: one instance per injection site, as if eager
        registration = self._scope.container.registration_for(self._key)
        if self._scope.closed:
            raise LazyForceError(
                f"Lazy[{self._key.__name__}] forced after scope {self._scope.name!r} closed")
        if registration.lifetime is Lifetime.SCOPED and self._scope.is_root:
            raise ScopeRequiredError(
                f"{self._key.__name__} is scoped; a Lazy held at the root cannot force it")
        self._value = self._scope.resolve(self._key)
        self._forced = True
        return self._value

    def __repr__(self) -> str:
        return f"Lazy[{self._key.__name__}](forced={self._forced})"


def lazy_target(annotation: Any) -> type | None:
    """The T in Lazy[T], or None if this annotation is not a lazy edge."""
    if get_origin(annotation) is Lazy:
        args = get_args(annotation)
        if args and isinstance(args[0], type):
            return args[0]
    return None


# ---------------------------------------------------------------------------
# Resolution: two hooks, no rewrite of the signature walk
# ---------------------------------------------------------------------------


class LazyResolver(Resolver):
    """Intercepts a lazy key before `Resolver.resolve` pushes it on the cycle stack.

    Not pushing it is the entire deferral: the edge exists in the graph but not in this
    resolution, so a cycle through it never trips the in-flight check.
    """

    def resolve(self, key: Any) -> Any:
        target = lazy_target(key)
        if target is None:
            return super().resolve(key)
        return Lazy(target, self._scope)


class LazyScope(Scope):
    """A scope that admits `Lazy[T]` as a resolvable annotation.

    `knows` is the only reason `Resolver.construct` looks at an annotation at all, so teaching
    `knows` about the wrapper is enough for the inherited walk to hand `Lazy[T]` to `resolve`.
    """

    def __init__(self, container: "LazyContainer", name: str, is_root: bool = False) -> None:
        super().__init__(container, name)
        self.is_root = is_root

    @property
    def container(self) -> "LazyContainer":
        return self._container  # type: ignore[return-value]

    def knows(self, key: Any) -> bool:
        target = lazy_target(key)
        return super().knows(target if target is not None else key)

    def resolve(self, key: type) -> Any:
        return LazyResolver(self).resolve(key)


# ---------------------------------------------------------------------------
# Static analysis of the registration graph
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Edge:
    """One constructor parameter, reduced to what the startup gate cares about."""

    dep: Any | None  # None => no type hint at all
    lazy: bool
    param: str
    optional: bool


def _name(key: Any) -> str:
    return getattr(key, "__name__", str(key))


def _dependencies(implementation: type) -> list[_Edge]:
    signature = inspect.signature(implementation.__init__, eval_str=True)
    edges: list[_Edge] = []
    for name, param in list(signature.parameters.items())[1:]:  # skip self
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        optional = param.default is not inspect.Parameter.empty
        if param.annotation is inspect.Parameter.empty:
            edges.append(_Edge(None, False, name, optional))
            continue
        target = lazy_target(param.annotation)
        if target is not None:
            edges.append(_Edge(target, True, name, optional))
        else:
            edges.append(_Edge(param.annotation, False, name, optional))
    return edges


def _sccs(nodes: list[type], adjacency: dict[type, list[type]]) -> list[list[type]]:
    """Tarjan. One pass over the graph gives every cycle region, which is what the checks below
    reason about — a cycle is a property of a component, not of a single edge."""
    index: dict[type, int] = {}
    low: dict[type, int] = {}
    on_stack: set[type] = set()
    stack: list[type] = []
    components: list[list[type]] = []
    counter = 0

    def strong_connect(v: type) -> None:
        nonlocal counter
        index[v] = low[v] = counter
        counter += 1
        stack.append(v)
        on_stack.add(v)
        for w in adjacency.get(v, ()):
            if w not in index:
                strong_connect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            component: list[type] = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                component.append(w)
                if w is v:
                    break
            components.append(component)

    for node in nodes:
        if node not in index:
            strong_connect(node)
    return components


def _is_cycle(component: list[type], adjacency: dict[type, list[type]]) -> bool:
    return len(component) > 1 or component[0] in adjacency.get(component[0], ())


def _chain(component: list[type], adjacency: dict[type, list[type]]) -> list[str]:
    """A concrete path around the component, so the message names edges you can break."""
    members = set(component)
    start = min(component, key=lambda k: k.__name__)
    path: list[type] = []
    seen: set[type] = set()

    def walk(v: type) -> bool:
        path.append(v)
        seen.add(v)
        for w in adjacency.get(v, ()):
            if w not in members:
                continue
            if w is start:
                return True
            if w not in seen and walk(w):
                return True
        path.pop()
        return False

    walk(start)
    return [k.__name__ for k in path] + [start.__name__]


# ---------------------------------------------------------------------------
# Container
# ---------------------------------------------------------------------------


class LazyContainer(Container):
    """Same resolution semantics, a strictly stronger startup gate."""

    def __init__(self, registrations: dict[type, Registration]) -> None:
        super().__init__(registrations)
        self.registrations = dict(registrations)
        self._root_scope = LazyScope(self, "root", is_root=True)

    def scope(self, name: str = "request") -> LazyScope:
        return LazyScope(self, name)

    def validate(self) -> list[str]:
        problems: list[str] = []
        edges: dict[type, list[_Edge]] = {}

        # Pass 1: bindings. A lazy edge is checked exactly like an eager one — the annotation
        # names its target, so there is no excuse for discovering it missing at 3am.
        for registration in self.registrations.values():
            if not isinstance(registration.provider, TypeProvider):
                continue
            implementation = registration.provider.implementation
            kept: list[_Edge] = []
            for edge in _dependencies(implementation):
                if edge.dep is None:
                    if not edge.optional:
                        problems.append(
                            f"{registration.key.__name__}: UnresolvableParameterError: "
                            f"{implementation.__name__}.__init__ parameter {edge.param!r} "
                            f"has no type hint")
                    continue
                if not self.knows(edge.dep):
                    if not edge.optional:
                        how = "lazily needed" if edge.lazy else "needed"
                        problems.append(
                            f"{registration.key.__name__}: UnregisteredServiceError: "
                            f"{_name(edge.dep)} ({how} by "
                            f"{implementation.__name__}.{edge.param})")
                    continue
                kept.append(edge)
            edges[registration.key] = kept

        # Pass 2: captives across a deferred edge.
        for key, deps in edges.items():
            if self.registration_for(key).lifetime is not Lifetime.SINGLETON:
                continue
            for edge in deps:
                if edge.lazy and self.registration_for(edge.dep).lifetime is Lifetime.SCOPED:
                    problems.append(
                        f"{key.__name__}: CaptiveDependencyError: singleton holds "
                        f"Lazy[{_name(edge.dep)}], which is scoped; deferring the resolve does "
                        f"not give it a scope to resolve against")

        # Pass 3: cycles. Eager-only first (fatal), then the ones a Lazy claims to have broken.
        nodes = list(edges)
        eager = {k: [e.dep for e in v if not e.lazy] for k, v in edges.items()}
        full = {k: [e.dep for e in v] for k, v in edges.items()}

        eager_cycles = {frozenset(c) for c in _sccs(nodes, eager) if _is_cycle(c, eager)}
        for component in _sccs(nodes, eager):
            if _is_cycle(component, eager):
                problems.append("CircularDependencyError: "
                                + " -> ".join(_chain(component, eager)))

        for component in _sccs(nodes, full):
            if not _is_cycle(component, full) or frozenset(component) in eager_cycles:
                continue
            # A Lazy defers construction; only a cache makes the deferred resolve come back to
            # the object that is waiting for it. Without one, forcing builds a fresh copy of the
            # whole cycle, for ever, and nothing raises.
            if any(self.registration_for(k).lifetime in CACHED_LIFETIMES for k in component):
                continue
            problems.append(
                "DeferredCycleError: " + " -> ".join(_chain(component, full))
                + " is broken by a Lazy but every node is transient, so forcing it builds a "
                  "second copy of the cycle instead of closing it")

        return problems


class LazyCollection(ServiceCollection):
    """Registration DSL unchanged; only the product of `build()` differs."""

    def build(self) -> LazyContainer:
        return LazyContainer({registration.key: registration for registration in self})


# ---------------------------------------------------------------------------
# Demo services
# ---------------------------------------------------------------------------


class Mailer:
    def __init__(self) -> None:
        self.sent: list[str] = []


class OrderService:
    """Half of a legitimate cycle: placing an order notifies."""

    def __init__(self, notifier: Lazy[NotificationService], clock: Clock) -> None:
        self.notifier = notifier
        self.clock = clock
        self.orders: dict[str, str] = {}

    def place(self, order_id: str, item: str) -> str:
        self.orders[order_id] = item
        self.notifier.get().order_placed(order_id)
        return order_id


class NotificationService:
    """The other half: rendering the message needs to read the order back."""

    built = 0

    def __init__(self, orders: OrderService, mailer: Mailer) -> None:
        NotificationService.built += 1
        self.orders = orders
        self.mailer = mailer

    def order_placed(self, order_id: str) -> None:
        self.mailer.sent.append(f"order {order_id}: {self.orders.orders[order_id]}")


class ReportJob:
    """Transient, and it only touches the database if the report is actually rendered."""

    def __init__(self, connection: Lazy[Connection]) -> None:
        self.connection = connection

    def render(self) -> str:
        return f"report on conn#{self.connection.get().id}"


# An all-transient lazy cycle: the case that used to be silently wrong.
class DiscountEngine:
    built = 0

    def __init__(self, rule: Lazy[PricingRule]) -> None:
        DiscountEngine.built += 1
        self.rule = rule


class PricingRule:
    def __init__(self, engine: DiscountEngine) -> None:
        self.engine = engine


class SessionCache:
    """Singleton reaching for a per-request connection, politely, via a Lazy."""

    def __init__(self, connection: Lazy[Connection]) -> None:
        self.connection = connection


class Dispatcher:
    def __init__(self, queue: Lazy[Ghost]) -> None:
        self.queue = queue


def build_app() -> LazyContainer:
    services = LazyCollection()
    services.instance(Config, Config())
    services.singleton(Clock)
    services.singleton(Mailer)
    services.singleton(OrderService)
    services.singleton(NotificationService)
    services.scoped(Connection)
    services.transient(ReportJob)
    return services.build()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    container = build_app()

    print("== a legitimate cycle, broken by one deferred edge ==")
    assert container.validate() == [], container.validate()
    orders = container.resolve(OrderService)
    assert NotificationService.built == 0, "the lazy side must not be constructed eagerly"
    assert orders.notifier.forced is False
    print(f"  resolve(OrderService) ok; NotificationService not built yet: {orders.notifier!r}")

    order_id = orders.place("o-1", "kettle")
    notifier = orders.notifier.get()
    assert notifier.orders is orders, "the cycle must close onto the same instance"
    assert NotificationService.built == 1
    assert notifier.mailer.sent == ["order o-1: kettle"], notifier.mailer.sent
    print(f"  place({order_id!r}) forced the lazy: notifier.orders is orders -> "
          f"{notifier.orders is orders}, mail={notifier.mailer.sent}")

    orders.place("o-2", "toaster")
    assert NotificationService.built == 1, "Lazy.get memoises; one instance per injection site"
    assert container.resolve(OrderService) is orders, "singleton lifetime is unchanged"
    print(f"  second place: still {NotificationService.built} NotificationService built")

    print("\n== an eager cycle is still fatal ==")
    eager = LazyCollection()
    eager.transient(Alpha)
    eager.transient(Beta)
    eager_container = eager.build()
    problems = eager_container.validate()
    assert len(problems) == 1, problems  # one defect, one line — not one per participating key
    assert problems[0] == "CircularDependencyError: Alpha -> Beta -> Alpha", problems[0]
    print(f"  {problems[0]}")

    print("\n== a lazy cycle with nothing cached on it ==")
    transient_cycle = LazyCollection()
    transient_cycle.transient(DiscountEngine)
    transient_cycle.transient(PricingRule)
    unsound = transient_cycle.build()
    problems = unsound.validate()
    assert len(problems) == 1, problems
    assert problems[0].startswith(
        "DeferredCycleError: DiscountEngine -> PricingRule -> DiscountEngine"), problems[0]
    print(f"  {problems[0]}")

    # Ignore the report and watch what the old container would have shipped: forcing does not
    # raise, it just hands back a *different* DiscountEngine. This is the silent failure the
    # check exists to catch.
    engine = unsound.resolve(DiscountEngine)
    assert DiscountEngine.built == 1
    rule = engine.rule.get()
    assert rule.engine is not engine, "this is the bug: the cycle did not close"
    assert DiscountEngine.built == 2, DiscountEngine.built
    assert engine.rule.get() is rule, "memoised, so one force is one extra copy"
    assert DiscountEngine.built == 2, DiscountEngine.built
    unsound.resolve(DiscountEngine).rule.get()
    assert DiscountEngine.built == 4, DiscountEngine.built
    print(f"  forcing it anyway: rule.engine is engine -> {rule.engine is engine}, "
          f"DiscountEngine instances={DiscountEngine.built} (one extra copy per force)")

    print("\n== deferral does not hide a missing binding or a captive dependency ==")
    ghosted = LazyCollection()
    ghosted.singleton(Dispatcher)
    problems = ghosted.build().validate()
    assert problems == ["Dispatcher: UnregisteredServiceError: Ghost "
                        "(lazily needed by Dispatcher.queue)"], problems
    print(f"  {problems[0]}")

    captive = LazyCollection()
    captive.instance(Config, Config())
    captive.scoped(Connection)
    captive.singleton(SessionCache)
    problems = captive.build().validate()
    assert len(problems) == 1 and problems[0].startswith(
        "SessionCache: CaptiveDependencyError"), problems
    print(f"  {problems[0]}")

    print("\n== what stays deferred: timing, and it raises ==")
    with container.scope("request-1") as scope:
        job = scope.resolve(ReportJob)
        assert job.connection.forced is False
        assert job.render() == "report on conn#1", job.render()
        print(f"  inside the scope: {job.render()}")
        escaped = scope.resolve(ReportJob)  # never forced; leaves with the scope closed under it

    try:
        escaped.render()
        raise AssertionError("expected LazyForceError")
    except LazyForceError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    # And a Lazy cannot smuggle a scoped service past the root guarantee either.
    root_job = container.resolve(ReportJob)
    try:
        root_job.render()
        raise AssertionError("expected ScopeRequiredError")
    except ScopeRequiredError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
