# Recall — Phase 7: Python Memory Management

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase7_python_memory`.

## Day 49 — Python's Memory Model
- Q: "Variables are name bindings, not boxes" — what exactly does `b = a` do, and how does it differ from Java primitives?
  A: It binds a second name to the SAME heap object (no copy); `a is b` is True and mutating through `b` mutates `a`. Java primitives copy the value into a separate box; Python behaves like Java reference types.
- Q: What is the small-integer cache range, and why can `a = 300; b = 300` still share one object?
  A: CPython pre-allocates ints −5..256, so those always share (`a is b` True). Outside that range objects are usually distinct, but the compiler may fold two literals in the SAME statement/code object into one constant — so same-line 300 can share.
- Q: When is `is` correct, and when does using it in place of `==` bite you?
  A: Use `is` only for singletons None/True/False (identity via `id`). Value comparisons use `==` (calls `__eq__`). `x is 300`-style value checks break because equal values may be different objects.
- Q: Why is a Python `int` ~28 bytes when a Java `int` is 4, and what does `sys.getsizeof` report?
  A: Every value is a full PyObject: 16-byte header (refcount + type ptr) + `ob_size` + digit data. `getsizeof` gives the SHALLOW size (the object's own bytes), not referenced elements — a list's size excludes its items.

## Day 50 — Reference Counting
- Q: `sys.getrefcount` reports one more than you expect — why, and what's the "true" count?
  A: The argument you pass IS itself a temporary reference, so the result is (actual + 1); subtract 1. Small ints/None show huge counts because they're cached and referenced everywhere.
- Q: Which operations increment vs decrement an object's refcount?
  A: +1: assignment, aliasing, container add, function arg, attribute set. −1: `del`, reassignment, scope exit, container remove/clear/delete. At 0 → `tp_dealloc` runs immediately.
- Q: What is "deterministic destruction," and what does refcounting fundamentally fail at?
  A: At refcount 0 the object is freed instantly (files close, `__del__` runs) — no GC delay, unlike Java's tracing GC. It CANNOT free circular references: A→B→A each stay at refcount 1 forever.
- Q: Why can CPython afford refcounting when Java deliberately avoids it?
  A: The GIL serializes execution so inc/dec need no atomics. Java's multithreading would require expensive atomic refcount ops + cache-line bouncing, and it needs a tracing GC for cycles anyway. Python adds a supplementary cycle GC.

## Day 51 — Generational Garbage Collector
- Q: The cycle GC only tracks a specific kind of object — which, and why not everything?
  A: Only container objects that can form cycles (list, dict, tuple, class instances). Atomic types (int, str, float, bytes) are never tracked (`gc.is_tracked` False) because they can't reference each other into a cycle.
- Q: State the default thresholds `(700, 10, 10)` and what each triggers.
  A: Gen 0 collects when (allocations − deallocations) > 700; Gen 1 runs every 10th Gen-0 collection; Gen 2 every 10th Gen-1 (~every 100 Gen-0 passes). Younger generations are collected more often (generational hypothesis).
- Q: How does the collector decide an object is unreachable (trial deletion)?
  A: It copies each tracked object's refcount, then subtracts references coming from other tracked objects (internal refs). Objects left with `gc_refs == 0` are reachable only within the cycle → freed; `gc_refs > 0` means an external ref exists → keep.
- Q: Why did Instagram disable GC, and what does `gc.freeze()` fix for forked servers?
  A: In forked workers, GC touching object headers (refcounts) dirtied copy-on-write shared pages, exploding memory. `gc.freeze()` (3.7+) moves startup objects into a permanent generation that's never scanned, keeping pages COW-shared. Disabling GC keeps refcounting — only cycle detection is lost.

## Day 52 — Memory Allocation Internals
- Q: Describe pymalloc's Arena→Pool→Block hierarchy with sizes, and the small-object threshold.
  A: Arena = 256 KB (mmap from OS), Pool = 4 KB page (one size class, 64 pools/arena), Block = 8–512 B in 8-byte steps (64 size classes). Requests ≤512 B go through pymalloc; >512 B bypass to malloc/OS.
- Q: Why does "Python doesn't return memory to the OS," and when does RSS actually shrink?
  A: An arena is freed only when ALL its pools are empty; one live small object keeps the whole 256 KB. Fragmentation (every-other freed) strands arenas. Large objects (>512 B) bypass pymalloc and ARE returned to the OS on free.
- Q: How does a list grow, and how does a compact dict resize/store?
  A: List over-allocates ~12.5% (`new = old + old>>3 + 6`): 0,4,8,16,24,32… Dict: initial capacity 8, resizes at 2/3 load; compact dict (3.6+) uses a sparse index array + dense entries array (~25% savings), open addressing with perturbation probing.
- Q: What free-list caches does CPython keep besides the small-int cache?
  A: Float free list (up to 100), tuple free lists per length 0–19 (up to 2000 each; `()` is a process singleton), plus the −5..256 int cache. These recycle objects to dodge malloc/free churn — pymalloc never compacts (raw C pointers).

## Day 53 — Memory Optimization Techniques
- Q: What does `__slots__` replace, roughly how much does it save, and what are the gotchas?
  A: It replaces the per-instance `__dict__` (an empty dict is 56–104 B) with a fixed C array of attribute slots (~136 B → ~32 B typical). Gotchas: no new dynamic attributes (`AttributeError`); a subclass regains `__dict__` unless it also declares `__slots__`.
- Q: When does a generator expression beat a list comprehension memory-wise, and the downside?
  A: `(x for x in …)` is O(1) memory — one item at a time — vs `[…]` O(N). Use it for large/streamed pipelines; `range(1e9)` is O(1). Downside: single-pass, no indexing/`len`.
- Q: `array.array` vs a list of ints — why ~8× smaller?
  A: A list stores 8-byte pointers to separate 28-byte int PyObjects (~36 B each). `array.array` packs raw C values contiguously by type code (`'l'`=8 B, `'i'`=4 B…), like Java `int[]` vs `Integer[]`.
- Q: What does `memoryview` buy you over normal slicing, and how do you prove it's a view?
  A: Zero-copy views into buffer-protocol objects (bytes/bytearray/array/numpy); normal bytes/bytearray slicing COPIES. Proof: writing through a `memoryview` slice mutates the underlying buffer.

## Day 54 — Weak References
- Q: What does `weakref.ref` buy you, and how do you retrieve the referent safely?
  A: A reference that does NOT increment refcount, so it can't keep the object alive. Call `wr()` to get the object or `None` if it was collected. An optional callback fires on finalization (receiving the now-dead weakref).
- Q: `WeakValueDictionary` vs `WeakKeyDictionary` — which is weak where, and the use case for each?
  A: WeakValueDictionary: strong keys, WEAK values → entry vanishes when the value is GC'd (caches/flyweights). WeakKeyDictionary: WEAK keys → attach metadata to objects without keeping them alive (like Java `WeakHashMap`, which is weak-keyed).
- Q: Which objects can't hold weak refs, and how do you fix a builtin you need weakrefs for?
  A: int, str, tuple, list, dict, None, bool lack a `__weakref__` slot → `TypeError`. Class instances, functions, sets, modules support them. Subclass the builtin (`class X(list)`) and it gains `__weakref__`.
- Q: Why is `weakref.finalize` preferred over `__del__` for cleanup?
  A: It's GUARANTEED to run — even for objects in cycles — holds a weak ref to the object but strong refs to the callback/args, exposes `.alive`, and `.detach()` cancels it. `__del__` can resurrect objects, run in undefined order in cycles, and swallow exceptions.

## Day 55 — Copy Semantics and Mutability
- Q: Assignment vs `copy.copy` vs `copy.deepcopy` — what does each share vs clone?
  A: Assignment = alias (same object). `copy.copy` = new outer container but SHARED inner objects (`shallow[0] is original[0]`). `deepcopy` = recursively clones the whole graph (independent), using a memo dict to handle cycles.
- Q: How does `deepcopy` avoid infinite recursion on a circular structure?
  A: An internal memo dict maps `id(original) → copy`; re-encountering an already-copied object returns the existing copy instead of recursing. A custom `__deepcopy__` must add `self` to memo BEFORE recursing and thread memo through.
- Q: Explain the mutable-default-argument trap and the fix.
  A: `def f(x=[])` evaluates the default ONCE at def time (stored in `f.__defaults__`); every call shares that one list, so it accumulates. Fix: default to a `None` sentinel and create a fresh list inside the body.
- Q: Tuples are immutable — so why does `t = ([1,2],); t[0].append(9)` succeed?
  A: Tuple immutability is SHALLOW: the tuple's slots (which objects it points to) are fixed, but a mutable object it holds can still be mutated. `t[0] = [...]` raises `TypeError`; `t[0].append()` does not.

## Day 56 — Memory Profiling
- Q: `sys.getsizeof` gives what, and how do you get the deep/retained size?
  A: The SHALLOW size — the container's own bytes, not referenced objects (a list of 3 ints reports the list only). Deep size = walk `gc.get_referents` recursively, tracking `id()` to avoid double-counting (like Java MAT retained heap).
- Q: How do you detect a leak with `tracemalloc`?
  A: `start()` early, `take_snapshot()` at two points, then `snap2.compare_to(snap1, "lineno")` → per-line `size_diff`/`count_diff` showing steady growth. `get_traced_memory()` gives `(current, peak)`. Cost ~30% memory / ~5% CPU — debugging only.
- Q: `ru_maxrss` from `resource.getrusage` has a portability trap — what?
  A: Units differ by OS: Linux reports peak RSS in KILOBYTES, macOS in BYTES. `/proc/self/status` (VmRSS/VmHWM) is Linux-only. Normalize before comparing.
- Q: Rank list, tuple, `array.array` (of ints), and dict/set by memory.
  A: Tuple ~20% smaller than list (no over-allocation); `array.array` ~8× smaller than a list of ints (raw C values); dict/set carry large per-element hash-table overhead. `deque` ~ list (fixed-size blocks).

## Day 57 — Memory Leaks
- Q: What does a "memory leak" mean in Python specifically, vs C?
  A: It's LOGICAL, not physical: the object is still REACHABLE (refcount > 0, or held in a found cycle) but no longer needed, so GC won't reclaim it. Not a lost pointer — an unintended live reference.
- Q: What's the #1 production leak pattern and its fixes?
  A: An unbounded module/global cache (a dict that only grows). Fixes: `functools.lru_cache(maxsize=…)`, an OrderedDict LRU (`move_to_end` + `popitem(last=False)`), or `WeakValueDictionary` so cached values can still be GC'd.
- Q: Why do exception tracebacks leak, and how do you stop it?
  A: A traceback holds references to ALL locals in EVERY frame of the stack. `except E as e:` auto-clears `e` at block end, but `sys.exc_info()` does NOT. Fix: set `e.__traceback__ = None`, store only `str(e)`, or use try/finally. (Worse than Java, which keeps only stack strings.)
- Q: Name three other classic leak sources and their one-line fixes.
  A: Closures capturing large objects (extract the slice, `del` the big ref); forgotten event handlers (weakref/`WeakMethod` callbacks or unregister); threads holding target+args and unclosed files (join threads, use `with`).

## Day 58 — Interview Questions
- Q: "Explain Python's memory management" — give the three-tier answer.
  A: (1) Reference counting = primary, frees at refcount 0; (2) generational cycle GC (thresholds 700,10,10) reclaims circular refs; (3) pymalloc allocator for objects ≤512 B (arena/pool/block). Bonus: the GIL protects refcount updates.
- Q: How does the GIL relate to memory management?
  A: It serializes bytecode so `INCREF`/`DECREF` need no atomic ops — the reason CPython can use cheap refcounting. Without it every pointer assignment would need locking/atomics. Note: compound ops like `+=` are still not atomic at the Python level.
- Q: Write the non-leaking LRU cache recipe.
  A: OrderedDict: on access `move_to_end(key)`; on insert, if over `maxsize`, `popitem(last=False)` to evict the oldest. Bounded size = no unbounded growth. (`functools.lru_cache` does this in C.)
- Q: "Stack vs heap in Python" — the interview-correct answer?
  A: There are NO stack-allocated primitives. ALL objects live on the heap; even frame objects are heap objects. The call stack holds frames whose local NAMES are pointers into the heap. Contrast Java/C, where int/double sit on the stack.
