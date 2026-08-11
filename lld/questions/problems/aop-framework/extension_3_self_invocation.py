"""Extension 3 (Staff) — Making `@transactional` total: advising self-invocation.

**The tension.** `ProxyFactory.wrap` says in as many words: *does not guarantee that self-calls
are advised* — `self.debit()` inside `settle()` goes to the raw object, so `debit`'s transaction,
audit and retry advice simply do not run. Compliance now asks for the opposite guarantee: a
method tagged `@annotate("transactional")` must run inside a transaction *every* time it runs,
including from a sibling method. Those two statements cannot both hold, and the second one cannot
be delivered by writing a cleverer advice: `self` is bound before any advice exists, so the fix
has to move the weave off the proxy and onto the type. That is a framework change, exactly as the
README predicts, and it drags three further promises with it.

*Promise 1 — per-instance configuration.* `wrap(target)` is per object, so two instances of one
class can carry different advisors. Methods live on classes, so weaving in place makes the
configuration per class. **Resolution:** generate a fresh subclass per woven instance and rebind
`instance.__class__`. Per-instance configuration survives; the cost is one class object per woven
target, which is fine for the dozens of long-lived services this is aimed at and would be wrong
for a million short-lived entities.

*Promise 2 — pointcuts match on `type(target).__name__`.* A generated subclass called
`LedgerService_Woven$1` would silently stop matching every `MethodNamePointcut("LedgerService.*")`
in the configuration — the fix would break the aspects it was installed to deliver.
**Resolution:** name the generated subclass exactly after the original. `isinstance` still holds
and traces read identically; what breaks is `type(x) is LedgerService`, which is now False. That
is the one visible casualty and it is stated, not hidden.

*Promise 3 — the meaning of existing advisors is unchanged.* This is the one people miss.
Turning on self-weaving does not just add join points, it changes what already-deployed aspects
compute: `TransactionAspect` now sees `settle` *and* the nested `debit`, emitting BEGIN/BEGIN/
COMMIT/COMMIT where a database has one transaction. **Resolution:** self-weaving is opt-in per
registry and ships with a transaction aspect that has explicit propagation — the inner join point
joins the outer transaction (REQUIRED) instead of opening a second one. Any aspect whose state
is per logical call, not per join point, needs the same treatment before it can be used here.

Client contract delta, stated plainly: `SelfWeaver.weave(target)` returns **the target itself**,
mutated, not an `AopProxy`. Self-calls are advised. `type(target) is OriginalClass` becomes False
while `isinstance` and `type(target).__name__` are preserved. A woven target must **not** also be
`ProxyFactory.wrap`ped — the demo asserts that doing so advises every external call twice.
`unweave` restores the original class and the original non-guarantee.

    python3 problems/aop-framework/extension_3_self_invocation.py
"""
from __future__ import annotations

import functools
import inspect
from dataclasses import dataclass, field
from typing import Any, Callable

from solution import (
    Advisor,
    AnnotationPointcut,
    AroundAdvice,
    AspectRegistry,
    BeforeAdvice,
    InterceptorChain,
    JoinPoint,
    MethodNamePointcut,
    Order,
    ProxyFactory,
    TransactionAspect,
    annotate,
    annotations_of,
)

# ---------------------------------------------------------------------------
# Propagation: what an existing aspect has to learn before self-weaving is safe
# ---------------------------------------------------------------------------


class PropagatingTransaction:
    """Wraps `TransactionAspect` with REQUIRED propagation, keyed by target.

    Composition, not a rewrite: the inner aspect still emits every BEGIN/COMMIT/ROLLBACK. This
    only decides *whether* the inner aspect is entered, which is the semantics self-invocation
    forces on us. Depth is keyed by `id(target)` because one advice instance is shared across
    every woven object — the same rule `CachingAspect` follows in `solution.py`.
    """

    def __init__(self, inner: TransactionAspect | None = None) -> None:
        self.inner = inner or TransactionAspect()
        self._inner_advice = self.inner.advice()
        self._depth: dict[int, int] = {}
        self.joins: list[str] = []

    @property
    def events(self) -> list[str]:
        return self.inner.events

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            key = id(jp.target)
            if self._depth.get(key, 0):
                self.joins.append(f"JOIN {jp.signature}")
                return proceed()
            self._depth[key] = 1
            try:
                return self._inner_advice.invoke(jp, proceed)
            finally:
                self._depth[key] = 0

        return AroundAdvice(around, "transaction(REQUIRED)")


# ---------------------------------------------------------------------------
# The weaver that moves off the proxy and onto the type
# ---------------------------------------------------------------------------


class SelfWeaver:
    """Weaves advice onto a per-instance generated subclass, so `self` is already advised.

    Deliberately a sibling of `ProxyFactory`, not a replacement: the pointcut, advice, advisor
    and chain model are untouched. Only the weaver changes — which is the whole claim the README
    makes about this design, tested.
    """

    def __init__(self, registry: AspectRegistry) -> None:
        self._registry = registry

    def weave(self, target: Any) -> Any:
        cls = type(target)
        if "__aop_original__" in cls.__dict__:
            return target  # idempotent: weaving twice would double every chain
        members = {
            name: self._weave(name, fn)
            for name, fn in inspect.getmembers(cls, inspect.isfunction)
            if not name.startswith("_")
        }
        members["__aop_original__"] = cls
        # Same __name__ on purpose: JoinPoint.signature renders type(target).__name__, so a
        # renamed subclass would drop every signature pointcut in the configuration.
        target.__class__ = type(cls.__name__, (cls,), members)
        return target

    def unweave(self, target: Any) -> Any:
        original = type(target).__dict__.get("__aop_original__")
        if original is not None:
            target.__class__ = original
        return target

    def _weave(self, name: str, method: Callable[..., Any]) -> Callable[..., Any]:
        registry = self._registry
        tags = getattr(method, "__aop_annotations__", frozenset())

        @functools.wraps(method)  # carries __aop_annotations__ onto the woven copy
        def invoke(self: Any, *args: Any, **kwargs: Any) -> Any:
            join_point = JoinPoint(self, name, args, kwargs, tags)
            advice = registry.advice_for(join_point)
            # The terminal is the *original* function, so a woven method calling a sibling
            # goes through one more chain, not into infinite recursion.
            terminal = lambda: method(self, *join_point.args, **join_point.kwargs)
            return InterceptorChain(join_point, advice, terminal).proceed()

        return invoke


# ---------------------------------------------------------------------------
# A target whose interesting call is a self-call
# ---------------------------------------------------------------------------


@dataclass
class LedgerService:
    balance: int = 100
    log: list[str] = field(default_factory=list)

    @annotate("transactional")
    def settle(self, amount: int) -> int:
        self.log.append(f"settle {amount}")
        self.debit(amount)  # <-- the self-invocation the proxy cannot see
        return self.balance

    @annotate("transactional", "audited")
    def debit(self, amount: int) -> int:
        if amount > self.balance:
            raise ValueError(f"insufficient funds: {amount} > {self.balance}")
        self.balance -= amount
        return self.balance


def _registry(txn_advice: AroundAdvice, audit: list[str], seen: list[str]) -> AspectRegistry:
    registry = AspectRegistry()
    registry.register(Advisor(
        AnnotationPointcut("audited"),
        BeforeAdvice(lambda jp: audit.append(f"AUDIT {jp.signature}{jp.args}"), "audit"),
        Order.OUTERMOST))
    registry.register(Advisor(
        MethodNamePointcut("LedgerService.*"),
        BeforeAdvice(lambda jp: seen.append(jp.signature), "seen"),
        Order.LOGGING))
    registry.register(Advisor(AnnotationPointcut("transactional"), txn_advice, Order.TRANSACTION))
    return registry


def main() -> None:
    # --- 1. the hole, demonstrated ------------------------------------------------------
    audit_a: list[str] = []
    seen_a: list[str] = []
    txn_a = TransactionAspect()
    proxy = ProxyFactory(_registry(txn_a.advice(), audit_a, seen_a)).wrap(LedgerService())

    assert proxy.settle(30) == 70
    assert txn_a.events == ["BEGIN LedgerService.settle", "COMMIT LedgerService.settle"], (
        txn_a.events)
    assert audit_a == [], audit_a          # debit is @audited and was never audited
    assert seen_a == ["LedgerService.settle"], seen_a
    print("proxy:  settle(30) ran; the nested debit(30) was advised by nothing")
    print(f"  transactions={txn_a.events} audit={audit_a}")

    # --- 2. the same configuration under the self-weaver --------------------------------
    audit: list[str] = []
    seen: list[str] = []
    txn = PropagatingTransaction()
    registry = _registry(txn.advice(), audit, seen)
    weaver = SelfWeaver(registry)

    service = LedgerService()
    assert weaver.weave(service) is service          # returns the target, not a proxy
    assert weaver.weave(service) is service          # idempotent

    assert service.settle(30) == 70
    assert seen == ["LedgerService.settle", "LedgerService.debit"], seen
    assert audit == ["AUDIT LedgerService.debit(30,)"], audit
    print("weaver: settle(30) -> the nested debit(30) is advised")
    print(f"  join points seen={seen} audit={audit}")

    # --- 3. propagation: one transaction, not two ---------------------------------------
    assert txn.events == ["BEGIN LedgerService.settle", "COMMIT LedgerService.settle"], txn.events
    assert txn.joins == ["JOIN LedgerService.debit"], txn.joins
    print(f"  transactions={txn.events} (inner join point: {txn.joins})")

    # A top-level call to the same method does open its own transaction.
    assert service.debit(5) == 65
    assert txn.events[-2:] == ["BEGIN LedgerService.debit", "COMMIT LedgerService.debit"], (
        txn.events)
    assert txn.joins == ["JOIN LedgerService.debit"], txn.joins
    print(f"  top-level debit(5) opens its own: {txn.events[-2:]}")

    # --- 4. failure inside a joined join point rolls back once, at the outermost --------
    try:
        service.settle(10_000)
        raise AssertionError("expected ValueError")
    except ValueError as exc:                       # original type, not translated
        assert str(exc) == "insufficient funds: 10000 > 65", exc
    assert txn.events.count("ROLLBACK LedgerService.settle") == 1, txn.events
    assert txn.events.count("ROLLBACK LedgerService.debit") == 0, txn.events
    assert service.balance == 65, service.balance
    print(f"  settle(10000) raised {ValueError.__name__}; one rollback: {txn.events[-1]}")

    # Depth is released on the exception path, or every later call would look nested.
    assert service.debit(5) == 60
    assert txn.events[-1] == "COMMIT LedgerService.debit", txn.events

    # --- 5. what the fix cost, stated ---------------------------------------------------
    assert type(service).__name__ == "LedgerService"          # pointcuts keep matching
    assert isinstance(service, LedgerService)                 # isinstance keeps working
    assert type(service) is not LedgerService                 # this is the casualty
    assert annotations_of(service, "debit") == frozenset({"transactional", "audited"})
    print("cost:   type(service) is LedgerService -> False; __name__, isinstance, "
          "@annotate all preserved")

    # explain() still holds its no-side-effects guarantee on a woven target.
    before = service.balance
    applies = ProxyFactory(registry).explain(service, "debit", 5)
    assert [a.split(" @ ")[0] for a in applies] == ["audit", "seen", "transaction(REQUIRED)"], (
        applies)
    assert service.balance == before == 60
    print(f"  explain() on a woven target: {[a.split(' @ ')[0] for a in applies]}, balance {before}")

    # --- 6. why weave() returns the target rather than a proxy --------------------------
    # Wrapping a woven target advises every external call twice: once in the proxy chain and
    # once in the woven method. The transaction survives (propagation absorbs it), but the
    # before-advice does not — which is why the two weavers are alternatives, not layers.
    audited_before = len(audit)
    ProxyFactory(registry).wrap(service).debit(1)
    assert len(audit) - audited_before == 2, audit[audited_before:]
    assert txn.events[-2:] == ["BEGIN LedgerService.debit", "COMMIT LedgerService.debit"]
    print(f"  proxy over a woven target double-advises: {len(audit) - audited_before} audit "
          f"records for one call")

    # --- 7. reversible: unweave restores the original class and the original hole -------
    weaver.unweave(service)
    assert type(service) is LedgerService
    seen.clear()
    assert service.settle(1) == 58
    assert seen == [], seen
    print("unweave: original class restored, self-calls unadvised again")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
