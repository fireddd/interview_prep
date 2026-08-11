"""AOP framework: join points, pointcut matching, and before/after/around advice weaving.

The central abstraction is the JoinPoint — one identified method call — plus an Advisor pairing
a Pointcut (which join points to match) with Advice (what to do there). A ProxyFactory weaves
matching advice into an interceptor chain around the target object.
Patterns: Proxy (AopProxy via __getattr__), Chain of Responsibility (interceptor chain),
Strategy (Pointcut, Advice), Composite (And/Or/NotPointcut), Registry (AspectRegistry).
"""

from __future__ import annotations

import functools
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class AopError(Exception):
    """Base for weaving and advice failures."""


class NoSuchJoinPointError(AopError):
    """Asked to weave a method the target does not have."""


# ---------------------------------------------------------------------------
# Join point: the single unit of "somewhere advice can run"
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class JoinPoint:
    """One method invocation on one target. Mutable in exactly one place — `args`/`kwargs`
    may be rewritten by around advice before proceed, which is how argument transformation
    works — but the identity fields are read-only by convention."""

    target: Any
    method_name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    annotations: frozenset[str] = frozenset()

    @property
    def signature(self) -> str:
        return f"{type(self.target).__name__}.{self.method_name}"


# ---------------------------------------------------------------------------
# Pointcuts (Strategy + Composite)
# ---------------------------------------------------------------------------


class Pointcut(ABC):
    """Predicate over join points. Composable so that expression-language pointcuts
    ("execution(* service.*(..)) && @annotation(Transactional)") have a structural
    equivalent instead of a string parser."""

    @abstractmethod
    def matches(self, join_point: JoinPoint) -> bool: ...

    def __and__(self, other: "Pointcut") -> "Pointcut":
        return AndPointcut(self, other)

    def __or__(self, other: "Pointcut") -> "Pointcut":
        return OrPointcut(self, other)

    def __invert__(self) -> "Pointcut":
        return NotPointcut(self)


class MethodNamePointcut(Pointcut):
    """Glob-ish matching on the fully qualified `Class.method` signature."""

    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        self._regex = re.compile(pattern.replace(".", r"\.").replace("*", r"[^.]*") + r"\Z")

    def matches(self, join_point: JoinPoint) -> bool:
        return bool(self._regex.match(join_point.signature))

    def __repr__(self) -> str:
        return f"method({self.pattern!r})"


class AnnotationPointcut(Pointcut):
    """Matches methods tagged with `@annotate("transactional")`. Annotation-driven
    pointcuts are what make AOP survive refactoring: renaming a method does not silently
    drop its transaction."""

    def __init__(self, annotation: str) -> None:
        self.annotation = annotation

    def matches(self, join_point: JoinPoint) -> bool:
        return self.annotation in join_point.annotations

    def __repr__(self) -> str:
        return f"annotation({self.annotation!r})"


class ArgumentPointcut(Pointcut):
    """Matches on the call itself, not just its shape — e.g. only large withdrawals."""

    def __init__(self, predicate: Callable[[JoinPoint], bool], label: str) -> None:
        self._predicate = predicate
        self.label = label

    def matches(self, join_point: JoinPoint) -> bool:
        return self._predicate(join_point)

    def __repr__(self) -> str:
        return f"args({self.label})"


class AndPointcut(Pointcut):
    def __init__(self, *parts: Pointcut) -> None:
        self.parts = parts

    def matches(self, join_point: JoinPoint) -> bool:
        return all(p.matches(join_point) for p in self.parts)

    def __repr__(self) -> str:
        return "(" + " && ".join(map(repr, self.parts)) + ")"


class OrPointcut(Pointcut):
    def __init__(self, *parts: Pointcut) -> None:
        self.parts = parts

    def matches(self, join_point: JoinPoint) -> bool:
        return any(p.matches(join_point) for p in self.parts)

    def __repr__(self) -> str:
        return "(" + " || ".join(map(repr, self.parts)) + ")"


class NotPointcut(Pointcut):
    def __init__(self, part: Pointcut) -> None:
        self.part = part

    def matches(self, join_point: JoinPoint) -> bool:
        return not self.part.matches(join_point)

    def __repr__(self) -> str:
        return f"!{self.part!r}"


# ---------------------------------------------------------------------------
# Advice (Strategy). Around is the primitive; the rest are conveniences on top.
# ---------------------------------------------------------------------------


class Advice(ABC):
    """Every advice kind reduces to `invoke(join_point, proceed)`. Before/after/throws are
    written in terms of it, which keeps the interceptor chain uniform: one link type."""

    @abstractmethod
    def invoke(self, join_point: JoinPoint, proceed: Callable[[], Any]) -> Any: ...

    @property
    def label(self) -> str:
        return type(self).__name__


class BeforeAdvice(Advice):
    def __init__(self, action: Callable[[JoinPoint], None], label: str = "before") -> None:
        self._action = action
        self._label = label

    def invoke(self, join_point: JoinPoint, proceed: Callable[[], Any]) -> Any:
        self._action(join_point)
        return proceed()

    @property
    def label(self) -> str:
        return self._label


class AfterReturningAdvice(Advice):
    """Runs only on success. Deliberately cannot change the return value — use around for
    that, so a reader can tell at a glance which advice may rewrite results."""

    def __init__(self, action: Callable[[JoinPoint, Any], None], label: str = "after") -> None:
        self._action = action
        self._label = label

    def invoke(self, join_point: JoinPoint, proceed: Callable[[], Any]) -> Any:
        result = proceed()
        self._action(join_point, result)
        return result

    @property
    def label(self) -> str:
        return self._label


class AfterThrowingAdvice(Advice):
    """Observes an exception and re-raises it. Swallowing here would be a bug factory."""

    def __init__(self, action: Callable[[JoinPoint, BaseException], None],
                 label: str = "throws") -> None:
        self._action = action
        self._label = label

    def invoke(self, join_point: JoinPoint, proceed: Callable[[], Any]) -> Any:
        try:
            return proceed()
        except Exception as exc:
            self._action(join_point, exc)
            raise

    @property
    def label(self) -> str:
        return self._label


class AroundAdvice(Advice):
    """Full control: may skip proceed entirely (caching), call it repeatedly (retry), or
    rewrite arguments and results."""

    def __init__(self, action: Callable[[JoinPoint, Callable[[], Any]], Any],
                 label: str = "around") -> None:
        self._action = action
        self._label = label

    def invoke(self, join_point: JoinPoint, proceed: Callable[[], Any]) -> Any:
        return self._action(join_point, proceed)

    @property
    def label(self) -> str:
        return self._label


# ---------------------------------------------------------------------------
# Concrete aspects worth having in the file
# ---------------------------------------------------------------------------


class Order(IntEnum):
    """Lower runs further out. Named constants beat magic integers when two teams add
    aspects independently and both assume they run first."""

    OUTERMOST = 0
    LOGGING = 10
    TRANSACTION = 20
    RETRY = 30
    CACHE = 40
    TIMING = 50


class TracingAspect:
    """Records entry and exit, indented by depth, so nested advice is visible."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self._depth = 0

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            self.lines.append(f"{'  ' * self._depth}-> {jp.signature}{jp.args}")
            self._depth += 1
            try:
                result = proceed()
            except Exception as exc:
                self._depth -= 1
                self.lines.append(f"{'  ' * self._depth}!! {jp.signature} raised {exc!r}")
                raise
            self._depth -= 1
            self.lines.append(f"{'  ' * self._depth}<- {jp.signature} = {result!r}")
            return result

        return AroundAdvice(around, "tracing")


class RetryAspect:
    """Calls proceed again on failure. This is why around advice exists: no before/after
    combination can re-invoke the target."""

    def __init__(self, attempts: int = 3, sleeper: Callable[[float], None] = time.sleep) -> None:
        self.attempts = attempts
        self._sleep = sleeper
        self.retries = 0

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            last: Exception | None = None
            for attempt in range(1, self.attempts + 1):
                try:
                    return proceed()
                except Exception as exc:
                    last, self.retries = exc, self.retries + (1 if attempt < self.attempts else 0)
                    if attempt < self.attempts:
                        self._sleep(0.001 * attempt)
            raise last  # type: ignore[misc]

        return AroundAdvice(around, "retry")


class CachingAspect:
    """Skips proceed entirely on a hit — the other thing only around advice can do."""

    def __init__(self) -> None:
        self.store: dict[tuple[int, str, tuple[Any, ...]], Any] = {}
        self.hits = 0

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            # The target's identity is part of the key. Omitting it is the classic aspect
            # bug: one aspect instance is shared by every proxy, so two objects of the same
            # class would serve each other's cached results.
            key = (id(jp.target), jp.signature, jp.args)
            if key in self.store:
                self.hits += 1
                return self.store[key]
            result = proceed()
            self.store[key] = result
            return result

        return AroundAdvice(around, "cache")


class TransactionAspect:
    """The canonical AOP example: begin, commit on success, roll back on failure."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            self.events.append(f"BEGIN {jp.signature}")
            try:
                result = proceed()
            except Exception:
                self.events.append(f"ROLLBACK {jp.signature}")
                raise
            self.events.append(f"COMMIT {jp.signature}")
            return result

        return AroundAdvice(around, "transaction")


# ---------------------------------------------------------------------------
# Advisor + registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Advisor:
    """A pointcut plus the advice to run where it matches, plus an explicit order."""

    pointcut: Pointcut
    advice: Advice
    order: int = Order.OUTERMOST

    def __str__(self) -> str:
        return f"{self.advice.label} @ {self.pointcut!r} (order {self.order})"


class AspectRegistry:
    """Holds advisors and answers 'which advice applies to this join point'.
    Sorted by order so weaving is deterministic regardless of registration sequence."""

    def __init__(self) -> None:
        self._advisors: list[Advisor] = []

    def register(self, advisor: Advisor) -> "AspectRegistry":
        self._advisors.append(advisor)
        self._advisors.sort(key=lambda a: a.order)
        return self

    def __iter__(self) -> Iterator[Advisor]:
        return iter(self._advisors)

    def advice_for(self, join_point: JoinPoint) -> list[Advice]:
        return [a.advice for a in self._advisors if a.pointcut.matches(join_point)]


# ---------------------------------------------------------------------------
# Annotations on target methods
# ---------------------------------------------------------------------------


def annotate(*names: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Attaches metadata a pointcut can match on, without the method knowing what will
    match it. `@annotate("transactional")` is the whole coupling surface."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        existing = getattr(fn, "__aop_annotations__", frozenset())
        fn.__aop_annotations__ = existing | frozenset(names)  # type: ignore[attr-defined]
        return fn

    return decorator


def annotations_of(target: Any, method_name: str) -> frozenset[str]:
    method = getattr(type(target), method_name, None)
    return getattr(method, "__aop_annotations__", frozenset())


# ---------------------------------------------------------------------------
# Weaving
# ---------------------------------------------------------------------------


class InterceptorChain:
    """Chain of Responsibility built by folding advice into nested closures. The innermost
    link is the real method; each advice wraps the one after it, so the first advice in the
    list is the outermost frame and its 'after' code runs last."""

    def __init__(self, join_point: JoinPoint, advice: Sequence[Advice],
                 terminal: Callable[[], Any]) -> None:
        self._join_point = join_point
        self._advice = list(advice)
        self._terminal = terminal

    def proceed(self) -> Any:
        chain = self._terminal
        for advice in reversed(self._advice):
            chain = self._link(advice, chain)
        return chain()

    def _link(self, advice: Advice, nxt: Callable[[], Any]) -> Callable[[], Any]:
        return lambda: advice.invoke(self._join_point, nxt)


class AopProxy:
    """Dynamic proxy. `__getattr__` intercepts attribute access, so the caller keeps using
    the object exactly as before — that transparency is the point of the Proxy pattern.
    Advice lookup is cached per method name because pointcut matching is pure with respect
    to the signature; argument-sensitive pointcuts are evaluated per call inside the chain."""

    def __init__(self, target: Any, registry: AspectRegistry) -> None:
        object.__setattr__(self, "_target", target)
        object.__setattr__(self, "_registry", registry)
        object.__setattr__(self, "_woven", {})

    @property
    def target(self) -> Any:
        return object.__getattribute__(self, "_target")

    def __getattr__(self, name: str) -> Any:
        target = object.__getattribute__(self, "_target")
        attribute = getattr(target, name)
        if not callable(attribute):
            return attribute
        cache: dict[str, Callable[..., Any]] = object.__getattribute__(self, "_woven")
        if name not in cache:
            cache[name] = self._weave(name, attribute)
        return cache[name]

    def _weave(self, name: str, method: Callable[..., Any]) -> Callable[..., Any]:
        target = object.__getattribute__(self, "_target")
        registry: AspectRegistry = object.__getattribute__(self, "_registry")
        tags = annotations_of(target, name)

        @functools.wraps(method)
        def invoke(*args: Any, **kwargs: Any) -> Any:
            join_point = JoinPoint(target, name, args, kwargs, tags)
            advice = registry.advice_for(join_point)
            # Re-read args from the join point so around advice can rewrite them.
            terminal = lambda: method(*join_point.args, **join_point.kwargs)
            return InterceptorChain(join_point, advice, terminal).proceed()

        return invoke

    def __repr__(self) -> str:
        return f"AopProxy({object.__getattribute__(self, '_target')!r})"


class ProxyFactory:
    """Builds proxies and reports what got woven, which is the thing you actually want to
    inspect when an aspect mysteriously does not fire."""

    def __init__(self, registry: AspectRegistry) -> None:
        self._registry = registry

    def wrap(self, target: Any) -> AopProxy:
        return AopProxy(target, self._registry)

    def explain(self, target: Any, method_name: str, *args: Any) -> list[str]:
        if not callable(getattr(target, method_name, None)):
            raise NoSuchJoinPointError(f"{type(target).__name__}.{method_name}")
        jp = JoinPoint(target, method_name, args, {}, annotations_of(target, method_name))
        return [str(a) for a in self._registry if a.pointcut.matches(jp)]


# ---------------------------------------------------------------------------
# Target object under advice
# ---------------------------------------------------------------------------


class FlakyGateway:
    """Fails the first `fail_times` calls, then succeeds. Deterministic, no randomness."""

    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls = 0

    def charge(self, amount: int) -> str:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError(f"gateway down (attempt {self.calls})")
        return f"charged {amount}"


@dataclass
class AccountService:
    balance: int = 100
    gateway: FlakyGateway = field(default_factory=FlakyGateway)

    @annotate("transactional")
    def withdraw(self, amount: int) -> int:
        if amount > self.balance:
            raise ValueError(f"insufficient funds: {amount} > {self.balance}")
        self.balance -= amount
        return self.balance

    @annotate("transactional", "audited")
    def pay(self, amount: int) -> str:
        # Order matters under retry advice: the remote call goes first so a failed attempt
        # leaves no local side effect. Advice cannot make a non-idempotent method safe.
        receipt = self.gateway.charge(amount)
        self.balance -= amount
        return receipt

    def statement(self) -> str:  # deliberately un-annotated
        return f"balance={self.balance}"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    tracing, transaction = TracingAspect(), TransactionAspect()
    retry = RetryAspect(attempts=3, sleeper=lambda _: None)  # injected no-op clock
    cache = CachingAspect()
    audit: list[str] = []

    registry = AspectRegistry()
    registry.register(Advisor(MethodNamePointcut("AccountService.*"), tracing.advice(),
                              Order.LOGGING))
    registry.register(Advisor(AnnotationPointcut("transactional"), transaction.advice(),
                              Order.TRANSACTION))
    registry.register(Advisor(MethodNamePointcut("AccountService.pay"), retry.advice(),
                              Order.RETRY))
    registry.register(Advisor(MethodNamePointcut("AccountService.statement"), cache.advice(),
                              Order.CACHE))
    registry.register(Advisor(
        AnnotationPointcut("audited") & ArgumentPointcut(lambda jp: jp.args[0] >= 50, "amount>=50"),
        BeforeAdvice(lambda jp: audit.append(f"LARGE {jp.signature}{jp.args}"), "audit"),
        Order.OUTERMOST))
    failures: list[str] = []
    registry.register(Advisor(
        MethodNamePointcut("AccountService.*") & ~MethodNamePointcut("AccountService.statement"),
        AfterThrowingAdvice(lambda jp, exc: failures.append(f"{jp.signature}: {exc}"), "alert"),
        Order.LOGGING))

    print("== registered advisors (sorted by order) ==")
    for advisor in registry:
        print(f"  {advisor}")

    factory = ProxyFactory(registry)
    service = AccountService(balance=100, gateway=FlakyGateway(fail_times=1))
    proxy = factory.wrap(service)

    print("\n== which advice applies where ==")
    for method, args in [("withdraw", (10,)), ("pay", (50,)), ("statement", ())]:
        applies = factory.explain(service, method, *args)
        print(f"  {method}{args}: {[a.split(' @ ')[0] for a in applies]}")
    assert factory.explain(service, "statement") == [str(a) for a in registry
                                                     if a.advice.label in ("tracing", "cache")]

    print("\n== happy path: transparent proxy, advice fires ==")
    assert proxy.withdraw(10) == 90
    print(f"  proxy.withdraw(10) -> {service.balance}")
    assert transaction.events == ["BEGIN AccountService.withdraw", "COMMIT AccountService.withdraw"]
    print(f"  transaction: {transaction.events}")

    print("\n== around advice re-invokes the target (retry) ==")
    result = proxy.pay(50)
    assert result == "charged 50" and service.gateway.calls == 2, service.gateway.calls
    print(f"  proxy.pay(50) -> {result!r} after {service.gateway.calls} gateway attempts")
    assert retry.retries == 1
    # Retry sits inside the transaction, so one transaction covers both attempts.
    assert transaction.events.count("BEGIN AccountService.pay") == 1, transaction.events
    print(f"  one BEGIN/COMMIT pair despite {retry.retries} retry: "
          f"{transaction.events[-2:]}")
    assert audit == ["LARGE AccountService.pay(50,)"], audit
    print(f"  argument-sensitive pointcut fired: {audit}")

    print("\n== around advice skips the target (cache) ==")
    first, second = proxy.statement(), proxy.statement()
    assert first == second and cache.hits == 1, (first, second, cache.hits)
    print(f"  two calls, {cache.hits} cache hit, result {first!r}")

    print("\n== failure propagates and rolls back ==")
    try:
        proxy.withdraw(10_000)
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        print(f"  withdraw(10000) raised {exc}")
    assert transaction.events[-1] == "ROLLBACK AccountService.withdraw", transaction.events
    print(f"  transaction: {transaction.events[-1]}")
    assert service.balance == 40, service.balance

    assert failures == ["AccountService.withdraw: insufficient funds: 10000 > 40"], failures
    print(f"  after-throwing advice recorded: {failures}")
    # The failed gateway attempt never reached it: retry (order 30) sits inside alert
    # (order 10) and swallowed the first ConnectionError by succeeding on the second try.
    assert not any("pay" in f for f in failures), failures
    print("  the retried gateway failure never surfaced (retry is inside the alert)")

    print("\n== a second proxy is isolated ==")
    plain = factory.wrap(AccountService(balance=7))
    assert plain.statement() == "balance=7" and cache.hits == 1, (plain.statement(), cache.hits)
    print(f"  second target's statement is not the first's cached value: {plain.statement()!r}")

    print("\n== trace showing nesting order ==")
    for line in tracing.lines[:6]:
        print(f"  {line}")
    assert tracing.lines[0].startswith("-> AccountService.withdraw")

    print("\n== weaving a method that does not exist ==")
    try:
        factory.explain(service, "transfer")
        raise AssertionError("expected NoSuchJoinPointError")
    except NoSuchJoinPointError as exc:
        print(f"  NoSuchJoinPointError: {exc}")

    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
