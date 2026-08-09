# Design patterns, and when each one earns its keep

Patterns are compression for conversations, not points on a scorecard. Use one when it removes a
conditional that would otherwise grow every time the business changes, and say so out loud. The
notes below pair each pattern with the moment it becomes the obvious answer and the moment it
becomes over-engineering.

## Creational

**Factory / Abstract Factory.** Use when the caller should not know which concrete class it gets:
a `NotificationChannel` chosen from config, a `Vehicle` created from a parsed type code. It earns
its keep the moment adding a new variant would otherwise mean editing a switch statement in three
places. It is over-engineering when there are two variants and there will never be a third — a
plain constructor call is clearer.

**Builder.** Use when an object has many optional fields and a half-built instance is invalid — a
`Pizza`, an HTTP request, a document with optional headers and footers. The real signal is a
constructor with more than four parameters, or a telescoping set of constructors. Skip it for
value objects with two fields.

**Singleton.** Use sparingly, and prefer dependency injection. Legitimate cases are genuinely
process-wide resources: a connection pool, a metrics registry. It hurts when it becomes a global
variable that makes tests order-dependent — if you cannot construct two of them in a test, you
will feel it.

**Prototype.** Cloning a configured object is cheaper than rebuilding it — game entities spawned
from a template, pre-configured report definitions. Rare in interviews; mention it for tile
engines and game worlds.

**Object Pool.** Reuse expensive-to-create objects: database connections, threads, buffers. The
interesting part is never the pool, it is the eviction and the borrow/return discipline under
failure. What happens when a borrower dies without returning?

## Structural

**Adapter.** Normalise incompatible interfaces behind one you control — wrapping three payment
gateways with different signatures, or handler functions that take different argument shapes. The
tell is "I have two things that do the same job but do not look alike."

**Decorator.** Add behaviour without subclassing, and stack it: pricing add-ons on a coffee order,
compression then encryption on a stream, retry wrapping logging wrapping the real call. Use it
when combinations multiply — three add-ons means eight subclasses but three decorators.

**Facade.** One simple entry point over a subsystem with many parts. Most `*Service` classes are
facades. Useful for keeping the demo in your interview short.

**Composite.** Treat a leaf and a group of leaves identically — file system directories, nested
UI components, permission groups containing permission groups. The moment you write "and it can
also contain other ones of itself," this is your pattern.

**Proxy.** Stand in for the real object to add lazy loading, access control, or caching without
the caller knowing. ORM lazy relations and RBAC checks are the canonical uses.

**Flyweight.** Share immutable intrinsic state across many instances — glyphs in a text editor,
tiles in a game world, cell formatting in a spreadsheet. Only reach for it when object count is
genuinely in the millions; otherwise it is premature.

**Bridge.** Separate an abstraction from its implementation so both vary independently — a
cross-platform UI toolkit where `Button` is the abstraction and the renderer is the
implementation. Rare, but it is the correct answer for toolkit problems.

## Behavioural

**Strategy.** The workhorse. Any time a rule varies — eviction policy, pricing, matching,
dispatch, rate-limit algorithm — make it an interface with pluggable implementations. If you
learn one pattern properly, learn this one; it answers most "how would you add X" follow-ups.

**State.** When an object's behaviour changes with its state and the transitions are non-trivial:
a vending machine, an order lifecycle, a circuit breaker moving between closed, open and
half-open. Prefer it over a state enum plus if-else once you have more than about four states or
transitions that fire side effects.

**Observer.** One change, many interested parties: notifications, feed fan-out, UI updates,
auction bid broadcasts. The follow-up is always about failure and back-pressure — what if a
subscriber is slow or throws?

**Command.** Encapsulate an action as an object so it can be queued, logged, replayed or undone.
Undo/redo, job schedulers, and event sourcing all lean on it. The undo pairing (`execute` /
`undo`) is what makes it more than a lambda.

**Chain of Responsibility.** A request passes down a line of handlers, each of which may handle it
or pass it on: middleware pipelines, validation rules, approval workflows. Note explicitly whether
handlers may short-circuit — that detail is usually the interesting design question.

**Template Method.** The base class fixes the sequence of steps, subclasses fill in the blanks —
report rendering, game turn structure, request lifecycle. Useful when the *order* is the
invariant.

**Iterator.** Traverse without exposing internals. Worth mentioning for custom collections and
paginated feeds; usually a language feature rather than a hand-rolled class.

**Mediator.** Objects talk through a hub instead of to each other — chat rooms, air traffic
control, elevator banks coordinating cars. It converts an N² mesh of references into N.

**Memento.** Capture and restore state without violating encapsulation — editor snapshots,
checkpointing. Often paired with Command for undo: Command for small reversible actions, Memento
when reversing is harder than snapshotting.

**Visitor.** Add operations to a stable object hierarchy without editing it — evaluating,
printing, and type-checking an AST. Only worth it when the hierarchy is stable and the operations
are many; otherwise it is friction.

## Concurrency and resilience idioms

Not GoF, but they carry more weight in senior rounds than half the patterns above.

**Producer–Consumer** with a bounded queue is the default answer for decoupling arrival rate from
processing rate — job schedulers, print spoolers, notification dispatch. Bounded, not unbounded:
the bound is what gives you back-pressure instead of an out-of-memory error.

**Circuit Breaker** stops hammering a failing dependency: closed, open, half-open, with a probe
after a cool-down. Pair it with timeouts; a breaker without timeouts protects nothing.

**Token Bucket / Sliding Window** are the two rate-limiting shapes worth knowing cold. Token
bucket allows controlled bursts and is cheap; sliding-window log is exact but stores timestamps;
sliding-window counter is the practical compromise.

**Optimistic vs pessimistic locking** is the booking-problem question. Optimistic — version the
row, retry on conflict — wins when conflicts are rare. Pessimistic — lock the seat — wins when
they are common and retries would thrash.

**Idempotency keys** make retries safe. Any operation that charges money or creates a booking
should accept one, and you should volunteer this before being asked.

## A short decision guide

If the variation is *an algorithm*, use Strategy. If it is *a lifecycle*, use State. If it is *a
sequence of optional steps*, use Chain of Responsibility. If it is *notification*, use Observer.
If it is *an action you may need to reverse*, use Command. If it is *a tree that nests itself*,
use Composite. If it is *incompatible interfaces*, use Adapter. Everything else, start with a
plain class and let the second requirement tell you which pattern you actually needed.
