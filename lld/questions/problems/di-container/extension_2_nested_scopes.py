"""Extension 2 (Senior) — Nested scopes: a request inside a job.

A batch job opens one database transaction and then handles many requests inside it. Both are
"scoped" lifetimes, but they are different boundaries: the transaction must be shared by every
request in the job, while each request gets its own log and disposes it when it finishes. That is
README follow-up 5 — give `Scope` a parent and let `get_or_create` walk up the chain.

The resolution rule, stated once and enforced everywhere: **a scoped key is served by the nearest
ancestor that already holds it; otherwise it is created in the scope that asked, and that scope
owns it.** Ownership is the whole extension. Three invariants fall out and each is asserted below:

1. Closing a child disposes only what the child created. The job's transaction survives its
   requests; a child that disposed an inherited instance would break every sibling.
2. Closing a parent closes its live children *first*, then its own instances in reverse creation
   order. A child instance was built after the parent instance it depends on, so the existing
   reverse-creation rule is simply extended across the scope chain.
3. A closed scope is dead. Resolving from it raises rather than quietly creating an instance that
   nobody will ever dispose — the same reasoning that makes the base container refuse a scoped
   service at the root.

Built by subclassing `Scope`: `get_or_create` and `close` are the two template methods, and both
call `super()` for the base behaviour. `Container`, `Resolver` and the registration table are
untouched, and `Container.scope()` still returns an ordinary flat scope.

Client contract delta: additive. `NestedScope.child(name)` is new; `Container.resolve` still
raises `ScopeRequiredError` for a scoped key at the root, and a flat scope behaves exactly as
before. The base contract's "confine a scope to one thread" now reads "confine a scope *tree* to
one thread" — an ancestor cache read is another unsynchronised-across-threads window.

    python3 problems/di-container/extension_2_nested_scopes.py
"""
from __future__ import annotations

from typing import Any

from solution import (
    Clock,
    Config,
    Container,
    ContainerError,
    Lifetime,
    Resolver,
    Scope,
    ScopeRequiredError,
    ServiceCollection,
)

_MISSING = object()
DISPOSALS: list[str] = []


class ScopeClosedError(ContainerError):
    """Resolving from, or nesting under, a scope that has already been disposed."""


class NestedScope(Scope):
    """A scope with a parent. Scoped instances are inherited downwards, never upwards."""

    def __init__(self, container: Container, name: str,
                 parent: "NestedScope | None" = None) -> None:
        super().__init__(container, name)
        self.parent = parent
        self._children: list[NestedScope] = []

    @property
    def path(self) -> str:
        return f"{self.parent.path}/{self.name}" if self.parent else self.name

    def child(self, name: str) -> "NestedScope":
        if self.closed:
            raise ScopeClosedError(f"scope {self.path!r} is closed; cannot open a child under it")
        kid = NestedScope(self._container, name, parent=self)
        self._children.append(kid)
        return kid

    def _cached(self, key: type) -> Any:
        with self._lock:
            return self._instances.get(key, _MISSING)

    def get_or_create(self, key: type, resolver: Resolver) -> Any:
        if self.closed:
            raise ScopeClosedError(f"scope {self.path!r} is closed; cannot resolve {key.__name__}")
        registration = self._container.registration_for(key)
        if registration.lifetime is Lifetime.SCOPED:
            ancestor = self.parent
            while ancestor is not None:
                hit = ancestor._cached(key)
                if hit is not _MISSING:
                    return hit  # nearest ancestor wins; it also stays the owner
                ancestor = ancestor.parent
        # Nothing above us has one: fall through to the base rules (transient/singleton/create
        # here). Whatever gets cached in self._instances is now ours to dispose.
        return super().get_or_create(key, resolver)

    def close(self) -> None:
        if self.closed:
            return
        for kid in reversed(self._children):
            kid.close()          # children before parent: they were built later and depend on us
        self._children.clear()
        super().close()          # then our own, in reverse creation order


# ---------------------------------------------------------------------------
# Demo services
# ---------------------------------------------------------------------------


class Transaction:
    """Scoped, but opened at the *job* boundary: every request inside shares it."""

    count = 0

    def __init__(self, config: Config) -> None:
        Transaction.count += 1
        self.id = Transaction.count
        self.dsn = config.dsn
        self.open = True
        self.statements: list[str] = []

    def close(self) -> None:
        self.open = False
        DISPOSALS.append(f"transaction#{self.id}")


class RequestLog:
    """Scoped, resolved first inside a request child, so the child owns it."""

    count = 0

    def __init__(self, clock: Clock, transaction: Transaction) -> None:
        RequestLog.count += 1
        self.id = RequestLog.count
        self.clock = clock
        self.transaction = transaction
        self.open = True

    def record(self, message: str) -> None:
        self.transaction.statements.append(f"t{self.clock.now()} log#{self.id}: {message}")

    def close(self) -> None:
        self.open = False
        DISPOSALS.append(f"requestlog#{self.id}")


class Handler:
    """Transient: one per request handled."""

    def __init__(self, log: RequestLog) -> None:
        self.log = log


def build_container() -> Container:
    services = ServiceCollection()
    services.instance(Config, Config())
    services.singleton(Clock)
    services.scoped(Transaction)
    services.scoped(RequestLog)
    services.transient(Handler)
    return services.build()


def main() -> None:
    container = build_container()
    assert container.validate() == [], container.validate()

    job = NestedScope(container, "job")
    tx = job.resolve(Transaction)
    assert tx.id == 1 and tx.open is True
    print(f"job scope opened transaction#{tx.id}")

    # --- request-1 inherits the job's transaction, creates its own log -------------------
    r1 = job.child("request-1")
    h1 = r1.resolve(Handler)
    h2 = r1.resolve(Handler)
    assert h1 is not h2, "Handler is transient"
    assert h1.log is h2.log, "RequestLog is scoped to the request"
    assert h1.log.transaction is tx, "the transaction came from the parent scope"
    assert h1.log.id == 1
    h1.log.record("GET /orders")
    print(f"  {r1.path}: log#{h1.log.id} on transaction#{h1.log.transaction.id}, "
          f"two handlers distinct={h1 is not h2}")

    # --- closing the child disposes only what the child created -------------------------
    r1.close()
    assert h1.log.open is False, "the child must dispose the log it created"
    assert tx.open is True, "the child must NOT dispose the parent's transaction"
    assert DISPOSALS == ["requestlog#1"], DISPOSALS
    print(f"  {r1.path} closed: log#1 disposed, transaction#{tx.id} still open")

    # --- a sibling gets a fresh log and the same transaction ----------------------------
    r2 = job.child("request-2")
    log2 = r2.resolve(RequestLog)
    assert log2 is not h1.log and log2.id == 2
    assert log2.transaction is tx
    assert r2.resolve(Clock) is job.resolve(Clock), "singletons cross every scope boundary"
    log2.record("POST /orders")
    print(f"  {r2.path}: fresh log#{log2.id}, same transaction#{tx.id}")

    # --- closing the job closes the live child first, then its own instances ------------
    job.close()
    assert DISPOSALS == ["requestlog#1", "requestlog#2", "transaction#1"], DISPOSALS
    assert log2.open is False and tx.open is False
    print(f"  job closed: disposal order {DISPOSALS}")

    assert tx.statements == ["t1 log#1: GET /orders", "t2 log#2: POST /orders"], tx.statements
    print(f"  both requests wrote to one transaction: {tx.statements}")

    # --- a dead scope is dead -----------------------------------------------------------
    for dead, action in ((r2, lambda: r2.resolve(RequestLog)), (job, lambda: job.child("late"))):
        try:
            action()
            raise AssertionError("expected ScopeClosedError")
        except ScopeClosedError as exc:
            print(f"  {type(exc).__name__}: {exc}")
    assert RequestLog.count == 2, "nothing was constructed inside a closed scope"

    # --- the root still refuses scoped services, and flat scopes are unchanged ----------
    try:
        container.resolve(Transaction)
        raise AssertionError("expected ScopeRequiredError")
    except ScopeRequiredError:
        pass
    with container.scope("flat") as flat:
        assert flat.resolve(Transaction).id == 2, "a flat scope opens its own transaction"
    assert DISPOSALS[-1] == "transaction#2", DISPOSALS
    print("  root still raises ScopeRequiredError; flat scopes behave exactly as before")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
