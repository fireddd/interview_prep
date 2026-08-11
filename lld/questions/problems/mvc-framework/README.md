# MVC Framework

> Build the machinery that sits between a socket and a controller function: routing, middleware,
> handler invocation and view rendering.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/mvc-framework)

## Problem

Every web framework you have used — Flask, Spring MVC, Rails, Express — is the same handful of
objects wired together. A single entry point receives a request, a router turns a URL into a
function reference, some chain of cross-cutting code runs before and after that function, the
function returns something that is not bytes, and something else turns it into bytes with the
right content type. The interviewer wants to know whether you can name those objects and give
each one a single job, because the moment you cannot, you end up with a 400-line `dispatch()`
that handles auth, routing, JSON encoding and error pages in one place.

The users here are application developers, not end users. They write `@route("/users/<int:uid>")`
and expect three things to just work: the path parameter arrives as an integer, an unmatched verb
produces 405 rather than 404, and a middleware they register first wraps everything registered
after it. Those expectations are the contract you are designing against.

What makes it non-trivial is the handler signature problem and the ordering problem. Handlers come
in shapes: some want the whole request, some want just the path params, some want a body parsed
into a dataclass. The framework must invoke all of them through one call site. And middleware is
an onion, not a list — the code before `next()` runs outward-in, the code after runs inward-out,
and where you place error translation decides whether your access log ever sees a 404.

## Requirements

### Functional

1. Register a handler against a URL rule and a set of HTTP verbs, via method call or decorator.
2. Match an incoming path to a rule, extracting named path parameters with `int`/`str` converters.
3. Distinguish "no such path" (404) from "path exists, wrong verb" (405).
4. Invoke handlers of differing signatures through a single dispatch call, coercing path params
   to the annotated type.
5. Run a registered middleware chain around dispatch, where a middleware may short-circuit and
   never call the next link.
6. Convert a handler's return value — dict, string, template-and-model, or a raw `Response` — into
   a `Response` with the correct content type.
7. Translate framework and application exceptions into HTTP status codes without the handler
   knowing about HTTP error formatting.

### Non-functional

Dispatch must be O(number of routes) with all regexes compiled once at registration, not per
request. The framework object graph is built at startup and read-only afterwards, so no locking is
needed on the hot path — routes are not mutated while serving. Adding a route, a middleware, a
handler shape or a view type must be additive: no edits to `FrontController`.

### Out of scope

No socket handling, WSGI/ASGI adapter, or HTTP parsing — a `Request` is handed to us already
parsed. No sessions, cookies, CSRF, static file serving, content negotiation via `Accept`, or
streaming responses. Templates are a one-line `str.format` engine; a real one would be a separate
problem.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Request` | Immutable inbound request: verb, path, headers, body, matched path params |
| `Response` | Outbound status, headers, body bytes; mutable so middleware can decorate it |
| `Method` | Closed set of supported HTTP verbs |
| `Route` | One compiled URL pattern bound to a handler and a verb set |
| `Router` | Registry of routes; compiles rules to regex and resolves path plus verb to a route |
| `HandlerAdapter` | Interface for invoking one shape of handler |
| `RequestHandlerAdapter` | Invokes handlers that take the whole `Request` |
| `PathParamAdapter` | Invokes handlers that take path params as typed keyword arguments |
| `AdapterRegistry` | Picks the first adapter that claims a handler |
| `ModelAndView` | Handler return value naming a template plus its model |
| `ViewResolver` | Template Method base: claims a return value and serialises it |
| `JsonViewResolver` | Serialises dicts and lists as `application/json` |
| `TemplateViewResolver` | Renders a `ModelAndView` through a named template |
| `PlainTextViewResolver` | Serialises a plain string |
| `ViewResolverChain` | Tries resolvers in order; passes a raw `Response` straight through |
| `Middleware` | Protocol for `(request, next) -> Response` |
| `AccessLogMiddleware` | Stateful middleware recording verb, path and final status |
| `FrontController` | Single entry point wiring router, adapters, views and middleware |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

There are two callers here and they are not the same person: the application developer who
registers routes and writes handlers and middleware, and the server that calls `handle` once per
request.

### `Router.add(rule, handler, methods=(Method.GET,), name=None) -> Route` and `Router.route(rule, methods=(Method.GET,))`
- **Caller must** register every route before the first `handle` call. The route table is built at
  startup and read without a lock afterwards; registering while serving is a race the framework
  does not defend against.
- **Guarantees** the rule is compiled to an **anchored** pattern once, at registration — never per
  request. `/users/<int:uid>` does not match `/users/1/delete`. `<int:name>` and `<str:name>` are
  the two converters.
- **Guarantees** first registration wins when two rules match the same path. There is no
  specificity sort, so `/users/new` must be registered before `/users/<name>` or it is
  unreachable.
- `route` is the decorator form and returns the handler **undecorated**, so it stays directly
  callable in a unit test.

### `Router.resolve(method, path) -> tuple[Route, dict[str, str]]`
- **Raises** `RouteNotFoundError` when no rule's *path* matched, and `MethodNotAllowedError` when
  one did but no route accepts the verb. Deliberately distinct: they become 404 and 405, and
  collapsing them breaks client retry logic. The price is that even a miss scans the whole table.
- **Guarantees** the returned params are **strings**. Coercion to the handler's annotated type
  happens at dispatch, not here.

### `FrontController.handle(request) -> Response`
The entire framework, from the server's point of view.
- **Caller must** supply an already-parsed `Request`. No socket, header or body parsing happens
  inside.
- **Guarantees** a `Response` for every routing and view failure and for any `HttpError` a handler
  raises: unmatched path, wrong verb, unclaimed handler signature and unrenderable return value
  all come back as a JSON error body rather than an exception.
- **Guarantees** exception translation happens *inside* the middleware chain, so a 404 is an
  ordinary `Response` by the time your access-log middleware sees it on the way out. That is the
  only reason the log records failures at all.
- **Raises**, honestly: anything a handler throws that is neither `HttpError` nor a
  `FrameworkError` propagates untranslated — a `ValueError` from a handler reaches the server. A
  `FrameworkError` escaping a *middleware* is caught at the outer edge and becomes a 500, on the
  grounds that an exception out of middleware is a framework bug, not an application error.
- Holds no state, so two identical requests produce two independent responses. Any state lives in
  the middleware you registered and is yours to make thread-safe.

### Handler contract
- Return a `dict` or `list` for `application/json`, a `str` for `text/plain`, a `ModelAndView` for
  a rendered template, or a `Response` to bypass rendering entirely.
- **Guarantees** whatever renders your value sets `Content-Type`. A view implementation cannot
  forget to.
- Anything else raises `ViewNotResolvableError` and becomes a 500 — a loud failure at dispatch
  rather than a `TypeError` in the socket layer.
- Raise `HttpError(status, message)` to abort with a status code without knowing how errors are
  formatted.
- A handler taking the whole `Request`, and one taking path params as annotated keyword
  arguments, are invoked through the same call site. A signature no adapter claims raises
  `UnsupportedHandlerError`.

### Middleware contract — `(request, next) -> Response`
- **Caller must** return a `Response`. Returning `None`, or calling `next` twice, is undetected —
  the second call runs the handler a second time.
- **Guarantees** registration order is outermost-first, and that short-circuiting by returning
  without calling `next` still runs every outer link's post-processing.

### Read-only views
`Response.text()` decodes the body. `Request` is frozen — `with_params` returns a new one — while
`Response` is mutable precisely so middleware may decorate headers on the way out.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one dispatch with an if-chain

`dispatch(request)` checks the path against a chain of string comparisons, calls the right
function, `json.dumps` the result and sets `Content-Type`. Forty lines, no indirection, and every
new endpoint is one more `elif`.

**What breaks.** `/users/42` has no fixed string to compare, so every branch grows its own
`path.split("/")` and its own `int()`. And the framework exists so application developers can add
endpoints — but adding one means editing the framework's only method. That is the wrong direction
for a thing whose whole job is to be extended.

### V2 — a router of compiled patterns

`Router` compiles `/users/<int:uid>` to a regex at registration, `@route` registers, and `resolve`
returns the route plus the extracted params. Two-phase matching remembers that a path matched even
when the verb did not, so a POST to a GET-only rule is 405 and not 404.

**What breaks.** Handlers do not agree on a signature. Some want the whole `Request`, some want
`uid` as a typed keyword. `dispatch` sprouts an `if len(sig.parameters) == 1`. Return values
disagree too — dict, string, `ModelAndView` — so the encoder grows a parallel chain.

### V3 — adapters in, resolvers out

`AdapterRegistry` picks the first `HandlerAdapter` that claims a handler, so `_dispatch` has one
call site whatever the signature. `ViewResolverChain` asks each resolver `supports(value)`, and
`ViewResolver.render` fixes serialise-then-wrap so no resolver can forget its content type.

**What breaks.** Ordering. Auth wants to reject before anything expensive runs; the access log
wants to see the final status, including errors. Both want to be outermost, and a flat list of
before/after hooks cannot express "wrap". Worse, if exception translation sits *outside* the chain,
a 404 never reaches the log at all.

### V4 — the chain is an onion, and translation lives inside it

`handle` folds middleware into nested closures, so the code after `next(request)` is the "after"
half — no second hook to keep in sync — and `auth_middleware` short-circuits by returning rather
than calling on. `_guarded_dispatch` sits at the centre, so a 404 is an ordinary `Response` before
`AccessLogMiddleware` sees it.

**What this costs.** Containment is only partial: a middleware that *raises* skips the translator
and lands in the outer `except FrameworkError` as a 500. That is deliberate — an exception escaping
middleware is a framework bug, not an application error — but it means registration order is
load-bearing and nothing in the type system says so.

## Design patterns

**Front Controller.** `FrontController.handle` is the only method a server needs to call. Every
request passes through it, which is what makes cross-cutting concerns installable in one place
instead of copy-pasted into each handler. Without it, "add request IDs to every response" is a
sweep through every controller.

**Chain of Responsibility.** The middleware stack is folded into nested closures in `handle`, each
link receiving `next`. A link may return early (`auth_middleware` does) and the rest of the chain
never runs. Building the chain by folding closures rather than by looping over an index means the
"after" half of each middleware is just the code following `next(request)` — no separate
`process_response` hook to keep in sync.

**Adapter.** `HandlerAdapter` and its two implementations exist so that `_dispatch` has exactly one
call site regardless of what the handler's signature looks like. Adding a "handler that wants the
JSON body deserialised into a dataclass" is a new adapter class registered in `AdapterRegistry`,
not an `if` in the dispatcher.

**Template Method.** `ViewResolver.render` fixes the invariant sequence — serialise, then wrap in a
`Response` with the resolver's content type — and leaves only `serialise` to subclasses. That is
why no view implementation can forget to set `Content-Type`.

**Strategy plus Chain.** `ViewResolverChain` selects among view strategies by asking each one
`supports(value)`. The handler's return type, not a configuration flag, decides the renderer.

**Registry.** `Router` is a registry keyed by compiled pattern; `AdapterRegistry` is a registry
ordered by priority. Both make the extension point "append to a list" rather than "modify a
conditional."

## Key decisions and trade-offs

I chose a linear scan over pre-compiled regexes rather than a trie or a single mega-regex, because
a typical service has tens of routes and the scan is nanoseconds. I would flip to a prefix trie the
moment route count reaches the hundreds or someone needs longest-prefix mounting for sub-apps —
the `Router.resolve` signature does not change, which is the point of hiding it behind a class.

I chose to have the router do a two-phase match — remember that a path matched even when the verb
did not — rather than returning the first hit. Getting 405 versus 404 right is cheap here and
impossible to bolt on later without the router remembering that state. The cost is that a request
to a non-existent path scans every route; a trie would short-circuit that.

I chose to place exception translation *inside* the middleware chain, in `_guarded_dispatch`, not
outside it. This means a 404 is an ordinary `Response` by the time `AccessLogMiddleware` sees it,
so the access log records errors — which is what you actually want in production. The trade-off is
that a middleware which raises (rather than returns) bypasses the translator and lands in the
outer `except FrameworkError`, producing a 500. That is deliberate: an exception escaping
middleware is a framework bug, not an application error. I made `auth_middleware` short-circuit by
returning a `Response` for exactly this reason.

I chose annotation-driven coercion in `PathParamAdapter` over converter-driven coercion in the
route. Both work; annotations put the type next to the code that uses the value and match how
FastAPI reads. The trap — and the reason for the comment in the code — is that
`from __future__ import annotations` turns every annotation into a string, so the adapter must
call `inspect.signature(handler, eval_str=True)` or the `is int` check silently never fires and
every param arrives as a string.

I chose to make `Response` mutable and `Request` frozen. Middleware routinely decorates responses
with headers on the way out; letting it mutate the request in place would make the "which link
changed this?" question unanswerable. When routing needs to attach path params, `with_params`
returns a new request instead.

## Concurrency and failure modes

There is no shared mutable state on the request path: `Router`, `AdapterRegistry` and
`ViewResolverChain` are populated at startup and only read afterwards, and each request gets its
own `Request` and `Response`. That is why there is not a single lock in the file, and saying so
explicitly is worth more than adding one. The exception is stateful middleware:
`AccessLogMiddleware.entries` is appended to from every request thread. `list.append` happens to be
atomic under CPython's GIL, but I would not rely on that in a real framework — a lock or a queue
drained by a writer thread is the honest answer, and on a free-threaded build it is mandatory.

Registering routes after the server has started is the real race, and this design does not defend
against it. The fix is either a `freeze()` call that flips the router to read-only, or copy-on-write
of the route list. Both are one-liners; the point is to pick one deliberately.

Failure modes the design absorbs: a handler raising `HttpError` becomes a status code without the
handler knowing about response formatting; an unknown return type raises `ViewNotResolvableError`
and becomes a 500 rather than a `TypeError` in the socket layer; a handler whose signature no
adapter claims fails loudly at dispatch. What it does not absorb: a middleware that calls `next`
twice will run the handler twice, and a middleware that never calls `next` and forgets to return
will produce `None` where a `Response` is expected. A stricter framework would validate the return
type at the link boundary.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A POST to a path registered only for GET must produce 405, not 404 — which
> means the router has to remember that a *path* matched after the verb check failed. And that
> failure still has to appear in the access log, which is only true if exception translation sits
> inside the middleware chain rather than wrapped around it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Routes register and dispatch; a path parameter reaches the handler with the right type.
- `Request`, `Response`, `Route` and `Method` are objects and an enum, not dicts and bare strings
  threaded through a `dispatch()` function.

### Senior — expected
- The router does a two-phase match, so "no such path" and "wrong verb" are different answers
  rather than whichever route hit first.
- Rules compile to anchored patterns once at registration — `fullmatch`, not `match`, and not per
  request.
- Middleware is folded into nested closures, so a link can short-circuit by returning and every
  outer link still runs its post-processing.
- Error translation sits inside the middleware chain, which is what makes the access log see the
  404s and 500s at all.

### Staff — differentiators
- Treats the handler-signature problem as an Adapter seam and can say what "a handler that wants
  the body parsed into a dataclass" costs: one class, no edit to the dispatcher.
- States that the route table is startup-only and that runtime registration needs a `freeze()` or
  copy-on-write, instead of presenting the absence of locks as free.
- Chooses deliberately between first-registration-wins and a specificity sort for overlapping
  rules, and names which one surprises users.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Regex-matching the path without anchoring it. `re.match` on `/users/(\d+)` happily matches
`/users/1/delete`; the code uses `fullmatch`, which is the whole fix.

Collapsing 404 and 405. Candidates return the first route whose path matches and never notice they
have made "wrong verb" indistinguishable from "no such resource" — a real API bug that breaks
client retry logic.

Building middleware as a list iterated with an index and a separate `process_response` hook. It
works, but it forces every middleware to be a class with two methods and makes short-circuiting
awkward. The closure fold gives you before, after and short-circuit for free.

Putting error handling outside the middleware chain, so the access log never records a single
failed request. This is the most common ordering bug in hand-rolled frameworks and it is invisible
until you go looking for the 500s.

Rendering inside the handler. If controllers return `json.dumps(...)` themselves, you have no seam
for content negotiation, no consistent error envelope, and every handler now knows about HTTP.

Forgetting that string annotations defeat `is int` under `from __future__ import annotations` —
the failure is silent, and the symptom is a dict lookup that misses because the key is `"1"` and
not `1`.

## Follow-up questions

1. **How would you add sub-application mounting (`app.mount("/api/v1", other_router)`)?** Give
   `Router` a prefix and delegate: on resolve, strip the prefix and recurse into the child router.
   A trie keyed on path segments makes this natural and turns mounting into inserting a subtree.
2. **How would you support async handlers?** Add an `AsyncHandlerAdapter` and make the middleware
   chain awaitable. The fold is the same; the difficulty is that a chain must be uniformly sync or
   async, so you either pick one or run sync handlers in a thread pool from an async chain.
3. **How would you do content negotiation on `Accept`?** `ViewResolverChain.resolve` currently
   dispatches on the return type. Pass the request in and let each resolver's `supports` see both
   the value and the requested media type; a dict then renders as JSON or XML depending on the
   header.
4. **How would you add per-route middleware?** Store a middleware list on `Route` and fold the
   route-local chain around `_dispatch` inside `_guarded_dispatch`, keeping the global chain
   outside it. Ordering becomes global-outer, route-inner, which is what users expect.
5. **Where does dependency injection fit?** The adapter layer. A `DependencyAdapter` inspects
   parameter annotations, resolves anything that is not a path param from a container, and passes
   it as a keyword — that is exactly how FastAPI's `Depends` works.
6. **How do you handle a handler that needs the raw body and a parsed body?** Keep `Request.body`
   as bytes and make parsing a lazily-computed property or an adapter concern. Parsing eagerly in
   the framework costs you signature verification for webhooks.
7. **What breaks if two routes match the same path?** First registration wins today. If that is
   surprising, sort routes by specificity (static segments before parameterised ones) at freeze
   time, the way Flask does, and raise on exact-duplicate rules.
8. **How would you test middleware ordering?** Exactly as the demo does: a stateful middleware that
   records, plus an assertion that an outer middleware's post-processing ran even when an inner one
   short-circuited.

## Complexity

Route registration is O(len(rule)) to compile the pattern. Resolution is O(R) regex matches for R
routes, each O(len(path)) for these simple patterns. Adapter selection is O(A) signature
inspections per request — `inspect.signature` is not free, so a production framework caches the
resolved adapter and parameter plan on the `Route` at registration time, making it O(1). View
resolution is O(V) `supports` calls. Middleware adds O(M) frames. Space is O(R + A + V + M),
all fixed at startup, plus O(1) per in-flight request.

## Run it

```bash
python3 problems/mvc-framework/solution.py
```

The demo registers five routes across three handler shapes and three view types, then walks a
happy path (plain text, JSON, template) before exercising the interesting cases: an auth
middleware short-circuiting with 401 while the outer middleware still stamps its response header,
an `int` converter refusing a non-numeric segment, a path that matches with the wrong verb
returning 405, and a handler aborting with `HttpError`. The access log printed at the end proves
every request — errors included — traversed the full chain.
