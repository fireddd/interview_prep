"""
=============================================================================
MODULE 9: Memory Leaks in Python
=============================================================================

GOAL: Understand what constitutes a "memory leak" in a garbage-collected
      language, learn the 10 most common causes, and master detection +
      fixing techniques.

TARGET AUDIENCE: Java developers who understand Java heap dumps and GC roots
                 analysis — now mapping that knowledge to Python.

=============================================================================
TABLE OF CONTENTS
=============================================================================
1.  What Is a Memory Leak in Python?
2.  Cause #1: Circular References with __del__
3.  Cause #2: Unbounded Global/Module Caches
4.  Cause #3: Closures Capturing Large Objects
5.  Cause #4: Forgotten Event Handlers / Callbacks
6.  Cause #5: Mutable Default Arguments
7.  Cause #6: String Concatenation in Loops
8.  Cause #7: Threads Holding References
9.  Cause #8: Exception Tracebacks Holding References
10. Cause #9: C Extension Objects Not Freed
11. Cause #10: Unclosed File Handles / Subprocesses
12. Detecting Memory Leaks
13. Fixing Memory Leaks — Systematic Process
14. Real-World Case Studies
15. Java vs Python Leak Comparison

=============================================================================
1. What Is a Memory Leak in Python?
=============================================================================

In C:  A memory leak is memory that was malloc'd but never free'd.
       The pointer was lost, so the memory can NEVER be reclaimed.

In Java: A memory leak is an object still reachable from a GC root
         (e.g., static field, thread local) but no longer logically needed.
         The GC won't collect it because it's technically "live".

In Python: Same as Java — objects that are REACHABLE (refcount > 0 or
           in a reference cycle found by GC) but no longer NEEDED.

Key insight: Python has both reference counting AND a cycle collector,
so "true" leaks (unreachable, uncollectable memory) are RARE in modern
Python (3.4+).  Most "leaks" are actually objects that grow unboundedly
because the program keeps adding to them without cleanup.

Classic pattern:
    cache = {}
    def handle_request(req):
        cache[req.id] = process(req)  # grows forever!
"""

import sys
import gc
import weakref
import tracemalloc
import functools
import time
import threading
from collections import OrderedDict

"""
=============================================================================
2. Cause #1: Circular References with __del__ (Destructor)
=============================================================================

Before Python 3.4, if two objects had circular references AND either one
defined __del__, the garbage collector could NOT collect them — they were
placed in gc.garbage and leaked forever.

Python 3.4+ (PEP 442) fixed this with "safe object finalization":
the GC can now break cycles even when __del__ is defined.  But it's
still best practice to avoid __del__ when possible.

Java equivalent: Object.finalize() — also deprecated since Java 9 for
similar reasons.  Use try-with-resources / Cleaner instead.
"""


class Node:
    def __init__(self, name):
        self.name = name
        self.partner = None
        self._large_data = bytearray(1_000_000)

    def __del__(self):
        pass


def demo_circular_reference_leak():
    print("=" * 70)
    print("2. Cause #1: Circular References with __del__")
    print("=" * 70)

    gc.collect()
    gc.set_debug(0)

    a = Node("A")
    b = Node("B")
    a.partner = b
    b.partner = a

    a_id, b_id = id(a), id(b)
    print(f"\n  Created nodes A (id={a_id}) and B (id={b_id})")
    print(f"  A.partner → B, B.partner → A (circular!)")
    print(f"  Both have __del__ defined")

    del a
    del b
    print(f"\n  After `del a; del b`:")

    collected = gc.collect()
    print(f"  gc.collect() recovered {collected} objects")
    print(f"  Python 3.4+ CAN collect cycles with __del__ (PEP 442)")

    print(f"\n  FIX: Use weakref to break the cycle:")

    class SafeNode:
        def __init__(self, name):
            self.name = name
            self._partner_ref = None

        @property
        def partner(self):
            if self._partner_ref is not None:
                return self._partner_ref()
            return None

        @partner.setter
        def partner(self, node):
            self._partner_ref = weakref.ref(node) if node else None

    c = SafeNode("C")
    d = SafeNode("D")
    c.partner = d
    d.partner = c
    print(f"  SafeNode uses weakref — cycle is breakable")
    print(f"  c.partner = {c.partner.name if c.partner else None}")
    del d
    print(f"  After del d: c.partner = {c.partner}")
    del c
    print()


"""
=============================================================================
3. Cause #2: Unbounded Global/Module Caches
=============================================================================

The most common Python "leak" in production.  A module-level dict or list
that grows without limit.

Java equivalent: Static HashMap<> without eviction policy.
                 Fix: Guava Cache, Caffeine, or WeakHashMap.
"""


_request_cache = {}


def process_request_leaky(request_id, payload):
    _request_cache[request_id] = {
        "payload": payload,
        "processed_at": time.monotonic(),
        "result": payload.upper(),
    }
    return _request_cache[request_id]["result"]


def demo_unbounded_cache_leak():
    print("=" * 70)
    print("3. Cause #2: Unbounded Global Cache")
    print("=" * 70)

    tracemalloc.start()
    snapshot1 = tracemalloc.take_snapshot()

    for i in range(50_000):
        process_request_leaky(f"req_{i}", f"data_{i}" * 10)

    snapshot2 = tracemalloc.take_snapshot()
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(f"\n  Cache size after 50K requests: {len(_request_cache):,} entries")
    print(f"  Memory: current={current:,} B, peak={peak:,} B")

    diffs = snapshot2.compare_to(snapshot1, "lineno")
    total_growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
    print(f"  Total memory growth: {total_growth:,} B ({total_growth / 1024 / 1024:.1f} MB)")

    _request_cache.clear()

    print(f"\n  FIX #1: functools.lru_cache with maxsize")
    print(f"  FIX #2: OrderedDict with manual eviction")
    print(f"  FIX #3: WeakValueDictionary (if values aren't shared)")
    print()


class BoundedCache:
    def __init__(self, maxsize=1000):
        self._cache = OrderedDict()
        self._maxsize = maxsize

    def get(self, key):
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        return None

    def put(self, key, value):
        if key in self._cache:
            self._cache.move_to_end(key)
        self._cache[key] = value
        while len(self._cache) > self._maxsize:
            self._cache.popitem(last=False)

    def __len__(self):
        return len(self._cache)


def demo_bounded_cache_fix():
    print("  FIX DEMO: BoundedCache (LRU with maxsize)")
    cache = BoundedCache(maxsize=100)
    for i in range(10_000):
        cache.put(f"key_{i}", f"value_{i}")
    print(f"  After 10K puts with maxsize=100: cache has {len(cache)} entries")
    print(f"  Memory is bounded!\n")


"""
=============================================================================
4. Cause #3: Closures Capturing Large Objects
=============================================================================

When a closure (inner function) captures a variable from its enclosing
scope, it holds a reference to that variable for its entire lifetime.

If the captured variable is large (e.g., a DataFrame, a large list),
that memory can't be freed even if the closure only needs a small part.

Java equivalent: Lambda capturing a reference to a large object.
"""


def demo_closure_leak():
    print("=" * 70)
    print("4. Cause #3: Closures Capturing Large Objects")
    print("=" * 70)

    def make_processor_leaky(large_dataset):
        column = [row[0] for row in large_dataset]

        def process():
            return sum(column)

        return process

    def make_processor_fixed(large_dataset):
        column = [row[0] for row in large_dataset]
        del large_dataset

        def process():
            return sum(column)

        return process

    large_data = [[i, i * 2, i * 3, "x" * 1000] for i in range(10_000)]
    data_size = sys.getsizeof(large_data)

    proc_leaky = make_processor_leaky(large_data)
    print(f"\n  Leaky closure: captures `large_dataset` param even after extracting column")
    closure_vars = proc_leaky.__code__.co_freevars
    print(f"  Free variables in closure: {closure_vars}")

    proc_fixed = make_processor_fixed(large_data)
    print(f"\n  Fixed closure: `del large_dataset` inside factory releases the reference")
    print(f"  Only the extracted `column` list is retained")
    print(f"\n  Result (leaky):  {proc_leaky()}")
    print(f"  Result (fixed):  {proc_fixed()}")

    del large_data, proc_leaky, proc_fixed
    print()


"""
=============================================================================
5. Cause #4: Forgotten Event Handlers / Callbacks
=============================================================================

Observer pattern: if you register a callback but never unregister it,
the observed object keeps a strong reference to the observer forever.

Java equivalent: Listener pattern — addActionListener() without
                 removeActionListener().
Fix: weakref, explicit unregister, or context manager.
"""


class EventEmitter:
    def __init__(self):
        self._listeners = []

    def on(self, callback):
        self._listeners.append(callback)

    def emit(self, event):
        for listener in self._listeners:
            listener(event)

    @property
    def listener_count(self):
        return len(self._listeners)


class SafeEventEmitter:
    def __init__(self):
        self._listeners = []

    def on(self, callback):
        self._listeners.append(weakref.ref(callback, self._cleanup))

    def _cleanup(self, ref):
        self._listeners = [r for r in self._listeners if r() is not None]

    def emit(self, event):
        dead = []
        for i, ref in enumerate(self._listeners):
            cb = ref()
            if cb is not None:
                cb(event)
            else:
                dead.append(i)
        for i in reversed(dead):
            del self._listeners[i]

    @property
    def listener_count(self):
        return sum(1 for r in self._listeners if r() is not None)


def demo_forgotten_handlers():
    print("=" * 70)
    print("5. Cause #4: Forgotten Event Handlers")
    print("=" * 70)

    emitter = EventEmitter()
    handlers = []

    for i in range(1000):
        def handler(event, idx=i):
            pass
        emitter.on(handler)
        handlers.append(handler)

    print(f"\n  Registered 1000 handlers")
    print(f"  Listener count: {emitter.listener_count}")

    del handlers
    gc.collect()
    print(f"  After del handlers + gc.collect(): still {emitter.listener_count} listeners!")
    print(f"  → The emitter keeps them alive via strong references")

    print(f"\n  FIX: SafeEventEmitter with weakref callbacks")
    safe = SafeEventEmitter()
    callbacks = []
    for i in range(1000):
        def cb(event, idx=i):
            pass
        safe.on(cb)
        callbacks.append(cb)

    print(f"  Registered 1000 handlers: count={safe.listener_count}")
    del callbacks
    gc.collect()
    safe.emit("test")
    print(f"  After del callbacks: count={safe.listener_count} (auto-cleaned!)")
    print()


"""
=============================================================================
6. Cause #5: Mutable Default Arguments
=============================================================================

One of Python's most notorious gotchas. Default arguments are evaluated
ONCE at function definition time, not at each call.

If the default is mutable (list, dict, set), it's shared across ALL calls.
This can lead to unbounded growth if the function appends to it.

Java has no equivalent — Java evaluates default values (via overloads)
at each call site.
"""


def append_to_leaky(item, target=[]):
    target.append(item)
    return target


def append_to_fixed(item, target=None):
    if target is None:
        target = []
    target.append(item)
    return target


def demo_mutable_default():
    print("=" * 70)
    print("6. Cause #5: Mutable Default Arguments")
    print("=" * 70)

    print(f"\n  Leaky version (shared default list):")
    for i in range(5):
        result = append_to_leaky(i)
        print(f"    Call {i}: {result}")

    print(f"    → The list GROWS across calls! It's the SAME list object.")
    print(f"    id(default) = {id(append_to_leaky.__defaults__[0])}")

    print(f"\n  Fixed version (None sentinel):")
    for i in range(5):
        result = append_to_fixed(i)
        print(f"    Call {i}: {result}")

    print(f"    → Each call gets a FRESH list.\n")


"""
=============================================================================
7. Cause #6: String Concatenation in Loops
=============================================================================

In Python, strings are immutable. `s += chunk` creates a NEW string each
time, copying all previous content. The old string becomes garbage, but
temporarily both old and new coexist in memory.

For N concatenations of average length L, this is O(N² × L) in time and
O(N × L) peak memory.

Java equivalent: String concatenation in a loop (pre-StringBuilder).
Fix: Use ''.join(parts) or io.StringIO.
"""


def demo_string_concat_leak():
    print("=" * 70)
    print("7. Cause #6: String Concatenation in Loops")
    print("=" * 70)

    tracemalloc.start()

    tracemalloc.reset_peak()
    parts = []
    for i in range(50_000):
        parts.append(f"chunk_{i}_")
    result_join = "".join(parts)
    _, peak_join = tracemalloc.get_traced_memory()

    del result_join, parts
    gc.collect()

    tracemalloc.reset_peak()
    result_concat = ""
    for i in range(50_000):
        result_concat += f"chunk_{i}_"
    _, peak_concat = tracemalloc.get_traced_memory()

    del result_concat
    tracemalloc.stop()

    print(f"\n  ''.join() approach:  peak = {peak_join:>12,} B")
    print(f"  s += chunk approach: peak = {peak_concat:>12,} B")
    ratio = peak_concat / peak_join if peak_join else 0
    print(f"  Ratio: concatenation uses {ratio:.1f}x more peak memory")
    print(f"\n  FIX: Always use ''.join(list_of_parts)\n")


"""
=============================================================================
8. Cause #7: Threads Holding References
=============================================================================

Thread objects hold references to their target function and its arguments.
If a thread is long-lived (or leaked), those references stay alive.

Additionally, thread-local storage (threading.local()) persists for the
thread's lifetime.
"""


def demo_thread_leak():
    print("=" * 70)
    print("8. Cause #7: Threads Holding References")
    print("=" * 70)

    large_data = bytearray(5_000_000)

    def worker(data):
        time.sleep(0.01)
        _ = len(data)

    threads = []
    for _ in range(5):
        t = threading.Thread(target=worker, args=(large_data,))
        t.start()
        threads.append(t)

    print(f"\n  Started 5 threads, each holds ref to 5MB bytearray")
    print(f"  Active threads: {threading.active_count()}")

    for t in threads:
        t.join()
    print(f"  After join: Active threads: {threading.active_count()}")

    del threads
    gc.collect()
    print(f"  After cleanup: thread refs released")
    print(f"\n  FIX: Don't pass large objects to threads.")
    print(f"       Use queues or shared memory instead.")
    print(f"       Always join() threads to ensure cleanup.\n")

    del large_data


"""
=============================================================================
9. Cause #8: Exception Tracebacks Holding References
=============================================================================

When Python catches an exception, sys.exc_info() returns
(type, value, traceback). The traceback object holds references to
ALL local variables in EVERY frame of the call stack.

If you store the exception or traceback, those locals stay alive.

Python 3.x: `except SomeError as e:` automatically clears `e` at the
end of the except block. But sys.exc_info() does NOT auto-clear.

Java equivalent: Exception objects hold the stack trace (strings),
but NOT references to local variables. Python is worse here.
"""


def demo_traceback_leak():
    print("=" * 70)
    print("9. Cause #8: Exception Tracebacks Holding References")
    print("=" * 70)

    stored_exceptions = []

    def function_that_fails():
        large_local = bytearray(1_000_000)
        raise ValueError(f"Something went wrong, data size: {len(large_local)}")

    for i in range(10):
        try:
            function_that_fails()
        except ValueError as e:
            stored_exceptions.append(e)

    has_tb = any(e.__traceback__ is not None for e in stored_exceptions)
    print(f"\n  Stored {len(stored_exceptions)} exceptions")
    print(f"  Exceptions have tracebacks: {has_tb}")
    print(f"  Each traceback holds refs to frame locals (including 1MB bytearray!)")

    print(f"\n  FIX #1: Clear the traceback")
    for e in stored_exceptions:
        e.__traceback__ = None
    print(f"  Set e.__traceback__ = None for all stored exceptions")

    print(f"\n  FIX #2: Store only the message, not the exception object")
    error_messages = []
    for i in range(10):
        try:
            function_that_fails()
        except ValueError as e:
            error_messages.append(str(e))
    print(f"  Stored {len(error_messages)} error messages (strings only)")

    print(f"\n  FIX #3: In except block, `e` is auto-cleared in Python 3")
    print(f"  But sys.exc_info() is NOT auto-cleared — use try/finally.\n")

    del stored_exceptions, error_messages


"""
=============================================================================
10. Cause #9: C Extension Objects Not Freed
=============================================================================

C extensions (numpy arrays, database cursors, file-like objects from C
libraries) may allocate memory outside Python's tracked heap.

Python's GC only knows about Python objects. If a C extension doesn't
implement proper deallocation, that memory leaks silently.

No code demo (requires C extensions), but awareness is critical:
  - Always close database connections/cursors
  - numpy: del the array, or use with-statement if available
  - Check the library's docs for cleanup requirements

Java equivalent: JNI native memory leaks — same problem.
"""


"""
=============================================================================
11. Cause #10: Unclosed File Handles / Subprocesses
=============================================================================

File handles, sockets, and subprocesses hold OS resources.  Python's GC
will eventually close them via __del__, but:
  - The timing is unpredictable
  - On some implementations (PyPy), it may never happen
  - OS has limits (ulimit -n, typically 1024 on Linux)

Java equivalent: Resource leaks with Streams — fixed with
                 try-with-resources (AutoCloseable).
Python equivalent: Context managers (with statement).
"""


def demo_file_handle_leak():
    print("=" * 70)
    print("11. Cause #10: Unclosed File Handles")
    print("=" * 70)

    import tempfile
    import os

    tmpdir = tempfile.mkdtemp()
    tmpfile = os.path.join(tmpdir, "test.txt")

    with open(tmpfile, "w") as f:
        f.write("test data\n")

    print(f"\n  BAD: Opening files without closing")
    print(f"    f = open('file.txt')")
    print(f"    data = f.read()  # file handle stays open until GC!")

    print(f"\n  GOOD: Context manager ensures cleanup")
    print(f"    with open('file.txt') as f:")
    print(f"        data = f.read()  # closed at end of block")

    print(f"\n  For subprocesses:")
    print(f"    BAD:  proc = subprocess.Popen(...)")
    print(f"    GOOD: with subprocess.Popen(...) as proc:")
    print(f"              proc.wait()")

    os.unlink(tmpfile)
    os.rmdir(tmpdir)
    print()


"""
=============================================================================
12. Detecting Memory Leaks
=============================================================================

Step-by-step process for finding leaks in Python:

1. OBSERVE: Is RSS growing over time?
   → resource.getrusage() or /proc/self/status in a loop

2. TRACE: Where are allocations happening?
   → tracemalloc.start(); take periodic snapshots

3. COMPARE: What's growing between snapshots?
   → snapshot2.compare_to(snapshot1, "lineno")

4. INSPECT: What objects exist and who references them?
   → gc.get_objects(), gc.get_referrers(obj)

5. ISOLATE: Reproduce in a minimal test case
   → Comment out code until the leak disappears
"""


class LeakDetector:
    def __init__(self, interval_calls=100):
        self._interval = interval_calls
        self._call_count = 0
        self._snapshots = []
        self._started = False

    def start(self):
        tracemalloc.start()
        self._started = True
        self._snapshots = [tracemalloc.take_snapshot()]

    def checkpoint(self, label=""):
        if not self._started:
            return
        self._call_count += 1
        if self._call_count % self._interval == 0:
            snap = tracemalloc.take_snapshot()
            self._snapshots.append((label, snap))

    def report(self, top_n=5):
        if len(self._snapshots) < 2:
            print("  Not enough snapshots for comparison")
            return

        first = self._snapshots[0]
        if isinstance(first, tuple):
            first = first[1]

        last_item = self._snapshots[-1]
        if isinstance(last_item, tuple):
            last_label, last = last_item
        else:
            last_label, last = "final", last_item

        diffs = last.compare_to(first, "lineno")

        print(f"\n  Leak Detector Report ({last_label}):")
        print(f"  {'Location':<50} {'Δ Size':>12} {'Δ Count':>10}")
        print(f"  {'-' * 74}")
        for diff in diffs[:top_n]:
            frame = diff.traceback[0]
            fname = frame.filename.split("/")[-1]
            loc = f"{fname}:{frame.lineno}"
            print(f"  {loc:<50} {diff.size_diff:>+12,} B {diff.count_diff:>+10,}")

    def stop(self):
        if self._started:
            tracemalloc.stop()
            self._started = False


def demo_leak_detection():
    print("=" * 70)
    print("12. Detecting Memory Leaks — gc Module Techniques")
    print("=" * 70)

    gc.collect()

    before_count = len(gc.get_objects())
    print(f"\n  Objects tracked by GC before: {before_count:,}")

    leaked = []
    for i in range(1000):
        leaked.append({"id": i, "data": f"item_{i}" * 10})

    after_count = len(gc.get_objects())
    print(f"  Objects tracked by GC after:  {after_count:,}")
    print(f"  New objects: {after_count - before_count:,}")

    sample = leaked[0]
    referrers = gc.get_referrers(sample)
    print(f"\n  gc.get_referrers(leaked[0]):")
    for ref in referrers[:3]:
        print(f"    type={type(ref).__name__}, id={id(ref)}")

    print(f"\n  Using LeakDetector class:")
    detector = LeakDetector(interval_calls=50)
    detector.start()

    growing_list = []
    for i in range(500):
        growing_list.append(f"entry_{i}" * 50)
        detector.checkpoint(f"iter_{i}")

    detector.report(top_n=5)
    detector.stop()

    del leaked, growing_list
    gc.collect()
    print()


"""
=============================================================================
13. Fixing Memory Leaks — Systematic Process
=============================================================================

1. IDENTIFY: Use tracemalloc to find growing allocations
   - Compare snapshots at regular intervals
   - Look for monotonically increasing allocation sites

2. ISOLATE: Narrow down to specific function/class
   - Binary search: comment out half the code at a time
   - Add tracemalloc checkpoints around suspect code

3. FIX: Apply the appropriate pattern
   ┌──────────────────────────────┬──────────────────────────────────────┐
   │ Cause                        │ Fix                                  │
   ├──────────────────────────────┼──────────────────────────────────────┤
   │ Unbounded cache              │ LRU cache, WeakValueDictionary       │
   │ Circular references          │ weakref, remove __del__              │
   │ Closure captures             │ Extract needed data, del large refs  │
   │ Event handler accumulation   │ weakref callbacks, unregister        │
   │ Mutable default args         │ Use None sentinel                    │
   │ String concatenation         │ ''.join(list)                        │
   │ Stored exceptions            │ Clear __traceback__, store str only  │
   │ Thread references            │ Use queues, join threads             │
   │ File handles                 │ Context managers (with statement)    │
   └──────────────────────────────┴──────────────────────────────────────┘

4. VERIFY: Re-run with profiling to confirm the fix
   - RSS should stabilize (not grow) over time
   - Snapshot diffs should show zero growth
"""


"""
=============================================================================
14. Real-World Case Studies
=============================================================================
"""


def case_study_leaking_cache():
    print("=" * 70)
    print("14a. Case Study: Leaking Request Cache (Web Server)")
    print("=" * 70)

    print("\n  SCENARIO: Web server caches every request result.")
    print("  After hours of traffic, RSS grows from 100MB to 4GB.")

    request_cache = {}

    tracemalloc.start()
    snapshot1 = tracemalloc.take_snapshot()

    for i in range(100_000):
        request_id = f"req_{i}"
        request_cache[request_id] = {
            "status": 200,
            "body": f"Response for request {i}" * 5,
            "headers": {"Content-Type": "text/html"},
        }

    snapshot2 = tracemalloc.take_snapshot()
    diffs = snapshot2.compare_to(snapshot1, "lineno")
    growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
    print(f"\n  Growth after 100K requests: {growth:,} B ({growth / 1024 / 1024:.1f} MB)")

    request_cache.clear()

    @functools.lru_cache(maxsize=1000)
    def get_cached_response(request_id):
        return {
            "status": 200,
            "body": f"Response for {request_id}" * 5,
            "headers": {"Content-Type": "text/html"},
        }

    snapshot3 = tracemalloc.take_snapshot()

    for i in range(100_000):
        get_cached_response(f"req_{i}")

    snapshot4 = tracemalloc.take_snapshot()
    diffs2 = snapshot4.compare_to(snapshot3, "lineno")
    growth2 = sum(d.size_diff for d in diffs2 if d.size_diff > 0)
    print(f"  Growth with LRU(1000): {growth2:,} B ({growth2 / 1024 / 1024:.1f} MB)")
    print(f"  Cache info: {get_cached_response.cache_info()}")

    get_cached_response.cache_clear()
    tracemalloc.stop()
    print()


def case_study_leaking_observer():
    print("=" * 70)
    print("14b. Case Study: Leaking Observer Pattern")
    print("=" * 70)

    print("\n  SCENARIO: Event system where observers register but never unregister.")

    class EventBus:
        def __init__(self):
            self._handlers = {}

        def subscribe(self, event_type, handler):
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            self._handlers[event_type].append(handler)

        def handler_count(self):
            return sum(len(h) for h in self._handlers.values())

    class Widget:
        def __init__(self, name, bus):
            self.name = name
            self._data = bytearray(10_000)
            bus.subscribe("click", self.on_click)
            bus.subscribe("hover", self.on_hover)

        def on_click(self, event):
            pass

        def on_hover(self, event):
            pass

    bus = EventBus()

    for i in range(1000):
        w = Widget(f"widget_{i}", bus)

    gc.collect()
    print(f"\n  Created and 'discarded' 1000 widgets")
    print(f"  Handler count: {bus.handler_count()}")
    print(f"  All 1000 widgets still alive via bus references!")

    print(f"\n  FIX: Weak reference handlers or explicit unsubscribe")

    class SafeEventBus:
        def __init__(self):
            self._handlers = {}

        def subscribe(self, event_type, handler):
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            ref = weakref.WeakMethod(handler)
            self._handlers[event_type].append(ref)

        def handler_count(self):
            total = 0
            for handlers in self._handlers.values():
                total += sum(1 for r in handlers if r() is not None)
            return total

    safe_bus = SafeEventBus()
    widgets = []
    for i in range(1000):
        w = Widget(f"widget_{i}", safe_bus)
        widgets.append(w)

    print(f"  SafeEventBus handlers (widgets alive): {safe_bus.handler_count()}")
    del widgets
    gc.collect()
    print(f"  SafeEventBus handlers (widgets deleted): {safe_bus.handler_count()}")
    print()


def case_study_leak_and_fix():
    print("=" * 70)
    print("14c. Case Study: Complete Leak Detection & Fix Workflow")
    print("=" * 70)

    print("\n  Step 1: OBSERVE — monitor RSS over simulated iterations")

    class LeakyProcessor:
        def __init__(self):
            self._history = []

        def process(self, data):
            result = data.upper()
            self._history.append({"input": data, "output": result})
            return result

    tracemalloc.start()
    processor = LeakyProcessor()

    for iteration in range(5):
        snap_before = tracemalloc.take_snapshot()

        for i in range(10_000):
            processor.process(f"record_{iteration}_{i}" * 5)

        snap_after = tracemalloc.take_snapshot()
        diffs = snap_after.compare_to(snap_before, "lineno")
        growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
        print(f"  Iteration {iteration}: growth={growth:>10,} B, history_size={len(processor._history):,}")

    print(f"\n  Step 2: IDENTIFY — history list grows without bound")
    print(f"  Step 3: FIX — add maxsize to history")

    class FixedProcessor:
        def __init__(self, max_history=1000):
            self._history = []
            self._max_history = max_history

        def process(self, data):
            result = data.upper()
            self._history.append({"input": data, "output": result})
            if len(self._history) > self._max_history:
                self._history = self._history[-self._max_history:]
            return result

    fixed = FixedProcessor(max_history=1000)
    for iteration in range(5):
        snap_before = tracemalloc.take_snapshot()
        for i in range(10_000):
            fixed.process(f"record_{iteration}_{i}" * 5)
        snap_after = tracemalloc.take_snapshot()
        diffs = snap_after.compare_to(snap_before, "lineno")
        growth = sum(d.size_diff for d in diffs if d.size_diff > 0)
        print(f"  Fixed iteration {iteration}: growth={growth:>10,} B, history_size={len(fixed._history):,}")

    print(f"\n  Step 4: VERIFY — growth is bounded, history capped at 1000")
    tracemalloc.stop()
    print()


"""
=============================================================================
15. Java vs Python Memory Leak Comparison
=============================================================================

┌───────────────────────┬───────────────────────────┬─────────────────────────┐
│ Aspect                │ Java                      │ Python                  │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Primary GC            │ Tracing (mark-sweep,      │ Reference counting +    │
│                       │ G1, ZGC, etc.)            │ generational cycle GC   │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Common leak cause     │ Static collections,       │ Module-level caches,    │
│                       │ ClassLoader leaks,        │ closures, circular refs │
│                       │ ThreadLocal leaks         │ with finalizers         │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Detection tool        │ jmap + MAT, JFR,          │ tracemalloc,            │
│                       │ VisualVM                  │ gc.get_referrers()      │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Heap dump             │ Binary format, analyzed    │ tracemalloc snapshots   │
│                       │ with MAT/VisualVM         │ (line-level detail)     │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Finalization issue    │ finalize() can resurrect  │ __del__ + cycles were   │
│                       │ objects (deprecated J9)   │ uncollectable pre-3.4   │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Weak references       │ WeakReference,            │ weakref.ref(),          │
│                       │ SoftReference,            │ WeakValueDictionary,    │
│                       │ WeakHashMap               │ WeakSet, finalize()     │
├───────────────────────┼───────────────────────────┼─────────────────────────┤
│ Resource cleanup      │ try-with-resources        │ with statement          │
│                       │ (AutoCloseable)           │ (context manager)       │
└───────────────────────┴───────────────────────────┴─────────────────────────┘
"""


if __name__ == "__main__":
    demo_circular_reference_leak()
    demo_unbounded_cache_leak()
    demo_bounded_cache_fix()
    demo_closure_leak()
    demo_forgotten_handlers()
    demo_mutable_default()
    demo_string_concat_leak()
    demo_thread_leak()
    demo_traceback_leak()
    demo_file_handle_leak()
    demo_leak_detection()
    case_study_leaking_cache()
    case_study_leaking_observer()
    case_study_leak_and_fix()

    print("=" * 70)
    print("Module 9 Complete — You can now find and fix Python memory leaks!")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: tracemalloc — the go-to tool for locating leak sources via
#   snapshot diffs —
#   https://docs.python.org/3/library/tracemalloc.html
# - Python docs: gc.garbage — where uncollectable cycles (often __del__-
#   related) are parked —
#   https://docs.python.org/3/library/gc.html#gc.garbage
# - Python docs: object.__del__ — why finalizers on cyclic objects can
#   strand memory —
#   https://docs.python.org/3/reference/datamodel.html#object.__del__
# =============================================================================
