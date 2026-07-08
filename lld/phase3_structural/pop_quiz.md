# Pop Quiz — Low-Level Design, Phase 3: Structural Patterns

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a pattern's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech decorator`

<!-- FORMAT: `## Pattern — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Pattern` + number. -->

## Adapter — `day_17_adapter.py`
1. What is the intent of Adapter, and the plug-analogy that captures it?
2. Object Adapter vs Class Adapter — how does each work, and which is preferred in Python and why?
3. Name the participants of an Object Adapter.
4. Give a concrete real-world use case.
5. What's the one-line difference between Adapter and Decorator?
6. How do Adapter, Decorator, Proxy, and Facade differ in intent?
7. Why is "adapter" often just a thin wrapper in Python?
8. When should you reach for Adapter?

## Bridge — `day_18_bridge.py`
1. What is the intent of Bridge, and the remote/TV analogy?
2. What exact problem (a class-count symptom) does Bridge kill? Give the M×N → M+N math.
3. How is the abstraction wired to the implementation — what's the "bridge"?
4. After the split, what happens when you add a new abstraction? A new implementation?
5. Bridge vs Strategy — what's the difference?
6. Bridge vs Adapter — what's the difference?
7. Give a concrete real-world use case.
8. When should you NOT use Bridge?

## Composite — `day_19_composite.py`
1. What is the intent of Composite, and the file-system analogy?
2. Name the three participants and the role of each.
3. What's the key benefit for client code?
4. How does a Composite compute something like total size — what's the mechanism?
5. Give two concrete real-world use cases.
6. What is the main trade-off / type-safety wart of Composite?
7. How does Python make composites especially natural?
8. What distinguishes a Leaf from a Composite structurally?

## Decorator — `day_20_decorator.py`
1. What is the intent of the GoF Decorator, and the subclass-explosion it prevents?
2. Name the participants (Component, ConcreteComponent, base Decorator, ConcreteDecorator).
3. How is GoF Decorator different from Python's `@decorator` syntax?
4. Why does decorator ORDER matter? Give the read/write intuition.
5. What interface must each decorator expose, and why is that the whole point?
6. How does `__getattr__` reduce decorator boilerplate?
7. Decorator vs Proxy vs Adapter — the one-line distinction.
8. When do you prefer Decorator over subclassing?

## Facade — `day_21_facade.py`
1. What is the intent of Facade, and the concierge analogy?
2. What does Facade actually do to a complex subsystem — and what does it NOT do?
3. Name the participants.
4. Give a concrete real-world use case.
5. "Facade doesn't hide, it simplifies" — what does that mean in practice?
6. Facade vs Adapter vs Mediator — the distinction.
7. What forms does a Facade often take in Python specifically?
8. What coupling benefit does a Facade give you?

## Flyweight — `day_22_flyweight.py`
1. What is the intent of Flyweight, and the font-rendering analogy?
2. Intrinsic vs extrinsic state — define both and give an example of each.
3. What is the Flyweight Factory for?
4. Give the memory math for the 1-million-trees example.
5. What Flyweights does Python use internally, out of the box?
6. What is `__slots__` and how does it relate to Flyweight?
7. When should you NOT use Flyweight?
8. Why does Flyweight require that the app "doesn't depend on object identity"?

## Proxy — `day_23_proxy.py`
1. What is the intent of Proxy, and the credit-card analogy?
2. Name the main proxy types and what each is for.
3. How does a virtual (lazy) proxy work?
4. How does a protection proxy work — walk the destructive-query example.
5. What does it mean that proxies can be "stacked," and give a stack order.
6. How does Python's `__getattr__` enable a generic/transparent proxy?
7. Proxy vs Decorator vs Adapter — the crisp distinction.
8. Give two concrete real-world uses of Proxy.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Adapter
1. Convert the interface of a class into another interface clients expect, so
   incompatible interfaces can work together. Analogy: a power adapter lets a US
   plug work in a European outlet — neither plug nor outlet changes; the adapter
   translates between them.
2. Object Adapter uses COMPOSITION — it holds an instance of the adaptee and
   delegates translated calls (`play()` → `self._lib.start_playback()`). Class
   Adapter uses INHERITANCE — it subclasses the adaptee and adds the target
   methods. Object Adapter is preferred: it works with any adaptee instance, can
   adapt multiple adaptees, and is loosely coupled; the class adapter is tied to
   one class hierarchy.
3. **Target** (the interface the client expects, e.g. `MediaPlayer` Protocol),
   **Adaptee** (the existing/incompatible class, e.g. `OldMusicLibrary`),
   **Adapter** (implements Target, wraps the Adaptee and translates calls),
   **Client** (`play_music`, talks only to the Target interface).
4. Integrating a third-party library or legacy code you can't modify, or
   converting between data formats — e.g. a `JSONAdapter` that wraps an XML data
   source and returns dicts, or a `FahrenheitAdapter` over a Celsius sensor.
5. Adapter CHANGES the interface; Decorator keeps the SAME interface and adds
   behavior.
6. Adapter = make an incompatible interface compatible. Decorator = add behavior,
   same interface. Proxy = control access, same interface. Facade = simplify a
   complex subsystem. (Adapter changes the interface; Decorator/Proxy keep it.)
7. Because of duck typing — Python doesn't require declaring/implementing a formal
   interface, so an adapter is often just a small wrapper class (or even a
   function) that forwards calls under the method names the client expects.
8. When you must make two existing, incompatible interfaces work together —
   third-party API integration, legacy code that can't be modified, or data
   format conversion.

## Bridge
1. Decouple an abstraction from its implementation so the two can vary
   independently. Analogy: a TV remote (abstraction) works with any TV
   (implementation) — you can change remotes without changing TVs and vice versa.
2. A combinatorial class explosion. Combining two independent dimensions by
   subclassing needs M×N classes (2 shapes × 2 renderers = VectorCircle,
   VectorSquare, RasterCircle, RasterSquare; add a shape and renderer → 3×3 = 9).
   Bridge splits them so you need only M+N (3 + 3 = 6).
3. The abstraction holds a reference (composition) to an implementation object —
   `Shape.__init__` takes a `Renderer` and stores it as `self._renderer`; the
   abstraction's methods delegate to it (`Circle.draw` calls
   `self._renderer.render_circle(...)`). That reference IS the bridge.
4. A new abstraction = one new Shape subclass, no renderer changes. A new
   implementation = one new Renderer subclass, no shape changes. Both hierarchies
   grow independently.
5. Bridge has TWO hierarchies (abstraction + implementation) that both grow
   independently, wired by composition. Strategy has ONE hierarchy of
   interchangeable algorithms plugged into a single context that stays the same —
   you swap an algorithm at runtime, you don't co-evolve two dimensions.
6. Bridge is designed UP FRONT to let two dimensions vary independently. Adapter
   is applied AFTER the fact to make two existing, incompatible interfaces work
   together without changing them. Bridge is intentional structure; Adapter is
   remedial translation.
7. Notifications × Channels: Urgent/Regular/Marketing notification types
   (abstraction) over Email/SMS/Push/Slack channels (implementation) — 4+4 = 8
   classes instead of 4×4 = 16. Also rendering (Shape × Renderer), persistence,
   and platform abstraction.
8. When only ONE dimension actually varies (use Strategy), when abstraction and
   implementation are tightly coupled by design, or prematurely — with only 1-2
   implementations it's YAGNI.

## Composite
1. Compose objects into TREE structures to represent part-whole hierarchies, and
   let clients treat individual objects and compositions uniformly. Analogy: a
   file system — a Directory contains Files and other Directories, and you can
   ask both for their size.
2. **Component** — the common interface for both leaves and composites (declares
   `get_size`, `display`, …). **Leaf** — a terminal node with no children (e.g.
   `File`). **Composite** — holds children (leaves AND other composites) and
   manages them (`add/remove`, e.g. `Directory`).
3. Clients work against the Component interface and don't need to know whether
   they hold a Leaf or a Composite — uniform treatment, so the same code handles
   a single item or a whole subtree.
4. Recursion: the Composite delegates the operation to its children and combines
   the results — `Directory.get_size()` returns `sum(child.get_size() for child
   in self._children)`, and each child that is itself a directory recurses
   further, while a File just returns its own size.
5. File systems, menu systems (MenuItem leaves + SubMenu composites), UI widget
   trees, org charts, and pricing bundles (Product leaves + Bundle composites
   applying a discount).
6. Uniformity vs type safety: because the Component interface is shared, it's hard
   to restrict which children a Composite accepts, and child-management methods
   (`add`/`remove`) don't meaningfully apply to a Leaf — so either the Leaf
   carries methods it can't honor or the interface isn't fully uniform.
7. Duck typing means leaves and composites just need the same methods (no formal
   interface), and generators make recursion trivial — a `__iter__` that yields
   `self` then `yield from` each child walks the whole tree cleanly.
8. A Leaf has no children and no child-management methods; a Composite maintains a
   list of children and delegates operations to them recursively.

## Decorator
1. Attach additional responsibilities to an object DYNAMICALLY, as a flexible
   alternative to subclassing. It prevents subclass explosion — instead of
   Coffee, CoffeeWithMilk, CoffeeWithMilkAndSugar, …WithWhip (a class per
   combination), you wrap: `WhipDecorator(MilkDecorator(SimpleCoffee()))`.
2. **Component** — the shared interface (`Coffee` with `cost`/`description`).
   **ConcreteComponent** — the base object (`SimpleCoffee`). **Decorator** — base
   wrapper that holds a Component and delegates (`CoffeeDecorator`).
   **ConcreteDecorator** — adds behavior around the delegated call (`MilkDecorator`
   adds 0.50 to cost and ", milk" to description).
3. GoF Decorator wraps an OBJECT (with state and an interface), e.g.
   `EncryptionDecorator(file_source)`. Python's `@decorator` syntax wraps a
   FUNCTION, e.g. `@timer def f(): …`. Same wrapping concept, different tools —
   and they can be combined.
4. Because decorators apply inside-out (function composition), so the sequence of
   transforms changes. `LoggingDecorator(EncryptionDecorator(source))` on write
   goes log → encrypt → store, and on read store → decrypt → log; swap them and
   you log the encrypted bytes instead of the plaintext. Different order,
   different behavior.
5. Each decorator exposes the SAME interface as the object it wraps. That's the
   whole point: because the wrapper is interchangeable with the wrapped object,
   you can stack decorators arbitrarily and the client can't tell the difference.
6. `__getattr__` on the wrapper delegates any attribute/method not defined on the
   decorator straight to the wrapped object (`getattr(self._wrapped, name)`), so
   you override ONLY the one or two methods you want to change instead of
   re-declaring every pass-through method.
7. Proxy = same interface, CONTROLS access (when/if you reach the real object).
   Decorator = same interface, ADDS behavior. Adapter = DIFFERENT interface,
   translates.
8. When behaviors are combinable and you'd otherwise need a class per combination
   — wrapping individual objects (not whole classes) to add behavior you can mix
   and stack at runtime.

## Facade
1. Provide a unified, simplified, higher-level interface to a set of interfaces in
   a complex subsystem, making it easier to use. Analogy: a hotel concierge — you
   say "book a trip" and they handle flights, hotels, cars, restaurants; you
   don't deal with each service.
2. It provides one simple entry point that orchestrates the subsystem's classes
   for the common use case (e.g. `ComputerFacade.start()` runs the CPU/memory/HD/
   GPU boot sequence). It does NOT hide or wall off the subsystem — you can still
   use the subsystem classes directly.
3. **Facade** (`ComputerFacade`/`OrderFacade` — the simplified interface),
   **Subsystem classes** (`CPU`, `Memory`, `InventoryService`, `PaymentService`,
   … — do the real work, unaware of the facade), and the **Client** that talks to
   the facade instead of the subsystem.
4. An e-commerce `OrderFacade.place_order(...)` that checks stock, reserves,
   validates the card, computes shipping, charges payment, creates the shipment,
   and sends confirmation — the caller triggers one method instead of
   coordinating four services. Also SDKs, service layers, and workflow
   orchestration.
5. Facade is a convenient DEFAULT, not a wall. Simple callers use
   `OrderFacade().place_order(...)`; power users can still bypass it and call
   `InventoryService().check_stock(...)` directly. It never prevents direct
   subsystem access.
6. Facade = simplify a complex subsystem for clients ("I'll handle the complexity
   for you"). Adapter = translate one incompatible interface into another ("I'll
   translate between you two"). Mediator = coordinate communication between many
   peer objects ("I'll coordinate between many objects").
7. Often just a function that orchestrates a complex workflow, a class with 1-3
   high-level methods, or a module that re-exports the key classes of a package
   (e.g. `mylib/__init__.py` re-exporting `Client`, `login`, …).
8. Decoupling: clients depend on the facade, not on the subsystem's internals, so
   the subsystem can change behind the facade without breaking callers.

## Flyweight
1. Use SHARING to support large numbers of fine-grained objects efficiently —
   minimize memory by sharing common data among similar objects. Analogy: a font
   renderer stores "font=Arial, size=12" once and shares it across every
   character that uses it, instead of per character.
2. **Intrinsic** state is shared and stored INSIDE the flyweight — invariant data
   like a glyph shape, font family, tree color/texture. **Extrinsic** state is
   unique per context and stored OUTSIDE — the character's screen position, a
   tree's (x, y), a particle's velocity/lifetime.
3. It ensures sharing: a factory (`TreeTypeFactory.get`) keys the intrinsic state
   and returns a cached instance if one exists, creating it only on first request
   — so identical flyweights are reused, never duplicated.
4. 1,000,000 trees but only ~5 distinct types → 5 shared `TreeType` objects.
   Without Flyweight: 1,000,000 × (name+color+texture) = huge. With Flyweight: 5
   × (name+color+texture) + 1,000,000 × (x, y, ref) — the bulky intrinsic data
   is stored 5 times, not a million.
5. Small integers (-5 to 256) are cached and shared (`42 is 42` → True), short
   strings are interned (`"hello" is "hello"` → True), `True`/`False`/`None` are
   singletons, and `functools.lru_cache` shares cached function results.
6. `__slots__` declares a fixed set of attributes so instances don't carry a
   per-object `__dict__`, cutting per-object memory overhead. It's not sharing
   like classic Flyweight but serves the same goal — fitting many objects in
   memory — and pairs well with flyweighting the particle/character context
   objects.
7. When there are few objects (factory overhead isn't worth it), when most state
   is extrinsic (nothing meaningful to share), or when objects need a unique
   identity (sharing breaks `is`/identity checks).
8. Because flyweights are shared, two logically different contexts point at the
   SAME object — so any code that relies on `is`/identity to tell them apart
   would be wrong. Flyweight only works when equality is by value, not identity.

## Proxy
1. Provide a surrogate or placeholder for another object to CONTROL access to it,
   with the same interface. Analogy: a credit card is a proxy for a bank account
   — same "pay" interface, but adds access control, logging, and lazy loading.
2. **Virtual** (lazy init — defer expensive creation until needed), **Protection**
   (access control — check permissions), **Logging** (log all access), **Caching**
   (cache expensive results), and **Remote** (represent a remote object locally).
3. It implements the subject interface but holds no real object at first
   (`self._db = None`); on the first real call it lazily constructs the expensive
   real object and thereafter delegates to it — so creation is deferred until
   actually used.
4. It wraps the real database and inspects each request before delegating:
   `ProtectedDatabaseProxy.query` checks if the SQL starts with DROP/DELETE/
   TRUNCATE, and if the caller's role isn't `admin` it raises `PermissionError`;
   otherwise it forwards to the real DB. A viewer's SELECT passes; a viewer's DROP
   is blocked; an admin's DROP goes through.
5. Because every proxy shares the same interface as the real object, each proxy
   can wrap the next, adding one concern per layer. E.g.
   `logging → caching → protection → real_db`: a query flows through logging,
   then cache, then permission check, then hits the real database.
6. `__getattr__` intercepts any attribute access on the proxy, fetches it from the
   wrapped target, and (if it's callable) returns a wrapper that logs/controls the
   call before delegating — giving a generic, transparent proxy that forwards
   everything without hand-writing each method.
7. Proxy = same interface, CONTROLS whether/when you reach the real object.
   Decorator = same interface, ADDS new behavior. Adapter = DIFFERENT interface,
   translates one to another.
8. ORM lazy loading (fetch the row only when accessed), API rate limiting, and
   permission/access checks in front of a resource.
