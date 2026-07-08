"""
Module 6 — Weak References in Python
======================================

Target audience: Java developers learning Python internals for interviews.

WHAT IS A WEAK REFERENCE?
    A normal (strong) reference increments the reference count of an object,
    keeping it alive. A *weak reference* points to an object WITHOUT increasing
    its reference count. If the only remaining references to an object are weak,
    the garbage collector is free to reclaim it.

    Java parallel: java.lang.ref.WeakReference<T>

WHY DO WEAK REFERENCES EXIST?
    1. Breaking circular references — two objects reference each other; making
       one side weak lets the cycle be collected by normal refcounting.
    2. Caches — you want to cache an object while it's in use elsewhere, but
       NOT prevent it from being collected when nobody else needs it.
    3. Observer pattern — observers register themselves, but if an observer is
       deleted elsewhere, you don't want the subject to keep it alive.

PYTHON'S weakref MODULE — FULL API
    weakref.ref(obj, callback=None)
    weakref.proxy(obj, callback=None)
    weakref.WeakValueDictionary()
    weakref.WeakKeyDictionary()
    weakref.WeakSet()
    weakref.finalize(obj, func, *args, **kwargs)

WHICH OBJECTS SUPPORT WEAK REFERENCES?
    YES: class instances, functions, methods, generators, sets, frozensets,
         files, type objects, bound methods
    NO : int, str, tuple, list, dict, None, bool, bytes
         (most built-in immutable types & some mutable built-ins)
    To make a built-in subclass weakly referenceable, just subclass it:
        class WeakableList(list): pass   # gets __weakref__ slot automatically

JAVA COMPARISON
    Java                          Python
    ─────────────────────────     ─────────────────────────
    WeakReference<T>              weakref.ref(obj)
    SoftReference<T>              NO EQUIVALENT (Python has no "clear before OOM")
    PhantomReference<T>           weakref.finalize(obj, func) (closest match)
    WeakHashMap<K, V>             weakref.WeakValueDictionary / WeakKeyDictionary
    ReferenceQueue                callback parameter on weakref.ref / finalize

    Key difference: Java's SoftReference keeps the object alive until the JVM
    is about to run out of memory. Python has no such concept — weak references
    are always eligible for collection as soon as there are no strong refs.
"""

import weakref
import gc
import sys


# =============================================================================
# 1. weakref.ref — Creating a Weak Reference
# =============================================================================

class Sensor:
    def __init__(self, name: str, value: float):
        self.name = name
        self.value = value

    def __repr__(self):
        return f"Sensor({self.name!r}, {self.value})"


def demo_weakref_ref():
    """
    weakref.ref(obj) returns a callable weak-reference object.
    Call it with wr() to get the referent, or None if dead.

    IMPORTANT: The weak reference itself is a small object on the heap.
    It does NOT prevent the referent from being garbage collected.

    Java equivalent:
        WeakReference<Sensor> wr = new WeakReference<>(sensor);
        Sensor s = wr.get();          // returns null if collected
    Python:
        wr = weakref.ref(sensor)
        s = wr()                      // returns None if collected
    """
    print("=" * 70)
    print("1. weakref.ref — Basic Weak Reference")
    print("=" * 70)

    sensor = Sensor("temperature", 23.5)
    print(f"  Strong ref count: {sys.getrefcount(sensor) - 1}")

    wr = weakref.ref(sensor)
    print(f"  After weakref.ref, ref count: {sys.getrefcount(sensor) - 1}")
    print(f"  wr() returns: {wr()}")
    print(f"  wr() is sensor: {wr() is sensor}")

    del sensor
    gc.collect()
    print(f"  After del + gc.collect, wr() returns: {wr()}")
    print()


# =============================================================================
# 2. weakref.ref with callback
# =============================================================================

def demo_weakref_callback():
    """
    weakref.ref(obj, callback) — the callback is invoked when the object
    is about to be finalized. The callback receives the weak reference
    object (NOT the dead object — it's already gone).

    Use case: cleaning up external resources, removing entries from
    registries, logging lifecycle events.

    Java equivalent: ReferenceQueue — you poll a queue after GC.
    Python callback is more immediate (called during finalization).
    """
    print("=" * 70)
    print("2. weakref.ref with Callback")
    print("=" * 70)

    def on_finalize(ref):
        print(f"    Callback fired! Object referred to by {ref} has been collected.")

    sensor = Sensor("pressure", 101.3)
    wr = weakref.ref(sensor, on_finalize)
    print(f"  Created weakref with callback: {wr}")
    print(f"  wr() alive: {wr()}")

    print("  Deleting strong reference...")
    del sensor
    gc.collect()
    print(f"  wr() after collection: {wr()}")
    print()


# =============================================================================
# 3. weakref.proxy — Transparent Proxy
# =============================================================================

def demo_weakref_proxy():
    """
    weakref.proxy(obj) returns a proxy that forwards all attribute access
    to the real object. You use it like the real object (no calling needed).
    If the object is dead, ANY access raises ReferenceError.

    Difference from weakref.ref:
        wr = weakref.ref(obj)  →  must call wr() to get the object
        px = weakref.proxy(obj) →  use px.attr directly

    Caution: proxies are harder to debug because they look like the real
    object but can explode with ReferenceError at any time.
    """
    print("=" * 70)
    print("3. weakref.proxy — Transparent Proxy")
    print("=" * 70)

    sensor = Sensor("humidity", 65.0)
    proxy = weakref.proxy(sensor)

    print(f"  proxy.name: {proxy.name}")
    print(f"  proxy.value: {proxy.value}")
    print(f"  type(proxy): {type(proxy)}")

    del sensor
    gc.collect()

    try:
        _ = proxy.name
    except ReferenceError as e:
        print(f"  After del, accessing proxy raises: {type(e).__name__}: {e}")
    print()


# =============================================================================
# 4. weakref.WeakValueDictionary — Cache Pattern
# =============================================================================

class ExpensiveObject:
    _creation_count = 0

    def __init__(self, key: str):
        ExpensiveObject._creation_count += 1
        self.key = key
        self.data = list(range(100))

    def __repr__(self):
        return f"ExpensiveObject({self.key!r})"


def demo_weak_value_dict():
    """
    WeakValueDictionary: keys are strong, values are weak references.
    When the VALUE is garbage collected, the entry is automatically removed.

    USE CASE — Object cache / Flyweight pattern:
        You cache expensive objects by their key. As long as someone else
        holds a strong reference, the cache hit works. When the last strong
        reference is deleted, the entry evicts itself — no manual cleanup.

    Java equivalent: WeakHashMap (but note: Java's WeakHashMap has WEAK KEYS,
    while Python's WeakValueDictionary has weak VALUES. For weak keys in
    Python, use WeakKeyDictionary.)
    """
    print("=" * 70)
    print("4. WeakValueDictionary — Automatic Cache Eviction")
    print("=" * 70)

    cache = weakref.WeakValueDictionary()

    obj_a = ExpensiveObject("alpha")
    obj_b = ExpensiveObject("beta")
    obj_c = ExpensiveObject("gamma")

    cache["alpha"] = obj_a
    cache["beta"] = obj_b
    cache["gamma"] = obj_c

    print(f"  Cache keys: {list(cache.keys())}")
    print(f"  cache['alpha']: {cache['alpha']}")

    del obj_b
    gc.collect()
    print(f"  After del obj_b: keys = {list(cache.keys())}")

    del obj_a, obj_c
    gc.collect()
    print(f"  After del obj_a, obj_c: keys = {list(cache.keys())}")
    print()


# =============================================================================
# 5. weakref.WeakSet — Observer Pattern
# =============================================================================

class EventEmitter:
    def __init__(self):
        self._observers = weakref.WeakSet()

    def register(self, observer):
        self._observers.add(observer)

    def notify(self, event: str):
        for obs in list(self._observers):
            obs.on_event(event)

    @property
    def observer_count(self):
        return len(self._observers)


class Observer:
    def __init__(self, name: str):
        self.name = name
        self.events = []

    def on_event(self, event: str):
        self.events.append(event)
        print(f"    {self.name} received: {event}")


def demo_weak_set():
    """
    WeakSet: elements are weak references. When an element is collected,
    it is automatically removed from the set.

    USE CASE — Observer / Listener pattern:
        Subjects hold observers in a WeakSet. If an observer object goes
        out of scope and is collected, it disappears from the set automatically.
        No "unregister" call needed — no memory leak from forgotten listeners.

    Java parallel: You'd manually use a Set<WeakReference<Observer>> or
    a CopyOnWriteArrayList that you periodically clean up.
    """
    print("=" * 70)
    print("5. WeakSet — Observer Pattern")
    print("=" * 70)

    emitter = EventEmitter()

    obs_a = Observer("Alice")
    obs_b = Observer("Bob")
    obs_c = Observer("Charlie")

    emitter.register(obs_a)
    emitter.register(obs_b)
    emitter.register(obs_c)

    print(f"  Observers registered: {emitter.observer_count}")
    emitter.notify("user_login")

    del obs_b
    gc.collect()
    print(f"  After del obs_b, observers: {emitter.observer_count}")
    emitter.notify("user_logout")
    print()


# =============================================================================
# 6. weakref.WeakKeyDictionary — Metadata Attachment
# =============================================================================

def demo_weak_key_dict():
    """
    WeakKeyDictionary: KEYS are weak references, values are strong.
    When the KEY object is collected, the entire entry is removed.

    USE CASE — Attaching metadata to objects without preventing GC:
        You want to store extra info about objects (logging, tracing, etc.)
        but you don't want your metadata dictionary to keep objects alive.

    Java equivalent: WeakHashMap<K, V> — keys are weak references.
    This is the closest Java analog to Python's WeakKeyDictionary.
    """
    print("=" * 70)
    print("6. WeakKeyDictionary — Attach Metadata Without Preventing GC")
    print("=" * 70)

    metadata = weakref.WeakKeyDictionary()

    s1 = Sensor("temp", 22.0)
    s2 = Sensor("wind", 5.5)

    metadata[s1] = {"created_at": "2025-01-01", "owner": "team_a"}
    metadata[s2] = {"created_at": "2025-06-15", "owner": "team_b"}

    print(f"  Metadata entries: {len(metadata)}")
    print(f"  metadata[s1]: {metadata[s1]}")

    del s1
    gc.collect()
    print(f"  After del s1, entries: {len(metadata)}")
    print(f"  Remaining keys: {[repr(k) for k in metadata]}")
    print()


# =============================================================================
# 7. Which Objects Support Weak References
# =============================================================================

def demo_weakref_support():
    """
    Not all Python objects support weak references. The object's type must
    have a __weakref__ slot.

    SUPPORTS weakref: class instances, functions, bound methods, generators,
                      sets, frozensets, type objects, modules, files
    DOES NOT support: int, str, tuple, list, dict, None, bool, bytes,
                      bytearray, range, slice

    To make a built-in subclass support weakrefs, just subclass it.
    The subclass automatically gets a __weakref__ descriptor.
    """
    print("=" * 70)
    print("7. Which Objects Support Weak References?")
    print("=" * 70)

    test_cases = [
        ("class instance", Sensor("test", 0)),
        ("function", lambda: None),
        ("set", set()),
        ("frozenset", frozenset()),
    ]

    for label, obj in test_cases:
        try:
            wr = weakref.ref(obj)
            print(f"  {label:25s} → weakref OK")
        except TypeError as e:
            print(f"  {label:25s} → {e}")

    cannot_weakref = [
        ("int", 42),
        ("str", "hello"),
        ("tuple", (1, 2, 3)),
        ("list", [1, 2, 3]),
        ("dict", {"a": 1}),
        ("NoneType", None),
        ("bool", True),
    ]

    for label, obj in cannot_weakref:
        try:
            wr = weakref.ref(obj)
            print(f"  {label:25s} → weakref OK (unexpected!)")
        except TypeError as e:
            print(f"  {label:25s} → TypeError: {e}")

    class WeakableList(list):
        pass

    wl = WeakableList([1, 2, 3])
    wr = weakref.ref(wl)
    print(f"\n  WeakableList (subclass of list): weakref OK → {wr()}")
    print()


# =============================================================================
# 8. weakref.finalize — Modern Alternative to __del__
# =============================================================================

class ManagedResource:
    def __init__(self, name: str):
        self.name = name

    def __repr__(self):
        return f"ManagedResource({self.name!r})"


def demo_finalize():
    """
    weakref.finalize(obj, func, *args, **kwargs)
        Registers a cleanup function to be called when obj is garbage collected.

    WHY USE finalize INSTEAD OF __del__?
        1. __del__ is NOT guaranteed to be called (especially in cycles).
        2. __del__ can resurrect the object if it stores 'self' somewhere.
        3. __del__ ordering is undefined for objects in reference cycles.
        4. finalize is GUARANTEED to run, even for cyclic objects.
        5. finalize can be explicitly cancelled with .detach().

    Java parallel: PhantomReference + ReferenceQueue + Cleaner (Java 9+).
    Python's finalize is simpler — you just register a callable.

    The finalize object itself holds a strong reference to `func` and `args`,
    but only a WEAK reference to `obj`. So finalize doesn't prevent collection.
    """
    print("=" * 70)
    print("8. weakref.finalize — Modern Cleanup")
    print("=" * 70)

    def cleanup(resource_name):
        print(f"    Cleanup called for: {resource_name}")

    res = ManagedResource("database_connection")
    fin = weakref.finalize(res, cleanup, res.name)

    print(f"  finalize alive: {fin.alive}")
    print(f"  Deleting resource...")
    del res
    gc.collect()
    print(f"  finalize alive after del: {fin.alive}")

    print("\n  --- finalize.detach() example ---")
    res2 = ManagedResource("file_handle")
    fin2 = weakref.finalize(res2, cleanup, res2.name)
    print(f"  finalize2 alive: {fin2.alive}")

    detached = fin2.detach()
    print(f"  After detach, alive: {fin2.alive}")
    print(f"  Detach returned: (obj, func, args, kwargs) = types: "
          f"{type(detached[0]).__name__}, {type(detached[1]).__name__}")

    del res2
    gc.collect()
    print(f"  After del res2 (detached), no cleanup fired!")
    print()


# =============================================================================
# 9. Practical Pattern: Cache with Automatic Eviction
# =============================================================================

class ImageLoader:
    def __init__(self):
        self._cache = weakref.WeakValueDictionary()
        self._load_count = 0

    def load(self, path: str):
        img = self._cache.get(path)
        if img is not None:
            print(f"    Cache HIT for {path}")
            return img
        print(f"    Cache MISS for {path} — loading...")
        self._load_count += 1
        img = type("Image", (), {"path": path, "pixels": bytearray(1024)})()
        self._cache[path] = img
        return img

    @property
    def cache_size(self):
        return len(self._cache)


def demo_cache_pattern():
    """
    Pattern: Use WeakValueDictionary as a cache that auto-evicts entries
    when no one else references the cached objects.

    This avoids the common memory leak where a growing cache holds objects
    forever. In Java you'd use WeakHashMap or Guava's CacheBuilder with
    weakValues().
    """
    print("=" * 70)
    print("9. Cache with Automatic Eviction (WeakValueDictionary)")
    print("=" * 70)

    loader = ImageLoader()

    img1 = loader.load("/img/hero.png")
    img2 = loader.load("/img/logo.png")
    _ = loader.load("/img/hero.png")
    print(f"  Cache size: {loader.cache_size}, total loads: {loader._load_count}")

    del img1
    gc.collect()
    print(f"  After del img1, cache size: {loader.cache_size}")

    _ = loader.load("/img/hero.png")
    print(f"  After re-loading hero.png, total loads: {loader._load_count}")
    print()


# =============================================================================
# 10. Practical Pattern: Parent-Child Without Memory Leaks
# =============================================================================

class TreeNode:
    def __init__(self, name: str, parent=None):
        self.name = name
        self.children = []
        self._parent_ref = weakref.ref(parent) if parent is not None else None
        if parent is not None:
            parent.children.append(self)

    @property
    def parent(self):
        if self._parent_ref is None:
            return None
        return self._parent_ref()

    def __repr__(self):
        parent_name = self.parent.name if self.parent else "None"
        return f"TreeNode({self.name!r}, parent={parent_name})"


def demo_parent_child():
    """
    Pattern: Bidirectional parent-child references.
        - Parent → Child: strong reference (parent owns children).
        - Child → Parent: WEAK reference (child does not keep parent alive).

    Without weak references, deleting the root wouldn't free the tree because
    children hold strong references back to the parent, creating a cycle.
    With a weak back-reference, deleting the root breaks all strong refs,
    and the entire tree can be collected by normal refcounting.

    In Java, this pattern is less critical because the JVM's tracing GC
    handles cycles natively. But in Python (CPython), cycles require the
    cyclic GC which runs periodically — weak refs let them be collected
    immediately via refcounting.
    """
    print("=" * 70)
    print("10. Parent-Child Bidirectional References (No Leak)")
    print("=" * 70)

    root = TreeNode("root")
    child_a = TreeNode("A", parent=root)
    child_b = TreeNode("B", parent=root)
    grandchild = TreeNode("A1", parent=child_a)

    print(f"  root: {root}")
    print(f"  child_a: {child_a}")
    print(f"  grandchild: {grandchild}")
    print(f"  grandchild.parent: {grandchild.parent}")

    wr_root = weakref.ref(root)
    del root, child_a, child_b, grandchild
    gc.collect()
    print(f"  After deleting all local vars, root alive? {wr_root() is not None}")
    print()


# =============================================================================
# 11. Memory Leak Prevention — Before and After
# =============================================================================

class LeakyCache:
    """BAD: Strong-reference cache that never releases objects."""

    def __init__(self):
        self._store = {}

    def put(self, key, value):
        self._store[key] = value

    def get(self, key):
        return self._store.get(key)

    @property
    def size(self):
        return len(self._store)


class SafeCache:
    """GOOD: Weak-reference cache that auto-evicts."""

    def __init__(self):
        self._store = weakref.WeakValueDictionary()

    def put(self, key, value):
        self._store[key] = value

    def get(self, key):
        return self._store.get(key)

    @property
    def size(self):
        return len(self._store)


def demo_leak_prevention():
    """
    Compare a leaky cache (strong refs) vs a safe cache (weak refs).
    The leaky cache keeps every object alive forever.
    The safe cache lets objects be collected when unreferenced elsewhere.
    """
    print("=" * 70)
    print("11. Memory Leak Prevention: Leaky vs Safe Cache")
    print("=" * 70)

    leaky = LeakyCache()
    safe = SafeCache()

    leaky_objects = []
    safe_objects = []
    for i in range(5):
        lo = Sensor(f"leaky_{i}", float(i))
        so = Sensor(f"safe_{i}", float(i))
        leaky.put(f"key_{i}", lo)
        safe.put(f"key_{i}", so)
        leaky_objects.append(lo)
        safe_objects.append(so)
    del lo, so

    print(f"  Leaky cache size: {leaky.size}")
    print(f"  Safe cache size: {safe.size}")

    del leaky_objects[:]
    del safe_objects[:]
    gc.collect()

    print(f"  After clearing all external refs:")
    print(f"    Leaky cache size: {leaky.size}  (objects stuck — strong refs in cache!)")
    print(f"    Safe cache size: {safe.size}   (objects freed — weak refs expired!)")
    print()


# =============================================================================
# MAIN — Run All Demos
# =============================================================================

if __name__ == "__main__":
    print()
    print("╔" + "═" * 68 + "╗")
    print("║  Module 6 — Weak References in Python                             ║")
    print("╚" + "═" * 68 + "╝")
    print()

    demo_weakref_ref()
    demo_weakref_callback()
    demo_weakref_proxy()
    demo_weak_value_dict()
    demo_weak_set()
    demo_weak_key_dict()
    demo_weakref_support()
    demo_finalize()
    demo_cache_pattern()
    demo_parent_child()
    demo_leak_prevention()

    print("=" * 70)
    print("Module 6 complete. All demos executed successfully.")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: weakref module — the full weakref API — ref, proxy,
#   callbacks, and lifetimes —
#   https://docs.python.org/3/library/weakref.html
# - Python docs: WeakValueDictionary — caches whose entries vanish when
#   values are otherwise unreferenced —
#   https://docs.python.org/3/library/weakref.html#weakref.WeakValueDictionary
# - Python C-API: Weak reference objects — how weak references are
#   implemented at the C level —
#   https://docs.python.org/3/c-api/weakref.html
# =============================================================================
