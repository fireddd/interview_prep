# Extensions — Dependency Injection Container

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Decorating a registered service *(SDE-1)*

**Ask.** Operations wants every call into `UserStore` logged, and the product team wants reads
cached for the life of a request. Neither team wants to touch the store itself, and no call site
should learn that anything changed — `resolve(UserStore)` must keep returning something that
behaves like a `UserStore`.

**Requirements.**
1. A new registration verb, `decorate(key, decorator)`, wraps whatever is currently registered for
   `key`. The decorator's own dependencies are injected by the container as usual.
2. Decorators stack: registering two produces `Outer(Inner(Real(...)))`, with the last registration
   on the outside.
3. The key's lifetime is unchanged. A decorated scoped service is still one instance per scope,
   and scope exit still disposes the whole chain in reverse creation order.
4. Decorating a key nobody registered is an error, not a silent registration.

**Contract delta.** None for the caller — that is the point of this tier. One honest caveat worth
saying out loud: a decorated registration is no longer a `TypeProvider`, so `validate()` skips it
exactly as it skips factories. Decoration buys call-site transparency and pays for it at the
startup gate.

**Why this tier.** `Provider` is already the Strategy seam for "where does this object come from",
so a decorator is just a provider holding the previous provider. `Resolver`, `Scope` and
`Container` are untouched. The one trap: do not register the decorator with a `TypeProvider` and
let the container inject its `inner` parameter by key — the key now points at the decorator, so the
container would resolve the decorator to build the decorator. The inner edge comes from the
provider chain, never from the registration table.

Solution: [`extension_1_decorators.py`](extension_1_decorators.py)

## Extension 2 — Nested scopes: a request inside a job *(Senior)*

**Ask.** A batch job opens one database transaction and then handles many requests inside it. The
transaction must be shared by every request in the job; each request still gets its own log and
disposes it when it finishes. Both are "scoped" lifetimes, but they are different boundaries.

**Requirements.**
1. A scope may have a parent. A scoped key is served by the **nearest ancestor that already holds
   it**; otherwise it is created in the scope that asked, and that scope owns it.
2. Closing a child disposes only what the child created. A child that disposed an inherited
   instance would break every sibling.
3. Closing a parent closes its live children first, then its own instances in reverse creation
   order.
4. A closed scope is dead: resolving from it, or nesting under it, raises rather than quietly
   creating an instance nobody will ever dispose.
5. Singletons still come from the container's single cache, at any depth.

**Contract delta.** Additive. `child(name)` is new; `Container.scope()` still returns a flat scope
that behaves exactly as before, and the root still raises `ScopeRequiredError` for a scoped key.
The base contract's "confine a scope to one thread" now reads "confine a scope *tree* to one
thread" — an ancestor cache read is another unsynchronised window.

**Why this tier.** Ownership is the whole extension, and it is where the invariants live: the
lookup rule and the disposal rule have to agree, or you get either a double-dispose or a leak. It
turns the scope chain into a Composite and forces the reader to decide who owns an instance at the
moment it is created, not at the moment it is used.

Solution: [`extension_2_nested_scopes.py`](extension_2_nested_scopes.py)

## Extension 3 — `Lazy[T]`: deferring an edge without deferring the errors *(Staff)*

**Ask.** `OrderService` needs to notify; `NotificationService` needs to read the order it is
notifying about. That is a legitimate cycle, and the container refuses it — correctly, because
constructing either eagerly requires the other to exist first. Support `Lazy[T]` as a constructor
annotation so one side of the cycle is resolved on first use. Then decide what the container is
still allowed to promise.

**Requirements.**
1. `Lazy[T]` is accepted anywhere a plain annotation is, and `Lazy.get()` memoises — an injection
   site sees one instance, the same as an eager parameter, even for a transient target.
2. A cycle made only of eager edges stays fatal, with the full chain. Laziness must not make the
   *accidental* cycle quieter.
3. `validate()` still reports a missing binding behind a lazy edge **at startup**. The annotation
   names its target; there is no excuse for finding it missing in production.
4. `validate()` rejects a lazy cycle that cannot converge, and a singleton holding
   `Lazy[<scoped>]`.
5. Whatever failure genuinely remains at first use must raise, naming the key — never resolve
   against a dead or wrong scope.

**Contract delta.** `validate()` gains two problem kinds (deferred cycle, captive lazy) and now
reports **one line per cycle** instead of one per participating key — a cycle is one wiring defect.
`resolve()` is unchanged, including `CircularDependencyError` for eager cycles and
`ScopeRequiredError` for a scoped key at the root, which a `Lazy` must not smuggle past. Factories
stay opaque: a `Lazy` built by hand inside a lambda is invisible to every check, same as everything
else in a lambda.

**The tension.** The container's selling point is the startup gate: *`validate() == []` implies
every type-registered key is constructible, and a resolve that returns has a fully built graph
behind it.* A lazy edge breaks that implication — a wiring mistake behind the edge now fails on
whichever request first forces it. Worse, some lazy graphs never fail; they quietly produce the
wrong graph.

The resolution is to defer the *construction*, not the *errors*. Laziness is a property of an edge,
and an edge is visible statically, so `validate()` keeps walking through lazy edges and merely
stops counting them as construction edges for cycle purposes. The renegotiated promise:

> `validate() == []` implies every deferred edge has a binding, and every deferred cycle converges —
> forcing a `Lazy` returns an object on the same graph the resolve produced. The only failure left
> at first use is **timing**: forcing a `Lazy` against a scope the caller already closed. That is a
> caller error, not a wiring error, and it raises naming the key.

The non-obvious part is check 4. A `Lazy` proxy alone does not break a cycle — the **cache** does.
If every node on the cycle is `TRANSIENT`, forcing the lazy builds a second copy of the object that
holds it, so `orders.notifier.get().orders is not orders`, and nothing raises. So a lazy cycle is
legal only if some node on it is a singleton or a scoped service. And a singleton holding
`Lazy[<scoped>]` is reported because deferral makes a captive dependency *worse*, not better: the
scope it would resolve against may be closed, or may belong to a different request.

Solution: [`extension_3_lazy_resolution.py`](extension_3_lazy_resolution.py)
