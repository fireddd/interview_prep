"""Extension 1 (SDE-1) — Subtype-aware pointcuts.

`MethodNamePointcut` matches against `type(target).__name__`, so `AccountService.*` silently
stops matching the moment someone introduces `class SavingsAccount(AccountService)`. Every
advisor written for the base class quietly falls off the subclass, and nothing anywhere reports
an error — the transaction just stops happening. This extension adds `SubtypePointcut`, which
matches on the target's MRO instead of its concrete class name.

It costs nothing in the framework. `Pointcut` is the Strategy seam for "where", so a new matching
rule is a new subclass with one `matches` method; `AspectRegistry`, `InterceptorChain`,
`AopProxy` and `ProxyFactory.explain` all keep working untouched, and the composite operators
`&`, `|`, `~` come for free from the base class. If you found yourself editing the weaver or
adding an `isinstance` branch inside `AspectRegistry.advice_for`, the Strategy seam was not being
used.

Client contract delta: none. Existing pointcuts keep their documented semantics — a subclass
still does not match a superclass *name* pattern, which is the stated behaviour. The new pointcut
is opt-in per advisor, so nobody's configuration changes meaning by upgrading.

    python3 problems/aop-framework/extension_1_subtype_pointcut.py
"""
from __future__ import annotations

import re

from solution import (
    AccountService,
    Advisor,
    AnnotationPointcut,
    AspectRegistry,
    JoinPoint,
    MethodNamePointcut,
    Order,
    Pointcut,
    ProxyFactory,
    TransactionAspect,
    annotations_of,
)


class SubtypePointcut(Pointcut):
    """Matches any target that *is a* `base`, with a glob on the bare method name.

    The deliberate difference from `MethodNamePointcut`: matching is by type identity through
    the MRO (`isinstance`), not by the rendered `Class.method` signature string. So a subclass —
    including one defined in another module long after the advisor was written — is covered.
    """

    def __init__(self, base: type, method: str = "*") -> None:
        self.base = base
        self.method = method
        self._regex = re.compile(method.replace(".", r"\.").replace("*", r"[^.]*") + r"\Z")

    def matches(self, join_point: JoinPoint) -> bool:
        return (isinstance(join_point.target, self.base)
                and bool(self._regex.match(join_point.method_name)))

    def __repr__(self) -> str:
        return f"subtype({self.base.__name__}.{self.method})"


class SavingsAccount(AccountService):
    """A subclass that overrides one method and adds another.

    Note what the override does *not* carry: `AccountService.withdraw` is `@annotate`d
    transactional, and this override does not repeat the annotation. Annotations live on the
    function object, so overriding drops them.
    """

    def withdraw(self, amount: int) -> int:
        if amount > 500:
            raise ValueError(f"daily limit exceeded: {amount}")
        return super().withdraw(amount)

    def accrue(self, basis_points: int) -> int:
        self.balance += self.balance * basis_points // 10_000
        return self.balance


def main() -> None:
    savings = SavingsAccount(balance=100)

    # --- 1. the bug the extension exists to fix -----------------------------------------
    old = AspectRegistry()
    old_txn = TransactionAspect()
    old.register(Advisor(MethodNamePointcut("AccountService.*"), old_txn.advice(),
                         Order.TRANSACTION))
    old_factory = ProxyFactory(old)

    assert old_factory.explain(savings, "withdraw", 10) == [], old_factory.explain(
        savings, "withdraw", 10)
    assert old_factory.explain(AccountService(), "withdraw", 10) != []
    assert old_factory.wrap(savings).withdraw(10) == 90
    assert old_txn.events == [], old_txn.events
    print("signature pointcut 'AccountService.*' on a SavingsAccount: no advice, no error")

    # The annotation pointcut fails too, but for a *second, independent* reason: the override
    # dropped the annotation. Inherited-but-not-overridden methods keep theirs.
    assert annotations_of(savings, "withdraw") == frozenset(), annotations_of(savings, "withdraw")
    assert annotations_of(savings, "pay") == frozenset({"transactional", "audited"})
    print(f"  annotations: withdraw={set(annotations_of(savings, 'withdraw'))} "
          f"pay={sorted(annotations_of(savings, 'pay'))}")

    # --- 2. the same configuration, expressed as a subtype pointcut ---------------------
    new = AspectRegistry()
    txn = TransactionAspect()
    new.register(Advisor(SubtypePointcut(AccountService), txn.advice(), Order.TRANSACTION))
    factory = ProxyFactory(new)
    proxy = factory.wrap(savings)

    assert proxy.withdraw(10) == 80, savings.balance
    assert txn.events == ["BEGIN SavingsAccount.withdraw", "COMMIT SavingsAccount.withdraw"], (
        txn.events)
    print(f"subtype pointcut: {txn.events}")

    # The signature still renders with the *concrete* class, so traces stay honest about
    # which type actually ran.
    assert txn.events[0].endswith("SavingsAccount.withdraw")

    # It also covers a method the base class has never heard of, because the rule is about
    # the type, not the name.
    assert proxy.accrue(1000) == 88, savings.balance
    assert txn.events[-1] == "COMMIT SavingsAccount.accrue", txn.events
    print(f"  new subclass method advised too: {txn.events[-2:]}")

    # --- 3. composition is inherited from Pointcut, so no new combinator is needed -------
    audited_only = SubtypePointcut(AccountService) & AnnotationPointcut("audited")
    everything_else = SubtypePointcut(AccountService) & ~AnnotationPointcut("audited")
    assert repr(everything_else) == "(subtype(AccountService.*) && !annotation('audited'))", repr(
        everything_else)

    scoped = AspectRegistry()
    scoped.register(Advisor(audited_only, TransactionAspect().advice(), Order.TRANSACTION))
    scoped_factory = ProxyFactory(scoped)
    assert scoped_factory.explain(savings, "pay", 5) != []
    assert scoped_factory.explain(savings, "withdraw", 5) == []
    print(f"  composed: {everything_else!r}")

    # --- 4. and it does not retroactively change the old semantics ----------------------
    # A name pattern still means "this exact class", which is what its docstring promises.
    plain = AccountService(balance=50)
    assert old_factory.explain(plain, "withdraw", 1) != []
    assert factory.explain(plain, "withdraw", 1) != []
    narrow = SubtypePointcut(SavingsAccount)
    assert narrow.matches(JoinPoint(savings, "withdraw", (1,), {})) is True
    assert narrow.matches(JoinPoint(plain, "withdraw", (1,), {})) is False
    print("  base-class targets unaffected; SubtypePointcut(SavingsAccount) excludes the base")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
