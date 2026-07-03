"""
Phase 7 Capstone: A Memory Investigation Harness
================================================
A single, self-contained script that MEASURES and REPORTS four core CPython
memory behaviors an engineer must be able to diagnose in production. Every
claim below is demonstrated with live numbers from your interpreter — nothing
is asserted from a table.

Covers (stdlib only: sys, gc, weakref, tracemalloc):
  (a) A reference cycle that reference counting cannot free, reclaimed by the
      cycle collector — shown via gc.collect() and gc.get_count() deltas.
  (b) __slots__ vs __dict__ per-instance footprint via sys.getsizeof over a
      large population.
  (c) A weakref cache whose values disappear the moment their last strong
      reference dies.
  (d) A deliberate leak (an unbounded module-global cache) measured with
      tracemalloc, and the bounded-LRU fix that stops the growth.

HFT relevance: a strategy process that must run for a full trading session
cannot afford RSS that climbs all day. The skills here — reading refcounts,
forcing a collection at a safe point, shrinking per-object overhead with
__slots__, and diffing tracemalloc snapshots to localize a leak — are the
exact toolkit for keeping a long-lived Python service flat.

DETERMINISM NOTE: absolute byte counts vary by platform, Python build, and
pymalloc state. This harness therefore asserts only on RELATIVE facts
(slots < dict, leaky_growth > bounded_growth, object collected / not
collected). It prints the raw numbers for insight but never depends on them.

Usage:
    python capstone_memory_investigation.py

Dependencies: Python stdlib only (sys, gc, weakref, tracemalloc, collections).
"""
import sys
import gc
import weakref
import tracemalloc
from collections import OrderedDict


# ---------------------------------------------------------------------------
# (a) A reference cycle collected by the cycle GC.
# ---------------------------------------------------------------------------

class _CycleNode:
    """A container object that can hold a reference to another node.

    Container objects (those with a __dict__) are exactly what the cycle
    collector tracks — atoms like int/str never form cycles.
    """

    def __init__(self, name):
        self.name = name
        self.partner = None


def demo_reference_cycle():
    print("=" * 70)
    print("(a) REFERENCE CYCLE — refcounting leaks it, the cycle GC frees it")
    print("=" * 70)

    # Start from a clean slate so get_count() deltas are meaningful.
    gc.collect()
    gc.disable()  # turn OFF the cycle collector so we can prove refcounting alone fails

    a = _CycleNode("A")
    b = _CycleNode("B")
    a.partner = b
    b.partner = a  # A <-> B: each holds a strong ref to the other

    weak_a = weakref.ref(a)
    weak_b = weakref.ref(b)

    print(f"  built cycle A <-> B; both tracked by gc? "
          f"{gc.is_tracked(a) and gc.is_tracked(b)}")

    count_before = gc.get_count()
    del a, b  # drop the ONLY external references
    print(f"  after 'del a, b' (GC disabled):")
    print(f"    A still alive? {weak_a() is not None}   "
          f"B still alive? {weak_b() is not None}   <- leaked by refcounting")
    print(f"    gc.get_count() = {count_before} (tracked objects still pending)")

    gc.enable()
    freed = gc.collect()  # cycle detector runs trial deletion, breaks the cycle
    count_after = gc.get_count()
    print(f"\n  gc.collect() reclaimed {freed} objects")
    print(f"    A still alive? {weak_a() is not None}   "
          f"B still alive? {weak_b() is not None}   <- freed by cycle GC")
    print(f"    gc.get_count(): before={count_before} -> after={count_after} "
          f"(gen-0 count dropped after the sweep)")

    assert weak_a() is None and weak_b() is None, "cycle should be collected"
    assert freed >= 2, "collector should report freeing the two nodes"
    print("  OK: cycle collected.\n")


# ---------------------------------------------------------------------------
# (b) __slots__ vs __dict__ footprint.
# ---------------------------------------------------------------------------

class PointDict:
    """Ordinary class — each instance carries a per-instance __dict__."""

    def __init__(self, x, y):
        self.x = x
        self.y = y


class PointSlots:
    """__slots__ replaces the per-instance dict with fixed slot descriptors,
    saving the dict overhead on every single instance."""

    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y


def _instance_footprint(obj):
    """Approximate per-instance footprint: the object header plus, for a
    __dict__-based class, the size of that instance dict."""
    size = sys.getsizeof(obj)
    inst_dict = getattr(obj, "__dict__", None)
    if inst_dict is not None:
        size += sys.getsizeof(inst_dict)
    return size


def demo_slots_vs_dict():
    print("=" * 70)
    print("(b) __slots__ vs __dict__ — per-instance footprint over large N")
    print("=" * 70)

    n = 100_000
    dict_footprint = _instance_footprint(PointDict(1, 2))
    slots_footprint = _instance_footprint(PointSlots(1, 2))

    # Also measure aggregate live memory to confirm the per-instance delta
    # scales — tracemalloc gives a build-independent relative comparison.
    tracemalloc.start()
    tracemalloc.reset_peak()
    dict_objs = [PointDict(i, i) for i in range(n)]
    dict_current, _ = tracemalloc.get_traced_memory()
    del dict_objs
    gc.collect()

    tracemalloc.reset_peak()
    slots_objs = [PointSlots(i, i) for i in range(n)]
    slots_current, _ = tracemalloc.get_traced_memory()
    del slots_objs
    gc.collect()
    tracemalloc.stop()

    print(f"  single-instance footprint (header + any __dict__):")
    print(f"    PointDict : {dict_footprint:>6,} B")
    print(f"    PointSlots: {slots_footprint:>6,} B")
    print(f"  aggregate live bytes for N={n:,} instances (tracemalloc):")
    print(f"    PointDict : {dict_current:>12,} B")
    print(f"    PointSlots: {slots_current:>12,} B")
    saved_pct = (1 - slots_current / dict_current) * 100 if dict_current else 0
    print(f"    __slots__ saved ~{saved_pct:.0f}% of live memory")

    assert slots_footprint < dict_footprint, "slots instance should be smaller"
    assert slots_current < dict_current, "slots population should use less memory"
    print("  OK: __slots__ is strictly smaller.\n")


# ---------------------------------------------------------------------------
# (c) A weakref cache whose values get collected.
# ---------------------------------------------------------------------------

class Snapshot:
    """A stand-in for an expensive, cacheable value (e.g. a risk snapshot)."""

    def __init__(self, tag):
        self.tag = tag


def demo_weakref_cache():
    print("=" * 70)
    print("(c) WEAKREF CACHE — entries vanish when the last strong ref dies")
    print("=" * 70)

    cache = weakref.WeakValueDictionary()

    strong = Snapshot("live")     # we hold a strong reference to this one
    cache["live"] = strong
    cache["temp"] = Snapshot("temp")  # no other reference: eligible immediately

    gc.collect()
    print(f"  cache size right after insert: {len(cache)} "
          f"(the unreferenced 'temp' may already be gone)")
    print(f"  cache['live'] present? {'live' in cache}  "
          f"(kept alive by our strong ref)")

    del strong
    gc.collect()
    print(f"  after dropping the strong ref to 'live' + gc.collect():")
    print(f"    'live' still cached? {'live' in cache}   <- collected, cache auto-pruned")
    print(f"    final cache size: {len(cache)}")

    assert "live" not in cache, "value should drop out once unreferenced"
    print("  OK: weakref cache does not keep values alive.\n")


# ---------------------------------------------------------------------------
# (d) A deliberate leak and its fix, measured with tracemalloc.
# ---------------------------------------------------------------------------

# The classic Python "leak": a module-global dict that only ever grows.
_UNBOUNDED_CACHE = {}


def _handle_request_leaky(request_id, payload):
    """Every distinct request_id adds an entry that is never evicted."""
    _UNBOUNDED_CACHE[request_id] = {"payload": payload, "result": payload.upper()}
    return _UNBOUNDED_CACHE[request_id]["result"]


class BoundedLRU:
    """The fix: an LRU dict capped at maxsize, so memory plateaus."""

    def __init__(self, maxsize=1000):
        self._data = OrderedDict()
        self._maxsize = maxsize

    def handle(self, request_id, payload):
        if request_id in self._data:
            self._data.move_to_end(request_id)
        self._data[request_id] = {"payload": payload, "result": payload.upper()}
        while len(self._data) > self._maxsize:
            self._data.popitem(last=False)
        return self._data[request_id]["result"]

    def __len__(self):
        return len(self._data)


def _measure_growth(run_workload):
    """Run a workload between two tracemalloc snapshots; return bytes grown."""
    tracemalloc.start()
    before = tracemalloc.take_snapshot()
    run_workload()
    after = tracemalloc.take_snapshot()
    tracemalloc.stop()
    diffs = after.compare_to(before, "lineno")
    return sum(d.size_diff for d in diffs if d.size_diff > 0)


def demo_leak_and_fix():
    print("=" * 70)
    print("(d) DELIBERATE LEAK vs FIX — measured with tracemalloc snapshots")
    print("=" * 70)

    n = 40_000

    def leaky_workload():
        for i in range(n):
            _handle_request_leaky(f"req_{i}", f"data_{i}")

    def bounded_workload():
        cache = BoundedLRU(maxsize=1000)
        for i in range(n):
            cache.handle(f"req_{i}", f"data_{i}")
        # Prevent the optimizer/GC from discarding early; report the cap.
        bounded_workload.final_size = len(cache)

    leaky_growth = _measure_growth(leaky_workload)
    print(f"  LEAKY unbounded cache after {n:,} requests:")
    print(f"    entries retained: {len(_UNBOUNDED_CACHE):,}")
    print(f"    memory grown:     {leaky_growth:,} B "
          f"({leaky_growth / 1024 / 1024:.1f} MB)")

    _UNBOUNDED_CACHE.clear()  # release the leaked memory before the fix run
    gc.collect()

    bounded_growth = _measure_growth(bounded_workload)
    print(f"\n  BOUNDED LRU (maxsize=1000) after {n:,} requests:")
    print(f"    entries retained: {bounded_workload.final_size:,} (capped)")
    print(f"    memory grown:     {bounded_growth:,} B "
          f"({bounded_growth / 1024 / 1024:.2f} MB)")

    print(f"\n  before/after: the leak grew ~{leaky_growth / max(bounded_growth, 1):.0f}x "
          f"more memory than the bounded fix.")

    assert leaky_growth > bounded_growth, "unbounded cache should grow more"
    assert bounded_workload.final_size <= 1000, "bounded cache must respect maxsize"
    print("  OK: the fix keeps memory bounded.\n")


# ---------------------------------------------------------------------------
# Orchestration.
# ---------------------------------------------------------------------------

def main():
    print("\n" + "#" * 70)
    print("# Phase 7 Capstone: Memory Investigation Harness")
    print("#" * 70 + "\n")

    demo_reference_cycle()
    demo_slots_vs_dict()
    demo_weakref_cache()
    demo_leak_and_fix()

    print("=" * 70)
    print("REPORT — all four investigations completed and self-verified.")
    print("  (a) cycle: refcounting leaked it, gc.collect() reclaimed it.")
    print("  (b) slots: fixed slots beat per-instance __dict__ on footprint.")
    print("  (c) weakref: cached values died with their last strong ref.")
    print("  (d) leak: unbounded global grew unbounded; bounded LRU stayed flat.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
