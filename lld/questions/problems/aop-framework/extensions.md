# Extensions — AOP Framework

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Subtype-aware pointcuts *(SDE-1)*

**Ask.** `MethodNamePointcut` matches on `type(target).__name__`, so a pointcut written for
`AccountService.*` silently stops matching the moment somebody adds
`class SavingsAccount(AccountService)`. Every advisor written for the base class quietly falls off
the subclass and nothing reports an error — the transaction simply stops happening.

**Requirements.**
1. Add a pointcut that matches a class *and its subclasses*.
2. Existing pointcuts keep their exact-match behaviour; nothing already written changes meaning.
3. Matching stays a pure predicate over the target and method name.

**Contract delta.** None. `ProxyFactory.wrap` behaves identically; only which join points match changes.

**Why this tier.** `Pointcut` is already the seam. This is one new implementation of it.

Solution: [`extension_1_subtype_pointcut.py`](extension_1_subtype_pointcut.py)

## Extension 2 — A circuit-breaker aspect *(Senior)*

**Ask.** Add a breaker aspect. It is the third thing only *around* advice can do — after retry
(proceed many times) and cache (proceed zero times), a breaker proceeds **conditionally**, on state
accumulated across previous join points.

**Requirements.**
1. Trip after a threshold of failures; reject fast while open; probe on a timer.
2. State is per advised target, not global.
3. Ordering against retry is explicit and defended — breaker outside retry and breaker inside retry
   count failures differently, and only one of them is what an operator expects.

**Contract delta.** Advised calls may now raise a breaker rejection without ever invoking the target.

**Why this tier.** Cross-join-point state plus an ordering decision the framework already has
opinions about.

Solution: [`extension_2_circuit_breaker.py`](extension_2_circuit_breaker.py)

## Extension 3 — Making `@transactional` total *(Staff)*

**Ask.** Compliance requires that a method tagged `@annotate("transactional")` runs inside a
transaction **every** time it runs — including when reached by a self-call.

**Requirements.**
1. `self.debit()` inside `settle()` must be advised.
2. Say precisely which self-calls are covered and which are not.
3. Do not silently degrade: if a case cannot be advised, it must be detectable.

**The tension.** `ProxyFactory.wrap` documents, in as many words, that it *does not guarantee
self-calls are advised* — an internal `self.debit()` reaches the raw object, so debit's transaction,
audit and retry advice never run. The new requirement directly contradicts a stated
non-guarantee. Either the proxy stops being a proxy, or the guarantee is narrowed to something
honest and enforceable.

Solution: [`extension_3_self_invocation.py`](extension_3_self_invocation.py)
