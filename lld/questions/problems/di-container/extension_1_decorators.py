"""Extension 1 (SDE-1) — Decorating a registered service.

Wrap an already-registered key so that `resolve(UserStore)` hands back
`CachingUsers(LoggingUsers(UserStore(...)))` without a single call site knowing that anything
changed. This is follow-up question 7 in the README, and it is the seam that makes AOP-style
interception possible.

The point of this tier is that it costs the container nothing. `Provider` is already the Strategy
seam for "where does this object come from", so a decorator is a provider that holds the
*previous* provider and constructs a wrapper around whatever it produced. Nothing in `Resolver`,
`Scope` or `Container` is touched. The one thing that is not open is the registration DSL: there
is no public "register an arbitrary Provider" verb, so `ServiceCollection` is *subclassed* to add
one method. That is the honest report — the provider hierarchy is open, the DSL is closed, and a
production container would expose `services.add(registration)`.

The trap to avoid: do not register the decorator with `TypeProvider` and let the container inject
its `inner` parameter by key. The key now points at the decorator, so the container would resolve
the decorator to build the decorator and you would get a `CircularDependencyError`. The inner edge
is satisfied by the provider chain, not by the registration table.

Client contract delta: none for the caller. `resolve(key)` still returns something that satisfies
`key`, with the key's registered lifetime unchanged — a scoped service decorated twice is still one
instance per scope. One caveat worth stating out loud: a decorated registration is no longer a
`TypeProvider`, so `validate()` skips it, exactly as it skips factories. Decoration buys
transparency at call sites and pays for it at the startup gate.

    python3 problems/di-container/extension_1_decorators.py
"""
from __future__ import annotations

import inspect
from typing import Any

from solution import (
    Clock,
    Config,
    Connection,
    ContainerError,
    Provider,
    Resolver,
    ServiceCollection,
    UnregisteredServiceError,
    UnresolvableParameterError,
)

EVENTS: list[str] = []


class DecoratorProvider(Provider):
    """Builds `decorator(inner=<previous provider's output>, ...other injected deps)`.

    Composition twice over: it composes with any Provider (type, factory, instance, or another
    DecoratorProvider), which is what makes decorators stack.
    """

    def __init__(self, key: type, decorator: type, inner: Provider) -> None:
        self._key = key
        self._decorator = decorator
        self._inner = inner

    def provide(self, resolver: Resolver) -> Any:
        inner_instance = self._inner.provide(resolver)
        signature = inspect.signature(self._decorator.__init__, eval_str=True)
        kwargs: dict[str, Any] = {}
        bound_inner = False
        for name, param in list(signature.parameters.items())[1:]:  # skip self
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            annotation = param.annotation
            if annotation is self._key and not bound_inner:
                kwargs[name] = inner_instance  # from the provider chain, never from the table
                bound_inner = True
                continue
            if annotation is inspect.Parameter.empty:
                if param.default is inspect.Parameter.empty:
                    raise UnresolvableParameterError(
                        f"{self._decorator.__name__}.__init__ parameter {name!r} has no type hint")
                continue
            try:
                kwargs[name] = resolver.resolve(annotation)
            except UnregisteredServiceError:
                if param.default is inspect.Parameter.empty:
                    raise
        if not bound_inner:
            raise ContainerError(
                f"{self._decorator.__name__} has no parameter annotated {self._key.__name__}; "
                f"a decorator must accept what it decorates")
        return self._decorator(**kwargs)

    @property
    def description(self) -> str:
        return f"{self._decorator.__name__} over {self._inner.description}"


class DecoratingCollection(ServiceCollection):
    """The registration DSL plus one verb. Subclassed, not edited."""

    def decorate(self, key: type, decorator: type) -> "DecoratingCollection":
        current = next((r for r in self if r.key is key), None)
        if current is None:
            raise UnregisteredServiceError(
                f"{key.__name__} (nothing registered to decorate)")
        self._add(key, DecoratorProvider(key, decorator, current.provider),
                  current.lifetime, True)
        return self


# ---------------------------------------------------------------------------
# Demo services
# ---------------------------------------------------------------------------


class UserStore:
    """The registration key and the real implementation. Scoped: it holds the request's
    connection."""

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.loads = 0

    def load(self, user_id: str) -> str:
        self.loads += 1
        return f"{user_id}@conn{self.connection.id}"

    def close(self) -> None:
        EVENTS.append("close UserStore")


class LoggingUsers(UserStore):
    def __init__(self, inner: UserStore) -> None:
        self.inner = inner
        self.lines: list[str] = []

    def load(self, user_id: str) -> str:
        self.lines.append(f"load {user_id}")
        return self.inner.load(user_id)

    def close(self) -> None:
        EVENTS.append("close LoggingUsers")
        self.inner.close()  # a decorator that swallows close() leaks its inner object


class CachingUsers(UserStore):
    def __init__(self, inner: UserStore, clock: Clock) -> None:
        self.inner = inner
        self.clock = clock
        self.cache: dict[str, str] = {}

    def load(self, user_id: str) -> str:
        if user_id not in self.cache:
            EVENTS.append(f"t{self.clock.now()} miss {user_id}")
            self.cache[user_id] = self.inner.load(user_id)
        return self.cache[user_id]

    def close(self) -> None:
        EVENTS.append("close CachingUsers")
        self.inner.close()


def main() -> None:
    services = DecoratingCollection()
    services.instance(Config, Config())
    services.singleton(Clock)
    services.scoped(Connection)
    services.scoped(UserStore)
    services.decorate(UserStore, LoggingUsers)   # inner
    services.decorate(UserStore, CachingUsers)   # outermost: last registered wins the outside
    container = services.build()

    print("== registrations ==")
    for line in container.describe():
        print(f"  {line}")

    # A decorated registration is opaque to the startup gate, like a factory. Say so, do not
    # pretend an empty list is proof.
    assert container.validate() == [], container.validate()
    print("\nvalidate(): 0 problems (and it never looked inside the decorator chain)")

    with container.scope("request-1") as scope:
        store = scope.resolve(UserStore)
        assert type(store) is CachingUsers, type(store)
        assert type(store.inner) is LoggingUsers, type(store.inner)
        real = store.inner.inner
        assert type(real) is UserStore, type(real)
        print(f"\nresolve(UserStore) -> {type(store).__name__}"
              f"({type(store.inner).__name__}({type(real).__name__}))")

        # The decorated registration keeps the key's lifetime: still one per scope.
        assert scope.resolve(UserStore) is store

        # The decorator's own dependency came from the container: the process-wide Clock.
        assert store.clock is container.resolve(Clock)

        conn_id = real.connection.id
        assert conn_id == 1, conn_id
        assert store.load("ada") == "ada@conn1"
        assert store.load("ada") == "ada@conn1"
        assert real.loads == 1, real.loads          # second call served from the cache
        assert store.inner.lines == ["load ada"], store.inner.lines
        assert EVENTS == ["t1 miss ada"], EVENTS
        print(f"  two loads, one hit the real store (loads={real.loads}), log={store.inner.lines}")

        connection = real.connection

    # Scope exit disposes in reverse creation order: the store was created after its connection,
    # so the whole decorator chain closes first, then the connection underneath it.
    assert EVENTS == ["t1 miss ada", "close CachingUsers", "close LoggingUsers",
                      "close UserStore"], EVENTS
    assert connection.open is False
    print(f"  scope exit closed the chain: {EVENTS[1:]} then conn#{connection.id}")

    # Decorating something unregistered is an error, not a silent registration.
    try:
        DecoratingCollection().decorate(UserStore, CachingUsers)
        raise AssertionError("expected UnregisteredServiceError")
    except UnregisteredServiceError as exc:
        assert "nothing registered to decorate" in str(exc)
        print(f"  decorate() on an empty collection: {type(exc).__name__}: {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
