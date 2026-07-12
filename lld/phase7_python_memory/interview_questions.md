# Interview Questions — phase7_python_memory

_LLD curriculum. Firm-attributed questions for the Python memory phase, covering the object model, reference counting, the cycle collector, `__slots__`, interning, copy semantics, weak references, `tracemalloc` profiling, and leaks. HFT-weighted firm mix. Day numbers point to the content/exercise file that prepares you for each question._

- "Explain CPython's memory model: where does the name live, where does the object live, and why is `x = 42` a heap allocation?" — Optiver (Day 49)
- "Why is `a is b` True for `a = 100; b = 100` but not always for `a = 300; b = 300`? Walk through the small-integer cache." — IMC (Day 49)
- "What is string interning? When does CPython intern automatically, and why does `sys.intern` speed up dict-heavy code?" — Jane Street (Day 49)
- "`sys.getsizeof([1,2,3])` — is that the deep size or the shallow size? How would you compute the true retained size of a nested structure?" — Two Sigma (Day 49)
- "Describe reference counting increment/decrement rules. Why does `sys.getrefcount(obj)` always return at least 2?" — HRT (Day 50)
- "Python frees an object the instant its refcount hits zero — what does that determinism buy you over Java's tracing GC, and what does it cost?" — Jump Trading (Day 50)
- "Build a two-node cycle `a.ref = b; b.ref = a`, then `del a; del b`. What are the refcounts, and why can reference counting alone never free them?" — Citadel (Day 50, 51)
- "Explain the generational cycle collector: three generations, the (700, 10, 10) thresholds, and why only container objects are tracked." — Optiver (Day 51)
- "Walk through the trial-deletion algorithm the cycle detector uses to decide an object in a cycle is unreachable." — Jane Street (Day 51)
- "Instagram disabled the GC in production. What exactly did that save, what stayed working, and what risk did they take on?" — IMC (Day 51)
- "When is it correct to call `gc.collect()` manually in a long-running trading process, and when is `gc.freeze()` the better tool?" — Jump Trading (Day 51)
- "How does pymalloc's arena/pool/block scheme reduce per-allocation overhead for small objects, and why doesn't freeing objects always return memory to the OS?" — HRT (Day 52)
- "Your instances each carry a `__dict__`. How much does `__slots__` save per instance and per million instances, and what do you give up?" — Optiver (Day 53)
- "You need 10 million small records on the hot path. Compare a class with `__slots__`, a `namedtuple`, and a plain tuple by memory and access cost." — Jane Street (Day 53)
- "What's the difference between `weakref.ref`, `WeakValueDictionary`, and `WeakKeyDictionary`? Design a cache that never keeps its values alive." — Two Sigma (Day 54)
- "Explain why a weak reference doesn't increment the refcount, and give a parent/child tree design that avoids a cycle using one." — Citadel (Day 54)
- "Distinguish assignment, shallow copy, and deep copy. Given a list of lists, show an interleaving where a shallow copy causes a subtle bug." — Google (Day 55)
- "Why is the mutable-default-argument trap a memory bug, not just a logic bug? Trace the refcount of the shared default." — Amazon (Day 55)
- "You suspect a leak in a feed handler. Walk me through a `tracemalloc` investigation: start, snapshot, `compare_to`, and how you localize the growing line." — Optiver (Day 56)
- "RSS climbs all session but `gc.collect()` frees nothing. What class of 'leak' is this, and how is it different from an uncollectable cycle?" — Jump Trading (Day 57)
- "Name five ways a Python service leaks memory without any C code involved, and give the one-line fix for each." — Meta (Day 57, 58)
- "You store caught exceptions in a list for later logging. Why can that balloon memory, and what reference does the traceback keep alive?" — HRT (Day 57)
- "Trace exactly when an object with a `__del__` method that sits in a reference cycle gets collected. Before PEP 442 (Python 3.4), why did a `__del__` in a cycle land the object in `gc.garbage` and leak forever, and what changed so finalizers now run — including the ordering hazard when two objects in the cycle both define `__del__`?" — Citadel (Day 51)
- "You're streaming a 20 GB log through a transform pipeline. Contrast building intermediate lists versus chaining generators. Show the memory profile difference, explain why a generator holds only one item plus frame state, and name what you give up (no `len`, single pass, exhaustion)." — Jane Street (Day 53)
- "Why must every `Py_INCREF`/`Py_DECREF` be atomic, and how does the GIL make that essentially free on CPython? In free-threaded (no-GIL) Python, what must the interpreter do instead to keep refcounts correct, and why does that hurt cache-line sharing on hot immortal objects like `None`?" — Jump Trading (Day 50)
- "When is `is` semantically correct versus a latent bug? Explain why `x is None` is right but `x is 300` or `s is 'hello'` is fragile, and how CPython recycling a freed object's `id()` can silently corrupt a cache keyed on `id(obj)` while the original is still logically referenced." — IMC (Day 49)
- "`copy.deepcopy` on a self-referential graph doesn't infinitely recurse — explain the `memo` dict that makes that work and dedupes shared subobjects. Then implement `__deepcopy__(self, memo)` for a node that holds a non-copyable resource handle, and say why you must register `memo[id(self)]` before recursing into children." — Two Sigma (Day 55)
- "An object using `__slots__` can't be weak-referenced or gets an `AttributeError` on `weakref.ref(obj)` by default. Explain why removing `__dict__` also removed `__weakref__`, how adding `'__weakref__'` to `__slots__` restores it, and what that costs you back in per-instance memory." — HRT (Day 53, 54)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks / Blind. Python-specific firm attribution is thinner than for system design — items are labeled by how strongly they're sourced, and generic "Python-heavy teams" attribution is used where no single firm's reported use was found. Items carrying a `↳ Src:` link trace to a first-person Medium interview write-up (2024–2026)._

- "Why does the GIL exist at all, and what does it actually protect? Given it, how do you get real parallelism — and when is `multiprocessing` right vs `asyncio` vs a thread pool?" — DE Shaw (CS-fundamentals / memory + concurrency probing style) (Day 50)
  - ↳ Twist: Python 3.13 ships an experimental free-threaded build (PEP 703) and 3.14 makes it supported. Is the GIL "gone"? Explain the single-thread slowdown it costs and why refcounts on hot immortal objects (`None`, small ints) became the bottleneck.
- "Why does a NumPy vectorized operation beat an equivalent Python `for` loop by 50–100x? Break down where the loop's time actually goes." — Optiver / HFT research-tooling style (Day 52b)
  - ↳ Src: for a project deep-dive on scaling a backtesting pipeline, Optiver pushed on "how would you optimize if data volume doubles / if latency drops from seconds to milliseconds?" → vectorization, reducing unnecessary DataFrame copies, C++ hot-function extensions, parallel processing — [Optiver SDE 2026 (Program)](https://medium.com/@yourhome1106/optiver-sde-interview-experience-2026-3-rounds-6c3b6f85976c).
  - ↳ Twist: Name the two costs vectorization removes (per-element boxing into `PyObject`, bytecode interpreter dispatch) and the one it exploits (contiguous C buffer + SIMD). When does vectorization *not* help, and what do you reach for then (Cython / numba / C++ ext)?
- "Explain pandas copy-vs-view and what triggers `SettingWithCopyWarning`. Why is chained indexing (`df[df.a>0]['b'] = 1`) the classic trap, and what does `.loc` fix?" — Python-heavy data teams (Databricks-style) (Day 52b)
  - ↳ Twist: pandas 2.x/3.0 Copy-on-Write changes the semantics — what silently-mutated-original bugs does CoW eliminate, and what code that "worked" now breaks?
- "You have a 50M-row DataFrame eating far more RAM than the raw numbers suggest. Walk through dtype choices — `object` vs `int64` vs `category` — and broadcasting/alignment. Where does the memory go?" — Databricks / data-heavy teams (Day 52b)
  - ↳ Twist: Why does an `object`-dtype string column cost so much (pointer array + per-string `PyObject`), and what do `category` dtype and pyarrow-backed strings save?
- "In PySpark, contrast a plain Python UDF, a pandas/Arrow UDF, and a native Spark SQL expression. Why is the row-at-a-time Python UDF often the slowest thing in the job?" — Databricks (PySpark-core style)
  - ↳ Twist: Explain the JVM↔Python serialization boundary — per-row pickle over a socket vs Arrow column batches — and why the right answer is often "don't write a UDF at all; use a built-in." Also: how does a Python UDF blind the optimizer and hurt the downstream shuffle?
- "Walk through asyncio's execution model: single thread, cooperative, one event loop. What does `await` actually yield to, and how does the loop know a socket is ready?" — Uber (Python-services style) (Day 50)
  - ↳ Twist: A coroutine calls `time.sleep(5)` or a CPU-bound function. Why does that freeze *every* other coroutine, and what's the fix (`asyncio.to_thread` / `run_in_executor` / `await asyncio.sleep`)? Tie the single-thread model back to the GIL.
- "Read `dis.dis` output for a hot function. Why is `LOAD_FAST` (local) cheaper than `LOAD_GLOBAL`, and what does that imply for a tight loop?" — HFT tooling (Jane Street / Optiver style) (Day 52b)
  - ↳ Twist: A common micro-opt is binding `_local = self.method` before a loop — what bytecode cost does that remove, and why is it usually the wrong thing to reach for before profiling?
- "Which profiler for which question: `timeit`, `cProfile`, `tracemalloc`, and a sampling profiler like `py-spy`? When does `cProfile`'s own overhead mislead you?" — Optiver / Jump Trading (profiling-depth style) (Day 56)
  - ↳ Twist: Why is `cProfile` nearly useless on an asyncio service, and why do you reach for a sampling profiler in production where you can't afford instrumentation overhead?
- "Explain the difference between `requirements.txt`, a lockfile (poetry/uv/pip-tools), and a wheel vs an sdist. What makes a deploy *reproducible*?" — Python-heavy teams (Uber / Databricks-style) (Day 58)
  - ↳ Twist: Why does a plain `pip install -r requirements.txt` still drift between machines, and what do pinned hashes + a resolved lockfile + a prebuilt wheel each guarantee? Where does `uv` speed this up?
- "CPython vs PyPy vs a C-extension: when does each win, and why can't you just always run PyPy?" — HFT research-tooling style (Day 52b)
  - ↳ Twist: PyPy's JIT speeds pure-Python loops but stumbles on the C-extension ABI (NumPy/pandas). Does PyPy remove the GIL? Where do Cython/numba fit as a middle path?
- "Type hints, `mypy`, and `typing.Protocol` — do any of them cost anything at runtime? When does structural typing (`Protocol`) beat an ABC, and where does pydantic actually run validation?" — Python-heavy teams (Day 58)
  - ↳ Twist: Hints are erased for execution (a `dict` in `__annotations__`), so what enforces them? Contrast pydantic v2's Rust core doing real per-field validation with `@runtime_checkable` Protocol's shallow `hasattr` check.
