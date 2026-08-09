# Extensions — MVC Framework

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Body-bound handlers *(SDE-1)*

**Ask.** Application developers are tired of writing `request.body["name"]` and hand-checking that
it is a string. They want to declare a dataclass, annotate a handler parameter with it, and have
the framework hand them a validated object — the way FastAPI does with Pydantic models. A body
that does not fit the dataclass must never reach the handler.

**Requirements.**
1. A handler parameter annotated with a dataclass is bound from `request.body`.
2. Path params and a body model may appear in the same signature:
   `def replace_user(uid: int, payload: NewUser)` — `uid` still arrives as an `int`.
3. Missing required fields, unknown fields, wrong scalar types and a non-object body all become
   `422` with a message naming the offending field. The handler is not invoked.
4. Existing handler shapes (`request`-taking, path-param-taking) keep working untouched.

**Contract delta.** None for existing handlers. The handler contract gains one shape; the failure
mode is `HttpError(422)`, which the existing translator already renders.

**Why this tier.** `HandlerAdapter` plus `AdapterRegistry` is exactly the "handlers come in shapes"
seam. This is one new adapter class registered *ahead of* `PathParamAdapter` — the price the README
claims in its Staff differentiators, paid. If you edited `FrontController._dispatch`, the seam went
unused. The one trap worth hitting: `PathParamAdapter.supports` is a greedy fallback that claims
any handler without a `request` parameter, so registration order decides whether you get a clean
422 or a confusing 500.

Solution: [`extension_1_body_model.py`](extension_1_body_model.py)

## Extension 2 — Per-route middleware and a route-scoped rate limiter *(Senior)*

**Ask.** `/reports` runs an expensive query and needs a rate limit; `/health` must stay free and
unlimited. Registering the limiter globally and having it check the path is the copy-paste answer.
Give routes their own middleware chains instead, and put a token bucket on one of them.

**Requirements.**
1. Middleware may be attached to a single route. `Route` is frozen and slotted — it cannot grow a
   field without editing `solution.py`, so attachment lives beside registration in a side table.
2. Ordering is global middleware outermost in registration order, then route middleware in
   attachment order, then the handler. Prove it with a recorder, not by reading the code.
3. A route middleware may abort by raising `HttpError`; it is translated like a handler's.
4. The token bucket refills on an injected clock, caps at capacity, and is scoped to its route.
5. A 404 or 405 runs every global link and zero route links — the route chain cannot exist before
   `resolve` names the route.

**Contract delta.** The ordering guarantee extends to two nested chains. New clause: a route-local
middleware raising `HttpError` is translated normally; the existing "a `FrameworkError` escaping
*global* middleware is a 500" clause is unchanged and explicitly does not cover route-local links.

**Why this tier.** The solution deliberately puts exception translation *inside* the middleware
chain, which splits middleware into two populations with different failure semantics the moment
you add a second chain: raise in a route link and you get 429, raise the identical error in a
global link and you get 500. Deciding where the route fold goes — after `resolve`, inside
`_guarded_dispatch` — is the whole exercise, and the state (buckets, refill on a clock) is what
makes the ordering observable.

Solution: [`extension_2_route_middleware.py`](extension_2_route_middleware.py)

## Extension 3 — Hot plugin route installation *(Staff)*

**Ask.** Plugins ship route tables and are loaded and unloaded from an admin endpoint while the
process is serving traffic. Installing a plugin must publish all of its routes at once, removing
it must retract all of them at once, and neither may slow down the request path.

**Requirements.**
1. `install(plugin, specs)` and `uninstall(plugin)` mutate the route table at runtime. A partially
   visible plugin — one route resolvable, another 404 — is never observable.
2. `resolve` stays lock-free. No mutex on the hot path.
3. `add` becomes startup-only, closed by `freeze()`.
4. A hot-installed rule that would be unreachable behind an existing one is rejected loudly, with
   the shadowing rule named. A rejected install publishes nothing at all.
5. Demonstrate it under real threads: readers scanning while a writer churns the table, asserting
   no torn read and no generation going backwards.

**Contract delta.** `Router.add` raises after `freeze()`. `resolve`'s guarantee is restated (see
below). `install` and `uninstall` are new and return the generation they published. Handlers,
middleware and views see nothing different.

**The tension.** Two contract clauses break at once. First: *"the route table is built at startup
and read without a lock afterwards; registering while serving is a race the framework does not
defend against."* Locking `resolve` would honour it and put a contended mutex on the hottest path
to defend against a weekly write. The resolution is copy-on-write with a **deliberately weaker**
promise — *every `resolve` is served by exactly one generation of the table; a plugin is atomically
visible or atomically absent; a request that started before the swap may be served by the previous
generation, and staleness is bounded by one generation.* Note it is per-`resolve`, not
per-`request`: `handle` resolves once today so they coincide, but promising per-request would be a
guarantee the code does not enforce. The reward for stating it this way is that `Router.resolve` is
inherited **unchanged** — `for route in self._routes` binds the attribute once, so rebinding an
immutable tuple is already atomic under it; only the mutating `add` had to go.

Second: *"first registration wins."* A plugin route shadowed by a core route is silently dead, and
the plugin author cannot see the table to find out. So the two registration paths get different
semantics on purpose — silent at startup (the author is reading the whole file), raising at
runtime. And the shadow check is an explicit approximation: it probes one synthetic path per rule
rather than deciding regex containment, false negatives are possible for partial overlaps, and
`allow_shadowed=True` is the escape hatch. Naming that bound is the job; pretending the check is
exact is the failure.

Solution: [`extension_3_hot_routes.py`](extension_3_hot_routes.py)
