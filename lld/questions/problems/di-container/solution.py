"""Dependency injection container: lifetimes, constructor injection, cycle detection.

The central abstraction is the Registration — a service key bound to a Provider and a Lifetime.
The Container resolves a key by reading the implementation's constructor type hints, recursively
resolving each parameter, and caching the instance according to its lifetime.
Patterns: Registry (ServiceCollection), Strategy (Provider: type/factory/instance),
Builder (ServiceCollection.build), Template Method (Resolver/_DryRunResolver share the walk).
"""

from __future__ import annotations

import inspect
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Iterator

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ContainerError(Exception):
    """Base for every container failure, so callers can catch one thing."""


class UnregisteredServiceError(ContainerError):
    """Asked for a key nobody registered."""


class CircularDependencyError(ContainerError):
    """A -> B -> A. Carries the full chain because that is what you need to fix it."""

    def __init__(self, chain: list[str]) -> None:
        super().__init__(" -> ".join(chain))
        self.chain = chain


class UnresolvableParameterError(ContainerError):
    """A constructor parameter has no type hint, no default, and no registration."""


class ScopeRequiredError(ContainerError):
    """A scoped service was requested from the root container."""


class DuplicateRegistrationError(ContainerError):
    """Registering the same key twice without an explicit override."""


# ---------------------------------------------------------------------------
# Lifetimes and registrations
# ---------------------------------------------------------------------------


class Lifetime(Enum):
    """How long an instance lives, and therefore who is allowed to share it."""

    TRANSIENT = "transient"  # new instance per resolve
    SINGLETON = "singleton"  # one instance per container, for the process lifetime
    SCOPED = "scoped"  # one instance per scope (per request, per job, per transaction)


class Provider(ABC):
    """Strategy for producing an instance once the container has decided to build one."""

    @abstractmethod
    def provide(self, resolver: "Resolver") -> Any: ...

    @property
    @abstractmethod
    def description(self) -> str: ...


class TypeProvider(Provider):
    """Builds by calling the implementation type, injecting its constructor parameters."""

    def __init__(self, implementation: type) -> None:
        self.implementation = implementation

    def provide(self, resolver: "Resolver") -> Any:
        return resolver.construct(self.implementation)

    @property
    def description(self) -> str:
        return f"type {self.implementation.__name__}"


class FactoryProvider(Provider):
    """Escape hatch for objects that need configuration the container cannot infer."""

    def __init__(self, factory: Callable[["Resolver"], Any], label: str = "factory") -> None:
        self._factory = factory
        self._label = label

    def provide(self, resolver: "Resolver") -> Any:
        return self._factory(resolver)

    @property
    def description(self) -> str:
        return self._label


class InstanceProvider(Provider):
    """Pre-built object handed to the container; always a singleton in practice."""

    def __init__(self, instance: Any) -> None:
        self.instance = instance

    def provide(self, resolver: "Resolver") -> Any:
        return self.instance

    @property
    def description(self) -> str:
        return f"instance {type(self.instance).__name__}"


@dataclass(frozen=True, slots=True)
class Registration:
    """The unit of configuration: a key, how to build it, and how long it lives."""

    key: type
    provider: Provider
    lifetime: Lifetime

    def __str__(self) -> str:
        return f"{self.key.__name__} <- {self.provider.description} ({self.lifetime.value})"


# ---------------------------------------------------------------------------
# Service collection: registration DSL, separate from resolution
# ---------------------------------------------------------------------------


class ServiceCollection:
    """Mutable registration phase. Deliberately a different object from the Container so
    that configuration is finished before the first resolve — a container you can mutate
    while resolving is a container with a race in it."""

    def __init__(self) -> None:
        self._registrations: dict[type, Registration] = {}

    def __len__(self) -> int:
        return len(self._registrations)

    def __iter__(self) -> Iterator[Registration]:
        return iter(self._registrations.values())

    def _add(self, key: type, provider: Provider, lifetime: Lifetime,
             override: bool) -> "ServiceCollection":
        if key in self._registrations and not override:
            raise DuplicateRegistrationError(key.__name__)
        self._registrations[key] = Registration(key, provider, lifetime)
        return self

    def transient(self, key: type, implementation: type | None = None,
                  override: bool = False) -> "ServiceCollection":
        return self._add(key, TypeProvider(implementation or key), Lifetime.TRANSIENT, override)

    def singleton(self, key: type, implementation: type | None = None,
                  override: bool = False) -> "ServiceCollection":
        return self._add(key, TypeProvider(implementation or key), Lifetime.SINGLETON, override)

    def scoped(self, key: type, implementation: type | None = None,
               override: bool = False) -> "ServiceCollection":
        return self._add(key, TypeProvider(implementation or key), Lifetime.SCOPED, override)

    def instance(self, key: type, obj: Any, override: bool = False) -> "ServiceCollection":
        return self._add(key, InstanceProvider(obj), Lifetime.SINGLETON, override)

    def factory(self, key: type, factory: Callable[["Resolver"], Any],
                lifetime: Lifetime = Lifetime.TRANSIENT,
                override: bool = False) -> "ServiceCollection":
        return self._add(key, FactoryProvider(factory, f"factory<{key.__name__}>"),
                         lifetime, override)

    def build(self) -> "Container":
        return Container(dict(self._registrations))


# ---------------------------------------------------------------------------
# Resolver: one per resolve() call, carries the cycle-detection stack
# ---------------------------------------------------------------------------


class Resolver:
    """A single resolution in progress. Owning the in-flight stack here (rather than on the
    container) is what makes the container re-entrant across threads without a giant lock."""

    def __init__(self, scope: "Scope") -> None:
        self._scope = scope
        self._stack: list[type] = []

    def resolve(self, key: type) -> Any:
        if key in self._stack:
            chain = [k.__name__ for k in self._stack] + [key.__name__]
            raise CircularDependencyError(chain)
        self._stack.append(key)
        try:
            return self._scope.get_or_create(key, self)
        finally:
            self._stack.pop()

    def construct(self, implementation: type) -> Any:
        """Constructor injection: read the __init__ type hints and resolve each one.

        eval_str=True matters: under `from __future__ import annotations` every annotation
        is a string, so without it every `knows(annotation)` check would miss. Note the
        corollary — a hand-quoted forward reference (`x: "Foo"`) evaluates to the *string*
        "Foo", so with PEP 563 in force you must write forward references unquoted."""
        signature = inspect.signature(implementation.__init__, eval_str=True)
        kwargs: dict[str, Any] = {}
        for name, param in list(signature.parameters.items())[1:]:  # skip self
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            annotation = param.annotation
            if annotation is inspect.Parameter.empty:
                if param.default is inspect.Parameter.empty:
                    raise UnresolvableParameterError(
                        f"{implementation.__name__}.__init__ parameter {name!r} has no type hint")
                continue
            if not self._scope.knows(annotation):
                if param.default is not inspect.Parameter.empty:
                    continue  # unregistered but defaulted: let the constructor decide
                raise UnregisteredServiceError(
                    f"{getattr(annotation, '__name__', annotation)} "
                    f"(needed by {implementation.__name__}.{name})")
            kwargs[name] = self.resolve(annotation)
        return implementation(**kwargs)


# ---------------------------------------------------------------------------
# Scopes
# ---------------------------------------------------------------------------


class Scope:
    """One lifetime boundary — typically a request. Singletons live on the root container;
    scoped instances live here; transients live nowhere.

    The lock protects the two caches. It is a plain Lock, not an RLock, because
    `get_or_create` releases it before recursing into dependent resolutions: holding it
    across construction would serialise the whole object graph and deadlock on nesting."""

    def __init__(self, container: "Container", name: str) -> None:
        self._container = container
        self.name = name
        self._instances: dict[type, Any] = {}
        self._lock = threading.Lock()
        self.closed = False

    def knows(self, key: Any) -> bool:
        return self._container.knows(key)

    def resolve(self, key: type) -> Any:
        return Resolver(self).resolve(key)

    def get_or_create(self, key: type, resolver: Resolver) -> Any:
        registration = self._container.registration_for(key)
        if registration.lifetime is Lifetime.TRANSIENT:
            return registration.provider.provide(resolver)
        cache, lock = ((self._instances, self._lock)
                       if registration.lifetime is Lifetime.SCOPED
                       else self._container.singleton_cache())
        with lock:
            if key in cache:
                return cache[key]
        # Build outside the lock, then publish. Two threads racing on the same key may both
        # build; setdefault makes exactly one instance win, which is the invariant that
        # matters. Holding the lock across construction would deadlock on nested resolves.
        instance = registration.provider.provide(resolver)
        with lock:
            return cache.setdefault(key, instance)

    def close(self) -> None:
        for instance in reversed(list(self._instances.values())):
            closer = getattr(instance, "close", None)
            if callable(closer):
                closer()
        self._instances.clear()
        self.closed = True

    def __enter__(self) -> "Scope":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Container
# ---------------------------------------------------------------------------


class Container:
    """Immutable, thread-safe root. Holds the registration table and the singleton cache;
    hands out scopes for everything shorter-lived."""

    def __init__(self, registrations: dict[type, Registration]) -> None:
        self._registrations = registrations
        self._singletons: dict[type, Any] = {}
        self._singleton_lock = threading.Lock()
        self._root_scope = Scope(self, "root")

    def singleton_cache(self) -> tuple[dict[type, Any], threading.Lock]:
        return self._singletons, self._singleton_lock

    def knows(self, key: Any) -> bool:
        return isinstance(key, type) and key in self._registrations

    def registration_for(self, key: type) -> Registration:
        try:
            return self._registrations[key]
        except KeyError as exc:
            raise UnregisteredServiceError(getattr(key, "__name__", str(key))) from exc

    def resolve(self, key: type) -> Any:
        registration = self.registration_for(key)
        if registration.lifetime is Lifetime.SCOPED:
            raise ScopeRequiredError(
                f"{key.__name__} is scoped; resolve it inside `with container.scope():`")
        return self._root_scope.resolve(key)

    def scope(self, name: str = "request") -> Scope:
        return Scope(self, name)

    def validate(self) -> list[str]:
        """Fail fast at startup: walk every registration and report what cannot be built.
        Far better than discovering a missing binding on a production request."""
        problems: list[str] = []
        for registration in self._registrations.values():
            if not isinstance(registration.provider, TypeProvider):
                continue
            try:
                _DryRunResolver(self).resolve(registration.key)
            except ContainerError as exc:
                problems.append(f"{registration.key.__name__}: {type(exc).__name__}: {exc}")
        return problems

    def describe(self) -> list[str]:
        return sorted(str(r) for r in self._registrations.values())


class _DryRunResolver(Resolver):
    """Walks the dependency graph without instantiating anything, so `validate` cannot
    trigger side effects in constructors."""

    def __init__(self, container: Container) -> None:
        super().__init__(container.scope("dry-run"))
        self._container = container

    def resolve(self, key: type) -> Any:
        if key in self._stack:
            raise CircularDependencyError([k.__name__ for k in self._stack] + [key.__name__])
        registration = self._container.registration_for(key)
        self._stack.append(key)
        try:
            if isinstance(registration.provider, TypeProvider):
                self.construct(registration.provider.implementation)
            return None
        finally:
            self._stack.pop()

    def construct(self, implementation: type) -> Any:
        signature = inspect.signature(implementation.__init__, eval_str=True)
        for name, param in list(signature.parameters.items())[1:]:
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            annotation = param.annotation
            if annotation is inspect.Parameter.empty or not self._container.knows(annotation):
                if param.default is inspect.Parameter.empty:
                    raise UnregisteredServiceError(
                        f"{getattr(annotation, '__name__', annotation)} "
                        f"(needed by {implementation.__name__}.{name})")
                continue
            self.resolve(annotation)
        return None


# ---------------------------------------------------------------------------
# Demo application graph
# ---------------------------------------------------------------------------


class Config:
    def __init__(self) -> None:
        self.dsn = "postgres://localhost/app"


class Clock:
    def __init__(self) -> None:
        self.ticks = 0

    def now(self) -> int:
        self.ticks += 1
        return self.ticks


class Connection:
    """Scoped: one per request, closed when the scope exits."""

    counter = 0

    def __init__(self, config: Config) -> None:
        Connection.counter += 1
        self.id = Connection.counter
        self.dsn = config.dsn
        self.open = True

    def close(self) -> None:
        self.open = False


class UserRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection


class AuditLog:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.entries: list[str] = []

    def record(self, message: str) -> None:
        self.entries.append(f"t{self.clock.now()}: {message}")


class UserService:
    def __init__(self, repository: UserRepository, audit: AuditLog) -> None:
        self.repository = repository
        self.audit = audit

    def rename(self, name: str) -> str:
        self.audit.record(f"rename -> {name} on conn#{self.repository.connection.id}")
        return name


# Two classes that depend on each other, for the cycle-detection case.
class Alpha:
    def __init__(self, beta: Beta) -> None:
        self.beta = beta


class Beta:
    def __init__(self, alpha: Alpha) -> None:
        self.alpha = alpha


class Orphan:
    """Depends on something nobody registered — caught by validate()."""

    def __init__(self, missing: Ghost) -> None:
        self.missing = missing


class Ghost:
    pass


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_container() -> Container:
    services = ServiceCollection()
    services.instance(Config, Config())          # pre-built object
    services.singleton(Clock)                    # container-built, one per process
    services.scoped(Connection)                  # one per scope
    services.transient(UserRepository)           # one per resolve
    # Factory provider: the escape hatch for anything the constructor cannot express.
    services.factory(AuditLog, lambda r: AuditLog(r.resolve(Clock)), Lifetime.SINGLETON)
    services.transient(UserService)
    return services.build()


def demo() -> None:
    container = build_container()
    print("== registrations ==")
    for line in container.describe():
        print(f"  {line}")

    print("\n== validation at startup ==")
    assert container.validate() == [], container.validate()
    print("  every registration is constructible: 0 problems")

    print("\n== lifetimes ==")
    with container.scope("request-1") as scope1:
        svc_a = scope1.resolve(UserService)
        svc_b = scope1.resolve(UserService)
        assert svc_a is not svc_b, "transient must produce a new instance"
        assert svc_a.audit is svc_b.audit, "singleton must be shared"
        assert svc_a.repository is not svc_b.repository, "transient repo"
        assert svc_a.repository.connection is svc_b.repository.connection, "scoped connection"
        conn1 = svc_a.repository.connection
        print(f"  transient UserService: two resolves -> distinct objects ({svc_a is not svc_b})")
        print(f"  singleton AuditLog:    shared ({svc_a.audit is svc_b.audit})")
        print(f"  scoped Connection:     conn#{conn1.id} shared within request-1")
        print(f"  UserService.rename -> {svc_a.rename('ada')!r}")

    assert not conn1.open, "leaving the scope must close scoped instances"
    print(f"  scope exit closed conn#{conn1.id}: open={conn1.open}")

    with container.scope("request-2") as scope2:
        conn2 = scope2.resolve(UserService).repository.connection
        assert conn2 is not conn1 and conn2.id == conn1.id + 1
        print(f"  request-2 got a fresh conn#{conn2.id}")
        # Singletons cross scope boundaries; that is the entire difference.
        assert scope2.resolve(AuditLog) is svc_a.audit
        print(f"  AuditLog is the same object across scopes: entries={svc_a.audit.entries}")

    print("\n== scoped service requested from the root ==")
    try:
        container.resolve(Connection)
        raise AssertionError("expected ScopeRequiredError")
    except ScopeRequiredError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\n== cycle detection ==")
    cyclic = ServiceCollection()
    cyclic.transient(Alpha)
    cyclic.transient(Beta)
    cyclic_container = cyclic.build()
    problems = cyclic_container.validate()
    assert len(problems) == 2, problems
    print(f"  validate() reported {len(problems)} problems:")
    for problem in problems:
        print(f"    {problem}")
    try:
        cyclic_container.resolve(Alpha)
        raise AssertionError("expected CircularDependencyError")
    except CircularDependencyError as exc:
        assert exc.chain == ["Alpha", "Beta", "Alpha"], exc.chain
        print(f"  resolve(Alpha) raised with chain {exc.chain}")

    print("\n== missing binding ==")
    broken = ServiceCollection()
    broken.transient(Orphan)
    broken_container = broken.build()
    problems = broken_container.validate()
    assert problems and "Ghost" in problems[0], problems
    print(f"  {problems[0]}")

    print("\n== duplicate registration ==")
    dup = ServiceCollection()
    dup.singleton(Config)
    try:
        dup.singleton(Config)
        raise AssertionError("expected DuplicateRegistrationError")
    except DuplicateRegistrationError as exc:
        print(f"  DuplicateRegistrationError: {exc}")
    dup.singleton(Config, override=True)
    print(f"  explicit override accepted: {len(dup)} registration(s)")

    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
