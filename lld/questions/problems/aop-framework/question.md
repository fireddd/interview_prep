# AOP Framework

> Attach cross-cutting behaviour — transactions, retries, caching, audit — to methods that never
> mention it, by matching join points with pointcuts and weaving advice around them.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/aop-framework)

## Problem


Some concerns refuse to live in one class. Transaction boundaries, retry policy, audit logging,
metrics and caching are each a single idea that has to appear in fifty methods, and if you write
them inline you get business logic buried under three levels of `try` and a `begin_transaction()`
call that someone will eventually forget. Aspect-oriented programming factors those out: the
method stays a method, and the framework wraps it.

Three vocabulary items carry the whole design. A **join point** is a place where behaviour can be
inserted — here, one method invocation on one object, with its arguments. A **pointcut** is a
predicate selecting join points: "every method on `AccountService`", "everything annotated
transactional", "only calls with an amount over 50". **Advice** is what runs: before, after
returning, after throwing, or around, where around wraps the call and decides whether it happens
at all.

What makes it a real design problem rather than a decorator exercise is composition. Four aspects
matching the same method must nest in a defined order, and the order changes behaviour: retry
inside a transaction means one transaction covering all attempts, retry outside means a fresh
transaction per attempt. An after-throwing advice placed outside a retry never sees the failures
the retry swallowed. The interviewer wants to see you make ordering explicit and reason about what
each arrangement means.

## Requirements


### Functional

1. Represent a join point carrying the target, method name, arguments and method annotations.
2. Select join points with pointcuts matching on method signature, annotation, or argument values.
3. Compose pointcuts with and, or and not.
4. Support before, after-returning, after-throwing and around advice.
5. Around advice must be able to skip the target entirely, invoke it more than once, and rewrite
   its arguments.
6. Weave transparently: callers use the proxied object exactly as they used the target.
7. Order advice explicitly, independent of registration order, and nest it deterministically.
8. Report which advisors apply to a given method without invoking it.

### Non-functional

Weaving happens once per method per proxy and is cached, so the per-call cost is the interceptor
chain itself, not repeated reflection. Pointcut evaluation must be cheap because it runs on the
call path for argument-sensitive pointcuts. Advice objects may be shared across proxies, so any
state they hold must be keyed by target — the framework does not create one aspect per object.
Exceptions must propagate with their original type and traceback; advice observes, it does not
translate.

### Out of scope

Only method-execution join points: no field access, no constructor interception, no
call-site (caller-side) join points, and no bytecode or import-time weaving. No AspectJ pointcut
expression language — pointcuts are composed structurally instead of parsed from a string. No
introduction (adding interfaces to a target), no thread-local aspect context, and no async advice.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Three callers: the person configuring advisors at startup, the call site that uses a proxy, and
the aspect author who implements `Advice` and `Pointcut`.

### `AspectRegistry.register(advisor) -> AspectRegistry`
- **Caller must** give every advisor an explicit numeric order. There is no default and no fallback
  to registration order, because two teams registering from two modules have no reliable relative
  order and the difference between retry-inside-transaction and transaction-inside-retry is a
  data-integrity question.
- **Guarantees** weave order is by that number, deterministically, regardless of import order.
- Fluent: returns the registry.

### `ProxyFactory.wrap(target) -> AopProxy`
- **Guarantees** the proxy is call-compatible with the target: `proxy.withdraw(10)` is written
  exactly as `service.withdraw(10)`, and non-callable attributes pass straight through. That
  transparency is the entire point — introducing an aspect touches no call site.
- **Guarantees** exceptions propagate with their original type and traceback. Advice observes; it
  does not translate.
- **Guarantees** the woven callable for a method is built once per proxy and cached. Pointcuts are
  still evaluated per call, because argument-sensitive pointcuts depend on the actual arguments.
- **Does not guarantee that self-calls are advised.** A target method calling `self.helper()`
  bypasses the proxy entirely, because `self` is the raw object. Spring has this exact limitation
  and it surprises someone every year; if you need it, the weaver has to change, not the model.

### `ProxyFactory.explain(target, method_name, *args) -> list[str]`
- **Guarantees the target is not invoked.** This is the debugging tool for "why did my aspect not
  fire", and it must stay side-effect free to be usable on a method that charges a card.
- **Raises** `NoSuchJoinPointError` when the name is not a callable attribute of the target.

### Advice contract — `invoke(join_point, proceed) -> Any`
- Around advice may call `proceed()` **zero** times (a cache hit), once, or **many** (a retry), and
  may rewrite `join_point.args` / `kwargs` before proceeding. Those three powers are why around is
  the primitive.
- **Guarantees** before, after-returning and after-throwing advice proceed exactly once, so an
  aspect author writing one of those cannot forget to call through and silently skip the target.
- **Guarantees** after-returning can *observe* the result and **cannot replace it**. Seeing
  `around` in a config tells a reader the value may change; seeing `after` tells them it will not.
  Weakening that saves a class and destroys the signal.
- **Guarantees** after-throwing re-raises. Turning it into a `return None` converts a failed
  transaction into a silent success.
- **Caller must** treat advice instances as **shared across every proxy the factory makes**. The
  framework does not create one aspect per target, so any state an aspect keeps must be keyed by
  target — otherwise one account's cached balance is served for another's — and none of it is
  thread safe. Per-invocation state such as a tracing depth is simply wrong as an instance field.
- No advice can make a non-idempotent method safe to retry. A retry aspect changes the target's
  contract, and only the target's author can say whether that is legal.

### Pointcut contract — `matches(join_point) -> bool`
- Composable with `&`, `|` and `~`, so `AnnotationPointcut("audited") & ArgumentPointcut(...)` is
  a pointcut and needs no expression parser.
- **Guarantees** evaluation happens on the call path for argument-sensitive matches, so a pointcut
  must be cheap.
- Signature matching is against `type(target).__name__`, so a **subclass does not match a
  superclass pattern**. That is a real semantic choice and usually not what people expect.

### Read-only views
`JoinPoint.signature` renders `Class.method`; iterating an `AspectRegistry` yields advisors in
weave order, which is what makes "print the configuration" a one-liner.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
