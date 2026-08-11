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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
