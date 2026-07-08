# Pop Quiz — Low-Level Design, Phase 4: Behavioral Patterns

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a pattern's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech strategy`

<!-- FORMAT: `## Pattern — file` then numbered questions. All answers live under
     the `# ANSWERS` banner at the bottom, same `## Pattern` + number. -->

## Strategy — `day_24_strategy.py`
1. What is the intent of the Strategy pattern in one sentence?
2. Name the participants (context, strategy interface, concrete strategies) and how they relate.
3. What code smell does Strategy replace, and which SOLID principle does that fix?
4. Give a concrete use case where Strategy earns its keep.
5. In Python, when do you use a plain function (or a dict of functions) as a strategy, and when do you need a class?
6. Where does the built-in `sorted(key=...)` fit into this pattern?
7. What is the key tradeoff / cost of introducing Strategy?
8. Strategy vs State — how do they differ even though the structure looks identical?
9. Strategy vs Template Method — what varies in each, and by what mechanism?

## Observer — `day_25_observer.py`
1. State the intent of Observer in one sentence.
2. Name the participants and the direction of the dependency.
3. Walk the subscribe → notify flow: what does the subject call, and what does each observer implement?
4. Give a concrete use case for Observer.
5. What is the difference between classic GoF Observer and Pub/Sub, and which is more decoupled?
6. What is the push vs pull model of passing data to observers?
7. What are the two classic bugs/risks to watch for with Observer?
8. What is the Pythonic implementation, and how does a property/descriptor enable attribute-change observation?
9. Observer vs Mediator — how do their communication topologies differ?

## Command — `day_26_command.py`
1. What is the intent of Command in one sentence?
2. Name the four participants (command, receiver, invoker, client) and each one's job.
3. What two methods does the Command interface expose, and what makes undo/redo possible?
4. How do the undo and redo stacks work, and why is the redo stack cleared on a new command?
5. Give three capabilities Command unlocks beyond a plain method call.
6. What is a Macro Command (composite), and how does it undo?
7. When can a closure/lambda replace a full Command object, and when can't it?
8. Command vs Strategy — both wrap behavior in an object, so what's the distinction?
9. Command vs Memento for undo — what does each store, and the memory tradeoff?

## Template Method — `day_27_template_method.py`
1. What is the intent of Template Method in one sentence?
2. What does the "template method" itself contain, and what stays fixed vs varies?
3. Distinguish the three kinds of steps: abstract, concrete (default), and hook.
4. What is the Hollywood Principle and how does it apply here?
5. Give a concrete use case for Template Method.
6. What is the main tradeoff/limitation, and which mechanism (inheritance vs composition) does it rely on?
7. What are the Pythonic alternatives to a full abstract base class here?
8. Template Method vs Strategy — what varies, by what mechanism, and when do you prefer each?

## State — `day_28_state.py`
1. What is the intent of the State pattern in one sentence?
2. What problem/smell does it eliminate, and how does it satisfy the Open/Closed Principle?
3. Name the participants and describe how a transition happens.
4. Where do state transitions live — the context or the state objects — and what does the lesson do?
5. Give a concrete use case (name a state machine).
6. What does adding a brand-new state require you to change, and what does it NOT touch?
7. What is the Pythonic dict-based alternative, and when is it enough?
8. State vs Strategy — four distinguishing points (intent, who decides, awareness, how change happens).

## Chain of Responsibility — `day_29_chain_of_responsibility.py`
1. What is the intent of Chain of Responsibility in one sentence?
2. Name the participants and how a request travels the chain.
3. In the classic handler, what does `process()` return to pass the request along vs to stop it?
4. Give a concrete real-world use case.
5. Why is web-framework middleware an instance of this pattern, and what does "short-circuit" mean there?
6. When should you NOT use Chain of Responsibility?
7. What is the key tradeoff (e.g. what happens if no handler handles the request)?
8. What is the Pythonic alternative to a linked list of handler objects?

## Iterator — `day_30_iterator.py`
1. What is the intent of the Iterator pattern in one sentence?
2. What two methods make up Python's iteration protocol, and what distinguishes an *iterable* from an *iterator*?
3. How does a generator (`yield`) implement the pattern, and what does it save you?
4. What does `raise StopIteration` signal, and who catches it?
5. What does `yield from` do, and why is it perfect for tree traversal?
6. What is the difference between a list comprehension and a generator expression, and when does the generator win?
7. Give a concrete real-world use case for a custom iterator/generator.
8. Why does the lesson say you "almost never" need the GoF Iterator class in Python?

## Mediator — `day_31_mediator.py`
1. What is the intent of the Mediator pattern in one sentence?
2. What communication topology does it convert, and to what?
3. Name the participants and what each colleague/component is allowed to know.
4. Give a concrete use case (name the analogy too).
5. What is the main risk/anti-pattern Mediator can degenerate into?
6. What is the Pythonic implementation of a mediator?
7. Mediator vs Observer — how do direction and cardinality differ?
8. Mediator vs Facade — what does each simplify?

## Memento — `day_32_memento.py`
1. What is the intent of the Memento pattern in one sentence?
2. Name the three roles (originator, memento, caretaker) and each one's responsibility.
3. What is the encapsulation guarantee — what must the caretaker NOT do?
4. Give a concrete use case for Memento.
5. What are the Pythonic ways to build a memento?
6. What is the key tradeoff of Memento (think memory)?
7. Memento vs Command for undo — what does each store, and which fits large state with simple ops vs small state with many changes?
8. When should you NOT use Memento?

## Visitor — `day_33_visitor.py`
1. What is the intent of the Visitor pattern in one sentence?
2. What is double dispatch, and trace the two dispatches in `element.accept(visitor)`.
3. Name the two hierarchies (elements vs visitors) and which one is expected to be stable.
4. What is the central tradeoff — what is easy to add and what is hard to add?
5. Give a concrete use case for Visitor.
6. What is the Expression Problem, and which side does Visitor optimize for?
7. What is the Pythonic alternative, and what does it give up vs classic Visitor?
8. When should you NOT use Visitor?

## Interpreter — `day_34_interpreter.py`
1. What is the intent of the Interpreter pattern in one sentence?
2. Name the participants: abstract expression, terminal vs non-terminal expressions, and the context.
3. What are the three stages (grammar → AST → evaluate), and what IS the pattern among them?
4. What does one class map to in the grammar, and why does that limit the pattern's scale?
5. What is the "compile once, evaluate many" payoff, and where do you see it in the wild?
6. Why is Interpreter the SAFE alternative to `eval()` on user input?
7. When should you NOT use Interpreter, and what do you reach for instead?
8. How does the parser/tokenizer relate to the Interpreter pattern proper?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Strategy
1. Define a family of interchangeable algorithms, encapsulate each behind a common interface, and let the algorithm vary independently from the client that uses it.
2. Context holds a reference to a Strategy interface and delegates the work to it via a fixed method (e.g. `calculate`); concrete strategies each implement that interface with a different algorithm. The context never knows which concrete strategy it holds.
3. It replaces a sprawling `if/elif` chain that selects an algorithm by a type/flag; adding a new algorithm no longer means editing that method — you add a class/function instead, satisfying the Open/Closed Principle.
4. Shipping-cost calculation (ground/air/express/drone), payment methods, compression codecs, sorting keys, pricing/discount rules — anywhere one "how" is swapped at runtime.
5. Function (or a dict mapping name→function) when the strategy is STATELESS and single-method; a class when it needs configuration/state (`__init__` params like a discount percentage), multiple related methods, or `isinstance` type checks.
6. `sorted(data, key=...)` IS Strategy: the `key` function is a pluggable algorithm for deriving the sort ordering, chosen by the caller at runtime.
7. More classes/indirection and an extra object to wire up; the client must know the strategies exist enough to pick one. Overkill when there's only ever one algorithm.
8. Structurally twins, but intent differs: a Strategy is chosen by the CLIENT and the strategies are independent and unaware of each other; State objects drive their OWN transitions and know about sibling states, so behavior changes automatically as internal state changes.
9. Strategy swaps the ENTIRE algorithm via composition (inject an object); Template Method varies only individual STEPS of a fixed skeleton via inheritance (override methods). Strategy is looser-coupled and coarser-grained.

## Observer
1. Define a one-to-many dependency so that when one object (the subject) changes state, all its dependents (observers) are notified and updated automatically.
2. Subject (observable) keeps a list of Observers and notifies them; each Observer implements an `update()`/callback. The subject depends on the abstract Observer interface, not concrete observer types — so observers can be added/removed at runtime.
3. Observers call `subject.subscribe(event, observer)` to register; when the subject's state changes it calls `notify(event, data)`, which loops over subscribers and invokes each observer's `update(event, data)`.
4. UI widgets reacting to model changes, sending a welcome email + writing a log + tracking analytics on `user_created`, stock-price tickers, spreadsheet cells recalculating.
5. Classic Observer: the subject holds DIRECT references to its observers (tighter coupling). Pub/Sub: publisher and subscriber never know each other — a broker/event bus sits between them. Pub/Sub is more decoupled and suits distributed systems; the `EventEmitter` is closer to Pub/Sub.
6. Push: the subject sends the changed data with the notification (`update(event, data)`) — convenient but the subject guesses what observers need. Pull: the subject just signals "something changed" and observers query it back for the details.
7. (a) Memory leaks / lapsed listeners — observers that never unsubscribe keep the subject (and themselves) alive and keep getting called; (b) ordering/cascade issues — observers fire in an undefined order and one observer's update can trigger further notifications.
8. An `EventEmitter` with `on`/`off`/`emit` callback functions (no Observer classes needed). A descriptor's `__set__` can compare old vs new value and call a `_notify_change` hook, turning any attribute assignment into an observable event.
9. Observer is one-to-many and unidirectional — the subject notifies observers, and observers don't talk to each other. Mediator is many-to-many and bidirectional — every component talks TO the mediator, which coordinates among them all.

## Command
1. Encapsulate a request as an object, so you can parameterize clients with different requests, queue/log/serialize them, and support undo/redo.
2. Command = the request object with `execute`/`undo`. Receiver = the object that actually does the work (e.g. the document/account). Invoker = triggers/stores commands (e.g. history, queue) without knowing what they do. Client = builds a command, binds it to a receiver, and hands it to the invoker.
3. `execute()` and `undo()`. Undo is possible because each command captures everything needed to reverse itself — its receiver, its arguments, and (for lossy ops like delete) the state it destroyed (e.g. the deleted text).
4. `execute` pushes the command onto the history/undo stack; `undo` pops it, calls `command.undo()`, and pushes it to the redo stack; `redo` pops the redo stack and re-`execute`s. A NEW command clears the redo stack because you've branched history — the old redo path is no longer reachable.
5. Undo/redo; queue/schedule/defer execution (command queue); log/replay/serialize operations; wrap operations as transactions that roll back on failure; batch them as macros.
6. A MacroCommand holds a list of commands and `execute`s them in order as one unit; it undoes by calling each child's `undo` in REVERSE order (LIFO), mirroring how the changes were layered.
7. A closure/lambda works for a simple, one-shot action with NO undo and no need to serialize/log/queue it. You need a full Command object once you require `undo`, replay, or persistence of the request.
8. Command encapsulates a REQUEST/action-to-do (often with undo, and it's stored/queued/logged); Strategy encapsulates an ALGORITHM/how-to-compute that a context runs immediately. Command is about "what to do and when/who," Strategy about "which way to compute."
9. Command stores the operation plus its inverse (a small delta) and re-derives state by reversing; Memento stores a full state snapshot and restores by copying it back. Command = low memory but you must write correct undo logic; Memento = simple but memory-heavy for large state.

## Template Method
1. Define the skeleton of an algorithm in a base class and let subclasses override specific steps without changing the algorithm's overall structure/order.
2. The template method is a concrete method (e.g. `process()`) that calls the steps in a FIXED order; the sequence and control flow stay fixed, while the individual step implementations vary per subclass.
3. Abstract steps: no default, subclasses MUST implement (`@abstractmethod`). Concrete steps: have a sensible default the subclass MAY override. Hooks: optional methods that do nothing by default, giving subclasses an opt-in extension point.
4. "Don't call us, we'll call you" — the base class controls the flow and CALLS DOWN into the subclass's step implementations; the subclass never drives the algorithm, it only fills in blanks. Inversion of control.
5. ETL/data pipelines (extract→transform→load), game loops (init→turns→determine winner), document processing, unit-test lifecycle (setup→test→teardown), context-manager setup/work/cleanup.
6. It relies on INHERITANCE, so it's more tightly coupled and rigid — a subclass is locked to one base skeleton and can only vary the predefined steps (no runtime swap). Strategy (composition) is more flexible when you need whole-algorithm swaps.
7. Higher-order functions — pass the varying steps as function arguments to a driver function; and context managers (`@contextmanager`), which are a template of setup → yield(work) → cleanup.
8. Template Method varies individual STEPS of a fixed skeleton via inheritance (fine-grained, tighter coupling); Strategy swaps the WHOLE algorithm via composition (coarse-grained, looser). Prefer Strategy when only one thing varies or you want runtime swap; Template Method when the skeleton is complex with many interdependent steps.

## State
1. Allow an object to alter its behavior when its internal state changes — it appears to change its class.
2. It eliminates the big `if/elif self.state == ...` conditional duplicated across every method. Each state becomes its own class, so adding a new state means adding a class (and its transitions) without editing existing states or the context — Open/Closed.
3. Context holds a reference to a current State object and delegates each operation to it (`self._state.publish(self)`). A concrete state handles the request and, when appropriate, calls `context.set_state(NextState())` to swap the active state.
4. Either is valid; in the lesson the STATE objects decide transitions — e.g. `DraftState.publish` sets the context to `ReviewState`. (A dict-based machine instead centralizes the transition table in the context.)
5. Document workflow (Draft→Review→Published), vending machine (Idle→HasMoney→Dispensing), TCP connection, order lifecycle, traffic light, game character modes.
6. It requires writing one new State class implementing the state interface and wiring transitions INTO it from existing states; it does NOT require modifying the context or (usually) the unrelated existing states.
7. A dict mapping `state → {event → next_state}` (a transition table); `trigger(event)` looks up the next state. It's enough when each state's behavior is just "move to another state" with no rich per-state logic.
8. (a) Intent: State = behavior changes with internal state; Strategy = client swaps algorithms. (b) Who decides: State objects decide their own transitions; the client picks a Strategy. (c) Awareness: states know about sibling states; strategies are independent/unaware. (d) How change happens: State transitions automatically; Strategy is swapped manually by the client.

## Chain of Responsibility
1. Decouple a request's sender from its receiver by giving multiple handlers a chance — pass the request along a chain until one handles it.
2. A Handler holds a reference to the next handler and a `handle`/`process` method; the request enters at the head and each handler either processes it or forwards it to `self._next`, until one handles it or the chain ends.
3. Returning a non-None result means "I handled it" and stops the chain; returning `None` means "not mine — pass it along" and `handle()` forwards to the next handler.
4. Support-ticket escalation (L1→L2→L3 by priority), request filtering/validation (spam→auth→rate-limit), logging pipelines, GUI event bubbling, approval workflows.
5. Each middleware gets a chance to inspect/modify the request/response and then either continues (pass along) or "short-circuits" — returning early (e.g. a 401 from auth middleware) so later handlers never run. That's exactly the chain: sequential handlers, any of which can stop propagation.
6. When only ONE object can handle the request (just call it directly), or when handling order is irrelevant — the chain's ceremony buys you nothing.
7. Decoupling and dynamic/reorderable handlers, at the cost of NO guarantee the request gets handled — it can fall off the end unhandled (returns `None`), and debugging "who handled this?" across a long chain is harder.
8. A Python list of handler functions iterated in order (a "pipeline"), stopping at the first non-None result — no linked-list `set_next` wiring needed.

## Iterator
1. Provide a way to access the elements of an aggregate sequentially without exposing its underlying representation.
2. `__iter__` (returns an iterator) and `__next__` (returns the next value or raises `StopIteration`). An ITERABLE has `__iter__` and can be looped repeatedly; an ITERATOR has `__next__`, is stateful, holds the cursor, and is consumed once.
3. A generator function with `yield` automatically implements both `__iter__` and `__next__`, suspending/resuming its own local state at each `yield` — so you skip writing a separate iterator class (often ~90% less code) and get laziness for free.
4. It signals "iteration is exhausted, no more values." The `for` loop (and other consumers like `list()`) catches it internally and stops cleanly — you never see it as an error.
5. `yield from sub_iterable` delegates iteration to a sub-iterator, yielding all its values in place. It's ideal for recursive tree traversal (e.g. in-order: `yield from left; yield value; yield from right`) because each node just delegates to its children.
6. A list comprehension `[...]` builds the whole list in memory eagerly; a generator expression `(...)` is lazy, producing one value at a time. The generator wins on large/streaming/infinite data or when you may stop early — constant memory instead of materializing everything.
7. Paginated API traversal (yield items across pages transparently), reading a huge file line by line, streaming DB result sets, tree/graph traversal, infinite sequences (Fibonacci) with `islice`.
8. Because the language builds it in: the `__iter__`/`__next__` protocol, generators, generator expressions, and `itertools` already provide lazy sequential access — a hand-written GoF Iterator class is redundant except in rare cross-language/interface cases.

## Mediator
1. Define an object that encapsulates how a set of objects interact, promoting loose coupling by keeping them from referring to each other explicitly.
2. It converts a tangled MANY-TO-MANY web of direct object references into MANY-TO-ONE-TO-MANY: everyone talks through a central hub.
3. Mediator (defines `notify`/coordination) and Colleagues/Components. Each component knows ONLY the mediator (via `set_mediator`) and sends it events; it knows nothing about sibling components. The mediator holds references to all components and orchestrates their interaction.
4. Air-traffic-control tower (the analogy): planes talk to the tower, not each other. Also a login form coordinating fields/buttons/labels, a chat room routing messages between users, a dialog box's widget interactions.
5. It can become a "God Object" — as coordination logic accumulates, the mediator turns into a bloated, hard-to-maintain central class that knows too much.
6. An EventBus: components `emit` named events and `on`-subscribe handlers through a central bus, so the mediation is expressed as pub/sub events rather than a hand-coded `notify` switch.
7. Observer is one-to-many and unidirectional (subject → observers; observers don't communicate). Mediator is many-to-many and bidirectional (all components ↔ mediator, which coordinates among them).
8. Mediator centralizes and coordinates two-way interaction AMONG peer components. Facade just provides a one-way simplified entry point to a complex subsystem — it doesn't coordinate the subsystem's parts talking back.

## Memento
1. Without violating encapsulation, capture and externalize an object's internal state so it can be restored to that state later.
2. Originator: the object whose state is saved/restored — it creates the memento (`save`) and restores from one (`restore`). Memento: an (ideally immutable/opaque) snapshot of that state. Caretaker: stores/manages mementos (e.g. undo/redo stacks) but never inspects their contents.
3. The caretaker must NOT peek into or modify the memento's internals — it treats it as an opaque token. Only the originator understands the memento's contents, which preserves the originator's encapsulation.
4. Save-game/checkpoints, text-editor undo/redo, document version history, transaction rollback — anywhere you snapshot-and-restore whole state.
5. `deepcopy(self.__dict__)`, a `frozen=True` dataclass snapshot, or a plain dict of the relevant fields — Python makes the snapshot cheap to produce.
6. Memory: each memento is a FULL state copy, so many/frequent snapshots of large objects get expensive in memory (and copy time).
7. Memento stores a full state snapshot (simple save/restore); Command stores the operation + its inverse (a delta). Command fits LARGE state with simple ops (cheap deltas); Memento fits SMALL state with many changes (snapshotting is trivial). Rule of thumb: small-doc text editor → Memento; large-canvas graphics editor → Command.
8. When state is very large (memory-expensive to snapshot), when only one or two fields change per step (a Command delta is cheaper), or when saves are frequent on big objects.

## Visitor
1. Represent an operation to be performed on the elements of an object structure, letting you define a NEW operation without changing the classes of the elements it operates on.
2. Double dispatch = picking the method by TWO types at once. (1) `shape.accept(visitor)` dispatches on the element's concrete type; (2) inside, the element calls `visitor.visit_circle(self)`, dispatching on the visitor's type. Combined, you resolve the right `(element type, operation)` pair without runtime type checks.
3. The ELEMENT hierarchy (shapes, AST nodes, document nodes) — expected to be STABLE — and the VISITOR hierarchy (area calc, serializer, exporter) — expected to change/grow often. Each concrete element has an `accept`; each visitor implements one `visit_*` per element type.
4. Easy to add: a NEW OPERATION (write one new Visitor class, zero changes to elements). Hard to add: a NEW ELEMENT TYPE (you must add a `visit_*` method to EVERY existing visitor). Visitor trades element-extensibility for operation-extensibility.
5. Compilers/interpreters walking an AST (type-check, optimize, codegen as separate visitors), document export to HTML/Markdown/PlainText, geometry operations (area/perimeter/serialize) over a fixed shape set.
6. The Expression Problem: it's hard to make BOTH new types and new operations easy without editing existing code. Visitor optimizes for adding new OPERATIONS cheaply, at the cost of making new TYPES expensive (a plain class hierarchy does the opposite).
7. `functools.singledispatch` (or a dict `type→handler`): cleaner and no `accept` boilerplate, but it's SINGLE dispatch — it keys off ONE argument's type only, so it can't natively resolve on both element and visitor type the way classic double dispatch does.
8. When the element hierarchy changes often (every new element forces edits to all visitors), when there are only one or two operations (just add methods to the elements), or when single dispatch suffices (use `@singledispatch`).

## Interpreter
1. Given a (small) language, define a class-based representation of its grammar plus an interpreter that uses that representation to evaluate sentences in the language.
2. AbstractExpression declares `interpret(context)`. Terminal expressions are the leaves with no children (Number, Variable). Non-terminal expressions compose child expressions and combine their results (Add, Multiply, And, Not). Context is the bag of variable values (e.g. `{"x": 10}`) passed into `interpret`.
3. Grammar (the language's rules) → AST (a tree of one-class-per-rule node objects) → Evaluate (each node's `interpret(context)` recursively walks the tree). The AST-of-`interpret`-calls IS the pattern; tokenizing/parsing that build the tree are support, not the pattern itself.
4. One class maps to one GRAMMAR RULE. That's why it doesn't scale: a real/large language has many rules, so you get an explosion of classes — a C-like grammar becomes dozens of node classes, which is unmanageable.
5. You `parse()` the source once into an AST, then call `interpret(context)` cheaply MANY times with different contexts — paying parse cost once. Seen in rule engines evaluating a compiled rule per row, spreadsheet formula engines, SQL WHERE clauses, and regex engines.
6. Because you define exactly which operations/nodes exist and `interpret` only does those — no arbitrary code execution. `eval()` on user input runs arbitrary Python (a code-injection hole); a tiny Interpreter is a controlled, safe mini-DSL.
7. Don't use it for real/large languages, performance-critical evaluation (tree-walking is slow), or complex grammars. Reach for a parser generator (ANTLR, PLY, Lark) or a hand-written recursive-descent parser feeding a Visitor, and compile to bytecode for speed.
8. The tokenizer + parser are NOT the Interpreter pattern proper — they're the machinery that turns a source string into the AST. The pattern is strictly the node classes and their recursive `interpret(context)`. You could also build the AST by hand (assembling node objects directly) and skip the parser entirely.
