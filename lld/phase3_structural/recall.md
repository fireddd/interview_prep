# Recall — Phase 3: Structural Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase3_structural`.

## Day 17 — Adapter
- Q: What single thing distinguishes Adapter from Decorator and Proxy?
  A: Adapter CHANGES the interface (makes an incompatible one compatible). Decorator and Proxy
     KEEP the same interface (add behavior / control access).
- Q: You can't modify a third-party class — how does Adapter make it satisfy your expected interface?
  A: Wrap it: the adapter implements YOUR target interface (play/stop) and internally translates
     each call to the adaptee's methods (start_playback/halt_playback), leaving both untouched.
- Q: Object Adapter vs Class Adapter — which is preferred in Python and why?
  A: Object Adapter (composition — wrap and delegate) is preferred: works with any instance, can
     adapt multiple adaptees, couples loosely. Class Adapter (inheritance) ties you to one class
     hierarchy.
- Q: Why is an Adapter often just a thin wrapper in Python?
  A: Duck typing — callers only need matching method names, so translating one API's calls into
     another's (e.g. XML source -> dict) is usually a few delegating methods.

## Day 18 — Bridge
- Q: What class-explosion problem does Bridge prevent, and what's the count change?
  A: Combining M abstractions × N implementations by subclassing yields M×N classes. Bridge splits
     them into two hierarchies joined by composition, giving M+N (3 shapes + 3 renderers = 6, not 9).
- Q: Mechanically, how does Bridge connect the two hierarchies?
  A: The abstraction holds a reference to an implementation object (Shape stores a Renderer) and
     delegates to it. Both sides then extend independently — new shape = new Shape class; new
     renderer = new Renderer class.
- Q: Bridge vs Strategy — how do you tell them apart?
  A: Both delegate via composition, but Strategy varies ONE dimension (swap an algorithm behind a
     fixed context). Bridge has TWO hierarchies that BOTH grow independently.
- Q: When is Bridge premature or the wrong call?
  A: When only one dimension varies (use Strategy), when abstraction and impl are intentionally
     coupled, or when you have only 1-2 implementations — YAGNI.

## Day 19 — Composite
- Q: What is Composite's central promise to the client?
  A: Leaves (individual objects) and composites (groups) share ONE interface, so client code
     treats them uniformly — it needn't know whether it holds a File or a Directory.
- Q: How does a Composite compute something like total size or price?
  A: It delegates recursively to its children (sum(child.get_size() for child in children));
     leaves return their own value. Recursion walks the whole tree.
- Q: What's the classic trade-off / weakness of Composite's uniform interface?
  A: Type safety — add/remove make sense on composites but not leaves, yet the shared Component
     interface may expose them. It's hard to restrict which children a composite accepts.
- Q: Why are composites especially natural in Python?
  A: Duck typing means children just need the right methods (no strict inheritance), and generators
     (__iter__ with `yield from child`) express recursive traversal cleanly.

## Day 20 — Decorator (GoF)
- Q: How is the GoF Decorator pattern different from Python's @decorator syntax?
  A: GoF Decorator wraps an OBJECT (same interface, adds behavior, stackable), e.g.
     EncryptionDecorator(FileDataSource()). Python's @decorator wraps a FUNCTION. Related idea
     (wrapping), different tools.
- Q: Why choose Decorator over subclassing to combine behaviors?
  A: Subclassing every combination explodes (CoffeeWithMilkAndSugarAndWhip...). Decorators wrap at
     runtime and stack, so N behaviors compose freely without a class per combination — each keeps
     the wrapped object's interface.
- Q: Why does decorator ORDER matter? Give the mechanism.
  A: Decorators apply inside-out, like function composition. Logging(Encryption(src)) logs then
     encrypts on write, and decrypts then logs on read; swapping them changes what each layer
     sees — different behavior.
- Q: How does __getattr__ cut Decorator boilerplate in Python?
  A: A base wrapper implements __getattr__ to auto-delegate every attribute/method to the wrapped
     object; subclasses override only the one or two methods they actually want to change.

## Day 21 — Facade
- Q: What does a Facade provide, and what does it explicitly NOT do?
  A: It provides a unified, simplified interface that orchestrates a complex subsystem. It does NOT
     hide or wall off the subsystem — power users can still use the classes directly; the facade
     is a convenient default, not a barrier.
- Q: How does Facade reduce coupling?
  A: Clients depend on the facade's small interface, not on the subsystem's internal classes, so
     subsystem changes don't ripple out to every caller.
- Q: Facade vs Adapter — what's the intent difference?
  A: Facade SIMPLIFIES a complex subsystem ("I'll handle the complexity for you"); Adapter
     TRANSLATES one interface to another ("I'll translate between you two"). Facade is about
     simplification, not compatibility.
- Q: What forms does a Facade often take in Python?
  A: A function that orchestrates a workflow, a class with 1-3 high-level methods, or a package
     __init__.py that re-exports the key classes. Not always a class.

## Day 22 — Flyweight
- Q: Intrinsic vs extrinsic state — which does the flyweight store, and which lives outside?
  A: Intrinsic = shared, stored INSIDE the flyweight (tree name/color/texture, glyph, font).
     Extrinsic = unique per context, passed IN / kept outside (x,y position, velocity). Sharing
     the intrinsic part is where the memory win comes from.
- Q: What is the Flyweight Factory's job?
  A: To guarantee sharing — it caches created flyweights by key and returns the existing one
     instead of constructing a duplicate (1M trees, 5 shared TreeType objects).
- Q: Name Python built-ins that are already flyweights.
  A: Small-int caching (-5..256), string interning, the True/False/None singletons, and
     functools.lru_cache for function results. __slots__ also cuts per-object memory (adjacent idea).
- Q: When does Flyweight backfire?
  A: Few objects (factory overhead not worth it), most state is extrinsic (nothing to share), or
     objects need unique identity — shared instances break identity/`is` checks.

## Day 23 — Proxy
- Q: Proxy keeps the same interface as the real object — so what's its purpose vs Decorator?
  A: Proxy CONTROLS access (when/if you reach the real object); Decorator ADDS behavior. Both share
     the subject's interface; Adapter differs by CHANGING the interface.
- Q: Name the main proxy types and what each controls.
  A: Virtual (lazy init — defer expensive creation to first use), Protection (permission checks),
     Logging (record access), Caching (memoize results), Remote (stand in for a remote object).
- Q: How does a virtual/lazy proxy work mechanically?
  A: It holds the config plus a reference initially set to None, and constructs the expensive real
     object only on the first real call (`if self._db is None: self._db = RealDatabase(url)`),
     then delegates.
- Q: How do you compose multiple proxy concerns, and what enables generic proxies in Python?
  A: Stack them — each proxy wraps the next with the same interface (logging -> caching ->
     protection -> real). __getattr__ lets you build a transparent proxy that delegates every
     attribute automatically.
