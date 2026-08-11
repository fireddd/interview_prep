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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
