# Recall — Phase 4: Behavioral Design Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase4_behavioral`.

## Day 24 — Strategy Pattern
- Q: State Strategy's intent — what does it let vary independently of what?
  A: Define a family of interchangeable algorithms, encapsulate each, so the
     algorithm can vary independently from the client that uses it. You swap
     behavior at runtime.
- Q: In Python, when do you need a Strategy CLASS instead of just passing a function?
  A: A plain function is enough when the strategy is stateless (e.g. `sorted(key=...)`).
     Use a class only when the strategy carries configuration/state via `__init__`.
- Q: What structural smell does Strategy replace, and what's the most Pythonic form?
  A: It replaces an if/elif chain that selects an algorithm (an OCP violation).
     Most Pythonic implementation: a dict mapping keys -> functions.
- Q: What's the common misuse of Strategy?
  A: Wrapping a trivial stateless one-liner in a full ABC + subclass hierarchy
     when a bare function would do — ceremony with no payoff.

## Day 25 — Observer Pattern
- Q: State Observer's intent.
  A: A one-to-many dependency: when one object (the subject) changes state, all
     its dependents (observers) are notified automatically.
- Q: How does classic Observer differ from Pub/Sub?
  A: In Observer the subject holds direct references to its observers (tight
     coupling). Pub/Sub inserts a broker/event bus so publisher and subscriber
     don't know each other — looser, better for distributed systems.
- Q: What are the two classic failure modes to watch for?
  A: Memory leaks from observers that never unsubscribe, and ordering issues
     (observers fired in an unexpected / nondeterministic order).
- Q: What are the Pythonic mechanisms for Observer?
  A: An EventEmitter with callback functions; or property setters / `__setattr__`
     to fire notifications on attribute change (Django signals, asyncio events).

## Day 26 — Command Pattern
- Q: State Command's intent and what it decouples.
  A: Encapsulate a request as an object so you can parameterize, queue, log, and
     undo operations — decoupling the invoker from the receiver.
- Q: What's the mechanism that makes undo/redo possible?
  A: Each command stores both `execute()` and `undo()`; a history stack of command
     objects lets you replay forward or reverse backward.
- Q: When does a closure/lambda suffice vs a full Command object?
  A: A closure is fine for a fire-and-forget action; use a Command object when you
     need undo, logging, serialization, or queuing.
- Q: What is a Macro Command?
  A: A composite command holding a list of commands, executed and undone as one
     unit.

## Day 27 — Template Method Pattern
- Q: State the intent and the "Hollywood Principle" it follows.
  A: Define the skeleton of an algorithm in a base class, letting subclasses
     override individual steps without changing the structure. Hollywood
     Principle: the base class calls the subclass — "don't call us, we'll call you."
- Q: What are the three kinds of steps in a template method?
  A: Abstract (subclass MUST implement), concrete (base provides a default), and
     hook (optional override; base has an empty/default body).
- Q: Template Method vs Strategy — what varies and via what mechanism?
  A: Template Method varies individual STEPS via inheritance (override step 2 & 4);
     Strategy swaps the WHOLE algorithm via composition. Prefer Strategy when only
     one step varies or you want looser coupling.
- Q: When is Template Method the wrong tool?
  A: When simple variation is better served by injecting a function (higher-order
     function / context manager) instead of an inheritance hierarchy.

## Day 28 — State Pattern
- Q: State the intent and what conditional structure it eliminates.
  A: Let an object alter its behavior when its internal state changes, so it
     appears to change class. Eliminates sprawling state-based if/elif ladders.
- Q: What is the structural mechanism, and who drives transitions?
  A: Each state is its own class implementing a shared interface; states (or the
     context) decide the transition to the next state. Adding a state = a new
     class, no edits to existing ones (OCP).
- Q: State vs Strategy — how do you tell them apart?
  A: Both inject behavior via an object, but State transitions ITSELF automatically
     from internal state and states know about each other; Strategy is chosen by
     the client and strategies are independent.
- Q: What's the Pythonic shortcut for simple state machines?
  A: A dict-based table like `{state: {event: next_state}}` when states have no
     rich per-state behavior.

## Day 29 — Chain of Responsibility Pattern
- Q: State the intent.
  A: Decouple the sender of a request from its receiver by passing the request
     along a chain of handlers until one handles it.
- Q: What's the classic mechanism vs the Pythonic one?
  A: Classic: a linked list of Handler objects, each holding a successor.
     Pythonic: a list of functions run as a pipeline.
- Q: Name the real-world instance you should cite in an interview.
  A: Web-framework middleware IS Chain of Responsibility — each middleware
     processes or passes the request on. Also validation, support escalation, logging.
- Q: When do you reach for Chain of Responsibility?
  A: When several handlers might process a request and you don't want the sender
     coupled to which one — handlers can be reordered or added without touching it.

## Day 30 — Iterator Pattern
- Q: How is the Iterator pattern built into Python?
  A: The iterator protocol: `__iter__` returns an iterator and `__next__` yields
     items, raising `StopIteration` at the end. You almost never write the GoF
     Iterator class in Python.
- Q: How do generators relate to iterators, and what does `yield from` add?
  A: `yield` turns a function into an iterator, replacing explicit iterator classes;
     `yield from` delegates to a sub-iterator — ideal for recursive tree traversal.
- Q: What gives you laziness, and where do ready-made iterators live?
  A: A generator expression `(x for x in data)` is lazily evaluated; `itertools`
     supplies composable iterators (chain, islice, groupby, ...).
- Q: What are the go-to real-world uses?
  A: Paginated API clients, streaming file processing, and tree traversal —
     sequential access without materializing everything at once.

## Day 31 — Mediator Pattern
- Q: State the intent and the interaction shape it changes.
  A: Encapsulate how a set of objects interact in a single mediator; components
     talk to the mediator, not each other. Turns many-to-many into many-to-one-to-many.
- Q: Distinguish Mediator vs Observer vs Facade.
  A: Mediator = many-to-many, bidirectional coordination; Observer = one-to-many,
     unidirectional notification; Facade = one-way simplified access to a subsystem.
- Q: What's the main risk of the Mediator pattern?
  A: The mediator can bloat into a God Object that absorbs all the logic.
- Q: What's the Pythonic realization and a typical use?
  A: An EventBus / signal system; used for UI forms, chat rooms, air-traffic control,
     game event systems.

## Day 32 — Memento Pattern
- Q: State the intent and the three roles.
  A: Capture and externalize an object's state so it can be restored later, without
     violating encapsulation. Roles: Originator (creates/restores), Memento (stores
     the state), Caretaker (holds mementos but can't peek inside).
- Q: Why must the memento be opaque to the caretaker?
  A: Encapsulation — the caretaker manages and orders mementos but must not read or
     mutate their internals; only the originator understands the stored state.
- Q: Memento vs Command for implementing undo — the tradeoff?
  A: Memento saves a full state snapshot: simple but memory-heavy (best for small
     state, many changes). Command stores operation + inverse: memory-light but
     complex undo logic (best for large state, simple ops).
- Q: What are the Pythonic ways to snapshot state?
  A: A `deepcopy` of `__dict__`, a frozen dataclass, or a plain dict snapshot.

## Day 33 — Visitor Pattern
- Q: State the intent.
  A: Represent an operation to perform on elements of an object structure, letting
     you add new operations to a stable class hierarchy WITHOUT modifying the
     element classes.
- Q: What is double dispatch and how does it work here?
  A: `element.accept(visitor)` calls back `visitor.visit_<Type>(element)`; the
     runtime type of BOTH the element and the visitor selects the method.
- Q: What is Visitor's core asymmetry / tradeoff?
  A: Easy to add new OPERATIONS (a new visitor), hard to add new ELEMENT types
     (every visitor must change). Only worth it when operations change more often
     than the hierarchy.
- Q: What's the Pythonic alternative to accept/visit boilerplate?
  A: `functools.singledispatch` or dict-based dispatch on element type.

## Day 34 — Interpreter Pattern
- Q: State the intent and the structural shape.
  A: Given a grammar, define one class per grammar rule with a shared
     `interpret(context)`; the AST of these objects IS the pattern. Terminals are
     leaves; non-terminals recurse into their children.
- Q: What's the full pipeline, and which part is "the Interpreter"?
  A: Grammar -> a tokenizer + parser builds an AST -> `interpret()` walks the tree
     to evaluate. Interpreter is only the evaluation step; a separate parser builds
     the tree.
- Q: When is Interpreter appropriate, and when is it the wrong choice?
  A: Good for small STABLE DSLs (business rules, filters, formulas). It does NOT
     scale — real languages use parser generators feeding a Visitor; never build a
     compiler this way.
- Q: What safety advantage does Interpreter give over `eval()`?
  A: It's the safe alternative for user-supplied expressions — you control exactly
     which operations exist, so there's no arbitrary-code-execution surface.
