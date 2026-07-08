# Pop Quiz — Low-Level Design, Phase 7: Python Memory

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech reference_counting`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Python Memory Model — `day_49_memory_model.py`
1. What does "everything is an object" mean at the C level — what fields does every `PyObject` carry, and why is a Python `int` ~28 bytes vs a Java `int`'s 4?
2. In Python, is a variable a "box" that holds a value? What actually happens with `a = 10; b = a`, and how does that differ from Java primitives?
3. What does `id(obj)` return in CPython, and what's the crucial lifetime caveat?
4. `is` vs `==` — what does each compare, and what's the rule for when to use `is`?
5. What is small-integer caching — the range, and why does CPython do it?
6. What is string interning — which strings get auto-interned, how do you force it, and why does it help?
7. In Python, what lives on the STACK vs the HEAP? Contrast with Java.
8. What does `sys.getsizeof()` measure, and what does it MISS (shallow vs deep)?

## Reference Counting — `day_50_reference_counting.py`
1. What is reference counting, when exactly is an object freed, and how does that timing differ from Java?
2. Why does `sys.getrefcount(obj)` always return at least 2, even for a fresh object?
3. Name the operations that INCREASE an object's refcount.
4. Name the operations that DECREASE an object's refcount.
5. What is "deterministic destruction" and what practical benefit does it give (files, locks)?
6. Circular references: walk through why refcounting can NEVER free `a ↔ b` after `del a; del b`.
7. What is a weak reference and how does it interact with the refcount?
8. What are the pitfalls of `__del__` as a finalizer?
9. Why does Java NOT use reference counting, and why CAN CPython get away with it?

## Generational Garbage Collection — `day_51_garbage_collection.py`
1. Reference counting handles ~99% of cleanup — what's the ONE thing it can't do, and what supplements it?
2. What are the three generations, and what's the "generational hypothesis" that makes them efficient?
3. What are the default thresholds `(700, 10, 10)` and how does threshold triggering actually work?
4. Which objects does the cycle GC TRACK, and which are never tracked — and why?
5. Sketch the cycle-detection algorithm (trial deletion / `gc_refs`).
6. What does `gc.collect()` do and return, and when would you call it manually?
7. `gc.disable()` — does it stop reference counting? What still gets freed, what leaks, and why did Instagram do it?
8. What does `gc.freeze()` (3.7+) do, and what's its use case?
9. What was the pre-3.4 `__del__`-in-a-cycle problem, and what did PEP 442 change?

## Memory Allocation Internals — `day_52_allocation_internals.py`
1. Sketch CPython's 4-layer allocator hierarchy from the OS up.
2. pymalloc's structure: what are Arena, Pool, and Block, and their sizes?
3. What are size classes — the threshold above which pymalloc is bypassed, the increment, and the index formula?
4. THE classic senior question: "Why doesn't Python release memory back to the OS?" — what's the answer?
5. What happens to allocations LARGER than 512 bytes, and does that memory get returned to the OS?
6. Name the per-type free lists / caches CPython keeps (int, float, tuple) and why.
7. How does `list.append` avoid a realloc every call — what's the over-allocation growth pattern?
8. How does CPython's dict work internally — table type, load factor, and the 3.6+ "compact dict"?
9. Why can't CPython compact/defragment its heap the way the JVM does?

## Memory Optimization — `day_53_memory_optimization.py`
1. What does `__slots__` eliminate, roughly how much does it save, and what are the trade-offs?
2. How does `sys.intern()` save memory, and what's the ideal use case?
3. Generator expression vs list comprehension — the memory difference and when to prefer the generator?
4. `array.array` vs `list` for numeric data — why is the array so much smaller?
5. What does `memoryview` give you, and what problem does it solve?
6. What is the Flyweight pattern and how do you implement it in Python?
7. For memory, how do `tuple`, `namedtuple`, `__slots__` class, and `deque` compare to a plain list / dict-based class?
8. For cleanup, why prefer `weakref.finalize()` or a context manager over `__del__`?

## Weak References — `day_54_weak_references.py`
1. What is a weak reference, does it keep the object alive, and what does calling `wr()` return before vs after collection?
2. `weakref.ref` vs `weakref.proxy` — how do you use each, and what happens on a dead proxy?
3. What is the callback on a weakref/finalize, and what is it passed?
4. What is a `WeakValueDictionary` and what caching problem does it solve?
5. `WeakSet` and `WeakKeyDictionary` — the canonical use case for each?
6. Which objects support weak references and which do NOT, and how do you make a built-in type weak-referenceable?
7. `weakref.finalize` — why prefer it over `__del__`, and what does `.detach()` do?
8. What's the parent-child pattern that uses a weak back-reference, and what does it prevent?
9. Java has `WeakReference`, `SoftReference`, `PhantomReference` — which has NO Python equivalent, and why?

## Copy Semantics & Mutability — `day_55_copy_and_mutability.py`
1. Which built-in types are mutable vs immutable, and why does the distinction matter (hashing, aliasing)?
2. What does `b = a` do — is it a copy? What's the consequence for mutable objects?
3. What is a SHALLOW copy, how do you make one, and what's the gotcha with nested mutables?
4. What is a DEEP copy, how does it handle CYCLES, and what's its cost?
5. How do you customize copy behavior, and what MUST `__deepcopy__` do to be safe?
6. Explain the mutable-default-argument trap, the fix, and WHY it happens.
7. "Tuples are immutable" — but what can still change inside `t = ([1,2], [3,4])`?
8. Why is `s += x` in a loop O(n²), and what's the right way to build a string?
9. What does `@dataclass(frozen=True)` give you, and why does it make instances hashable?

## Memory Profiling — `day_56_memory_profiling.py`
1. What does `sys.getsizeof()` return, and what's the critical caveat for containers?
2. How do you compute the DEEP / retained size of an object graph?
3. What is `tracemalloc`, and what's the workflow to find a leak with it?
4. `tracemalloc.get_traced_memory()` returns `(current, peak)` — what's the difference and why is peak useful?
5. What does the `resource` module give you, and what's the macOS-vs-Linux gotcha in `ru_maxrss`?
6. On Linux, what does `/proc/self/status` give you (VmRSS vs VmSize)?
7. What's the overhead of `tracemalloc`, and when should you (not) use it?
8. Map the Python profiling tools to their Java equivalents (shallow size, allocation tracing, heap dump, leak detection).

## Memory Leaks — `day_57_memory_leaks.py`
1. What IS a memory leak in Python (vs C, vs Java), and what's the single most common leak pattern in production?
2. Circular references with `__del__` — was this always collectable, and what's the fix?
3. Unbounded global/module caches — the leak and the fixes?
4. How can a CLOSURE leak memory, and how do you fix it?
5. Forgotten event handlers / callbacks — why do they leak and how do you prevent it?
6. How do stored EXCEPTION objects leak memory, and what do you do about it?
7. What's the systematic process for DETECTING a leak, and which tools at each step?
8. How do long-lived threads and unclosed file handles cause leaks, and the fixes?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Python Memory Model
1. Every value is a heap-allocated `PyObject` C struct with at minimum `ob_refcnt` (8 bytes, the reference count) and `ob_type` (8 bytes, pointer to its type) — 16-byte header; variable-length objects add `ob_size` (→ 24-byte header). A Python `int` is ~28 bytes (24-byte header + a 4-byte digit) because it carries this full object machinery, whereas a Java `int` is a bare 4-byte stack primitive. That overhead is WHY Python uses far more memory than Java for numerics.
2. No — a variable is a NAME (label) bound to an object, not a box holding a value. `a = 10` creates an `int(10)` object on the heap and sticks the label `a` on it; `b = a` puts a SECOND label on the SAME object (no copy). This is exactly Java's REFERENCE semantics (not its primitives): `String b = a` also aliases the same object.
3. In CPython `id(obj)` returns the object's memory address (a unique integer). Caveat: it's only unique for the object's LIFETIME — once the object is freed, a brand-new object can be allocated at the same address and reuse that id, so never persist an id as a durable key.
4. `a == b` calls `a.__eq__(b)` — do they have the same VALUE? `a is b` compares `id(a) == id(b)` — are they the SAME object? Rule: use `is` ONLY for singletons (`None`, `True`, `False`); use `==` for all value comparisons. (`x is None` is correct; `x == None` works but is bad practice.)
5. CPython pre-allocates the integer objects for -5 through 256 at startup, so any use of a value in that range returns the SAME cached object (`a = 10; b = 10; a is b → True`). These small values are used constantly, so caching them avoids churning through thousands of identical int allocations. Outside the range, `is` is not guaranteed (`257 is 257` may be True on one line via the compiler's constant folding, False across statements).
6. Interning stores ONE canonical copy of a string so equal strings share an object. Python auto-interns identifier-like literals (letters/digits/underscore), variable/attribute/dict-key names, and single chars; `sys.intern(s)` forces it for any string. It lets equality be a fast pointer compare (`is`) instead of char-by-char `==`, which speeds up dict lookups — and dedups memory for millions of repeated strings.
7. The STACK holds only frames and NAMES (name → pointer). Every actual object — int, str, list, function, class, even `42`, `True`, `None` — lives on the HEAP. Contrast Java: `int x = 42` puts the 42 ON the stack (primitive); Python's `x = 42` puts `int(42)` on the heap and `x` is just a name pointing to it. There are no stack-allocated primitives in Python.
8. `sys.getsizeof(obj)` returns the SHALLOW size in bytes of the object's own C struct (including the header). It does NOT follow references — for a list it counts the list struct + the pointer array, but NOT the objects those pointers point to. To get the deep/retained size you must recursively walk the graph (and dedup shared objects by id).

## Reference Counting
1. Every `PyObject` has an `ob_refcnt` field; each new reference increments it, each dropped reference decrements it, and the INSTANT it hits 0 the object's `tp_dealloc` runs and the memory is freed immediately. Java differs: it has no refcount — a tracing GC frees unreachable objects "sometime later," so objects can linger after their last reference dies. Python is deterministic and immediate.
2. Because passing the object as the ARGUMENT to `getrefcount` creates one extra temporary reference. So the count is: 1 for your variable + 1 for the function's parameter = 2 minimum. The "true" count is `sys.getrefcount(obj) - 1`.
3. Assignment (`a = obj`), aliasing (`b = a`), adding to a container (`list.append`, dict/set/tuple insertion), passing as a function argument (during the call), and setting as an attribute (`self.x = obj`). Each creates a new pointer to the same object.
4. `del` on a name, reassigning a name to a different object (decrements the OLD object), scope exit (each local dropped when the function returns), removing from a container (`list.remove`/`pop`), clearing a container (`.clear()`), and deleting a container (each element decremented). At 0 → freed immediately.
5. The object is destroyed the MOMENT its refcount reaches 0, not "eventually" like a tracing GC. Benefit: you can rely on cleanup happening right away — a file object closes when its refcount drops to 0, a lock releases, etc., without waiting for a GC pass (unlike Java, which needs try-with-resources).
6. `a = Node(); b = Node()`; then `a.ref = b` (B's count → 2) and `b.ref = a` (A's count → 2). `del a` drops A to 1 (B still points to it), `del b` drops B to 1 (A still points to it). Both are now unreachable from outside but each keeps the OTHER alive at refcount 1, so neither ever reaches 0 — refcounting alone leaks them. The cycle-detecting GC is what frees them.
7. `weakref.ref(obj)` points at an object WITHOUT incrementing its refcount, so it never keeps the object alive. When the object is collected, calling the weakref returns `None`. Used for caches, observers, and parent back-references — anywhere you want to reference something without owning its lifetime.
8. `__del__` runs at refcount 0 (or when the cycle GC collects it), but: (1) it's NOT guaranteed to run (interpreter shutdown, uncollectable cases); (2) RESURRECTION — if `__del__` stores `self` somewhere, the object survives; (3) in a cycle the call order among objects is undefined; (4) exceptions raised in `__del__` are suppressed to a warning. Best practice: use context managers (`with`) or `weakref.finalize` for cleanup; treat `__del__` as a last-resort safety net.
9. Java avoids refcounting because: every pointer write would need an atomic inc/dec (expensive under multithreading), it causes cache-line bouncing, it still needs a tracing GC for cycles anyway, and immediate freeing fragments the heap. CPython gets away with it because the GIL serializes execution (no atomics needed), a supplementary cycle GC covers circular refs, and most objects are short-lived so immediate freeing is efficient.

## Generational Garbage Collection
1. Reference counting can't reclaim CIRCULAR references (`a → b → a`), where refcounts never fall to 0. The supplementary GENERATIONAL cycle-detecting garbage collector handles exactly this — everything else stays with reference counting.
2. Gen 0 (young, newly allocated containers, collected most often), Gen 1 (middle, survived a Gen 0 collection), Gen 2 (old, survived Gen 1, collected rarely — module globals, class defs). The generational hypothesis: most objects die young, so collecting the young generation frequently reclaims the bulk of garbage cheaply while rarely scanning long-lived objects.
3. Gen 0 collects when `(allocations − deallocations)` since the last collection exceeds 700. `threshold[1]=10` means every 10th Gen 0 collection also runs Gen 1; `threshold[2]=10` means every 10th Gen 1 collection also runs Gen 2 (the full collection). So Gen 2 runs roughly every 100 Gen 0 collections. Survivors are promoted to the next generation.
4. Only CONTAINER objects — those that can hold references to other objects (list, dict, set, tuple, class instances). Atomic immutable types (int, str, float, bytes) are NEVER tracked because they cannot contain references and therefore can never be part of a cycle, so scanning them would be wasted work.
5. Trial deletion: for each object in the generation, copy its refcount into a temporary `gc_refs`. Then, for every object, subtract 1 from the `gc_refs` of each object it references (removing INTERNAL references). After this pass, objects with `gc_refs > 0` are still reachable from OUTSIDE the generation (keep them and, transitively, what they reference); objects left at `gc_refs == 0` are only kept alive by other objects inside the cycle → unreachable → free them.
6. `gc.collect(generation=2)` forces a collection and returns the number of unreachable objects found and freed. Call it manually after bulk deletes (dropping a big cache/dataset), before memory-sensitive work, at idle points in a long-running daemon, or after re-enabling GC following a disabled hot section.
7. It disables ONLY the cycle detector, NOT reference counting — objects still get freed immediately at refcount 0, so acyclic garbage is fine. What leaks: anything in a reference CYCLE (never reclaimed until GC is re-enabled). Instagram (2017) disabled GC because their forked Django workers shared copy-on-write memory pages, and GC touching object headers triggered page copies; disabling it saved ~10% memory.
8. `gc.freeze()` moves all currently-tracked objects into a permanent generation that is NEVER scanned by the collector. Use case: after server startup (modules, configs, class defs loaded), call `gc.freeze()` so the GC won't waste time rescanning these long-lived objects, and — crucially for FORKED workers — it won't touch their pages, keeping them copy-on-write-shared with the master.
9. Pre-3.4, if objects in a cycle defined `__del__`, the GC couldn't safely collect them (it couldn't know which finalizer to call first, and one `__del__` might need the other object alive) — so they were dumped into `gc.garbage` and leaked forever. PEP 442 (Python 3.4+) added safe finalization: the GC now runs `__del__` and then frees the cycle, so `gc.garbage` is normally empty.

## Memory Allocation Internals
1. Layer 3: object-specific allocators (int/float/list/dict/tuple with their own free lists). Layer 2: pymalloc, the Python object allocator for allocations ≤ 512 bytes (Arena → Pool → Block). Layer 1: the raw `PyMem_*` allocator, a thin bookkeeping wrapper. Layer 0: the OS / C library `malloc`/`free` (or `mmap`). Every allocation bottoms out at the OS.
2. Arena = a 256 KB chunk pymalloc requests from the OS (via `mmap`/`VirtualAlloc`) — the unit it asks the OS for. Pool = a 4 KB page inside an arena, dedicated to ONE size class (64 pools per arena). Block = the actual chunk handed to the caller, one of 64 fixed size classes (8–512 bytes); free blocks form an intrusive singly-linked list inside the pool.
3. 64 size classes in 8-byte increments (8, 16, 24, … 512). Anything over 512 bytes bypasses pymalloc and goes straight to the OS malloc. Index formula: `idx = (requested_size − 1) // 8`, and `block_size = (idx + 1) * 8`.
4. Because pymalloc can only return a 256 KB ARENA to the OS when EVERY pool in it is empty, and CPython never MOVES objects (no compaction). If you allocate a million small objects and free all but a few scattered ones, each surviving object keeps its whole arena alive → fragmentation → RSS stays high even though the objects are "gone." (Large objects and fully-empty arenas do get released; it's the fragmented small objects that don't.)
5. Allocations > 512 bytes skip pymalloc entirely and go directly to `PyMem_Malloc` → C `malloc` → OS. This includes big strings, large bytearrays, and big list backing arrays. That memory IS returned to the OS when freed (C `free`), so large-object memory shrinks fine — the "memory doesn't go down" problem is specifically about small objects.
6. Small-int cache (-5 to 256, pre-allocated singletons); a float free list (up to ~100 freed floats reused instead of returning to pymalloc); per-length tuple free lists (lengths 0–19, up to ~2000 each, and `()` is a singleton). These avoid hitting the allocator on rapid create/destroy cycles (numeric loops, returning `(k, v)` pairs, etc.).
7. `list.append` over-allocates the backing array so it doesn't `realloc` on every call, giving amortized O(1) append. The growth pattern is roughly 0, 4, 8, 16, 24, 32, 40, 52, 64, 76, … — about 12.5% extra headroom each grow (vs Java's ArrayList which starts at 10 and grows 50%).
8. A dict is a hash table with OPEN ADDRESSING (probing), not chaining. It starts at capacity 8, resizes when it exceeds a 2/3 load factor (roughly doubling for small dicts, growing ~4x when large). Since 3.6 it's the "compact dict": a sparse array of indices plus a dense, insertion-ordered array of (hash, key, value) entries — which both preserves insertion order and saves ~25% memory.
9. Because CPython objects are referenced by raw C pointers scattered throughout the interpreter and extension modules — moving an object would invalidate every pointer to it. The JVM tracks references indirectly and can rewrite them, so it can copy/compact live objects together and eliminate fragmentation; CPython cannot.

## Memory Optimization
1. `__slots__` replaces each instance's per-instance `__dict__` (and `__weakref__`) with a fixed-size array of attribute slots, so attributes live at fixed offsets instead of in a hash table. It saves roughly 40–60%+ per instance (an empty dict alone is ~100+ bytes). Trade-offs: no dynamic/new attributes, no `__dict__` or `__weakref__` unless re-added, subclasses need their own `__slots__` (or they regain a `__dict__`), and it complicates some multiple inheritance. Use it for classes with millions of instances, not everywhere.
2. `sys.intern(s)` stores one canonical copy of a string and returns a reference to it, so N identical strings collapse to ONE object in memory (the rest are freed). Ideal for millions of REPEATED string values — status codes, country names, enum-like labels, dict keys parsed from JSON.
3. `[x for x in it]` builds the ENTIRE list in memory at once — O(N). `(x for x in it)` is a generator that yields one item at a time — O(1) memory. Prefer the generator when you iterate once, don't need random access, the dataset is large, or you're piping through a processing chain (Java `Stream` vs collecting to a `List`).
4. A `list` stores 8-byte POINTERS to full `int` PyObjects (~28 bytes each), so ~36 bytes per element. `array.array('l', ...)` stores raw C values contiguously (an 8-byte long, no per-element object) — no PyObject overhead — making it several times smaller for numeric data. It's Python's `int[]` vs the list's `Integer[]`.
5. `memoryview` wraps a buffer (bytes/bytearray/array) and lets you slice and read sub-regions WITHOUT copying — a normal slice `data[a:b]` makes a new copy. It solves processing large binary data (network packets, file I/O, images) where copying megabytes to read a sub-region is wasteful; writes through the view mutate the original buffer.
6. Flyweight shares a single instance for each distinct immutable value instead of allocating duplicates. In Python you cache instances in a class-level dict and override `__new__` to return the cached instance for a given key (e.g. `Color(255,0,0)` always returns the same object). String interning and `Integer.valueOf` are built-in flyweights; you do the same for your own value objects.
7. `tuple` is ~20% smaller than `list` (no over-allocation, smaller header) when immutability suffices; `namedtuple` is a lightweight record far smaller than a dict-backed class; a `__slots__` class removes the per-instance dict; `deque` uses fixed-size blocks (similar total memory to a list but O(1) `popleft`); `frozenset` is hashable so it can be a dict key/set element. Choose the structure that matches access needs to cut memory by large factors.
8. `__del__` has unpredictable timing (especially in cycles), can resurrect the object, has undefined ordering in cycles, and swallows exceptions. `weakref.finalize(obj, func, ...)` is GUARANTEED to run (even for cyclic objects), can't resurrect, and is explicitly cancellable. Best of all is a context manager (`with`), whose `__exit__` deterministically cleans up — the equivalent of Java's try-with-resources.

## Weak References
1. A weak reference points at an object WITHOUT incrementing its refcount, so it never keeps the object alive. While a strong reference still exists, `wr()` returns the object; once the last strong reference is gone and the object is collected, `wr()` returns `None`. (Java: `WeakReference.get()` returns `null` when collected.)
2. `weakref.ref(obj)` returns a callable — you must call `wr()` to get the referent (or `None` if dead). `weakref.proxy(obj)` returns a transparent proxy you use like the object directly (`px.attr`, no call); if the object is dead, ANY access raises `ReferenceError`. Proxies are convenient but harder to debug because they look like the real object until they suddenly explode.
3. Both `weakref.ref(obj, callback)` and `weakref.finalize` take a callback invoked when the object is about to be finalized. The `ref` callback receives the WEAK REFERENCE object itself (NOT the dead object — it's already gone). Used to clean up external resources, drop registry entries, or log lifecycle events. (Java's analog is polling a `ReferenceQueue`.)
4. A `WeakValueDictionary` has strong KEYS but weak VALUES; when a value is garbage-collected (its last strong reference elsewhere is dropped), its entry auto-removes itself. It solves the object-cache / flyweight problem: cache expensive objects by key, get cache hits while someone still uses them, and get automatic eviction with no manual cleanup — avoiding the classic "growing cache holds everything forever" leak. (Java's `WeakHashMap` has weak KEYS — that's `WeakKeyDictionary`.)
5. `WeakSet` — the observer/listener pattern: a subject holds observers weakly, so an observer that goes out of scope is auto-removed with no `unregister` call (no forgotten-listener leak). `WeakKeyDictionary` — attaching metadata to objects (logging/tracing info) without keeping those objects alive; when the key object dies, the metadata entry vanishes.
6. SUPPORTS weakref: class instances, functions, bound methods, generators, sets, frozensets, type objects, modules, files — anything whose type has a `__weakref__` slot. Does NOT: `int`, `str`, `tuple`, `list`, `dict`, `None`, `bool`, `bytes`, `range` (most built-in atomics/containers). To make a built-in weak-referenceable, subclass it (`class WeakableList(list): pass`) — the subclass automatically gets a `__weakref__` descriptor.
7. `__del__` isn't guaranteed to run (especially in cycles), can resurrect the object, and has undefined ordering; `weakref.finalize(obj, func, *args)` is guaranteed to run even for cyclic objects, holds a strong ref to `func`/`args` but only a WEAK ref to `obj` (so it doesn't prevent collection), and can be explicitly cancelled. `.detach()` cancels the finalizer and returns `(obj, func, args, kwargs)`, so no cleanup fires when the object dies.
8. Parent → child is a STRONG reference (the parent owns its children); child → parent is a WEAK back-reference (via `weakref.ref`, exposed through a `parent` property). This prevents a reference CYCLE — so deleting the root drops all strong refs and the whole tree is reclaimed immediately by plain reference counting, instead of waiting for the cycle GC.
9. `SoftReference` has no Python equivalent. Java's `SoftReference` keeps its object alive UNTIL the JVM is about to run out of memory (a memory-sensitive cache). Python has no "clear only under memory pressure" concept — a weak reference's object is eligible for collection as soon as no strong references remain. (`PhantomReference` maps loosely to `weakref.finalize`; `WeakHashMap` to the Weak*Dictionaries.)

## Copy Semantics & Mutability
1. Mutable: `list`, `dict`, `set`, `bytearray`, and user-defined class instances (can be changed in place). Immutable: `int`, `float`, `str`, `tuple`, `frozenset`, `bytes`, `bool`, `NoneType`, `range` (any "change" makes a new object). It matters because mutable objects enable aliasing bugs and can't be dict keys/set elements (not hashable), while immutable objects are safe to share across names/threads.
2. `b = a` is NOT a copy — it binds a second name to the SAME object (same `id`). For a mutable object, mutating through `b` (`b.append(4)`) is visible through `a` too, since they're one object. (Java reference types behave identically; only Java primitives copy on assignment.)
3. `copy.copy(obj)` makes a NEW outer container but shares the INNER objects (same references) — equivalents: `lst.copy()`, `lst[:]`, `list(lst)`, `d.copy()`. Gotcha: if elements are mutable (nested lists), mutating an inner object shows up in BOTH the original and the copy, because that inner object is shared — only the top-level container is independent.
4. `copy.deepcopy(obj)` recursively clones the ENTIRE object graph so nothing is shared. It handles cycles with an internal `memo` dict mapping `id(original) → copy`: if it re-encounters an object, it reuses the existing copy instead of recursing forever. Cost is O(total objects in the graph) — can be 10–100x slower than a shallow copy, so copy only as deep as you actually need.
5. Define `__copy__(self)` (called by `copy.copy`) and `__deepcopy__(self, memo)` (called by `copy.deepcopy`) — useful to skip non-copyable resources (sockets, locks), assign new IDs, or intentionally share a sub-object. In `__deepcopy__` you MUST add `self` to `memo` (`memo[id(self)] = new`) BEFORE recursing, and pass `memo` to nested `deepcopy` calls, or cycles cause infinite recursion.
6. Default argument values are evaluated ONCE, at function-DEFINITION time, and stored in `func.__defaults__` — so a mutable default like `def f(items=[])` is the SAME list shared across every call that uses the default, and it accumulates across calls. Fix: default to `None` and create a fresh object inside (`if items is None: items = []`). It happens because the default is part of the function object, not recreated per call.
7. Tuple immutability is SHALLOW: you can't reassign a slot (`t[0] = ...` raises `TypeError`), but if a slot holds a MUTABLE object you can mutate that object in place — `t[0].append(99)` works and changes the tuple's contents while the tuple still holds the same list object. It protects which references the slots hold, not the objects those references point to (like Java `final List<...>`: can't reassign, can still `.add`).
8. Strings are immutable, so each `s += x` allocates a new string of length `len(s)+len(x)` and copies both parts in; doing it n times is O(1+2+…+n) = O(n²) time (and high peak memory as old and new coexist). The right way is to collect the parts in a list and call `''.join(parts)` (one allocation, O(n)) — or use `io.StringIO`. (Java's equivalent is `StringBuilder`.)
9. `@dataclass(frozen=True)` overrides `__setattr__`/`__delattr__` to raise `FrozenInstanceError`, making instances immutable value objects, and it auto-generates `__hash__` so they can be dict keys / set elements. Because the fields can't change, the hash stays valid — great for coordinates, colors, configs, and thread-safe shared data (Java `record` is the analog).

## Memory Profiling
1. `sys.getsizeof(obj)` returns the SHALLOW size of the object's own C struct in bytes (header + its own storage). Critical caveat: it does NOT follow references — `getsizeof([1,2,3,4,5])` reports only the list container (~88 bytes on 64-bit), NOT the five `int` objects it points to. It's Java's `Instrumentation.getObjectSize()` (shallow), not retained size.
2. Walk the object graph manually: add `sys.getsizeof(root)`, then recurse into each referent from `gc.get_referents(obj)`, tracking visited objects by `id()` to avoid double-counting shared references (and stop at atomic leaf types). This is the equivalent of "retained heap size" in Java's MAT / VisualVM.
3. `tracemalloc` (3.4+) hooks the CPython allocator and records WHERE (file:line) each allocation happened. Workflow to find a leak: `tracemalloc.start()`, `take_snapshot()` before, run the suspect code, `take_snapshot()` after, then `snapshot2.compare_to(snapshot1, "lineno")` to see `size_diff`/`count_diff` per line — steadily growing sites across repeated snapshots reveal the leak.
4. `current` = bytes currently allocated and traced right now; `peak` = the high-water mark since `start()` or the last `reset_peak()`. Peak is useful because it captures the MAXIMUM memory used during an operation even if intermediate data was already freed — e.g. a batch job that spikes then releases.
5. `resource.getrusage(RUSAGE_SELF)` gives OS-level process stats — notably `ru_maxrss`, the peak resident set size (actual physical memory the OS gave the process, including interpreter and C-library overhead). Gotcha: `ru_maxrss` is in KILOBYTES on Linux but BYTES on macOS, so you must branch on the platform to convert to MB.
6. On Linux, `/proc/self/status` gives detailed per-process memory: `VmRSS` (resident set size — physical memory actually in use), `VmSize` (virtual address space), `VmPeak` (peak virtual), and `VmHWM` (peak RSS). It's the most accurate real-memory measure on Linux; not available on macOS (use `resource` there).
7. `tracemalloc` adds roughly ~30% memory overhead and ~5% CPU overhead (more with a higher `nframe` capturing full tracebacks). Use it for DEBUGGING — locally or in a controlled environment — not always-on in production; for continuous, low-overhead monitoring use OS-level RSS instead.
8. Shallow size: `sys.getsizeof()` ↔ `Instrumentation.getObjectSize()`. Deep size: recursive `gc.get_referents()` walk ↔ Guava `ObjectGraphMeasurer` / MAT retained size. Allocation tracing: `tracemalloc` ↔ JFR (Java Flight Recorder). Heap dump/analysis: `take_snapshot()` + `snapshot.statistics()` ↔ `jmap -dump` + MAT. Leak detection: `snapshot.compare_to()` ↔ MAT dominator-tree / heap-dump diff. Process RSS: `resource`/`/proc` ↔ `jstat`/`/proc`.
9. In C a leak is memory `malloc`'d whose pointer was lost — unreclaimable. In Java (and Python) a "leak" is an object still REACHABLE (from a GC root / refcount > 0) but no longer NEEDED, so the collector won't free it. Because Python has refcounting AND a cycle GC, truly uncollectable memory is rare (3.4+); the most common production "leak" is simply a structure that GROWS without bound — the classic `cache[req.id] = ...` module-level dict that's never evicted.

## Memory Leaks
1. A Python leak is LOGICAL, not physical: an object that's still reachable (refcount > 0, or found by the cycle GC) but no longer needed — unlike C's lost pointers. Since refcounting + the cycle collector handle most cases, true uncollectable leaks are rare in modern Python; the #1 real cause is unbounded growth — a module-level cache/list/dict the program keeps appending to without cleanup (`cache[req.id] = process(req)` forever).
2. Pre-3.4, a reference cycle where an object defined `__del__` was UNCOLLECTABLE — it went to `gc.garbage` and leaked forever. PEP 442 (3.4+) made these safely collectable. Still, best practice is to avoid `__del__` and break cycles with a weak reference (e.g. a `partner` property backed by `weakref.ref`), so plain refcounting reclaims them.
3. A module-level `dict`/`list` that grows without limit (the most common production leak) — e.g. caching every request result. Fixes: `functools.lru_cache(maxsize=...)`, a bounded LRU via `OrderedDict` with `popitem(last=False)` eviction, or a `WeakValueDictionary` when the values aren't otherwise held.
4. A closure captures its free variables by reference for its entire lifetime — if it captures a large object (a big dataset/DataFrame) but only needs a small part, the whole thing stays alive. Fix: extract just the data you need into a local and `del` the large variable inside the factory BEFORE returning the inner function, so the closure only retains the small extracted value.
5. In the observer/listener pattern, a subject that keeps STRONG references to registered callbacks keeps every observer alive even after the observer is "deleted" elsewhere — `del handlers; gc.collect()` won't free them because the emitter still holds them. Fix: store callbacks as weak references (`weakref.ref`/`WeakMethod`, or a `WeakSet`), or provide and call an explicit `unregister`.
6. Catching an exception gives `(type, value, traceback)`, and the traceback holds references to the LOCAL VARIABLES of every frame in the call stack. If you store the exception object (or its traceback), all those frame locals — potentially large — stay alive. Fixes: clear it (`e.__traceback__ = None`), store only the message string, or don't retain the exception; note `except E as e:` auto-clears `e` at block end, but `sys.exc_info()` does not.
7. OBSERVE (is RSS growing? loop over `resource.getrusage` / `/proc/self/status`) → TRACE (`tracemalloc.start()` + periodic snapshots) → COMPARE (`snapshot2.compare_to(snapshot1, "lineno")` for monotonically growing sites) → INSPECT (`gc.get_objects()`, `gc.get_referrers(obj)` to see what holds a suspect object) → ISOLATE (reproduce in a minimal case, comment out code until the growth disappears). Then apply the matching fix and VERIFY the growth flattens.
8. A `Thread` holds references to its target function AND its arguments for the thread's whole lifetime — passing a large object (e.g. a 5 MB bytearray) to a long-lived/leaked thread keeps that memory alive; fix by passing small data via queues/shared memory and always `join()`ing threads. File handles/sockets/subprocesses hold OS resources and only close when GC eventually runs `__del__` (unpredictable, and you can exhaust the `ulimit -n` fd limit) — fix with context managers (`with open(...) as f:` / `with subprocess.Popen(...) as p:`).
