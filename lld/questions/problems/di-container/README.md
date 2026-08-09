# Dependency Injection Container

> Build the object graph for an application from declarative registrations, honouring lifetimes
> and refusing to build a graph that cannot be built.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/di-container)

## Problem

Every non-trivial application has a wiring problem. `UserService` needs a `UserRepository`, which
needs a `Connection`, which needs a `Config`. Written by hand, that is a `main()` full of
constructor calls that everybody is afraid to touch, and a test suite where half the setup is
rebuilding the same chain with fakes. A DI container turns that graph into configuration: you
declare what implements what and how long each instance lives, and the container works out the
construction order by reading constructor signatures.

The interesting question is not "how do I call a constructor reflectively" — that is ten lines.
It is lifetimes. A `Config` should exist once for the process. A database `Connection` should
exist once per request and be closed when the request ends. A `UserService` is cheap and stateless
and should be created fresh every time. Get these wrong in the obvious direction — make everything
a singleton — and you have a `Connection` shared across threads, request state leaking between
users, and a test suite where order matters. Get them wrong the other way and you rebuild your
config parser on every call.

The second interesting question is when you find out about a mistake. A container that resolves
lazily discovers a missing binding on a production request at 3am. A container that validates the
whole graph at startup discovers it during deployment. That difference — plus a clear error naming
the full dependency chain rather than a `KeyError` — is most of what separates a usable container
from a toy.

## Requirements

### Functional

1. Register a service key against an implementation type, a factory function, or a pre-built
   instance.
2. Support three lifetimes: transient (new per resolve), singleton (one per container), scoped
   (one per scope).
3. Resolve a key by reading the implementation's `__init__` type hints and recursively resolving
   each parameter.
4. Detect circular dependencies and report the full chain, not just the fact of a cycle.
5. Refuse to resolve a scoped service from the root container, rather than silently promoting it
   to a singleton.
6. Dispose scoped instances when the scope exits, in reverse creation order.
7. Reject duplicate registrations unless the caller explicitly asks to override.
8. Validate the entire registration graph at startup without instantiating anything.

### Non-functional

The container is immutable after `build()`, so the registration table is read-only on the hot
path and needs no lock. Singleton and scoped caches are shared mutable state and are locked, but
the lock is never held across construction — that would serialise the object graph and deadlock on
nested resolves. Resolution is re-entrant: two threads resolving overlapping graphs must not
interfere, which is why the in-flight stack lives on a per-call `Resolver` rather than on the
container.

### Out of scope

No property or method injection, no named or keyed registrations (two implementations of the same
interface), no open generics, no assembly scanning or auto-registration, no interception. Async
disposal is not modelled. Cycle breaking via lazy proxies is discussed as a follow-up rather than
implemented, because the correct default is to reject the cycle.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Lifetime` | Closed set of instance lifetimes: transient, singleton, scoped |
| `Provider` | Strategy interface for producing an instance |
| `TypeProvider` | Builds by constructing a type with injected parameters |
| `FactoryProvider` | Builds by calling a user-supplied factory that gets the resolver |
| `InstanceProvider` | Returns a pre-built object |
| `Registration` | Value object binding a key to a provider and a lifetime |
| `ServiceCollection` | Mutable registration phase and fluent DSL; builds the container |
| `Resolver` | One resolution in progress; owns the cycle-detection stack and constructor injection |
| `Scope` | One lifetime boundary; caches scoped instances and disposes them on exit |
| `Container` | Immutable root: registration table, singleton cache, scope factory, validation |
| `_DryRunResolver` | Walks the graph for `validate()` without instantiating anything |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The surface is split in two on purpose: a mutable registration phase and an immutable resolution
phase, with `build()` as the one-way door between them.

### `ServiceCollection.transient(key, implementation=None)` / `.singleton(...)` / `.scoped(...)` / `.instance(key, obj)` / `.factory(key, fn, lifetime=TRANSIENT)`
- **Caller must** register everything before `build()`. There is no way to add a registration
  afterwards, and that is the point.
- **Guarantees** each returns the collection, so wiring reads as one expression in `main()`.
- **Raises** `DuplicateRegistrationError` unless the call passes `override=True`. Silent
  last-write-wins is how a test double leaks into production wiring.
- A factory receives the resolver, so it may resolve its own dependencies. **Guarantees nothing
  about a factory's contents** — `validate()` cannot see inside a lambda, so factory registrations
  are opaque to startup validation. That is the honest price of having an escape hatch at all.

### `ServiceCollection.build() -> Container`
- **Guarantees** the returned container is immutable. The registration table is read-only from here
  on, which is what makes the resolve path lock-free.

### `Container.resolve(key) -> Any`
- **Guarantees** constructor injection: parameters are read from the implementation's `__init__`
  type hints and resolved recursively.
- **Guarantees** lifetime semantics — one instance per container for a singleton, a fresh one per
  call for a transient.
- **Not atomic on a cold singleton.** Construction happens outside the cache lock, so two threads
  racing may both build one and one instance is discarded. Singleton constructors must therefore
  be free of side effects; if yours are not, this container is the wrong shape for them.
- **Raises** `ScopeRequiredError` for a scoped key resolved from the root, rather than silently
  promoting it to a singleton. That silent promotion is the captive-dependency bug — a
  process-lifetime object holding a per-request connection forever — and it is worth an explicit
  error.
- **Raises** `UnregisteredServiceError` naming both the missing type and the consumer that wanted
  it; `CircularDependencyError` reporting the **full chain**, so the message names an edge you can
  break; `UnresolvableParameterError` for a constructor parameter with no type hint and no
  default, instead of a confusing `TypeError` from inside the constructor.
- **Guarantees** a failed resolve leaves nothing half-built in any cache: failure is detected on the
  way down, before construction.

### `Container.scope(name='request') -> Scope`
A context manager. `scope.resolve(key)` is the scoped equivalent of `Container.resolve`.
- **Guarantees** one instance per scope for a scoped key, and that singletons resolved through a
  scope still come from the container's single cache.
- **Guarantees** scoped instances are disposed on exit, in **reverse creation order**.
- **Caller must** confine a scope to one thread. Two threads sharing a scope may both construct a
  scoped instance; one wins the cache and the loser is never disposed.
- A `close()` that raises during disposal aborts the remaining disposals. A production container
  would wrap each and aggregate.

### `Container.validate() -> list[str]`
Startup gate, and the reason to prefer this container over a lazy one.
- **Guarantees** it walks the whole registration graph **without instantiating anything** — no
  constructor runs, so one that opens a socket does not open one.
- **Guarantees** it reports *every* problem, not the first, so a deploy fails once with a complete
  list instead of once per redeploy.
- **Guarantees nothing** about factory-registered keys, which it cannot inspect. An empty list is
  not proof the graph builds.

### Read-only views
`knows(key)` for a membership check, `registration_for(key)` for the binding (raising
`UnregisteredServiceError`), and `describe()` for a rendering of the table with lifetimes.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a dictionary of factory lambdas

`register(UserService, lambda: UserService(UserRepository(Connection(Config()))))`. Resolution is a
dict lookup and a call. It removes the fear of `main()` and reads fine at ten services.

**What breaks.** The wiring order is baked into the lambda bodies, so `Connection` gaining a
parameter edits every lambda that reaches it. And the container has no idea what it is building:
`Config` is re-parsed on every resolve because a lambda is a lambda.

### V2 — read the constructor, resolve recursively

`TypeProvider` inspects `__init__` type hints and resolves each parameter, so registration is
`bind(UserService)` and the graph builds itself. A cache makes repeated resolves cheap.

**What breaks.** There are only two speeds — cached forever, or rebuilt every time — and a database
`Connection` is neither. Cache it and one connection is shared across every thread and every
request, so request state leaks between users. Rebuild it and you open a connection per service
that needs one, three times in one request.

### V3 — three lifetimes and a scope with an end

`Lifetime` splits transient, singleton and scoped. `Scope` caches per-request instances and
disposes them in reverse creation order on exit. Resolving a scoped service from the root is a hard
error rather than a silent promotion — that is the captive dependency, a singleton holding a
per-request connection forever, and it is the most damaging DI bug in production.

**What breaks.** Failures are unreadable and late. A cycle recurses until the interpreter gives up,
naming nothing useful; a missing binding is a `KeyError` on a 3am request. And the obvious cache
lock deadlocks: constructing a singleton resolves its dependencies, which re-enter the same lock.

### V4 — a resolver per call, and a dry run before anything runs

`Resolver` carries the in-flight stack, so cycles report the full chain and two threads resolving
overlapping graphs cannot reject each other. Construction happens *outside* the cache lock and
publishes with `setdefault`. `_DryRunResolver` subclasses `Resolver` and overrides only the
instantiate step, so `validate()` walks the real traversal and reports every problem at startup.

**What this costs.** Two threads racing a cold singleton may both construct one and discard the
loser — acceptable only because container-built constructors are documented as side-effect free.
And `validate()` cannot see inside a `FactoryProvider` lambda, which is the honest price of having
an escape hatch at all.

## Design patterns

**Strategy.** `Provider` has three implementations — type, factory, instance — so the question
"where does this object come from" is answered by polymorphism rather than by a `lifetime ==` /
`kind ==` chain inside the resolver. Adding a provider that pulls a value from an environment
variable is a new class and no edits.

**Registry.** `ServiceCollection` is a registry keyed by service type. Splitting it from
`Container` is deliberate: registration is mutable, resolution is not, and the transition happens
exactly once at `build()`. That is what makes the read path lock-free.

**Builder.** `ServiceCollection` is a fluent builder whose terminal operation is `build()`,
returning an immutable `Container`. Every registration method returns `self` so the wiring reads
as a single expression in `main()`.

**Template Method by inheritance.** `_DryRunResolver` overrides `resolve` and `construct` from
`Resolver` to walk the same graph without building anything. The traversal logic — parameter
inspection, cycle stack, error messages — is shared; only the "and then instantiate" step differs.
That is why `validate()` catches exactly the errors a real resolve would.

**Facade.** `Container.resolve` and `Container.scope` are the only two methods application code
touches. Everything about providers, resolvers and caches is behind them.

## Key decisions and trade-offs

I chose constructor injection exclusively over property or setter injection, because a constructor
that lists its dependencies makes an unbuildable object impossible to create — the object is valid
the moment it exists. Property injection buys you cycle tolerance and optional dependencies at the
cost of half-constructed objects and `None` checks everywhere. I would flip only for framework
integration points where the framework owns construction and I cannot control the constructor.

I chose to keep the cycle-detection stack on a per-resolve `Resolver` rather than on the container.
Putting it on the container is simpler to write and creates a data race the first time two threads
resolve concurrently — thread A's partial stack rejects thread B's legitimate resolution. The cost
is one small object per resolve, which is nothing compared to the reflection it is about to do.

I chose to build outside the cache lock and publish with `setdefault`, rather than holding the
lock across construction. Holding it is the obvious implementation and it deadlocks: constructing
a singleton resolves its dependencies, which may be singletons, which re-enter the same lock. The
price is that two threads racing on a cold singleton may both construct it and one instance is
discarded — acceptable when construction is pure, and the reason a real container documents that
singleton constructors must not have side effects. If construction were expensive or side-effecting
I would move to a per-key lock or a `Future` placed in the cache before building.

I chose to make resolving a scoped service from the root an error rather than silently treating it
as a singleton. The silent version is the single most damaging DI bug in production — a captive
dependency, where a singleton holds a per-request connection forever. .NET's container made this
error explicit for exactly this reason, and it costs one `if`.

I chose eager `validate()` at startup over lazy discovery. It walks every type-provided
registration and reports every problem, not just the first, so a deploy fails with a complete list
rather than one error per redeploy. The limitation, visible in the demo output, is that factory
registrations are opaque to validation — the container cannot see inside a lambda. That is the
honest trade for having a factory escape hatch at all.

## Concurrency and failure modes

The registration table is frozen at `build()`, so reads need no synchronisation. The two mutable
structures are the singleton cache on `Container` and the instance cache on each `Scope`, both
guarded by a plain `Lock`. A `Lock` rather than an `RLock` is correct here precisely because the
code never re-enters it: check the cache under the lock, release, construct, re-acquire, publish
with `setdefault`. If someone "simplified" this to hold the lock across `provider.provide`, an
`RLock` would be required and the graph would construct single-file.

Races that remain benign: two threads may construct the same singleton concurrently, and one
instance is thrown away. Races that are not handled: a `Scope` is assumed to belong to one thread,
so two threads sharing a scope can both create a scoped instance — the `setdefault` still yields
one winner, but the loser's object is never disposed. If scopes were shared, disposal would need
to happen inside the lock.

Failure modes. A cycle is caught on the way down and reported as a chain, so the message names the
edge to break. A constructor parameter with no type hint and no default raises
`UnresolvableParameterError` rather than a confusing `TypeError` from the constructor itself. A
parameter typed with an unregistered class raises `UnregisteredServiceError` naming both the
missing type and its consumer. What still breaks: a `close()` that raises during scope disposal
aborts the remaining disposals — a real container wraps each in try/except and aggregates. A
factory that captures a scoped object and is registered as a singleton creates a captive dependency
the container cannot see. And nothing prevents a constructor from doing I/O, which makes
`validate()`'s dry run a genuine safety feature rather than an optimisation.

## Expectations by level

Target level for this problem: **Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A circular dependency — A needs B needs A — which must be reported with the cycle path, not blow the stack.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Registration and resolution are separate; the container holds a registry, not globals.
- Constructor injection works for a simple two-level graph.

### Senior — expected
- Lifetimes (singleton, transient, scoped) are explicit and enforced, not incidental.
- Cycle detection reports the path rather than recursing until the stack dies.
- Resolution is type-driven with an explicit override mechanism for ambiguity.
- Thread-safe singleton construction — no double-instantiation under concurrent resolve.

### Staff — differentiators
- Distinguishes construction-time cycles (fatal) from property/lazy cycles (resolvable) and says which are supported.
- Discusses when resolution should fail fast at registration versus at first resolve.
- Notices that scoped lifetimes need a disposal story and raises it.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Making everything a singleton because it is faster. This is how request state leaks between users
and how a `Connection` ends up shared across threads. Lifetime is a correctness decision, not a
performance one.

The captive dependency: a singleton whose constructor takes a scoped service. The scoped object is
captured for the process lifetime and its disposal never happens. Real containers detect this by
comparing lifetimes along each edge during validation, and that is the single most valuable check
to add next.

Detecting cycles with a boolean "visited" flag instead of a stack, which reports "there is a
cycle" without saying between what. The chain is what makes the error actionable.

Storing the resolution stack on the container. It works in every single-threaded test and fails
under load.

Using the container as a service locator — passing the container into business objects so they can
`resolve()` on demand. It compiles, and it hides every dependency from the type system, which is
the exact problem DI was meant to solve.

Forgetting that `from __future__ import annotations` turns annotations into strings, so
`inspect.signature` must be called with `eval_str=True`. The corollary bites too: with PEP 563 in
force a hand-quoted forward reference `x: "Foo"` evaluates to the *string* `"Foo"`, not the class,
and the container silently reports the dependency as unregistered. The demo classes are written
unquoted for exactly this reason.

## Follow-up questions

1. **How would you support two implementations of one interface?** Make the registration key a
   `(type, name)` tuple and let constructors opt in with an annotation carrying the name — for
   example `PEP 593` `Annotated[Notifier, "sms"]`. The resolver reads the metadata and looks up the
   keyed registration.
2. **How would you detect captive dependencies?** During `validate`, carry the parent's lifetime
   down the walk and flag any edge where a longer-lived service depends on a shorter-lived one.
   Singleton depending on scoped is an error; scoped depending on transient is fine.
3. **How would you break a legitimate cycle?** Inject a lazy proxy: register `Provider[T]` or a
   `Lazy[T]` wrapper that resolves on first use, so one side of the cycle is deferred past
   construction. The container still rejects the direct cycle, which keeps the accidental case
   loud.
4. **What about disposal order?** The scope disposes in reverse creation order, which is the right
   default because a dependent was created after what it depends on. Full correctness needs the
   dependency edges, not just creation order, and in practice reverse-creation is a good enough
   approximation.
5. **How would you make scopes nest (request inside a job)?** Give `Scope` a parent and have
   `get_or_create` walk up to find an existing instance before creating one. That turns the scope
   chain into a Composite and gives you per-tenant or per-transaction sub-scopes.
6. **How do you keep resolution fast?** Cache the resolved parameter plan per implementation type
   at `build()` time — `inspect.signature` is the expensive part, and it never changes. High-end
   containers go further and emit a compiled constructor expression per registration.
7. **How would you support decorators (wrapping a registered service)?** Register the decorator
   against the key and give its provider a reference to the previous registration, so
   `resolve(Repo)` returns `CachingRepo(RealRepo(...))`. This is the seam that makes AOP-style
   interception possible without touching call sites.
8. **Should the container be a singleton?** The composition root should own exactly one and pass it
   nowhere. Making it globally accessible turns it back into a service locator.

## Complexity

Registration is O(1). A resolve is O(V + E) over the reachable subgraph — one `inspect.signature`
per implementation and one dictionary lookup per edge — and the cycle check is O(depth) per edge
because the in-flight stack is a list; a set alongside it makes it O(1) and is worth it for deep
graphs. Cached singleton and scoped hits are O(1). `validate()` is O(V + E) over all registrations
and, importantly, allocates nothing. Space is O(registrations) for the table, O(distinct
singletons) on the container, O(distinct scoped services) per live scope, and O(depth) for the
resolution stack.

## Run it

```bash
python3 problems/di-container/solution.py
```

The demo wires a six-service application across all three provider kinds, validates the graph at
startup, and then shows each lifetime behaving differently inside one request scope: transients
distinct, the singleton shared, the scoped connection shared within the scope and closed on exit,
with a second request getting a fresh connection while the singleton survives. It then exercises
the four failures the container exists to catch: a scoped service requested from the root, a
two-node cycle reported with its full chain by both `validate()` and `resolve()`, a constructor
parameter with no registration, and a duplicate registration without an explicit override.
