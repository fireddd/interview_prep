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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `JoinPoint` | One method invocation: target, name, args, kwargs, annotations |
| `Pointcut` | Predicate over join points, composable with `&`, `\|`, `~` |
| `MethodNamePointcut` | Matches a glob against the `Class.method` signature |
| `AnnotationPointcut` | Matches methods tagged by `@annotate` |
| `ArgumentPointcut` | Matches on the actual argument values of a call |
| `AndPointcut`, `OrPointcut`, `NotPointcut` | Composite combinators |
| `Advice` | Interface: `invoke(join_point, proceed)` |
| `BeforeAdvice` | Runs an action, then proceeds |
| `AfterReturningAdvice` | Proceeds, then observes the successful result |
| `AfterThrowingAdvice` | Proceeds, observes an exception, re-raises |
| `AroundAdvice` | Wraps proceed with arbitrary control flow |
| `Order` | Named ordering constants for common aspect kinds |
| `TracingAspect` | Around advice recording entry and exit with nesting depth |
| `RetryAspect` | Around advice re-invoking the target on failure |
| `CachingAspect` | Around advice skipping the target on a cache hit |
| `TransactionAspect` | Around advice emitting begin/commit/rollback |
| `Advisor` | Pointcut plus advice plus order — the unit of configuration |
| `AspectRegistry` | Ordered collection of advisors; answers "what applies here" |
| `InterceptorChain` | Folds matching advice into nested closures around the target call |
| `AopProxy` | Dynamic proxy intercepting attribute access and weaving on first use |
| `ProxyFactory` | Creates proxies and explains what would be woven |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a decorator per concern, applied by hand

`@retry` above `@transactional` above `def withdraw`. Idiomatic Python, the wrapping is visible at
the definition, and nothing is hidden from the reader.

**What breaks.** The framework exists so *where* behaviour applies can vary, and V1 nails it to the
definition site. "Audit every method on `AccountService` that moves more than 50" is fifty edits,
and turning it off for one test means editing the class. The one thing that should be configuration
is source code.

### V2 — a proxy plus a predicate for "where"

`AopProxy.__getattr__` returns a woven callable, so `proxy.withdraw(10)` is indistinguishable from
the real call. `MethodNamePointcut`, `AnnotationPointcut` and `ArgumentPointcut` compose with `&`,
`|` and `~`, which is AspectJ's expression language without a parser.

**What breaks.** Advice is four callback slots — before, after-returning, after-throwing — and
retry cannot be written with any of them, because retry has to decide whether the call happens at
all. Caching is the same shape. And when two aspects match one method, nothing says which nests
inside which.

### V3 — around is the only primitive, order is a number

`Advice.invoke(join_point, proceed)` is the single link type; before/after are expressed in terms
of it. `InterceptorChain` folds matching advice into nested closures. `Advisor` carries an explicit
`Order` and `AspectRegistry` sorts by it — because retry inside a transaction means one transaction
spanning three attempts, retry outside means a fresh one per attempt, and that is a data-integrity
question, not a style question that registration order should settle.

**What breaks.** Containment. Advice is now arbitrary code on the call path: an after-throwing
aspect can swallow the exception it was meant to observe, an after-returning aspect can quietly
rewrite the result, and one `CachingAspect` instance registered once is shared by every proxy — so
two `AccountService` objects serve each other's cached balances.

### V4 — advice that can look without touching

`AfterReturningAdvice` observes and cannot replace the result, so `around` in the code is the
reader's signal that a value may change. `AfterThrowingAdvice` re-raises with the original type and
traceback. Aspect state is keyed by target — `CachingAspect` uses `(id(jp.target), signature,
args)` — because advisors are shared across proxies by design.

**What this costs.** Self-calls inside the target bypass the proxy entirely, since `self` is the
raw object; Spring has this exact hole and it surprises someone every year. Pointcuts are also
evaluated per call rather than partitioned into static and dynamic at weave time — correctness
story first, two-tier caching when profiling asks.

## Design patterns

**Proxy.** `AopProxy` intercepts through `__getattr__`, so `proxy.withdraw(10)` looks identical to
`service.withdraw(10)` at the call site. This transparency is what lets you introduce an aspect
without touching a single caller — the alternative, editing every call site, is the thing AOP
exists to avoid. Non-callable attributes pass straight through.

**Chain of Responsibility.** `InterceptorChain.proceed` folds the matching advice into nested
closures, innermost being the real method. Every advice kind has the same `invoke(jp, proceed)`
shape, so the chain has exactly one link type and around advice gets its power for free — it is
just a link that may or may not call `proceed`.

**Strategy, twice.** `Pointcut` is the strategy for "where", `Advice` for "what". Both have
multiple implementations in the file, which is why adding a rate-limiting aspect or a
return-type-based pointcut requires no edit to the weaver.

**Composite.** `AndPointcut`, `OrPointcut` and `NotPointcut` let pointcuts nest arbitrarily, with
`__and__`, `__or__` and `__invert__` giving the readable `AnnotationPointcut("audited") &
ArgumentPointcut(...)` syntax. This is the structural equivalent of AspectJ's expression language
without a parser, and the demo output shows the composed pointcut printing itself.

**Registry.** `AspectRegistry` keeps advisors sorted by order, so weaving is deterministic no
matter what sequence modules registered in — which matters enormously when two teams add aspects
independently.

**Decorator (the Python kind).** `@annotate("transactional")` attaches metadata to the function
object. The method does not import the transaction aspect and does not know one exists; it
declares a property of itself and a pointcut elsewhere decides what that implies.

## Key decisions and trade-offs

I chose around advice as the primitive and expressed before/after/throwing in terms of it, rather
than giving the chain four callback slots. One link type means one folding algorithm, one ordering
rule, and no question about whether "after" runs before or after the next advice's "after". The
cost is that a `BeforeAdvice` is nominally more machinery than a callback, and the benefit is that
retry and caching — which cannot be expressed with before/after at all — are ordinary links.

I chose a runtime proxy over source or bytecode weaving. The proxy costs a `__getattr__` and a
chain of frames per call, and it has a real limitation: self-calls inside the target bypass it
entirely, because `self` is the raw object. Spring has exactly this limitation and it surprises
people annually. I would move to decorating the class's methods in place (or to import-time
rewriting) if self-invocation advice were required; the pointcut and advice model would not
change, only the weaver.

I chose explicit numeric ordering with named constants over "registration order wins". Two aspects
registered from two modules have no reliable registration order, and the difference between
retry-inside-transaction and transaction-inside-retry is a data-integrity question, not a style
question. The trade is that someone must own the constants; the alternative is a debugging session
per deploy.

I chose to cache the woven callable per method name but evaluate pointcuts per call. Signature and
annotation pointcuts are constant for a method, so caching the match would be faster — but
`ArgumentPointcut` depends on the actual call, and a two-tier scheme (partition advisors into
static and dynamic at weave time, cache the static match) is the right optimisation once profiling
demands it. I kept the single tier because the correctness story is clearer and the demo shows the
argument-sensitive case working.

I chose to make `AfterReturningAdvice` unable to change the result. It can look, not touch. When a
reader sees `around` they know the value may be rewritten; when they see `after`, they know it is
observation. Weakening that to "after can return a replacement" saves a class and destroys the
signal.

## Concurrency and failure modes

The framework itself holds little mutable state: `AspectRegistry` is written at startup and read
afterwards, and `AopProxy._woven` is a memoisation cache where a race merely rebuilds the same
wrapper — benign. There is no lock in the file for that reason, which is the honest answer rather
than defensive locking.

Aspect state is where the real hazard lives. `CachingAspect`, `TracingAspect` and `RetryAspect`
are single objects shared by every proxy the factory produces, so their dictionaries and counters
are shared mutable state across threads. `CachingAspect` keys on the target's identity precisely
because omitting it would let two objects of the same class serve each other's cached results —
the demo asserts this. `TracingAspect._depth` is worse: it is a single integer describing nesting,
which is meaningless if two threads trace concurrently. The correct fix is `threading.local` for
per-thread aspect state, and it is the first thing I would change before shipping this.

Ordering is the other failure surface, and the demo makes it visible. Retry (order 30) sits inside
the after-throwing alert (order 10), so the gateway's first `ConnectionError` is absorbed by the
retry and the alert never fires — correct if you only want alerts for user-visible failures, wrong
if you wanted to know the gateway is flaky. Likewise retry inside the transaction means one
begin/commit spans both attempts, which is only safe because the target does its remote call
before its local mutation. No aspect can make a non-idempotent method safe to retry; that comment
is in the code because it is the trap.

What still breaks: advice that swallows an exception silently changes the target's contract; an
around advice that calls `proceed()` twice on a non-idempotent method duplicates side effects; and
an exception raised inside advice itself is indistinguishable, from the caller's point of view,
from one raised by the target.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Four aspects matching one method, where the nesting changes behaviour: retry
> inside the transaction means one begin/commit spans both attempts, and an after-throwing alert
> outside the retry never fires for the failure the retry absorbed. Both arrangements are
> defensible; a design that leaves the order to import order has picked one by accident.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A proxy runs extra behaviour around a target method, transparently to the call site.
- Join point, pointcut and advice are three separate objects, not one `if name in [...]` inside a
  wrapper function.

### Senior — expected
- Around advice is the primitive and before/after/throwing are expressed in terms of it, so the
  chain has one link type, one folding rule, and no question about whose "after" runs first.
- Advice order is explicit and numeric, never derived from registration.
- After-throwing observes and re-raises; after-returning cannot replace the result — the
  distinction is enforced, not documented.
- Aspect state shared across proxies is keyed by target, and per-invocation state is recognised as
  not belonging on the aspect at all.

### Staff — differentiators
- Names the self-invocation hole unprompted and prices the fix: weave onto the class, or inject the
  proxy back into the target — both with sharp edges.
- Says that no aspect can make a non-idempotent method retry-safe, so a retry advisor is a change
  to the target's contract rather than a transparent addition.
- Notices pointcut evaluation is on the hot path and proposes partitioning advisors into static and
  dynamic at weave time, rather than caching the match wholesale and breaking argument pointcuts.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Writing decorators and calling it AOP. A `@transactional` decorator applied by hand to each method
still requires editing every method. The pointcut — the ability to say "everything matching this
rule" in one place — is the part that makes it aspect-oriented.

Ignoring ordering, or deriving it from registration. It works until two aspects match the same
method, at which point the behaviour depends on import order.

Sharing aspect state across targets without keying on the target. The caching aspect in this file
would return one account's balance for another's if `id(jp.target)` were dropped from the key.

Forgetting self-invocation. `self.helper()` inside an advised method does not go through the
proxy, so `helper`'s advice never runs. Candidates demonstrate their proxy on external calls and
never notice.

Swallowing exceptions in after-throwing advice. Its job is to observe and re-raise; converting it
to a `return None` turns a failed transaction into a silent success.

Making around advice the only advice kind available, so every logging aspect has to remember to
call `proceed()` and one that forgets silently skips the target. Providing before/after wrappers
removes a whole class of bug from aspect authors.

## Follow-up questions

1. **How would you support pointcut expressions as strings?** Tokenise and parse into the same
   composite tree — `execution(* AccountService.*(..)) && @annotation(Transactional)` becomes
   `AndPointcut(MethodNamePointcut(...), AnnotationPointcut(...))`. The runtime does not change,
   only the front end, which is why the composite model is worth building first.
2. **How do you fix self-invocation?** Either weave by replacing the methods on the class (or on a
   generated subclass) so `self` is already advised, or inject the proxy back into the target as
   `self._this`. Spring offers both and both have sharp edges.
3. **What is the right ordering for transaction, retry and cache?** Cache outermost (a hit should
   cost nothing), then retry, then transaction, so each attempt gets a fresh transaction. This
   file deliberately orders transaction outside retry to show the opposite choice and its
   consequence.
4. **How would you make advice thread safe?** Move per-invocation state (tracing depth, correlation
   id) into a `threading.local` or a `ContextVar`, and lock or shard shared caches. `ContextVar`
   is the better answer because it also survives into async code.
5. **How would you add metrics without another aspect kind?** An `AroundAdvice` timing `proceed`
   and recording by `jp.signature`, registered with a broad pointcut. That it needs no new
   framework concept is the test of whether the advice model is right.
6. **How would you weave at class definition time instead of per instance?** A class decorator that
   walks the class's callables, consults the registry once, and replaces each advised method with
   its woven version. That removes the `__getattr__` cost and fixes self-invocation, at the price
   of losing per-instance aspect configuration.
7. **What happens with inheritance?** Pointcuts here match on `type(target).__name__`, so a
   subclass does not match a superclass pattern. Matching on the MRO — or on the method's defining
   class — is usually what people expect, and it is a one-line change with a real semantic choice
   behind it.
8. **How do you debug an aspect that does not fire?** `ProxyFactory.explain` exists for exactly
   this: it evaluates every pointcut against a hypothetical join point and reports the matches,
   without invoking anything.

## Complexity

Weaving a method is O(A) pointcut evaluations for A advisors, done once per proxy per method and
cached. An advised call is O(M) frames for M matching advice, plus the pointcut evaluations, which
are O(1) for annotation and argument pointcuts and O(len(signature)) for the regex-based one.
Registration is O(A log A) because the registry re-sorts; it happens at startup. Space is
O(advisors) for the registry, O(methods used) per proxy for the weave cache, plus whatever each
aspect stores — the caching aspect being unbounded is a deliberate simplification, and an LRU
bound is the obvious next step.

## Run it

```bash
python3 problems/aop-framework/solution.py
```

The demo registers six advisors — audit, tracing, alerting, transaction, retry and caching — across
signature, annotation and argument-value pointcuts, prints them in weave order, and shows exactly
which apply to each method before any call happens. It then exercises the three things only around
advice can do: retry re-invoking a flaky gateway inside a single transaction, caching skipping the
target entirely, and tracing observing the nesting. It closes with the failure cases: a rollback on
exception, an after-throwing alert that never sees the failure retry absorbed, a second proxy
proving the cache is keyed by target, and an attempt to explain a method that does not exist.
